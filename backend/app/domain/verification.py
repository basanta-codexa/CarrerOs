"""Which claim statuses may be used in an application.

Only claims the candidate confirmed (or that were verified at the source)
are usable. Everything else must stay out of generated documents.
"""

from app.domain.candidate import CandidateProfile, VerificationStatus

APPROVED_STATUSES = frozenset(
    {
        VerificationStatus.CANDIDATE_CONFIRMED,
        VerificationStatus.CANDIDATE_CORRECTED,
        VerificationStatus.SOURCE_VERIFIED,
    }
)


MATERIAL_PROFILE_FIELDS = (
    "full_name",
    "email",
    "phone",
    "location",
    "summary",
    "experience_level",
    "professional_links",
)


def is_approved(status: VerificationStatus) -> bool:
    return status in APPROVED_STATUSES


def field_status(profile: CandidateProfile, field: str) -> VerificationStatus:
    """Review status for a scalar profile field; missing means unreviewed."""
    return profile.field_verification.get(
        field, VerificationStatus.EXTRACTED_UNREVIEWED
    )


def is_field_approved(profile: CandidateProfile, field: str) -> bool:
    return is_approved(field_status(profile, field))
