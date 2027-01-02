# CareerOS

I built CareerOS to run my own job search without the tab-hoarding and
copy-paste tailoring. It's a small self-hosted app (FastAPI backend, React
frontend) that:

- turns a resume into a profile I review and confirm, claim by claim
- searches 71 company job boards on demand, or on a schedule
- scores each posting against my confirmed experience and shows its work
- drafts a tailored resume per job and waits for me to approve it
- lets me delete uploaded resumes, profile data, prepared applications, or all
  my candidate data from the Data page

It never submits applications. Approval is a deliberate click, bound to the
exact resume content — edit the resume afterwards and the approval no longer
counts. Retention rules and deletion details are in `docs/data-retention.md`.

## Quick start

Backend:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e "backend[dev]"
Copy-Item .env.example .env
uvicorn app.main:create_app --factory --app-dir backend --reload
```

Frontend, in a second terminal:

```powershell
cd frontend
npm install
npm run dev
```

Backend at `http://127.0.0.1:8000`, UI at `http://127.0.0.1:5173` (Vite proxies
`/api` to the backend). SQLite is the default database; set `DB_HOST`,
`DB_NAME`, and `DB_USER` in `.env` and `pip install -e "backend[postgres]"` to
use Postgres instead.

For production, build the frontend once (`npm run build` in `frontend/`) and
start only the backend — it serves the UI at `/` and the API at `/api/v1` from
the same process.

If you set `CAREEROS_API_TOKEN` to allow remote clients, the UI needs the same
token as `VITE_API_TOKEN` when you run `npm run build`; the root `.env` works
for this too. Vite bakes `VITE_*` values into the JS bundle, so anyone who can
fetch the UI can read the token. Put the app behind TLS and a reverse proxy or
VPN if it is reachable beyond a trusted network.

## The flow

1. **Profile.** Upload a PDF or DOCX resume. The parser extracts skills,
   education, experience, and projects into a draft. Nothing extracted is
   trusted automatically: every claim starts as *unreviewed* and only counts
   once I confirm it. Bad extraction is normal — the review step exists
   because of it.
2. **Search.** A search plans titles from the confirmed profile (Groq does
   this when `GROQ_API_KEY` is set; otherwise a set of requested titles is
   expanded deterministically), seeds any missing boards, then fetches
   matching postings. A full run across all segments takes a few minutes.
3. **Review.** Each job gets a score built from evidence I can inspect:
   matched requirements with the profile items behind them, gaps, unconfirmed
   evidence, and eligibility problems (seniority, years of experience,
   location). Boards are tagged `startup`, `mnc`, or `service_based`, but the
   tag never changes the score. The score is a heuristic fit signal, not a
   chance of getting hired; every rule and weight is written down in
   `docs/matching-methodology.md`, and I keep a small hand-labelled evaluation
   set and the current ranking metrics in `docs/matching-evaluation.md` so
   score changes are measured rather than guessed.
4. **Apply.** Preparing an application re-renders my resume from confirmed
   evidence only, picks bullets relevant to that job, and checks every bullet
   against the profile text (the "factuality" check). I approve or reject it
   in the UI. That's the end of the automation.

## Things that caught me out

- **Old postings never die.** As of 2026-12-30 our database has zero postings
  from the last 7 days and 119 from over a year ago — Palantir still lists a
  Forward Deployed Engineer requisition whose posting date is 2009. Those
  boards genuinely keep them open, so fetch-time filtering can't help. The
  jobs page defaults to the last 30 days; switch to "Any time" to see the
  whole pile. Closed or unlisted postings *are* skipped when fetching, where
  the board exposes that signal.
- **SmartRecruiters hides descriptions.** Its list endpoint returns titles
  only, so we fetch the full posting only when the title already matches.
- **Scores are only as good as the profile.** Let unreviewed claims through
  and matching will happily use extraction mistakes. Confirm carefully.
- **Groq is optional.** Without a key, smart search needs titles passed in
  explicitly and expands them with fixed rules. The rest of the app doesn't
  care.

## Configuration

Settings come from the environment or `.env` (see `.env.example`). The ones
that matter:

| Variable | Default | Notes |
| --- | --- | --- |
| `DATABASE_URL` | SQLite file under `storage/` | Overridden by the `DB_*` group below |
| `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_SSLMODE` | unset | Postgres; used when host, name, and user are all set |
| `STORAGE_PATH` | `./storage/files` | Uploaded resumes |
| `FRONTEND_DIST_PATH` | `frontend/dist` | Built UI the backend serves; point elsewhere if you build separately |
| `CAREEROS_API_TOKEN` | unset | Shared token for `/api/*` (`Authorization: Bearer …` or `X-API-Key`). Unset means only localhost clients are allowed |
| `VITE_API_TOKEN` | unset | Frontend copy of the token, read from the root `.env` or environment at build/dev time; embedded in the bundle |
| `VITE_API_BASE_URL` | unset | API origin for a separately hosted UI; defaults to the same origin |
| `RATE_LIMIT_PER_MINUTE` | `240` | Per-client request cap on `/api/*`; `0` disables it |
| `SEARCH_RUN_MAX_ATTEMPTS` | `3` | Attempts before an unexpected smart-search failure is final |
| `SEARCH_RUN_RETRY_DELAY_SECONDS` | `2` | Delay before retrying a failed smart-search run |
| `GROQ_API_KEY` | unset | Enables AI-planned search titles |
| `GROQ_MODEL` | `openai/gpt-oss-20b` | Any Groq chat model with JSON mode works |
| `LOG_LEVEL` | `INFO` | JSON logs, one object per line |

## Searching on a schedule

The CLI runs the same search without the server:

```powershell
careeros smart-search                                              # everything, seeded
careeros smart-search --segment startup --remote-only --limit 100
careeros smart-search --no-seed --json                             # machine-readable
```

Exit codes: `0` fine, `1` unexpected failure, `2` bad input (e.g. no confirmed
profile), `3` title planning failed. Run it from the repo root so `.env` is
found. Daily at 09:00:

```cron
0 9 * * * cd /path/to/CareerOS && .venv/bin/careeros smart-search >> storage/smart-search.log 2>&1
```

```powershell
schtasks /create /tn "CareerOS Smart Search" /sc daily /st 09:00 `
  /tr "\"C:\path\to\CareerOS\.venv\Scripts\careeros.exe\" smart-search"
```

Search options (CLI flags mirror the API body): `--title` hints (repeatable,
comma-separated), `--location`, `--remote-only`, `--limit` per source, and
`--segment` (repeatable; default all three). The response lists the titles
actually searched, seed counts, unverified boards, and per-source statistics.

## API

FastAPI publishes interactive docs at `/docs` while the server runs — that's
the reference, this README won't duplicate it. Everything the UI uses lives
under `/api/v1` (resumes, profile, jobs, job-sources, applications, plus
`GET /health`).

## Development

```powershell
# backend, from the repo root
python -m pytest backend
ruff check backend
ruff format --check backend

# frontend
cd frontend
npm test
npm run lint
npm run build
```

Both suites run in GitHub Actions on every push and pull request
(`.github/workflows/ci.yml`). The backend suite includes an end-to-end workflow
test (`backend/tests/test_end_to_end_workflow.py`) that uploads a synthetic
resume, reviews claims one by one, discovers fixture jobs, matches, tailors,
checks factuality, and approves an application.

PostgreSQL integration tests (`backend/tests/test_postgres_integration.py`) are
skipped unless `CAREEROS_TEST_POSTGRES_URL` is set. They connect to the
`postgres` maintenance database, create a throwaway database for each test, and
drop it afterwards. The database named in the URL supplies connection settings
only and is not modified, but the role still needs permission to create and
drop databases. CI runs these tests against a `postgres:16` service on every
push and pull request.

```powershell
pip install -e "backend[dev,postgres]"
$env:CAREEROS_TEST_POSTGRES_URL = "postgresql+psycopg://postgres:postgres@localhost:5432/postgres"
python -m pytest backend/tests/test_postgres_integration.py
```

### Database changes

The schema is managed with Alembic; migrations live in `backend/migrations/versions/`.
The app brings the database to the latest revision on startup, so normal use needs
no manual steps. Older databases created before Alembic existed are detected by
their tables and stamped with the baseline revision (`0001`) before upgrading.

To change a model, generate a migration from `backend/`:

```powershell
alembic revision --autogenerate -m "what changed" --rev-id 0002
```

Read the generated file before keeping it — autogenerate misses renames and data
backfills. Then run the tests; `test_migrations.py` checks fresh, legacy, and
repeat startups.

## Layout

```text
backend/app/
  api/          routes: resumes, profile, jobs, applications, sources
  cli.py        the `careeros` command
  database/     models and repositories
  domain/       matching, eligibility, tailoring, parsing rules
  ingestion/    resume text extraction and section parsing
  integrations/ Greenhouse / Lever / Ashby / SmartRecruiters adapters, Groq client
  services/     uploads, discovery, query planning, smart search, applications
frontend/src/
  api/          typed client + response types mirroring the backend models
  components/   badges and other shared bits
  lib/          labels and date formatting
  pages/        Home, Profile, Search, Jobs, Job detail, Applications, Data
  *.test.tsx    tests, next to the code they cover
backend/migrations/  Alembic environment and versioned schema migrations
backend/tests/  pytest suite
```

## What it doesn't do

- Submit applications anywhere. Approval is recorded; sending is your job.
- Scrape login-walled sites. Only public board APIs (Greenhouse, Lever,
  Ashby, SmartRecruiters) are read — no LinkedIn/Indeed scraping, no bypassing
  access controls.
- Guarantee freshness. Results are as of the last search run; run it on a
  schedule if you care.
- Decide seniority for you. Eligibility flags obvious mismatches (e.g. a
  staff role needing 8+ years against an internship-only profile); the rest
  is judgement, yours included.
