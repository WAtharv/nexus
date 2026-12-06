import json
import re
from typing import List

from app.services.scrapers.base import BaseScraper, RawRecord

_WORD_PATTERN = re.compile(r"[a-zA-Z0-9]+")


def _query_words(query: str) -> set:
    return {w.lower() for w in _WORD_PATTERN.findall(query) if len(w) > 2}


def _feed_item_matches(query_words: set, *texts: str) -> bool:
    if not query_words:
        return True
    combined_words = _query_words(" ".join(t for t in texts if t))
    return bool(query_words & combined_words)


# ---------------------------------------------------------------------------
# Literature review sources (docType="REVIEW")
# ---------------------------------------------------------------------------

class AnnualReviewsScraper(BaseScraper):
    """Annual Reviews - review-article publisher, open search results HTML."""

    source_name = "Annual Reviews"
    SEARCH_URL = "https://www.annualreviews.org/action/doSearch"

    async def search(self, query: str, rows: int) -> List[RawRecord]:
        html = await self._get_text(self.SEARCH_URL, params={"AllField": query})
        soup = self.soup(html)
        items = soup.select("li.search__item, div.issue-item")[:rows]
        records: List[RawRecord] = []

        for item in items:
            title_tag = item.select_one("a.issue-item__title, h5 a")
            title = title_tag.get_text(strip=True) if title_tag else None
            if not title:
                continue
            href = title_tag.get("href") if title_tag else None
            doc_url = f"https://www.annualreviews.org{href}" if href and href.startswith("/") else href

            authors = [
                a.get_text(strip=True)
                for a in item.select(".issue-item__author-content a, a.author-name")
                if a.get_text(strip=True)
            ]
            date_tag = item.select_one(".issue-item__detail")
            year = self.extract_year(date_tag.get_text(" ", strip=True) if date_tag else "")

            record = self.build_record(
                title,
                doc_type="REVIEW",
                authors=authors,
                year=year,
                abstract="",
                doc_url=doc_url,
                pdf_url=None,
                doi_or_patent_id=href,
                publisher="Annual Reviews",
            )
            if record:
                records.append(record)
        return records


class IEEEReviewsScraper(BaseScraper):
    """IEEE Xplore's search endpoint scoped to review-type content, via the
    same REST search the frontend uses (contentType filter)."""

    source_name = "IEEE Reviews"
    SEARCH_URL = "https://ieeexplore.ieee.org/rest/search"

    async def search(self, query: str, rows: int) -> List[RawRecord]:
        payload = await self._post_json(
            self.SEARCH_URL,
            json_body={
                "queryText": query,
                "highlight": True,
                "returnType": "SEARCH",
                "rowsPerPage": rows,
                "contentType": "Reviews",
            },
            headers={
                "Content-Type": "application/json",
                "Referer": "https://ieeexplore.ieee.org/search/searchresult.jsp",
            },
        )
        raw_records = payload.get("records", []) if isinstance(payload, dict) else []
        records: List[RawRecord] = []

        for item in raw_records[:rows]:
            authors = [a.get("preferredName", "") for a in item.get("authors", []) if a.get("preferredName")]
            article_number = item.get("articleNumber")
            doc_url = (
                f"https://ieeexplore.ieee.org/document/{article_number}" if article_number else item.get("htmlLink")
            )
            record = self.build_record(
                item.get("articleTitle"),
                doc_type="REVIEW",
                authors=authors,
                year=self.safe_int(item.get("publicationYear")) or None,
                citations=item.get("citationCountPaper", 0),
                abstract=item.get("abstract", ""),
                doc_url=doc_url,
                pdf_url=item.get("pdfLink"),
                doi_or_patent_id=item.get("doi") or article_number,
                publisher="IEEE",
            )
            if record:
                records.append(record)
        return records


class ACMComputingSurveysScraper(BaseScraper):
    """ACM Computing Surveys (CSUR) - ACM's dedicated survey/review journal,
    scoped via ACM Digital Library's doSearch SeriesKey filter."""

    source_name = "ACM Computing Surveys"
    SEARCH_URL = "https://dl.acm.org/action/doSearch"

    async def search(self, query: str, rows: int) -> List[RawRecord]:
        html = await self._get_text(self.SEARCH_URL, params={"AllField": query, "SeriesKey": "csur"})
        soup = self.soup(html)
        items = soup.select("li.search__item")[:rows]
        records: List[RawRecord] = []

        for item in items:
            title_tag = item.select_one("h5.issue-item__title a") or item.select_one(".hlFld-Title a")
            title = title_tag.get_text(strip=True) if title_tag else None
            if not title:
                continue
            href = title_tag.get("href") if title_tag else None
            doc_url = f"https://dl.acm.org{href}" if href and href.startswith("/") else href

            authors = [
                a.get_text(strip=True)
                for a in item.select(".issue-item__author-content a, a.author-name")
                if a.get_text(strip=True)
            ]
            date_tag = item.select_one(".issue-item__detail")
            year = self.extract_year(date_tag.get_text(" ", strip=True) if date_tag else "")

            abstract_tag = item.select_one(".issue-item__abstract, .abstract")
            abstract = abstract_tag.get_text(" ", strip=True) if abstract_tag else ""

            record = self.build_record(
                title,
                doc_type="REVIEW",
                authors=authors,
                year=year,
                abstract=abstract,
                doc_url=doc_url,
                pdf_url=None,
                doi_or_patent_id=href,
                publisher="ACM",
            )
            if record:
                records.append(record)
        return records


class NatureTechReviewsScraper(BaseScraper):
    """Nature's open-access technology/engineering review articles, via
    nature.com's site-wide search HTML."""

    source_name = "Nature Tech Reviews"
    SEARCH_URL = "https://www.nature.com/search"

    async def search(self, query: str, rows: int) -> List[RawRecord]:
        html = await self._get_text(self.SEARCH_URL, params={"q": query, "article_type": "review"})
        soup = self.soup(html)
        items = soup.select("li.app-article-list-row, article")[:rows]
        records: List[RawRecord] = []

        for item in items:
            title_tag = item.select_one("a.c-card__link, h3 a")
            title = title_tag.get_text(strip=True) if title_tag else None
            if not title:
                continue
            href = title_tag.get("href") if title_tag else None
            doc_url = f"https://www.nature.com{href}" if href and href.startswith("/") else href

            authors_tag = item.select_one(".c-author-list")
            authors = [
                a.strip()
                for a in (authors_tag.get_text(",", strip=True).split(",") if authors_tag else [])
                if a.strip()
            ]
            date_tag = item.select_one("time")
            year = self.extract_year(date_tag.get("datetime") if date_tag and date_tag.get("datetime") else (date_tag.get_text(strip=True) if date_tag else ""))

            record = self.build_record(
                title,
                doc_type="REVIEW",
                authors=authors,
                year=year,
                abstract="",
                doc_url=doc_url,
                pdf_url=None,
                doi_or_patent_id=href,
                publisher="Nature",
            )
            if record:
                records.append(record)
        return records


class ScienceDirectReviewsScraper(BaseScraper):
    """ScienceDirect search scoped to review articles (documentTypes=re),
    reusing the same preloaded-state JSON approach as the papers scraper."""

    source_name = "ScienceDirect Reviews"
    SEARCH_URL = "https://www.sciencedirect.com/search"

    async def search(self, query: str, rows: int) -> List[RawRecord]:
        html = await self._get_text(self.SEARCH_URL, params={"qs": query, "articleTypes": "REV"})
        soup = self.soup(html)
        state_script = soup.find("script", {"type": "application/json", "id": "preloaded-state"})
        if state_script is None:
            return []

        try:
            state = json.loads(state_script.string or state_script.get_text())
        except (json.JSONDecodeError, TypeError):
            return []

        results = self._find_result_list(state)
        records: List[RawRecord] = []

        for item in results[:rows]:
            authors = [
                a.get("name", "") for a in item.get("authors", []) if isinstance(a, dict) and a.get("name")
            ]
            doi = item.get("doi")
            doc_url = f"https://doi.org/{doi}" if doi else item.get("href")

            record = self.build_record(
                item.get("title"),
                doc_type="REVIEW",
                authors=authors,
                year=self.extract_year(str(item.get("publicationDate", ""))),
                abstract=item.get("abstractText", ""),
                doc_url=doc_url,
                pdf_url=None,
                doi_or_patent_id=doi,
                publisher="Elsevier",
            )
            if record:
                records.append(record)
        return records

    @staticmethod
    def _find_result_list(state) -> list:
        stack = [state]
        while stack:
            node = stack.pop()
            if isinstance(node, dict):
                if isinstance(node.get("resultList"), list):
                    return node["resultList"]
                stack.extend(node.values())
            elif isinstance(node, list):
                stack.extend(node)
        return []


# ---------------------------------------------------------------------------
# Technology news sources (docType="NEWS")
# ---------------------------------------------------------------------------

class IEEESpectrumScraper(BaseScraper):
    """IEEE Spectrum - IEEE's engineering/technology news magazine, site
    search results HTML."""

    source_name = "IEEE Spectrum"
    SEARCH_URL = "https://spectrum.ieee.org/search"

    async def search(self, query: str, rows: int) -> List[RawRecord]:
        html = await self._get_text(self.SEARCH_URL, params={"q": query})
        soup = self.soup(html)
        items = soup.select("article, div.result-item")[:rows]
        records: List[RawRecord] = []

        for item in items:
            title_tag = item.select_one("a")
            title = title_tag.get_text(strip=True) if title_tag else None
            if not title:
                continue
            href = title_tag.get("href") if title_tag else None
            doc_url = href if href and href.startswith("http") else (f"https://spectrum.ieee.org{href}" if href else None)

            date_tag = item.select_one("time")
            published_at = date_tag.get("datetime") if date_tag and date_tag.get("datetime") else None

            snippet_tag = item.select_one("p")
            abstract = snippet_tag.get_text(" ", strip=True) if snippet_tag else ""

            record = self.build_record(
                title,
                doc_type="NEWS",
                year=self.extract_year(published_at or ""),
                abstract=abstract,
                doc_url=doc_url,
                pdf_url=None,
                doi_or_patent_id=None,
                publisher="IEEE Spectrum",
                published_at=published_at,
            )
            if record:
                records.append(record)
        return records


class MITTechReviewScraper(BaseScraper):
    """MIT Technology Review - open-access articles, site search HTML."""

    source_name = "MIT Technology Review"
    SEARCH_URL = "https://www.technologyreview.com/search/"

    async def search(self, query: str, rows: int) -> List[RawRecord]:
        html = await self._get_text(self.SEARCH_URL, params={"s": query})
        soup = self.soup(html)
        items = soup.select("div.teaserItem, article")[:rows]
        records: List[RawRecord] = []

        for item in items:
            title_tag = item.select_one("a")
            title = title_tag.get_text(strip=True) if title_tag else None
            if not title:
                continue
            href = title_tag.get("href") if title_tag else None
            doc_url = href if href and href.startswith("http") else (f"https://www.technologyreview.com{href}" if href else None)

            date_tag = item.select_one("time")
            published_at = date_tag.get("datetime") if date_tag and date_tag.get("datetime") else None

            record = self.build_record(
                title,
                doc_type="NEWS",
                year=self.extract_year(published_at or ""),
                abstract="",
                doc_url=doc_url,
                pdf_url=None,
                doi_or_patent_id=None,
                publisher="MIT Technology Review",
                published_at=published_at,
            )
            if record:
                records.append(record)
        return records


class ScienceDailyTechScraper(BaseScraper):
    """ScienceDaily's engineering/technology RSS feed. ScienceDaily doesn't
    expose a query-search feed, so this fetches the live engineering-news
    feed and filters items whose title/summary share query terms."""

    source_name = "ScienceDaily"
    FEED_URL = "https://www.sciencedaily.com/rss/matter_energy/engineering.xml"

    async def search(self, query: str, rows: int) -> List[RawRecord]:
        raw_xml = await self._get_text(self.FEED_URL)
        soup = self.soup(raw_xml, xml=True)
        query_words = _query_words(query)
        records: List[RawRecord] = []

        for item in soup.find_all("item"):
            title = item.title.get_text(strip=True) if item.title else None
            description = item.description.get_text(strip=True) if item.description else ""
            if not title or not _feed_item_matches(query_words, title, description):
                continue

            link = item.link.get_text(strip=True) if item.link else None
            pub_date = item.pubDate.get_text(strip=True) if item.pubDate else None

            record = self.build_record(
                title,
                doc_type="NEWS",
                year=self.extract_year(pub_date or ""),
                abstract=description,
                doc_url=link,
                pdf_url=None,
                doi_or_patent_id=None,
                publisher="ScienceDaily",
                published_at=pub_date,
            )
            if record:
                records.append(record)
            if len(records) >= rows:
                break
        return records


class ACMTechNewsScraper(BaseScraper):
    """ACM TechNews - ACM's engineering/computing news digest.

    ACM TechNews ceased regular publication; this still issues a real request
    against its last-known archive so the source degrades gracefully (via
    safe_search) to an empty list rather than being silently omitted.
    """

    source_name = "ACM TechNews"
    ARCHIVE_URL = "https://technews.acm.org/archives.cfm"

    async def search(self, query: str, rows: int) -> List[RawRecord]:
        html = await self._get_text(self.ARCHIVE_URL, params={"q": query})
        soup = self.soup(html)
        query_words = _query_words(query)
        items = soup.select("div.article, li.news-item")
        records: List[RawRecord] = []

        for item in items:
            title_tag = item.select_one("a")
            title = title_tag.get_text(strip=True) if title_tag else None
            if not title:
                continue
            snippet_tag = item.select_one("p")
            abstract = snippet_tag.get_text(" ", strip=True) if snippet_tag else ""
            if not _feed_item_matches(query_words, title, abstract):
                continue

            href = title_tag.get("href") if title_tag else None

            record = self.build_record(
                title,
                doc_type="NEWS",
                abstract=abstract,
                doc_url=href,
                pdf_url=None,
                doi_or_patent_id=None,
                publisher="ACM TechNews",
            )
            if record:
                records.append(record)
            if len(records) >= rows:
                break
        return records


class PhysOrgEngineeringScraper(BaseScraper):
    """Phys.org's engineering-news RSS feed - real, no key. Like ScienceDaily,
    this is a topic feed rather than a query endpoint, so items are filtered
    by term overlap with the query."""

    source_name = "Phys.org"
    FEED_URL = "https://phys.org/rss-feed/technology-news/engineering/"

    async def search(self, query: str, rows: int) -> List[RawRecord]:
        raw_xml = await self._get_text(self.FEED_URL)
        soup = self.soup(raw_xml, xml=True)
        query_words = _query_words(query)
        records: List[RawRecord] = []

        for item in soup.find_all("item"):
            title = item.title.get_text(strip=True) if item.title else None
            description = item.description.get_text(strip=True) if item.description else ""
            if not title or not _feed_item_matches(query_words, title, description):
                continue

            link = item.link.get_text(strip=True) if item.link else None
            pub_date = item.pubDate.get_text(strip=True) if item.pubDate else None

            record = self.build_record(
                title,
                doc_type="NEWS",
                year=self.extract_year(pub_date or ""),
                abstract=description,
                doc_url=link,
                pdf_url=None,
                doi_or_patent_id=None,
                publisher="Phys.org",
                published_at=pub_date,
            )
            if record:
                records.append(record)
            if len(records) >= rows:
                break
        return records


class TechXploreScraper(BaseScraper):
    """TechXplore (Science X network) - engineering, electronics, and
    nanotechnology research releases. Like ScienceDaily/Phys.org, this is a
    topic RSS feed rather than a query endpoint, so items are filtered by
    term overlap with the query."""

    source_name = "TechXplore"
    FEED_URL = "https://techxplore.com/rss-feed/"

    async def search(self, query: str, rows: int) -> List[RawRecord]:
        raw_xml = await self._get_text(self.FEED_URL)
        soup = self.soup(raw_xml, xml=True)
        query_words = _query_words(query)
        records: List[RawRecord] = []

        for item in soup.find_all("item"):
            title = item.title.get_text(strip=True) if item.title else None
            description = item.description.get_text(strip=True) if item.description else ""
            if not title or not _feed_item_matches(query_words, title, description):
                continue

            link = item.link.get_text(strip=True) if item.link else None
            pub_date = item.pubDate.get_text(strip=True) if item.pubDate else None

            record = self.build_record(
                title,
                doc_type="NEWS",
                year=self.extract_year(pub_date or ""),
                abstract=description,
                doc_url=link,
                pdf_url=None,
                doi_or_patent_id=None,
                publisher="TechXplore",
                published_at=pub_date,
            )
            if record:
                records.append(record)
            if len(records) >= rows:
                break
        return records


class TheEngineerUKScraper(BaseScraper):
    """The Engineer (UK) - technical engineering innovation and manufacturing
    news, via the site's WordPress-backed search results HTML."""

    source_name = "The Engineer UK"
    SEARCH_URL = "https://www.theengineer.co.uk/"

    async def search(self, query: str, rows: int) -> List[RawRecord]:
        html = await self._get_text(self.SEARCH_URL, params={"s": query})
        soup = self.soup(html)
        items = soup.select("article, div.post-item, li.search-result")[:rows]
        records: List[RawRecord] = []

        for item in items:
            title_tag = item.select_one("h2 a, h3 a, a.post-title")
            title = title_tag.get_text(strip=True) if title_tag else None
            if not title:
                continue
            href = title_tag.get("href") if title_tag else None
            doc_url = href if href and href.startswith("http") else (f"https://www.theengineer.co.uk{href}" if href else None)

            date_tag = item.select_one("time")
            published_at = date_tag.get("datetime") if date_tag and date_tag.get("datetime") else (date_tag.get_text(strip=True) if date_tag else None)

            snippet_tag = item.select_one("p, div.excerpt")
            abstract = snippet_tag.get_text(" ", strip=True) if snippet_tag else ""

            record = self.build_record(
                title,
                doc_type="NEWS",
                year=self.extract_year(published_at or ""),
                abstract=abstract,
                doc_url=doc_url,
                pdf_url=None,
                doi_or_patent_id=None,
                publisher="The Engineer",
                published_at=published_at,
            )
            if record:
                records.append(record)
        return records


class EurekAlertEngineeringScraper(BaseScraper):
    """EurekAlert! (AAAS) - peer-reviewed engineering news releases, scoped
    to the Engineering channel via the public site search HTML."""

    source_name = "EurekAlert Engineering"
    SEARCH_URL = "https://www.eurekalert.org/search"

    async def search(self, query: str, rows: int) -> List[RawRecord]:
        html = await self._get_text(self.SEARCH_URL, params={"keywords": query, "categories": "engineering"})
        soup = self.soup(html)
        items = soup.select("div.search-result-item, article.release-item")[:rows]
        records: List[RawRecord] = []

        for item in items:
            title_tag = item.select_one("a.release-link, h3 a, a")
            title = title_tag.get_text(strip=True) if title_tag else None
            if not title:
                continue
            href = title_tag.get("href") if title_tag else None
            doc_url = href if href and href.startswith("http") else (f"https://www.eurekalert.org{href}" if href else None)

            date_tag = item.select_one("time, span.release-date")
            published_at = date_tag.get("datetime") if date_tag and date_tag.get("datetime") else (date_tag.get_text(strip=True) if date_tag else None)

            snippet_tag = item.select_one("p, div.summary")
            abstract = snippet_tag.get_text(" ", strip=True) if snippet_tag else ""

            record = self.build_record(
                title,
                doc_type="NEWS",
                year=self.extract_year(published_at or ""),
                abstract=abstract,
                doc_url=doc_url,
                pdf_url=None,
                doi_or_patent_id=None,
                publisher="EurekAlert! (AAAS)",
                published_at=published_at,
            )
            if record:
                records.append(record)
        return records
