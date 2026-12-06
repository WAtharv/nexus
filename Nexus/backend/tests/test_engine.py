"""Test suite for RAMANLINK-ENG's NLP engine, scraper resilience, and API endpoints.

Run from backend/:
    pytest tests/test_engine.py -v

Uses a real MongoDB connection (via app.database) pointed at a dedicated test
database rather than mocking the DB layer, so the integration tests exercise
the actual persistence path. The correlate integration tests mock only the
external network sweep (ScraperManager.sweep) - real scraper HTTP calls are
covered separately by the resilience unit tests below, not re-hit here.
"""

import asyncio
import json
import os
import time

# Must run before any `app.*` import so pydantic-settings picks it up.
os.environ.setdefault("DATABASE_NAME", "ramanlink_eng_test_db")

import httpx
import pymongo
import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.main import app
from app.routes import correlate as correlate_module
from app.services.nlp_engine import (
    ENGINEERING_VERB_PATTERN,
    ENGINEERING_VERB_ROOTS,
    evaluate_relation,
    tokenize_sentences,
)
from app.services.scrapers.base import BaseScraper, RawRecord
from app.services.scrapers.sweeper import ScraperManager

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def test_client():
    with TestClient(app) as client:
        yield client


@pytest.fixture(scope="module", autouse=True)
def cleanup_test_database():
    yield
    # Independent sync client so cleanup works regardless of the app's own
    # motor client lifecycle (which TestClient's lifespan may have closed).
    sync_client = pymongo.MongoClient(settings.MONGODB_URL)
    sync_client.drop_database(settings.DATABASE_NAME)
    sync_client.close()


# ---------------------------------------------------------------------------
# 1. Sentence tokenizer - complex edge cases
# ---------------------------------------------------------------------------

class TestTokenizeSentences:
    def test_basic_split(self):
        text = "The system works well. It scales efficiently."
        assert tokenize_sentences(text) == ["The system works well", "It scales efficiently"]

    def test_abbreviations_do_not_cause_false_splits(self):
        text = (
            "Smith et al. reported a new method. The system, e.g. a battery, was tested per Ref. [12]. "
            "Fig. 3 shows results vs. baseline (Dr. Lee, Prof. Rao, approx. 10 pp.). No. 4 was the best."
        )
        sentences = tokenize_sentences(text)
        assert len(sentences) == 4
        assert sentences[0].startswith("Smith et al. reported")
        assert "e.g." in sentences[1] and "Ref." in sentences[1]
        assert "Fig." in sentences[2] and "vs." in sentences[2] and "Dr." in sentences[2]
        assert sentences[3].startswith("No. 4")

    def test_empty_and_none_input(self):
        assert tokenize_sentences("") == []
        assert tokenize_sentences("   ") == []
        assert tokenize_sentences(None) == []

    def test_collapses_anomalous_whitespace(self):
        text = "This   has\n\nirregular   \t whitespace. Second sentence here."
        sentences = tokenize_sentences(text)
        assert sentences[0] == "This has irregular whitespace"
        assert sentences[1] == "Second sentence here"

    def test_sentence_without_terminal_punctuation_is_still_captured(self):
        assert tokenize_sentences("A single sentence without a terminator") == [
            "A single sentence without a terminator"
        ]

    def test_multiple_consecutive_abbreviations(self):
        text = "Dr. Prof. Approx. results were inconclusive. Next sentence follows."
        sentences = tokenize_sentences(text)
        assert len(sentences) == 2
        assert sentences[1] == "Next sentence follows"

    def test_question_and_exclamation_marks_split_correctly(self):
        text = "Does the model generalize well? Yes! It outperforms the baseline."
        sentences = tokenize_sentences(text)
        assert len(sentences) == 3


# ---------------------------------------------------------------------------
# 1b. Engineering action verb lexicon - 120+ roots, suffix-inflection matching
# ---------------------------------------------------------------------------

class TestEngineeringVerbLexicon:
    def test_lexicon_has_at_least_120_verb_roots(self):
        assert len(ENGINEERING_VERB_ROOTS) >= 120

    def test_suffix_matcher_covers_common_inflections(self):
        words_expected_to_match = [
            "optimize", "optimizes", "optimized", "optimizing", "optimization",
            "accelerates", "accelerated", "accelerating",
            "synthesizes", "synthesized", "synthesizing",
            "validated", "validates", "validating",
            "classify", "classifies", "classified", "classifying",
            "rectifies", "rectified",
            "benchmarking", "benchmarks",
            "combustion", "combusted",
            "modulates", "modulated", "modulating",
            "quantizes", "quantized", "quantizing",
        ]
        for word in words_expected_to_match:
            assert ENGINEERING_VERB_PATTERN.search(word), f"expected '{word}' to match an engineering verb root"

    def test_suffix_matcher_respects_word_boundaries(self):
        for word in ["the", "and", "sentence", "device", "table", "battery"]:
            assert ENGINEERING_VERB_PATTERN.fullmatch(word) is None, f"'{word}' should not match any verb root"


# ---------------------------------------------------------------------------
# 2. Confidence scoring - same-sentence, adjacent-sentence, distant matches
# ---------------------------------------------------------------------------

class TestConfidenceScoring:
    def test_same_sentence_yields_high_confidence(self):
        record = RawRecord(
            title="Study",
            abstract="The transformer architecture accelerates training and quantizes the weights for deployment.",
            citations=35, source_name="arXiv",
        )
        result = evaluate_relation(record, "transformer architecture", "quantizes")
        assert result.confidenceTier == "HIGH"
        assert result.evidenceType == "Same sentence"
        assert 0.70 <= result.confidenceScore <= 0.98
        assert any(v.lower() == "quantizes" for v in result.linkingVerbs)

    def test_adjacent_sentence_yields_moderate_confidence(self):
        record = RawRecord(
            title="BLE Tracking Systems",
            abstract=(
                "BLE Tracking relies on beacon signals for indoor localization. "
                "The Spatial ID scheme complements this by encoding zone identifiers."
            ),
            citations=5, source_name="DBLP",
        )
        result = evaluate_relation(record, "BLE Tracking", "Spatial ID")
        assert result.confidenceTier == "MODERATE"
        assert result.evidenceType == "Adjacent sentences"
        assert 0.48 <= result.confidenceScore <= 0.66

    def test_distant_same_document_match_yields_low_confidence(self):
        record = RawRecord(
            title="Materials review",
            abstract=(
                "Graphene has unique electronic properties. Many industries use advanced materials today. "
                "Battery technology continues to evolve rapidly in unrelated contexts."
            ),
            citations=2, source_name="Crossref",
        )
        result = evaluate_relation(record, "Graphene", "Battery")
        assert result.confidenceTier == "LOW"
        assert result.evidenceType == "Same document"
        assert 0.25 <= result.confidenceScore <= 0.44

    def test_no_textual_overlap_falls_back_to_low(self):
        record = RawRecord(
            title="Unrelated paper", abstract="This paper discusses something else entirely.",
            citations=0, source_name="DOAJ",
        )
        result = evaluate_relation(record, "Graphene", "Battery")
        assert result.evidenceType == "No textual overlap"
        assert result.confidenceTier == "LOW"

    def test_high_confidence_score_caps_at_98_percent(self):
        abstract = (
            "The system optimizes, accelerates, enhances, synthesizes, integrates, modulates, computes, "
            "catalyzes, mitigates, and validates the battery performance in one clause."
        )
        record = RawRecord(title="X", abstract=abstract, citations=100, source_name="arXiv")
        result = evaluate_relation(record, "system", "battery")
        assert result.confidenceScore <= 0.98
        assert result.confidenceTier == "HIGH"

    def test_citation_count_boosts_same_sentence_score(self):
        low_citation = RawRecord(title="X", abstract="A modulates B in this sentence.", citations=0, source_name="arXiv")
        high_citation = RawRecord(title="X", abstract="A modulates B in this sentence.", citations=50, source_name="arXiv")
        low_result = evaluate_relation(low_citation, "A", "B")
        high_result = evaluate_relation(high_citation, "A", "B")
        assert high_result.confidenceScore > low_result.confidenceScore

    def test_single_channel_scenario_uses_direct_match(self):
        record = RawRecord(
            title="Neural network compression for battery-powered IoT devices",
            abstract=(
                "We compress the neural network model to fit battery-powered IoT devices. "
                "The network is trained and quantized for low-power inference."
            ),
            citations=60, source_name="IEEE Xplore",
        )
        result = evaluate_relation(record, "neural network")
        assert result.evidenceType == "Direct match"
        assert result.confidenceTier in {"HIGH", "MODERATE", "LOW"}

    # -- Exact formula checks (Tier 1: 70 + 6*verbs, +4 if citations>20, capped 98) --

    def test_same_sentence_formula_base_score_with_zero_verbs(self):
        record = RawRecord(
            title="Report",
            abstract="The alpha metric sits beside the beta metric in this report.",
            citations=5, source_name="arXiv",
        )
        result = evaluate_relation(record, "alpha metric", "beta metric")
        assert result.linkingVerbs == []
        assert result.confidenceScore == pytest.approx(0.70, abs=1e-4)

    def test_same_sentence_formula_adds_six_percent_per_verb(self):
        record = RawRecord(title="X", abstract="A modulates B in this sentence.", citations=0, source_name="arXiv")
        result = evaluate_relation(record, "A", "B")
        assert result.confidenceScore == pytest.approx(0.76, abs=1e-4)

    def test_same_sentence_formula_adds_four_percent_for_over_twenty_citations(self):
        record = RawRecord(title="X", abstract="A modulates B in this sentence.", citations=25, source_name="arXiv")
        result = evaluate_relation(record, "A", "B")
        assert result.confidenceScore == pytest.approx(0.80, abs=1e-4)

    def test_same_sentence_formula_clamps_exactly_at_98_percent(self):
        record = RawRecord(
            title="X",
            abstract="The system optimizes, accelerates, enhances, integrates, and validates the battery performance in one clause.",
            citations=100, source_name="arXiv",
        )
        result = evaluate_relation(record, "system", "battery")
        assert len(result.linkingVerbs) == 5
        assert result.confidenceScore == pytest.approx(0.98, abs=1e-4)
        assert result.confidenceTier == "HIGH"

    # -- Exact formula check (single-channel direct match) --

    def test_single_channel_formula_matches_expected_composition(self):
        # freq_score = min(freq,5)*8 -> freq=3 -> 24; title_bonus = 15 (title hit);
        # verb_score = min(verbs,4)*7 -> 1 verb -> 7; citation_score = clamp(100/50,0,1)*12 -> 12.
        # total = 5 + 24 + 15 + 7 + 12 = 63.
        record = RawRecord(
            title="Graphene Study",
            abstract="Graphene enables new devices. Graphene enhances device performance.",
            citations=100, source_name="arXiv",
        )
        result = evaluate_relation(record, "graphene")
        assert result.evidenceType == "Direct match"
        assert result.confidenceTier == "MODERATE"
        assert result.confidenceScore == pytest.approx(0.63, abs=1e-4)

    # -- Tier boundary consistency across many verb/citation combinations --

    def test_tier_boundaries_stay_internally_consistent(self):
        for verb_count in range(0, 6):
            verbs_clause = ", ".join(
                ["optimizes", "accelerates", "enhances", "integrates", "validates"][:verb_count]
            )
            sentence = f"A {verbs_clause + ' ' if verbs_clause else ''}connects to B in this clause."
            for citations in (0, 15, 21, 200):
                record = RawRecord(title="X", abstract=sentence, citations=citations, source_name="arXiv")
                result = evaluate_relation(record, "A", "B")
                if result.confidenceTier == "HIGH":
                    assert result.confidenceScore >= 0.70
                elif result.confidenceTier == "MODERATE":
                    assert 0.45 <= result.confidenceScore < 0.70
                else:
                    assert result.confidenceScore < 0.45


# ---------------------------------------------------------------------------
# 3. Scraper manager timeout / failure resilience
# ---------------------------------------------------------------------------

class _TimeoutScraper(BaseScraper):
    source_name = "TimeoutSource"

    async def search(self, query: str, rows: int):
        raise httpx.TimeoutException("simulated timeout")


class _HttpErrorScraper(BaseScraper):
    source_name = "ErrorSource"

    async def search(self, query: str, rows: int):
        request = httpx.Request("GET", "https://example.com")
        response = httpx.Response(503, request=request)
        raise httpx.HTTPStatusError("simulated 503", request=request, response=response)


class _CrashScraper(BaseScraper):
    """Simulates a scraper whose parser raises an unexpected exception (e.g.
    malformed third-party HTML/JSON), not just a network-level error."""

    source_name = "CrashSource"

    async def search(self, query: str, rows: int):
        raise KeyError("malformed_response_field")


class _WorkingScraper(BaseScraper):
    source_name = "WorkingSource"

    async def search(self, query: str, rows: int):
        return [RawRecord(title="Found Record", abstract="", source_name=self.source_name)]


class TestScraperResilience:
    def test_safe_search_swallows_timeout(self):
        assert asyncio.run(_TimeoutScraper().safe_search("query", 5)) == []

    def test_safe_search_swallows_http_status_error(self):
        assert asyncio.run(_HttpErrorScraper().safe_search("query", 5)) == []

    def test_safe_search_swallows_unexpected_parse_error(self):
        assert asyncio.run(_CrashScraper().safe_search("query", 5)) == []

    def test_safe_search_passes_through_successful_results(self):
        result = asyncio.run(_WorkingScraper().safe_search("query", 5))
        assert len(result) == 1
        assert result[0].title == "Found Record"

    def test_sweep_tolerates_partial_scraper_failures(self):
        manager = ScraperManager()
        manager.scrapers = [_TimeoutScraper(), _HttpErrorScraper(), _CrashScraper(), _WorkingScraper()]
        records = asyncio.run(manager.sweep("channel a", "channel b", rows_per_source=5))
        assert len(records) == 1
        assert records[0].title == "Found Record"

    def test_sweep_returns_empty_list_when_every_scraper_fails(self):
        manager = ScraperManager()
        manager.scrapers = [_TimeoutScraper(), _HttpErrorScraper(), _CrashScraper()]
        records = asyncio.run(manager.sweep("channel a", rows_per_source=5))
        assert records == []


# ---------------------------------------------------------------------------
# 3b. Scraper manager async concurrency
# ---------------------------------------------------------------------------

class _TrackedConcurrencyScraper(BaseScraper):
    """Records how many instances are executing search() simultaneously, via
    a counter shared (by closure) across every instance in a sweep."""

    def __init__(self, name: str, tracker: dict, delay: float = 0.05):
        super().__init__()
        self.source_name = name
        self._tracker = tracker
        self._delay = delay

    async def search(self, query: str, rows: int):
        self._tracker["active"] += 1
        self._tracker["max_active"] = max(self._tracker["max_active"], self._tracker["active"])
        await asyncio.sleep(self._delay)
        self._tracker["active"] -= 1
        return []


class _SlowThenTimeoutScraper(BaseScraper):
    source_name = "SlowTimeout"

    async def search(self, query: str, rows: int):
        await asyncio.sleep(0.2)
        raise httpx.TimeoutException("simulated slow timeout")


class TestScraperConcurrency:
    def test_semaphore_bounds_concurrent_scraper_execution(self):
        """asyncio.gather fans every scraper out at once, but ScraperManager's
        semaphore is what actually caps how many run search() simultaneously -
        this drives that semaphore down to 2 and proves it's enforced, not just
        configured."""
        manager = ScraperManager()
        manager._semaphore = asyncio.Semaphore(2)
        tracker = {"active": 0, "max_active": 0}
        manager.scrapers = [_TrackedConcurrencyScraper(f"S{i}", tracker) for i in range(6)]

        asyncio.run(manager.sweep("query", rows_per_source=5))

        assert tracker["max_active"] <= 2
        assert tracker["max_active"] > 0  # sanity: the scrapers did actually run

    def test_sweep_runs_sources_concurrently_not_serially(self):
        """5 sources that each sleep 0.2s should finish in ~0.2s total under
        asyncio.gather, not ~1.0s - the wall-clock bound below only holds if
        they genuinely overlap in time."""
        manager = ScraperManager()
        tracker = {"active": 0, "max_active": 0}
        manager.scrapers = [_TrackedConcurrencyScraper(f"Slow{i}", tracker, delay=0.2) for i in range(5)]

        started = time.monotonic()
        asyncio.run(manager.sweep("query", rows_per_source=5))
        elapsed = time.monotonic() - started

        assert elapsed < 0.6  # well under the 1.0s a serial run would take
        assert tracker["max_active"] > 1  # confirms they actually overlapped

    def test_slow_timeout_source_does_not_delay_the_overall_sweep(self):
        """A source that takes 0.2s and then times out must not block faster
        sources from finishing quickly, and the sweep as a whole must not wait
        any longer than the slow source's own delay."""
        manager = ScraperManager()
        manager.scrapers = [_SlowThenTimeoutScraper(), _WorkingScraper(), _WorkingScraper()]

        started = time.monotonic()
        records = asyncio.run(manager.sweep("query", rows_per_source=5))
        elapsed = time.monotonic() - started

        assert elapsed < 0.35
        assert len(records) == 1  # the two _WorkingScraper "Found Record" hits dedupe to one


# ---------------------------------------------------------------------------
# 4. Integration tests - FastAPI endpoints
# ---------------------------------------------------------------------------

class TestAuthEndpoints:
    def test_register_and_login_flow(self, test_client):
        register = test_client.post("/api/auth/register", json={
            "fullName": "Test Engineer",
            "email": "test.engineer@ramanlink-eng-tests.dev",
            "password": "TestPass123!",
            "engineeringField": "Software Engineering",
        })
        assert register.status_code == 201
        body = register.json()
        assert body["email"] == "test.engineer@ramanlink-eng-tests.dev"
        assert "passwordHash" not in body

        login = test_client.post("/api/auth/login", json={
            "email": "test.engineer@ramanlink-eng-tests.dev",
            "password": "TestPass123!",
        })
        assert login.status_code == 200
        login_body = login.json()
        assert "access_token" in login_body
        assert login_body["user"]["fullName"] == "Test Engineer"

    def test_register_duplicate_email_is_rejected(self, test_client):
        payload = {
            "fullName": "Duplicate User", "email": "duplicate@ramanlink-eng-tests.dev",
            "password": "TestPass123!", "engineeringField": "Civil Engineering",
        }
        first = test_client.post("/api/auth/register", json=payload)
        assert first.status_code == 201
        second = test_client.post("/api/auth/register", json=payload)
        assert second.status_code == 409

    def test_login_with_wrong_password_is_rejected(self, test_client):
        test_client.post("/api/auth/register", json={
            "fullName": "Wrong Pass User", "email": "wrongpass@ramanlink-eng-tests.dev",
            "password": "CorrectPass123!", "engineeringField": "Mechanical Engineering",
        })
        response = test_client.post("/api/auth/login", json={
            "email": "wrongpass@ramanlink-eng-tests.dev", "password": "IncorrectPass!",
        })
        assert response.status_code == 401

    def test_me_requires_a_valid_token(self, test_client):
        assert test_client.get("/api/auth/me").status_code == 401
        assert test_client.get("/api/auth/me", headers={"Authorization": "Bearer not-a-real-token"}).status_code == 401


@pytest.fixture
def authed_headers(test_client):
    email = "correlate.tester@ramanlink-eng-tests.dev"
    test_client.post("/api/auth/register", json={
        "fullName": "Correlate Tester", "email": email,
        "password": "TestPass123!", "engineeringField": "Electrical Engineering",
    })
    login = test_client.post("/api/auth/login", json={"email": email, "password": "TestPass123!"})
    token = login.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def _mock_sweep(records):
    async def fake_sweep(channel_a, channel_b=None, channel_c=None, rows_per_source=25):
        return records
    return fake_sweep


class TestCorrelateAndRunsEndpoints:
    def test_correlate_requires_auth(self, test_client):
        response = test_client.post("/api/correlate", json={"channel_a": "x"})
        assert response.status_code == 401

    def test_correlate_with_mocked_sweep_persists_and_returns_records(self, test_client, authed_headers, monkeypatch):
        monkeypatch.setattr(correlate_module.scraper_manager, "sweep", _mock_sweep([
            RawRecord(
                title="Mocked Transformer Paper",
                abstract="The transformer architecture quantizes weights efficiently.",
                authors=["A. Test"], year=2023, citations=50, source_name="arXiv",
                doc_url="https://example.com/1", doi_or_patent_id="10.1000/mock1",
            ),
        ]))

        response = test_client.post("/api/correlate", json={
            "channel_a": "transformer architecture", "channel_b": "quantizes",
            "bypass_cache": True, "rows_per_source": 5,
        }, headers=authed_headers)

        assert response.status_code == 200
        body = response.json()
        assert body["recordsPulled"] == 1
        assert body["cached"] is False
        assert len(body["records"]) == 1
        assert body["records"][0]["title"] == "Mocked Transformer Paper"
        assert body["highConfidence"] == 1

    def test_correlate_single_channel_is_accepted(self, test_client, authed_headers, monkeypatch):
        monkeypatch.setattr(correlate_module.scraper_manager, "sweep", _mock_sweep([
            RawRecord(title="Single Channel Paper", abstract="Discusses edge computing broadly.", source_name="DBLP"),
        ]))
        response = test_client.post("/api/correlate", json={
            "channel_a": "edge computing", "bypass_cache": True, "rows_per_source": 5,
        }, headers=authed_headers)
        assert response.status_code == 200
        assert response.json()["channel_b"] is None

    def test_correlate_cache_hit_on_repeat_query(self, test_client, authed_headers, monkeypatch):
        monkeypatch.setattr(correlate_module.scraper_manager, "sweep", _mock_sweep([
            RawRecord(title="Cache Test Paper", abstract="X", source_name="DBLP"),
        ]))

        first = test_client.post("/api/correlate", json={
            "channel_a": "cache-channel-a", "channel_b": "cache-channel-b",
            "bypass_cache": False, "rows_per_source": 5,
        }, headers=authed_headers)
        assert first.status_code == 200
        assert first.json()["cached"] is False

        second = test_client.post("/api/correlate", json={
            "channel_a": "cache-channel-a", "channel_b": "cache-channel-b",
            "bypass_cache": False, "rows_per_source": 5,
        }, headers=authed_headers)
        assert second.status_code == 200
        assert second.json()["cached"] is True
        assert second.json()["_id"] == first.json()["_id"]

    def test_bypass_cache_forces_a_fresh_run(self, test_client, authed_headers, monkeypatch):
        monkeypatch.setattr(correlate_module.scraper_manager, "sweep", _mock_sweep([
            RawRecord(title="Bypass Test Paper", abstract="X", source_name="DBLP"),
        ]))
        first = test_client.post("/api/correlate", json={
            "channel_a": "bypass-channel-a", "channel_b": "bypass-channel-b",
            "bypass_cache": False, "rows_per_source": 5,
        }, headers=authed_headers)
        second = test_client.post("/api/correlate", json={
            "channel_a": "bypass-channel-a", "channel_b": "bypass-channel-b",
            "bypass_cache": True, "rows_per_source": 5,
        }, headers=authed_headers)
        assert second.json()["cached"] is False
        assert second.json()["_id"] != first.json()["_id"]

    def test_runs_list_pin_export_and_delete(self, test_client, authed_headers, monkeypatch):
        monkeypatch.setattr(correlate_module.scraper_manager, "sweep", _mock_sweep([
            RawRecord(title="Runs List Paper", abstract="X", source_name="Crossref", citations=12),
        ]))

        create = test_client.post("/api/correlate", json={
            "channel_a": "runs-list-channel", "bypass_cache": True, "rows_per_source": 5,
        }, headers=authed_headers)
        run_id = create.json()["_id"]

        listing = test_client.get("/api/runs", headers=authed_headers)
        assert listing.status_code == 200
        assert any(r["_id"] == run_id for r in listing.json())

        pin = test_client.post(f"/api/runs/{run_id}/pin", headers=authed_headers)
        assert pin.status_code == 200
        assert pin.json()["isPinned"] is True
        unpin = test_client.post(f"/api/runs/{run_id}/pin", headers=authed_headers)
        assert unpin.json()["isPinned"] is False

        for export_format, content_type_prefix in [
            ("csv", "text/csv"), ("json", "application/json"),
            ("bibtex", "application/x-bibtex"), ("ris", "application/x-research-info-systems"),
            ("pdf", "application/pdf"),
        ]:
            export = test_client.get(f"/api/runs/{run_id}/export", params={"format": export_format}, headers=authed_headers)
            assert export.status_code == 200, f"{export_format} export failed"
            assert export.headers["content-type"].startswith(content_type_prefix)

        bad_format = test_client.get(f"/api/runs/{run_id}/export", params={"format": "xml"}, headers=authed_headers)
        assert bad_format.status_code == 422

        delete = test_client.delete(f"/api/runs/{run_id}", headers=authed_headers)
        assert delete.status_code == 204

        after_delete = test_client.get(f"/api/runs/{run_id}", headers=authed_headers)
        assert after_delete.status_code == 404

    def test_runs_are_scoped_to_the_owning_user(self, test_client, authed_headers, monkeypatch):
        monkeypatch.setattr(correlate_module.scraper_manager, "sweep", _mock_sweep([
            RawRecord(title="Owner Scoped Paper", abstract="X", source_name="DBLP"),
        ]))
        create = test_client.post("/api/correlate", json={
            "channel_a": "owner-scope-channel", "bypass_cache": True, "rows_per_source": 5,
        }, headers=authed_headers)
        run_id = create.json()["_id"]

        other_email = "second.user@ramanlink-eng-tests.dev"
        test_client.post("/api/auth/register", json={
            "fullName": "Second User", "email": other_email,
            "password": "TestPass123!", "engineeringField": "Civil Engineering",
        })
        other_login = test_client.post("/api/auth/login", json={"email": other_email, "password": "TestPass123!"})
        other_headers = {"Authorization": f"Bearer {other_login.json()['access_token']}"}

        response = test_client.get(f"/api/runs/{run_id}", headers=other_headers)
        assert response.status_code == 404


# ---------------------------------------------------------------------------
# 5. Library CRUD
# ---------------------------------------------------------------------------

class TestLibraryEndpoints:
    def test_library_requires_auth(self, test_client):
        assert test_client.get("/api/library").status_code == 401

    def test_toggle_save_and_unsave_round_trip(self, test_client, authed_headers, monkeypatch):
        monkeypatch.setattr(correlate_module.scraper_manager, "sweep", _mock_sweep([
            RawRecord(title="Library Toggle Paper", abstract="X", source_name="DBLP"),
        ]))
        create = test_client.post("/api/correlate", json={
            "channel_a": "library-toggle-channel", "bypass_cache": True, "rows_per_source": 5,
        }, headers=authed_headers)
        record_id = create.json()["records"][0]["_id"]

        toggle_on = test_client.post("/api/library/toggle", json={"recordId": record_id}, headers=authed_headers)
        assert toggle_on.status_code == 200
        assert toggle_on.json()["saved"] is True
        assert toggle_on.json()["item"]["recordId"] == record_id

        listing = test_client.get("/api/library", headers=authed_headers)
        assert listing.status_code == 200
        assert any(item["recordId"] == record_id for item in listing.json())

        toggle_off = test_client.post("/api/library/toggle", json={"recordId": record_id}, headers=authed_headers)
        assert toggle_off.status_code == 200
        assert toggle_off.json()["saved"] is False
        assert toggle_off.json()["item"] is None

        listing_after = test_client.get("/api/library", headers=authed_headers)
        assert not any(item["recordId"] == record_id for item in listing_after.json())

    def test_toggle_nonexistent_record_returns_404(self, test_client, authed_headers):
        fake_record_id = "6" * 24  # well-formed ObjectId shape, but nothing saved under it
        response = test_client.post("/api/library/toggle", json={"recordId": fake_record_id}, headers=authed_headers)
        assert response.status_code == 404

    def test_save_with_notes_and_tags_then_update_and_delete(self, test_client, authed_headers, monkeypatch):
        monkeypatch.setattr(correlate_module.scraper_manager, "sweep", _mock_sweep([
            RawRecord(title="Library Notes Paper", abstract="X", source_name="DBLP"),
        ]))
        create = test_client.post("/api/correlate", json={
            "channel_a": "library-notes-channel", "bypass_cache": True, "rows_per_source": 5,
        }, headers=authed_headers)
        record_id = create.json()["records"][0]["_id"]

        save = test_client.post("/api/library", json={
            "recordId": record_id, "notes": "worth revisiting", "tags": ["priority"],
        }, headers=authed_headers)
        assert save.status_code == 201
        assert save.json()["notes"] == "worth revisiting"
        assert save.json()["tags"] == ["priority"]

        duplicate_save = test_client.post("/api/library", json={"recordId": record_id}, headers=authed_headers)
        assert duplicate_save.status_code == 409

        update = test_client.patch(f"/api/library/{record_id}", json={"notes": "reviewed"}, headers=authed_headers)
        assert update.status_code == 200
        assert update.json()["notes"] == "reviewed"

        delete = test_client.delete(f"/api/library/{record_id}", headers=authed_headers)
        assert delete.status_code == 204

        delete_again = test_client.delete(f"/api/library/{record_id}", headers=authed_headers)
        assert delete_again.status_code == 404


# ---------------------------------------------------------------------------
# 6. Autocomplete suggestions & results dossier
# ---------------------------------------------------------------------------

class TestSuggestAndResultsEndpoints:
    def test_suggest_is_public_and_returns_matching_terms(self, test_client):
        response = test_client.get("/api/suggest", params={"q": "transf"})
        assert response.status_code == 200
        terms = response.json()
        assert isinstance(terms, list)
        assert any("transf" in term.lower() for term in terms)

    def test_results_dossier_shape(self, test_client, authed_headers, monkeypatch):
        monkeypatch.setattr(correlate_module.scraper_manager, "sweep", _mock_sweep([
            RawRecord(
                title="Results Dossier Paper",
                abstract="The transformer architecture accelerates training and quantizes the weights.",
                year=2022, citations=10, source_name="arXiv",
            ),
        ]))
        create = test_client.post("/api/correlate", json={
            "channel_a": "transformer architecture", "channel_b": "quantizes",
            "bypass_cache": True, "rows_per_source": 5,
        }, headers=authed_headers)
        run_id = create.json()["_id"]

        response = test_client.get(f"/api/results/{run_id}", headers=authed_headers)
        assert response.status_code == 200
        body = response.json()
        assert body["dossier"]["channel_a"] == "transformer architecture"
        assert body["dossier"]["channel_b"] == "quantizes"
        assert len(body["records"]["papers"]) == 1
        assert body["histogram"]["oldestYear"] == 2022
        assert body["histogram"]["newestYear"] == 2022

    def test_results_dossier_requires_owning_user(self, test_client, authed_headers, monkeypatch):
        monkeypatch.setattr(correlate_module.scraper_manager, "sweep", _mock_sweep([
            RawRecord(title="Owner Scoped Dossier Paper", abstract="X", source_name="DBLP"),
        ]))
        create = test_client.post("/api/correlate", json={
            "channel_a": "results-owner-scope-channel", "bypass_cache": True, "rows_per_source": 5,
        }, headers=authed_headers)
        run_id = create.json()["_id"]

        other_email = "results.owner.check@ramanlink-eng-tests.dev"
        test_client.post("/api/auth/register", json={
            "fullName": "Results Owner Check", "email": other_email,
            "password": "TestPass123!", "engineeringField": "Chemical Engineering",
        })
        other_login = test_client.post("/api/auth/login", json={"email": other_email, "password": "TestPass123!"})
        other_headers = {"Authorization": f"Bearer {other_login.json()['access_token']}"}

        response = test_client.get(f"/api/results/{run_id}", headers=other_headers)
        assert response.status_code == 404


# ---------------------------------------------------------------------------
# 7. Live correlation stream (SSE)
# ---------------------------------------------------------------------------

class TestCorrelateStreamEndpoint:
    def test_stream_emits_source_progress_then_completes(self, test_client, authed_headers, monkeypatch):
        async def fake_sweep_with_progress(channel_a, channel_b=None, channel_c=None, rows_per_source=25):
            yield {
                "type": "source", "sourceName": "arXiv", "latencyMs": 123.4,
                "status": "SUCCESS", "recordsCount": 1, "evidenceCount": 2,
            }
            yield {
                "type": "aggregate",
                "records": [RawRecord(title="Stream Test Paper", abstract="X", source_name="arXiv")],
                "telemetry": {"arXiv": {"latencyMs": 123.4, "yields": 1}},
                "originYear": None, "latestYear": None,
            }

        monkeypatch.setattr(correlate_module.scraper_manager, "sweep_with_progress", fake_sweep_with_progress)

        with test_client.stream(
            "GET", "/api/correlate/stream",
            params={"channel_a": "stream-test-channel", "bypass_cache": True},
            headers=authed_headers,
        ) as response:
            assert response.status_code == 200
            assert response.headers["content-type"].startswith("text/event-stream")
            events = [
                json.loads(line[len("data: "):])
                for line in response.iter_lines()
                if line.startswith("data: ")
            ]

        assert any(e.get("sourceName") == "arXiv" for e in events)
        assert events[-1]["status"] == "COMPLETE"

        run_id = events[-1]["runId"]
        run = test_client.get(f"/api/runs/{run_id}", headers=authed_headers)
        assert run.status_code == 200
        assert run.json()["status"] == "completed"
        assert run.json()["recordsPulled"] == 1

    def test_stream_requires_auth(self, test_client):
        response = test_client.get("/api/correlate/stream", params={"channel_a": "no-auth-channel"})
        assert response.status_code == 401
