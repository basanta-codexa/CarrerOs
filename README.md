# CareerOS

AI-assisted job search tool that finds relevant jobs, explains how they match your profile,
and prepares tailored applications. Nothing is submitted without your review and approval.

Early development. Resume ingestion, profile storage, job discovery, matching,
evidence-backed resume tailoring, and application preparation with human approval are
implemented. Job search can run automatically across startup, MNC, and service-based
company boards, using Groq to plan search titles from your profile. Automatic
submission is not implemented; approval is required before any submission can happen.

## Requirements

- Python 3.12+

## Setup

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e "backend[dev]"
```

Copy `.env.example` to `.env` if you want to change the defaults. SQLite is used by
default; set `DB_HOST`, `DB_NAME`, and `DB_USER` (plus `DB_PASSWORD` if needed) to use
Postgres instead, and install the driver with `pip install -e "backend[postgres]"`.

Start the API:

```powershell
uvicorn app.main:create_app --factory --app-dir backend --reload
```

The API runs at `http://127.0.0.1:8000`. `GET /health` returns `{"status": "ok"}`.

## Tests

Run from `backend/`:

```powershell
python -m pytest
ruff check .
ruff format --check .
```

## Configuration

Settings are read from environment variables or `.env`.

| Variable | Default | Description |
| --- | --- | --- |
| `APP_NAME` | `CareerOS` | Application name |
| `ENVIRONMENT` | `development` | Environment name |
| `LOG_LEVEL` | `INFO` | Log level |
| `DATABASE_URL` | `sqlite+pysqlite:///./storage/careeros.db` | Database connection string |
| `STORAGE_PATH` | `./storage/files` | Directory for uploaded resumes |
| `GROQ_API_KEY` | unset | Groq key for AI-planned search titles (never logged) |
| `GROQ_MODEL` | `openai/gpt-oss-20b` | Groq chat model used for query planning |
| `GROQ_API_BASE` | `https://api.groq.com/openai/v1` | Groq OpenAI-compatible endpoint |
| `GROQ_TIMEOUT_SECONDS` | `20` | Groq request timeout |

To use Postgres, set `DB_HOST`, `DB_NAME`, and `DB_USER` (plus optional `DB_PORT`,
`DB_PASSWORD`, `DB_SSLMODE`); these take precedence over `DATABASE_URL`.

Logs are written to stdout as one JSON object per line.

## API

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/health` | Health check |
| `POST` | `/api/v1/resumes/upload` | Upload a PDF or DOCX resume (max 5 MB) and create a draft profile |
| `GET` | `/api/v1/resumes` | List uploaded resumes |
| `GET` | `/api/v1/profile` | Get the latest candidate profile |
| `POST` | `/api/v1/profile/confirm` | Confirm all unreviewed profile claims |
| `GET` | `/api/v1/jobs` | List discovered jobs, optionally filtered by `segment` (`startup`, `mnc`, `service_based`) |
| `GET` | `/api/v1/jobs/{id}` | Get one job |
| `POST` | `/api/v1/jobs/smart-search` | Automated search: plan titles with Groq, seed all segments, then discover |
| `POST` | `/api/v1/jobs/discover` | Run enabled job sources and store new listings; accepts an optional `segment` filter |
| `POST` | `/api/v1/jobs/{id}/match` | Match a job against the latest profile |
| `POST` | `/api/v1/jobs/{id}/tailor` | Select confirmed evidence and render a reviewable resume draft |
| `GET` | `/api/v1/job-sources` | List configured job sources with their segment and company name |
| `POST` | `/api/v1/job-sources/seed` | Verify and register catalog sources (`{"segment": "startup"}`, `mnc`, `service_based`, or `all`; default `all`) |
| `POST` | `/api/v1/applications` | Prepare a reviewable application for a job (`{"job_id": ...}`) |
| `GET` | `/api/v1/applications` | List applications, optionally filtered by `job_id` or `status` |
| `GET` | `/api/v1/applications/{id}` | Get one application |
| `POST` | `/api/v1/applications/{id}/approve` | Approve the exact prepared resume for submission |
| `POST` | `/api/v1/applications/{id}/reject` | Reject a prepared application with an optional reason |

## Job sources and smart search

CareerOS ships a curated catalog of verified public job boards, tagged by company
segment:

- `startup` - early-stage and AI-lab startups (Greenhouse, Lever, Ashby)
- `mnc` - large multinational product companies (Greenhouse, Ashby, Lever)
- `service_based` - IT services, consulting, and agencies (Greenhouse, Ashby,
  SmartRecruiters)

Seeding probes each board once and registers only the ones that respond; existing
sources are skipped and missing segment metadata is backfilled.

The fastest way to search everything is one call:

```powershell
curl -X POST http://127.0.0.1:8000/api/v1/jobs/smart-search `
  -H "Content-Type: application/json" -d "{}"
```

Smart search:

1. Reads the latest confirmed candidate profile.
2. Asks Groq to plan 8-15 short search titles from your real skills, projects, and
   experience (no hard-coded title list). If `GROQ_API_KEY` is not configured and you
   pass `titles`, it falls back to deterministic title expansion.
3. Seeds the catalogs for the requested segments (all three by default), verifying
   each board live.
4. Discovers matching roles across every enabled source in those segments.

Optional body fields: `titles` (hints), `locations`, `remote_only`, `limit`,
`segments` (for example `["startup", "mnc"]`), and `seed_sources` (set `false` to
search already-registered sources only). The response reports the planned titles,
`query_source` (`groq` or `fallback`), per-segment seed counts, unverified boards, and
per-source discovery stats. Segment tags never boost match scores; scores stay
evidence-based.

### Automated runs (CLI)

The same flow is available without the HTTP server, which makes it easy to run on a
schedule:

```powershell
careeros smart-search                       # all segments, Groq-planned titles
careeros smart-search --segment startup --segment mnc
careeros smart-search --title "AI Engineer" --remote-only --limit 100
careeros smart-search --no-seed --json      # machine-readable output for scripts
```

Run it from the repository root so `.env` (database + Groq settings) is picked up.
`--json` keeps stdout pure JSON; logs always go to stderr. Exit codes: `0` success,
`1` unexpected failure, `2` invalid input (for example no confirmed profile yet),
`3` query planning failed.

Daily at 09:00 with cron (Linux/macOS):

```cron
0 9 * * * cd /path/to/CareerOS && .venv/bin/careeros smart-search >> storage/smart-search.log 2>&1
```

Daily at 09:00 with Windows Task Scheduler:

```powershell
schtasks /create /tn "CareerOS Smart Search" /sc daily /st 09:00 `
  /tr "\"C:\path\to\CareerOS\.venv\Scripts\careeros.exe\" smart-search"
```

## Frontend

React + Vite + TypeScript app in `frontend/`. It talks to the API through the
Vite dev proxy (`/api` → `http://127.0.0.1:8000`), so no CORS configuration is
needed. Start the backend first (see Setup), then:

```powershell
cd frontend
npm install
npm run dev
```

The UI runs at `http://127.0.0.1:5173`. Other commands: `npm run build`
(type-check + production build), `npm run preview`, `npm run lint`,
`npm test` (Vitest + Testing Library unit/component tests). Set
`VITE_API_BASE_URL` to point the built app at a differently hosted API.

For production, build once and let the backend serve everything from one
process — the API at `/api/v1` and the UI at `/`:

```powershell
cd frontend
npm run build
cd ..
uvicorn app.main:create_app --factory --app-dir backend --port 8000
```

Then open `http://127.0.0.1:8000`. Serving is automatic when
`frontend/dist` exists (override with `FRONTEND_DIST_PATH`); rebuild the
frontend after UI changes to pick them up.

## Layout

```text
backend/app/
  api/          HTTP routes and dependencies
  cli.py        `careeros` command-line interface (scheduled smart-search runs)
  database/     SQLAlchemy models, session, repositories
  domain/       Pydantic domain models and pure logic
  ingestion/    Resume text extraction, section splitting, parsing
  integrations/ Job board adapters (Greenhouse, Lever, Ashby, SmartRecruiters), Groq client
  services/     File storage, resume upload, profile review, discovery, query planning, smart search, source seeding, applications
backend/tests/  Unit and API tests
```
