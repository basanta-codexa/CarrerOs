from datetime import UTC, datetime, timedelta

from app.database.repositories.search_runs import SearchRunRepository
from app.database.session import (
    create_db_engine,
    create_session_factory,
    init_db,
    session_scope,
)


def _factory(tmp_path):
    engine = create_db_engine(f"sqlite+pysqlite:///{tmp_path / 'runs.db'}")
    init_db(engine)
    return create_session_factory(engine)


def test_claim_next_is_fifo_and_marks_running(tmp_path) -> None:
    factory = _factory(tmp_path)
    with session_scope(factory) as session:
        repo = SearchRunRepository(session)
        first = repo.add({"titles": ["first"]})
        second = repo.add({"titles": ["second"]})
        first_id, second_id = first.id, second.id

    with session_scope(factory) as session:
        claimed = SearchRunRepository(session).claim_next()
        assert claimed is not None
        assert claimed.id == first_id
        assert claimed.status == "running"
        assert claimed.attempts == 1
        assert claimed.started_at is not None
        assert claimed.error is None

    with session_scope(factory) as session:
        claimed = SearchRunRepository(session).claim_next()
        assert claimed is not None
        assert claimed.id == second_id
        assert claimed.attempts == 1
        assert SearchRunRepository(session).claim_next() is None


def test_retry_is_not_claimable_before_next_attempt_at(tmp_path) -> None:
    factory = _factory(tmp_path)
    now = datetime.now(UTC)
    with session_scope(factory) as session:
        run_id = SearchRunRepository(session).add({"titles": ["retry"]}).id
    with session_scope(factory) as session:
        repo = SearchRunRepository(session)
        claimed = repo.claim(run_id, now=now)
        assert claimed is not None
        repo.mark_retry(
            run_id,
            "temporary failure",
            next_attempt_at=now + timedelta(seconds=60),
        )

    with session_scope(factory) as session:
        assert (
            SearchRunRepository(session).claim_next(now=now + timedelta(seconds=30))
            is None
        )

    with session_scope(factory) as session:
        claimed = SearchRunRepository(session).claim_next(
            now=now + timedelta(seconds=61)
        )
        assert claimed is not None
        assert claimed.id == run_id
        assert claimed.attempts == 2
        assert claimed.error is None
        assert claimed.status == "running"
