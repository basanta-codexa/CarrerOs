from datetime import UTC, datetime

import pytest

from app.domain.applications import (
    Application,
    ApplicationStatus,
    ApplicationTransitionError,
    EligibilityOverrideRequiredError,
    InvalidResumeEditError,
    approve,
    edit_resume,
    mark_submitted,
    reject,
    resume_digest,
    withdraw,
)

NOW = datetime(2026, 12, 19, 12, 0, tzinfo=UTC)
MARKDOWN = "# Basanta\n\n- Built a classifier.\n"


def _application(**overrides) -> Application:
    data = {
        "job_id": 1,
        "profile_version": 1,
        "company": "Example Co",
        "title": "AI Engineer",
        "canonical_url": "https://example.com/jobs/1",
        "overall_score": 72.5,
        "eligibility_status": "eligible",
        "scoring_version": "matching-v1",
        "required_coverage": 0.75,
        "factuality_ok": True,
        "resume_markdown": MARKDOWN,
        "resume_sha256": resume_digest(MARKDOWN),
    }
    data.update(overrides)
    return Application(**data)


def test_prepared_application_starts_ready_for_review() -> None:
    application = _application()

    assert application.status == ApplicationStatus.READY_FOR_REVIEW
    assert application.approved_at is None
    assert application.submitted_at is None


def test_approve_records_hash_and_time() -> None:
    application = approve(_application(), note="Looks accurate", at=NOW)

    assert application.status == ApplicationStatus.APPROVED
    assert application.approved_at == NOW
    assert application.approved_resume_sha256 == application.resume_sha256
    assert application.approval_note == "Looks accurate"


def test_cannot_approve_twice_or_after_rejection() -> None:
    approved = approve(_application(), at=NOW)

    with pytest.raises(ApplicationTransitionError):
        approve(approved)

    rejected = reject(_application(), reason="Wrong info", at=NOW)
    with pytest.raises(ApplicationTransitionError):
        approve(rejected)


def test_cannot_approve_when_factuality_failed() -> None:
    with pytest.raises(ApplicationTransitionError):
        approve(_application(factuality_ok=False), at=NOW)


def test_ineligible_application_requires_override_ack_and_reason() -> None:
    ineligible = _application(eligibility_status="ineligible")

    with pytest.raises(EligibilityOverrideRequiredError, match="acknowledge"):
        approve(ineligible, at=NOW)
    with pytest.raises(EligibilityOverrideRequiredError, match="reason"):
        approve(ineligible, eligibility_override_acknowledged=True, at=NOW)
    with pytest.raises(EligibilityOverrideRequiredError, match="reason"):
        approve(
            ineligible,
            eligibility_override_acknowledged=True,
            eligibility_override_reason="   ",
            at=NOW,
        )

    overridden = approve(
        ineligible,
        note="Proceeding anyway",
        eligibility_override_acknowledged=True,
        eligibility_override_reason="  Equivalent industry experience  ",
        at=NOW,
    )

    assert overridden.status == ApplicationStatus.APPROVED
    assert overridden.eligibility_override_acknowledged is True
    assert overridden.eligibility_override_reason == "Equivalent industry experience"
    assert overridden.eligibility_override_at == NOW
    assert mark_submitted(overridden, at=NOW).status == ApplicationStatus.SUBMITTED


def test_override_is_rejected_for_eligible_application() -> None:
    with pytest.raises(ApplicationTransitionError, match="only valid for ineligible"):
        approve(
            _application(),
            eligibility_override_acknowledged=True,
            eligibility_override_reason="Not needed",
            at=NOW,
        )


def test_ineligible_submission_requires_recorded_override() -> None:
    overridden = approve(
        _application(eligibility_status="ineligible"),
        eligibility_override_acknowledged=True,
        eligibility_override_reason="Proceeding",
        at=NOW,
    )
    forged = overridden.model_copy(
        update={
            "eligibility_override_acknowledged": False,
            "eligibility_override_reason": None,
            "eligibility_override_at": None,
        }
    )

    with pytest.raises(ApplicationTransitionError, match="recorded eligibility"):
        mark_submitted(forged, at=NOW)


def test_edit_clears_eligibility_override_and_requires_it_again() -> None:
    overridden = approve(
        _application(eligibility_status="ineligible"),
        eligibility_override_acknowledged=True,
        eligibility_override_reason="Proceeding",
        at=NOW,
    )

    edited = edit_resume(overridden, markdown=MARKDOWN + "Extra.\n", at=NOW)

    assert edited.status == ApplicationStatus.READY_FOR_REVIEW
    assert edited.eligibility_override_acknowledged is False
    assert edited.eligibility_override_reason is None
    assert edited.eligibility_override_at is None
    with pytest.raises(EligibilityOverrideRequiredError):
        approve(edited, at=NOW)


def test_override_requires_reason_and_time_on_model() -> None:
    with pytest.raises(ValueError, match="override requires"):
        _application(eligibility_override_acknowledged=True)


def test_reject_records_reason() -> None:
    rejected = reject(_application(), reason="Not a fit", at=NOW)

    assert rejected.status == ApplicationStatus.REJECTED
    assert rejected.rejected_at == NOW
    assert rejected.rejection_reason == "Not a fit"


def test_submission_requires_approval() -> None:
    with pytest.raises(ApplicationTransitionError):
        mark_submitted(_application(), at=NOW)

    submitted = mark_submitted(approve(_application(), at=NOW), at=NOW)
    assert submitted.status == ApplicationStatus.SUBMITTED
    assert submitted.submitted_at == NOW


def test_resume_change_after_approval_blocks_submission() -> None:
    approved = approve(_application(), at=NOW)
    edited = approved.model_copy(
        update={
            "resume_markdown": MARKDOWN + "- Extra claim.\n",
            "resume_sha256": resume_digest(MARKDOWN + "- Extra claim.\n"),
        }
    )

    with pytest.raises(ApplicationTransitionError, match="changed after approval"):
        mark_submitted(edited, at=NOW)


def test_withdraw_only_from_approved() -> None:
    with pytest.raises(ApplicationTransitionError):
        withdraw(_application(), at=NOW)

    withdrawn = withdraw(approve(_application(), at=NOW), at=NOW)
    assert withdrawn.status == ApplicationStatus.WITHDRAWN


def test_edit_updates_digest_and_requires_reapproval() -> None:
    approved = approve(_application(), note="Looks accurate", at=NOW)
    new_markdown = MARKDOWN + "- Added a project.\n"

    edited = edit_resume(approved, markdown=new_markdown, at=NOW)

    assert edited.status == ApplicationStatus.READY_FOR_REVIEW
    assert edited.resume_markdown == new_markdown
    assert edited.resume_sha256 == resume_digest(new_markdown)
    assert edited.resume_sha256 != approved.resume_sha256
    assert edited.approved_at is None
    assert edited.approved_resume_sha256 is None
    assert edited.approval_note is None

    with pytest.raises(ApplicationTransitionError):
        mark_submitted(
            approved.model_copy(
                update={
                    "resume_markdown": new_markdown,
                    "resume_sha256": resume_digest(new_markdown),
                }
            ),
            at=NOW,
        )

    reapproved = approve(edited, note="Reviewed change", at=NOW)
    assert reapproved.status == ApplicationStatus.APPROVED
    assert reapproved.approved_resume_sha256 == edited.resume_sha256
    submitted = mark_submitted(reapproved, at=NOW)
    assert submitted.status == ApplicationStatus.SUBMITTED


def test_edit_same_content_keeps_approval() -> None:
    approved = approve(_application(), at=NOW)

    edited = edit_resume(approved, markdown=MARKDOWN, at=NOW)

    assert edited == approved


def test_edit_rejects_blank_text_and_terminal_states() -> None:
    with pytest.raises(InvalidResumeEditError):
        edit_resume(_application(), markdown="   \n", at=NOW)

    for application in (
        reject(_application(), at=NOW),
        mark_submitted(approve(_application(), at=NOW), at=NOW),
        withdraw(approve(_application(), at=NOW), at=NOW),
    ):
        with pytest.raises(ApplicationTransitionError):
            edit_resume(application, markdown=MARKDOWN + "x", at=NOW)


def test_mismatched_resume_digest_is_rejected() -> None:
    with pytest.raises(ValueError, match="does not match"):
        _application(resume_sha256="0" * 64)
