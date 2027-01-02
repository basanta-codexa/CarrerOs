from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.database.models import JobRecord
from app.domain.job_normalization import canonicalize_url, job_fingerprint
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
_INDEX_BATCH_SIZE = 500


def _batches(values: Iterable[str]) -> list[list[str]]:
    ordered = list(values)
    return [
        ordered[index : index + _INDEX_BATCH_SIZE]
        for index in range(0, len(ordered), _INDEX_BATCH_SIZE)
    ]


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
            eligible_countries=list(record.eligible_countries or []),
            work_authorization_required=record.work_authorization_required,
            sponsorship_available=record.sponsorship_available,
            timezone_restrictions=list(record.timezone_restrictions or []),
        ),
        employment_type=EmploymentType(record.employment_type),
        seniority=Seniority(record.seniority),
        status=JobStatus(record.status),
        published_at=record.published_at,
        first_seen_at=record.first_seen_at,
        last_seen_at=record.last_seen_at,
    )


@dataclass
class ExistingJobsIndex:
    """Stored jobs that could match a batch of listings, loaded up front."""

    by_source: dict[tuple[str, str], JobRecord]
    by_url: dict[str, JobRecord]
    by_fingerprint: dict[str, JobRecord]

    def find(self, listing: JobListing) -> JobRecord | None:
        if listing.external_id is not None:
            match = self.by_source.get((listing.source, listing.external_id))
            if match is not None:
                return match
        by_url = self.by_url.get(canonicalize_url(str(listing.canonical_url)))
        if by_url is not None:
            return by_url
        return self.by_fingerprint.get(job_fingerprint_for(listing))

    def remember(self, record: JobRecord) -> None:
        """Make a newly added record visible to later listings in the batch."""
        if record.external_id is not None:
            self.by_source.setdefault((record.source, record.external_id), record)
        self.by_url.setdefault(canonicalize_url(record.canonical_url), record)
        self.by_fingerprint.setdefault(record.fingerprint, record)


def apply_location_metadata(record: JobRecord, location: JobLocation) -> None:
    record.country = location.country
    record.city = location.city
    record.work_mode = location.work_mode.value
    record.eligible_countries = list(location.eligible_countries)
    record.work_authorization_required = location.work_authorization_required
    record.sponsorship_available = location.sponsorship_available
    record.timezone_restrictions = list(location.timezone_restrictions)


class JobRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, listing: JobListing, *, flush: bool = True) -> JobRecord:
        record = JobRecord(
            source=listing.source,
            external_id=listing.external_id,
            company=listing.company,
            title=listing.title,
            description=listing.description,
            canonical_url=str(listing.canonical_url),
            employment_type=listing.employment_type.value,
            seniority=listing.seniority.value,
            status=listing.status.value,
            fingerprint=job_fingerprint_for(listing),
            published_at=listing.published_at,
            first_seen_at=listing.first_seen_at,
            last_seen_at=listing.last_seen_at,
        )
        apply_location_metadata(record, listing.location)
        self._session.add(record)
        if flush:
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

    def existing_index(
        self,
        *,
        sources: set[str],
        canonical_urls: set[str],
        fingerprints: set[str],
    ) -> ExistingJobsIndex:
        """Load stored jobs matching any of the given sources, URLs, or fingerprints."""
        index = ExistingJobsIndex(by_source={}, by_url={}, by_fingerprint={})
        if sources:
            for record in self._session.scalars(
                select(JobRecord).where(JobRecord.source.in_(sources))
            ):
                if record.external_id is not None:
                    index.by_source.setdefault(
                        (record.source, record.external_id), record
                    )
        for batch in _batches(canonical_urls):
            for record in self._session.scalars(
                select(JobRecord).where(JobRecord.canonical_url.in_(batch))
            ):
                index.by_url.setdefault(record.canonical_url, record)
        for batch in _batches(fingerprints):
            for record in self._session.scalars(
                select(JobRecord).where(JobRecord.fingerprint.in_(batch))
            ):
                index.by_fingerprint.setdefault(record.fingerprint, record)
        return index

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
