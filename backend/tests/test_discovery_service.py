import pytest

from app.database.repositories.job_sources import JobSourceRepository
from app.database.repositories.jobs import JobRepository
from app.database.session import (
    create_db_engine,
    create_session_factory,
    init_db,
    session_scope,
)
from app.domain.jobs import JobListing, JobLocation, SearchQuery, WorkMode
from app.integrations.job_sources.base import (
    JobSource,
    JobSourceFetchError,
    SourceInfo,
)
from app.integrations.job_sources.fixture import FixtureJobSource
from app.services.discovery import DiscoveryService


@pytest.fixture
def factory():
    engine = create_db_engine("sqlite+pysqlite:///:memory:")
    init_db(engine)
    return create_session_factory(engine)


def _job(title: str, external_id: str) -> JobListing:
    return JobListing(
        source="fixture",
        external_id=external_id,
        company="Example Co",
        title=title,
        canonical_url=f"https://example.com/jobs/{external_id}",
        location=JobLocation(country="India"),
    )


class FailingSource(JobSource):
    info = SourceInfo(name="failing", terms_note="test double")

    def search(self, query: SearchQuery) -> list[JobListing]:
        raise JobSourceFetchError("service unavailable")


def test_discover_stores_new_jobs_and_reports_stats(factory) -> None:
    source = FixtureJobSource(
        [
            _job("ML Engineer", "1"),
            _job("ML Engineer", "1"),
            _job("Data Scientist", "2"),
        ]
    )

    with session_scope(factory) as session:
        JobSourceRepository(session).add(name="fixture", source_type="fixture")
        report = DiscoveryService(session).discover([source], SearchQuery(titles=[""]))

    [stats] = report.per_source
    assert stats.fetched == 3
    assert stats.duplicates_within_run == 1
    assert stats.new == 2
    assert stats.existing == 0
    assert stats.error is None
    assert report.new == 2


def test_second_run_counts_existing_and_updates_last_seen(factory) -> None:
    source = FixtureJobSource([_job("ML Engineer", "1")])
    query = SearchQuery(titles=[""])

    with session_scope(factory) as session:
        service = DiscoveryService(session)
        service.discover([source], query)
        first_seen = JobRepository(session).list()[0].last_seen_at
        second = service.discover([source], query)
        record = JobRepository(session).list()[0]

    [stats] = second.per_source
    assert stats.new == 0
    assert stats.existing == 1
    assert record.last_seen_at >= first_seen
    assert record.status == "active"


def test_second_run_refreshes_location_restriction_metadata(factory) -> None:
    query = SearchQuery(titles=[""])
    first = FixtureJobSource([_job("ML Engineer", "1")])
    refreshed = _job("ML Engineer", "1").model_copy(
        update={
            "location": JobLocation(
                country="DE",
                work_mode=WorkMode.REMOTE,
                eligible_countries=["DE"],
                sponsorship_available=False,
            )
        }
    )

    with session_scope(factory) as session:
        service = DiscoveryService(session)
        service.discover([first], query)
        report = service.discover([FixtureJobSource([refreshed])], query)
        record = JobRepository(session).list()[0]

    assert report.per_source[0].existing == 1
    assert record.country == "DE"
    assert record.work_mode == "remote"
    assert list(record.eligible_countries or []) == ["DE"]
    assert record.sponsorship_available is False


def test_failing_source_does_not_stop_others_and_is_recorded(factory) -> None:
    good = FixtureJobSource([_job("ML Engineer", "1")])

    with session_scope(factory) as session:
        registry = JobSourceRepository(session)
        registry.add(name="fixture", source_type="fixture")
        registry.add(name="failing", source_type="fixture")
        report = DiscoveryService(session).discover(
            [FailingSource(), good], SearchQuery(titles=[""])
        )
        failing_record = registry.get_by_name("failing")
        fixture_record = registry.get_by_name("fixture")

    assert report.errors == 1
    assert report.new == 1
    assert failing_record.last_error == "service unavailable"
    assert failing_record.last_successful_sync_at is None
    assert fixture_record.last_error is None
    assert fixture_record.last_discovered_count == 1
    assert fixture_record.last_successful_sync_at is not None


def test_no_sources_yields_empty_report(factory) -> None:
    with session_scope(factory) as session:
        report = DiscoveryService(session).discover([], SearchQuery(titles=["ML"]))

    assert report.per_source == ()
    assert report.fetched == 0
    assert report.new == 0


def test_discovery_loads_existing_jobs_in_batches() -> None:
    from sqlalchemy import event

    engine = create_db_engine("sqlite+pysqlite:///:memory:")
    init_db(engine)
    factory = create_session_factory(engine)
    source = FixtureJobSource(
        [_job(f"Role {index}", str(index)) for index in range(40)]
    )
    selects: list[str] = []

    def record_select(_conn, _cursor, statement, _parameters, _context, _many):
        if statement.lstrip().upper().startswith("SELECT"):
            selects.append(statement)

    event.listen(engine, "before_cursor_execute", record_select)
    try:
        with session_scope(factory) as session:
            service = DiscoveryService(session)
            first = service.discover([source], SearchQuery(titles=[""]))
            first_selects = len(selects)
            second = service.discover([source], SearchQuery(titles=[""]))
            second_selects = len(selects) - first_selects
    finally:
        event.remove(engine, "before_cursor_execute", record_select)

    assert first.new == 40
    assert second.existing == 40
    assert first_selects <= 4
    assert second_selects <= 4


class SweepingSource(FixtureJobSource):
    """Fixture source that reports the set of ids still open on the board."""

    def __init__(self, listings, open_ids) -> None:
        super().__init__(listings)
        self._open_ids = open_ids

    def open_external_ids(self) -> set[str]:
        if isinstance(self._open_ids, Exception):
            raise self._open_ids
        return set(self._open_ids)


class SweepingUnsupportedSource(FixtureJobSource):
    def open_external_ids(self) -> set[str] | None:
        return None


def test_jobs_missing_from_board_sweep_are_marked_possibly_closed(factory) -> None:
    query = SearchQuery(titles=[""])
    first = SweepingSource(
        [
            _job("ML Engineer", "1"),
            _job("Data Scientist", "2"),
            _job("Backend Engineer", "3"),
        ],
        {"1", "2", "3"},
    )

    with session_scope(factory) as session:
        service = DiscoveryService(session)
        service.discover([first], query)

        second = SweepingSource(
            [_job("ML Engineer", "1")],
            {"1"},
        )
        report = service.discover([second], query)
        statuses = {r.external_id: r.status for r in JobRepository(session).list()}

    [stats] = report.per_source
    assert stats.closed == 2
    assert report.closed == 2
    assert statuses == {
        "1": "active",
        "2": "possibly_closed",
        "3": "possibly_closed",
    }


def test_reappearing_job_is_reactivated(factory) -> None:
    query = SearchQuery(titles=[""])
    first = SweepingSource(
        [_job("ML Engineer", "1"), _job("Data Scientist", "2")], {"1", "2"}
    )

    with session_scope(factory) as session:
        service = DiscoveryService(session)
        service.discover([first], query)
        service.discover([SweepingSource([], set())], query)

        revived = SweepingSource([], {"1"})
        report = service.discover([revived], query)
        statuses = {r.external_id: r.status for r in JobRepository(session).list()}

    assert report.per_source[0].closed == 0
    assert statuses == {"1": "active", "2": "possibly_closed"}


def test_sweep_failure_does_not_fail_discovery(factory) -> None:
    query = SearchQuery(titles=[""])
    first = SweepingSource([_job("ML Engineer", "1")], {"1"})

    with session_scope(factory) as session:
        service = DiscoveryService(session)
        service.discover([first], query)
        broken = SweepingSource([_job("ML Engineer", "1")], RuntimeError("down"))
        report = service.discover([broken], query)
        record = JobRepository(session).list()[0]

    assert report.per_source[0].error is None
    assert report.per_source[0].closed == 0
    assert record.status == "active"


def test_sources_without_board_sweep_never_mark_jobs_closed(factory) -> None:
    query = SearchQuery(titles=[""])
    with session_scope(factory) as session:
        service = DiscoveryService(session)
        service.discover([_job_source([_job("ML Engineer", "1")])], query)
        report = service.discover(
            [SweepingUnsupportedSource([], name="fixture")], query
        )
        record = JobRepository(session).list()[0]

    assert report.per_source[0].closed == 0
    assert record.status == "active"


def _job_source(listings):
    return FixtureJobSource(listings)
