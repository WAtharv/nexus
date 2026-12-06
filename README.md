# NEXUS-ENG

**Cross-Keyword Literature & Patent Relation Engine for All Engineering Disciplines**

NEXUS-ENG helps researchers and engineering teams investigate whether two or three technical concepts are genuinely connected. It searches across academic literature, patents, review publications, and technology news, then applies sentence-level NLP analysis to identify and score evidence of a relationship.

Instead of treating two keywords appearing in the same document as proof of a connection, NEXUS-ENG looks for engineering actions that link the concepts and explains the evidence behind each result.

---

## Table of Contents

- [Why NEXUS-ENG?](#why-nexus-eng)
- [Features](#features)
- [How It Works](#how-it-works)
- [Technology Stack](#technology-stack)
- [Project Structure](#project-structure)
- [Getting Started](#getting-started)
- [Configuration](#configuration)
- [Using the Application](#using-the-application)
- [API Overview](#api-overview)
- [Testing](#testing)
- [Deployment](#deployment)
- [Limitations and Notes](#limitations-and-notes)

## Why NEXUS-ENG?

Researching a technical relationship often means searching multiple academic databases, patent offices, and news portals separately. Results come in different formats, and keyword co-occurrence does not necessarily mean that one technology is being used to improve, enable, or affect another.

NEXUS-ENG brings these discovery steps into one workflow:

- Search for up to three related engineering concepts.
- Aggregate records from multiple source categories.
- inspect sentence-level evidence connecting the concepts.
- Compare confidence levels and publication timelines.
- Save useful records and export research results.

**Example research question:** Is graphene being used to improve battery performance, or do the terms simply appear together in unrelated documents?

## Features

### Cross-source discovery

A single search can query the configured source collection in parallel across four record types:

- Research papers
- Patents
- Literature reviews
- Technology news

The project includes international and Indian academic and patent source integrations.

### Sentence-level relationship verification

The NLP engine checks how the search concepts occur in the retrieved text. Evidence is classified into categories such as:

- Same sentence
- Adjacent sentences
- Same document
- Direct match
- No textual overlap

An engineering-verb lexicon helps identify actions that may express a technical relationship. Each record receives a confidence score, a confidence tier, and a readable scoring rationale.

### Confidence scoring and categorization

- Confidence score from 0 to 1.
- HIGH, MODERATE, and LOW confidence tiers.
- Engineering application categorization using a taxonomy with fallback extraction methods.
- Extracted evidence and linking verbs to help users inspect why a result was ranked.

### Research timeline

Run results include publication-year information, including the earliest and latest years represented in the retrieved records and a publication-year histogram.

### Live source telemetry

The streaming search endpoint sends Server-Sent Events (SSE) as sources finish. The frontend can display source status, response latency, and record/evidence counts while a sweep is running.

### Research workspace

- User registration and login with JWT authentication.
- Search history with run details.
- Pin and delete previous runs.
- Personal research library with notes and tags.
- Export to PDF, CSV, JSON, BibTeX, and RIS.
- Engineering-term autocomplete with fuzzy matching and recent search terms.

### Run caching

Identical searches can reuse a user's recent result run for up to 24 hours. A request can bypass the cache when a fresh sweep is required.

## How It Works

```text
User enters 1–3 engineering concepts
                |
                v
       FastAPI receives request
                |
                v
        Check 24-hour run cache
           /          \
        Cache hit    Cache miss
           |             |
           |             v
           |      Parallel source sweep
           |      (bounded concurrency)
           |             |
           |             v
           |       Normalize + deduplicate
           |             |
           |             v
           |       NLP relationship analysis
           |             |
           |             v
           |       Confidence + categorization
           |             |
           |             v
           |       Persist run and records
           |             |
           +-------------+
                |
                v
       Results and research dossier
                |
       Save / inspect / export
```

The application uses a decoupled architecture: a static frontend communicates with a FastAPI backend over JSON APIs and an SSE endpoint. The backend handles source collection, NLP processing, authentication, and persistence.

## Technology Stack

| Layer | Technologies |
|---|---|
| Backend | Python, FastAPI, Uvicorn |
| Database | MongoDB, Motor, PyMongo |
| Validation and settings | Pydantic, pydantic-settings |
| Authentication | JWT, Passlib, bcrypt |
| Source collection | httpx, BeautifulSoup, lxml |
| NLP and ranking | Custom sentence analysis, engineering-verb lexicon, rule-based classification |
| Report generation | ReportLab |
| Frontend | HTML, vanilla JavaScript, Tailwind CSS |
| Icons and typography | Font Awesome, Inter, JetBrains Mono |
| Testing | pytest |

The frontend is a static HTML/JavaScript application. It does not require a JavaScript package manager or frontend build step.

## Project Structure

```text
Nexus/
├── backend/
│   ├── app/
│   │   ├── main.py                 # FastAPI application and router setup
│   │   ├── config.py               # Environment-based configuration
│   │   ├── database.py             # MongoDB connection and indexes
│   │   ├── seed.py                 # Optional demo data seeding
│   │   ├── models/                 # Pydantic and database models
│   │   ├── routes/
│   │   │   ├── auth.py             # Registration, login, current user
│   │   │   ├── correlate.py        # Search, streaming, autocomplete, results
│   │   │   ├── runs.py             # Run history, pinning, deletion, export
│   │   │   └── library.py          # Saved research records
│   │   └── services/
│   │       ├── nlp_engine.py       # Sentence-level relationship analysis
│   │       ├── classifier.py       # Confidence ranking and categorization
│   │       ├── autocomplete.py     # Engineering-term autocomplete
│   │       ├── exporter.py         # PDF/CSV/JSON/BibTeX/RIS exporters
│   │       └── scrapers/           # Academic, patent, review and news sources
│   ├── tests/
│   │   └── test_engine.py
│   ├── requirements.txt
│   └── run.sh
├── frontend/
│   ├── index.html                  # Single-page application
│   └── vercel.json
├── render.yaml
├── PROJECT.md
└── README.md
```

## Getting Started

### Prerequisites

- Python 3.10 or later.
- A running MongoDB instance or a MongoDB Atlas connection string.
- Git (to clone the repository).
- A modern web browser.

### 1. Clone the repository

```bash
git clone <YOUR_REPOSITORY_URL>
cd Nexus
```

### 2. Configure the backend

```bash
cd backend
```

Create a virtual environment:

**Windows (PowerShell)**

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
```

**macOS / Linux**

```bash
python3 -m venv .venv
source .venv/bin/activate
```

Install dependencies:

```bash
pip install -r requirements.txt
```

### 3. Set environment variables

Create a `.env` file inside the `backend/` directory:

```env
MONGODB_URL=mongodb://localhost:27017
DATABASE_NAME=nexus_eng_db

# Replace this with a long, random secret before deployment.
JWT_SECRET=replace_with_a_secure_random_secret
JWT_ALGORITHM=HS256
JWT_EXPIRE_MINUTES=1440

SCRAPER_CONCURRENCY_LIMIT=40
REQUEST_TIMEOUT_SECONDS=12
```

For MongoDB Atlas, set `MONGODB_URL` to the connection string supplied by your Atlas cluster.

### 4. Start the backend

Make sure MongoDB is running, then, from the `backend/` directory:

```bash
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

Alternatively, on a Bash-compatible shell, you can use the included bootstrap script:

```bash
./run.sh
```

### 5. Open the frontend

Open `frontend/index.html` in your browser.

By default, the frontend is configured to call:

```text
http://localhost:8000/api
```

The API base URL is defined in `frontend/index.html` as `API_BASE`. Change it when connecting the frontend to a deployed backend.

### 6. Open API documentation

With the backend running, visit:

- Swagger UI: `http://127.0.0.1:8000/docs`
- ReDoc: `http://127.0.0.1:8000/redoc`
- Health check: `http://127.0.0.1:8000/health`

## Configuration

The backend reads settings from environment variables and `backend/.env`.

| Variable | Default | Description |
|---|---|---|
| `MONGODB_URL` | `mongodb://localhost:27017` | MongoDB connection string |
| `DATABASE_NAME` | `nexus_eng_db` | MongoDB database name |
| `JWT_SECRET` | Development default in config | JWT signing secret; replace before deployment |
| `JWT_ALGORITHM` | `HS256` | JWT signing algorithm |
| `JWT_EXPIRE_MINUTES` | `1440` | Token lifetime in minutes |
| `SCRAPER_CONCURRENCY_LIMIT` | `40` | Maximum concurrent scraper requests |
| `REQUEST_TIMEOUT_SECONDS` | `12` | Per-source request timeout |

**Important:** Never commit real credentials, production database URLs, or private JWT secrets. Use environment variables in your deployment platform.

## Using the Application

1. Register an account or log in.
2. Enter a required primary concept (Channel A).
3. Optionally add a second and third concept (Channels B and C).
4. Choose the number of rows to request per source and start the search.
5. Follow the live source progress information while the search runs.
6. Review the returned records, confidence tiers, evidence types, and extracted sentences.
7. Filter and inspect results.
8. Save useful records to your personal library, add notes/tags, or export a run.
9. Return to the Runs Log to revisit, pin, or delete previous searches.

## API Overview

All application endpoints are under `/api`. Interactive request/response schemas are available at `/docs`.

### Authentication — `/api/auth`

| Method | Endpoint | Description |
|---|---|---|
| POST | `/auth/register` | Register a user |
| POST | `/auth/login` | Log in and receive a JWT |
| GET | `/auth/me` | Get the authenticated user's profile |

### Search and results

| Method | Endpoint | Description |
|---|---|---|
| GET | `/suggest?q=` | Public engineering-term suggestions |
| GET | `/correlate/autocomplete?prefix=` | Authenticated autocomplete |
| POST | `/correlate` | Run a correlation search |
| GET | `/correlate/stream` | Run a search with SSE progress events |
| GET | `/results/{run_id}` | Retrieve a full results dossier |

A typical search request:

```json
{
  "channel_a": "graphene",
  "channel_b": "battery",
  "channel_c": null,
  "bypass_cache": false,
  "rows_per_source": 25
}
```

### Run management — `/api/runs`

| Method | Endpoint | Description |
|---|---|---|
| GET | `/runs` | List the current user's runs |
| GET | `/runs/{run_id}` | Retrieve a run |
| GET | `/runs/{run_id}/records` | List records for a run |
| POST | `/runs/{run_id}/pin` | Toggle a run's pinned state |
| DELETE | `/runs/{run_id}` | Delete a run and its records |
| GET | `/runs/{run_id}/export` | Export a run |

Supported export formats: `pdf`, `csv`, `json`, `bibtex`, and `ris`. The export endpoint also accepts an optional `doc_type` filter.

### Research library — `/api/library`

| Method | Endpoint | Description |
|---|---|---|
| GET | `/library` | List saved records |
| POST | `/library` | Save a record |
| POST | `/library/toggle` | Save or unsave a record |
| PATCH | `/library/{record_id}` | Update notes and tags |
| DELETE | `/library/{record_id}` | Remove a saved record |

Except for registration, login, and public suggestions, endpoints require a JWT bearer token:

```http
Authorization: Bearer <access_token>
```

The SSE endpoint also supports a `token` query parameter for clients that cannot set an Authorization header on the streaming request.

## Testing

The backend test suite is located at `backend/tests/test_engine.py`.

From the `backend/` directory, run:

```bash
pytest tests/test_engine.py -v
```

The tests cover NLP sentence handling and confidence scoring, scraper error handling and concurrency behavior, authentication, search/run endpoints, library operations, autocomplete/results, and SSE behavior.

**Database note:** The project test strategy uses a dedicated MongoDB test database (`nexus_eng_test_db`) and performs database cleanup. Ensure your test environment is configured so tests cannot accidentally target production data.

## Deployment

The repository includes deployment configuration for:

- **Backend:** `render.yaml` defines a Python web service with `backend/` as its root directory.
- **Frontend:** `frontend/vercel.json` is included for static frontend deployment.

For a deployment:

1. Provision a MongoDB database (for example, MongoDB Atlas).
2. Deploy the backend using the Render configuration.
3. Set `MONGODB_URL` and a strong `JWT_SECRET` in the backend service environment.
4. Deploy the `frontend/` directory as a static site on Vercel.
5. Update `API_BASE` in `frontend/index.html` to the deployed backend API URL.
6. Verify the health endpoint, authentication flow, search flow, and exports.

The included Render configuration uses a free web-service plan, but availability and behavior of free hosting tiers can change. Scraping workloads may also be affected by source-site rate limits, network restrictions, or hosting resource limits.

## Limitations and Notes

- Search results depend on the availability, structure, and access policies of external websites. A source may return no results or fail without preventing the other sources from completing.
- The relationship score is an automated heuristic to help prioritize evidence; it is not a substitute for reading the original paper, patent, or article.
- A strong textual relationship does not establish scientific validity, legal novelty, patentability, or freedom to operate.
- Source websites may change their HTML, APIs, robots policies, or rate limits, which can require scraper maintenance.
- The project uses external CDN assets for parts of the frontend, so those assets require an internet connection.
- The frontend currently uses a configured API base URL; update it for your own deployment.

---

## License

No license file was present in the supplied project archive. Add a `LICENSE` file and update this section before distributing the project as open source.
