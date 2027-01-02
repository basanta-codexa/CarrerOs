from pathlib import Path

from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, text

from app.database.models import Base
from app.database.session import create_db_engine, init_db

_BACKEND_DIR = Path(__file__).resolve().parents[1]


def _head_revision() -> str:
    script = ScriptDirectory.from_config(Config(str(_BACKEND_DIR / "alembic.ini")))
    head = script.get_current_head()
    assert head is not None
    return head


def _current_revision(engine) -> str | None:
    with engine.connect() as connection:
        return MigrationContext.configure(connection).get_current_revision()


def test_fresh_database_is_created_at_head_revision(tmp_path) -> None:
    engine = create_db_engine(f"sqlite+pysqlite:///{tmp_path / 'fresh.db'}")

    init_db(engine)

    tables = set(inspect(engine).get_table_names())
    assert {
        "candidate_profiles",
        "resumes",
        "jobs",
        "job_sources",
        "applications",
        "search_runs",
    } <= tables
    assert "alembic_version" in tables
    search_run_columns = {
        column["name"] for column in inspect(engine).get_columns("search_runs")
    }
    assert {"attempts", "next_attempt_at"} <= search_run_columns
    application_columns = {
        column["name"] for column in inspect(engine).get_columns("applications")
    }
    assert {
        "eligibility_override_acknowledged",
        "eligibility_override_reason",
        "eligibility_override_at",
    } <= application_columns
    job_columns = {column["name"] for column in inspect(engine).get_columns("jobs")}
    assert {
        "eligible_countries",
        "work_authorization_required",
        "sponsorship_available",
        "timezone_restrictions",
    } <= job_columns
    assert _current_revision(engine) == _head_revision()


def test_init_db_is_idempotent_and_keeps_data(tmp_path) -> None:
    engine = create_db_engine(f"sqlite+pysqlite:///{tmp_path / 'twice.db'}")
    init_db(engine)
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO job_sources (name, source_type, configuration, enabled, "
                "created_at, updated_at) VALUES ('fixture', 'fixture', '{}', 1, "
                "'2026-01-01 00:00:00', '2026-01-01 00:00:00')"
            )
        )

    init_db(engine)

    with engine.connect() as connection:
        count = connection.execute(text("SELECT COUNT(*) FROM job_sources")).scalar()
    assert count == 1
    assert _current_revision(engine) == _head_revision()


def test_legacy_create_all_database_is_stamped_and_upgraded(tmp_path) -> None:
    engine = create_engine(f"sqlite+pysqlite:///{tmp_path / 'legacy.db'}")
    Base.metadata.create_all(engine)
    with engine.begin() as connection:
        # The old schema predates later migrations; create_all on the current
        # models includes them, so strip them to mimic a real legacy DB.
        connection.execute(text("DROP INDEX ix_jobs_canonical_url"))
        connection.execute(text("DROP TABLE search_runs"))
        for column in (
            "eligibility_override_at",
            "eligibility_override_reason",
            "eligibility_override_acknowledged",
        ):
            connection.execute(text(f"ALTER TABLE applications DROP COLUMN {column}"))
        for column in (
            "eligible_countries",
            "work_authorization_required",
            "sponsorship_available",
            "timezone_restrictions",
        ):
            connection.execute(text(f"ALTER TABLE jobs DROP COLUMN {column}"))
        connection.execute(
            text(
                "INSERT INTO resumes (file_key, file_hash, file_type, is_original, "
                "created_at) VALUES ('k.pdf', 'hash', 'pdf', 1, '2026-01-01 00:00:00')"
            )
        )

    assert _current_revision(engine) is None

    init_db(engine)

    assert _current_revision(engine) == _head_revision()
    indexes = {index["name"] for index in inspect(engine).get_indexes("jobs")}
    assert "ix_jobs_canonical_url" in indexes
    with engine.connect() as connection:
        count = connection.execute(text("SELECT COUNT(*) FROM resumes")).scalar()
    assert count == 1
