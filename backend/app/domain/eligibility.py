"""Hard-constraint eligibility, evaluated before any relevance scoring.

Outcomes: eligible / ineligible / needs_review. A hard ineligibility is
never hidden by a high skill score later.
"""

from datetime import date
from enum import StrEnum

from pydantic import BaseModel, Field

from app.domain.candidate import CandidateProfile
from app.domain.jobs import JobListing, JobStatus, Seniority, WorkMode
from app.domain.location_metadata import (
    is_known_country,
    location_matches_restriction,
)
from app.domain.requirements import ExtractedRequirements


class EligibilityStatus(StrEnum):
    ELIGIBLE = "eligible"
    INELIGIBLE = "ineligible"
    NEEDS_REVIEW = "needs_review"


class EligibilityIssue(BaseModel):
    code: str
    message: str
    blocking: bool = False


class EligibilityResult(BaseModel):
    status: EligibilityStatus = EligibilityStatus.ELIGIBLE
    issues: list[EligibilityIssue] = Field(default_factory=list)

    @property
    def is_blocked(self) -> bool:
        return self.status == EligibilityStatus.INELIGIBLE


_ENTRY_MARKERS = ("fresher", "entry", "junior", "student", "graduate", "intern")
_SENIOR_MARKERS = ("senior", "lead", "principal", "staff", "architect")


def candidate_level(profile: CandidateProfile) -> Seniority:
    raw = (profile.experience_level or "").lower()
    if any(marker in raw for marker in _ENTRY_MARKERS):
        return Seniority.ENTRY_LEVEL
    if any(marker in raw for marker in _SENIOR_MARKERS):
        return Seniority.SENIOR
    if profile.experiences:
        years = candidate_years_experience(profile)
        if years is not None and years < 1.0:
            return Seniority.ENTRY_LEVEL
        return Seniority.MID
    return Seniority.UNKNOWN


def candidate_years_experience(
    profile: CandidateProfile, *, as_of: date | None = None
) -> float | None:
    """Total years across dated experience entries, or None if undated.

    Ongoing roles (no end_date) count through ``as_of`` (today by default).
    Overlapping ranges are merged so concurrent roles are counted once; entries
    without a start date are ignored because their duration is unknown.
    """
    today = as_of or date.today()
    intervals: list[tuple[date, date]] = []
    for experience in profile.experiences:
        start = experience.start_date
        if start is None:
            continue
        end = experience.end_date or today
        if end > today:
            end = today
        if end < start:
            continue
        intervals.append((start, end))
    if not intervals:
        return None

    intervals.sort(key=lambda interval: interval[0])
    merged_start, merged_end = intervals[0]
    total_days = 0
    for start, end in intervals[1:]:
        if start <= merged_end:
            merged_end = max(merged_end, end)
        else:
            total_days += (merged_end - merged_start).days
            merged_start, merged_end = start, end
    total_days += (merged_end - merged_start).days
    return total_days / 365.25


def evaluate_eligibility(
    profile: CandidateProfile,
    listing: JobListing,
    extracted: ExtractedRequirements | None = None,
) -> EligibilityResult:
    issues: list[EligibilityIssue] = []

    if listing.status == JobStatus.CONFIRMED_CLOSED:
        issues.append(
            EligibilityIssue(
                code="listing_closed",
                message="This listing is confirmed closed.",
                blocking=True,
            )
        )
    elif listing.status == JobStatus.POSSIBLY_CLOSED:
        issues.append(
            EligibilityIssue(
                code="listing_possibly_closed",
                message=(
                    "This listing no longer appears on its job board and may be "
                    "closed; confirm it is still open before applying."
                ),
            )
        )

    seniority_issues = _seniority_issues(profile, listing, extracted)
    issues.extend(seniority_issues)
    if not any(issue.blocking for issue in seniority_issues):
        issues.extend(_experience_years_issues(profile, extracted))
    issues.extend(_location_issues(profile, listing))
    if listing.location.work_authorization_required:
        issues.append(
            EligibilityIssue(
                code="work_authorization_unknown",
                message=(
                    "The listing mentions work authorization requirements; "
                    "confirm you are eligible to work in the job country."
                ),
            )
        )
    if listing.location.sponsorship_available is False:
        issues.append(
            EligibilityIssue(
                code="sponsorship_unavailable",
                message=(
                    "The listing states visa sponsorship is not available; "
                    "confirm you can work without sponsorship."
                ),
            )
        )
    if listing.location.timezone_restrictions:
        restrictions = ", ".join(listing.location.timezone_restrictions)
        issues.append(
            EligibilityIssue(
                code="timezone_restriction",
                message=(
                    f"Listing restricts location or time zone to {restrictions}; "
                    "confirm your location fits."
                ),
            )
        )

    if any(issue.blocking for issue in issues):
        status = EligibilityStatus.INELIGIBLE
    elif issues:
        status = EligibilityStatus.NEEDS_REVIEW
    else:
        status = EligibilityStatus.ELIGIBLE
    return EligibilityResult(status=status, issues=issues)


def _seniority_issues(
    profile: CandidateProfile,
    listing: JobListing,
    extracted: ExtractedRequirements | None = None,
) -> list[EligibilityIssue]:
    job_level = listing.seniority
    if extracted is not None and extracted.seniority != Seniority.UNKNOWN:
        job_level = extracted.seniority
    if job_level == Seniority.UNKNOWN:
        return []
    level = candidate_level(profile)
    job_is_senior = job_level in (Seniority.SENIOR, Seniority.LEAD)
    if job_is_senior and level == Seniority.ENTRY_LEVEL:
        return [
            EligibilityIssue(
                code="seniority_mismatch",
                message=(
                    "This is a senior-level role and your profile is entry-level."
                ),
                blocking=True,
            )
        ]
    if job_is_senior and level == Seniority.UNKNOWN:
        return [
            EligibilityIssue(
                code="seniority_unknown",
                message=(
                    "This is a senior-level role and your experience level "
                    "is not set; confirm it fits."
                ),
            )
        ]
    return []


def _experience_years_issues(
    profile: CandidateProfile,
    extracted: ExtractedRequirements | None,
) -> list[EligibilityIssue]:
    if extracted is None or not extracted.required_years_experience:
        return []
    required = extracted.required_years_experience
    if required < 3:
        return []

    years = candidate_years_experience(profile)
    if years is not None:
        if required > years + 2:
            return [
                EligibilityIssue(
                    code="experience_requirement",
                    message=(
                        f"Role requires at least {required} years of experience; "
                        f"your dated experience totals about {years:.1f} years."
                    ),
                    blocking=True,
                )
            ]
        return []

    level = candidate_level(profile)
    if level == Seniority.ENTRY_LEVEL:
        return [
            EligibilityIssue(
                code="experience_requirement",
                message=(
                    f"Role requires at least {required} years of experience; "
                    "your profile is entry-level."
                ),
                blocking=True,
            )
        ]
    if level == Seniority.UNKNOWN:
        return [
            EligibilityIssue(
                code="experience_requirement",
                message=(
                    f"Role requires at least {required} years of experience; "
                    "your experience level is not set, confirm it fits."
                ),
            )
        ]
    return []


def _location_issues(
    profile: CandidateProfile, listing: JobListing
) -> list[EligibilityIssue]:
    location = listing.location
    candidate_location = (profile.location or "").strip()
    eligible = [country for country in location.eligible_countries if country.strip()]

    if location.work_mode == WorkMode.REMOTE:
        if not eligible and location.country:
            eligible = [location.country]
        if not eligible:
            return []
        if not candidate_location:
            return [
                EligibilityIssue(
                    code="eligible_countries_unknown",
                    message=(
                        "Remote role restricted to "
                        f"{', '.join(eligible)}; "
                        "your location is not set."
                    ),
                )
            ]
        if any(
            location_matches_restriction(candidate_location, country)
            for country in eligible
        ):
            return []
        if all(is_known_country(country) for country in eligible):
            return [
                EligibilityIssue(
                    code="country_not_eligible",
                    message=(
                        "Remote role is only open to applicants in "
                        f"{', '.join(eligible)}."
                    ),
                    blocking=True,
                )
            ]
        return [
            EligibilityIssue(
                code="location_restriction_unknown",
                message=(
                    "Remote role is restricted to "
                    f"{', '.join(eligible)}; confirm your location fits."
                ),
            )
        ]

    if location.work_mode in (WorkMode.ONSITE, WorkMode.HYBRID):
        allowed_countries = [
            country for country in location.eligible_countries if country.strip()
        ]
        if location.country:
            allowed_countries.append(location.country)
        job_city = (location.city or "").lower()
        if candidate_location and (allowed_countries or job_city):
            country_match = any(
                location_matches_restriction(candidate_location, country)
                for country in allowed_countries
            )
            city_match = bool(job_city) and job_city in candidate_location.lower()
            if not country_match and not city_match:
                return [
                    EligibilityIssue(
                        code="relocation_unknown",
                        message=(
                            "Role is based in "
                            f"{location.city or location.country}; confirm "
                            "relocation or remote exceptions."
                        ),
                    )
                ]
    return []
