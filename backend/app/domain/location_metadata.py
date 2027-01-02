"""Country and work-restriction parsing shared by job source adapters.

The job board APIs expose location data in uneven ways: some return a
structured country code, some only a free-text location such as
``Remote - Germany``, and schema.org postings can carry an
``applicantLocationRequirements`` list. This module keeps those signals
instead of collapsing everything to a single city string, so eligibility
checks can see country and restriction metadata rather than assuming a role
is open to everyone.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.domain.jobs import WorkMode

# ISO 3166-1 alpha-2 codes mapped to the common English country name.
_COUNTRY_TABLE = """
AD=Andorra
AE=United Arab Emirates
AF=Afghanistan
AG=Antigua and Barbuda
AI=Anguilla
AL=Albania
AM=Armenia
AO=Angola
AQ=Antarctica
AR=Argentina
AS=American Samoa
AT=Austria
AU=Australia
AW=Aruba
AX=Åland Islands
AZ=Azerbaijan
BA=Bosnia and Herzegovina
BB=Barbados
BD=Bangladesh
BE=Belgium
BF=Burkina Faso
BG=Bulgaria
BH=Bahrain
BI=Burundi
BJ=Benin
BL=Saint Barthélemy
BM=Bermuda
BN=Brunei
BO=Bolivia
BQ=Caribbean Netherlands
BR=Brazil
BS=Bahamas
BT=Bhutan
BV=Bouvet Island
BW=Botswana
BY=Belarus
BZ=Belize
CA=Canada
CC=Cocos Islands
CD=DR Congo
CF=Central African Republic
CG=Republic of the Congo
CH=Switzerland
CI=Côte d'Ivoire
CK=Cook Islands
CL=Chile
CM=Cameroon
CN=China
CO=Colombia
CR=Costa Rica
CU=Cuba
CV=Cabo Verde
CW=Curaçao
CX=Christmas Island
CY=Cyprus
CZ=Czechia
DE=Germany
DJ=Djibouti
DK=Denmark
DM=Dominica
DO=Dominican Republic
DZ=Algeria
EC=Ecuador
EE=Estonia
EG=Egypt
EH=Western Sahara
ER=Eritrea
ES=Spain
ET=Ethiopia
FI=Finland
FJ=Fiji
FK=Falkland Islands
FM=Micronesia
FO=Faroe Islands
FR=France
GA=Gabon
GB=United Kingdom
GD=Grenada
GE=Georgia
GF=French Guiana
GG=Guernsey
GH=Ghana
GI=Gibraltar
GL=Greenland
GM=Gambia
GN=Guinea
GP=Guadeloupe
GQ=Equatorial Guinea
GR=Greece
GS=South Georgia
GT=Guatemala
GU=Guam
GW=Guinea-Bissau
GY=Guyana
HK=Hong Kong
HM=Heard Island
HN=Honduras
HR=Croatia
HT=Haiti
HU=Hungary
ID=Indonesia
IE=Ireland
IL=Israel
IM=Isle of Man
IN=India
IO=British Indian Ocean Territory
IQ=Iraq
IR=Iran
IS=Iceland
IT=Italy
JE=Jersey
JM=Jamaica
JO=Jordan
JP=Japan
KE=Kenya
KG=Kyrgyzstan
KH=Cambodia
KI=Kiribati
KM=Comoros
KN=Saint Kitts and Nevis
KP=North Korea
KR=South Korea
KW=Kuwait
KY=Cayman Islands
KZ=Kazakhstan
LA=Laos
LB=Lebanon
LC=Saint Lucia
LI=Liechtenstein
LK=Sri Lanka
LR=Liberia
LS=Lesotho
LT=Lithuania
LU=Luxembourg
LV=Latvia
LY=Libya
MA=Morocco
MC=Monaco
MD=Moldova
ME=Montenegro
MF=Saint Martin
MG=Madagascar
MH=Marshall Islands
MK=North Macedonia
ML=Mali
MM=Myanmar
MN=Mongolia
MO=Macau
MP=Northern Mariana Islands
MQ=Martinique
MR=Mauritania
MS=Montserrat
MT=Malta
MU=Mauritius
MV=Maldives
MW=Malawi
MX=Mexico
MY=Malaysia
MZ=Mozambique
NA=Namibia
NC=New Caledonia
NE=Niger
NF=Norfolk Island
NG=Nigeria
NI=Nicaragua
NL=Netherlands
NO=Norway
NP=Nepal
NR=Nauru
NU=Niue
NZ=New Zealand
OM=Oman
PA=Panama
PE=Peru
PF=French Polynesia
PG=Papua New Guinea
PH=Philippines
PK=Pakistan
PL=Poland
PM=Saint Pierre and Miquelon
PN=Pitcairn Islands
PR=Puerto Rico
PS=Palestine
PT=Portugal
PW=Palau
PY=Paraguay
QA=Qatar
RE=Réunion
RO=Romania
RS=Serbia
RU=Russia
RW=Rwanda
SA=Saudi Arabia
SB=Solomon Islands
SC=Seychelles
SD=Sudan
SE=Sweden
SG=Singapore
SH=Saint Helena
SI=Slovenia
SJ=Svalbard and Jan Mayen
SK=Slovakia
SL=Sierra Leone
SM=San Marino
SN=Senegal
SO=Somalia
SR=Suriname
SS=South Sudan
ST=São Tomé and Príncipe
SV=El Salvador
SX=Sint Maarten
SY=Syria
SZ=Eswatini
TC=Turks and Caicos Islands
TD=Chad
TF=French Southern Territories
TG=Togo
TH=Thailand
TJ=Tajikistan
TK=Tokelau
TL=Timor-Leste
TM=Turkmenistan
TN=Tunisia
TO=Tonga
TR=Turkey
TT=Trinidad and Tobago
TV=Tuvalu
TW=Taiwan
TZ=Tanzania
UA=Ukraine
UG=Uganda
UM=U.S. Minor Outlying Islands
US=United States
UY=Uruguay
UZ=Uzbekistan
VA=Vatican City
VC=Saint Vincent and the Grenadines
VE=Venezuela
VG=British Virgin Islands
VI=U.S. Virgin Islands
VN=Vietnam
VU=Vanuatu
WF=Wallis and Futuna
WS=Samoa
YE=Yemen
YT=Mayotte
ZA=South Africa
ZM=Zambia
ZW=Zimbabwe
"""

_COUNTRY_BY_CODE: dict[str, str] = {}
for _line in _COUNTRY_TABLE.strip().splitlines():
    _code, _name = _line.split("=", 1)
    _COUNTRY_BY_CODE[_code.strip().lower()] = _name.strip()

_EXTRA_COUNTRY_ALIASES = {
    "uk": "United Kingdom",
    "great britain": "United Kingdom",
    "britain": "United Kingdom",
    "usa": "United States",
    "u.s.": "United States",
    "u.s.a.": "United States",
    "united states of america": "United States",
    "uae": "United Arab Emirates",
    "south korea": "South Korea",
    "republic of korea": "South Korea",
    "north korea": "North Korea",
    "russia": "Russia",
    "czech republic": "Czechia",
    "viet nam": "Vietnam",
    "türkiye": "Turkey",
    "turkiye": "Turkey",
    "ivory coast": "Côte d'Ivoire",
    "cote d'ivoire": "Côte d'Ivoire",
    "cape verde": "Cabo Verde",
    "swaziland": "Eswatini",
    "burma": "Myanmar",
    "holland": "Netherlands",
    "macedonia": "North Macedonia",
    "congo": "Republic of the Congo",
    "drc": "DR Congo",
}

_COUNTRY_LOOKUP: dict[str, str] = {}
_ALIASES_BY_CANONICAL: dict[str, set[str]] = {}

for _code, _name in _COUNTRY_BY_CODE.items():
    _canonical = _name.lower()
    _COUNTRY_LOOKUP[_canonical] = _name
    _COUNTRY_LOOKUP[_code] = _name
    _ALIASES_BY_CANONICAL.setdefault(_canonical, set()).update({_canonical, _code})

for _alias, _name in _EXTRA_COUNTRY_ALIASES.items():
    _canonical = _name.lower()
    _COUNTRY_LOOKUP[_alias] = _name
    _ALIASES_BY_CANONICAL.setdefault(_canonical, set()).add(_alias)

# Two-letter tokens that are also US state abbreviations. They should not be
# treated as a country when they appear inside free-text locations like
# "San Francisco, CA"; structured country fields are trusted separately.
_AMBIGUOUS_FREE_TEXT_CODES = {
    "al",
    "ak",
    "az",
    "ar",
    "ca",
    "co",
    "ct",
    "de",
    "fl",
    "ga",
    "hi",
    "id",
    "il",
    "in",
    "ia",
    "ks",
    "ky",
    "la",
    "me",
    "md",
    "ma",
    "mi",
    "mn",
    "ms",
    "mo",
    "mt",
    "ne",
    "nv",
    "nh",
    "nj",
    "nm",
    "ny",
    "nc",
    "nd",
    "oh",
    "ok",
    "or",
    "pa",
    "ri",
    "sc",
    "sd",
    "tn",
    "tx",
    "ut",
    "vt",
    "va",
    "wa",
    "wv",
    "wi",
    "wy",
}
_AMBIGUOUS_COUNTRY_NAMES = {"georgia"}

_REGIONS: dict[str, str] = {
    "amer": "AMER",
    "americas": "Americas",
    "north america": "North America",
    "south america": "South America",
    "emea": "EMEA",
    "europe": "Europe",
    "eu": "EU",
    "european union": "EU",
    "eea": "EEA",
    "apac": "APAC",
    "asia pacific": "APAC",
    "asia-pacific": "APAC",
    "asia": "Asia",
    "latam": "LATAM",
    "latin america": "LATAM",
    "middle east": "Middle East",
    "africa": "Africa",
}
_UNRESTRICTED_REGIONS = {
    "global",
    "worldwide",
    "anywhere",
    "international",
    "all countries",
    "any location",
}
_TIMEZONE_ABBREVIATIONS = {
    "UTC",
    "GMT",
    "EST",
    "EDT",
    "CST",
    "CDT",
    "MST",
    "MDT",
    "PST",
    "PDT",
    "CET",
    "CEST",
    "EET",
    "EEST",
    "BST",
    "IST",
    "JST",
    "KST",
    "SGT",
    "AEST",
    "AEDT",
    "HKT",
    "NZST",
    "NZDT",
}
_UTC_OFFSET_RE = re.compile(r"\b(?:UTC|GMT)\s*[+-]\s*\d{1,2}(?::\d{2})?\b", re.I)
_TIMEZONE_PHRASE_RE = re.compile(r"\b(?:[A-Za-z]+\s+){0,3}time\s?zones?\b", re.I)
_WORK_MODE_WORDS_RE = re.compile(
    r"\b(?:fully\s+)?(?:remote|hybrid|on[- ]?site|in[- ]?office)\b", re.I
)
_WORK_MODE_SPLIT_RE = re.compile(r"[,;|/()\[\]:–—]+|\s+-\s+")


def _normalize(value: str) -> str:
    return " ".join(value.strip().lower().replace("’", "'").split())


def canonical_country(value: str | None) -> str | None:
    """Return the canonical country name for a code or name, or None."""
    if not value:
        return None
    normalized = _normalize(value)
    if normalized in _COUNTRY_LOOKUP:
        return _COUNTRY_LOOKUP[normalized]
    stripped = normalized.replace(".", "")
    return _COUNTRY_LOOKUP.get(stripped)


def is_known_country(value: str | None) -> bool:
    return canonical_country(value) is not None


def country_aliases(value: str) -> set[str]:
    """All lowercase names/codes that refer to the same country."""
    canonical = canonical_country(value)
    if canonical is None:
        return {_normalize(value)} if value.strip() else set()
    return set(_ALIASES_BY_CANONICAL.get(canonical.lower(), set()))


def _candidate_tokens(location: str) -> tuple[set[str], str]:
    lowered = _normalize(location).replace("u.s.", "us").replace("u.k.", "uk")
    tokens = re.findall(r"[a-z0-9]+", lowered)
    return set(tokens), " ".join(tokens)


def location_matches_country(candidate_location: str, country: str) -> bool:
    """True when the candidate's free-text location matches a country."""
    if not candidate_location.strip() or not country.strip():
        return False
    tokens, phrase_with_spaces = _candidate_tokens(candidate_location)
    padded = f" {phrase_with_spaces} "
    for alias in country_aliases(country):
        if not alias:
            continue
        alias_tokens = re.findall(r"[a-z0-9]+", alias)
        if not alias_tokens:
            continue
        if len(alias_tokens) == 1 and len(alias_tokens[0]) <= 2:
            if alias_tokens[0] in tokens:
                return True
            continue
        alias_phrase = " ".join(alias_tokens)
        if f" {alias_phrase} " in padded:
            return True
    return False


def location_matches_restriction(candidate_location: str, restriction: str) -> bool:
    """Match a candidate location against a country, region, or place token."""
    if location_matches_country(candidate_location, restriction):
        return True
    if not candidate_location.strip() or not restriction.strip():
        return False
    candidate_tokens, candidate_phrase = _candidate_tokens(candidate_location)
    restriction_tokens = re.findall(r"[a-z0-9]+", _normalize(restriction))
    if not restriction_tokens:
        return False
    if len(restriction_tokens) == 1 and len(restriction_tokens[0]) <= 2:
        return restriction_tokens[0] in candidate_tokens
    requirement = " ".join(restriction_tokens)
    return f" {requirement} " in f" {candidate_phrase} "


def parse_country_field(value: object) -> list[str]:
    """Split a structured country field into its location tokens."""
    if not isinstance(value, str):
        return []
    tokens: list[str] = []
    for part in re.split(r"[|/;]", value):
        token = part.strip()
        if not token:
            continue
        normalized = _normalize(token)
        if normalized in _UNRESTRICTED_REGIONS:
            continue
        if canonical_country(token) is not None or normalized in _REGIONS:
            tokens.append(token)
            continue
        # Preserve an unrecognized non-empty value so eligibility can ask for
        # review rather than silently dropping a restriction.
        tokens.append(token)
    return tokens


def work_mode_from_value(value: object) -> WorkMode | None:
    """Map provider workplace/work-mode labels to WorkMode."""
    if not isinstance(value, str):
        return None
    normalized = " ".join(value.strip().lower().replace("_", " ").split())
    if not normalized:
        return None
    if normalized in {"remote", "fully remote", "telecommute", "work from home"}:
        return WorkMode.REMOTE
    if normalized in {"hybrid", "hybrid remote", "flexible"}:
        return WorkMode.HYBRID
    if normalized in {"onsite", "on site", "on-site", "office", "in office"}:
        return WorkMode.ONSITE
    if "remote" in normalized and "hybrid" not in normalized:
        return WorkMode.REMOTE
    if "hybrid" in normalized:
        return WorkMode.HYBRID
    if "on-site" in normalized or "onsite" in normalized or "on site" in normalized:
        return WorkMode.ONSITE
    return None


@dataclass(frozen=True)
class ParsedLocationText:
    work_mode: WorkMode | None = None
    countries: tuple[str, ...] = ()
    timezone_restrictions: tuple[str, ...] = ()


def _detect_timezones(text: str) -> list[str]:
    found: list[str] = []
    for match in _UTC_OFFSET_RE.finditer(text):
        found.append(match.group(0).upper().replace(" ", ""))
    phrase_match = _TIMEZONE_PHRASE_RE.search(text)
    if phrase_match:
        phrase = " ".join(phrase_match.group(0).split())
        if phrase.lower() not in {item.lower() for item in found}:
            found.append(phrase)
    for token in re.findall(r"[A-Za-z]+", text):
        upper = token.upper()
        if upper in _TIMEZONE_ABBREVIATIONS and upper not in found:
            found.append(upper)
    return found


def _scan_free_text_countries(segment: str) -> list[str]:
    """Find country tokens in one free-text location segment."""
    normalized = _normalize(segment)
    if not normalized:
        return []
    if normalized in {"remote", "hybrid", "on-site", "onsite", "in-office"}:
        return []
    if normalized in _UNRESTRICTED_REGIONS or normalized in _REGIONS:
        return []
    if (
        normalized not in _AMBIGUOUS_FREE_TEXT_CODES
        and normalized not in _AMBIGUOUS_COUNTRY_NAMES
        and canonical_country(normalized) is not None
    ):
        return [segment.strip()]

    countries: list[str] = []
    # Try multi-word country names and plain tokens, but never trust state
    # abbreviations such as "CA" or "IN" in free text.
    for token in re.split(r"\s+", normalized):
        if not token:
            continue
        if token in _AMBIGUOUS_FREE_TEXT_CODES:
            continue
        if token in _AMBIGUOUS_COUNTRY_NAMES:
            continue
        if canonical_country(token) is not None:
            countries.append(token.upper() if len(token) == 2 else token)
            continue
        if token in {"us", "usa", "uk", "uae"}:
            countries.append(token.upper())
    if countries:
        return countries

    # Multi-word country names such as "United States" or "South Korea".
    for alias, canonical in _COUNTRY_LOOKUP.items():
        if " " not in alias or alias in _AMBIGUOUS_COUNTRY_NAMES:
            continue
        if re.search(rf"(?<![a-z]){re.escape(alias)}(?![a-z])", normalized):
            countries.append(canonical)
    return countries


def parse_location_text(text: str | None) -> ParsedLocationText:
    """Parse mode, country, region and timezone hints from a location string."""
    if not text or not text.strip():
        return ParsedLocationText()
    lowered = _normalize(text)
    if re.search(r"\bhybrid\b", lowered):
        work_mode: WorkMode | None = WorkMode.HYBRID
    elif re.search(r"\bon[- ]?site\b|\bin[- ]?office\b", lowered):
        work_mode = WorkMode.ONSITE
    elif re.search(r"\bremote\b", lowered):
        work_mode = WorkMode.REMOTE
    else:
        work_mode = None

    countries: list[str] = []
    timezones: list[str] = []

    def add_country(value: str) -> None:
        if value and value.lower() not in {item.lower() for item in countries}:
            countries.append(value)

    def add_timezone(value: str) -> None:
        if value and value.lower() not in {item.lower() for item in timezones}:
            timezones.append(value)

    for match in _detect_restrictions_in_text(text):
        if match[0] == "country":
            add_country(match[1])
        else:
            add_timezone(match[1])

    cleaned = _WORK_MODE_WORDS_RE.sub(" ", text)
    segments = _WORK_MODE_SPLIT_RE.split(cleaned)
    for segment in segments:
        segment = " ".join(segment.split())
        if not segment:
            continue
        normalized = _normalize(segment)
        if normalized in _UNRESTRICTED_REGIONS:
            continue
        if normalized in _REGIONS:
            add_timezone(_REGIONS[normalized])
            continue
        for timezone in _detect_timezones(segment):
            add_timezone(timezone)
        for country in _scan_free_text_countries(segment):
            add_country(country)

    return ParsedLocationText(
        work_mode=work_mode,
        countries=tuple(countries),
        timezone_restrictions=tuple(timezones),
    )


def _detect_restrictions_in_text(text: str) -> list[tuple[str, str]]:
    """Detect region/timezone tokens embedded inside a longer phrase."""
    results: list[tuple[str, str]] = []
    for match in _UTC_OFFSET_RE.finditer(text):
        results.append(("timezone", match.group(0).upper().replace(" ", "")))
    phrase_match = _TIMEZONE_PHRASE_RE.search(text)
    if phrase_match:
        results.append(("timezone", " ".join(phrase_match.group(0).split())))
    for token in re.findall(r"[A-Za-z]+", text):
        upper = token.upper()
        if upper in _TIMEZONE_ABBREVIATIONS:
            results.append(("timezone", upper))
    normalized = _normalize(text)
    for alias, region in _REGIONS.items():
        if " " not in alias:
            continue
        if re.search(rf"(?<![a-z]){re.escape(alias)}(?![a-z])", normalized):
            results.append(("timezone", region))
    return results


_WORK_AUTHORIZATION_RE = re.compile(
    r"(?:"
    r"\bmust\s+be\s+(?:legally\s+)?(?:authorized|authorised|eligible)\s+to\s+work\b|"
    r"\b(?:work|employment)\s+authorization\s+(?:is\s+)?required\b|"
    r"\bauthorization\s+to\s+work\s+(?:is\s+)?required\b|"
    r"\b(?:right|authorization|authorisation)\s+to\s+work\b|"
    r"\b(?:authorized|authorised|eligible)\s+to\s+work\s+in\b|"
    r"\bwork\s+permit\s+(?:is\s+)?required\b|"
    r"\bvalid\s+work\s+permit\b"
    r")",
    re.I,
)
_SPONSORSHIP_UNAVAILABLE_PATTERNS = tuple(
    re.compile(pattern, re.I)
    for pattern in (
        r"\bno\s+(?:visa\s+|employment\s+)?sponsorship\b",
        r"\b(?:visa\s+|employment\s+)?sponsorship\s+(?:is\s+)?"
        r"(?:not\s+available|unavailable)\b",
        r"\b(?:do\s+not|does\s+not|don't|doesn't|cannot|can't|will\s+not|won't|"
        r"unable\s+to|not\s+able\s+to)\s+(?:(?:provide|offer)\s+)?"
        r"(?:visa\s+|employment\s+)?sponsor(?:ship)?\b",
        r"\bwithout\s+(?:visa\s+)?sponsorship\b",
    )
)
_SPONSORSHIP_AVAILABLE_PATTERNS = tuple(
    re.compile(pattern, re.I)
    for pattern in (
        r"\b(?:visa\s+)?sponsorship\s+(?:is\s+)?(?:available|provided|offered)\b",
        r"\b(?:we\s+)?(?:do\s+)?sponsor\s+(?:visas?|work\s+authorization)\b",
        r"\bwill\s+sponsor\b",
    )
)
_LOCATION_PHRASE_RE = re.compile(
    r"\b(?:must|need\s+to|required\s+to|have\s+to)\s+(?:be\s+)?"
    r"(?:located|reside|live|based)\s+in\s+([^.;\n]{1,100})",
    re.I,
)
_OPEN_TO_PHRASE_RE = re.compile(
    r"\b(?:only\s+open\s+to|open\s+only\s+to|restricted\s+to)\s+"
    r"(?:applicants|candidates|residents)?\s*(?:in|from|located\s+in)?\s*"
    r"([^.;\n]{1,80})",
    re.I,
)


@dataclass(frozen=True)
class TextRestrictions:
    work_authorization_required: bool | None = None
    sponsorship_available: bool | None = None
    eligible_countries: tuple[str, ...] = ()
    timezone_restrictions: tuple[str, ...] = ()


def parse_description_restrictions(text: str | None) -> TextRestrictions:
    """Extract explicit restriction statements from a description.

    This only reacts to direct phrasing such as "must be located in Canada"
    or "no visa sponsorship"; it does not infer restrictions from generic
    travel or mentoring copy.
    """
    if not text:
        return TextRestrictions()
    normalized = text.replace("\u00a0", " ")

    work_authorization: bool | None = None
    if _WORK_AUTHORIZATION_RE.search(normalized):
        work_authorization = True

    sponsorship: bool | None = None
    if any(pattern.search(normalized) for pattern in _SPONSORSHIP_UNAVAILABLE_PATTERNS):
        sponsorship = False
    elif any(pattern.search(normalized) for pattern in _SPONSORSHIP_AVAILABLE_PATTERNS):
        sponsorship = True

    countries: list[str] = []
    timezones: list[str] = []

    def add_country(value: str) -> None:
        if value and value.lower() not in {item.lower() for item in countries}:
            countries.append(value)

    def add_timezone(value: str) -> None:
        if value and value.lower() not in {item.lower() for item in timezones}:
            timezones.append(value)

    phrases: list[str] = []
    for pattern in (_LOCATION_PHRASE_RE, _OPEN_TO_PHRASE_RE):
        phrases.extend(match.group(1) for match in pattern.finditer(normalized))
    for phrase in phrases:
        phrase = " ".join(phrase.strip(" ,:;").split())
        if not phrase:
            continue
        parsed = parse_location_text(phrase)
        for country in parsed.countries:
            add_country(country)
        for timezone in parsed.timezone_restrictions:
            add_timezone(timezone)

    return TextRestrictions(
        work_authorization_required=work_authorization,
        sponsorship_available=sponsorship,
        eligible_countries=tuple(countries),
        timezone_restrictions=tuple(timezones),
    )


def parse_boolean_flag(value: object) -> bool | None:
    """Parse yes/no/true/false values from provider metadata fields."""
    if isinstance(value, bool):
        return value
    if not isinstance(value, str):
        return None
    normalized = _normalize(value)
    if normalized in {"yes", "true", "required", "available", "offered"}:
        return True
    if normalized in {"no", "false", "not required", "not available", "none"}:
        return False
    return None


def restriction_flags_from_fields(
    fields: list[tuple[str, object]],
) -> tuple[bool | None, bool | None]:
    """Read work-authorization and sponsorship flags from named custom fields."""
    work_authorization: bool | None = None
    sponsorship: bool | None = None
    for name, raw_value in fields:
        label = _normalize(name)
        flag = parse_boolean_flag(raw_value)
        if flag is None:
            continue
        if "sponsor" in label or "visa" in label:
            sponsorship = flag
        elif "authorization" in label or "authorisation" in label:
            work_authorization = flag
        elif "right to work" in label or "work permit" in label:
            work_authorization = flag
    return work_authorization, sponsorship
