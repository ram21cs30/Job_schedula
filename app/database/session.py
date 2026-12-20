"""Database connection and sessions."""

from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path

from sqlalchemy import Engine, create_engine, event, inspect, text
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import get_settings
from app.database.models import Base


def _enable_sqlite_foreign_keys(dbapi_connection, _record) -> None:
    """SQLite ignores foreign keys unless this is switched on for each connection."""
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


def make_engine(url: str) -> Engine:
    # Force the psycopg2 driver explicitly: a bare "postgresql://" can resolve to
    # whichever Postgres dialect SQLAlchemy picks by default, and psycopg2-binary
    # is the only Postgres driver this project installs.
    if url.startswith("postgres://"):
        url = "postgresql+psycopg2://" + url.removeprefix("postgres://")
    elif url.startswith("postgresql://"):
        url = "postgresql+psycopg2://" + url.removeprefix("postgresql://")

    in_memory = url == "sqlite://" or ":memory:" in url
    if url.startswith("sqlite:///") and not in_memory:
        Path(url.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
    if in_memory:
        # One shared connection, so the temporary database survives between sessions.
        engine = create_engine(
            url, poolclass=StaticPool, connect_args={"check_same_thread": False}
        )
    else:
        # Small pool: this app runs single-concurrency (API + one worker process), and the
        # default pool (5 + 10 overflow) just holds idle Postgres connections for no benefit
        # on a 512MB host. pool_recycle avoids reusing a connection Neon's free tier closed.
        engine = create_engine(url, pool_size=2, max_overflow=3, pool_recycle=300)
    if url.startswith("sqlite"):
        event.listen(engine, "connect", _enable_sqlite_foreign_keys)
    return engine


@lru_cache
def get_engine() -> Engine:
    return make_engine(get_settings().database_url)


# Columns added to, or dropped from, an existing table after its first release. create_all()
# only adds whole new tables, so a table that already exists in production needs this instead.
_NEW_COLUMNS: dict[str, list[tuple[str, str]]] = {
    "media_library_images": [("content_type", "VARCHAR(100)"), ("data", "BLOB")],
}
_DROPPED_COLUMNS: dict[str, list[str]] = {
    "media_library_images": ["path"],  # used to be a local file path; now a NOT NULL leftover
}


def _ensure_new_columns(engine: Engine) -> None:
    inspector = inspect(engine)
    is_sqlite = engine.dialect.name == "sqlite"
    for table, columns in _NEW_COLUMNS.items():
        if table not in inspector.get_table_names():
            continue
        existing = {c["name"] for c in inspector.get_columns(table)}
        for name, ddl_type in columns:
            if name in existing:
                continue
            sql_type = "BYTEA" if ddl_type == "BLOB" and not is_sqlite else ddl_type
            with engine.begin() as conn:
                conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {sql_type}"))
        existing = {c["name"] for c in inspector.get_columns(table)}
        for name in _DROPPED_COLUMNS.get(table, []):
            if name in existing:
                with engine.begin() as conn:
                    conn.execute(text(f"ALTER TABLE {table} DROP COLUMN {name}"))


def _ensure_partial_queue_index(engine: Engine) -> None:
    """Postgres needs its own copy of the active-post unique index (see models.py): a table
    that already existed before postgresql_where was added still has the old, non-partial
    version, which wrongly blocks scheduling a post again once it has any cancelled or failed
    entry. Replacing it is always safe: the partial index allows a superset of what the old,
    stricter one did."""
    if engine.dialect.name != "postgresql":
        return
    with engine.begin() as conn:
        conn.execute(text("DROP INDEX IF EXISTS uq_queue_active_post"))
        conn.execute(text(
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_queue_active_post ON scheduled_posts (post_id) "
            "WHERE status IN ('scheduled','publishing')"
        ))


def init_db(engine: Engine | None = None) -> None:
    """Create any missing tables and columns. Safe to run many times. Never drops data."""
    engine = engine or get_engine()
    Base.metadata.create_all(engine)
    _ensure_new_columns(engine)
    _ensure_partial_queue_index(engine)


@contextmanager
def get_session(engine: Engine | None = None) -> Iterator[Session]:
    """Commit on success, roll back on any error."""
    session = sessionmaker(bind=engine or get_engine(), expire_on_commit=False)()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
