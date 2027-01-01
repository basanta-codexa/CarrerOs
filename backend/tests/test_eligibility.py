from datetime import date

from app.domain.candidate import CandidateProfile, Experience
from app.domain.eligibility import (
    EligibilityStatus,
    candidate_level,
    candidate_years_experience,
    evaluate_eligibility,
)
from app.domain.jobs import (
    JobListing,
    JobLocation,
    JobStatus,
    Seniority,
    WorkMode,
)
from app.domain.requirements import ExtractedRequirements


def _profile(**overrides) -> CandidateProfile:
    data = {"full_name": "Basanta", "location": "India"}
    data.update(overrides)
    return CandidateProfile(**data)


def _job(**overrides) -> JobListing:
    data = {
        "source": "fixture",
        "company": "Example Co",
        "title": "ML Engineer",
        "canonical_url": "https://example.com/jobs/1",
    }
    data.update(overrides)
    return JobListing(**data)


def test_eligible_by_default() -> None:
    result = evaluate_eligibility(_profile(), _job())

    assert result.status == EligibilityStatus.ELIGIBLE
    assert result.issues == []


def test_closed_listing_is_ineligible() -> None:
    result = evaluate_eligibility(_profile(), _job(status=JobStatus.CONFIRMED_CLOSED))

    assert result.status == EligibilityStatus.INELIGIBLE
    assert result.is_blocked is True
    assert result.issues[0].code == "listing_closed"


def test_possibly_closed_listing_needs_review() -> None:
    result = evaluate_eligibility(_profile(), _job(status=JobStatus.POSSIBLY_CLOSED))

    assert result.status == EligibilityStatus.NEEDS_REVIEW
    assert result.is_blocked is False
    assert result.issues[0].code == "listing_possibly_closed"
    assert result.issues[0].blocking is False


def test_senior_role_blocks_entry_candidate() -> None:
    result = evaluate_eligibility(
        _profile(experience_level="fresher"),
        _job(seniority=Seniority.SENIOR),
    )

    assert result.status == EligibilityStatus.INELIGIBLE
    assert result.issues[0].code == "seniority_mismatch"


def test_senior_role_with_unknown_level_needs_review() -> None:
    result = evaluate_eligibility(_profile(), _job(seniority=Seniority.LEAD))

    assert result.status == EligibilityStatus.NEEDS_REVIEW
    assert result.issues[0].code == "seniority_unknown"


def test_remote_country_restriction() -> None:
    location = JobLocation(
        work_mode=WorkMode.REMOTE, eligible_countries=["United States"]
    )

    blocked = evaluate_eligibility(_profile(), _job(location=location))
    assert blocked.status == EligibilityStatus.INELIGIBLE
    assert blocked.issues[0].code == "country_not_eligible"

    matching = evaluate_eligibility(
        _profile(location="United States"), _job(location=location)
    )
    assert matching.status == EligibilityStatus.ELIGIBLE

    unknown = evaluate_eligibility(_profile(location=None), _job(location=location))
    assert unknown.status == EligibilityStatus.NEEDS_REVIEW


def test_onsite_other_country_needs_relocation_review() -> None:
    location = JobLocation(work_mode=WorkMode.ONSITE, country="Germany", city="Berlin")

    result = evaluate_eligibility(_profile(), _job(location=location))

    assert result.status == EligibilityStatus.NEEDS_REVIEW
    assert result.issues[0].code == "relocation_unknown"


def test_work_authorization_requirement_flagged() -> None:
    location = JobLocation(work_authorization_required=True)

    result = evaluate_eligibility(_profile(), _job(location=location))

    assert result.status == EligibilityStatus.NEEDS_REVIEW
    assert result.issues[0].code == "work_authorization_unknown"


def test_candidate_level_detection() -> None:
    assert (
        candidate_level(_profile(experience_level="Fresher")) == Seniority.ENTRY_LEVEL
    )
    assert (
        candidate_level(_profile(experience_level="Senior Engineer"))
        == Seniority.SENIOR
    )
    assert candidate_level(_profile()) == Seniority.UNKNOWN

    intern_only = _profile(
        experiences=[_experience(date(2025, 8, 1), date(2025, 11, 30))]
    )
    assert candidate_level(intern_only) == Seniority.ENTRY_LEVEL

    seasoned = _profile(experiences=[_experience(date(2022, 1, 1), date(2025, 12, 31))])
    assert candidate_level(seasoned) == Seniority.MID


def _experience(start: date, end: date) -> Experience:
    return Experience(
        organization="Example Co",
        role="Engineer",
        start_date=start,
        end_date=end,
    )


def test_entry_candidate_blocked_by_years_requirement() -> None:
    result = evaluate_eligibility(
        _profile(experience_level="fresher"),
        _job(),
        ExtractedRequirements(required_years_experience=5),
    )

    assert result.status == EligibilityStatus.INELIGIBLE
    assert result.issues[0].code == "experience_requirement"
    assert result.issues[0].blocking is True


def test_unknown_level_years_requirement_needs_review() -> None:
    result = evaluate_eligibility(
        _profile(),
        _job(),
        ExtractedRequirements(required_years_experience=5),
    )

    assert result.status == EligibilityStatus.NEEDS_REVIEW
    assert result.issues[0].code == "experience_requirement"
    assert result.issues[0].blocking is False


def test_dated_experience_satisfies_years_requirement() -> None:
    profile = _profile(experiences=[_experience(date(2020, 1, 1), date(2026, 1, 1))])

    result = evaluate_eligibility(
        profile, _job(), ExtractedRequirements(required_years_experience=5)
    )

    assert result.status == EligibilityStatus.ELIGIBLE
    assert result.issues == []


def test_short_dated_experience_blocked_by_years_requirement() -> None:
    profile = _profile(experiences=[_experience(date(2025, 8, 1), date(2025, 11, 30))])
    years = candidate_years_experience(profile)
    assert years is not None
    assert years < 1.0

    result = evaluate_eligibility(
        profile, _job(), ExtractedRequirements(required_years_experience=5)
    )

    assert result.status == EligibilityStatus.INELIGIBLE
    assert result.issues[0].code == "experience_requirement"


def test_small_years_requirement_not_flagged() -> None:
    result = evaluate_eligibility(
        _profile(experience_level="fresher"),
        _job(),
        ExtractedRequirements(required_years_experience=2),
    )

    assert result.status == EligibilityStatus.ELIGIBLE
    assert result.issues == []


def test_years_issue_not_duplicated_when_seniority_blocks() -> None:
    result = evaluate_eligibility(
        _profile(experience_level="fresher"),
        _job(seniority=Seniority.SENIOR),
        ExtractedRequirements(required_years_experience=5),
    )

    assert [issue.code for issue in result.issues] == ["seniority_mismatch"]


def test_candidate_years_none_without_dated_experience() -> None:
    profile = _profile(
        experiences=[Experience(organization="Example Co", role="Engineer")]
    )

    assert candidate_years_experience(profile) is None
