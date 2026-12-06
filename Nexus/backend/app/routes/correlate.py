import json
import time
from datetime import datetime, timedelta, timezone
from typing import AsyncIterator, Dict, List, Optional

from bson import ObjectId
from bson.errors import InvalidId
from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from pymongo import DESCENDING

from app.database import get_db
from app.models.record import LiteratureRecordDoc
from app.models.run import SearchRequest, SearchRunDoc, SearchRunWithRecords
from app.models.user import UserInDB
from app.routes.auth import get_current_user, get_current_user_flexible
from app.services.autocomplete import get_suggestions, suggest_terms
from app.services.classifier import (
    compute_publication_histogram,
    compute_temporal_range,
    process_and_rank,
    sort_records,
)
from app.services.scrapers.sweeper import ScraperManager

router = APIRouter(prefix="/correlate", tags=["correlate"])

# GET /api/suggest lives outside the /correlate prefix, so it gets its own
# router mounted directly under /api in main.py.
suggest_router = APIRouter(tags=["suggest"])

MODERATE_CONFIDENCE_GATE = 0.40
RELATION_EVIDENCE_TYPES = {"Same sentence", "Adjacent sentences"}
CACHE_WINDOW = timedelta(hours=24)
DOMINANT_VERB_LIMIT = 10

scraper_manager = ScraperManager()


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

async def _find_cached_run(db, current_user: UserInDB, payload: SearchRequest) -> dict | None:
    cutoff = datetime.now(timezone.utc) - CACHE_WINDOW
    return await db.search_runs.find_one(
        {
            "userId": current_user.id,
            "channel_a": payload.channel_a,
            "channel_b": payload.channel_b,
            "channel_c": payload.channel_c,
            "rowsPerSource": payload.rows_per_source,
            "status": "completed",
            "createdAt": {"$gte": cutoff},
        },
        sort=[("createdAt", DESCENDING)],
    )


async def _load_records_for_run(db, run_id: str) -> list[LiteratureRecordDoc]:
    cursor = db.literature_records.find({"runId": run_id})
    records = []
    async for raw_record in cursor:
        raw_record["_id"] = str(raw_record["_id"])
        records.append(LiteratureRecordDoc(**raw_record))
    return sort_records(records)


async def _get_owned_run(db, run_id: str, user_id: str) -> dict:
    try:
        object_id = ObjectId(run_id)
    except InvalidId:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Run not found")

    run = await db.search_runs.find_one({"_id": object_id, "userId": user_id})
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Run not found")
    run["_id"] = str(run["_id"])
    return run


async def _finalize_run(
    db,
    run: SearchRunDoc,
    raw_record_count: int,
    literature_records: List[LiteratureRecordDoc],
    sweep_time_seconds: float,
    source_telemetry: Dict[str, dict],
) -> dict:
    """Scores/persists a sweep's outcome against an already-inserted `run`
    document: writes the literature_records batch, computes the run's
    telemetry summary, and marks it completed. Shared by the synchronous
    POST /correlate flow and the SSE /correlate/stream flow so the two paths
    can never drift in how a run gets finalized."""
    origin_year, latest_year = compute_temporal_range(literature_records)

    high_confidence = sum(1 for r in literature_records if r.confidenceTier == "HIGH")
    moderate_confidence = sum(1 for r in literature_records if r.confidenceTier == "MODERATE")
    low_confidence = sum(1 for r in literature_records if r.confidenceTier == "LOW")
    relation_hits = sum(1 for r in literature_records if r.evidenceType in RELATION_EVIDENCE_TYPES)
    passed_gate = sum(1 for r in literature_records if r.confidenceScore >= MODERATE_CONFIDENCE_GATE)
    news_items = sum(1 for r in literature_records if r.docType == "NEWS")

    if literature_records:
        record_documents = []
        for record in literature_records:
            record_document = record.model_dump(by_alias=True)
            record_document["_id"] = ObjectId(record.id)
            record_documents.append(record_document)
        await db.literature_records.insert_many(record_documents)

    update_fields = {
        "status": "completed",
        "recordsPulled": raw_record_count,
        "passedGate": passed_gate,
        "highConfidence": high_confidence,
        "moderateConfidence": moderate_confidence,
        "lowConfidence": low_confidence,
        "relationHits": relation_hits,
        "newsItems": news_items,
        "originYear": origin_year,
        "latestYear": latest_year,
        "sweepTimeSeconds": round(sweep_time_seconds, 3),
        "sourceTelemetry": source_telemetry,
        "completedAt": datetime.now(timezone.utc),
    }
    await db.search_runs.update_one({"_id": ObjectId(run.id)}, {"$set": update_fields})
    return update_fields


def _sse_event(data: dict) -> str:
    return f"data: {json.dumps(data, default=str)}\n\n"


# ---------------------------------------------------------------------------
# GET /api/suggest
# ---------------------------------------------------------------------------

@suggest_router.get("/suggest", response_model=List[str])
async def suggest(q: str = Query(min_length=1, max_length=100)) -> List[str]:
    """Public, unauthenticated autocomplete lookup straight off the static
    engineering-term trie/fuzzy-matcher in autocomplete.py."""
    return get_suggestions(q)


# ---------------------------------------------------------------------------
# GET /api/correlate/autocomplete (user-history-aware variant)
# ---------------------------------------------------------------------------

@router.get("/autocomplete", response_model=List[str])
async def autocomplete(
    prefix: str = Query(min_length=1, max_length=100),
    current_user: UserInDB = Depends(get_current_user),
) -> List[str]:
    db = get_db()
    return await suggest_terms(db, current_user.id, prefix)


# ---------------------------------------------------------------------------
# POST /api/correlate (synchronous sweep)
# ---------------------------------------------------------------------------

@router.post("", response_model=SearchRunWithRecords, status_code=status.HTTP_200_OK)
async def run_correlation(
    payload: SearchRequest,
    current_user: UserInDB = Depends(get_current_user),
) -> SearchRunWithRecords:
    db = get_db()

    if not payload.bypass_cache:
        cached_run_doc = await _find_cached_run(db, current_user, payload)
        if cached_run_doc is not None:
            cached_run_doc["_id"] = str(cached_run_doc["_id"])
            cached_records = await _load_records_for_run(db, cached_run_doc["_id"])
            return SearchRunWithRecords(**cached_run_doc, records=cached_records, cached=True)

    started_at = time.monotonic()

    run = SearchRunDoc(
        userId=current_user.id,
        channel_a=payload.channel_a,
        channel_b=payload.channel_b,
        channel_c=payload.channel_c,
        rowsPerSource=payload.rows_per_source,
        status="running",
    )
    run_document = run.model_dump(by_alias=True)
    run_document["_id"] = ObjectId(run.id)
    await db.search_runs.insert_one(run_document)

    scraper_results = await scraper_manager.sweep(
        payload.channel_a, payload.channel_b, payload.channel_c, payload.rows_per_source
    )

    literature_records = process_and_rank(
        scraper_results, payload.channel_a, payload.channel_b, run_id=run.id
    )
    sweep_time_seconds = time.monotonic() - started_at

    await _finalize_run(
        db, run, len(scraper_results), literature_records, sweep_time_seconds, scraper_manager.last_telemetry
    )

    updated_run = await db.search_runs.find_one({"_id": ObjectId(run.id)})
    if updated_run is None:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Run vanished after write")
    updated_run["_id"] = str(updated_run["_id"])
    return SearchRunWithRecords(**updated_run, records=literature_records, cached=False)


# ---------------------------------------------------------------------------
# GET /api/correlate/stream (SSE)
# ---------------------------------------------------------------------------

@router.get("/stream")
async def correlate_stream(
    channel_a: str = Query(min_length=1, max_length=300),
    channel_b: Optional[str] = Query(default=None, max_length=300),
    channel_c: Optional[str] = Query(default=None, max_length=300),
    bypass_cache: bool = Query(default=False),
    rows_per_source: int = Query(default=25, ge=1, le=200),
    current_user: UserInDB = Depends(get_current_user_flexible),
) -> StreamingResponse:
    db = get_db()
    payload = SearchRequest(
        channel_a=channel_a,
        channel_b=channel_b,
        channel_c=channel_c,
        bypass_cache=bypass_cache,
        rows_per_source=rows_per_source,
    )

    async def event_stream() -> AsyncIterator[str]:
        if not bypass_cache:
            cached_run_doc = await _find_cached_run(db, current_user, payload)
            if cached_run_doc is not None:
                run_id = str(cached_run_doc["_id"])
                yield _sse_event({"status": "CACHED", "runId": run_id})
                yield _sse_event({"status": "COMPLETE", "runId": run_id})
                return

        started_at = time.monotonic()

        run = SearchRunDoc(
            userId=current_user.id,
            channel_a=channel_a,
            channel_b=channel_b,
            channel_c=channel_c,
            rowsPerSource=rows_per_source,
            status="running",
        )
        run_document = run.model_dump(by_alias=True)
        run_document["_id"] = ObjectId(run.id)
        await db.search_runs.insert_one(run_document)

        raw_records: List = []
        telemetry: Dict[str, dict] = {}

        try:
            async for event in scraper_manager.sweep_with_progress(
                channel_a, channel_b, channel_c, rows_per_source
            ):
                if event["type"] == "source":
                    yield _sse_event(
                        {
                            "sourceName": event["sourceName"],
                            "latencyMs": event["latencyMs"],
                            "status": event["status"],
                            "recordsCount": event["recordsCount"],
                            "evidenceCount": event["evidenceCount"],
                        }
                    )
                else:  # "aggregate" - terminal event, not forwarded to the client verbatim
                    raw_records = event["records"]
                    telemetry = event["telemetry"]
        except Exception as exc:  # noqa: BLE001
            await db.search_runs.update_one({"_id": ObjectId(run.id)}, {"$set": {"status": "failed"}})
            yield _sse_event({"status": "ERROR", "runId": run.id, "detail": str(exc)})
            return

        literature_records = process_and_rank(raw_records, channel_a, channel_b, run_id=run.id)
        sweep_time_seconds = time.monotonic() - started_at

        await _finalize_run(db, run, len(raw_records), literature_records, sweep_time_seconds, telemetry)

        yield _sse_event({"status": "COMPLETE", "runId": run.id})

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            # Disables response buffering on nginx-fronted deployments so
            # events actually stream instead of arriving all at once.
            "X-Accel-Buffering": "no",
        },
    )


# ---------------------------------------------------------------------------
# GET /api/results/{run_id} (full dossier)
# ---------------------------------------------------------------------------

class RunDossier(BaseModel):
    runId: str
    channel_a: str
    channel_b: Optional[str] = None
    channel_c: Optional[str] = None
    originYear: Optional[int] = None
    latestYear: Optional[int] = None
    dominantVerbs: List[str] = Field(default_factory=list)
    metrics: Dict[str, object] = Field(default_factory=dict)


class GroupedRecords(BaseModel):
    papers: List[LiteratureRecordDoc] = Field(default_factory=list)
    patents: List[LiteratureRecordDoc] = Field(default_factory=list)
    reviews: List[LiteratureRecordDoc] = Field(default_factory=list)
    news: List[LiteratureRecordDoc] = Field(default_factory=list)


class YearHistogramPoint(BaseModel):
    year: int
    count: int
    heightPct: float


class PublicationHistogram(BaseModel):
    histogramData: List[YearHistogramPoint] = Field(default_factory=list)
    oldestYear: Optional[int] = None
    newestYear: Optional[int] = None
    medianYear: Optional[int] = None
    last5YearsCount: int = 0


class ResultsResponse(BaseModel):
    dossier: RunDossier
    records: GroupedRecords
    histogram: PublicationHistogram


def _dominant_verbs(records: List[LiteratureRecordDoc], limit: int = DOMINANT_VERB_LIMIT) -> List[str]:
    counts: Dict[str, int] = {}
    display: Dict[str, str] = {}
    for record in records:
        for verb in record.linkingVerbs:
            key = verb.lower()
            counts[key] = counts.get(key, 0) + 1
            display.setdefault(key, verb)
    ranked = sorted(counts.items(), key=lambda kv: kv[1], reverse=True)
    return [display[key] for key, _ in ranked[:limit]]


def _publication_histogram(records: List[LiteratureRecordDoc]) -> PublicationHistogram:
    """Thin adapter over classifier.compute_publication_histogram(): the
    service function returns plain dicts/TypedDicts (no FastAPI/Pydantic
    dependency in the service layer), this wraps that into the route's
    response model."""
    return PublicationHistogram(**compute_publication_histogram(records))


# GET /api/results/{run_id} lives outside the /correlate prefix too, so it
# gets its own router mounted directly under /api in main.py.
results_router = APIRouter(tags=["results"])


@results_router.get("/results/{run_id}", response_model=ResultsResponse)
async def get_results(run_id: str, current_user: UserInDB = Depends(get_current_user)) -> ResultsResponse:
    db = get_db()
    raw_run = await _get_owned_run(db, run_id, current_user.id)
    run = SearchRunDoc(**raw_run)
    records = await _load_records_for_run(db, run_id)

    dossier = RunDossier(
        runId=run.id,
        channel_a=run.channel_a,
        channel_b=run.channel_b,
        channel_c=run.channel_c,
        originYear=run.originYear,
        latestYear=run.latestYear,
        dominantVerbs=_dominant_verbs(records),
        metrics={
            "recordsPulled": run.recordsPulled,
            "passedGate": run.passedGate,
            "highConfidence": run.highConfidence,
            "moderateConfidence": run.moderateConfidence,
            "lowConfidence": run.lowConfidence,
            "relationHits": run.relationHits,
            "newsItems": run.newsItems,
            "sweepTimeSeconds": run.sweepTimeSeconds,
            "status": run.status,
        },
    )

    grouped = GroupedRecords(
        papers=[r for r in records if r.docType == "PAPER"],
        patents=[r for r in records if r.docType == "PATENT"],
        reviews=[r for r in records if r.docType == "REVIEW"],
        news=[r for r in records if r.docType == "NEWS"],
    )

    histogram = _publication_histogram(records)

    return ResultsResponse(dossier=dossier, records=grouped, histogram=histogram)
