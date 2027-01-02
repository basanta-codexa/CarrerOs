from app.domain.jobs import WorkMode
from app.domain.location_metadata import (
    canonical_country,
    is_known_country,
    location_matches_country,
    location_matches_restriction,
    parse_boolean_flag,
    parse_country_field,
    parse_description_restrictions,
    parse_location_text,
    restriction_flags_from_fields,
    work_mode_from_value,
)


def test_canonical_country_handles_codes_names_and_aliases() -> None:
    assert canonical_country("IN") == "India"
    assert canonical_country("in") == "India"
    assert canonical_country("India") == "India"
    assert canonical_country("GB") == "United Kingdom"
    assert canonical_country("uk") == "United Kingdom"
    assert canonical_country("USA") == "United States"
    assert canonical_country("Czech Republic") == "Czechia"
    assert canonical_country("Germany") == "Germany"
    assert canonical_country("not a country") is None
    assert canonical_country(None) is None
    assert canonical_country("  ") is None


def test_is_known_country_distinguishes_country_names_from_regions() -> None:
    assert is_known_country("DE")
    assert is_known_country("United States")
    assert not is_known_country("EMEA")
    assert not is_known_country("Remote")
    assert not is_known_country("")


def test_location_matches_country_uses_aliases_and_word_boundaries() -> None:
    assert location_matches_country("Bengaluru, India", "IN")
    assert location_matches_country("Bengaluru, India", "India")
    assert location_matches_country("San Francisco, US", "United States")
    assert location_matches_country("London, UK", "GB")
    assert location_matches_country("United States", "US")
    assert not location_matches_country("India", "United States")
    assert not location_matches_country("Indiana", "India")
    assert not location_matches_country("", "India")


def test_location_matches_restriction_handles_country_and_place_tokens() -> None:
    assert location_matches_restriction("Berlin, Germany", "DE")
    assert location_matches_restriction("Berlin, Germany", "Germany")
    assert location_matches_restriction("New York, NY", "New York")
    assert not location_matches_restriction("Mumbai, India", "EMEA")
    assert not location_matches_restriction("Mumbai, India", "US")


def test_parse_country_field_preserves_unknown_values_and_skips_global() -> None:
    assert parse_country_field("Global") == []
    assert parse_country_field("US | EU") == ["US", "EU"]
    assert parse_country_field("Germany") == ["Germany"]
    assert parse_country_field("Somewhere Unrecognized") == ["Somewhere Unrecognized"]
    assert parse_country_field("") == []
    assert parse_country_field(None) == []


def test_work_mode_from_value_understands_provider_labels() -> None:
    assert work_mode_from_value("remote") == WorkMode.REMOTE
    assert work_mode_from_value("Remote") == WorkMode.REMOTE
    assert work_mode_from_value("Hybrid") == WorkMode.HYBRID
    assert work_mode_from_value("OnSite") == WorkMode.ONSITE
    assert work_mode_from_value("on-site") == WorkMode.ONSITE
    assert work_mode_from_value("flexible") == WorkMode.HYBRID
    assert work_mode_from_value("") is None
    assert work_mode_from_value(None) is None
    assert work_mode_from_value("something else") is None


def test_parse_location_text_extracts_mode_and_countries() -> None:
    parsed = parse_location_text("Remote - Germany")
    assert parsed.work_mode == WorkMode.REMOTE
    assert parsed.countries == ("Germany",)
    assert parsed.timezone_restrictions == ()

    parsed = parse_location_text("Hybrid - London")
    assert parsed.work_mode == WorkMode.HYBRID
    assert parsed.countries == ()

    parsed = parse_location_text("Remote, United Kingdom")
    assert parsed.countries == ("United Kingdom",)

    parsed = parse_location_text("Remote, South Africa")
    assert parsed.countries == ("South Africa",)
    assert parsed.timezone_restrictions == ()

    parsed = parse_location_text("Remote (US)")
    assert parsed.countries == ("US",)

    parsed = parse_location_text("Remote, Global")
    assert parsed.countries == ()
    assert parsed.timezone_restrictions == ()

    parsed = parse_location_text("San Francisco, CA")
    assert parsed.countries == ()
    assert parsed.work_mode is None


def test_parse_location_text_keeps_regions_as_restrictions_for_review() -> None:
    parsed = parse_location_text("Remote, AMER")
    assert parsed.work_mode == WorkMode.REMOTE
    assert parsed.countries == ()
    assert parsed.timezone_restrictions == ("AMER",)

    parsed = parse_location_text("Remote, Europe")
    assert parsed.timezone_restrictions == ("Europe",)

    parsed = parse_location_text("US | EU")
    assert parsed.countries == ("US",)
    assert parsed.timezone_restrictions == ("EU",)


def test_parse_description_restrictions_extracts_explicit_statements() -> None:
    parsed = parse_description_restrictions(
        "Must be located in Canada. This is a remote role."
    )
    assert parsed.eligible_countries == ("Canada",)
    assert parsed.timezone_restrictions == ()

    parsed = parse_description_restrictions(
        "Must be located in East or Central timezones in the US."
    )
    assert parsed.eligible_countries == ("US",)
    assert parsed.timezone_restrictions == ("East or Central timezones",)

    parsed = parse_description_restrictions(
        "Candidates must have current right to work in Singapore."
    )
    assert parsed.work_authorization_required is True

    parsed = parse_description_restrictions(
        "We do not offer visa sponsorship for this role."
    )
    assert parsed.sponsorship_available is False


def test_parse_description_restrictions_ignores_generic_copy() -> None:
    for text in (
        "We run mentorship and sponsorship programs for women in tech.",
        "You will advise executive sponsors and manage budgets.",
        "Travel including visas and documentation.",
        "Work across time zones with a distributed team.",
    ):
        parsed = parse_description_restrictions(text)
        assert parsed.work_authorization_required is None
        assert parsed.sponsorship_available is None
        assert parsed.eligible_countries == ()
        assert parsed.timezone_restrictions == ()


def test_parse_boolean_flag_and_field_restrictions() -> None:
    assert parse_boolean_flag(True) is True
    assert parse_boolean_flag(False) is False
    assert parse_boolean_flag("Yes") is True
    assert parse_boolean_flag("No") is False
    assert parse_boolean_flag("Not Required") is False
    assert parse_boolean_flag("maybe") is None
    assert parse_boolean_flag(None) is None

    work_auth, sponsorship = restriction_flags_from_fields(
        [
            ("Visa Sponsorship", "No"),
            ("Work Authorization Required", "Yes"),
            ("Location Type", "Hybrid"),
        ]
    )
    assert work_auth is True
    assert sponsorship is False
