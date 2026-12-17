"""Database upkeep: backup, integrity check, vacuum, and old-log cleanup."""

import logging
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy import Engine, delete, func, select, text
from sqlalchemy.orm import Session

from app.database.models import ExecutionLog, GeneratedPost, Job, PublishedPost, ScheduledPost
from app.utils.timeutil import now_utc

logger = logging.getLogger(__name__)

BACKUP_DIR = Path("data/backups")


def sqlite_path(engine: Engine) -> Path:
    if engine.dialect.name != "sqlite" or not engine.url.database or engine.url.database == ":memory:":
        raise ValueError("Backups work for a SQLite database file only.")
    return Path(engine.url.database)


def backup_database(engine: Engine, dest_dir: Path = BACKUP_DIR, keep: int = 14, now: datetime | None = None) -> Path:
    """Copy the live database safely (SQLite's own backup, fine while the app is running)."""
    source_path = sqlite_path(engine)
    dest_dir.mkdir(parents=True, exist_ok=True)
    stamp = (now or now_utc()).strftime("%Y%m%d_%H%M%S")
    target = dest_dir / f"app_{stamp}.db"

    source = sqlite3.connect(f"file:{source_path.as_posix()}?mode=ro", uri=True)
    destination = sqlite3.connect(target)
    try:
        source.backup(destination)
    finally:
        destination.close()
        source.close()

    backups = sorted(dest_dir.glob("app_*.db"))
    for old in backups[: max(len(backups) - keep, 0)]:
        old.unlink()
    logger.info("Backup saved to %s", target)
    return target


def integrity_check(engine: Engine) -> str:
    with engine.connect() as conn:
        return str(conn.execute(text("PRAGMA integrity_check")).scalar())


def vacuum(engine: Engine) -> None:
    """Shrink the file after big deletions. Run when nothing else is writing."""
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        conn.execute(text("VACUUM"))


def prune_logs(session: Session, older_than_days: int = 90, now: datetime | None = None) -> int:
    """Delete execution logs older than the limit. Jobs, posts and history are never touched."""
    cutoff = (now or now_utc()) - timedelta(days=older_than_days)
    result = session.execute(delete(ExecutionLog).where(ExecutionLog.started_at < cutoff))
    return result.rowcount or 0


def stats(engine: Engine, session: Session) -> dict:
    size = None
    try:
        size = sqlite_path(engine).stat().st_size
    except (ValueError, OSError):
        pass
    counts = {
        name: session.scalar(select(func.count()).select_from(model))
        for name, model in [
            ("jobs", Job), ("posts", GeneratedPost), ("queue", ScheduledPost),
            ("published", PublishedPost), ("logs", ExecutionLog),
        ]
    }
    return {"size_bytes": size, **counts}
