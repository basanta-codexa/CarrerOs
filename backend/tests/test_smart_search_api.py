from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.database.models import SearchRunRecord
from app.database.repositories.candidate_profiles import CandidateProfileRepository
from app.database.repositories.job_sources import JobSourceRepository
from app.database.repositories.search_runs import SearchRunRepository
from app.database.session import session_scope
from app.domain.candidate import CandidateProfile, Project, Skill, VerificationStatus
from app.domain.jobs import JobListing
from app.integrations.job_sources.catalog import (
    ALL_SEGMENTS,
    SEGMENT_ALL,
    SERVICE_BASED_CATALOG,
    STARTUP_CATALOG,
    catalog_for,
)
from app.integrations.job_sources.fixture import FixtureJobSource
from app.integrations.llm.groq import GroqError
from app.main import create_app
from app.services.search_runs import SearchRunManager
from app.services.source_verification import SourceVerificationResult

CONFIRMED = VerificationStatus.CANDIDATE_CONFIRMED


@pytest.fixture
def fake_probe(monkeypatch):
    calls: list[str] = []

    def _verify(*, name, source_type, configuration, builder=None):
        calls.append(name)
        return SourceVerificationResult(
            ok=True,
            source_name=name,
            fetched_count=1,
            sample_title="AI Engineer",
        )

    monkeypatch.setattr("app.services.source_seeding.verify_source", _verify)
    return calls


def _app(tmp_path, *, groq_key: str | None = None, **overrides):
    kwargs: dict = dict(overrides)
    if groq_key is not None:
        kwargs["groq_api_key"] = groq_key
    app = create_app(
        Settings(
            _env_file=None,
            database_url="sqlite+pysqlite:///:memory:",
            storage_path=str(tmp_path / "files"),
            **kwargs,
        )
    )
    # In-memory SQLite shares one connection across threads, so run the
    # background job inline in API tests; the worker thread is exercised
    # separately against a file database.
    app.state.search_runs = SearchRunManager(
        app.state.session_factory, app.state.settings, inline=True
    )
    return app


def _add_profile(app) -> int:
    with session_scope(app.state.session_factory) as session:
        saved = CandidateProfileRepository(session).save(
            CandidateProfile(
                full_name="Demo Candidate",
                experience_level="fresher",
                summary="Entry-level AI engineer focused on NLP.",
                skills=[
                    Skill(canonical_name="Python", verification_status=CONFIRMED),
                    Skill(canonical_name="PyTorch", verification_status=CONFIRMED),
                ],
                projects=[
                    Project(
                        name="RAG assistant",
                        description="Built a RAG assistant with Python and PyTorch.",
                        technologies=["Python", "PyTorch"],
                        verification_status=CONFIRMED,
                    )
                ],
            )
        )
        return saved.profile_version


def _install_fake_sources(monkeypatch, *, title: str = "AI Engineer") -> None:
    def _build(record):
        company = (record.configuration or {}).get("company_name") or record.name
        slug = record.name.replace(":", "-")
        return FixtureJobSource(
            [
                JobListing(
                    source=record.name,
                    external_id="1",
                    company=company,
                    title=title,
                    canonical_url=f"https://example.com/{slug}/1",
                )
            ],
            name=record.name,
        )

    monkeypatch.setattr("app.services.smart_search.build_source", _build)


def test_smart_search_requires_profile_when_no_titles(tmp_path, fake_probe) -> None:
    app = _app(tmp_path)
    client = TestClient(app)

    response = client.post("/api/v1/jobs/smart-search", json={})

    assert response.status_code == 202
    body = response.json()
    assert body["status"] == "failed"
    assert body["attempts"] == 1
    assert "no candidate profile" in body["error"]
    assert body["result"] is None
    assert fake_probe == []
    assert client.get("/api/v1/job-sources").json() == []


def test_unknown_segment_returns_400(tmp_path, fake_probe) -> None:
    app = _app(tmp_path)
    _add_profile(app)
    client = TestClient(app)

    response = client.post("/api/v1/jobs/smart-search", json={"segments": ["unicorn"]})

    assert response.status_code == 400
    assert "unknown segment" in response.json()["detail"]
    assert fake_probe == []


def test_smart_search_fallback_seeds_and_searches_all_segments(
    tmp_path, fake_probe, monkeypatch
) -> None:
    app = _app(tmp_path)
    _add_profile(app)
    _install_fake_sources(monkeypatch)
    client = TestClient(app)

    response = client.post(
        "/api/v1/jobs/smart-search", json={"titles": ["AI Engineer"]}
    )

    assert response.status_code == 202
    run = response.json()
    assert run["status"] == "succeeded"
    assert run["error"] is None
    body = run["result"]
    assert body["profile_version"] == 1
    assert body["query_source"] == "fallback"
    assert "GROQ_API_KEY" in body["query_note"]
    assert body["titles"][0] == "AI Engineer"
    assert "machine learning engineer" in body["titles"]
    assert set(body["segments"]) == set(ALL_SEGMENTS)
    total_sources = len(catalog_for(SEGMENT_ALL))
    assert body["seed_registered"] == total_sources
    assert body["seed_existing"] == 0
    assert body["seed_unverified"] == 0
    assert body["unverified_sources"] == []
    assert body["new"] == total_sources
    assert body["errors"] == 0
    assert len(body["per_source"]) == total_sources
    assert {row["segment"] for row in body["per_source"]} == set(ALL_SEGMENTS)

    stored = client.get("/api/v1/jobs", params={"page_size": 100}).json()
    assert stored["total"] == total_sources
    assert len(stored["items"]) == total_sources
    service_jobs = client.get(
        "/api/v1/jobs", params={"segment": "service_based"}
    ).json()
    assert service_jobs["total"] == len(SERVICE_BASED_CATALOG)

    fetched = client.get(f"/api/v1/jobs/smart-search/runs/{run['id']}").json()
    assert fetched["status"] == "succeeded"
    assert fetched["attempts"] == 1
    assert fetched["result"]["new"] == total_sources
    assert fetched["started_at"] is not None
    assert fetched["finished_at"] is not None
    recent = client.get("/api/v1/jobs/smart-search/runs").json()
    assert [row["id"] for row in recent] == [run["id"]]

    missing = client.get("/api/v1/jobs/smart-search/runs/999999")
    assert missing.status_code == 404


def test_smart_search_uses_groq_planned_titles(
    tmp_path, fake_probe, monkeypatch
) -> None:
    app = _app(tmp_path, groq_key="gsk_test_only")
    _add_profile(app)
    _install_fake_sources(monkeypatch, title="Forward Deployed Engineer")
    calls: list[tuple[str, str]] = []

    def fake_complete_json(self, *, system, user, **kwargs):
        calls.append((self.model, user))
        return {"titles": ["Forward Deployed Engineer", "AI Engineer"]}

    monkeypatch.setattr(
        "app.integrations.llm.groq.GroqClient.complete_json", fake_complete_json
    )
    client = TestClient(app)

    response = client.post("/api/v1/jobs/smart-search", json={"segments": ["startup"]})

    assert response.status_code == 202
    run = response.json()
    assert run["status"] == "succeeded"
    body = run["result"]
    assert body["query_source"] == "groq"
    assert body["query_model"] == "openai/gpt-oss-20b"
    assert body["query_note"] is None
    assert body["titles"] == ["Forward Deployed Engineer", "AI Engineer"]
    assert body["segments"] == ["startup"]
    assert body["seed_registered"] == len(STARTUP_CATALOG)
    assert body["new"] == len(STARTUP_CATALOG)
    assert len(calls) == 1
    assert "Python" in calls[0][1]
    assert "PyTorch" in calls[0][1]


def test_smart_search_groq_failure_without_titles_returns_503(
    tmp_path, fake_probe, monkeypatch
) -> None:
    app = _app(tmp_path, groq_key="gsk_test_only")
    _add_profile(app)

    def fake_complete_json(self, *, system, user, **kwargs):
        raise GroqError("HTTP 429")

    monkeypatch.setattr(
        "app.integrations.llm.groq.GroqClient.complete_json", fake_complete_json
    )
    client = TestClient(app)

    response = client.post("/api/v1/jobs/smart-search", json={})

    assert response.status_code == 202
    body = response.json()
    assert body["status"] == "failed"
    assert "Groq query planning failed" in body["error"]
    assert body["result"] is None
    assert fake_probe == []
    assert client.get("/api/v1/job-sources").json() == []


def test_smart_search_groq_failure_with_titles_falls_back(
    tmp_path, fake_probe, monkeypatch
) -> None:
    app = _app(tmp_path, groq_key="gsk_test_only")
    _add_profile(app)
    _install_fake_sources(monkeypatch)

    def fake_complete_json(self, *, system, user, **kwargs):
        raise GroqError("HTTP 429")

    monkeypatch.setattr(
        "app.integrations.llm.groq.GroqClient.complete_json", fake_complete_json
    )
    client = TestClient(app)

    response = client.post(
        "/api/v1/jobs/smart-search",
        json={"titles": ["AI Engineer"], "segments": ["startup"]},
    )

    assert response.status_code == 202
    run = response.json()
    assert run["status"] == "succeeded"
    body = run["result"]
    assert body["query_source"] == "fallback"
    assert "Groq query planning failed" in body["query_note"]
    assert body["seed_registered"] == len(STARTUP_CATALOG)
    assert body["new"] == len(STARTUP_CATALOG)


def test_smart_search_can_skip_seeding(tmp_path, fake_probe, monkeypatch) -> None:
    app = _app(tmp_path)
    _add_profile(app)
    _install_fake_sources(monkeypatch)
    with session_scope(app.state.session_factory) as session:
        JobSourceRepository(session).add(
            name="ashby:onlyone",
            source_type="ashby",
            configuration={
                "board_name": "onlyone",
                "company_name": "Only One",
                "segment": "startup",
            },
        )
    client = TestClient(app)

    response = client.post(
        "/api/v1/jobs/smart-search",
        json={
            "titles": ["AI Engineer"],
            "segments": ["startup"],
            "seed_sources": False,
        },
    )

    assert response.status_code == 202
    run = response.json()
    assert run["status"] == "succeeded"
    body = run["result"]
    assert fake_probe == []
    assert body["seed_registered"] == 0
    assert [row["source_name"] for row in body["per_source"]] == ["ashby:onlyone"]
    assert body["new"] == 1


def test_smart_search_runs_in_background_and_rejects_a_second_active_run(
    tmp_path, fake_probe, monkeypatch
) -> None:
    import threading
    import time

    release = threading.Event()
    started = threading.Event()

    class BlockingSource(FixtureJobSource):
        def search(self, query):
            started.set()
            assert release.wait(timeout=15)
            return super().search(query)

    def _build(record):
        return BlockingSource(
            [
                JobListing(
                    source=record.name,
                    external_id="1",
                    company="Slow Co",
                    title="AI Engineer",
                    canonical_url="https://example.com/slow/1",
                )
            ],
            name=record.name,
        )

    monkeypatch.setattr("app.services.smart_search.build_source", _build)
    settings = Settings(
        _env_file=None,
        database_url=f"sqlite+pysqlite:///{tmp_path / 'bg.db'}",
        storage_path=str(tmp_path / "files"),
    )
    app = create_app(settings)
    _add_profile(app)
    with session_scope(app.state.session_factory) as session:
        JobSourceRepository(session).add(
            name="ashby:slow",
            source_type="ashby",
            configuration={
                "board_name": "slow",
                "company_name": "Slow Co",
                "segment": "startup",
            },
        )
    client = TestClient(app)

    first = client.post(
        "/api/v1/jobs/smart-search",
        json={
            "titles": ["AI Engineer"],
            "segments": ["startup"],
            "seed_sources": False,
        },
    )
    assert first.status_code == 202
    run_id = first.json()["id"]
    assert first.json()["status"] in {"queued", "running"}
    assert started.wait(timeout=10)

    deadline = time.monotonic() + 10
    status = ""
    while time.monotonic() < deadline:
        status = client.get(f"/api/v1/jobs/smart-search/runs/{run_id}").json()["status"]
        if status == "running":
            break
        time.sleep(0.02)
    assert status == "running"

    second = client.post(
        "/api/v1/jobs/smart-search",
        json={"titles": ["Different Title"], "segments": ["startup"]},
    )
    assert second.status_code == 202
    assert second.json()["id"] == run_id

    release.set()
    deadline = time.monotonic() + 10
    body = {}
    while time.monotonic() < deadline:
        body = client.get(f"/api/v1/jobs/smart-search/runs/{run_id}").json()
        if body["status"] in {"succeeded", "failed"}:
            break
        time.sleep(0.02)
    assert body["status"] == "succeeded"
    assert body["result"]["new"] == 1
    assert body["request"]["titles"] == ["AI Engineer"]


def test_durable_runner_retries_transient_failure_then_succeeds(
    tmp_path, fake_probe, monkeypatch
) -> None:
    import time

    from app.services.smart_search import SmartSearchService

    _install_fake_sources(monkeypatch)
    calls: list[int] = []
    real_run = SmartSearchService.run

    def flaky_run(self, **kwargs):
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("temporary database blip")
        return real_run(self, **kwargs)

    monkeypatch.setattr(SmartSearchService, "run", flaky_run)
    settings = Settings(
        _env_file=None,
        database_url=f"sqlite+pysqlite:///{tmp_path / 'retry.db'}",
        storage_path=str(tmp_path / "files"),
        search_run_max_attempts=3,
        search_run_retry_delay_seconds=0.01,
    )
    app = create_app(settings)
    _add_profile(app)
    with session_scope(app.state.session_factory) as session:
        JobSourceRepository(session).add(
            name="ashby:retry",
            source_type="ashby",
            configuration={
                "board_name": "retry",
                "company_name": "Retry Co",
                "segment": "startup",
            },
        )
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/jobs/smart-search",
            json={
                "titles": ["AI Engineer"],
                "segments": ["startup"],
                "seed_sources": False,
            },
        )
        assert response.status_code == 202
        run_id = response.json()["id"]

        deadline = time.monotonic() + 10
        body: dict = {}
        while time.monotonic() < deadline:
            body = client.get(f"/api/v1/jobs/smart-search/runs/{run_id}").json()
            if body["status"] in {"succeeded", "failed"}:
                break
            time.sleep(0.02)

        assert body["status"] == "succeeded"
        assert body["attempts"] == 2
        assert body["error"] is None
        assert body["result"]["new"] == 1
        assert len(calls) == 2


def test_durable_runner_fails_after_configured_attempts(tmp_path, monkeypatch) -> None:
    import time

    from app.services.smart_search import SmartSearchService

    calls: list[int] = []

    def always_fails(self, **kwargs):
        calls.append(1)
        raise RuntimeError("upstream connection reset")

    monkeypatch.setattr(SmartSearchService, "run", always_fails)
    settings = Settings(
        _env_file=None,
        database_url=f"sqlite+pysqlite:///{tmp_path / 'exhaust.db'}",
        storage_path=str(tmp_path / "files"),
        search_run_max_attempts=2,
        search_run_retry_delay_seconds=0.01,
    )
    app = create_app(settings)
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/jobs/smart-search",
            json={"titles": ["AI Engineer"], "segments": ["startup"]},
        )
        assert response.status_code == 202
        run_id = response.json()["id"]

        deadline = time.monotonic() + 10
        body: dict = {}
        while time.monotonic() < deadline:
            body = client.get(f"/api/v1/jobs/smart-search/runs/{run_id}").json()
            if body["status"] in {"succeeded", "failed"}:
                break
            time.sleep(0.02)

        assert body["status"] == "failed"
        assert body["attempts"] == 2
        assert "upstream connection reset" in body["error"]
        assert "failed after 2 attempts" in body["error"]
        assert len(calls) == 2


def test_startup_requeues_interrupted_runs_and_fails_exhausted_ones(
    tmp_path, fake_probe, monkeypatch
) -> None:
    import time

    _install_fake_sources(monkeypatch)
    settings = Settings(
        _env_file=None,
        database_url=f"sqlite+pysqlite:///{tmp_path / 'recover.db'}",
        storage_path=str(tmp_path / "files"),
        search_run_max_attempts=3,
        search_run_retry_delay_seconds=0.01,
    )
    app = create_app(settings)
    _add_profile(app)
    request = {
        "titles": ["AI Engineer"],
        "segments": ["startup"],
        "seed_sources": False,
    }
    now = datetime.now(UTC)
    with session_scope(app.state.session_factory) as session:
        JobSourceRepository(session).add(
            name="ashby:recover",
            source_type="ashby",
            configuration={
                "board_name": "recover",
                "company_name": "Recover Co",
                "segment": "startup",
            },
        )
        queued = SearchRunRepository(session).add(request)
        running = SearchRunRecord(
            status="running",
            request_json=request,
            attempts=1,
            created_at=now,
            started_at=now,
        )
        exhausted = SearchRunRecord(
            status="running",
            request_json=request,
            attempts=3,
            created_at=now,
            started_at=now,
        )
        session.add_all([running, exhausted])
        session.flush()
        queued_id, running_id, exhausted_id = (
            queued.id,
            running.id,
            exhausted.id,
        )

    restarted = create_app(settings)
    with TestClient(restarted) as client:
        deadline = time.monotonic() + 10
        bodies: dict[int, dict] = {}
        while time.monotonic() < deadline:
            bodies = {
                run_id: client.get(f"/api/v1/jobs/smart-search/runs/{run_id}").json()
                for run_id in (queued_id, running_id, exhausted_id)
            }
            if all(row["status"] in {"succeeded", "failed"} for row in bodies.values()):
                break
            time.sleep(0.02)

        assert bodies[queued_id]["status"] == "succeeded"
        assert bodies[queued_id]["attempts"] == 1
        assert bodies[running_id]["status"] == "succeeded"
        assert bodies[running_id]["attempts"] == 2
        assert bodies[exhausted_id]["status"] == "failed"
        assert bodies[exhausted_id]["attempts"] == 3
        assert (
            "interrupted by server restart after 3 attempts"
            in (bodies[exhausted_id]["error"])
        )
