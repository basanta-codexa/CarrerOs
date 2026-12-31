from enum import StrEnum
from typing import Any

from pydantic import ValidationError

from app.domain.candidate import (
    CandidateProfile,
    Education,
    EvidenceRecord,
    Experience,
    Project,
    Skill,
    VerificationStatus,
)
from app.domain.verification import MATERIAL_PROFILE_FIELDS

_UNREVIEWED = VerificationStatus.EXTRACTED_UNREVIEWED
_CONFIRMED = VerificationStatus.CANDIDATE_CONFIRMED
_CORRECTED = VerificationStatus.CANDIDATE_CORRECTED
_REJECTED = VerificationStatus.REJECTED

CLAIM_COLLECTIONS: dict[str, type] = {
    "skills": Skill,
    "projects": Project,
    "education": Education,
    "experiences": Experience,
    "evidence_records": EvidenceRecord,
}


class ReviewAction(StrEnum):
    CONFIRM = "confirm"
    REJECT = "reject"
    CORRECT = "correct"


class ClaimNotFoundError(LookupError):
    pass


class ReviewValidationError(ValueError):
    pass


def confirm_profile(profile: CandidateProfile) -> CandidateProfile:
    """Legacy bulk convenience: confirm every still-unreviewed claim.

    Claims already rejected or otherwise reviewed keep their status. New
    workflows should use ``review_claim`` / ``review_field`` per claim. The
    input profile is never mutated.
    """
    fields = dict(profile.field_verification)
    for field in MATERIAL_PROFILE_FIELDS:
        if fields.get(field, _UNREVIEWED) == _UNREVIEWED:
            fields[field] = _CONFIRMED
    return profile.model_copy(
        update={
            "skills": [_confirm(item) for item in profile.skills],
            "projects": [_confirm(item) for item in profile.projects],
            "education": [_confirm(item) for item in profile.education],
            "experiences": [_confirm(item) for item in profile.experiences],
            "evidence_records": [_confirm(item) for item in profile.evidence_records],
            "field_verification": fields,
        }
    )


def review_claim(
    profile: CandidateProfile,
    collection: str,
    index: int,
    action: ReviewAction,
    *,
    updates: dict[str, Any] | None = None,
) -> CandidateProfile:
    """Record one review decision for a list claim, optionally correcting it.

    The input profile is immutable; the returned profile is the next version
    and the previous version still holds the original extracted value.
    """
    model_type = CLAIM_COLLECTIONS.get(collection)
    if model_type is None:
        raise ReviewValidationError(f"unknown claim collection: {collection}")
    items = getattr(profile, collection)
    if index < 0 or index >= len(items):
        raise ClaimNotFoundError(
            f"{collection}[{index}] does not exist (has {len(items)} items)"
        )

    current = items[index]
    if action == ReviewAction.CORRECT:
        if not updates:
            raise ReviewValidationError("correcting a claim needs at least one field")
        allowed = set(model_type.model_fields) - {"verification_status"}
        unknown = sorted(set(updates) - allowed)
        if unknown:
            raise ReviewValidationError(f"cannot update field(s): {', '.join(unknown)}")
    elif updates:
        raise ReviewValidationError("updates are only valid with action=correct")

    status = {
        ReviewAction.CONFIRM: _CONFIRMED,
        ReviewAction.REJECT: _REJECTED,
        ReviewAction.CORRECT: _CORRECTED,
    }[action]
    data = current.model_dump()
    if updates:
        data.update(updates)
    data["verification_status"] = status
    try:
        updated = model_type.model_validate(data)
    except ValidationError as exc:
        raise ReviewValidationError(str(exc)) from exc

    new_items = [*items[:index], updated, *items[index + 1 :]]
    return profile.model_copy(update={collection: new_items})


def review_field(
    profile: CandidateProfile,
    field: str,
    action: ReviewAction,
    *,
    value: Any = None,
    has_value: bool = False,
) -> CandidateProfile:
    """Record one review decision for a scalar profile field."""
    if field not in MATERIAL_PROFILE_FIELDS:
        raise ReviewValidationError(f"field {field!r} is not reviewable")
    if action == ReviewAction.CORRECT:
        if not has_value:
            raise ReviewValidationError("correcting a field needs a value")
        try:
            candidate = CandidateProfile.model_validate(
                {**profile.model_dump(), field: value}
            )
        except ValidationError as exc:
            raise ReviewValidationError(str(exc)) from exc
    else:
        if has_value:
            raise ReviewValidationError("value is only valid with action=correct")
        candidate = profile

    status = {
        ReviewAction.CONFIRM: _CONFIRMED,
        ReviewAction.REJECT: _REJECTED,
        ReviewAction.CORRECT: _CORRECTED,
    }[action]
    fields = dict(candidate.field_verification)
    fields[field] = status
    return candidate.model_copy(update={"field_verification": fields})


def _confirm[T: (Skill, Project, Education, Experience, EvidenceRecord)](item: T) -> T:
    if item.verification_status != _UNREVIEWED:
        return item
    return item.model_copy(update={"verification_status": _CONFIRMED})
