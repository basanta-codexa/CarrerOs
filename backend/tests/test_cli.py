import json

import pytest

from app.cli import main
from app.config import Settings
from app.database.repositories.candidate_profiles import CandidateProfileRepository
from app.database.repositories.job_sources import JobSourceRepository
from app.database.session import (
    create_db_engine,
    create_session_factory,
    init_db,
    session_scope,
)
from app.domain.candidate import CandidateProfile, Skill, VerificationStatus
from app.domain.jobs import JobListing
from app.integrations.job_sources.catalog import STARTUP_CATALOG
from app.integrations.job_sources.fixture import FixtureJobSource
from app.integrations.llm.groq import GroqError
from app.services.source_verification import SourceVerificationResult

CONFIRMED = VerificationStatus.CANDIDATE_CONFIRMED


@pytest.fixture
def factory():
    engine = create_db_engine("sqlite+pysqlite:///:memory:")
    init_db(engine)
    return create_session_factory(engine)


@pytest.fixture
def fake_probe(monkeypatch):
    calls: list[str] = []

    def _verify(*, name, source_type, configuration, builder=None):
        calls.append(name)
        return SourceVerificationResult(
            ok=True,
            source_name=name,
            fetched_count=1,
            sample_title="AI Engineer",
        )

    monkeypatch.setattr("app.services.source_seeding.verify_source", _verify)
    return calls


def _settings(**overrides) -> Settings:
    kwargs: dict = {
        "_env_file": None,
        "database_url": "sqlite+pysqlite:///:memory:",
    }
    kwargs.update(overrides)
    return Settings(**kwargs)


def _add_profile(factory) -> None:
    with session_scope(factory) as session:
        CandidateProfileRepository(session).save(
            CandidateProfile(
                full_name="Demo Candidate",
                experience_level="fresher",
                summary="Entry-level AI engineer focused on NLP.",
                skills=[
                    Skill(canonical_name="Python", verification_status=CONFIRMED),
                    Skill(canonical_name="PyTorch", verification_status=CONFIRMED),
                ],
            )
        )


def _install_fake_sources(monkeypatch, *, title: str = "AI Engineer") -> None:
    def _build(record):
        company = (record.configuration or {}).get("company_name") or record.name
        slug = record.name.replace(":", "-")
        return FixtureJobSource(
            [
                JobListing(
                    source=record.name,
                    external_id="1",
                    company=company,
                    title=title,
                    canonical_url=f"https://example.com/{slug}/1",
                )
            ],
            name=record.name,
        )

    monkeypatch.setattr("app.services.smart_search.build_source", _build)


def test_smart_search_prints_summary_and_stores_jobs(
    factory, fake_probe, monkeypatch, capsys
) -> None:
    _add_profile(factory)
    _install_fake_sources(monkeypatch)

    code = main(
        ["smart-search", "--title", "AI Engineer", "--segment", "startup"],
        settings=_settings(),
        session_factory=factory,
    )

    assert code == 0
    out = capsys.readouterr().out
    assert "query_source=fallback" in out
    assert f"seeds: registered={len(STARTUP_CATALOG)}" in out
    assert f"discovery: fetched={len(STARTUP_CATALOG)}" in out
    assert f"new={len(STARTUP_CATALOG)}" in out
    assert "startup:" in out
    with session_scope(factory) as session:
        stored = JobSourceRepository(session).list()
        assert len(stored) == len(STARTUP_CATALOG)


def test_missing_profile_returns_exit_code_2(factory, fake_probe, capsys) -> None:
    code = main(
        ["smart-search"],
        settings=_settings(),
        session_factory=factory,
    )

    assert code == 2
    assert "no candidate profile" in capsys.readouterr().err
    assert fake_probe == []


def test_unknown_segment_rejected_by_parser(factory) -> None:
    with pytest.raises(SystemExit) as exc_info:
        main(
            ["smart-search", "--segment", "bogus"],
            settings=_settings(),
            session_factory=factory,
        )

    assert exc_info.value.code == 2


def test_json_output_is_pure_and_complete(
    factory, fake_probe, monkeypatch, capsys
) -> None:
    _add_profile(factory)
    _install_fake_sources(monkeypatch)

    code = main(
        ["smart-search", "--title", "AI Engineer", "--segment", "startup", "--json"],
        settings=_settings(),
        session_factory=factory,
    )

    assert code == 0
    body = json.loads(capsys.readouterr().out)
    assert body["query_source"] == "fallback"
    assert body["titles"][0] == "AI Engineer"
    assert body["segments"] == ["startup"]
    assert body["seed_registered"] == len(STARTUP_CATALOG)
    assert body["new"] == len(STARTUP_CATALOG)
    assert all(row["segment"] == "startup" for row in body["per_source"])


def test_no_seed_searches_existing_sources_only(
    factory, fake_probe, monkeypatch, capsys
) -> None:
    _add_profile(factory)
    _install_fake_sources(monkeypatch)
    with session_scope(factory) as session:
        JobSourceRepository(session).add(
            name="ashby:onlyone",
            source_type="ashby",
            configuration={
                "board_name": "onlyone",
                "company_name": "Only One",
                "segment": "startup",
            },
        )

    code = main(
        [
            "smart-search",
            "--title",
            "AI Engineer",
            "--segment",
            "startup",
            "--no-seed",
        ],
        settings=_settings(),
        session_factory=factory,
    )

    assert code == 0
    assert fake_probe == []
    out = capsys.readouterr().out
    assert "seeds: registered=0" in out
    assert "new=1" in out


def test_groq_failure_without_titles_returns_exit_code_3(
    factory, fake_probe, monkeypatch, capsys
) -> None:
    _add_profile(factory)

    def fake_complete_json(self, *, system, user, **kwargs):
        raise GroqError("HTTP 429")

    monkeypatch.setattr(
        "app.integrations.llm.groq.GroqClient.complete_json", fake_complete_json
    )

    code = main(
        ["smart-search"],
        settings=_settings(groq_api_key="gsk_test_only"),
        session_factory=factory,
    )

    assert code == 3
    assert "Groq query planning failed" in capsys.readouterr().err
    assert fake_probe == []


def test_invalid_limit_rejected(factory) -> None:
    with pytest.raises(SystemExit) as exc_info:
        main(
            ["smart-search", "--limit", "0"],
            settings=_settings(),
            session_factory=factory,
        )

    assert exc_info.value.code == 2
