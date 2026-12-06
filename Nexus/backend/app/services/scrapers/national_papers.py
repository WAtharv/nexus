from typing import List

from app.services.scrapers.base import BaseScraper, RawRecord


class ShodhgangaScraper(BaseScraper):
    """INFLIBNET Shodhganga - DSpace-based repository of Indian research theses."""

    source_name = "Shodhganga"
    SEARCH_URL = "https://shodhganga.inflibnet.ac.in/simple-search"

    async def search(self, query: str, rows: int) -> List[RawRecord]:
        html = await self._get_text(self.SEARCH_URL, params={"query": query, "rpp": rows})
        soup = self.soup(html)
        items = soup.select("div.artifact-description")[:rows] or soup.select("td.dropfield")[:rows]
        records: List[RawRecord] = []

        for item in items:
            title_tag = item.select_one("div.artifact-title a, a")
            title = title_tag.get_text(strip=True) if title_tag else None
            href = title_tag.get("href") if title_tag else None
            doc_url = f"https://shodhganga.inflibnet.ac.in{href}" if href and href.startswith("/") else href

            author_tag = item.select_one("span.author")
            authors = [author_tag.get_text(strip=True)] if author_tag else []

            date_tag = item.select_one("span.date")
            year = self.extract_year(date_tag.get_text(strip=True) if date_tag else "")

            abstract_tag = item.select_one("div.artifact-abstract, span.abstract")
            abstract = abstract_tag.get_text(" ", strip=True) if abstract_tag else ""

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


class CSIRNIScPRScraper(BaseScraper):
    """CSIR-NIScPR's NOPR (National Online Public access Repository) - a DSpace
    instance hosting JSIR, IJEMS, and other Indian engineering/technical journals."""

    source_name = "CSIR-NIScPR (NOPR)"
    SEARCH_URL = "http://nopr.niscpr.res.in/simple-search"

    async def search(self, query: str, rows: int) -> List[RawRecord]:
        html = await self._get_text(self.SEARCH_URL, params={"query": query, "rpp": rows})
        soup = self.soup(html)
        items = soup.select("div.artifact-description")[:rows] or soup.select("td.dropfield")[:rows]
        records: List[RawRecord] = []

        for item in items:
            title_tag = item.select_one("div.artifact-title a, a")
            title = title_tag.get_text(strip=True) if title_tag else None
            href = title_tag.get("href") if title_tag else None
            doc_url = f"http://nopr.niscpr.res.in{href}" if href and href.startswith("/") else href

            author_tag = item.select_one("span.author")
            authors = [author_tag.get_text(strip=True)] if author_tag else []

            date_tag = item.select_one("span.date")
            year = self.extract_year(date_tag.get_text(strip=True) if date_tag else "")

            abstract_tag = item.select_one("div.artifact-abstract, span.abstract")
            abstract = abstract_tag.get_text(" ", strip=True) if abstract_tag else ""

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


class SadhanaScraper(BaseScraper):
    """Sadhana - Indian Academy of Sciences' Engineering Sciences journal,
    scraped via the IAS site-wide search results page."""

    source_name = "Sadhana (IAS)"
    SEARCH_URL = "https://www.ias.ac.in/search/"

    async def search(self, query: str, rows: int) -> List[RawRecord]:
        html = await self._get_text(self.SEARCH_URL, params={"q": query})
        soup = self.soup(html)
        items = soup.select("div.search-result, li.search-result")[:rows]
        records: List[RawRecord] = []

        for item in items:
            title_tag = item.select_one("a")
            title = title_tag.get_text(strip=True) if title_tag else None
            href = title_tag.get("href") if title_tag else None
            doc_url = href if href and href.startswith("http") else (f"https://www.ias.ac.in{href}" if href else None)

            snippet_tag = item.select_one("p, .snippet")
            abstract = snippet_tag.get_text(" ", strip=True) if snippet_tag else ""

            record = self.build_record(
                title,
                authors=[],
                year=self.extract_year(abstract),
                abstract=abstract,
                doc_url=doc_url,
                pdf_url=None,
                doi_or_patent_id=href,
            )
            if record:
                records.append(record)
        return records


class DRDODESIDOCScraper(BaseScraper):
    """DRDO/DESIDOC's Defence Science Journal, published via an Open Journal
    Systems (OJS3) instance with standard OJS search-result markup."""

    source_name = "DRDO DESIDOC"
    SEARCH_URL = "https://publications.drdo.gov.in/ojs/index.php/dsj/search/search"

    async def search(self, query: str, rows: int) -> List[RawRecord]:
        html = await self._get_text(self.SEARCH_URL, params={"query": query})
        soup = self.soup(html)
        items = soup.select("div.obj_article_summary")[:rows]
        records: List[RawRecord] = []

        for item in items:
            title_tag = item.select_one("h3.title a, .title a")
            title = title_tag.get_text(strip=True) if title_tag else None
            doc_url = title_tag.get("href") if title_tag else None

            authors_tag = item.select_one(".authors, .meta .authors")
            authors = [
                a.strip()
                for a in (authors_tag.get_text(",", strip=True).split(",") if authors_tag else [])
                if a.strip()
            ]

            date_tag = item.select_one(".published, .item_date")
            year = self.extract_year(date_tag.get_text(strip=True) if date_tag else "")

            excerpt_tag = item.select_one(".excerpt, .abstract")
            abstract = excerpt_tag.get_text(" ", strip=True) if excerpt_tag else ""

            record = self.build_record(
                title,
                authors=authors,
                year=year,
                abstract=abstract,
                doc_url=doc_url,
                pdf_url=None,
                doi_or_patent_id=doc_url,
            )
            if record:
                records.append(record)
        return records


class CurrentScienceScraper(BaseScraper):
    """Current Science - India's flagship multidisciplinary research journal,
    published by the Current Science Association / IASc."""

    source_name = "Current Science India"
    SEARCH_URL = "https://www.currentscience.ac.in/Volumes/search.php"

    async def search(self, query: str, rows: int) -> List[RawRecord]:
        html = await self._get_text(self.SEARCH_URL, params={"searchtext": query})
        soup = self.soup(html)
        items = soup.select("table tr, div.article-item")[:rows]
        records: List[RawRecord] = []

        for item in items:
            title_tag = item.select_one("a")
            title = title_tag.get_text(strip=True) if title_tag else None
            if not title:
                continue
            href = title_tag.get("href") if title_tag else None
            doc_url = (
                href if href and href.startswith("http") else (f"https://www.currentscience.ac.in{href}" if href else None)
            )

            year = self.extract_year(item.get_text(" ", strip=True))

            record = self.build_record(
                title,
                authors=[],
                year=year,
                abstract="",
                doc_url=doc_url,
                pdf_url=None,
                doi_or_patent_id=href,
            )
            if record:
                records.append(record)
        return records


class IIScEPrintsScraper(BaseScraper):
    """IISc ePrints - the Indian Institute of Science's EPrints-based open
    institutional repository, using EPrints' standard simple-search endpoint."""

    source_name = "IISc ePrints"
    SEARCH_URL = "http://eprints.iisc.ac.in/cgi/search/archive/simple"

    async def search(self, query: str, rows: int) -> List[RawRecord]:
        html = await self._get_text(
            self.SEARCH_URL, params={"q": query, "_action_search": "Search", "order": "-date"}
        )
        soup = self.soup(html)
        items = soup.select("div.ep_search_result, tr.ep_search_result_row")[:rows]
        records: List[RawRecord] = []

        for item in items:
            title_tag = item.select_one("a.ep_document_link, a")
            title = title_tag.get_text(strip=True) if title_tag else None
            href = title_tag.get("href") if title_tag else None
            doc_url = href if href and href.startswith("http") else (f"http://eprints.iisc.ac.in{href}" if href else None)

            citation_tag = item.select_one(".ep_search_result_citation, .citation")
            citation_text = citation_tag.get_text(" ", strip=True) if citation_tag else ""
            year = self.extract_year(citation_text)
            authors = [part.strip() for part in citation_text.split(",")[:3] if part.strip()][:1]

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


class INSAJournalsScraper(BaseScraper):
    """Indian National Science Academy - technical/engineering paper listings
    from INSA's journal portal."""

    source_name = "INSA Journals"
    SEARCH_URL = "https://www.insaindia.res.in/search.php"

    async def search(self, query: str, rows: int) -> List[RawRecord]:
        html = await self._get_text(self.SEARCH_URL, params={"q": query})
        soup = self.soup(html)
        items = soup.select("div.search-item, li.result-item, tr")[:rows]
        records: List[RawRecord] = []

        for item in items:
            title_tag = item.select_one("a")
            title = title_tag.get_text(strip=True) if title_tag else None
            if not title:
                continue
            href = title_tag.get("href") if title_tag else None
            doc_url = href if href and href.startswith("http") else (f"https://www.insaindia.res.in{href}" if href else None)

            year = self.extract_year(item.get_text(" ", strip=True))

            record = self.build_record(
                title,
                authors=[],
                year=year,
                abstract="",
                doc_url=doc_url,
                pdf_url=None,
                doi_or_patent_id=href,
            )
            if record:
                records.append(record)
        return records


class UGCCAREScraper(BaseScraper):
    """UGC-CARE list - India's official whitelist of verified-quality journals.
    This indexes journal titles (not individual articles), so matches surface
    the verified engineering journal itself rather than a specific paper."""

    source_name = "UGC-CARE"
    SEARCH_URL = "https://ugccare.unipune.ac.in/apps1/home/index"

    async def search(self, query: str, rows: int) -> List[RawRecord]:
        html = await self._get_text(self.SEARCH_URL, params={"search": query})
        soup = self.soup(html)
        items = soup.select("table tr, div.journal-item")[:rows]
        records: List[RawRecord] = []

        for item in items:
            cells = item.find_all("td")
            title = cells[0].get_text(strip=True) if cells else (item.get_text(strip=True) or None)
            if not title or len(title) < 3:
                continue
            publisher = cells[1].get_text(strip=True) if len(cells) > 1 else None

            record = self.build_record(
                title,
                authors=[],
                year=None,
                abstract="Listed as a UGC-CARE verified engineering journal.",
                doc_url=self.SEARCH_URL,
                pdf_url=None,
                doi_or_patent_id=None,
                publisher=publisher,
            )
            if record:
                records.append(record)
        return records


class NDLIScraper(BaseScraper):
    """National Digital Library of India - public metadata search."""

    source_name = "NDLI"
    SEARCH_URL = "https://ndl.iitkgp.ac.in/search"

    async def search(self, query: str, rows: int) -> List[RawRecord]:
        html = await self._get_text(self.SEARCH_URL, params={"q": query})
        soup = self.soup(html)
        items = soup.select("div.result-item, li.search-result")[:rows]
        records: List[RawRecord] = []

        for item in items:
            title_tag = item.select_one("a")
            title = title_tag.get_text(strip=True) if title_tag else None
            if not title:
                continue
            href = title_tag.get("href") if title_tag else None
            doc_url = href if href and href.startswith("http") else (f"https://ndl.iitkgp.ac.in{href}" if href else None)

            year = self.extract_year(item.get_text(" ", strip=True))

            record = self.build_record(
                title,
                authors=[],
                year=year,
                abstract="",
                doc_url=doc_url,
                pdf_url=None,
                doi_or_patent_id=href,
            )
            if record:
                records.append(record)
        return records


class IASRepositoryScraper(BaseScraper):
    """Indian Academy of Sciences' EPrints-based open engineering journal
    archive (repository.ias.ac.in) - distinct from the Sadhana site search."""

    source_name = "IAS Repository"
    SEARCH_URL = "http://repository.ias.ac.in/cgi/search/archive/simple"

    async def search(self, query: str, rows: int) -> List[RawRecord]:
        html = await self._get_text(
            self.SEARCH_URL, params={"q": query, "_action_search": "Search", "order": "-date"}
        )
        soup = self.soup(html)
        items = soup.select("div.ep_search_result, tr.ep_search_result_row")[:rows]
        records: List[RawRecord] = []

        for item in items:
            title_tag = item.select_one("a.ep_document_link, a")
            title = title_tag.get_text(strip=True) if title_tag else None
            href = title_tag.get("href") if title_tag else None
            doc_url = href if href and href.startswith("http") else (f"http://repository.ias.ac.in{href}" if href else None)

            citation_tag = item.select_one(".ep_search_result_citation, .citation")
            citation_text = citation_tag.get_text(" ", strip=True) if citation_tag else ""
            year = self.extract_year(citation_text)

            record = self.build_record(
                title,
                authors=[],
                year=year,
                abstract="",
                doc_url=doc_url,
                pdf_url=None,
                doi_or_patent_id=href,
            )
            if record:
                records.append(record)
        return records
