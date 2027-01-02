from fastapi.testclient import TestClient

from app.config import Settings
from app.database.repositories.job_sources import JobSourceRepository
from app.database.session import session_scope
from app.domain.jobs import JobListing, SearchQuery
from app.integrations.job_sources.fixture import FixtureJobSource
from app.main import create_app
from app.services.discovery import DiscoveryService


def _make_app(tmp_path):
    return create_app(
        Settings(
            _env_file=None,
            database_url="sqlite+pysqlite:///:memory:",
            storage_path=str(tmp_path / "files"),
        )
    )


def _listing() -> JobListing:
    return JobListing(
        source="fixture",
        external_id="1",
        company="Example Co",
        title="Machine Learning Engineer",
        canonical_url="https://example.com/jobs/1",
    )


def _seeded_client(tmp_path) -> TestClient:
    app = _make_app(tmp_path)
    factory = app.state.session_factory
    with session_scope(factory) as session:
        JobSourceRepository(session).add(name="fixture", source_type="fixture")
        DiscoveryService(session).discover(
            [FixtureJobSource([_listing()])],
            SearchQuery(titles=[""]),
        )
    return TestClient(app)


def test_list_and_get_jobs(tmp_path) -> None:
    client = _seeded_client(tmp_path)

    listing = client.get("/api/v1/jobs")
    assert listing.status_code == 200
    body = listing.json()
    assert [job["title"] for job in body["items"]] == ["Machine Learning Engineer"]
    assert [job["id"] for job in body["items"]] == [1]
    assert body["total"] == 1
    assert body["pages"] == 1
    assert "description" not in body["items"][0]

    detail = client.get("/api/v1/jobs/1")
    assert detail.status_code == 200
    assert detail.json()["id"] == 1
    assert detail.json()["company"] == "Example Co"

    assert client.get("/api/v1/jobs/999").status_code == 404


def test_jobs_empty_initially(tmp_path) -> None:
    client = TestClient(_make_app(tmp_path))

    assert client.get("/api/v1/jobs").json() == {
        "items": [],
        "total": 0,
        "page": 1,
        "page_size": 50,
        "pages": 0,
        "all_jobs_total": 0,
    }


def test_discover_with_no_known_sources_returns_empty_report(tmp_path) -> None:
    client = TestClient(_make_app(tmp_path))

    response = client.post("/api/v1/jobs/discover", json={"titles": ["AI/ML Engineer"]})

    assert response.status_code == 200
    body = response.json()
    assert body["fetched"] == 0
    assert body["per_source"] == []
    assert "machine learning engineer" in body["titles"]


def test_discover_unknown_source_type_skipped(tmp_path) -> None:
    app = _make_app(tmp_path)
    with session_scope(app.state.session_factory) as session:
        JobSourceRepository(session).add(
            name="custom:thing", source_type="unknown_type"
        )
    client = TestClient(app)

    response = client.post("/api/v1/jobs/discover", json={"titles": ["ML Engineer"]})

    assert response.status_code == 200
    assert response.json()["per_source"] == []


def test_match_job_endpoint(tmp_path) -> None:
    from app.database.repositories.candidate_profiles import (
        CandidateProfileRepository,
    )
    from app.domain.candidate import (
        CandidateProfile,
        Skill,
        VerificationStatus,
    )

    app = _make_app(tmp_path)
    with session_scope(app.state.session_factory) as session:
        JobSourceRepository(session).add(name="fixture", source_type="fixture")
        DiscoveryService(session).discover(
            [FixtureJobSource([_listing()])],
            SearchQuery(titles=[""]),
        )
        CandidateProfileRepository(session).save(
            CandidateProfile(
                full_name="Basanta",
                skills=[
                    Skill(
                        canonical_name="Python",
                        verification_status=VerificationStatus.CANDIDATE_CONFIRMED,
                    )
                ],
            )
        )
    client = TestClient(app)

    response = client.post("/api/v1/jobs/1/match")

    assert response.status_code == 200
    body = response.json()
    assert body["title"] == "Machine Learning Engineer"
    assert body["scoring_version"] == "matching-v2"
    assert body["overall_score"] >= 0
    assert "explanation" in body


def test_match_job_endpoint_does_not_call_location_only_listing_strong(
    tmp_path,
) -> None:
    from app.database.repositories.candidate_profiles import (
        CandidateProfileRepository,
    )
    from app.domain.candidate import (
        CandidateProfile,
        Skill,
        VerificationStatus,
    )
    from app.domain.jobs import JobLocation, WorkMode

    app = _make_app(tmp_path)
    listing = JobListing(
        source="fixture",
        external_id="sparse-1",
        company="Example Co",
        title="Operations Coordinator",
        description="Join our team and help customers.",
        canonical_url="https://example.com/jobs/sparse-1",
        location=JobLocation(country="India", work_mode=WorkMode.ONSITE),
    )
    with session_scope(app.state.session_factory) as session:
        JobSourceRepository(session).add(name="fixture", source_type="fixture")
        DiscoveryService(session).discover(
            [FixtureJobSource([listing])],
            SearchQuery(titles=[""]),
        )
        CandidateProfileRepository(session).save(
            CandidateProfile(
                full_name="Basanta",
                location="Bengaluru, India",
                experience_level="fresher",
                skills=[
                    Skill(
                        canonical_name="Python",
                        verification_status=VerificationStatus.CANDIDATE_CONFIRMED,
                    )
                ],
            )
        )
    client = TestClient(app)

    response = client.post("/api/v1/jobs/1/match")

    assert response.status_code == 200
    body = response.json()
    assert body["component_scores"] == {"location_fit": 85.0}
    assert body["overall_score"] <= 40.0
    assert body["explanation"].startswith("Recommendation: Weak match")


def test_match_job_endpoint_404s(tmp_path) -> None:
    client = _seeded_client(tmp_path)

    # Seeded client has a job but no profile.
    assert client.post("/api/v1/jobs/1/match").status_code == 404
    assert client.post("/api/v1/jobs/999/match").status_code == 404


def test_tailor_endpoint_returns_resume_and_factuality(tmp_path) -> None:
    from app.database.repositories.candidate_profiles import (
        CandidateProfileRepository,
    )
    from app.domain.candidate import (
        CandidateProfile,
        Project,
        Skill,
        VerificationStatus,
    )

    confirmed = VerificationStatus.CANDIDATE_CONFIRMED
    app = _make_app(tmp_path)
    with session_scope(app.state.session_factory) as session:
        JobSourceRepository(session).add(name="fixture", source_type="fixture")
        DiscoveryService(session).discover(
            [FixtureJobSource([_listing()])],
            SearchQuery(titles=[""]),
        )
        CandidateProfileRepository(session).save(
            CandidateProfile(
                full_name="Basanta Example",
                email="basanta@example.com",
                field_verification={
                    "full_name": confirmed,
                    "email": confirmed,
                },
                skills=[Skill(canonical_name="Python", verification_status=confirmed)],
                projects=[
                    Project(
                        name="Image classifier",
                        description="Built a CNN with 92% accuracy.",
                        technologies=["Python", "PyTorch"],
                        verification_status=confirmed,
                    )
                ],
            )
        )
    client = TestClient(app)

    response = client.post("/api/v1/jobs/1/tailor")

    assert response.status_code == 200
    body = response.json()
    assert body["tailoring"]["factuality"]["ok"] is True
    assert body["resume"]["company"] == "Example Co"
    markdown = body["resume"]["markdown"]
    assert markdown.startswith("# Basanta Example")
    assert "- Built a CNN with 92% accuracy." in markdown
    assert "### Image classifier" in markdown


def test_tailor_endpoint_404s_without_profile_or_job(tmp_path) -> None:
    client = _seeded_client(tmp_path)

    assert client.post("/api/v1/jobs/1/tailor").status_code == 404
    assert client.post("/api/v1/jobs/999/tailor").status_code == 404


def _listing_app_with_jobs(tmp_path):
    from datetime import UTC, datetime, timedelta

    from app.database.repositories.jobs import JobRepository
    from app.domain.jobs import JobStatus

    app = _make_app(tmp_path)
    now = datetime.now(UTC)
    specs = [
        ("ashby:acme", "1", "Acme", "AI Engineer", 1, JobStatus.ACTIVE),
        ("greenhouse:big", "2", "BigCo", "Data Engineer", 10, JobStatus.ACTIVE),
        ("ashby:acme", "3", "Acme", "ML Platform Engineer", 40, JobStatus.ACTIVE),
        ("greenhouse:big", "4", "BigCo", "Closed Role", 2, JobStatus.POSSIBLY_CLOSED),
        ("greenhouse:big", "5", "BigCo", "Old Backend Engineer", 120, JobStatus.ACTIVE),
    ]
    with session_scope(app.state.session_factory) as session:
        sources = JobSourceRepository(session)
        sources.add(
            name="ashby:acme",
            source_type="ashby",
            configuration={"board_name": "acme", "segment": "startup"},
        )
        sources.add(
            name="greenhouse:big",
            source_type="greenhouse",
            configuration={"board_token": "big", "segment": "mnc"},
        )
        jobs = JobRepository(session)
        for source, external_id, company, title, age_days, status in specs:
            jobs.add(
                JobListing(
                    source=source,
                    external_id=external_id,
                    company=company,
                    title=title,
                    description="A long description body",
                    canonical_url=f"https://example.com/jobs/{external_id}",
                    published_at=now - timedelta(days=age_days),
                    first_seen_at=now - timedelta(days=age_days),
                    last_seen_at=now - timedelta(days=age_days),
                    status=status,
                )
            )
    return TestClient(app)


def test_list_jobs_paginates_newest_first_and_omits_descriptions(tmp_path) -> None:
    client = _listing_app_with_jobs(tmp_path)

    first = client.get("/api/v1/jobs", params={"page_size": 2}).json()

    assert first["total"] == 4
    assert first["pages"] == 2
    assert first["page_size"] == 2
    assert first["all_jobs_total"] == 5
    assert [job["title"] for job in first["items"]] == [
        "AI Engineer",
        "Data Engineer",
    ]
    assert all("description" not in job for job in first["items"])

    second = client.get("/api/v1/jobs", params={"page_size": 2, "page": 2}).json()
    assert [job["title"] for job in second["items"]] == [
        "ML Platform Engineer",
        "Old Backend Engineer",
    ]


def test_list_jobs_hides_closed_unless_requested(tmp_path) -> None:
    client = _listing_app_with_jobs(tmp_path)

    visible = client.get("/api/v1/jobs").json()
    assert "Closed Role" not in [job["title"] for job in visible["items"]]

    everything = client.get("/api/v1/jobs", params={"include_closed": True}).json()
    assert everything["total"] == 5
    assert "Closed Role" in [job["title"] for job in everything["items"]]


def test_list_jobs_filters_by_freshness(tmp_path) -> None:
    client = _listing_app_with_jobs(tmp_path)

    week = client.get("/api/v1/jobs", params={"fresh_days": 7}).json()
    assert [job["title"] for job in week["items"]] == ["AI Engineer"]

    month = client.get("/api/v1/jobs", params={"fresh_days": 30}).json()
    assert [job["title"] for job in month["items"]] == [
        "AI Engineer",
        "Data Engineer",
    ]


def test_list_jobs_searches_tokens_and_escapes_wildcards(tmp_path) -> None:
    client = _listing_app_with_jobs(tmp_path)

    by_title = client.get("/api/v1/jobs", params={"q": "platform engineer"}).json()
    assert [job["title"] for job in by_title["items"]] == ["ML Platform Engineer"]

    by_company = client.get("/api/v1/jobs", params={"q": "bigco"}).json()
    assert by_company["total"] == 2
    assert {job["company"] for job in by_company["items"]} == {"BigCo"}

    wildcard = client.get("/api/v1/jobs", params={"q": "%"}).json()
    assert wildcard["total"] == 0


def test_list_jobs_filters_by_segment(tmp_path) -> None:
    client = _listing_app_with_jobs(tmp_path)

    startup = client.get("/api/v1/jobs", params={"segment": "startup"}).json()
    assert {job["company"] for job in startup["items"]} == {"Acme"}
    assert startup["total"] == 2
    assert startup["all_jobs_total"] == 5

    unknown = client.get("/api/v1/jobs", params={"segment": "nope"}).json()
    assert unknown["items"] == []
    assert unknown["total"] == 0


def test_list_jobs_validates_query_parameters(tmp_path) -> None:
    client = _listing_app_with_jobs(tmp_path)

    assert client.get("/api/v1/jobs", params={"page": 0}).status_code == 422
    assert client.get("/api/v1/jobs", params={"page_size": 101}).status_code == 422
    assert client.get("/api/v1/jobs", params={"fresh_days": 0}).status_code == 422
