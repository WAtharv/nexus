from typing import List, Optional

from bson import ObjectId
from bson.errors import InvalidId
from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import Response
from pymongo import DESCENDING

from app.database import get_db
from app.models.record import LiteratureRecordDoc
from app.models.run import SearchRunDoc
from app.models.user import UserInDB
from app.routes.auth import get_current_user
from app.services.classifier import sort_records
from app.services.exporter import EXPORTERS

router = APIRouter(prefix="/runs", tags=["runs"])


async def _get_owned_run(run_id: str, user_id: str) -> dict:
    db = get_db()
    try:
        object_id = ObjectId(run_id)
    except InvalidId:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Run not found")

    run = await db.search_runs.find_one({"_id": object_id, "userId": user_id})
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Run not found")
    run["_id"] = str(run["_id"])
    return run


@router.get("", response_model=List[SearchRunDoc])
async def list_runs(current_user: UserInDB = Depends(get_current_user)) -> List[SearchRunDoc]:
    db = get_db()
    cursor = db.search_runs.find({"userId": current_user.id}).sort("createdAt", DESCENDING)
    runs = []
    async for raw_run in cursor:
        raw_run["_id"] = str(raw_run["_id"])
        runs.append(SearchRunDoc(**raw_run))
    return runs


@router.get("/{run_id}", response_model=SearchRunDoc)
async def get_run(run_id: str, current_user: UserInDB = Depends(get_current_user)) -> SearchRunDoc:
    raw_run = await _get_owned_run(run_id, current_user.id)
    return SearchRunDoc(**raw_run)


@router.get("/{run_id}/records", response_model=List[LiteratureRecordDoc])
async def list_run_records(
    run_id: str, current_user: UserInDB = Depends(get_current_user)
) -> List[LiteratureRecordDoc]:
    await _get_owned_run(run_id, current_user.id)
    db = get_db()
    cursor = db.literature_records.find({"runId": run_id}).sort("confidenceScore", DESCENDING)
    records = []
    async for raw_record in cursor:
        raw_record["_id"] = str(raw_record["_id"])
        records.append(LiteratureRecordDoc(**raw_record))
    return records


@router.post("/{run_id}/pin", response_model=SearchRunDoc)
async def toggle_pin(run_id: str, current_user: UserInDB = Depends(get_current_user)) -> SearchRunDoc:
    raw_run = await _get_owned_run(run_id, current_user.id)
    db = get_db()
    new_pinned_state = not raw_run.get("isPinned", False)
    await db.search_runs.update_one(
        {"_id": ObjectId(run_id)}, {"$set": {"isPinned": new_pinned_state}}
    )
    raw_run["isPinned"] = new_pinned_state
    return SearchRunDoc(**raw_run)


@router.delete("/{run_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_run(run_id: str, current_user: UserInDB = Depends(get_current_user)) -> None:
    await _get_owned_run(run_id, current_user.id)
    db = get_db()
    await db.literature_records.delete_many({"runId": run_id})
    await db.search_runs.delete_one({"_id": ObjectId(run_id)})


@router.get("/{run_id}/export")
async def export_run(
    run_id: str,
    format: str = Query("pdf", pattern="^(pdf|csv|json|bibtex|ris)$"),
    doc_type: Optional[str] = Query(default=None, pattern="^(PAPER|PATENT|REVIEW|NEWS)$"),
    current_user: UserInDB = Depends(get_current_user),
) -> Response:
    raw_run = await _get_owned_run(run_id, current_user.id)
    run = SearchRunDoc(**raw_run)

    db = get_db()
    query: dict = {"runId": run_id}
    if doc_type:
        query["docType"] = doc_type
    cursor = db.literature_records.find(query)
    records = []
    async for raw_record in cursor:
        raw_record["_id"] = str(raw_record["_id"])
        records.append(LiteratureRecordDoc(**raw_record))
    records = sort_records(records)

    builder, media_type, extension = EXPORTERS[format]
    content = builder(run, records)
    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="ramanlink-eng-run-{run_id}.{extension}"'},
    )
