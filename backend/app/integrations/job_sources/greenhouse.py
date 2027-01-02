import html
import re
from datetime import datetime
from typing import Any

import httpx

from app.domain.jobs import JobListing, SearchQuery, WorkMode
from app.domain.location_metadata import (
    parse_location_text,
    restriction_flags_from_fields,
    work_mode_from_value,
)
from app.integrations.job_sources.base import (
    JobSource,
    JobSourceFetchError,
    JobSourceParseError,
    SourceInfo,
)
from app.integrations.job_sources.filtering import filter_listings
from app.integrations.job_sources.location_parsing import build_job_location

_API_BASE = "https://boards-api.greenhouse.io/v1/boards"
_TAG_RE = re.compile(r"<[^>]+>")


class GreenhouseJobSource(JobSource):
    """Reads a company's public Greenhouse job board.

    Greenhouse boards do not expose the employer name, so the board token is
    used as the company until the candidate or a later enrichment step
    confirms the real name.
    """

    def __init__(
        self,
        board_token: str,
        *,
        company_name: str | None = None,
        client: httpx.Client | None = None,
        timeout: float = 15.0,
    ) -> None:
        token = board_token.strip()
        if not token:
            raise ValueError("board_token is required")
        self._board_token = token
        self._company = (company_name or "").strip() or token
        self._client = client or httpx.Client(timeout=timeout)
        self.info = SourceInfo(
            name=f"greenhouse:{token}",
            rate_limit_per_minute=60,
            supports_pagination=False,
            terms_note="Greenhouse public job board API",
        )

    def search(self, query: SearchQuery) -> list[JobListing]:
        payload = self._fetch_board(content=True)
        listings = parse_greenhouse_jobs(
            payload, self._board_token, company_name=self._company
        )
        return filter_listings(listings, query)

    def open_external_ids(self) -> set[str]:
        payload = self._fetch_board(content=False)
        jobs = payload.get("jobs")
        if not isinstance(jobs, list):
            raise JobSourceParseError("greenhouse payload is missing a 'jobs' list")
        ids: set[str] = set()
        for raw in jobs:
            if not isinstance(raw, dict):
                continue
            value = raw.get("id")
            if isinstance(value, (int, float)):
                ids.add(str(value))
        return ids

    def _fetch_board(self, *, content: bool) -> dict[str, Any]:
        try:
            response = self._client.get(
                f"{_API_BASE}/{self._board_token}/jobs",
                params={"content": "true" if content else "false"},
            )
        except httpx.HTTPError as exc:
            raise JobSourceFetchError(f"greenhouse request failed: {exc}") from exc
        if response.status_code >= 400:
            raise JobSourceFetchError(
                f"greenhouse returned HTTP {response.status_code}"
            )
        try:
            payload = response.json()
        except ValueError as exc:
            raise JobSourceParseError("greenhouse response was not JSON") from exc
        if not isinstance(payload, dict):
            raise JobSourceParseError("greenhouse payload was not an object")
        return payload


def parse_greenhouse_jobs(
    payload: dict[str, Any],
    board_token: str,
    *,
    company_name: str | None = None,
) -> list[JobListing]:
    jobs = payload.get("jobs")
    if not isinstance(jobs, list):
        raise JobSourceParseError("greenhouse payload is missing a 'jobs' list")

    listings: list[JobListing] = []
    for raw in jobs:
        if not isinstance(raw, dict):
            continue
        title = _clean_text(raw.get("title"))
        absolute_url = raw.get("absolute_url")
        if not title or not isinstance(absolute_url, str):
            continue

        location = raw.get("location")
        location_name = (
            _clean_text(location.get("name")) if isinstance(location, dict) else ""
        )
        structured_country = (
            _clean_text(location.get("country")) if isinstance(location, dict) else ""
        )
        metadata_fields, metadata_locations = _metadata_fields(raw.get("metadata"))
        explicit_mode = _metadata_work_mode(metadata_fields)
        work_authorization, sponsorship = restriction_flags_from_fields(metadata_fields)
        parsed_location = parse_location_text(location_name)
        work_mode = explicit_mode
        if work_mode is None and parsed_location.work_mode is None:
            if "remote" in f"{title} {location_name}".lower():
                work_mode = WorkMode.REMOTE
        description = _html_to_text(raw.get("content"))
        job_location = build_job_location(
            city=location_name
            or (metadata_locations[0] if metadata_locations else None),
            country=structured_country or None,
            work_mode=work_mode,
            location_texts=[location_name, *metadata_locations],
            work_authorization_required=work_authorization,
            sponsorship_available=sponsorship,
            description=description,
        )

        listings.append(
            JobListing(
                source=f"greenhouse:{board_token}",
                external_id=raw.get("id"),
                company=company_name or board_token,
                title=title,
                description=description,
                canonical_url=absolute_url,
                location=job_location,
                published_at=_parse_datetime(raw.get("updated_at")),
            )
        )
    return listings


def _metadata_fields(value: Any) -> tuple[list[tuple[str, object]], list[str]]:
    fields: list[tuple[str, object]] = []
    locations: list[str] = []
    if not isinstance(value, list):
        return fields, locations
    for entry in value:
        if not isinstance(entry, dict):
            continue
        name = _clean_text(entry.get("name"))
        if not name:
            continue
        raw_value = entry.get("value")
        fields.append((name, raw_value))
        lowered = name.lower()
        if "location" not in lowered or "type" in lowered:
            continue
        if isinstance(raw_value, list):
            locations.extend(
                item.strip()
                for item in raw_value
                if isinstance(item, str) and item.strip()
            )
        elif isinstance(raw_value, str) and raw_value.strip():
            locations.append(raw_value.strip())
    return fields, locations


def _metadata_work_mode(fields: list[tuple[str, object]]) -> WorkMode | None:
    for name, value in fields:
        lowered = name.lower()
        if not any(
            marker in lowered
            for marker in (
                "location type",
                "workplace type",
                "work type",
                "remote status",
            )
        ):
            continue
        if isinstance(value, list):
            text = " ".join(item for item in value if isinstance(item, str))
        else:
            text = value if isinstance(value, str) else ""
        mode = work_mode_from_value(text)
        if mode is not None:
            return mode
    return None


def _clean_text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _html_to_text(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    unescaped = html.unescape(value)
    return " ".join(_TAG_RE.sub(" ", unescaped).split())


def _parse_datetime(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
