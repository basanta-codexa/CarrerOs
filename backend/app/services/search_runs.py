"""Background execution of smart-search runs.

The HTTP request that starts a search returns immediately with a run id.
A single daemon worker executes runs one at a time; results and failures
are persisted on the ``search_runs`` row so the UI (or a reloaded page) can
resume polling and read the outcome later.
"""

import logging
import queue
import threading
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings
from app.database.repositories.search_runs import SearchRunRepository
from app.database.session import session_scope
from app.services.query_planner import QueryPlanningError
from app.services.smart_search import (
    MissingProfileError,
    SmartSearchService,
    UnknownSegmentError,
    smart_search_result_to_dict,
)

logger = logging.getLogger(__name__)


def _error_message(exc: Exception) -> str:
    if isinstance(exc, (MissingProfileError, UnknownSegmentError, QueryPlanningError)):
        return str(exc)
    return str(exc) or type(exc).__name__


def fail_interrupted_search_runs(
    session_factory: sessionmaker[Session],
) -> int:
    """Mark runs left queued/running by a previous process as failed."""
    with session_scope(session_factory) as session:
        return SearchRunRepository(session).fail_active(
            "interrupted by server restart", finished_at=datetime.now(UTC)
        )


class SearchRunManager:
    """Queues smart-search runs and executes them on one background thread.

    ``inline=True`` executes a run as part of ``submit`` so tests can drive
    the same code paths deterministically without a worker thread.
    """

    def __init__(
        self,
        session_factory: sessionmaker[Session],
        settings: Settings,
        *,
        inline: bool = False,
    ) -> None:
        self._session_factory = session_factory
        self._settings = settings
        self._inline = inline
        self._lock = threading.Lock()
        self._queue: queue.Queue[tuple[int, dict[str, Any]] | None] = queue.Queue()
        self._worker: threading.Thread | None = None

    def submit(self, request: dict[str, Any]) -> int:
        """Create a run (or reuse the active one) and schedule it."""
        with self._lock:
            with session_scope(self._session_factory) as session:
                repository = SearchRunRepository(session)
                active = repository.find_active()
                if active is not None:
                    return active.id
                run_id = repository.add(dict(request)).id
            if self._inline:
                self._execute(run_id, dict(request))
                return run_id
            self._ensure_worker()
            self._queue.put((run_id, dict(request)))
            return run_id

    def _ensure_worker(self) -> None:
        if self._worker is not None and self._worker.is_alive():
            return
        self._worker = threading.Thread(
            target=self._work,
            name="careeros-smart-search",
            daemon=True,
        )
        self._worker.start()

    def _work(self) -> None:
        while True:
            item = self._queue.get()
            if item is None:
                return
            run_id, request = item
            try:
                self._execute(run_id, request)
            except Exception:  # pragma: no cover - defensive safety net
                logger.exception("smart search worker crashed for run %s", run_id)

    def _execute(self, run_id: int, request: dict[str, Any]) -> None:
        try:
            with session_scope(self._session_factory) as session:
                SearchRunRepository(session).mark_running(
                    run_id, started_at=datetime.now(UTC)
                )
            with session_scope(self._session_factory) as session:
                result = SmartSearchService(session, self._settings).run(
                    titles=tuple(request.get("titles") or ()),
                    locations=tuple(request.get("locations") or ()),
                    remote_only=bool(request.get("remote_only")),
                    limit=int(request.get("limit") or 50),
                    segments=request.get("segments"),
                    seed_sources=bool(request.get("seed_sources", True)),
                )
                SearchRunRepository(session).mark_succeeded(
                    run_id,
                    smart_search_result_to_dict(result),
                    finished_at=datetime.now(UTC),
                )
        except Exception as exc:
            logger.exception("smart search run %s failed", run_id)
            try:
                with session_scope(self._session_factory) as session:
                    SearchRunRepository(session).mark_failed(
                        run_id,
                        _error_message(exc),
                        finished_at=datetime.now(UTC),
                    )
            except Exception:  # pragma: no cover - defensive safety net
                logger.exception("could not record failure for run %s", run_id)
