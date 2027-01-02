from datetime import UTC, datetime
from typing import Any

import httpx

from app.domain.jobs import (
    EmploymentType,
    JobListing,
    SearchQuery,
    WorkMode,
)
from app.domain.location_metadata import parse_location_text, work_mode_from_value
from app.integrations.job_sources.base import (
    JobSource,
    JobSourceFetchError,
    JobSourceParseError,
    SourceInfo,
)
from app.integrations.job_sources.filtering import filter_listings
from app.integrations.job_sources.location_parsing import build_job_location

_API_BASE = "https://api.lever.co/v0/postings"

_COMMITMENT_TO_EMPLOYMENT = {
    "full-time": EmploymentType.FULL_TIME,
    "full time": EmploymentType.FULL_TIME,
    "part-time": EmploymentType.PART_TIME,
    "part time": EmploymentType.PART_TIME,
    "contract": EmploymentType.CONTRACT,
    "internship": EmploymentType.INTERNSHIP,
    "temporary": EmploymentType.TEMPORARY,
}


class LeverJobSource(JobSource):
    """Reads a company's public Lever postings feed.

    Lever does not include the employer name in the feed, so the site name is
    used as the company until confirmed.
    """

    def __init__(
        self,
        site: str,
        *,
        company_name: str | None = None,
        client: httpx.Client | None = None,
        timeout: float = 15.0,
    ) -> None:
        site_name = site.strip()
        if not site_name:
            raise ValueError("site is required")
        self._site = site_name
        self._company = (company_name or "").strip() or site_name
        self._client = client or httpx.Client(timeout=timeout)
        self.info = SourceInfo(
            name=f"lever:{site_name}",
            rate_limit_per_minute=60,
            supports_pagination=False,
            terms_note="Lever public postings API",
        )

    def search(self, query: SearchQuery) -> list[JobListing]:
        payload = self._fetch_postings()
        return filter_listings(
            parse_lever_postings(payload, self._site, company_name=self._company),
            query,
        )

    def open_external_ids(self) -> set[str]:
        payload = self._fetch_postings()
        if not isinstance(payload, list):
            raise JobSourceParseError("lever payload was not a list of postings")
        ids: set[str] = set()
        for raw in payload:
            if not isinstance(raw, dict):
                continue
            value = raw.get("id")
            if isinstance(value, str) and value.strip():
                ids.add(value.strip())
            elif isinstance(value, (int, float)):
                ids.add(str(value))
        return ids

    def _fetch_postings(self) -> object:
        try:
            response = self._client.get(
                f"{_API_BASE}/{self._site}", params={"mode": "json"}
            )
        except httpx.HTTPError as exc:
            raise JobSourceFetchError(f"lever request failed: {exc}") from exc
        if response.status_code >= 400:
            raise JobSourceFetchError(f"lever returned HTTP {response.status_code}")
        try:
            return response.json()
        except ValueError as exc:
            raise JobSourceParseError("lever response was not JSON") from exc


def parse_lever_postings(
    payload: Any, site: str, *, company_name: str | None = None
) -> list[JobListing]:
    if not isinstance(payload, list):
        raise JobSourceParseError("lever payload was not a list of postings")

    listings: list[JobListing] = []
    for raw in payload:
        if not isinstance(raw, dict):
            continue
        title = _clean_text(raw.get("text"))
        hosted_url = raw.get("hostedUrl")
        if not title or not isinstance(hosted_url, str):
            continue

        categories = raw.get("categories")
        categories = categories if isinstance(categories, dict) else {}
        location_name = _clean_text(categories.get("location"))
        all_locations = _string_list(categories.get("allLocations"))
        explicit_mode = work_mode_from_value(raw.get("workplaceType"))
        parsed_location = parse_location_text(location_name)
        work_mode = explicit_mode
        if work_mode is None and parsed_location.work_mode is None:
            if "remote" in f"{title} {location_name}".lower():
                work_mode = WorkMode.REMOTE
        description = _description(raw)
        job_location = build_job_location(
            city=location_name or None,
            country=_clean_text(raw.get("country")) or None,
            work_mode=work_mode,
            location_texts=[location_name, *all_locations],
            description=description,
        )

        listings.append(
            JobListing(
                source=f"lever:{site}",
                external_id=raw.get("id"),
                company=company_name or site,
                title=title,
                description=description,
                canonical_url=hosted_url,
                location=job_location,
                employment_type=_employment_type(categories.get("commitment")),
                published_at=_parse_epoch_millis(raw.get("createdAt")),
            )
        )
    return listings


def _description(raw: dict[str, Any]) -> str:
    parts = [
        _clean_text(raw.get("descriptionPlain")),
        _clean_text(raw.get("additionalPlain")),
    ]
    return " ".join(part for part in parts if part)


def _employment_type(commitment: Any) -> EmploymentType:
    if not isinstance(commitment, str):
        return EmploymentType.UNKNOWN
    return _COMMITMENT_TO_EMPLOYMENT.get(
        " ".join(commitment.lower().split()), EmploymentType.UNKNOWN
    )


def _parse_epoch_millis(value: Any) -> datetime | None:
    if not isinstance(value, (int, float)):
        return None
    try:
        return datetime.fromtimestamp(value / 1000, tz=UTC)
    except (OverflowError, OSError, ValueError):
        return None


def _clean_text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _string_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [item.strip() for item in value if isinstance(item, str) and item.strip()]
