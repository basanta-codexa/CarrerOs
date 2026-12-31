from datetime import UTC, datetime, timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.database.models import JobRecord
from app.domain.job_normalization import job_fingerprint
from app.domain.jobs import (
    EmploymentType,
    JobListing,
    JobLocation,
    JobStatus,
    Seniority,
    WorkMode,
)

_FRESHNESS_COLUMN = func.coalesce(JobRecord.published_at, JobRecord.first_seen_at)
_SEARCH_COLUMNS = (
    JobRecord.title,
    JobRecord.company,
    JobRecord.source,
    JobRecord.city,
    JobRecord.country,
    JobRecord.employment_type,
)
_HIDDEN_STATUSES = (
    JobStatus.POSSIBLY_CLOSED.value,
    JobStatus.CONFIRMED_CLOSED.value,
)


def _like_pattern(token: str) -> str:
    escaped = (
        token.lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    )
    return f"%{escaped}%"


def job_fingerprint_for(listing: JobListing) -> str:
    return job_fingerprint(
        company=listing.company,
        title=listing.title,
        city=listing.location.city,
        country=listing.location.country,
    )


def listing_from_record(record: JobRecord) -> JobListing:
    return JobListing(
        source=record.source,
        external_id=record.external_id,
        company=record.company,
        title=record.title,
        description=record.description,
        canonical_url=record.canonical_url,
        location=JobLocation(
            country=record.country,
            city=record.city,
            work_mode=WorkMode(record.work_mode),
        ),
        employment_type=EmploymentType(record.employment_type),
        seniority=Seniority(record.seniority),
        status=JobStatus(record.status),
        published_at=record.published_at,
        first_seen_at=record.first_seen_at,
        last_seen_at=record.last_seen_at,
    )


class JobRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, listing: JobListing) -> JobRecord:
        record = JobRecord(
            source=listing.source,
            external_id=listing.external_id,
            company=listing.company,
            title=listing.title,
            description=listing.description,
            canonical_url=str(listing.canonical_url),
            country=listing.location.country,
            city=listing.location.city,
            work_mode=listing.location.work_mode.value,
            employment_type=listing.employment_type.value,
            seniority=listing.seniority.value,
            status=listing.status.value,
            fingerprint=job_fingerprint_for(listing),
            published_at=listing.published_at,
            first_seen_at=listing.first_seen_at,
            last_seen_at=listing.last_seen_at,
        )
        self._session.add(record)
        self._session.flush()
        return record

    def list(self) -> list[JobRecord]:
        return list(self._session.scalars(select(JobRecord).order_by(JobRecord.id)))

    def list_page(
        self,
        *,
        sources: set[str] | None = None,
        query: str | None = None,
        fresh_days: int | None = None,
        include_closed: bool = False,
        page: int = 1,
        page_size: int = 50,
        now: datetime | None = None,
    ) -> tuple[list[JobRecord], int]:
        """Return one newest-first page of jobs plus the filtered total."""
        conditions = []
        if sources is not None:
            if not sources:
                return [], 0
            conditions.append(JobRecord.source.in_(sources))
        if not include_closed:
            conditions.append(JobRecord.status.notin_(_HIDDEN_STATUSES))
        if fresh_days is not None:
            cutoff = (now or datetime.now(UTC)) - timedelta(days=fresh_days)
            conditions.append(_FRESHNESS_COLUMN >= cutoff)
        if query:
            for token in query.lower().split():
                pattern = _like_pattern(token)
                conditions.append(
                    or_(
                        *[
                            column.ilike(pattern, escape="\\")
                            for column in _SEARCH_COLUMNS
                        ]
                    )
                )

        total = self._session.scalar(
            select(func.count()).select_from(JobRecord).where(*conditions)
        )
        records = list(
            self._session.scalars(
                select(JobRecord)
                .where(*conditions)
                .order_by(_FRESHNESS_COLUMN.desc(), JobRecord.id.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        )
        return records, int(total or 0)

    def count(self) -> int:
        return int(
            self._session.scalar(select(func.count()).select_from(JobRecord)) or 0
        )

    def get(self, job_id: int) -> JobRecord | None:
        return self._session.get(JobRecord, job_id)

    def list_by_source(self, source: str) -> list[JobRecord]:
        return list(
            self._session.scalars(select(JobRecord).where(JobRecord.source == source))
        )

    def find_by_canonical_url(self, canonical_url: str) -> JobRecord | None:
        return self._session.scalars(
            select(JobRecord).where(JobRecord.canonical_url == canonical_url)
        ).first()

    def find_by_fingerprint(self, fingerprint: str) -> JobRecord | None:
        return self._session.scalars(
            select(JobRecord).where(JobRecord.fingerprint == fingerprint)
        ).first()

    def find_by_source(self, source: str, external_id: str | None) -> JobRecord | None:
        if external_id is None:
            return None
        return self._session.scalars(
            select(JobRecord).where(
                JobRecord.source == source,
                JobRecord.external_id == external_id,
            )
        ).first()
