import pytest

from app.domain.candidate import (
    CandidateProfile,
    Education,
    EvidenceRecord,
    Experience,
    Project,
    Skill,
    VerificationStatus,
)
from app.services.profile_review import (
    ClaimNotFoundError,
    ReviewAction,
    ReviewValidationError,
    confirm_profile,
    review_claim,
    review_field,
)


def _draft() -> CandidateProfile:
    return CandidateProfile(
        full_name="Basanta Example",
        skills=[Skill(canonical_name="Python")],
        projects=[Project(name="Classifier")],
        education=[Education(institution="Example University", degree="B.Tech")],
        experiences=[Experience(organization="Example Org", role="Intern")],
        evidence_records=[
            EvidenceRecord(
                claim="Built a classifier",
                claim_type="project_experience",
                source_type="resume",
                confidence=1.0,
            )
        ],
    )


def test_confirm_marks_all_unreviewed_claims() -> None:
    confirmed = confirm_profile(_draft())

    assert confirmed.skills[0].verification_status == (
        VerificationStatus.CANDIDATE_CONFIRMED
    )
    assert confirmed.projects[0].verification_status == (
        VerificationStatus.CANDIDATE_CONFIRMED
    )
    assert confirmed.education[0].verification_status == (
        VerificationStatus.CANDIDATE_CONFIRMED
    )
    assert confirmed.experiences[0].verification_status == (
        VerificationStatus.CANDIDATE_CONFIRMED
    )
    assert confirmed.evidence_records[0].verification_status == (
        VerificationStatus.CANDIDATE_CONFIRMED
    )


def test_confirm_does_not_mutate_input() -> None:
    draft = _draft()

    confirm_profile(draft)

    assert draft.skills[0].verification_status == (
        VerificationStatus.EXTRACTED_UNREVIEWED
    )


def test_confirm_is_idempotent_and_respects_rejected() -> None:
    draft = _draft()
    draft = draft.model_copy(
        update={
            "skills": [
                Skill(
                    canonical_name="Python",
                    verification_status=VerificationStatus.REJECTED,
                )
            ]
        }
    )

    once = confirm_profile(draft)
    twice = confirm_profile(once)

    assert twice == once
    assert once.skills[0].verification_status == VerificationStatus.REJECTED
    assert once.projects[0].verification_status == (
        VerificationStatus.CANDIDATE_CONFIRMED
    )


def test_confirm_marks_scalar_fields_too() -> None:
    confirmed = confirm_profile(_draft())

    assert confirmed.field_verification["full_name"] == (
        VerificationStatus.CANDIDATE_CONFIRMED
    )


def test_review_claim_confirm_and_reject_are_independent() -> None:
    draft = _draft().model_copy(
        update={
            "skills": [
                Skill(canonical_name="Python"),
                Skill(canonical_name="Docker"),
            ]
        }
    )

    confirmed = review_claim(draft, "skills", 0, ReviewAction.CONFIRM)
    rejected = review_claim(confirmed, "skills", 1, ReviewAction.REJECT)

    assert rejected.skills[0].verification_status == (
        VerificationStatus.CANDIDATE_CONFIRMED
    )
    assert rejected.skills[1].verification_status == VerificationStatus.REJECTED
    assert draft.skills[0].verification_status == (
        VerificationStatus.EXTRACTED_UNREVIEWED
    )
    assert rejected.projects[0].verification_status == (
        VerificationStatus.EXTRACTED_UNREVIEWED
    )


def test_review_claim_correct_records_correction() -> None:
    draft = _draft()

    corrected = review_claim(
        draft,
        "projects",
        0,
        ReviewAction.CORRECT,
        updates={"name": "Fixed Classifier", "technologies": ["Python"]},
    )

    assert corrected.projects[0].name == "Fixed Classifier"
    assert corrected.projects[0].verification_status == (
        VerificationStatus.CANDIDATE_CORRECTED
    )
    assert draft.projects[0].name == "Classifier"


def test_review_claim_validates_input() -> None:
    draft = _draft()

    with pytest.raises(ClaimNotFoundError):
        review_claim(draft, "skills", 3, ReviewAction.CONFIRM)
    with pytest.raises(ReviewValidationError):
        review_claim(draft, "nope", 0, ReviewAction.CONFIRM)
    with pytest.raises(ReviewValidationError):
        review_claim(draft, "skills", 0, ReviewAction.CORRECT, updates={})
    with pytest.raises(ReviewValidationError):
        review_claim(
            draft,
            "skills",
            0,
            ReviewAction.CORRECT,
            updates={"verification_status": "candidate_confirmed"},
        )
    with pytest.raises(ReviewValidationError):
        review_claim(
            draft,
            "skills",
            0,
            ReviewAction.CONFIRM,
            updates={"canonical_name": "Rust"},
        )


def test_review_field_confirm_correct_and_reject() -> None:
    draft = _draft()

    confirmed = review_field(draft, "summary", ReviewAction.CONFIRM)
    corrected = review_field(
        confirmed,
        "summary",
        ReviewAction.CORRECT,
        value="Backend engineer.",
        has_value=True,
    )
    rejected = review_field(corrected, "summary", ReviewAction.REJECT)

    assert confirmed.field_verification["summary"] == (
        VerificationStatus.CANDIDATE_CONFIRMED
    )
    assert corrected.summary == "Backend engineer."
    assert corrected.field_verification["summary"] == (
        VerificationStatus.CANDIDATE_CORRECTED
    )
    assert rejected.field_verification["summary"] == VerificationStatus.REJECTED
    assert draft.summary is None


def test_review_field_validates_name_and_value() -> None:
    draft = _draft()

    with pytest.raises(ReviewValidationError):
        review_field(draft, "not_a_field", ReviewAction.CONFIRM)
    with pytest.raises(ReviewValidationError):
        review_field(draft, "summary", ReviewAction.CORRECT, has_value=False)
    with pytest.raises(ReviewValidationError):
        review_field(
            draft,
            "email",
            ReviewAction.CORRECT,
            value="not-an-email",
            has_value=True,
        )
    with pytest.raises(ReviewValidationError):
        review_field(
            draft,
            "summary",
            ReviewAction.CONFIRM,
            value="ignored",
            has_value=True,
        )
