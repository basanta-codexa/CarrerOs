"""Shared assembly of JobLocation metadata from adapter signals."""

from __future__ import annotations

from collections.abc import Iterable

from app.domain.jobs import JobLocation, WorkMode
from app.domain.location_metadata import (
    parse_country_field,
    parse_description_restrictions,
    parse_location_text,
)


def _unique(values: Iterable[str]) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        cleaned = value.strip()
        if not cleaned:
            continue
        key = cleaned.lower()
        if key in seen:
            continue
        seen.add(key)
        result.append(cleaned)
    return result


def build_job_location(
    *,
    city: str | None = None,
    country: str | None = None,
    work_mode: WorkMode | None = None,
    location_texts: Iterable[str | None] = (),
    eligible_countries: Iterable[str] = (),
    timezone_restrictions: Iterable[str] = (),
    work_authorization_required: bool | None = None,
    sponsorship_available: bool | None = None,
    description: str = "",
    derive_remote_restrictions: bool = True,
) -> JobLocation:
    """Combine structured and free-text location metadata conservatively."""
    texts = [text for text in location_texts if text and text.strip()]
    parsed_texts = [parse_location_text(text) for text in texts]
    description_flags = parse_description_restrictions(description)

    mode = work_mode
    if mode is None or mode == WorkMode.UNKNOWN:
        for parsed in parsed_texts:
            if parsed.work_mode is not None:
                mode = parsed.work_mode
                break
    if mode is None:
        mode = WorkMode.UNKNOWN

    structured_country = country.strip() if country and country.strip() else None
    country_tokens = (
        parse_country_field(structured_country) if structured_country else []
    )

    located_countries: list[str] = []
    located_timezones: list[str] = []
    for parsed in parsed_texts:
        located_countries.extend(parsed.countries)
        located_timezones.extend(parsed.timezone_restrictions)

    resolved_country = structured_country
    if resolved_country is None:
        if located_countries:
            resolved_country = located_countries[0]
        elif description_flags.eligible_countries:
            resolved_country = description_flags.eligible_countries[0]

    resolved_eligible: list[str] = list(eligible_countries)
    if mode == WorkMode.REMOTE and derive_remote_restrictions:
        resolved_eligible.extend(country_tokens)
        resolved_eligible.extend(located_countries)
    elif mode in (WorkMode.ONSITE, WorkMode.HYBRID):
        if len(_unique(located_countries)) > 1:
            resolved_eligible.extend(located_countries)
    resolved_eligible.extend(description_flags.eligible_countries)

    resolved_timezones = list(timezone_restrictions)
    resolved_timezones.extend(located_timezones)
    resolved_timezones.extend(description_flags.timezone_restrictions)

    return JobLocation(
        country=resolved_country,
        city=city.strip() if city and city.strip() else None,
        work_mode=mode,
        eligible_countries=_unique(resolved_eligible),
        work_authorization_required=(
            work_authorization_required
            if work_authorization_required is not None
            else description_flags.work_authorization_required
        ),
        sponsorship_available=(
            sponsorship_available
            if sponsorship_available is not None
            else description_flags.sponsorship_available
        ),
        timezone_restrictions=_unique(resolved_timezones),
    )
