import logging
import random
import re
import warnings
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Dict, List, Literal, Optional

import httpx
from bs4 import BeautifulSoup, MarkupResemblesLocatorWarning

from app.config import settings

logger = logging.getLogger("ramanlink_eng.scrapers")

# clean_text() is deliberately used as a defensive fallback on short scraped
# fragments (bare ids, filenames, single words) that aren't real markup at
# all - bs4's heuristic warning about that is expected noise here, not a bug.
warnings.filterwarnings("ignore", category=MarkupResemblesLocatorWarning)

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) "
    "Version/17.4 Safari/605.1.15",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/123.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:125.0) Gecko/20100101 Firefox/125.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36 Edg/124.0.0.0",
]

YEAR_PATTERN = re.compile(r"(19|20)\d{2}")
WHITESPACE_PATTERN = re.compile(r"\s+")

DocType = Literal["PAPER", "PATENT", "REVIEW", "NEWS"]


@dataclass
class RawRecord:
    title: str
    doc_type: DocType = "PAPER"
    authors: List[str] = field(default_factory=list)
    year: Optional[int] = None
    citations: int = 0
    abstract: str = ""
    source_name: str = "unknown"
    doc_url: Optional[str] = None
    pdf_url: Optional[str] = None
    doi_or_patent_id: Optional[str] = None
    # Patent-only: the filing organization/company (Google Patents, Espacenet,
    # InPASS, ...). Distinct from `authors`, which for patents would otherwise
    # collapse inventors and assignee into one ambiguous list.
    assignee: Optional[str] = None
    # News/review-only: the outlet or venue name (distinct from source_name,
    # which is the scraper/aggregator, e.g. "Phys.org" vs "Google News").
    publisher: Optional[str] = None
    published_at: Optional[str] = None


class BaseScraper(ABC):
    source_name: str = "unknown"

    def __init__(self) -> None:
        self._timeout = httpx.Timeout(settings.REQUEST_TIMEOUT_SECONDS)

    def _headers(self, extra: Optional[Dict[str, str]] = None) -> Dict[str, str]:
        headers = {
            "User-Agent": random.choice(USER_AGENTS),
            "Accept": "text/html,application/xhtml+xml,application/xml,application/json;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
        }
        if extra:
            headers.update(extra)
        return headers

    async def _get_text(
        self,
        url: str,
        params: Optional[Dict[str, Any]] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> str:
        async with httpx.AsyncClient(timeout=self._timeout, follow_redirects=True) as client:
            response = await client.get(url, params=params, headers=self._headers(headers))
            response.raise_for_status()
            return response.text

    async def _get_json(
        self,
        url: str,
        params: Optional[Dict[str, Any]] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> Any:
        async with httpx.AsyncClient(timeout=self._timeout, follow_redirects=True) as client:
            response = await client.get(url, params=params, headers=self._headers(headers))
            response.raise_for_status()
            return response.json()

    async def _post_json(
        self,
        url: str,
        json_body: Optional[Dict[str, Any]] = None,
        params: Optional[Dict[str, Any]] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> Any:
        async with httpx.AsyncClient(timeout=self._timeout, follow_redirects=True) as client:
            response = await client.post(
                url, params=params, json=json_body, headers=self._headers(headers)
            )
            response.raise_for_status()
            return response.json()

    @staticmethod
    def soup(markup: str, xml: bool = False) -> BeautifulSoup:
        """Parses HTML/XML with lxml - the fast C parser, and the only parser
        this project installs that also backs bs4's 'xml' feature."""
        return BeautifulSoup(markup, "xml" if xml else "lxml")

    @staticmethod
    def clean_text(raw: Optional[str]) -> str:
        """Strips HTML/XML markup and collapses whitespace for any scraped fragment."""
        if not raw:
            return ""
        text = BeautifulSoup(raw, "lxml").get_text(" ", strip=True)
        return WHITESPACE_PATTERN.sub(" ", text).strip()

    @staticmethod
    def extract_year(text: Optional[str]) -> Optional[int]:
        if not text:
            return None
        match = YEAR_PATTERN.search(text)
        return int(match.group(0)) if match else None

    @staticmethod
    def safe_int(value: Any) -> int:
        try:
            return int(value)
        except (TypeError, ValueError):
            return 0

    def build_record(
        self,
        title: Optional[str],
        *,
        doc_type: DocType = "PAPER",
        authors: Optional[List[str]] = None,
        year: Optional[int] = None,
        citations: Any = 0,
        abstract: str = "",
        doc_url: Optional[str] = None,
        pdf_url: Optional[str] = None,
        doi_or_patent_id: Optional[str] = None,
        assignee: Optional[str] = None,
        publisher: Optional[str] = None,
        published_at: Optional[str] = None,
    ) -> Optional[RawRecord]:
        """Fallback-safe record constructor: returns None for malformed/blank titles
        instead of raising, so callers can filter with a simple truthy check."""
        clean_title = self.clean_text(title)
        if not clean_title:
            return None
        return RawRecord(
            title=clean_title,
            doc_type=doc_type,
            authors=[a for a in (authors or []) if a],
            year=year,
            citations=self.safe_int(citations),
            abstract=self.clean_text(abstract),
            source_name=self.source_name,
            doc_url=doc_url,
            pdf_url=pdf_url,
            doi_or_patent_id=doi_or_patent_id,
            assignee=assignee,
            publisher=publisher,
            published_at=published_at,
        )

    @abstractmethod
    async def search(self, query: str, rows: int) -> List[RawRecord]:
        """Run the source-specific search and return normalized results."""

    async def safe_search(self, query: str, rows: int) -> List[RawRecord]:
        try:
            return await self.search(query, rows)
        except httpx.TimeoutException:
            logger.warning("%s timed out for query '%s'", self.source_name, query)
        except httpx.HTTPError as exc:
            logger.warning("%s HTTP error for query '%s': %s", self.source_name, query, exc)
        except Exception as exc:  # noqa: BLE001
            # Third-party markup/JSON shapes drift without notice; a scraper raising
            # KeyError/AttributeError mid-parse must not take the whole sweep down.
            logger.warning("%s failed unexpectedly for query '%s': %s", self.source_name, query, exc)
        return []
