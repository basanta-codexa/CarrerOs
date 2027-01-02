from datetime import date

from app.domain.candidate import (
    CandidateProfile,
    Experience,
    Project,
    Skill,
    VerificationStatus,
)
from app.domain.eligibility import EligibilityStatus
from app.domain.jobs import JobListing, JobLocation, JobStatus, Seniority, WorkMode
from app.domain.matching import match_job


def _job(**overrides) -> JobListing:
    data = {
        "source": "fixture",
        "company": "Example Co",
        "title": "Junior Machine Learning Engineer",
        "description": (
            "Requirements: Python, PyTorch or TensorFlow. Preferred: Docker."
        ),
        "canonical_url": "https://example.com/jobs/1",
        "location": JobLocation(country="India", work_mode=WorkMode.ONSITE),
    }
    data.update(overrides)
    return JobListing(**data)


def _strong_profile() -> CandidateProfile:
    confirmed = VerificationStatus.CANDIDATE_CONFIRMED
    return CandidateProfile(
        full_name="Basanta",
        email="basanta@example.com",
        location="India",
        experience_level="fresher",
        skills=[Skill(canonical_name="Python", verification_status=confirmed)],
        projects=[
            Project(
                name="Image classifier",
                technologies=["PyTorch"],
                verification_status=confirmed,
            )
        ],
    )


def test_strong_candidate_scores_high_with_evidence() -> None:
    result = match_job(_strong_profile(), _job())

    assert result.eligibility.status == EligibilityStatus.ELIGIBLE
    assert result.overall_score >= 70
    assert result.scoring_version == "matching-v2"
    matched = {item.requirement: item.evidence for item in result.strong_matches}
    assert matched["python"] == ["Python"]
    assert matched["pytorch"] == ["Image classifier"]
    assert "tensorflow" not in result.missing_requirements
    assert "docker" in result.missing_requirements
    assert "Strong alignment:" in result.explanation


def test_unreviewed_evidence_is_uncertain_not_strong() -> None:
    profile = CandidateProfile(
        full_name="Basanta",
        experience_level="fresher",
        skills=[Skill(canonical_name="Python")],
    )

    result = match_job(profile, _job())

    assert "python" in result.uncertain_requirements
    assert result.missing_requirements


def test_rejected_evidence_counts_as_missing() -> None:
    profile = CandidateProfile(
        full_name="Basanta",
        experience_level="fresher",
        skills=[
            Skill(
                canonical_name="Python",
                verification_status=VerificationStatus.REJECTED,
            )
        ],
    )

    result = match_job(profile, _job())

    assert "python" in result.missing_requirements
    assert "python" not in result.uncertain_requirements


def test_ineligible_job_still_explains_why() -> None:
    result = match_job(_strong_profile(), _job(status=JobStatus.CONFIRMED_CLOSED))

    assert result.eligibility.status == EligibilityStatus.INELIGIBLE
    assert result.explanation.startswith("Recommendation: Not eligible")


def test_ineligible_score_is_capped_but_components_stay_visible() -> None:
    result = match_job(_strong_profile(), _job(status=JobStatus.CONFIRMED_CLOSED))

    assert result.eligibility.status == EligibilityStatus.INELIGIBLE
    assert result.overall_score <= 40.0
    assert result.component_scores["required_skill_coverage"] == 100.0
    assert "Score note: capped at 40.0" in result.explanation


def _mid_profile() -> CandidateProfile:
    confirmed = VerificationStatus.CANDIDATE_CONFIRMED
    return CandidateProfile(
        full_name="Mira",
        location="India",
        experience_level="mid",
        skills=[Skill(canonical_name="Python", verification_status=confirmed)],
        experiences=[
            Experience(
                organization="Example Co",
                role="Data Engineer",
                start_date=date(2020, 1, 1),
                end_date=date(2024, 1, 1),
                verification_status=confirmed,
            )
        ],
    )


def test_over_level_role_scores_lower_than_exact_level_match() -> None:
    exact = match_job(
        _mid_profile(),
        _job(
            title="Data Engineer",
            description="Requirements: Python.",
            seniority=Seniority.MID,
        ),
    )
    staff = match_job(
        _mid_profile(),
        _job(
            title="Staff Data Engineer",
            description="Requirements: Python.",
        ),
    )

    assert exact.component_scores["seniority_fit"] == 100.0
    assert staff.component_scores["seniority_fit"] == 20.0
    assert exact.overall_score > staff.overall_score


def test_one_level_gap_scores_seventy_and_unknown_candidate_scores_fifty() -> None:
    senior = match_job(
        _mid_profile(),
        _job(
            title="Senior Data Engineer",
            description="Requirements: Python.",
        ),
    )
    unknown = match_job(
        CandidateProfile(
            full_name="Sam",
            location="India",
            skills=[Skill(canonical_name="Python")],
        ),
        _job(
            title="Senior Data Engineer",
            description="Requirements: Python.",
        ),
    )

    assert senior.component_scores["seniority_fit"] == 70.0
    assert unknown.component_scores["seniority_fit"] == 50.0


def test_duplicate_skill_across_segments_counted_once() -> None:
    from app.domain.requirements import (
        ExtractedRequirements,
        JobRequirement,
        RequirementType,
    )

    extracted = ExtractedRequirements(
        requirements=[
            JobRequirement(name="python", requirement_type=RequirementType.REQUIRED),
            JobRequirement(name="python", requirement_type=RequirementType.PREFERRED),
            JobRequirement(name="docker", requirement_type=RequirementType.PREFERRED),
        ]
    )
    profile = CandidateProfile(full_name="Basanta", experience_level="fresher")

    result = match_job(profile, _job(), extracted=extracted)

    assert result.missing_requirements == ["python", "docker"]


def test_location_only_listing_is_not_a_strong_match() -> None:
    result = match_job(
        _strong_profile(),
        _job(
            title="Operations Coordinator",
            description="Join our team and help customers.",
        ),
    )

    assert result.component_scores == {"location_fit": 85.0}
    assert result.strong_matches == []
    assert result.overall_score <= 40.0
    assert result.explanation.startswith("Recommendation: Weak match")
    assert "no requirement matched confirmed evidence" in result.explanation


def test_sparse_listing_without_recognized_requirements_is_capped() -> None:
    result = match_job(
        _strong_profile(),
        _job(
            title="Junior Operations Associate",
            description="Join our team and help customers.",
        ),
    )

    assert "seniority_fit" in result.component_scores
    assert result.strong_matches == []
    assert result.overall_score <= 40.0
    assert "Recommendation: Strong match" not in result.explanation


def test_component_scores_are_weighted_and_present() -> None:
    result = match_job(_strong_profile(), _job())

    assert result.component_scores["required_skill_coverage"] == 100.0
    assert result.component_scores["project_evidence"] == 50.0
    assert result.component_scores["preferred_skill_coverage"] == 0.0
