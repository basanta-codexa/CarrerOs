"""PostgreSQL integration tests for migrations, repositories, and services.

These tests run only when ``CAREEROS_TEST_POSTGRES_URL`` is set. Each test
connects to the ``postgres`` maintenance database, creates a unique throwaway
database for the test, and drops it afterwards, so the database named in the
URL is never touched. CI runs them against a ``postgres:16`` service alongside
the SQLite suite.
"""

import os
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Engine, create_engine, inspect, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.database.models import JobSourceRecord
from app.database.repositories.applications import ApplicationRepository
from app.database.repositories.candidate_profiles import CandidateProfileRepository
from app.database.repositories.job_sources import JobSourceRepository
from app.database.repositories.jobs import JobRepository
from app.database.repositories.search_runs import SearchRunRepository
from app.database.session import (
    create_db_engine,
    create_session_factory,
    init_db,
    session_scope,
)
from app.domain.applications import (
    ApplicationStatus,
    EligibilityOverrideRequiredError,
    resume_digest,
)
from app.domain.candidate import (
    CandidateProfile,
    Project,
    Skill,
    VerificationStatus,
)
from app.domain.jobs import (
    JobListing,
    JobStatus,
    SearchQuery,
    Seniority,
)
from app.integrations.job_sources.fixture import FixtureJobSource
from app.services.applications import ApplicationService
from app.services.discovery import DiscoveryService

TEST_POSTGRES_ENV = "CAREEROS_TEST_POSTGRES_URL"
_BACKEND_DIR = Path(__file__).resolve().parents[1]
CONFIRMED = VerificationStatus.CANDIDATE_CONFIRMED


def _head_revision() -> str:
    script = ScriptDirectory.from_config(Config(str(_BACKEND_DIR / "alembic.ini")))
    head = script.get_current_head()
    assert head is not None
    return head


def _current_revision(engine: Engine) -> str | None:
    with engine.connect() as connection:
        return MigrationContext.configure(connection).get_current_revision()


@pytest.fixture
def postgres_engine() -> Iterator[Engine]:
    database_url = os.environ.get(TEST_POSTGRES_ENV)
    if not database_url:
        pytest.skip(f"set {TEST_POSTGRES_ENV} to run PostgreSQL integration tests")
    base_url = make_url(database_url)
    if base_url.get_backend_name() != "postgresql":
        pytest.skip(f"{TEST_POSTGRES_ENV} must be a PostgreSQL URL")

    admin_engine = create_engine(
        base_url.set(database="postgres"), isolation_level="AUTOCOMMIT"
    )
    database_name = f"careeros_test_{uuid.uuid4().hex}"
    with admin_engine.connect() as connection:
        connection.execute(text(f'CREATE DATABASE "{database_name}"'))

    engine = create_db_engine(
        base_url.set(database=database_name).render_as_string(hide_password=False)
    )
    try:
        yield engine
    finally:
        engine.dispose()
        try:
            with admin_engine.connect() as connection:
                connection.execute(
                    text(f'DROP DATABASE IF EXISTS "{database_name}" WITH (FORCE)')
                )
        finally:
            admin_engine.dispose()


@pytest.fixture
def migrated_engine(postgres_engine: Engine) -> Engine:
    init_db(postgres_engine)
    return postgres_engine


@pytest.fixture
def factory(migrated_engine: Engine) -> sessionmaker[Session]:
    return create_session_factory(migrated_engine)


def _listing(
    external_id: str,
    *,
    title: str = "ML Engineer",
    company: str = "Example Co",
    description: str = "",
    published_at: datetime | None = None,
    status: JobStatus = JobStatus.ACTIVE,
    source: str = "fixture",
) -> JobListing:
    return JobListing(
        source=source,
        external_id=external_id,
        company=company,
        title=title,
        description=description,
        canonical_url=f"https://example.com/jobs/{external_id}",
        published_at=published_at,
        status=status,
    )


class SweepingSource(FixtureJobSource):
    def __init__(self, listings, open_external_ids, *, name: str = "fixture") -> None:
        super().__init__(listings, name=name)
        self._open_external_ids = set(open_external_ids)

    def open_external_ids(self) -> set[str] | None:
        return set(self._open_external_ids)


def _seed_candidate_and_job(
    factory: sessionmaker[Session],
    *,
    job_title: str = "AI Engineer",
    description: str = "Requirements: Python, Docker, TensorFlow.",
    seniority: Seniority = Seniority.UNKNOWN,
    experience_level: str | None = None,
) -> int:
    fields = {"full_name": CONFIRMED}
    if experience_level is not None:
        fields["experience_level"] = CONFIRMED
    profile = CandidateProfile(
        full_name="Basanta Example",
        experience_level=experience_level,
        field_verification=fields,
        skills=[
            Skill(canonical_name="Python", verification_status=CONFIRMED),
            Skill(
                canonical_name="Docker",
                verification_status=VerificationStatus.EXTRACTED_UNREVIEWED,
            ),
            Skill(
                canonical_name="TensorFlow",
                verification_status=VerificationStatus.REJECTED,
            ),
        ],
        projects=[
            Project(
                name="Image classifier",
                description="Built a CNN with 92% accuracy.",
                technologies=["Python"],
                verification_status=CONFIRMED,
            )
        ],
    )
    with session_scope(factory) as session:
        CandidateProfileRepository(session).save(profile)
        record = JobRepository(session).add(
            JobListing(
                source="fixture",
                external_id="1",
                company="Example Co",
                title=job_title,
                description=description,
                canonical_url="https://example.com/jobs/1",
                seniority=seniority,
            )
        )
        return record.id


def test_migrations_create_postgres_schema_at_head_and_rerun_keeps_data(
    postgres_engine: Engine,
) -> None:
    init_db(postgres_engine)

    inspector = inspect(postgres_engine)
    tables = set(inspector.get_table_names())
    assert {
        "candidate_profiles",
        "resumes",
        "jobs",
        "job_sources",
        "applications",
        "search_runs",
    } <= tables
    assert "alembic_version" in tables
    search_run_columns = {
        column["name"] for column in inspector.get_columns("search_runs")
    }
    assert {"attempts", "next_attempt_at"} <= search_run_columns
    application_columns = {
        column["name"] for column in inspector.get_columns("applications")
    }
    assert {
        "eligibility_override_acknowledged",
        "eligibility_override_reason",
        "eligibility_override_at",
    } <= application_columns
    indexes = {index["name"] for index in inspector.get_indexes("jobs")}
    assert "ix_jobs_canonical_url" in indexes
    assert _current_revision(postgres_engine) == _head_revision()

    now = datetime.now(UTC)
    with postgres_engine.begin() as connection:
        connection.execute(
            JobSourceRecord.__table__.insert().values(
                name="fixture",
                source_type="fixture",
                configuration={"regions": ["IN"]},
                terms_note=None,
                enabled=True,
                last_successful_sync_at=None,
                last_error=None,
                last_discovered_count=None,
                created_at=now,
                updated_at=now,
            )
        )

    init_db(postgres_engine)

    with postgres_engine.connect() as connection:
        rows = connection.execute(
            select(JobSourceRecord.name, JobSourceRecord.configuration)
        ).all()
    assert [(row.name, row.configuration) for row in rows] == [
        ("fixture", {"regions": ["IN"]})
    ]
    assert _current_revision(postgres_engine) == _head_revision()


def test_discovery_sweep_and_source_health_on_postgres(
    factory: sessionmaker[Session],
) -> None:
    query = SearchQuery(titles=[""])
    first = SweepingSource(
        [_listing("1"), _listing("2", title="Data Scientist")], {"1", "2"}
    )
    with session_scope(factory) as session:
        JobSourceRepository(session).add(name="fixture", source_type="fixture")
        report = DiscoveryService(session).discover([first], query)
    assert report.new == 2
    assert report.errors == 0

    with session_scope(factory) as session:
        source_record = JobSourceRepository(session).get_by_name("fixture")
        assert source_record is not None
        assert source_record.last_discovered_count == 2
        assert source_record.last_successful_sync_at is not None
        assert source_record.last_successful_sync_at.tzinfo is not None

    with session_scope(factory) as session:
        report = DiscoveryService(session).discover(
            [SweepingSource([_listing("1")], {"1"})], query
        )
    [stats] = report.per_source
    assert (stats.new, stats.existing, stats.closed) == (0, 1, 1)

    with session_scope(factory) as session:
        repo = JobRepository(session)
        default_records, default_total = repo.list_page()
        all_records, all_total = repo.list_page(include_closed=True)
    assert default_total == 1
    assert [record.external_id for record in default_records] == ["1"]
    assert all_total == 2
    assert {record.external_id: record.status for record in all_records} == {
        "1": "active",
        "2": "possibly_closed",
    }


def test_job_list_filters_search_and_freshness_on_postgres(
    factory: sessionmaker[Session],
) -> None:
    now = datetime(2026, 12, 19, 12, 0, tzinfo=UTC)
    with session_scope(factory) as session:
        repo = JobRepository(session)
        repo.add(
            _listing(
                "1",
                title="ML Engineer",
                company="Acme",
                published_at=now - timedelta(days=2),
            )
        )
        repo.add(
            _listing(
                "2",
                title="ML_Engineer",
                company="Literal",
                published_at=now - timedelta(days=2),
            )
        )
        repo.add(
            _listing(
                "3",
                title="MLXEngineer",
                company="Wildcard",
                published_at=now - timedelta(days=2),
            )
        )
        repo.add(
            _listing(
                "4",
                title="100% Remote ML Engineer",
                company="Percent",
                published_at=now - timedelta(days=30),
            )
        )
        repo.add(
            _listing(
                "5",
                title="Closed ML Engineer",
                company="Acme",
                published_at=now - timedelta(days=1),
                status=JobStatus.POSSIBLY_CLOSED,
            )
        )

    with session_scope(factory) as session:
        repo = JobRepository(session)
        fresh, fresh_total = repo.list_page(fresh_days=7, now=now)
        underscore, underscore_total = repo.list_page(query="_", now=now)
        percent, percent_total = repo.list_page(query="%", now=now)

    assert fresh_total == 3
    assert {record.external_id for record in fresh} == {"1", "2", "3"}
    assert underscore_total == 1
    assert [record.external_id for record in underscore] == ["2"]
    assert percent_total == 1
    assert [record.external_id for record in percent] == ["4"]


def test_job_unique_constraint_and_transaction_rollback_on_postgres(
    factory: sessionmaker[Session],
) -> None:
    with session_scope(factory) as session:
        JobRepository(session).add(_listing("1"))

    with pytest.raises(IntegrityError):
        with session_scope(factory) as session:
            repo = JobRepository(session)
            repo.add(_listing("2"))
            repo.add(_listing("1"))

    with session_scope(factory) as session:
        external_ids = [record.external_id for record in JobRepository(session).list()]
    assert external_ids == ["1"]


def test_search_run_queue_retry_and_result_roundtrip_on_postgres(
    factory: sessionmaker[Session],
) -> None:
    now = datetime(2026, 12, 19, 12, 0, tzinfo=UTC)
    with session_scope(factory) as session:
        repo = SearchRunRepository(session)
        first = repo.add({"titles": ["first"], "remote_only": True})
        second = repo.add({"titles": ["second"]})
        first_id, second_id = first.id, second.id

    with session_scope(factory) as session:
        repo = SearchRunRepository(session)
        claimed = repo.claim_next(now=now)
        assert claimed is not None
        assert claimed.id == first_id
        assert claimed.status == "running"
        assert claimed.attempts == 1
        assert claimed.started_at == now
        assert claimed.started_at.tzinfo is not None
        repo.mark_retry(
            first_id,
            "temporary failure",
            next_attempt_at=now + timedelta(seconds=60),
        )

    with session_scope(factory) as session:
        repo = SearchRunRepository(session)
        second_claim = repo.claim_next(now=now + timedelta(seconds=30))
        assert second_claim is not None
        assert second_claim.id == second_id
        repo.mark_succeeded(
            second_id,
            {"new": 2, "nested": {"ok": True}},
            finished_at=now + timedelta(seconds=31),
        )

    with session_scope(factory) as session:
        repo = SearchRunRepository(session)
        assert repo.claim_next(now=now + timedelta(seconds=59)) is None
        retried = repo.claim_next(now=now + timedelta(seconds=60))
        assert retried is not None
        assert retried.id == first_id
        assert retried.attempts == 2
        assert retried.error is None
        repo.mark_succeeded(
            first_id,
            {"new": 1},
            finished_at=now + timedelta(seconds=61),
        )

    with session_scope(factory) as session:
        repo = SearchRunRepository(session)
        saved_first = repo.get(first_id)
        saved_second = repo.get(second_id)
        assert saved_first is not None
        assert saved_second is not None
        assert saved_first.status == "succeeded"
        assert saved_first.result_json == {"new": 1}
        assert saved_first.error is None
        assert saved_first.next_attempt_at is None
        assert saved_first.finished_at == now + timedelta(seconds=61)
        assert saved_first.finished_at.tzinfo is not None
        assert saved_second.status == "succeeded"
        assert saved_second.result_json == {"new": 2, "nested": {"ok": True}}
        assert saved_second.finished_at == now + timedelta(seconds=31)


def test_application_service_roundtrip_and_resume_reapproval_on_postgres(
    factory: sessionmaker[Session],
) -> None:
    job_id = _seed_candidate_and_job(factory)
    with session_scope(factory) as session:
        service = ApplicationService(session)
        prepared = service.prepare(job_id)
        assert prepared.id is not None
        assert prepared.status == ApplicationStatus.READY_FOR_REVIEW
        assert prepared.factuality_ok is True
        assert prepared.matched_requirements == ["python"]
        assert prepared.pending_confirmation == ["docker"]
        assert prepared.gaps == ["tensorflow"]
        assert prepared.approved_at is None

        same = service.prepare(job_id)
        assert same.id == prepared.id
        assert ApplicationRepository(session).count() == 1

        app_id = prepared.id
        approved = service.approve(app_id, note="Reviewed, accurate")
        assert approved.status == ApplicationStatus.APPROVED
        assert approved.approved_at is not None
        assert approved.approved_at.tzinfo is not None
        assert approved.approved_resume_sha256 == prepared.resume_sha256

    with session_scope(factory) as session:
        service = ApplicationService(session)
        loaded = service.get(app_id)
        assert loaded.status == ApplicationStatus.APPROVED
        assert loaded.bullets == prepared.bullets
        assert loaded.matched_requirements == ["python"]
        assert loaded.pending_confirmation == ["docker"]
        assert loaded.gaps == ["tensorflow"]
        assert loaded.approval_note == "Reviewed, accurate"
        assert loaded.approved_at == approved.approved_at

        edited_markdown = loaded.resume_markdown + "\nManual edit.\n"
        edited = service.edit_resume(app_id, markdown=edited_markdown)
        assert edited.status == ApplicationStatus.READY_FOR_REVIEW
        assert edited.approved_at is None
        assert edited.approved_resume_sha256 is None
        assert edited.resume_sha256 != loaded.resume_sha256
        reapproved = service.approve(app_id, note="Re-read after edit")
        assert reapproved.status == ApplicationStatus.APPROVED
        assert reapproved.approved_resume_sha256 == edited.resume_sha256

    with session_scope(factory) as session:
        loaded = ApplicationService(session).get(app_id)
        assert loaded.resume_markdown == edited_markdown
        assert loaded.resume_sha256 == resume_digest(edited_markdown)
        assert loaded.status == ApplicationStatus.APPROVED
        assert loaded.approved_resume_sha256 == loaded.resume_sha256
        assert loaded.approval_note == "Re-read after edit"


def test_duplicate_application_is_rejected_and_rolled_back_on_postgres(
    factory: sessionmaker[Session],
) -> None:
    job_id = _seed_candidate_and_job(factory)
    with session_scope(factory) as session:
        prepared = ApplicationService(session).prepare(job_id)
        prepared_id = prepared.id
        assert prepared_id is not None
        duplicate = prepared.model_copy(update={"id": None})

    with pytest.raises(IntegrityError):
        with session_scope(factory) as session:
            ApplicationRepository(session).add(duplicate)

    with session_scope(factory) as session:
        repo = ApplicationRepository(session)
        assert repo.count() == 1
        assert repo.get(prepared_id) is not None


def test_ineligible_approval_override_roundtrip_on_postgres(
    factory: sessionmaker[Session],
) -> None:
    job_id = _seed_candidate_and_job(
        factory,
        job_title="Senior AI Engineer",
        description="Requirements: Python.",
        seniority=Seniority.SENIOR,
        experience_level="entry",
    )
    with session_scope(factory) as session:
        service = ApplicationService(session)
        prepared = service.prepare(job_id)
        assert prepared.id is not None
        assert prepared.eligibility_status == "ineligible"
        app_id = prepared.id

        with pytest.raises(EligibilityOverrideRequiredError):
            service.approve(app_id)
        assert service.get(app_id).status == ApplicationStatus.READY_FOR_REVIEW

        overridden = service.approve(
            app_id,
            note="Applying after reading the role",
            eligibility_override_acknowledged=True,
            eligibility_override_reason="Strong project evidence",
        )
        assert overridden.status == ApplicationStatus.APPROVED
        assert overridden.eligibility_override_acknowledged is True
        assert overridden.eligibility_override_reason == "Strong project evidence"
        assert overridden.eligibility_override_at is not None
        assert overridden.eligibility_override_at.tzinfo is not None
        override_time = overridden.eligibility_override_at

    with session_scope(factory) as session:
        loaded = ApplicationService(session).get(app_id)
        assert loaded.eligibility_status == "ineligible"
        assert loaded.eligibility_override_acknowledged is True
        assert loaded.eligibility_override_reason == "Strong project evidence"
        assert loaded.eligibility_override_at == override_time
