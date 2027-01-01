import math
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import AnyHttpUrl, BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_session
from app.database.models import SearchRunRecord
from app.database.repositories.candidate_profiles import CandidateProfileRepository
from app.database.repositories.job_sources import JobSourceRepository
from app.database.repositories.jobs import JobRepository, listing_from_record
from app.database.repositories.search_runs import SearchRunRepository
from app.domain.jobs import (
    EmploymentType,
    JobLocation,
    JobStatus,
    SearchQuery,
    Seniority,
)
from app.domain.matching import MatchResult, match_job
from app.domain.query_expansion import expand_titles
from app.domain.resume_document import FactualityError, RenderedResume, render_resume
from app.domain.tailoring import TailoringResult, build_tailoring
from app.integrations.job_sources.factory import build_source
from app.services.discovery import DiscoveryService
from app.services.search_runs import SearchRunManager
from app.services.smart_search import UnknownSegmentError, resolve_segments

router = APIRouter(prefix="/jobs", tags=["jobs"])

SessionDep = Annotated[Session, Depends(get_session)]


class DiscoverRequest(BaseModel):
    titles: list[str] = Field(min_length=1)
    locations: list[str] = Field(default_factory=list)
    remote_only: bool = False
    limit: int = Field(default=50, ge=1, le=500)
    source_names: list[str] | None = None
    segment: str | None = None


class SourceStatsOut(BaseModel):
    source_name: str
    fetched: int
    new: int
    existing: int
    closed: int
    duplicates_within_run: int
    error: str | None = None


class DiscoverResponse(BaseModel):
    titles: list[str]
    fetched: int
    new: int
    existing: int
    closed: int
    errors: int
    per_source: list[SourceStatsOut]


class StoredJobSummary(BaseModel):
    """Listing metadata without the (large) description body."""

    id: int
    segment: str | None = None
    source: str
    external_id: str | None = None
    company: str
    title: str
    canonical_url: AnyHttpUrl
    location: JobLocation
    employment_type: EmploymentType
    seniority: Seniority
    published_at: datetime | None = None
    expires_at: datetime | None = None
    first_seen_at: datetime
    last_seen_at: datetime
    status: JobStatus


class StoredJob(StoredJobSummary):
    description: str = ""


class JobListResponse(BaseModel):
    items: list[StoredJobSummary]
    total: int
    page: int
    page_size: int
    pages: int
    all_jobs_total: int


def _source_segments(session: Session) -> dict[str, str | None]:
    return {
        record.name: (record.configuration or {}).get("segment")
        for record in JobSourceRepository(session).list()
    }


def _stored_job(record, segments: dict[str, str | None]) -> StoredJob:
    listing = listing_from_record(record)
    return StoredJob(
        id=record.id, segment=segments.get(record.source), **listing.model_dump()
    )


def _stored_job_summary(record, segments: dict[str, str | None]) -> StoredJobSummary:
    listing = listing_from_record(record)
    return StoredJobSummary(
        id=record.id,
        segment=segments.get(record.source),
        **listing.model_dump(exclude={"description"}),
    )


@router.get("", response_model=JobListResponse)
def list_jobs(
    session: SessionDep,
    segment: str | None = None,
    q: Annotated[str | None, Query(max_length=200)] = None,
    fresh_days: Annotated[int | None, Query(ge=1, le=3650)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 50,
    include_closed: bool = False,
) -> JobListResponse:
    segments = _source_segments(session)
    sources: set[str] | None = None
    if segment is not None:
        sources = {name for name, value in segments.items() if value == segment}

    repository = JobRepository(session)
    records, total = repository.list_page(
        sources=sources,
        query=q,
        fresh_days=fresh_days,
        include_closed=include_closed,
        page=page,
        page_size=page_size,
    )
    return JobListResponse(
        items=[_stored_job_summary(record, segments) for record in records],
        total=total,
        page=page,
        page_size=page_size,
        pages=math.ceil(total / page_size),
        all_jobs_total=repository.count(),
    )


@router.get("/{job_id}", response_model=StoredJob)
def get_job(job_id: int, session: SessionDep) -> StoredJob:
    record = JobRepository(session).get(job_id)
    if record is None:
        raise HTTPException(status_code=404, detail="job not found")
    return _stored_job(record, _source_segments(session))


@router.post("/{job_id}/match", response_model=MatchResult)
def match_stored_job(job_id: int, session: SessionDep) -> MatchResult:
    record = JobRepository(session).get(job_id)
    if record is None:
        raise HTTPException(status_code=404, detail="job not found")
    profile = CandidateProfileRepository(session).latest()
    if profile is None:
        raise HTTPException(status_code=404, detail="no candidate profile yet")
    return match_job(profile, listing_from_record(record))


class TailorResponse(BaseModel):
    tailoring: TailoringResult
    resume: RenderedResume


@router.post("/{job_id}/tailor", response_model=TailorResponse)
def tailor_job(job_id: int, session: SessionDep) -> TailorResponse:
    record = JobRepository(session).get(job_id)
    if record is None:
        raise HTTPException(status_code=404, detail="job not found")
    profile = CandidateProfileRepository(session).latest()
    if profile is None:
        raise HTTPException(status_code=404, detail="no candidate profile yet")
    tailoring = build_tailoring(profile, listing_from_record(record))
    try:
        resume = render_resume(profile, tailoring)
    except FactualityError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    return TailorResponse(tailoring=tailoring, resume=resume)


class SmartSearchRequest(BaseModel):
    titles: list[str] | None = None
    locations: list[str] = Field(default_factory=list)
    remote_only: bool = False
    limit: int = Field(default=50, ge=1, le=500)
    segments: list[str] | None = None
    seed_sources: bool = True


class SeedOutcomeOut(BaseModel):
    name: str
    source_type: str
    status: str
    sample_title: str | None = None
    error: str | None = None


class SmartSourceStatsOut(BaseModel):
    source_name: str
    segment: str | None = None
    fetched: int
    new: int
    existing: int
    closed: int
    duplicates_within_run: int
    error: str | None = None


class SmartSearchResponse(BaseModel):
    profile_version: int | None
    query_source: str
    query_model: str | None = None
    query_note: str | None = None
    titles: list[str]
    segments: list[str]
    seed_registered: int
    seed_existing: int
    seed_unverified: int
    unverified_sources: list[SeedOutcomeOut]
    fetched: int
    new: int
    existing: int
    closed: int
    errors: int
    per_source: list[SmartSourceStatsOut]


class SmartSearchRunStatus(BaseModel):
    id: int
    status: str
    attempts: int = 0
    request: SmartSearchRequest
    result: SmartSearchResponse | None = None
    error: str | None = None
    created_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None


def _run_status(record: SearchRunRecord) -> SmartSearchRunStatus:
    return SmartSearchRunStatus(
        id=record.id,
        status=record.status,
        attempts=record.attempts,
        request=SmartSearchRequest.model_validate(record.request_json),
        result=(
            SmartSearchResponse.model_validate(record.result_json)
            if record.result_json is not None
            else None
        ),
        error=record.error,
        created_at=record.created_at,
        started_at=record.started_at,
        finished_at=record.finished_at,
    )


@router.post("/smart-search", response_model=SmartSearchRunStatus, status_code=202)
def start_smart_search(
    request: SmartSearchRequest,
    http_request: Request,
    session: SessionDep,
) -> SmartSearchRunStatus:
    """Start a background smart search and return its run record.

    If a search is already queued or running, that run is returned instead
    of starting a second one.
    """
    try:
        resolve_segments(request.segments)
    except UnknownSegmentError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    manager: SearchRunManager = http_request.app.state.search_runs
    run_id = manager.submit(request.model_dump())
    record = SearchRunRepository(session).get(run_id)
    if record is None:  # pragma: no cover - the run was just created
        raise HTTPException(status_code=404, detail="search run not found")
    return _run_status(record)


@router.get("/smart-search/runs", response_model=list[SmartSearchRunStatus])
def list_smart_search_runs(
    session: SessionDep,
    limit: Annotated[int, Query(ge=1, le=50)] = 10,
) -> list[SmartSearchRunStatus]:
    return [
        _run_status(record)
        for record in SearchRunRepository(session).list_recent(limit)
    ]


@router.get("/smart-search/runs/{run_id}", response_model=SmartSearchRunStatus)
def get_smart_search_run(run_id: int, session: SessionDep) -> SmartSearchRunStatus:
    record = SearchRunRepository(session).get(run_id)
    if record is None:
        raise HTTPException(status_code=404, detail="search run not found")
    return _run_status(record)


@router.post("/discover", response_model=DiscoverResponse)
def discover_jobs(request: DiscoverRequest, session: SessionDep) -> DiscoverResponse:
    titles = expand_titles(request.titles)
    query = SearchQuery(
        titles=titles,
        locations=request.locations,
        remote_only=request.remote_only,
        limit=request.limit,
    )

    records = JobSourceRepository(session).list(enabled_only=True)
    if request.source_names is not None:
        wanted = set(request.source_names)
        records = [record for record in records if record.name in wanted]
    if request.segment is not None:
        records = [
            record
            for record in records
            if (record.configuration or {}).get("segment") == request.segment
        ]

    sources = [
        source for record in records if (source := build_source(record)) is not None
    ]
    report = DiscoveryService(session).discover(sources, query)

    return DiscoverResponse(
        titles=titles,
        fetched=report.fetched,
        new=report.new,
        existing=report.existing,
        closed=report.closed,
        errors=report.errors,
        per_source=[
            SourceStatsOut(
                source_name=stats.source_name,
                fetched=stats.fetched,
                new=stats.new,
                existing=stats.existing,
                closed=stats.closed,
                duplicates_within_run=stats.duplicates_within_run,
                error=stats.error,
            )
            for stats in report.per_source
        ],
    )
