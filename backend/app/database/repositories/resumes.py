from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.models import ResumeRecord


class ResumeRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(
        self,
        *,
        file_key: str,
        file_hash: str,
        file_type: str,
        is_original: bool = True,
    ) -> ResumeRecord:
        record = ResumeRecord(
            file_key=file_key,
            file_hash=file_hash,
            file_type=file_type,
            is_original=is_original,
        )
        self._session.add(record)
        self._session.flush()
        return record

    def list(self) -> list[ResumeRecord]:
        return list(
            self._session.scalars(select(ResumeRecord).order_by(ResumeRecord.id.asc()))
        )

    def get(self, resume_id: int) -> ResumeRecord | None:
        return self._session.get(ResumeRecord, resume_id)

    def count(self) -> int:
        return self._session.scalar(select(func.count()).select_from(ResumeRecord)) or 0

    def delete(self, resume_id: int) -> ResumeRecord | None:
        record = self.get(resume_id)
        if record is None:
            return None
        self._session.delete(record)
        self._session.flush()
        return record

    def delete_all(self) -> list[str]:
        records = self.list()
        keys = [record.file_key for record in records]
        for record in records:
            self._session.delete(record)
        self._session.flush()
        return keys
