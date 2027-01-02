import logging
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.database.repositories.job_sources import JobSourceRepository
from app.database.repositories.jobs import (
    ExistingJobsIndex,
    JobRepository,
    apply_location_metadata,
    job_fingerprint_for,
)
from app.domain.job_dedupe import dedupe_listings
from app.domain.job_normalization import canonicalize_url
from app.domain.jobs import JobListing, JobStatus, SearchQuery
from app.integrations.job_sources.base import JobSource

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class SourceDiscoveryStats:
    source_name: str
    fetched: int = 0
    new: int = 0
    existing: int = 0
    closed: int = 0
    duplicates_within_run: int = 0
    error: str | None = None


@dataclass(frozen=True)
class DiscoveryReport:
    query_titles: tuple[str, ...]
    per_source: tuple[SourceDiscoveryStats, ...] = field(default_factory=tuple)

    @property
    def fetched(self) -> int:
        return sum(stats.fetched for stats in self.per_source)

    @property
    def new(self) -> int:
        return sum(stats.new for stats in self.per_source)

    @property
    def existing(self) -> int:
        return sum(stats.existing for stats in self.per_source)

    @property
    def closed(self) -> int:
        return sum(stats.closed for stats in self.per_source)

    @property
    def errors(self) -> int:
        return sum(1 for stats in self.per_source if stats.error)


class DiscoveryService:
    """Runs job sources, dedupes against the database, and stores new jobs.

    One source failing never stops the others: the failure is recorded in the
    report and in the source registry, then discovery continues.
    """

    def __init__(
        self,
        session: Session,
        *,
        registry: JobSourceRepository | None = None,
    ) -> None:
        self._session = session
        self._jobs = JobRepository(session)
        self._registry = registry or JobSourceRepository(session)

    def discover(
        self, sources: Iterable[JobSource], query: SearchQuery
    ) -> DiscoveryReport:
        stats: list[SourceDiscoveryStats] = []
        for source in sources:
            stats.append(self._discover_from(source, query))
        return DiscoveryReport(
            query_titles=tuple(query.titles), per_source=tuple(stats)
        )

    def _discover_from(
        self, source: JobSource, query: SearchQuery
    ) -> SourceDiscoveryStats:
        name = source.info.name
        try:
            listings = source.search(query)
        except Exception as exc:  # keep other sources running
            logger.warning("job source %s failed: %s", name, exc)
            self._registry.record_error(name, str(exc))
            return SourceDiscoveryStats(source_name=name, error=str(exc))

        unique, duplicates = dedupe_listings(listings)
        index = self._jobs.existing_index(
            sources={listing.source for listing in unique},
            canonical_urls={
                canonicalize_url(str(listing.canonical_url)) for listing in unique
            },
            fingerprints={job_fingerprint_for(listing) for listing in unique},
        )
        new_count = 0
        existing_count = 0
        now = datetime.now(UTC)
        for listing in unique:
            if self._store(listing, now=now, index=index) == "new":
                new_count += 1
            else:
                existing_count += 1
        self._session.flush()
        closed_count = self._reconcile_closed(source)
        self._registry.record_success(name, fetched_count=len(listings))
        return SourceDiscoveryStats(
            source_name=name,
            fetched=len(listings),
            new=new_count,
            existing=existing_count,
            closed=closed_count,
            duplicates_within_run=len(duplicates),
        )

    def _reconcile_closed(self, source: JobSource) -> int:
        """Mark stored postings missing from the board's open set as closed.

        Only sources that can enumerate their entire board (open_external_ids
        returns a set) are reconciled. Search results are filtered by title
        and limit, so their absence from the search alone means nothing.
        """
        name = source.info.name
        try:
            open_ids = source.open_external_ids()
        except Exception as exc:  # reconciliation must not fail discovery
            logger.warning("open-listing sweep failed for %s: %s", name, exc)
            return 0
        if open_ids is None:
            return 0

        newly_closed = 0
        hidden = {
            JobStatus.POSSIBLY_CLOSED.value,
            JobStatus.CONFIRMED_CLOSED.value,
        }
        for record in self._jobs.list_by_source(name):
            if record.external_id is None:
                continue
            if record.external_id in open_ids:
                if record.status in hidden:
                    record.status = JobStatus.ACTIVE.value
                continue
            if record.status not in hidden:
                record.status = JobStatus.POSSIBLY_CLOSED.value
                newly_closed += 1
        self._session.flush()
        return newly_closed

    def _store(
        self, listing: JobListing, *, now: datetime, index: ExistingJobsIndex
    ) -> str:
        existing = index.find(listing)
        if existing is None:
            record = self._jobs.add(listing, flush=False)
            index.remember(record)
            return "new"
        existing.last_seen_at = now
        existing.status = JobStatus.ACTIVE.value
        apply_location_metadata(existing, listing.location)
        return "existing"
