"""Durable background execution of smart-search runs.

The HTTP request that starts a search returns immediately with a run id.
Run state lives in the ``search_runs`` table: workers claim queued rows with
an atomic UPDATE, record attempts, and requeue unexpected failures with a
delay up to a configurable attempt limit. Work left queued or running by a
previous process is recovered on startup instead of being abandoned.
"""

import logging
import threading
import time
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings
from app.database.repositories.search_runs import (
    SearchRunRecovery,
    SearchRunRepository,
)
from app.database.session import session_scope
from app.services.query_planner import QueryPlanningError
from app.services.smart_search import (
    MissingProfileError,
    SmartSearchService,
    UnknownSegmentError,
    smart_search_result_to_dict,
)

logger = logging.getLogger(__name__)

_POLL_SECONDS = 0.2

_NON_RETRYABLE = (MissingProfileError, UnknownSegmentError, QueryPlanningError)


def _error_message(exc: Exception) -> str:
    if isinstance(exc, _NON_RETRYABLE):
        return str(exc)
    return str(exc) or type(exc).__name__


def recover_interrupted_search_runs(
    session_factory: sessionmaker[Session],
    *,
    max_attempts: int,
) -> SearchRunRecovery:
    """Requeue resumable runs and fail those out of attempts."""
    with session_scope(session_factory) as session:
        return SearchRunRepository(session).recover_interrupted(
            max_attempts=max_attempts,
            now=datetime.now(UTC),
        )


class SearchRunManager:
    """Claims and executes smart-search runs from the database.

    ``inline=True`` claims and executes runs during ``submit`` so tests can
    drive the same state transitions deterministically without a worker
    thread. Production uses a daemon worker that polls for due runs.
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
        self._thread_lock = threading.Lock()
        self._wakeup = threading.Event()
        self._stopped = threading.Event()
        self._worker: threading.Thread | None = None

    @property
    def max_attempts(self) -> int:
        return self._settings.search_run_max_attempts

    def start(self) -> None:
        """Ensure the background worker is running (used after recovery)."""
        if self._inline:
            return
        self._ensure_worker()

    def stop(self) -> None:
        self._stopped.set()
        self._wakeup.set()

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
                self._run_inline(run_id)
                return run_id
            self._ensure_worker()
            self._wakeup.set()
            return run_id

    def _ensure_worker(self) -> None:
        with self._thread_lock:
            if self._worker is not None and self._worker.is_alive():
                return
            self._stopped.clear()
            self._worker = threading.Thread(
                target=self._work,
                name="careeros-smart-search",
                daemon=True,
            )
            self._worker.start()

    def _work(self) -> None:
        while not self._stopped.is_set():
            worked = False
            try:
                worked = self._run_next()
            except Exception:  # pragma: no cover - defensive safety net
                logger.exception("smart search worker iteration failed")
            if worked:
                continue
            self._wakeup.wait(timeout=_POLL_SECONDS)
            self._wakeup.clear()

    def _run_next(self) -> bool:
        with session_scope(self._session_factory) as session:
            record = SearchRunRepository(session).claim_next()
            if record is None:
                return False
            run_id = record.id
            attempts = record.attempts
            request = dict(record.request_json)
        self._execute(run_id, request, attempts)
        return True

    def _run_inline(self, run_id: int) -> None:
        while True:
            with session_scope(self._session_factory) as session:
                record = SearchRunRepository(session).claim(run_id)
                if record is None:
                    return
                attempts = record.attempts
                request = dict(record.request_json)
            outcome = self._execute(run_id, request, attempts)
            if outcome != "retry":
                return
            delay = max(0.0, self._settings.search_run_retry_delay_seconds)
            if delay > 0:
                time.sleep(delay)

    def _execute(self, run_id: int, request: dict[str, Any], attempts: int) -> str:
        try:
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
            return "succeeded"
        except Exception as exc:
            logger.exception(
                "smart search run %s attempt %s failed",
                run_id,
                attempts,
            )
            message = _error_message(exc)
            non_retryable = isinstance(exc, _NON_RETRYABLE)
            try:
                if non_retryable:
                    with session_scope(self._session_factory) as session:
                        SearchRunRepository(session).mark_failed(
                            run_id,
                            message,
                            finished_at=datetime.now(UTC),
                        )
                    return "failed"
                if attempts < self.max_attempts:
                    delay = max(0.0, self._settings.search_run_retry_delay_seconds)
                    with session_scope(self._session_factory) as session:
                        SearchRunRepository(session).mark_retry(
                            run_id,
                            f"{message} (attempt {attempts}/{self.max_attempts}; "
                            "retrying)",
                            next_attempt_at=datetime.now(UTC)
                            + timedelta(seconds=delay),
                        )
                    return "retry"
                with session_scope(self._session_factory) as session:
                    SearchRunRepository(session).mark_failed(
                        run_id,
                        f"{message} (failed after {attempts} "
                        f"{'attempt' if attempts == 1 else 'attempts'})",
                        finished_at=datetime.now(UTC),
                    )
                return "failed"
            except Exception:  # pragma: no cover - defensive safety net
                logger.exception("could not record failure for run %s", run_id)
                return "failed"
