from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models import SearchRunRecord

ACTIVE_STATUSES = ("queued", "running")


def utcnow() -> datetime:
    return datetime.now(UTC)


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

    def find_active(self) -> SearchRunRecord | None:
        return self._session.scalars(
            select(SearchRunRecord)
            .where(SearchRunRecord.status.in_(ACTIVE_STATUSES))
            .order_by(SearchRunRecord.id.desc())
            .limit(1)
        ).first()

    def mark_running(self, run_id: int, *, started_at: datetime | None = None) -> None:
        record = self.get(run_id)
        if record is None or record.status != "queued":
            return
        record.status = "running"
        record.started_at = started_at or utcnow()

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
        record.finished_at = finished_at or utcnow()

    def fail_active(self, error: str, *, finished_at: datetime | None = None) -> int:
        """Fail every queued/running run (used when the server restarts)."""
        records = list(
            self._session.scalars(
                select(SearchRunRecord).where(
                    SearchRunRecord.status.in_(ACTIVE_STATUSES)
                )
            )
        )
        for record in records:
            record.status = "failed"
            record.error = error
            record.finished_at = finished_at or utcnow()
        return len(records)
