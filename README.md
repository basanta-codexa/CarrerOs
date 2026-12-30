# CareerOS

CareerOS is a self-hosted, human-supervised job search agent. It parses your
resume into a structured profile, finds matching roles across 71 public company
job boards, scores them against your confirmed experience, and prepares tailored
applications for your review. Nothing is submitted without your explicit
approval.

## How it works

1. **Profile** — Upload a PDF or DOCX resume. Skills, education, experience, and
   projects are extracted into a draft profile. Every extracted claim starts as
   *unreviewed*; you confirm what is accurate before it is used anywhere.
2. **Search** — A search run plans titles from your confirmed profile (Groq,
   with a deterministic fallback when no API key is set), then fetches matching
   postings from boards tagged `startup`, `mnc`, or `service_based`. Closed or
   unlisted postings are skipped. The jobs UI defaults to postings from the
   last 30 days.
3. **Review** — Each job shows an evidence-based match score, eligibility issues
   (seniority, required years of experience, location), matched requirements,
   and gaps. Segment tags never affect scores.
4. **Apply** — Preparing an application builds a tailored resume draft from
   confirmed evidence only and runs a factuality check. Approval is bound to
   the exact resume content hash; any later change requires re-approval.
   CareerOS does not submit applications.

## Quick start

### Backend

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e "backend[dev]"
Copy-Item .env.example .env
uvicorn app.main:create_app --factory --app-dir backend --reload
```

The API runs at `http://127.0.0.1:8000` (`GET /health` returns
`{"status": "ok"}`). SQLite is used by default. For Postgres, set `DB_HOST`,
`DB_NAME`, and `DB_USER` (plus `DB_PASSWORD` if needed) in `.env` and install
the driver with `pip install -e "backend[postgres]"`.

### Frontend (development)

In a second terminal:

```powershell
cd frontend
npm install
npm run dev
```

The UI runs at `http://127.0.0.1:5173` and proxies `/api` to the backend, so no
CORS configuration is needed.

### Production (single process)

Build the frontend once; the backend then serves the API and the UI from one
process:

```powershell
cd frontend
npm run build
cd ..
uvicorn app.main:create_app --factory --app-dir backend --port 8000
```

Open `http://127.0.0.1:8000`. Serving is automatic when `frontend/dist`
exists; set `FRONTEND_DIST_PATH` to override the location.

## Configuration

Settings come from environment variables or `.env` (see `.env.example`).

| Variable | Default | Description |
| --- | --- | --- |
| `APP_NAME` | `CareerOS` | Application name |
| `ENVIRONMENT` | `development` | Environment name |
| `LOG_LEVEL` | `INFO` | Log level (JSON lines to stdout) |
| `DATABASE_URL` | `sqlite+pysqlite:///./storage/careeros.db` | Database connection string |
| `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_SSLMODE` | unset | Postgres settings; take precedence over `DATABASE_URL` when host, name, and user are set |
| `STORAGE_PATH` | `./storage/files` | Directory for uploaded resumes |
| `FRONTEND_DIST_PATH` | auto-detected | Built frontend directory served by the backend |
| `GROQ_API_KEY` | unset | Groq API key for AI-planned search titles (never logged) |
| `GROQ_MODEL` | `openai/gpt-oss-20b` | Groq chat model used for query planning |
| `GROQ_API_BASE` | `https://api.groq.com/openai/v1` | Groq OpenAI-compatible endpoint |
| `GROQ_TIMEOUT_SECONDS` | `20` | Groq request timeout |
| `VITE_API_BASE_URL` | unset (dev proxy) | Frontend only: API base URL for a separately hosted backend |

## Job search

Sources are a curated catalog of 71 public job boards (Greenhouse, Lever,
Ashby, SmartRecruiters), tagged by segment:

- `startup` — early-stage and AI-lab companies
- `mnc` — large multinational product companies
- `service_based` — IT services, consulting, and agencies

Seeding probes each board once against its public API and registers only those
that respond. Seeding is idempotent: existing sources are skipped and missing
metadata (company name, segment) is backfilled.

A full search — plan titles, seed missing sources, discover postings — is one
call:

```powershell
curl -X POST http://127.0.0.1:8000/api/v1/jobs/smart-search `
  -H "Content-Type: application/json" -d "{}"
```

It can also run headless on a schedule via the `careeros` CLI (same flow,
exit codes `0` ok / `1` failure / `2` invalid input / `3` planning failed):

```powershell
careeros smart-search
careeros smart-search --segment startup --segment mnc --remote-only --limit 100
careeros smart-search --no-seed --json
```

Run the CLI from the repository root so `.env` is picked up. Examples for daily
09:00 runs:

```cron
0 9 * * * cd /path/to/CareerOS && .venv/bin/careeros smart-search >> storage/smart-search.log 2>&1
```

```powershell
schtasks /create /tn "CareerOS Smart Search" /sc daily /st 09:00 `
  /tr "\"C:\path\to\CareerOS\.venv\Scripts\careeros.exe\" smart-search"
```

Optional smart-search fields: `titles` (hints), `locations`, `remote_only`,
`limit`, `segments`, `seed_sources`. The response reports the planned titles,
whether they came from Groq or the deterministic fallback, seed outcomes,
unverified boards, and per-source discovery statistics.

## API

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/health` | Health check |
| `POST` | `/api/v1/resumes/upload` | Upload a PDF or DOCX resume (max 5 MB); creates a draft profile |
| `GET` | `/api/v1/resumes` | List uploaded resumes |
| `GET` | `/api/v1/profile` | Latest candidate profile |
| `POST` | `/api/v1/profile/confirm` | Confirm all unreviewed claims |
| `GET` | `/api/v1/jobs` | Discovered jobs; optional `segment` filter |
| `GET` | `/api/v1/jobs/{id}` | One job |
| `POST` | `/api/v1/jobs/smart-search` | Plan titles, seed catalogs, discover postings |
| `POST` | `/api/v1/jobs/discover` | Discover postings from enabled sources; optional `segment` filter |
| `POST` | `/api/v1/jobs/{id}/match` | Score a job against the latest profile |
| `POST` | `/api/v1/jobs/{id}/tailor` | Build a tailored resume draft from confirmed evidence |
| `GET` | `/api/v1/job-sources` | Registered job sources |
| `POST` | `/api/v1/job-sources/seed` | Verify and register catalog sources (`startup` / `mnc` / `service_based` / `all`) |
| `POST` | `/api/v1/applications` | Prepare an application for a job (`{"job_id": ...}`) |
| `GET` | `/api/v1/applications` | Applications; optional `job_id` / `status` filters |
| `GET` | `/api/v1/applications/{id}` | One application |
| `POST` | `/api/v1/applications/{id}/approve` | Approve the exact prepared resume (optional note) |
| `POST` | `/api/v1/applications/{id}/reject` | Reject a prepared application (optional reason) |

## Development

Backend (from the repository root):

```powershell
python -m pytest backend
ruff check backend
ruff format --check backend
```

Frontend:

```powershell
cd frontend
npm test
npm run lint
npm run build
```

Pushes and pull requests run both suites in GitHub Actions (`.github/workflows/ci.yml`).

## Project layout

```text
backend/app/
  api/          HTTP routes and dependencies
  cli.py        `careeros` command-line interface
  database/     SQLAlchemy models, session, repositories
  domain/       Pydantic domain models and pure logic (matching, tailoring, eligibility)
  ingestion/    Resume text extraction, section splitting, parsing
  integrations/ Job board adapters (Greenhouse, Lever, Ashby, SmartRecruiters), Groq client
  services/     Uploads, profile review, discovery, query planning, smart search, applications
backend/tests/  Backend unit and API tests
frontend/src/
  api/          Typed API client and response models
  components/   Shared UI components (badges)
  lib/          Formatting helpers (labels, dates)
  pages/        Home, Jobs, Job detail, Applications, Profile, Search
  *.test.tsx    Vitest tests, beside the code they cover
```

## Principles

- **Evidence over inference.** Scores cite confirmed profile claims; gaps and
  unreviewed evidence are shown, not hidden. Tailored resumes contain only
  confirmed claims, verbatim.
- **Approval is mandatory.** An application cannot move forward without your
  explicit approval of the exact resume content. There is no automatic
  submission.
- **Deterministic by default.** Parsing, matching, and eligibility are
  rule-based. The only model call plans search titles, and every source
  degrades gracefully without it.
- **Public APIs only.** Boards are read through their public posting APIs and
  verified live at seed time; sources that stop responding are reported, not
  silently trusted.
