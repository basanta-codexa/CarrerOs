from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from sqlalchemy import Connection, Engine, create_engine, inspect, make_url
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

_BACKEND_DIR = Path(__file__).resolve().parents[2]
_ALEMBIC_INI = _BACKEND_DIR / "alembic.ini"
_BASELINE_REVISION = "0001"
_APP_TABLES = frozenset(
    {"candidate_profiles", "resumes", "jobs", "job_sources", "applications"}
)

_IN_MEMORY_SQLITE_URLS = {
    "sqlite://",
    "sqlite+pysqlite://",
    "sqlite:///:memory:",
    "sqlite+pysqlite:///:memory:",
}


def create_db_engine(database_url: str) -> Engine:
    if database_url in _IN_MEMORY_SQLITE_URLS:
        return create_engine(
            database_url,
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
    if database_url.startswith("sqlite"):
        database = make_url(database_url).database
        if database and database != ":memory:":
            Path(database).parent.mkdir(parents=True, exist_ok=True)
        return create_engine(database_url, connect_args={"check_same_thread": False})
    return create_engine(database_url)


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, expire_on_commit=False)


def _alembic_config(connection: Connection) -> Config:
    config = Config(str(_ALEMBIC_INI))
    config.attributes["connection"] = connection
    return config


def init_db(engine: Engine) -> None:
    """Bring the database schema up to the latest Alembic revision.

    Databases created by the old ``Base.metadata.create_all`` path have no
    ``alembic_version`` table; they are stamped with the baseline revision
    (whose schema matches) and then upgraded normally.
    """
    with engine.begin() as connection:
        tables = set(inspect(connection).get_table_names())
        current = MigrationContext.configure(connection).get_current_revision()
        config = _alembic_config(connection)
        if current is None and tables & _APP_TABLES:
            command.stamp(config, _BASELINE_REVISION)
        command.upgrade(config, "head")


@contextmanager
def session_scope(factory: sessionmaker[Session]) -> Iterator[Session]:
    """Yield a session, commit on success, roll back on error, always close."""
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
