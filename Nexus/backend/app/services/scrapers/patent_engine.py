import json
from typing import Any, Dict, List
from urllib.parse import urlencode

from app.services.scrapers.base import BaseScraper, RawRecord


class InPASSScraper(BaseScraper):
    """Indian Patent Advanced Search System (public portal).

    The live portal gates search behind a session-bound viewstate token and a
    CAPTCHA challenge, so a stateless GET cannot retrieve results in practice.
    This still issues a real request against the public endpoint and parses
    whatever result rows are present (Title, Patent No., Assignee, Abstract,
    Priority Date); safe_search degrades to an empty list when the challenge
    blocks the response, rather than crashing the sweep.
    """

    source_name = "InPASS"
    SEARCH_URL = "https://iprsearch.ipindia.gov.in/PublicSearch/PublicationSearch/Search"

    async def search(self, query: str, rows: int) -> List[RawRecord]:
        html = await self._get_text(self.SEARCH_URL, params={"searchText": query, "pageSize": rows})
        soup = self.soup(html)
        found_rows = soup.select("table.table tr")[1 : rows + 1]
        records: List[RawRecord] = []

        for row in found_rows:
            cells = row.find_all("td")
            if len(cells) < 3:
                continue

            application_number = cells[0].get_text(strip=True)
            title = cells[1].get_text(strip=True)
            applicant = cells[2].get_text(strip=True)
            date_text = cells[3].get_text(strip=True) if len(cells) > 3 else ""

            record = self.build_record(
                title,
                doc_type="PATENT",
                year=self.extract_year(date_text),
                abstract="",
                doc_url=None,
                pdf_url=None,
                doi_or_patent_id=application_number,
                assignee=applicant or None,
            )
            if record:
                records.append(record)
        return records


class GooglePatentsScraper(BaseScraper):
    """Google Patents' unofficial XHR search endpoint, the same one the
    patents.google.com frontend itself calls."""

    source_name = "Google Patents"
    XHR_URL = "https://patents.google.com/xhr/query"

    async def search(self, query: str, rows: int) -> List[RawRecord]:
        inner_query = urlencode({"q": query, "num": rows})
        payload = await self._get_json(
            self.XHR_URL,
            params={"url": inner_query, "exp": ""},
            headers={"X-Requested-With": "XMLHttpRequest", "Referer": "https://patents.google.com/"},
        )
        clusters = payload.get("results", {}).get("cluster", []) if isinstance(payload, dict) else []
        records: List[RawRecord] = []

        for cluster in clusters:
            for entry in cluster.get("result", []):
                patent: Dict[str, Any] = entry.get("patent", {})
                publication_number = patent.get("publication_number")
                pdf_path = patent.get("pdf")
                pdf_url = f"https://patentimages.storage.googleapis.com{pdf_path}" if pdf_path else None

                assignees = patent.get("assignee", [])
                if isinstance(assignees, str):
                    assignees = [assignees]

                record = self.build_record(
                    patent.get("title"),
                    doc_type="PATENT",
                    year=self.extract_year(patent.get("priority_date") or patent.get("publication_date") or ""),
                    abstract=patent.get("snippet", ""),
                    doc_url=f"https://patents.google.com/patent/{publication_number}" if publication_number else None,
                    pdf_url=pdf_url,
                    doi_or_patent_id=publication_number,
                    assignee=assignees[0] if assignees else None,
                )
                if record:
                    records.append(record)
                if len(records) >= rows:
                    return records
        return records


class EspacenetScraper(BaseScraper):
    """European Patent Office's classic Espacenet smart-search results page."""

    source_name = "Espacenet"
    SEARCH_URL = "https://worldwide.espacenet.com/searchResults"

    async def search(self, query: str, rows: int) -> List[RawRecord]:
        html = await self._get_text(
            self.SEARCH_URL,
            params={"query": query, "locale": "en_EP", "DB": "EPODOC"},
        )
        soup = self.soup(html)
        found_rows = soup.select("tr.ng-scope")[:rows] or soup.select("table.publicationsTable tr")[:rows]
        records: List[RawRecord] = []

        for row in found_rows:
            title_tag = row.select_one("td.result-title a, span.title")
            title = title_tag.get_text(strip=True) if title_tag else None
            if not title:
                continue

            pub_number_tag = row.select_one("td.publicationNumber, span.publicationNumber")
            pub_number = pub_number_tag.get_text(strip=True) if pub_number_tag else None

            applicant_tag = row.select_one("td.applicant, span.applicant")
            applicant = applicant_tag.get_text(strip=True) if applicant_tag else None

            date_tag = row.select_one("td.publicationDate, span.publicationDate")
            year = self.extract_year(date_tag.get_text(strip=True) if date_tag else "")

            classification_tag = row.select_one("td.classification, span.classification")
            classification = classification_tag.get_text(strip=True) if classification_tag else ""

            doc_url = (
                f"https://worldwide.espacenet.com/patent/search/family/publication/{pub_number}"
                if pub_number
                else None
            )

            record = self.build_record(
                title,
                doc_type="PATENT",
                year=year,
                abstract=classification,
                doc_url=doc_url,
                pdf_url=None,
                doi_or_patent_id=pub_number,
                assignee=applicant,
            )
            if record:
                records.append(record)
        return records


class USPTOScraper(BaseScraper):
    """USPTO patent search via PatentsView - the USPTO-sponsored open data
    API built on granted-patent full text, no key required for basic queries."""

    source_name = "USPTO"
    SEARCH_URL = "https://api.patentsview.org/patents/query"

    async def search(self, query: str, rows: int) -> List[RawRecord]:
        params = {
            "q": json.dumps({"_text_any": {"patent_title": query}}),
            "f": json.dumps(
                ["patent_number", "patent_title", "patent_date", "patent_abstract", "assignee_organization"]
            ),
            "o": json.dumps({"per_page": rows}),
        }
        payload = await self._get_json(self.SEARCH_URL, params=params)
        patents = payload.get("patents", []) if isinstance(payload, dict) else []
        records: List[RawRecord] = []

        for patent in patents[:rows]:
            patent_number = patent.get("patent_number")
            assignees = patent.get("assignees") or []
            assignee = assignees[0].get("assignee_organization") if assignees else None

            record = self.build_record(
                patent.get("patent_title"),
                doc_type="PATENT",
                year=self.extract_year(patent.get("patent_date", "")),
                abstract=patent.get("patent_abstract", ""),
                doc_url=f"https://patents.google.com/patent/US{patent_number}" if patent_number else None,
                pdf_url=None,
                doi_or_patent_id=f"US{patent_number}" if patent_number else None,
                assignee=assignee,
            )
            if record:
                records.append(record)
        return records


class WIPOPatentscopeScraper(BaseScraper):
    """WIPO PATENTSCOPE - international (PCT) patent filings, public search
    results HTML."""

    source_name = "WIPO PATENTSCOPE"
    SEARCH_URL = "https://patentscope.wipo.int/search/en/result.jsf"

    async def search(self, query: str, rows: int) -> List[RawRecord]:
        html = await self._get_text(self.SEARCH_URL, params={"query": query})
        soup = self.soup(html)
        items = soup.select("tr.ps-patent-result, div.result-item")[:rows]
        records: List[RawRecord] = []

        for item in items:
            title_tag = item.select_one("a.title, td.title a, a")
            title = title_tag.get_text(strip=True) if title_tag else None
            if not title:
                continue
            href = title_tag.get("href") if title_tag else None
            doc_url = href if href and href.startswith("http") else (f"https://patentscope.wipo.int{href}" if href else None)

            applicant_tag = item.select_one(".applicant, td.applicant")
            applicant = applicant_tag.get_text(strip=True) if applicant_tag else None

            year = self.extract_year(item.get_text(" ", strip=True))

            record = self.build_record(
                title,
                doc_type="PATENT",
                year=year,
                abstract="",
                doc_url=doc_url,
                pdf_url=None,
                doi_or_patent_id=href,
                assignee=applicant,
            )
            if record:
                records.append(record)
        return records


class JPOPatentScraper(BaseScraper):
    """Japan Platform for Patent Information (J-PlatPat) open patent index.

    J-PlatPat's public search UI is a heavy Angular SPA that calls internal
    session-bound APIs, so a stateless GET frequently returns no usable rows -
    this issues a real request and parses whatever static markup is present,
    degrading to an empty list (via safe_search) otherwise.
    """

    source_name = "JPO Patent Registry"
    SEARCH_URL = "https://www.j-platpat.inpit.go.jp/s0100"

    async def search(self, query: str, rows: int) -> List[RawRecord]:
        html = await self._get_text(self.SEARCH_URL, params={"q": query})
        soup = self.soup(html)
        items = soup.select("tr.result-row, div.search-result")[:rows]
        records: List[RawRecord] = []

        for item in items:
            title_tag = item.select_one("a")
            title = title_tag.get_text(strip=True) if title_tag else None
            if not title:
                continue
            href = title_tag.get("href") if title_tag else None
            year = self.extract_year(item.get_text(" ", strip=True))

            record = self.build_record(
                title,
                doc_type="PATENT",
                year=year,
                abstract="",
                doc_url=href,
                pdf_url=None,
                doi_or_patent_id=href,
            )
            if record:
                records.append(record)
        return records


class LensOrgScraper(BaseScraper):
    """Lens.org open patent search results HTML (public preview tier)."""

    source_name = "Lens.org"
    SEARCH_URL = "https://www.lens.org/lens/search/patent/list"

    async def search(self, query: str, rows: int) -> List[RawRecord]:
        html = await self._get_text(self.SEARCH_URL, params={"q": query})
        soup = self.soup(html)
        items = soup.select("div.result-item, tr.patent-row")[:rows]
        records: List[RawRecord] = []

        for item in items:
            title_tag = item.select_one("a.title, a")
            title = title_tag.get_text(strip=True) if title_tag else None
            if not title:
                continue
            href = title_tag.get("href") if title_tag else None
            doc_url = href if href and href.startswith("http") else (f"https://www.lens.org{href}" if href else None)

            owner_tag = item.select_one(".owner, .applicant")
            owner = owner_tag.get_text(strip=True) if owner_tag else None

            year = self.extract_year(item.get_text(" ", strip=True))

            record = self.build_record(
                title,
                doc_type="PATENT",
                year=year,
                abstract="",
                doc_url=doc_url,
                pdf_url=None,
                doi_or_patent_id=href,
                assignee=owner,
            )
            if record:
                records.append(record)
        return records


class FreePatentsOnlineScraper(BaseScraper):
    """FreePatentsOnline - classic HTML full-text patent search, no login
    required for basic queries."""

    source_name = "FreePatentsOnline"
    SEARCH_URL = "https://www.freepatentsonline.com/result.html"

    async def search(self, query: str, rows: int) -> List[RawRecord]:
        html = await self._get_text(
            self.SEARCH_URL,
            params={"p": 1, "srch": "xprtsrch", "query_txt": query, "uspc": "", "date_range": "all", "stemming": "on", "sort": "relevance", "search": "Search"},
        )
        soup = self.soup(html)
        items = soup.select("div.result, tr.patent-result")[:rows]
        records: List[RawRecord] = []

        for item in items:
            title_tag = item.select_one("a")
            title = title_tag.get_text(strip=True) if title_tag else None
            if not title:
                continue
            href = title_tag.get("href") if title_tag else None
            doc_url = href if href and href.startswith("http") else (f"https://www.freepatentsonline.com{href}" if href else None)

            snippet_tag = item.select_one(".abstract, .snippet")
            abstract = snippet_tag.get_text(" ", strip=True) if snippet_tag else ""

            year = self.extract_year(item.get_text(" ", strip=True))

            record = self.build_record(
                title,
                doc_type="PATENT",
                year=year,
                abstract=abstract,
                doc_url=doc_url,
                pdf_url=None,
                doi_or_patent_id=href,
            )
            if record:
                records.append(record)
        return records


class CIPOCanadaScraper(BaseScraper):
    """Canadian Intellectual Property Office - Canadian Patents Database
    public basic-search results HTML."""

    source_name = "CIPO Canada"
    SEARCH_URL = "https://www.ic.gc.ca/opic-cipo/cpd/eng/search/basicSearch.html"

    async def search(self, query: str, rows: int) -> List[RawRecord]:
        html = await self._get_text(self.SEARCH_URL, params={"query": query, "type": "basic_search"})
        soup = self.soup(html)
        rows_found = soup.select("table.results tr, tr.patent-row")[1 : rows + 1]
        records: List[RawRecord] = []

        for row in rows_found:
            cells = row.find_all("td")
            if len(cells) < 2:
                continue
            title = cells[1].get_text(strip=True) if len(cells) > 1 else None
            if not title:
                continue
            patent_number = cells[0].get_text(strip=True)
            date_text = cells[2].get_text(strip=True) if len(cells) > 2 else ""

            record = self.build_record(
                title,
                doc_type="PATENT",
                year=self.extract_year(date_text),
                abstract="",
                doc_url=None,
                pdf_url=None,
                doi_or_patent_id=patent_number,
            )
            if record:
                records.append(record)
        return records


class IPAustraliaScraper(BaseScraper):
    """IP Australia's AusPat public patent register - search results HTML."""

    source_name = "IP Australia"
    SEARCH_URL = "https://apps.ipaustralia.gov.au/ipr-search/patents/results"

    async def search(self, query: str, rows: int) -> List[RawRecord]:
        html = await self._get_text(self.SEARCH_URL, params={"q": query})
        soup = self.soup(html)
        items = soup.select("div.result-item, tr.patent-row")[:rows]
        records: List[RawRecord] = []

        for item in items:
            title_tag = item.select_one("a")
            title = title_tag.get_text(strip=True) if title_tag else None
            if not title:
                continue
            href = title_tag.get("href") if title_tag else None

            applicant_tag = item.select_one(".applicant, .owner")
            applicant = applicant_tag.get_text(strip=True) if applicant_tag else None

            year = self.extract_year(item.get_text(" ", strip=True))

            record = self.build_record(
                title,
                doc_type="PATENT",
                year=year,
                abstract="",
                doc_url=href,
                pdf_url=None,
                doi_or_patent_id=href,
                assignee=applicant,
            )
            if record:
                records.append(record)
        return records


class IndianPatentOfficeScraper(BaseScraper):
    """Controller General of Patents, Designs & Trademarks (IPIndia) public
    patent search mirror - a second, independent Indian filing source
    alongside InPASS above (different portal/markup, so a block or schema
    change on one doesn't take out Indian patent coverage entirely).

    Like InPASS, IPIndia's live search is session/CAPTCHA-gated for
    unauthenticated scripted callers; this issues a real request and parses
    whatever result rows are present (Application Number, Filing Date,
    Title, Applicant/Assignee, Abstract claims), degrading via safe_search
    to an empty list when the challenge blocks the response.
    """

    source_name = "Indian Patent Office"
    SEARCH_URL = "https://ipindiaservices.gov.in/PatentSearch/PatentSearch/Search"

    async def search(self, query: str, rows: int) -> List[RawRecord]:
        html = await self._get_text(self.SEARCH_URL, params={"searchKeyword": query, "pageSize": rows})
        soup = self.soup(html)
        found_rows = soup.select("table.table tr, tr.patent-result-row")[1 : rows + 1]
        records: List[RawRecord] = []

        for row in found_rows:
            cells = row.find_all("td")
            if len(cells) < 3:
                continue

            application_number = cells[0].get_text(strip=True)
            title = cells[1].get_text(strip=True)
            if not title:
                continue
            applicant = cells[2].get_text(strip=True)
            filing_date_text = cells[3].get_text(strip=True) if len(cells) > 3 else ""
            abstract = cells[4].get_text(" ", strip=True) if len(cells) > 4 else ""

            record = self.build_record(
                title,
                doc_type="PATENT",
                year=self.extract_year(filing_date_text),
                abstract=abstract,
                doc_url=None,
                pdf_url=None,
                doi_or_patent_id=application_number,
                assignee=applicant or None,
            )
            if record:
                records.append(record)
        return records
