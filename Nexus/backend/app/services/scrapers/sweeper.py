import asyncio
import logging
import re
import time
from difflib import SequenceMatcher
from typing import AsyncIterator, Dict, List, Optional, Tuple

from app.config import settings
from app.services.scrapers.base import BaseScraper, RawRecord
from app.services.scrapers.international_papers import (
    ACMOpenScraper,
    ArxivScraper,
    COREScraper,
    CrossrefScraper,
    DBLPScraper,
    DOAJScraper,
    GoogleScholarScraper,
    IEEEOpenScraper,
    MDPIScraper,
    OpenAIREScraper,
    OpenAlexScraper,
    PLOSScraper,
    ScienceDirectScraper,
    SemanticScholarScraper,
    SpringerLinkOpenScraper,
    WileyOpenScraper,
)
from app.services.scrapers.national_papers import (
    CSIRNIScPRScraper,
    CurrentScienceScraper,
    DRDODESIDOCScraper,
    IASRepositoryScraper,
    IIScEPrintsScraper,
    INSAJournalsScraper,
    NDLIScraper,
    SadhanaScraper,
    ShodhgangaScraper,
    UGCCAREScraper,
)
from app.services.scrapers.news_engine import (
    ACMComputingSurveysScraper,
    ACMTechNewsScraper,
    AnnualReviewsScraper,
    EurekAlertEngineeringScraper,
    IEEEReviewsScraper,
    IEEESpectrumScraper,
    MITTechReviewScraper,
    NatureTechReviewsScraper,
    PhysOrgEngineeringScraper,
    ScienceDailyTechScraper,
    ScienceDirectReviewsScraper,
    TechXploreScraper,
    TheEngineerUKScraper,
)
from app.services.scrapers.patent_engine import (
    CIPOCanadaScraper,
    EspacenetScraper,
    FreePatentsOnlineScraper,
    GooglePatentsScraper,
    IndianPatentOfficeScraper,
    InPASSScraper,
    IPAustraliaScraper,
    JPOPatentScraper,
    LensOrgScraper,
    USPTOScraper,
    WIPOPatentscopeScraper,
)

logger = logging.getLogger("ramanlink_eng.scrapers.sweeper")

TITLE_SIMILARITY_THRESHOLD = 0.88
MIN_TITLE_LENGTH = 3


def _normalize_title(title: str) -> str:
    return " ".join(title.lower().split())


def _is_near_duplicate(title_a: str, title_b: str) -> bool:
    if title_a == title_b:
        return True
    return SequenceMatcher(None, title_a, title_b).ratio() >= TITLE_SIMILARITY_THRESHOLD


def _count_evidence_sentences(records: List[RawRecord], terms: List[str]) -> int:
    """Counts sentences (across a batch of records' title+abstract) that
    contain at least one of the correlation terms - the live per-source
    "evidenceCount" signal streamed to the SSE client. This deliberately
    counts sentences, not records, so a single multi-sentence abstract can
    contribute more than one hit.

    Imports nlp_engine lazily (call-time, not module-load-time): nlp_engine
    imports app.services.scrapers.base, and importing any submodule of the
    scrapers package runs this package's own __init__.py first - which
    imports this module - so a module-level import here would be circular.
    """
    from app.services.nlp_engine import tokenize_sentences

    patterns = [re.compile(rf"\b{re.escape(term.strip())}\b", re.IGNORECASE) for term in terms if term]
    if not patterns:
        return 0

    count = 0
    for record in records:
        text = f"{record.title}. {record.abstract}".strip()
        for sentence in tokenize_sentences(text):
            if any(pattern.search(sentence) for pattern in patterns):
                count += 1
    return count


class ScraperManager:
    """Orchestrates all 50 engineering-literature/patent/review/news scrapers
    concurrently, bounded by SCRAPER_CONCURRENCY_LIMIT, and records per-source
    telemetry (exact latency in ms + yield count)."""

    def __init__(self) -> None:
        self.scrapers: List[BaseScraper] = [
            # International papers (16)
            ArxivScraper(),
            IEEEOpenScraper(),
            ACMOpenScraper(),
            ScienceDirectScraper(),
            SpringerLinkOpenScraper(),
            DBLPScraper(),
            CrossrefScraper(),
            DOAJScraper(),
            OpenAlexScraper(),
            SemanticScholarScraper(),
            WileyOpenScraper(),
            PLOSScraper(),
            MDPIScraper(),
            COREScraper(),
            OpenAIREScraper(),
            GoogleScholarScraper(),
            # National - India (10)
            ShodhgangaScraper(),
            CSIRNIScPRScraper(),
            SadhanaScraper(),
            DRDODESIDOCScraper(),
            CurrentScienceScraper(),
            IIScEPrintsScraper(),
            INSAJournalsScraper(),
            UGCCAREScraper(),
            NDLIScraper(),
            IASRepositoryScraper(),
            # Patents - international & Indian (11)
            InPASSScraper(),
            IndianPatentOfficeScraper(),
            GooglePatentsScraper(),
            EspacenetScraper(),
            USPTOScraper(),
            WIPOPatentscopeScraper(),
            JPOPatentScraper(),
            LensOrgScraper(),
            FreePatentsOnlineScraper(),
            CIPOCanadaScraper(),
            IPAustraliaScraper(),
            # Literature reviews (5)
            AnnualReviewsScraper(),
            IEEEReviewsScraper(),
            ACMComputingSurveysScraper(),
            NatureTechReviewsScraper(),
            ScienceDirectReviewsScraper(),
            # Technology news (8)
            IEEESpectrumScraper(),
            MITTechReviewScraper(),
            ScienceDailyTechScraper(),
            ACMTechNewsScraper(),
            PhysOrgEngineeringScraper(),
            TechXploreScraper(),
            TheEngineerUKScraper(),
            EurekAlertEngineeringScraper(),
        ]
        self._semaphore = asyncio.Semaphore(settings.SCRAPER_CONCURRENCY_LIMIT)
        self.last_telemetry: Dict[str, dict] = {}
        self.last_origin_year: Optional[int] = None
        self.last_latest_year: Optional[int] = None

    @staticmethod
    def _build_query(channel_a: str, channel_b: Optional[str], channel_c: Optional[str]) -> str:
        terms = [channel_a]
        if channel_b:
            terms.append(channel_b)
        if channel_c:
            terms.append(channel_c)
        return " ".join(terms)

    async def _run_one(self, scraper: BaseScraper, query: str, rows: int) -> List[RawRecord]:
        async with self._semaphore:
            started = time.monotonic()
            try:
                return await scraper.safe_search(query, rows)
            finally:
                latency_ms = round((time.monotonic() - started) * 1000, 1)
                self.last_telemetry[scraper.source_name] = {
                    "latencyMs": latency_ms,
                    "yields": self.last_telemetry.get(scraper.source_name, {}).get("yields", 0),
                }

    async def sweep(
        self,
        channel_a: str,
        channel_b: Optional[str] = None,
        channel_c: Optional[str] = None,
        rows_per_source: int = 25,
    ) -> List[RawRecord]:
        query = self._build_query(channel_a, channel_b, channel_c)
        self.last_telemetry = {}

        tasks = [self._run_one(scraper, query, rows_per_source) for scraper in self.scrapers]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        raw_records: List[RawRecord] = []
        for scraper, result in zip(self.scrapers, results):
            if isinstance(result, Exception):
                logger.warning("%s raised during sweep: %s", scraper.source_name, result)
                continue
            self.last_telemetry.setdefault(scraper.source_name, {"latencyMs": 0.0, "yields": 0})
            self.last_telemetry[scraper.source_name]["yields"] = len(result)
            raw_records.extend(result)

        deduped = self._filter_and_deduplicate(raw_records)
        self.last_origin_year, self.last_latest_year = self._compute_temporal_range(deduped)
        return self._sort_by_citations(deduped)

    async def sweep_with_progress(
        self,
        channel_a: str,
        channel_b: Optional[str] = None,
        channel_c: Optional[str] = None,
        rows_per_source: int = 25,
    ) -> AsyncIterator[dict]:
        """Async-generator counterpart to sweep(), for SSE streaming.

        Yields one telemetry event per source the instant it resolves -
        `{"type": "source", "sourceName", "latencyMs", "status", "recordsCount",
        "evidenceCount"}` - in completion order (fastest source first), not
        registration order. Once every source has finished, yields exactly one
        final `{"type": "aggregate", "records", "telemetry", "originYear",
        "latestYear"}` event carrying the same deduplicated, citation-sorted
        result `sweep()` would have returned directly, so the caller can
        distinguish live-progress events from the terminal payload by `type`
        without sweep() and this method racing over shared instance state.
        """
        query = self._build_query(channel_a, channel_b, channel_c)
        evidence_terms = [term for term in (channel_a, channel_b) if term]

        async def _timed(scraper: BaseScraper) -> Tuple[BaseScraper, List[RawRecord], float]:
            async with self._semaphore:
                started = time.monotonic()
                records = await scraper.safe_search(query, rows_per_source)
                latency_ms = round((time.monotonic() - started) * 1000, 1)
                return scraper, records, latency_ms

        tasks = [asyncio.ensure_future(_timed(scraper)) for scraper in self.scrapers]
        raw_records: List[RawRecord] = []
        telemetry: Dict[str, dict] = {}

        for coro in asyncio.as_completed(tasks):
            scraper, records, latency_ms = await coro
            telemetry[scraper.source_name] = {"latencyMs": latency_ms, "yields": len(records)}
            raw_records.extend(records)
            yield {
                "type": "source",
                "sourceName": scraper.source_name,
                "latencyMs": latency_ms,
                "status": "SUCCESS" if records else "EMPTY",
                "recordsCount": len(records),
                "evidenceCount": _count_evidence_sentences(records, evidence_terms),
            }

        self.last_telemetry = telemetry
        deduped = self._filter_and_deduplicate(raw_records)
        origin_year, latest_year = self._compute_temporal_range(deduped)
        self.last_origin_year, self.last_latest_year = origin_year, latest_year

        yield {
            "type": "aggregate",
            "records": self._sort_by_citations(deduped),
            "telemetry": telemetry,
            "originYear": origin_year,
            "latestYear": latest_year,
        }

    @staticmethod
    def _compute_temporal_range(records: List[RawRecord]) -> Tuple[Optional[int], Optional[int]]:
        """Origin Year (T_min) and Latest Evidence Year (T_max) across the sweep."""
        years = [r.year for r in records if r.year]
        if not years:
            return None, None
        return min(years), max(years)

    @staticmethod
    def _sort_by_citations(records: List[RawRecord]) -> List[RawRecord]:
        """C_max -> C_min. (The final API response re-sorts by confidence-tie-broken
        citation count once records are classified; this keeps the raw sweep output
        itself citation-ordered too.)"""
        return sorted(records, key=lambda r: r.citations, reverse=True)

    @staticmethod
    def _filter_and_deduplicate(records: List[RawRecord]) -> List[RawRecord]:
        seen_titles: List[str] = []
        deduped: List[RawRecord] = []

        for record in records:
            if not record.title or len(record.title.strip()) < MIN_TITLE_LENGTH:
                continue
            if not record.source_name:
                continue

            normalized = _normalize_title(record.title)
            if any(_is_near_duplicate(normalized, seen) for seen in seen_titles):
                continue

            seen_titles.append(normalized)
            deduped.append(record)

        return deduped
