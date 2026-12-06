# RAMANLINK-ENG

**Cross-Keyword Literature & Patent Relation Engine for All Engineering Disciplines**

---

## 1. Problem Statement

Engineers, researchers, and R&D teams who want to know whether two technical concepts are *genuinely related* — not just co-mentioned — currently have to:

- Manually open 40+ separate journal databases, patent offices, and news portals, one tab and one query syntax at a time.
- Download and skim entire PDFs just to confirm that two concepts appear in the same causal or technical relationship, rather than being incidentally nearby in a paragraph.
- Deal with incompatible export formats (BibTeX vs. RIS vs. CSV) across academic and patent search portals, blocking any unified downstream analysis.
- Reconstruct, by hand, when a technical relationship first emerged in the literature and how it has evolved since — there is no single source that tracks this.

This matters because cross-disciplinary and prior-art research (e.g., "Is graphene actually used to enhance battery energy density, or do these two terms just appear in the same surveys?") is a recurring, time-expensive task for:

- **Graduate students and academic researchers** scoping a literature review or checking novelty.
- **Patent attorneys and R&D engineers** performing prior-art / freedom-to-operate searches across global and Indian patent offices.
- **Industry engineers** tracking how an emerging technology (e.g., solid-state batteries) is being applied across adjacent fields.

## 2. Solution & Features

RAMANLINK-ENG lets a user submit up to three correlated search terms ("channels") and, in one action, sweeps **50 literature, patent, review, and news sources in parallel**, then applies **sentence-level NLP verification** to confirm an actual engineering relationship exists between the terms — rather than mere keyword proximity — before scoring, categorizing, and presenting the results.

Core features:

- **Cross-keyword correlation sweep** — one query fans out concurrently (bounded by a configurable concurrency limit) across all 50 sources and returns a deduplicated, normalized result set.
- **Sentence-level NLP predicate verification** — a custom sentence tokenizer plus a 130+ root engineering-verb lexicon (with regex-based inflection matching) determines whether two search terms are linked by a direct engineering action verb in the *same sentence*, in *adjacent sentences*, merely in the *same document*, or with *no textual overlap at all*.
- **Confidence scoring engine** — every record gets a 0–1 confidence score and a HIGH / MODERATE / LOW tier, with a human-readable rationale string explaining exactly why it scored that way.
- **Automatic application categorization** — a three-tier categorizer (40-category engineering taxonomy → regex clause extraction → dependency-free noun-phrase mining) always assigns a specific, non-generic subject category to every record.
- **Chronological origin scan** — automatically computes the origin year (T<sub>min</sub>) and latest year (T<sub>max</sub>) of a technical relationship across all sourced records, plus a publication-year histogram.
- **Global & Indian patent mining** — dedicated scrapers for USPTO, Espacenet, WIPO PATENTSCOPE, JPO, CIPO, IP Australia, and the Indian Patent Office / InPASS, extracting patent number, assignee, priority year, and jurisdiction.
- **Literature review & tech news aggregation** — separate scraper tiers for review venues (Annual Reviews, IEEE Reviews, Nature Tech Reviews, ...) and technology news outlets (IEEE Spectrum, MIT Technology Review, Phys.org, TechXplore, ...).
- **Real-time non-blocking telemetry** — a Server-Sent Events (SSE) stream reports each source's status, latency (ms), and yield the instant it resolves, so the UI can render a live per-source progress grid instead of waiting for the whole sweep.
- **24-hour run caching** — an identical query (same channels + row count) made again by the same user within 24 hours returns the cached run instead of re-sweeping, unless the caller explicitly bypasses the cache.
- **Personal research library** — save/unsave individual records with notes and tags, independent of the run they came from.
- **Multi-format export** — every run's records can be exported as a fully designed PDF report, CSV, JSON, BibTeX, or RIS.
- **History & run management** — list, pin, inspect, and delete past search runs, each with full telemetry (records pulled, confidence breakdown, relation hits, sweep time).
- **Autocomplete search assistant** — a 2,000+ term engineering lexicon (Computer Science, Electrical, Mechanical, Civil, Aerospace, Materials, Chemical + cross-disciplinary) backed by a prefix trie with fuzzy (edit-distance) fallback, layered with the user's own recent search history.
- **JWT-based authentication** — email/password registration and login, scoped per-user runs and library.

## 3. Existing Products & Innovation

**Existing products** in this space fall into three disconnected categories:

| Category | Examples | Gap |
|---|---|---|
| Academic search engines | Google Scholar, Semantic Scholar, OpenAlex, Web of Science | Single-source; no patent or news coverage; no relationship verification between two arbitrary terms |
| Patent search tools | Google Patents, Espacenet, PatSnap, Derwent Innovation | Patent-only; no correlation with academic literature or tech news; most Indian-market tools (InPASS) have no English-language cross-search tooling |
| Reference managers / citation tools | Zotero, Mendeley, EndNote | Store and organize what a researcher already found; do no discovery or relationship scoring themselves |

None of these answer the specific question RAMANLINK-ENG is built around: *"Are concept A and concept B actually engineered together, and since when?"* across literature, patents, reviews, and news simultaneously.

**What RAMANLINK-ENG does differently:**

1. **Unifies four document types (papers, patents, reviews, news) and 50 sources behind one query and one schema** — no existing tool spans all four categories including Indian national repositories (Shodhganga, DRDO DESIDOC, CSIR-NIScPR, INSA, IISc ePrints) alongside global sources.
2. **Verifies relationships at the sentence level, not the corpus level.** Two terms appearing in the same *search index hit* is treated as weak evidence (`LOW`, "No textual overlap"); two terms linked by an actual engineering verb in the same sentence is `HIGH` confidence with the exact sentence surfaced as proof.
3. **Computes historical origin automatically.** The origin-year → latest-year scan gives a "when did this relationship first appear, and how has it evolved" view that neither Scholar nor a patent office natively provides.
4. **Dynamic, dependency-free categorization.** Rather than forcing every result into a fixed static taxonomy (and failing on novel terms), the categorizer falls back to statistical noun-phrase mining so *every* result gets a specific category, never a generic "Other" bucket — without requiring spaCy/NLTK or an ML model.
5. **Live, per-source transparency.** Most aggregators hide the underlying source mix; RAMANLINK-ENG streams exact per-source latency and yield counts to the user in real time via SSE.

## 4. Project Overview

- **Name:** RAMANLINK-ENG
- **Tagline:** Cross-Keyword Literature & Patent Relation Engine for All Engineering Disciplines
- **Purpose:** Given one to three engineering search terms, discover and score every documented relationship between them across global academic literature, patents, literature reviews, and technology news — with sentence-level evidence, not just keyword co-occurrence.
- **Target users:** Engineering researchers and graduate students, patent attorneys / IP researchers, R&D and innovation teams, and technology scouts across all seven covered engineering disciplines (Computer Science, Electrical, Mechanical, Civil, Aerospace, Materials, Chemical) plus cross-disciplinary fields (biomedical, nuclear, marine, agricultural, etc.).

## 5. Tech Stack

**Backend**
| Component | Technology |
|---|---|
| Language | Python 3 |
| Web framework | FastAPI 0.110 (ASGI, via Uvicorn 0.28 with `[standard]` extras) |
| Database driver | Motor 3.3 (async MongoDB) + PyMongo 4.6 |
| Data validation / settings | Pydantic 2.6 (`pydantic[email]`) + pydantic-settings 2.2 |
| Auth | python-jose (JWT, HS256) + Passlib/bcrypt (password hashing) |
| HTTP client (scraping) | httpx 0.27 (async) |
| HTML/XML parsing | BeautifulSoup4 4.12 + lxml 5.1 |
| PDF report generation | ReportLab 4.1 |
| Multipart handling | python-multipart |
| Testing | pytest 8.1 + FastAPI `TestClient` |

**Frontend**
| Component | Technology |
|---|---|
| Structure | Single-page `index.html` (~2,400 lines), vanilla JavaScript (no framework/bundler) |
| Styling | Tailwind CSS (via CDN, `cdn.tailwindcss.com`) with a custom "Deep Obsidian Darkroom" design token palette |
| Fonts | Google Fonts — Inter (UI) + JetBrains Mono (data/IDs/latency) |
| Icons | Font Awesome 6.5 (via cdnjs) |
| Realtime | Native `fetch()` + `ReadableStream` reader consuming a Server-Sent Events endpoint |
| State | In-browser only (JWT stored client-side; no external state library) |

**Database**
- **MongoDB** — collections: `users`, `search_runs`, `literature_records`, `saved_library`, each with purpose-built compound indexes (see [Database Schema](#11-database-schema)).

**Other tooling**
- `run.sh` — one-shot dev bootstrap script (MongoDB reachability check → venv creation → dependency install → conditional seed → `uvicorn --reload`).
- `.env` file support via `pydantic-settings` (`SettingsConfigDict(env_file=".env")`).

## 6. Architecture

RAMANLINK-ENG is a classic **decoupled SPA + REST/SSE API** architecture: a single static HTML/JS frontend talks to a FastAPI backend over JSON and Server-Sent Events; the backend owns all scraping, NLP scoring, and persistence.

```
┌─────────────────────┐        HTTPS (JSON + SSE)        ┌──────────────────────────────┐
│   frontend/index.html │ ───────────────────────────────▶ │        FastAPI app (main.py)  │
│   (vanilla JS SPA)    │ ◀─────────────────────────────── │  /api/auth /api/correlate     │
└─────────────────────┘                                    │  /api/runs /api/library       │
                                                             │  /api/suggest /api/results    │
                                                             └───────────────┬──────────────┘
                                                                             │
                                        ┌────────────────────────────────────┼───────────────────────────────┐
                                        │                                    │                               │
                              ┌─────────▼─────────┐              ┌───────────▼───────────┐        ┌──────────▼─────────┐
                              │   services layer    │              │      MongoDB           │        │  50 async scrapers  │
                              │  nlp_engine.py       │              │  users / search_runs / │        │  (sweeper.py fans   │
                              │  classifier.py       │              │  literature_records /  │        │  out via httpx,      │
                              │  autocomplete.py     │              │  saved_library         │        │  bounded semaphore)  │
                              │  exporter.py         │              └────────────────────────┘        └─────────────────────┘
                              └──────────────────────┘
```

**Request flow for a correlation sweep** (`POST /api/correlate` or `GET /api/correlate/stream`):

1. Frontend submits `channel_a` (+ optional `channel_b`, `channel_c`) and `rows_per_source`.
2. Route checks the 24-hour run cache (`_find_cached_run`); if hit and not bypassed, returns the cached run immediately.
3. Otherwise, `ScraperManager.sweep()` (or `.sweep_with_progress()` for SSE) fans out to all 50 `BaseScraper` subclasses concurrently, bounded by `SCRAPER_CONCURRENCY_LIMIT` (default 40), each wrapped in `safe_search()` so a single source's failure/timeout never aborts the sweep.
4. Results are deduplicated by near-identical title (via `difflib.SequenceMatcher`, threshold 0.88) and sorted by citation count.
5. `classifier.process_and_rank()` runs each raw record through `nlp_engine.evaluate_relation()` (sentence tokenization → same-sentence / adjacent-sentence / same-document / no-overlap tiering → confidence score + rationale) and `classifier.categorize_application()` (taxonomy match → regex clause extraction → noun-phrase mining fallback).
6. The finalized run and its `literature_records` are persisted to MongoDB (`_finalize_run`), and the full record set (with dossier metrics and a publication-year histogram) is returned to the client.
7. The SSE variant (`/correlate/stream`) additionally yields one `source` event per completed scraper (name, latency, status, record/evidence counts) before the terminal `aggregate` event, so the frontend can render a live progress grid.

**Folder/module structure** — see [Section 12](#12-folder-structure).

## 7. Installation & Setup

### Prerequisites

- Python 3.10+ (project uses modern typing syntax and `pydantic-settings`)
- MongoDB (local `mongod` instance on `localhost:27017`, or a reachable `mongodb+srv://` cluster)
- A modern browser (frontend is a static file with no build step)
- Bash (for `run.sh`) — or run the equivalent steps manually on Windows

### Step-by-step setup

```bash
# 1. Clone/enter the repository
cd ramanlink-eng/backend

# 2. (Recommended) let run.sh handle everything: MongoDB check, venv, deps, seed, server
./run.sh

# --- OR set up manually ---

# 2a. Create and activate a virtual environment
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate

# 2b. Install dependencies
pip install -r requirements.txt

# 2c. (Optional) seed the database with demo users/runs/records
python -m app.seed

# 2d. Start the API server
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

Then open `frontend/index.html` directly in a browser (it talks to `http://localhost:8000/api` by default — see [Configuration](#9-configuration)).

### Environment variables

Configured via `backend/.env` (loaded by `pydantic-settings`); all have defaults so `.env` is optional for local dev:

| Variable | Default | Purpose |
|---|---|---|
| `MONGODB_URL` | `mongodb://localhost:27017` | MongoDB connection string |
| `DATABASE_NAME` | `ramanlink_eng_db` | Database name (tests override this to `ramanlink_eng_test_db`) |
| `JWT_SECRET` | `ramanlink_eng_custom_secret_key_2026` | JWT signing secret — **must be overridden in any real deployment** |
| `JWT_ALGORITHM` | `HS256` | JWT signing algorithm |
| `JWT_EXPIRE_MINUTES` | `1440` (24h) | Access token lifetime |
| `SCRAPER_CONCURRENCY_LIMIT` | `40` | Max concurrent in-flight scraper requests |
| `REQUEST_TIMEOUT_SECONDS` | `12` | Per-scraper HTTP request timeout |

## 8. Usage

**Run the backend:**
```bash
cd backend
./run.sh                    # or: uvicorn app.main:app --reload
```
API docs are auto-generated by FastAPI at `http://127.0.0.1:8000/docs`.

**Open the frontend:** open `frontend/index.html` in a browser.

**Typical workflow:**
1. Register/log in via the auth modal (`POST /api/auth/register`, `/login`).
2. On the Console view, enter Channel A (required) and optionally Channel B/C, set rows-per-source, and launch the sweep.
3. Watch the live per-source progress grid (SSE) as all 50 sources resolve.
4. On the Results view, filter by confidence tier, evidence type, source, document type, or text search; inspect each record's highlighted extracted sentence and scoring rationale.
5. Save interesting records to the personal Library, or export the full run as PDF/CSV/JSON/BibTeX/RIS.
6. Revisit past runs (with pin/delete) from the Runs Log view.

**Example API calls:**
```bash
# Register
curl -X POST http://127.0.0.1:8000/api/auth/register \
  -H "Content-Type: application/json" \
  -d '{"fullName":"Jane Doe","email":"jane@example.com","password":"secret123","engineeringField":"Mechanical Engineering"}'

# Log in
curl -X POST http://127.0.0.1:8000/api/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email":"jane@example.com","password":"secret123"}'

# Run a correlation sweep (synchronous)
curl -X POST http://127.0.0.1:8000/api/correlate \
  -H "Authorization: Bearer <token>" -H "Content-Type: application/json" \
  -d '{"channel_a":"graphene","channel_b":"battery","rows_per_source":25}'
```

## 9. Configuration

- **Backend config file:** `backend/app/config.py` — a Pydantic `Settings` class reading from `backend/.env` (see variable table in [Section 7](#environment-variables)).
- **Frontend API base URL:** hardcoded in `frontend/index.html` as `const API_BASE = 'http://localhost:8000/api'` — change this constant to point the SPA at a different backend host.
- **CORS:** `main.py` allows all origins/methods/headers (`allow_origins=["*"]`), with `allow_credentials=False` since auth is bearer-token based, not cookie based.
- **Design tokens:** the frontend's color palette ("Deep Obsidian Darkroom") is defined inline via `tailwind.config` in `index.html`'s `<head>`.

## 10. API Reference

Base path: `/api` (interactive Swagger UI at `/docs`, generated by FastAPI). All endpoints except `/auth/register`, `/auth/login`, and `/suggest` require a `Bearer <JWT>` Authorization header.

### Auth (`/api/auth`)
| Method | Path | Description |
|---|---|---|
| POST | `/auth/register` | Create a user account (`fullName`, `email`, `password`, `engineeringField`) → `201` + `UserResponse` |
| POST | `/auth/login` | Authenticate → `{access_token, token_type, user}` |
| GET | `/auth/me` | Return the authenticated user's profile |

### Correlate (`/api`)
| Method | Path | Description |
|---|---|---|
| GET | `/suggest?q=` | Public autocomplete against the static 2,000+ term engineering lexicon |
| GET | `/correlate/autocomplete?prefix=` | Authenticated autocomplete, layers the user's own past search terms |
| POST | `/correlate` | Run (or reuse a cached) correlation sweep synchronously; body: `SearchRequest` → `SearchRunWithRecords` |
| GET | `/correlate/stream` | Same sweep as SSE (`text/event-stream`); accepts `?token=` query param for `EventSource` clients that can't set headers |
| GET | `/results/{run_id}` | Full "dossier": run metrics, records grouped by doc type, and publication-year histogram |

**`SearchRequest` body:**
```json
{
  "channel_a": "graphene",
  "channel_b": "battery",
  "channel_c": null,
  "bypass_cache": false,
  "rows_per_source": 25
}
```

### Runs (`/api/runs`)
| Method | Path | Description |
|---|---|---|
| GET | `/runs` | List the authenticated user's search runs |
| GET | `/runs/{run_id}` | Get one run |
| GET | `/runs/{run_id}/records` | List a run's literature records, sorted by confidence |
| POST | `/runs/{run_id}/pin` | Toggle a run's pinned state |
| DELETE | `/runs/{run_id}` | Delete a run and its records |
| GET | `/runs/{run_id}/export?format=pdf\|csv\|json\|bibtex\|ris&doc_type=` | Export a run's records in the given format |

### Library (`/api/library`)
| Method | Path | Description |
|---|---|---|
| GET | `/library` | List the user's saved items |
| POST | `/library` | Save a record (`recordId`, optional `notes`, `tags`) |
| POST | `/library/toggle` | Idempotent save/unsave toggle for a record |
| PATCH | `/library/{record_id}` | Update notes/tags on a saved item |
| DELETE | `/library/{record_id}` | Remove a saved item |

**Authentication:** Bearer JWT (HS256), issued on login, 24-hour default expiry (`JWT_EXPIRE_MINUTES`). The SSE stream endpoint additionally accepts the token as a `?token=` query parameter since browser `EventSource`/`fetch`-based streaming clients can't always attach a custom header.

## 11. Database Schema

MongoDB (via Motor), database name from `DATABASE_NAME` (default `ramanlink_eng_db`). Four collections:

### `users`
| Field | Type | Notes |
|---|---|---|
| `_id` | ObjectId | |
| `fullName` | string | |
| `email` | string | unique index (`uq_users_email`) |
| `passwordHash` | string | bcrypt |
| `engineeringField` | string | |
| `createdAt` | datetime | |

### `search_runs`
| Field | Type | Notes |
|---|---|---|
| `_id` | ObjectId | |
| `userId` | string | references `users._id` |
| `channel_a` / `channel_b` / `channel_c` | string / optional | search terms |
| `rowsPerSource` | int | |
| `status` | string | `pending` \| `running` \| `completed` \| `failed` |
| `recordsPulled`, `passedGate`, `highConfidence`, `moderateConfidence`, `lowConfidence`, `relationHits`, `newsItems` | int | run telemetry |
| `originYear`, `latestYear` | optional int | T<sub>min</sub>/T<sub>max</sub> |
| `sweepTimeSeconds` | float | |
| `sourceTelemetry` | object | per-source `{latencyMs, yields}` |
| `isPinned` | bool | |
| `createdAt`, `completedAt` | datetime | |

Compound index: `ix_search_runs_userId_createdAt` on `(userId ASC, createdAt DESC)`.

### `literature_records`
| Field | Type | Notes |
|---|---|---|
| `_id` | ObjectId | |
| `runId` | string | references `search_runs._id` |
| `docType` | enum | `PAPER` \| `PATENT` \| `REVIEW` \| `NEWS` |
| `title`, `authors`, `publicationYear`, `citations` | | |
| `sourceName`, `documentUrl`, `pdfUrl`, `doi` | | |
| `researchField`, `applicationCategory` | | dynamic taxonomy category |
| `confidenceScore` (0–1), `confidenceTier` (`HIGH`\|`MODERATE`\|`LOW`) | | |
| `evidenceType` | enum | `Same sentence` \| `Adjacent sentences` \| `Same document` \| `Direct match` \| `No textual overlap` |
| `extractedSentence`, `linkingVerbs`, `scoreRationale` | | NLP evidence |
| `patentMetadata` | embedded | `patentNumber`, `assignee`, `priorityYear`, `jurisdiction` (only for `PATENT`) |
| `newsMetadata` | embedded | `publisher`, `publishedDate`, `summarySnippet` (only for `NEWS`) |
| `createdAt` | datetime | |

Compound index: `ix_literature_records_runId_docType_year_score` on `(runId, docType, publicationYear DESC, confidenceScore DESC)`.

### `saved_library`
| Field | Type | Notes |
|---|---|---|
| `_id` | ObjectId | |
| `userId`, `recordId` | string | references `users._id` / `literature_records._id` |
| `savedAt` | datetime | |
| `notes` | optional string | |
| `tags` | string[] | |

Unique compound index: `uq_saved_library_userId_recordId` on `(userId, recordId)`.

**Relationships:** `search_runs.userId → users._id` (1:N) · `literature_records.runId → search_runs._id` (1:N) · `saved_library.userId → users._id` and `saved_library.recordId → literature_records._id` (both 1:N, with the compound unique index preventing duplicate saves).

## 12. Folder Structure

```
ramanlink-eng/
├── .gitignore
├── backend/
│   ├── requirements.txt
│   ├── run.sh                          # dev bootstrap: Mongo check → venv → deps → seed → uvicorn
│   ├── app/
│   │   ├── main.py                     # FastAPI app, CORS, router registration, /health
│   │   ├── config.py                   # Settings (env vars) via pydantic-settings
│   │   ├── database.py                 # Motor client, index setup, get_db()
│   │   ├── seed.py                     # populates demo users/runs/records
│   │   ├── models/                     # Pydantic request/response & document models
│   │   │   ├── user.py
│   │   │   ├── run.py
│   │   │   ├── record.py
│   │   │   └── library.py
│   │   ├── routes/                     # FastAPI routers (one per resource)
│   │   │   ├── auth.py                 # register/login/me, JWT create/decode
│   │   │   ├── correlate.py            # sweep (sync + SSE), suggest, results dossier
│   │   │   ├── runs.py                 # list/get/pin/delete/export
│   │   │   └── library.py              # save/toggle/update/unsave
│   │   └── services/                   # business logic, framework-agnostic
│   │       ├── nlp_engine.py           # sentence tokenizer, verb lexicon, confidence scoring
│   │       ├── classifier.py           # application taxonomy, histogram, unified pipeline
│   │       ├── autocomplete.py         # 2,000+ term lexicon, prefix trie, fuzzy fallback
│   │       ├── exporter.py             # PDF/CSV/JSON/BibTeX/RIS export builders
│   │       └── scrapers/
│   │           ├── base.py             # BaseScraper ABC, RawRecord, HTTP helpers
│   │           ├── sweeper.py          # ScraperManager: concurrency, dedup, SSE progress
│   │           ├── international_papers.py  # 16 global academic sources
│   │           ├── national_papers.py       # 10 Indian academic/repository sources
│   │           ├── patent_engine.py         # 11 international + Indian patent offices
│   │           └── news_engine.py           # 5 review venues + 8 tech news outlets
│   └── tests/
│       └── test_engine.py              # NLP, scraper resilience/concurrency, and API tests
└── frontend/
    └── index.html                      # entire SPA: markup, Tailwind config, and JS logic
```

## 13. Dependencies

**Backend** (`backend/requirements.txt`):

| Package | Version | Purpose |
|---|---|---|
| fastapi | 0.110.0 | Web framework / routing / validation |
| uvicorn[standard] | 0.28.0 | ASGI server |
| motor | 3.3.2 | Async MongoDB driver |
| pymongo | 4.6.2 | MongoDB driver (sync, used by Motor + test cleanup) |
| pydantic[email] | 2.6.4 | Data models & validation (incl. `EmailStr`) |
| pydantic-settings | 2.2.1 | `.env`-backed configuration |
| passlib[bcrypt] | 1.7.4 | Password hashing |
| bcrypt | 4.0.1 | bcrypt backend for passlib |
| python-jose[cryptography] | 3.3.0 | JWT encode/decode |
| httpx | 0.27.0 | Async HTTP client for all scrapers |
| beautifulsoup4 | 4.12.3 | HTML/XML parsing |
| lxml | 5.1.0 | Fast XML/HTML parser backend for bs4 |
| reportlab | 4.1.0 | PDF report generation |
| python-multipart | 0.0.9 | Multipart form support (FastAPI dependency) |
| pytest | 8.1.1 | Test runner |

**Frontend** (loaded via CDN, no package manager):

| Library | Source | Purpose |
|---|---|---|
| Tailwind CSS | `cdn.tailwindcss.com` | Utility-first styling |
| Font Awesome 6.5.1 | cdnjs | Icons |
| Inter, JetBrains Mono | Google Fonts | Typography |

## 14. Testing

**Location:** `backend/tests/test_engine.py` (~800 lines).

**Run tests** (from `backend/`):
```bash
pytest tests/test_engine.py -v
```

**Strategy:**
- Uses a **real MongoDB connection** pointed at a dedicated `ramanlink_eng_test_db` database (set via `DATABASE_NAME` env override before any `app.*` import) rather than mocking the DB layer — integration tests exercise the actual persistence path, and the database is dropped in a module-scoped `cleanup_test_database` fixture teardown.
- External network calls are mocked only at the `ScraperManager.sweep` boundary for the correlate integration tests; real scraper HTTP behavior is covered separately by dedicated resilience/concurrency unit tests using fake `BaseScraper` subclasses (`_TimeoutScraper`, `_HttpErrorScraper`, `_CrashScraper`, `_SlowThenTimeoutScraper`, `_TrackedConcurrencyScraper`).
- **Coverage areas:**
  - `TestTokenizeSentences` — sentence-boundary edge cases (abbreviations, whitespace, missing terminal punctuation).
  - `TestEngineeringVerbLexicon` — lexicon size and suffix/word-boundary matching correctness.
  - `TestConfidenceScoring` — same-sentence/adjacent/same-document/no-overlap tier scoring formulas, including exact clamp boundaries (98% cap, etc.).
  - `TestScraperResilience` — timeout/HTTP-error/unexpected-exception swallowing in `safe_search`, partial-failure tolerance in `sweep`.
  - `TestScraperConcurrency` — semaphore-bounded concurrency, non-serial execution, slow-source isolation.
  - `TestAuthEndpoints`, `TestCorrelateAndRunsEndpoints`, `TestLibraryEndpoints`, `TestSuggestAndResultsEndpoints`, `TestCorrelateStreamEndpoint` — full API integration coverage including auth flows, caching, per-user data scoping, export, and SSE streaming.

## 15. Deployment

- **Build process:** none required for the frontend (static file, CDN-loaded dependencies); backend has no compiled build step (`pip install -r requirements.txt` is sufficient).
- **Local/dev hosting:** `run.sh` starts Uvicorn with `--reload` on `127.0.0.1:8000`; the frontend is opened directly as a static file or served by any static file host pointed at `frontend/`.
- **Production considerations (not yet implemented in-repo):**
  - Set a strong, secret `JWT_SECRET` via environment variable — the default in `config.py` is a placeholder and must never be used in production.
  - Point `MONGODB_URL` at a managed/replicated MongoDB instance (e.g. `mongodb+srv://...`); `run.sh` already special-cases SRV URLs by skipping the local TCP reachability check.
  - Run Uvicorn without `--reload` behind a process manager (e.g. `uvicorn app.main:app --workers N`) or an ASGI server like Gunicorn+UvicornWorker.
  - Tighten CORS (`allow_origins=["*"]` in `main.py`) to the actual frontend origin(s).
  - Serve the frontend from a CDN/static host and update the hardcoded `API_BASE` constant in `index.html` to the production API URL.
  - No CI/CD pipeline is currently defined in this repository.

## 16. Known Issues / Limitations

- **Scrapers depend on third-party site structure/HTML markup**, which can change without notice; `safe_search()` prevents a broken scraper from crashing the whole sweep, but that source will silently yield zero results until its parser is updated.
- Some scrapers (e.g., IEEE Xplore's frontend search endpoint) are explicitly noted in-code as **typically behind bot protection** for unauthenticated scripted callers and may not return live results outside of permitted access.
- **`JWT_SECRET` ships with an insecure default** (`"ramanlink_eng_custom_secret_key_2026"`) — must be overridden via `.env` before any real deployment.
- **CORS is fully open** (`allow_origins=["*"]`) — acceptable for a bearer-token API but should be scoped down for production.
- The NLP engine is **regex/heuristic-based, not a trained ML model** — it does not use spaCy/NLTK or any language model, so complex grammatical relationships (passive voice reordering, coreference across sentences, etc.) may be under- or over-scored relative to a full linguistic parser.
- The frontend hardcodes `API_BASE = 'http://localhost:8000/api'` — must be manually edited for any non-local backend.
- No rate-limiting is implemented on the public `/api/suggest` endpoint or on scraper-triggering `/api/correlate` calls beyond the built-in cache and concurrency semaphore.

## 17. Roadmap / Future Improvements

- Externalize the frontend's `API_BASE` into a build-time/runtime configuration value instead of a hardcoded constant.
- Add authenticated rate-limiting on sweep-triggering endpoints to protect both RAMANLINK-ENG's backend and the third-party sources it scrapes.
- Introduce a proper CI pipeline (lint + `pytest`) and containerization (Dockerfile/docker-compose for API + MongoDB).
- Expand patent jurisdiction coverage and add authenticated/paid-API-key scraper variants for sources currently blocked by bot protection (e.g., IEEE Xplore, Google Scholar).
- Consider an optional ML-based relation extraction model as an alternative confidence-scoring path alongside the current rule-based engine.

## 18. Contributing Guidelines

No `CONTRIBUTING.md` is present in this repository. Suggested baseline workflow given the existing test suite and code conventions:

1. Run `pytest tests/test_engine.py -v` before submitting changes; add tests for new scrapers, scoring rules, or endpoints following the existing `Test*` class structure.
2. New scrapers should subclass `BaseScraper`, set a unique `source_name`, and be registered in `ScraperManager.__init__` (`sweeper.py`).
3. Keep service-layer code (`app/services/*`) framework-agnostic (no FastAPI/Pydantic response-model imports) — routes adapt service output into response models, not the reverse.
4. Match the existing code style: minimal inline comments reserved for non-obvious rationale, type hints throughout, dataclasses for internal transfer objects.

## 19. License

No `LICENSE` file is present in this repository. All rights should be assumed reserved by the project owner until a license is explicitly added.

## 20. Contact / Credits

- **Project:** RAMANLINK-ENG — Engineering Literature and Patent Relation Engine
- No maintainer contact information, credits file, or authorship metadata is currently present in the repository beyond the codebase itself.

---
*This document was generated from the current state of the `ramanlink-eng` codebase (backend FastAPI service + static frontend) on 2026-09-03.*
