from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.orm import Session

from app.database.models import SearchRunRecord

ACTIVE_STATUSES = ("queued", "running")


def utcnow() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True)
class SearchRunRecovery:
    queued: int = 0
    requeued: int = 0
    failed: int = 0

    @property
    def pending(self) -> int:
        return self.queued + self.requeued


class SearchRunRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, request: dict[str, Any]) -> SearchRunRecord:
        record = SearchRunRecord(
            status="queued",
            request_json=request,
            created_at=utcnow(),
        )
        self._session.add(record)
        self._session.flush()
        return record

    def get(self, run_id: int) -> SearchRunRecord | None:
        return self._session.get(SearchRunRecord, run_id)

    def list_recent(self, limit: int = 20) -> list[SearchRunRecord]:
        return list(
            self._session.scalars(
                select(SearchRunRecord).order_by(SearchRunRecord.id.desc()).limit(limit)
            )
        )

    def count(self) -> int:
        return (
            self._session.scalar(select(func.count()).select_from(SearchRunRecord)) or 0
        )

    def delete_all(self) -> int:
        result = self._session.execute(delete(SearchRunRecord))
        self._session.flush()
        return result.rowcount or 0

    def find_active(self) -> SearchRunRecord | None:
        return self._session.scalars(
            select(SearchRunRecord)
            .where(SearchRunRecord.status.in_(ACTIVE_STATUSES))
            .order_by(SearchRunRecord.id.desc())
            .limit(1)
        ).first()

    def claim(
        self, run_id: int, *, now: datetime | None = None
    ) -> SearchRunRecord | None:
        """Atomically move one specific queued run to running."""
        now = now or utcnow()
        result = self._session.execute(
            update(SearchRunRecord)
            .where(
                SearchRunRecord.id == run_id,
                SearchRunRecord.status == "queued",
                or_(
                    SearchRunRecord.next_attempt_at.is_(None),
                    SearchRunRecord.next_attempt_at <= now,
                ),
            )
            .values(
                status="running",
                attempts=SearchRunRecord.attempts + 1,
                started_at=now,
                finished_at=None,
                error=None,
                next_attempt_at=None,
            )
            .execution_options(synchronize_session=False)
        )
        self._session.flush()
        if result.rowcount != 1:
            self._session.expire_all()
            return None
        self._session.expire_all()
        return self.get(run_id)

    def claim_next(self, *, now: datetime | None = None) -> SearchRunRecord | None:
        """Claim the oldest queued run whose retry delay has elapsed.

        Workers may run in several processes. The conditional UPDATE makes the
        claim atomic: if another worker gets there first the row count is zero
        and we look for the next candidate.
        """
        now = now or utcnow()
        for _ in range(10):
            candidate_id = self._session.scalar(
                select(SearchRunRecord.id)
                .where(
                    SearchRunRecord.status == "queued",
                    or_(
                        SearchRunRecord.next_attempt_at.is_(None),
                        SearchRunRecord.next_attempt_at <= now,
                    ),
                )
                .order_by(SearchRunRecord.id)
                .limit(1)
            )
            if candidate_id is None:
                return None
            result = self._session.execute(
                update(SearchRunRecord)
                .where(
                    SearchRunRecord.id == candidate_id,
                    SearchRunRecord.status == "queued",
                )
                .values(
                    status="running",
                    attempts=SearchRunRecord.attempts + 1,
                    started_at=now,
                    finished_at=None,
                    error=None,
                    next_attempt_at=None,
                )
                .execution_options(synchronize_session=False)
            )
            self._session.flush()
            self._session.expire_all()
            if result.rowcount == 1:
                return self.get(candidate_id)
        return None

    def mark_succeeded(
        self,
        run_id: int,
        result_json: dict[str, Any],
        *,
        finished_at: datetime | None = None,
    ) -> None:
        record = self.get(run_id)
        if record is None:
            return
        record.status = "succeeded"
        record.result_json = result_json
        record.error = None
        record.next_attempt_at = None
        record.finished_at = finished_at or utcnow()

    def mark_failed(
        self,
        run_id: int,
        error: str,
        *,
        finished_at: datetime | None = None,
    ) -> None:
        record = self.get(run_id)
        if record is None:
            return
        record.status = "failed"
        record.error = error
        record.next_attempt_at = None
        record.finished_at = finished_at or utcnow()

    def mark_retry(
        self,
        run_id: int,
        error: str,
        *,
        next_attempt_at: datetime,
    ) -> None:
        record = self.get(run_id)
        if record is None or record.status != "running":
            return
        record.status = "queued"
        record.error = error
        record.started_at = None
        record.finished_at = None
        record.next_attempt_at = next_attempt_at

    def recover_interrupted(
        self,
        *,
        max_attempts: int,
        now: datetime | None = None,
    ) -> SearchRunRecovery:
        """Requeue work interrupted by a restart, or fail exhausted work."""
        now = now or utcnow()
        queued = 0
        requeued = 0
        failed = 0
        records = list(
            self._session.scalars(
                select(SearchRunRecord)
                .where(SearchRunRecord.status.in_(ACTIVE_STATUSES))
                .order_by(SearchRunRecord.id)
            )
        )
        for record in records:
            if record.status == "queued":
                queued += 1
                continue
            if record.attempts >= max_attempts:
                record.status = "failed"
                record.error = (
                    "interrupted by server restart after "
                    f"{record.attempts} "
                    f"{'attempt' if record.attempts == 1 else 'attempts'}"
                )
                record.finished_at = now
                record.next_attempt_at = None
                failed += 1
                continue
            record.status = "queued"
            record.error = "interrupted by server restart; retrying"
            record.started_at = None
            record.finished_at = None
            record.next_attempt_at = None
            requeued += 1
        return SearchRunRecovery(queued=queued, requeued=requeued, failed=failed)
