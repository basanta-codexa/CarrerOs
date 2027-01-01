from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.deps import get_session, get_storage
from app.database.repositories.candidate_profiles import CandidateProfileRepository
from app.domain.candidate import CandidateProfile
from app.services.data_deletion import DataDeletionService, DeletionSummary
from app.services.file_storage import LocalFileStorage
from app.services.profile_review import (
    ClaimNotFoundError,
    ReviewAction,
    ReviewValidationError,
    confirm_profile,
    review_claim,
    review_field,
)

router = APIRouter(prefix="/profile", tags=["profile"])

SessionDep = Annotated[Session, Depends(get_session)]
StorageDep = Annotated[LocalFileStorage, Depends(get_storage)]


class ClaimReviewRequest(BaseModel):
    action: ReviewAction
    updates: dict[str, Any] | None = None


class FieldReviewRequest(BaseModel):
    action: ReviewAction
    value: Any = None


@router.get("", response_model=CandidateProfile)
def get_profile(session: SessionDep) -> CandidateProfile:
    profile = CandidateProfileRepository(session).latest()
    if profile is None:
        raise HTTPException(status_code=404, detail="no candidate profile yet")
    return profile


@router.delete("", response_model=DeletionSummary)
def delete_profile(session: SessionDep, storage: StorageDep) -> DeletionSummary:
    """Delete all extracted profile versions and prepared applications."""
    return DataDeletionService(session, storage).delete_profile()


@router.post("/confirm", response_model=CandidateProfile)
def confirm_latest_profile(session: SessionDep) -> CandidateProfile:
    """Legacy bulk confirm; prefer reviewing claims and fields individually."""
    repo = CandidateProfileRepository(session)
    profile = repo.latest()
    if profile is None:
        raise HTTPException(status_code=404, detail="no candidate profile yet")

    confirmed = confirm_profile(profile)
    record = repo.save(confirmed)
    return confirmed.model_copy(update={"profile_version": record.profile_version})


@router.patch("/claims/{collection}/{index}", response_model=CandidateProfile)
def review_profile_claim(
    collection: str,
    index: int,
    request: ClaimReviewRequest,
    session: SessionDep,
) -> CandidateProfile:
    repo = CandidateProfileRepository(session)
    profile = repo.latest()
    if profile is None:
        raise HTTPException(status_code=404, detail="no candidate profile yet")
    try:
        updated = review_claim(
            profile,
            collection,
            index,
            request.action,
            updates=request.updates,
        )
    except ClaimNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ReviewValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    record = repo.save(updated)
    return updated.model_copy(update={"profile_version": record.profile_version})


@router.patch("/fields/{field}", response_model=CandidateProfile)
def review_profile_field(
    field: str,
    request: FieldReviewRequest,
    session: SessionDep,
) -> CandidateProfile:
    repo = CandidateProfileRepository(session)
    profile = repo.latest()
    if profile is None:
        raise HTTPException(status_code=404, detail="no candidate profile yet")
    try:
        updated = review_field(
            profile,
            field,
            request.action,
            value=request.value,
            has_value="value" in request.model_fields_set,
        )
    except ReviewValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    record = repo.save(updated)
    return updated.model_copy(update={"profile_version": record.profile_version})
