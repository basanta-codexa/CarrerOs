from datetime import date, timedelta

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


def test_remote_country_matching_is_alias_aware() -> None:
    location = JobLocation(work_mode=WorkMode.REMOTE, eligible_countries=["IN"])

    eligible = evaluate_eligibility(
        _profile(location="Bengaluru, India"), _job(location=location)
    )
    assert eligible.status == EligibilityStatus.ELIGIBLE
    assert eligible.issues == []

    blocked = evaluate_eligibility(
        _profile(location="Berlin, Germany"), _job(location=location)
    )
    assert blocked.status == EligibilityStatus.INELIGIBLE
    assert blocked.issues[0].code == "country_not_eligible"


def test_remote_country_falls_back_to_structured_country() -> None:
    location = JobLocation(work_mode=WorkMode.REMOTE, country="DE")

    blocked = evaluate_eligibility(_profile(), _job(location=location))
    assert blocked.status == EligibilityStatus.INELIGIBLE
    assert blocked.issues[0].code == "country_not_eligible"

    eligible = evaluate_eligibility(
        _profile(location="Berlin, DE"), _job(location=location)
    )
    assert eligible.status == EligibilityStatus.ELIGIBLE


def test_region_restriction_needs_review_instead_of_blocking() -> None:
    location = JobLocation(work_mode=WorkMode.REMOTE, eligible_countries=["EMEA"])

    result = evaluate_eligibility(_profile(), _job(location=location))

    assert result.status == EligibilityStatus.NEEDS_REVIEW
    assert result.issues[0].code == "location_restriction_unknown"
    assert result.issues[0].blocking is False

    matching = evaluate_eligibility(_profile(location="EMEA"), _job(location=location))
    assert matching.status == EligibilityStatus.ELIGIBLE


def test_onsite_other_country_needs_relocation_review() -> None:
    location = JobLocation(work_mode=WorkMode.ONSITE, country="Germany", city="Berlin")

    result = evaluate_eligibility(_profile(), _job(location=location))

    assert result.status == EligibilityStatus.NEEDS_REVIEW
    assert result.issues[0].code == "relocation_unknown"


def test_onsite_country_aliases_and_multiple_locations_match() -> None:
    location = JobLocation(work_mode=WorkMode.ONSITE, country="IN", city="Bengaluru")
    result = evaluate_eligibility(_profile(), _job(location=location))
    assert result.status == EligibilityStatus.ELIGIBLE
    assert result.issues == []

    multi = JobLocation(
        work_mode=WorkMode.HYBRID,
        country="Germany",
        city="Berlin",
        eligible_countries=["Canada"],
    )
    canada = evaluate_eligibility(
        _profile(location="Toronto, Canada"), _job(location=multi)
    )
    assert canada.status == EligibilityStatus.ELIGIBLE
    assert canada.issues == []

    elsewhere = evaluate_eligibility(_profile(), _job(location=multi))
    assert elsewhere.status == EligibilityStatus.NEEDS_REVIEW
    assert elsewhere.issues[0].code == "relocation_unknown"


def test_work_authorization_requirement_flagged() -> None:
    location = JobLocation(work_authorization_required=True)

    result = evaluate_eligibility(_profile(), _job(location=location))

    assert result.status == EligibilityStatus.NEEDS_REVIEW
    assert result.issues[0].code == "work_authorization_unknown"


def test_sponsorship_and_timezone_restrictions_need_review() -> None:
    location = JobLocation(
        work_mode=WorkMode.REMOTE,
        sponsorship_available=False,
        timezone_restrictions=["EST"],
    )

    result = evaluate_eligibility(_profile(), _job(location=location))

    assert result.status == EligibilityStatus.NEEDS_REVIEW
    assert [issue.code for issue in result.issues] == [
        "sponsorship_unavailable",
        "timezone_restriction",
    ]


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


def test_ongoing_experience_counts_through_today() -> None:
    profile = _profile(
        experiences=[
            Experience(
                organization="Example Co",
                role="Engineer",
                start_date=date(2021, 1, 1),
            )
        ]
    )

    years = candidate_years_experience(profile, as_of=date(2026, 1, 1))

    assert years is not None
    assert 4.99 < years < 5.01


def test_overlapping_experiences_are_counted_once() -> None:
    profile = _profile(
        experiences=[
            _experience(date(2020, 1, 1), date(2022, 1, 1)),
            _experience(date(2021, 1, 1), date(2023, 1, 1)),
        ]
    )

    years = candidate_years_experience(profile)

    assert years is not None
    assert 2.99 < years < 3.01


def test_overlapping_experiences_do_not_hide_years_gap() -> None:
    profile = _profile(
        experiences=[
            _experience(date(2020, 1, 1), date(2025, 1, 1)),
            _experience(date(2020, 6, 1), date(2025, 1, 1)),
        ]
    )

    result = evaluate_eligibility(
        profile, _job(), ExtractedRequirements(required_years_experience=8)
    )

    assert result.status == EligibilityStatus.INELIGIBLE
    assert result.issues[0].code == "experience_requirement"


def test_short_ongoing_experience_blocks_high_years_requirement() -> None:
    profile = _profile(
        experiences=[
            Experience(
                organization="Example Co",
                role="Engineer",
                start_date=date.today() - timedelta(days=365),
            )
        ]
    )

    result = evaluate_eligibility(
        profile, _job(), ExtractedRequirements(required_years_experience=5)
    )

    assert result.status == EligibilityStatus.INELIGIBLE
    assert result.issues[0].code == "experience_requirement"


def test_ongoing_under_one_year_is_entry_level() -> None:
    profile = _profile(
        experiences=[
            Experience(
                organization="Example Co",
                role="Engineer",
                start_date=date.today() - timedelta(days=90),
            )
        ]
    )

    assert candidate_level(profile) == Seniority.ENTRY_LEVEL
