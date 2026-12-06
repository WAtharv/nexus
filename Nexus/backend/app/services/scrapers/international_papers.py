import json
import re
from typing import Any, Dict, List
from urllib.parse import quote

from app.services.scrapers.base import BaseScraper, RawRecord

CITATION_DIGITS_PATTERN = re.compile(r"[^\d]")
CITED_BY_PATTERN = re.compile(r"Cited by (\d+)")


class ArxivScraper(BaseScraper):
    """Official arXiv Atom API - reliable, no key required."""

    source_name = "arXiv"
    BASE_URL = "http://export.arxiv.org/api/query"

    async def search(self, query: str, rows: int) -> List[RawRecord]:
        raw_xml = await self._get_text(
            self.BASE_URL,
            params={"search_query": f"all:{query}", "start": 0, "max_results": rows},
        )
        soup = self.soup(raw_xml, xml=True)
        records: List[RawRecord] = []

        for entry in soup.find_all("entry"):
            title = entry.title.get_text(strip=True) if entry.title else None
            summary = entry.summary.get_text(strip=True) if entry.summary else ""
            authors = [
                a.find("name").get_text(strip=True)
                for a in entry.find_all("author")
                if a.find("name")
            ]
            published = entry.published.get_text(strip=True) if entry.published else ""
            doc_url = entry.id.get_text(strip=True) if entry.id else None

            pdf_url = None
            for link in entry.find_all("link"):
                if link.get("title") == "pdf" or link.get("type") == "application/pdf":
                    pdf_url = link.get("href")
                    break

            arxiv_id = doc_url.rsplit("/", 1)[-1] if doc_url else None

            record = self.build_record(
                title,
                authors=authors,
                year=self.extract_year(published),
                abstract=summary,
                doc_url=doc_url,
                pdf_url=pdf_url,
                doi_or_patent_id=arxiv_id,
            )
            if record:
                records.append(record)
        return records


class IEEEOpenScraper(BaseScraper):
    """IEEE Xplore's frontend search endpoint. Typically behind bot protection
    for unauthenticated scripted callers; wired for real use if reachable."""

    source_name = "IEEE Xplore"
    SEARCH_URL = "https://ieeexplore.ieee.org/rest/search"

    async def search(self, query: str, rows: int) -> List[RawRecord]:
        payload = await self._post_json(
            self.SEARCH_URL,
            json_body={"queryText": query, "highlight": True, "returnType": "SEARCH", "rowsPerPage": rows},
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
                f"https://ieeexplore.ieee.org/document/{article_number}"
                if article_number
                else item.get("htmlLink")
            )
            record = self.build_record(
                item.get("articleTitle"),
                authors=authors,
                year=self.safe_int(item.get("publicationYear")) or None,
                citations=item.get("citationCountPaper", 0),
                abstract=item.get("abstract", ""),
                doc_url=doc_url,
                pdf_url=item.get("pdfLink"),
                doi_or_patent_id=item.get("doi") or article_number,
            )
            if record:
                records.append(record)
        return records


class ACMOpenScraper(BaseScraper):
    """ACM Digital Library (Atypon platform) open search HTML."""

    source_name = "ACM Digital Library"
    SEARCH_URL = "https://dl.acm.org/action/doSearch"

    async def search(self, query: str, rows: int) -> List[RawRecord]:
        html = await self._get_text(self.SEARCH_URL, params={"AllField": query})
        soup = self.soup(html)
        items = soup.select("li.search__item")[:rows]
        records: List[RawRecord] = []

        for item in items:
            title_tag = item.select_one("h5.issue-item__title a") or item.select_one(".hlFld-Title a")
            title = title_tag.get_text(strip=True) if title_tag else None
            href = title_tag.get("href") if title_tag else None
            doc_url = f"https://dl.acm.org{href}" if href and href.startswith("/") else href

            authors = [
                a.get_text(strip=True)
                for a in item.select(".issue-item__author-content a, a.author-name")
                if a.get_text(strip=True)
            ]

            date_tag = item.select_one(".issue-item__detail")
            year = self.extract_year(date_tag.get_text(" ", strip=True) if date_tag else "")

            citation_tag = item.select_one(".citation")
            citations = (
                CITATION_DIGITS_PATTERN.sub("", citation_tag.get_text())
                if citation_tag
                else "0"
            )

            abstract_tag = item.select_one(".issue-item__abstract, .abstract")
            abstract = abstract_tag.get_text(" ", strip=True) if abstract_tag else ""

            record = self.build_record(
                title,
                authors=authors,
                year=year,
                citations=citations or 0,
                abstract=abstract,
                doc_url=doc_url,
                pdf_url=None,
                doi_or_patent_id=href,
            )
            if record:
                records.append(record)
        return records


class ScienceDirectScraper(BaseScraper):
    """ScienceDirect's search page is a client-rendered SPA; the server still
    embeds an SEO preloaded-state JSON blob, which this scraper walks defensively
    rather than assuming one fixed shape (Elsevier changes it without notice)."""

    source_name = "ScienceDirect"
    SEARCH_URL = "https://www.sciencedirect.com/search"

    async def search(self, query: str, rows: int) -> List[RawRecord]:
        html = await self._get_text(self.SEARCH_URL, params={"qs": query})
        soup = self.soup(html)
        state_script = soup.find("script", {"type": "application/json", "id": "preloaded-state"})
        if state_script is None:
            state_script = soup.find("script", string=re.compile("resultList"))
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
                authors=authors,
                year=self.extract_year(str(item.get("publicationDate", ""))),
                abstract=item.get("abstractText", ""),
                doc_url=doc_url,
                pdf_url=None,
                doi_or_patent_id=doi,
            )
            if record:
                records.append(record)
        return records

    @staticmethod
    def _find_result_list(state: Any) -> list:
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


class SpringerLinkOpenScraper(BaseScraper):
    """SpringerLink open search results HTML."""

    source_name = "SpringerLink"
    SEARCH_URL = "https://link.springer.com/search"

    async def search(self, query: str, rows: int) -> List[RawRecord]:
        html = await self._get_text(
            self.SEARCH_URL,
            params={"query": query, "facet-content-type": "Article"},
        )
        soup = self.soup(html)
        items = soup.select("li.test-result-item, li.content-item-list__item")[:rows]
        records: List[RawRecord] = []

        for item in items:
            title_tag = item.select_one("a.title, h2 a")
            title = title_tag.get_text(strip=True) if title_tag else None
            href = title_tag.get("href") if title_tag else None
            doc_url = href if href and href.startswith("http") else (f"https://link.springer.com{href}" if href else None)

            authors_tag = item.select_one(".authors, span.authors")
            authors = [
                a.strip()
                for a in (authors_tag.get_text(",", strip=True).split(",") if authors_tag else [])
                if a.strip()
            ]

            date_tag = item.select_one(".cover-date, span.cover-date")
            year = self.extract_year(date_tag.get_text(strip=True) if date_tag else "")

            snippet_tag = item.select_one(".snippet-content, p.snippet")
            abstract = snippet_tag.get_text(" ", strip=True) if snippet_tag else ""

            record = self.build_record(
                title,
                authors=authors,
                year=year,
                abstract=abstract,
                doc_url=doc_url,
                pdf_url=None,
                doi_or_patent_id=href,
            )
            if record:
                records.append(record)
        return records


class DBLPScraper(BaseScraper):
    """Official DBLP computer-science bibliography JSON API - reliable, no key."""

    source_name = "DBLP"
    SEARCH_URL = "https://dblp.org/search/publ/api"

    async def search(self, query: str, rows: int) -> List[RawRecord]:
        payload = await self._get_json(
            self.SEARCH_URL,
            params={"q": query, "format": "json", "h": rows},
        )
        hits = payload.get("result", {}).get("hits", {}).get("hit", []) or []
        records: List[RawRecord] = []

        for hit in hits:
            info = hit.get("info", {})
            author_field = (info.get("authors") or {}).get("author", [])
            if isinstance(author_field, dict):
                author_field = [author_field]
            authors = [a.get("text", "") if isinstance(a, dict) else str(a) for a in author_field]

            ee = info.get("ee") or ""
            record = self.build_record(
                info.get("title"),
                authors=authors,
                year=self.safe_int(info.get("year")) or None,
                abstract="",
                doc_url=info.get("url") or ee or None,
                pdf_url=ee if ee.lower().endswith(".pdf") else None,
                doi_or_patent_id=info.get("doi"),
            )
            if record:
                records.append(record)
        return records


class CrossrefScraper(BaseScraper):
    """Official CrossRef Works API (open polite pool) - reliable, no key."""

    source_name = "Crossref"
    SEARCH_URL = "https://api.crossref.org/works"

    async def search(self, query: str, rows: int) -> List[RawRecord]:
        payload = await self._get_json(
            self.SEARCH_URL,
            params={
                "query": query,
                "rows": rows,
                "select": "title,author,published,DOI,is-referenced-by-count,URL,abstract",
            },
            headers={"User-Agent": "RamanLinkEng/1.0 (mailto:research@ramanlink-eng.local)"},
        )
        items = payload.get("message", {}).get("items", []) if isinstance(payload, dict) else []
        records: List[RawRecord] = []

        for item in items:
            title_list = item.get("title") or []
            title = title_list[0] if title_list else None

            authors = []
            for author in item.get("author", []) or []:
                full_name = f"{author.get('given', '')} {author.get('family', '')}".strip()
                if full_name:
                    authors.append(full_name)

            date_parts = (item.get("published") or {}).get("date-parts", [[]])
            year = date_parts[0][0] if date_parts and date_parts[0] else None

            record = self.build_record(
                title,
                authors=authors,
                year=year,
                citations=item.get("is-referenced-by-count", 0),
                abstract=item.get("abstract", ""),
                doc_url=item.get("URL"),
                pdf_url=None,
                doi_or_patent_id=item.get("DOI"),
            )
            if record:
                records.append(record)
        return records


class DOAJScraper(BaseScraper):
    """Official Directory of Open Access Journals API - reliable, no key."""

    source_name = "DOAJ"
    SEARCH_URL_TEMPLATE = "https://doaj.org/api/search/articles/{query}"

    async def search(self, query: str, rows: int) -> List[RawRecord]:
        url = self.SEARCH_URL_TEMPLATE.format(query=quote(query, safe=""))
        payload = await self._get_json(url, params={"pageSize": rows})
        results = payload.get("results", []) if isinstance(payload, dict) else []
        records: List[RawRecord] = []

        for item in results[:rows]:
            bibjson = item.get("bibjson", {})
            authors = [a.get("name", "") for a in bibjson.get("author", []) if a.get("name")]

            links = bibjson.get("link", []) or []
            doc_url = next((link.get("url") for link in links if link.get("type") == "fulltext"), None)

            identifiers = bibjson.get("identifier", []) or []
            doi = next((ident.get("id") for ident in identifiers if ident.get("type") == "doi"), None)

            record = self.build_record(
                bibjson.get("title"),
                authors=authors,
                year=self.safe_int(bibjson.get("year")) or None,
                abstract=bibjson.get("abstract", ""),
                doc_url=doc_url,
                pdf_url=None,
                doi_or_patent_id=doi,
            )
            if record:
                records.append(record)
        return records


class OpenAlexScraper(BaseScraper):
    """OpenAlex Works API - fully open research graph, no key required."""

    source_name = "OpenAlex"
    SEARCH_URL = "https://api.openalex.org/works"

    @staticmethod
    def _reconstruct_abstract(inverted_index: Dict[str, List[int]]) -> str:
        """OpenAlex ships abstracts as {word: [positions]} to sidestep
        publisher copyright on the running text - this rebuilds the sentence."""
        if not inverted_index:
            return ""
        positions: Dict[int, str] = {}
        for word, indices in inverted_index.items():
            for index in indices:
                positions[index] = word
        return " ".join(positions[i] for i in sorted(positions))

    async def search(self, query: str, rows: int) -> List[RawRecord]:
        payload = await self._get_json(
            self.SEARCH_URL,
            params={"search": query, "per_page": rows, "mailto": "research@ramanlink-eng.local"},
        )
        results = payload.get("results", []) if isinstance(payload, dict) else []
        records: List[RawRecord] = []

        for item in results[:rows]:
            authors = [
                (a.get("author") or {}).get("display_name", "")
                for a in item.get("authorships", []) or []
                if (a.get("author") or {}).get("display_name")
            ]
            doi = (item.get("doi") or "").replace("https://doi.org/", "") or None
            location = item.get("primary_location") or {}
            oa = item.get("open_access") or {}

            record = self.build_record(
                item.get("title"),
                authors=authors,
                year=item.get("publication_year"),
                citations=item.get("cited_by_count", 0),
                abstract=self._reconstruct_abstract(item.get("abstract_inverted_index") or {}),
                doc_url=location.get("landing_page_url") or item.get("id"),
                pdf_url=oa.get("oa_url"),
                doi_or_patent_id=doi,
            )
            if record:
                records.append(record)
        return records


class SemanticScholarScraper(BaseScraper):
    """Semantic Scholar Graph API - open unauthenticated tier, no key required."""

    source_name = "Semantic Scholar"
    SEARCH_URL = "https://api.semanticscholar.org/graph/v1/paper/search"

    async def search(self, query: str, rows: int) -> List[RawRecord]:
        payload = await self._get_json(
            self.SEARCH_URL,
            params={
                "query": query,
                "limit": rows,
                "fields": "title,abstract,year,authors,citationCount,externalIds,openAccessPdf,url",
            },
        )
        items = payload.get("data", []) if isinstance(payload, dict) else []
        records: List[RawRecord] = []

        for item in items[:rows]:
            authors = [a.get("name", "") for a in item.get("authors", []) or [] if a.get("name")]
            external_ids = item.get("externalIds") or {}
            open_access_pdf = item.get("openAccessPdf") or {}

            record = self.build_record(
                item.get("title"),
                authors=authors,
                year=item.get("year"),
                citations=item.get("citationCount", 0),
                abstract=item.get("abstract") or "",
                doc_url=item.get("url"),
                pdf_url=open_access_pdf.get("url"),
                doi_or_patent_id=external_ids.get("DOI"),
            )
            if record:
                records.append(record)
        return records


class WileyOpenScraper(BaseScraper):
    """Wiley Online Library open engineering collection search HTML."""

    source_name = "Wiley Online Library"
    SEARCH_URL = "https://onlinelibrary.wiley.com/action/doSearch"

    async def search(self, query: str, rows: int) -> List[RawRecord]:
        html = await self._get_text(self.SEARCH_URL, params={"AllField": query})
        soup = self.soup(html)
        items = soup.select("div.issue-item, li.searchResultItem")[:rows]
        records: List[RawRecord] = []

        for item in items:
            title_tag = item.select_one("a.issue-item__title, a.publication_title")
            title = title_tag.get_text(strip=True) if title_tag else None
            href = title_tag.get("href") if title_tag else None
            doc_url = f"https://onlinelibrary.wiley.com{href}" if href and href.startswith("/") else href

            authors = [
                a.get_text(strip=True)
                for a in item.select(".author-name, .accordion-tabbed__content a")
                if a.get_text(strip=True)
            ]

            date_tag = item.select_one(".epub-date, .ePubDate")
            year = self.extract_year(date_tag.get_text(strip=True) if date_tag else "")

            record = self.build_record(
                title,
                authors=authors,
                year=year,
                abstract="",
                doc_url=doc_url,
                pdf_url=None,
                doi_or_patent_id=href,
            )
            if record:
                records.append(record)
        return records


class PLOSScraper(BaseScraper):
    """PLOS Search API (Solr-backed) - fully open, no key required."""

    source_name = "PLOS ONE"
    SEARCH_URL = "https://api.plos.org/search"

    async def search(self, query: str, rows: int) -> List[RawRecord]:
        payload = await self._get_json(
            self.SEARCH_URL,
            params={"q": f"everything:{query}", "rows": rows, "wt": "json"},
        )
        docs = (payload.get("response") or {}).get("docs", []) if isinstance(payload, dict) else []
        records: List[RawRecord] = []

        for doc in docs[:rows]:
            doi = doc.get("id")
            abstract_field = doc.get("abstract") or []
            abstract = abstract_field[0] if isinstance(abstract_field, list) and abstract_field else ""

            record = self.build_record(
                doc.get("title_display"),
                authors=doc.get("author_display", []) or [],
                year=self.extract_year(doc.get("publication_date", "")),
                abstract=abstract,
                doc_url=f"https://doi.org/{doi}" if doi else None,
                pdf_url=None,
                doi_or_patent_id=doi,
            )
            if record:
                records.append(record)
        return records


class MDPIScraper(BaseScraper):
    """MDPI Applied Sciences / engineering journals open search HTML."""

    source_name = "MDPI"
    SEARCH_URL = "https://www.mdpi.com/search"

    async def search(self, query: str, rows: int) -> List[RawRecord]:
        html = await self._get_text(self.SEARCH_URL, params={"q": query})
        soup = self.soup(html)
        items = soup.select("div.article-item, article.generic-item")[:rows]
        records: List[RawRecord] = []

        for item in items:
            title_tag = item.select_one("a.title-link, .title-link")
            title = title_tag.get_text(strip=True) if title_tag else None
            href = title_tag.get("href") if title_tag else None
            doc_url = f"https://www.mdpi.com{href}" if href and href.startswith("/") else href

            authors_tag = item.select_one(".authors")
            authors = [
                a.strip()
                for a in (authors_tag.get_text(",", strip=True).split(",") if authors_tag else [])
                if a.strip()
            ]

            date_tag = item.select_one(".color-grey-dark, .pubdate")
            year = self.extract_year(date_tag.get_text(strip=True) if date_tag else "")

            abstract_tag = item.select_one(".abstract-full, .art-abstract")
            abstract = abstract_tag.get_text(" ", strip=True) if abstract_tag else ""

            record = self.build_record(
                title,
                authors=authors,
                year=year,
                abstract=abstract,
                doc_url=doc_url,
                pdf_url=f"{doc_url}/pdf" if doc_url else None,
                doi_or_patent_id=href,
            )
            if record:
                records.append(record)
        return records


class COREScraper(BaseScraper):
    """CORE UK open repository aggregator - public search results HTML
    (the v3 JSON API requires a key; the search UI does not)."""

    source_name = "CORE UK"
    SEARCH_URL = "https://core.ac.uk/search"

    async def search(self, query: str, rows: int) -> List[RawRecord]:
        html = await self._get_text(self.SEARCH_URL, params={"q": query})
        soup = self.soup(html)
        items = soup.select("div.search-result, li.search-result-item")[:rows]
        records: List[RawRecord] = []

        for item in items:
            title_tag = item.select_one("a.search-result-title, h3 a")
            title = title_tag.get_text(strip=True) if title_tag else None
            href = title_tag.get("href") if title_tag else None
            doc_url = f"https://core.ac.uk{href}" if href and href.startswith("/") else href

            authors_tag = item.select_one(".authors, .search-result-authors")
            authors = [
                a.strip()
                for a in (authors_tag.get_text(",", strip=True).split(",") if authors_tag else [])
                if a.strip()
            ]

            date_tag = item.select_one(".year, .search-result-year")
            year = self.extract_year(date_tag.get_text(strip=True) if date_tag else "")

            snippet_tag = item.select_one(".abstract, .search-result-description")
            abstract = snippet_tag.get_text(" ", strip=True) if snippet_tag else ""

            record = self.build_record(
                title,
                authors=authors,
                year=year,
                abstract=abstract,
                doc_url=doc_url,
                pdf_url=None,
                doi_or_patent_id=href,
            )
            if record:
                records.append(record)
        return records


class OpenAIREScraper(BaseScraper):
    """OpenAIRE Research Graph public API - open, no key required."""

    source_name = "OpenAIRE"
    SEARCH_URL = "https://api.openaire.eu/search/publications"

    async def search(self, query: str, rows: int) -> List[RawRecord]:
        raw_xml = await self._get_text(
            self.SEARCH_URL, params={"keywords": query, "size": rows, "format": "xml"}
        )
        soup = self.soup(raw_xml, xml=True)
        records: List[RawRecord] = []

        for result in soup.find_all("result")[:rows]:
            metadata = result.find("metadata")
            if metadata is None:
                continue
            title_tag = metadata.find("title")
            title = title_tag.get_text(strip=True) if title_tag else None

            authors = [
                creator.get_text(strip=True)
                for creator in metadata.find_all("creator")
                if creator.get_text(strip=True)
            ]

            date_tag = metadata.find("dateofacceptance")
            year = self.extract_year(date_tag.get_text(strip=True) if date_tag else "")

            description_tag = metadata.find("description")
            abstract = description_tag.get_text(" ", strip=True) if description_tag else ""

            url_tag = metadata.find("url")
            doc_url = url_tag.get_text(strip=True) if url_tag else None

            pid_tag = metadata.find("pid", attrs={"classid": "doi"}) or metadata.find("pid")
            doi = pid_tag.get_text(strip=True) if pid_tag else None

            record = self.build_record(
                title,
                authors=authors,
                year=year,
                abstract=abstract,
                doc_url=doc_url,
                pdf_url=None,
                doi_or_patent_id=doi,
            )
            if record:
                records.append(record)
        return records


class GoogleScholarScraper(BaseScraper):
    """Google Scholar - mines public result snippets from the classic HTML
    search page (no API key; Scholar has never offered an open one).

    Scholar aggressively rate-limits and CAPTCHA-gates scripted traffic, so
    in practice this frequently degrades (via safe_search) to an empty list
    rather than a populated one - it still issues a real request and parses
    whatever result blocks are present: title, publication year, author/venue
    byline, snippet, direct PDF link, and citation count.
    """

    source_name = "Google Scholar"
    SEARCH_URL = "https://scholar.google.com/scholar"

    async def search(self, query: str, rows: int) -> List[RawRecord]:
        html = await self._get_text(self.SEARCH_URL, params={"q": query, "hl": "en", "num": rows})
        soup = self.soup(html)
        items = soup.select("div.gs_r.gs_or.gs_scl, div.gs_ri")[:rows]
        records: List[RawRecord] = []

        for item in items:
            title_tag = item.select_one("h3.gs_rt a") or item.select_one("h3.gs_rt")
            title = title_tag.get_text(strip=True) if title_tag else None
            if not title:
                continue
            doc_url = title_tag.get("href") if title_tag and title_tag.name == "a" else None

            # The byline reads like "A Author, B Coauthor - Journal Name, 2022 - publisher.com".
            byline_tag = item.select_one("div.gs_a")
            byline = byline_tag.get_text(" ", strip=True) if byline_tag else ""
            authors_segment = byline.split(" - ")[0] if byline else ""
            authors = [a.strip() for a in authors_segment.split(",") if a.strip() and "…" not in a]
            year = self.extract_year(byline)

            snippet_tag = item.select_one("div.gs_rs")
            abstract = snippet_tag.get_text(" ", strip=True) if snippet_tag else ""

            pdf_tag = item.select_one("div.gs_or_ggsm a, div.gs_ggsd a")
            pdf_url = pdf_tag.get("href") if pdf_tag else None

            citations = 0
            for link in item.select("div.gs_fl a"):
                match = CITED_BY_PATTERN.search(link.get_text(strip=True))
                if match:
                    citations = int(match.group(1))
                    break

            record = self.build_record(
                title,
                authors=authors,
                year=year,
                citations=citations,
                abstract=abstract,
                doc_url=doc_url,
                pdf_url=pdf_url,
                doi_or_patent_id=doc_url,
            )
            if record:
                records.append(record)
        return records
