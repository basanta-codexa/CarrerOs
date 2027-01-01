"""Application records: a matched job prepared for human review.

Approval is a separate, explicit act by the candidate. Submission is only
allowed from an approved record whose resume is identical to the one the
candidate approved (tracked by content hash), so edits after approval
invalidate the approval.
"""

import hashlib
from datetime import UTC, datetime
from enum import StrEnum
from typing import Self

from pydantic import BaseModel, Field, model_validator

from app.domain.tailoring import ApprovedBullet


class ApplicationStatus(StrEnum):
    READY_FOR_REVIEW = "ready_for_review"
    APPROVED = "approved"
    REJECTED = "rejected"
    SUBMITTED = "submitted"
    WITHDRAWN = "withdrawn"


class ApplicationTransitionError(ValueError):
    """Raised when an application status change is not allowed."""


class InvalidResumeEditError(ValueError):
    """Raised when a resume edit is empty or otherwise invalid."""


def _utcnow() -> datetime:
    return datetime.now(UTC)


def resume_digest(markdown: str) -> str:
    return hashlib.sha256(markdown.encode("utf-8")).hexdigest()


class Application(BaseModel):
    id: int | None = None
    job_id: int
    profile_version: int = Field(ge=1)
    company: str
    title: str
    canonical_url: str
    status: ApplicationStatus = ApplicationStatus.READY_FOR_REVIEW
    overall_score: float = Field(ge=0.0, le=100.0)
    eligibility_status: str
    scoring_version: str
    required_coverage: float = Field(ge=0.0, le=1.0)
    bullets: list[ApprovedBullet] = Field(default_factory=list)
    matched_requirements: list[str] = Field(default_factory=list)
    pending_confirmation: list[str] = Field(default_factory=list)
    gaps: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    factuality_ok: bool
    resume_markdown: str
    resume_sha256: str
    created_at: datetime = Field(default_factory=_utcnow)
    updated_at: datetime = Field(default_factory=_utcnow)
    approved_at: datetime | None = None
    approved_resume_sha256: str | None = None
    approval_note: str | None = None
    rejected_at: datetime | None = None
    rejection_reason: str | None = None
    submitted_at: datetime | None = None

    @model_validator(mode="after")
    def _check_resume_digest(self) -> Self:
        if self.resume_sha256 != resume_digest(self.resume_markdown):
            raise ValueError("resume_sha256 does not match resume_markdown")
        return self


def edit_resume(
    application: Application,
    *,
    markdown: str,
    at: datetime | None = None,
) -> Application:
    """Replace the resume text and recompute its digest.

    Editing an approved resume clears the approval record and returns the
    application to review, so the candidate has to approve the exact new
    content before submission is allowed again.
    """
    if not markdown.strip():
        raise InvalidResumeEditError("resume markdown must not be empty")
    if application.status not in {
        ApplicationStatus.READY_FOR_REVIEW,
        ApplicationStatus.APPROVED,
    }:
        raise ApplicationTransitionError(
            f"cannot edit a resume in status {application.status.value!r}"
        )
    digest = resume_digest(markdown)
    if digest == application.resume_sha256:
        return application
    now = at or _utcnow()
    updates: dict[str, object] = {
        "resume_markdown": markdown,
        "resume_sha256": digest,
        "updated_at": now,
    }
    if application.status == ApplicationStatus.APPROVED:
        updates.update(
            {
                "status": ApplicationStatus.READY_FOR_REVIEW,
                "approved_at": None,
                "approved_resume_sha256": None,
                "approval_note": None,
            }
        )
    return application.model_copy(update=updates)


def _check_digest(application: Application) -> None:
    if application.resume_sha256 != resume_digest(application.resume_markdown):
        raise ApplicationTransitionError(
            "resume content does not match its recorded digest"
        )


def approve(
    application: Application,
    *,
    note: str | None = None,
    at: datetime | None = None,
) -> Application:
    """Record the candidate's approval of this exact resume."""
    if application.status != ApplicationStatus.READY_FOR_REVIEW:
        raise ApplicationTransitionError(
            f"cannot approve an application in status {application.status.value!r}"
        )
    if not application.factuality_ok:
        raise ApplicationTransitionError(
            "cannot approve an application that failed factuality checks"
        )
    _check_digest(application)
    now = at or _utcnow()
    return application.model_copy(
        update={
            "status": ApplicationStatus.APPROVED,
            "approved_at": now,
            "approved_resume_sha256": application.resume_sha256,
            "approval_note": note,
            "updated_at": now,
        }
    )


def reject(
    application: Application,
    *,
    reason: str | None = None,
    at: datetime | None = None,
) -> Application:
    if application.status != ApplicationStatus.READY_FOR_REVIEW:
        raise ApplicationTransitionError(
            f"cannot reject an application in status {application.status.value!r}"
        )
    now = at or _utcnow()
    return application.model_copy(
        update={
            "status": ApplicationStatus.REJECTED,
            "rejected_at": now,
            "rejection_reason": reason,
            "updated_at": now,
        }
    )


def withdraw(application: Application, *, at: datetime | None = None) -> Application:
    if application.status != ApplicationStatus.APPROVED:
        raise ApplicationTransitionError(
            f"cannot withdraw an application in status {application.status.value!r}"
        )
    now = at or _utcnow()
    return application.model_copy(
        update={"status": ApplicationStatus.WITHDRAWN, "updated_at": now}
    )


def mark_submitted(
    application: Application, *, at: datetime | None = None
) -> Application:
    """The only path to SUBMITTED; requires approval of the same resume."""
    if application.status != ApplicationStatus.APPROVED:
        raise ApplicationTransitionError(
            "submission requires an approved application, "
            f"not status {application.status.value!r}"
        )
    _check_digest(application)
    if application.approved_resume_sha256 != application.resume_sha256:
        raise ApplicationTransitionError(
            "the resume changed after approval; re-approval is required"
        )
    if application.approved_at is None:
        raise ApplicationTransitionError("approval timestamp is missing")
    now = at or _utcnow()
    return application.model_copy(
        update={
            "status": ApplicationStatus.SUBMITTED,
            "submitted_at": now,
            "updated_at": now,
        }
    )
