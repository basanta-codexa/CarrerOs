import json
import re
import unicodedata
from datetime import UTC, datetime
from html import unescape
from typing import Any
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from app.domain.job_normalization import canonicalize_url
from app.domain.jobs import (
    EmploymentType,
    JobListing,
    JobLocation,
    SearchQuery,
    WorkMode,
)
from app.domain.location_metadata import parse_country_field
from app.integrations.job_sources.base import JobSource, SourceInfo
from app.integrations.job_sources.filtering import filter_listings
from app.integrations.job_sources.http_fetching import PoliteFetcher
from app.integrations.job_sources.location_parsing import build_job_location

_JOB_LINK_RE = re.compile(r"(job|career|opening|position|vacanc|apply|role)", re.I)
_MAX_DETAIL_PAGES = 50


class GenericWebJobSource(JobSource):
    """Scrapes one company's public career pages.

    Tries structured JobPosting JSON-LD on detail pages first and falls back
    to heading/body heuristics. All fetching goes through PoliteFetcher, so
    robots.txt and per-domain rate limits apply.
    """

    def __init__(
        self,
        *,
        company: str,
        careers_url: str,
        fetcher: PoliteFetcher,
        name: str | None = None,
    ) -> None:
        if not company.strip():
            raise ValueError("company is required")
        if not careers_url.strip():
            raise ValueError("careers_url is required")
        self._company = company.strip()
        self._careers_url = careers_url.strip()
        self._fetcher = fetcher
        slug = re.sub(r"[^a-z0-9]+", "-", self._company.lower()).strip("-")
        self.info = SourceInfo(
            name=name or f"generic:{slug}",
            terms_note="public career pages; robots.txt honored",
        )

    def search(self, query: SearchQuery) -> list[JobListing]:
        listing_page = self._fetcher.fetch(self._careers_url)
        links = find_job_links(listing_page.text, str(listing_page.url))
        listings: list[JobListing] = []
        for link in links[:_MAX_DETAIL_PAGES]:
            try:
                detail = self._fetcher.fetch(link)
            except Exception:
                continue
            listing = parse_job_detail(
                detail.text,
                str(detail.url),
                company=self._company,
                source=self.info.name,
            )
            if listing is not None:
                listings.append(listing)
        return filter_listings(listings, query)


def find_job_links(page_html: str, base_url: str) -> list[str]:
    soup = BeautifulSoup(page_html, "html.parser")
    seen: set[str] = set()
    links: list[str] = []
    for anchor in soup.find_all("a", href=True):
        href = str(anchor["href"]).strip()
        if not href or href.startswith(("#", "mailto:", "tel:", "javascript:")):
            continue
        absolute = urljoin(base_url, href)
        if not _JOB_LINK_RE.search(absolute):
            continue
        canonical = canonicalize_url(absolute)
        if canonical in seen:
            continue
        seen.add(canonical)
        links.append(canonical)
    return links


def parse_job_detail(
    page_html: str, url: str, *, company: str, source: str
) -> JobListing | None:
    posting = extract_job_posting(page_html)
    if posting is not None:
        return _listing_from_posting(posting, url=url, company=company, source=source)

    soup = BeautifulSoup(page_html, "html.parser")
    heading = soup.find("h1")
    title = heading.get_text(" ", strip=True) if heading else ""
    if not title:
        return None
    description = " ".join(soup.get_text(" ").split())[:20000]
    return JobListing(
        source=source,
        company=company,
        title=title,
        description=description,
        canonical_url=url,
    )


def extract_job_posting(page_html: str) -> dict[str, Any] | None:
    soup = BeautifulSoup(page_html, "html.parser")
    for script in soup.find_all("script", attrs={"type": "application/ld+json"}):
        raw = script.string
        if not raw:
            continue
        try:
            data = json.loads(raw)
        except (ValueError, TypeError):
            continue
        posting = _find_job_posting(data)
        if posting is not None:
            return posting
    return None


def _find_job_posting(data: Any) -> dict[str, Any] | None:
    if isinstance(data, list):
        for item in data:
            found = _find_job_posting(item)
            if found is not None:
                return found
    elif isinstance(data, dict):
        if data.get("@type") == "JobPosting":
            return data
        graph = data.get("@graph")
        if isinstance(graph, list):
            return _find_job_posting(graph)
    return None


def _listing_from_posting(
    posting: dict[str, Any], *, url: str, company: str, source: str
) -> JobListing | None:
    title = _clean(posting.get("title"))
    if not title:
        return None
    org = posting.get("hiringOrganization")
    company_name = _clean(org.get("name")) if isinstance(org, dict) else ""
    description = _clean_html_text(posting.get("description"))
    location = _location_from_posting(posting, description=description)
    return JobListing(
        source=source,
        external_id=_string_or_none(posting.get("identifier")),
        company=company_name or company,
        title=title,
        description=description,
        canonical_url=url,
        location=location,
        employment_type=_employment_type(posting.get("employmentType")),
        published_at=_parse_posted_date(posting.get("datePosted")),
    )


def _country_from_address(value: Any) -> str:
    if isinstance(value, dict):
        return _clean(value.get("name")) or _clean(value.get("identifier"))
    return _clean(value)


def _applicant_requirement_values(value: Any) -> list[str]:
    """Collect country/region names or codes from schema.org requirements."""
    results: list[str] = []
    if isinstance(value, list):
        for item in value:
            results.extend(_applicant_requirement_values(item))
        return results
    if isinstance(value, str):
        return [value.strip()] if value.strip() else []
    if isinstance(value, dict):
        for key in (
            "name",
            "identifier",
            "addressCountry",
            "addressRegion",
            "addressLocality",
        ):
            if key in value:
                results.extend(_applicant_requirement_values(value[key]))
    return results


def _location_from_posting(
    posting: dict[str, Any], *, description: str = ""
) -> JobLocation:
    raw_locations = posting.get("jobLocation")
    if not isinstance(raw_locations, list):
        raw_locations = [raw_locations] if raw_locations is not None else []

    cities: list[str] = []
    countries: list[str] = []
    for raw_location in raw_locations:
        if not isinstance(raw_location, dict):
            continue
        address = raw_location.get("address")
        if not isinstance(address, dict):
            continue
        city = _clean(address.get("addressLocality"))
        country = _country_from_address(address.get("addressCountry"))
        if city:
            cities.append(city)
        if country:
            countries.append(country)

    requirements: list[str] = []
    for raw_requirement in _applicant_requirement_values(
        posting.get("applicantLocationRequirements")
    ):
        requirements.extend(parse_country_field(raw_requirement))

    remote = str(posting.get("jobLocationType", "")).upper() == "TELECOMMUTE"
    city = cities[0] if cities else None
    country = countries[0] if countries else None
    location_texts: list[str] = [*cities, *countries]
    work_mode = WorkMode.REMOTE if remote else None
    return build_job_location(
        city=city,
        country=country,
        work_mode=work_mode,
        location_texts=location_texts,
        eligible_countries=requirements if remote else (),
        description=description,
        derive_remote_restrictions=not (remote and requirements),
    )


def _employment_type(value: Any) -> EmploymentType:
    candidates: list[str] = []
    if isinstance(value, str):
        candidates = [value]
    elif isinstance(value, list):
        candidates = [item for item in value if isinstance(item, str)]
    normalized = (
        unicodedata.normalize("NFKD", candidates[0]).upper() if candidates else ""
    )
    try:
        return EmploymentType(normalized.lower())
    except ValueError:
        return EmploymentType.UNKNOWN


def _parse_posted_date(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip().replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed


def _string_or_none(value: Any) -> str | None:
    if isinstance(value, str) and value.strip():
        return value.strip()
    if isinstance(value, (int, float)):
        return str(value)
    return None


def _clean(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _clean_html_text(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    soup = BeautifulSoup(unescape(value), "html.parser")
    text = " ".join(soup.get_text(" ").split())
    return re.sub(r"\s+([.,;:!?%])", r"\1", text)
