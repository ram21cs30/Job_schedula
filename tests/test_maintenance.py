import sqlite3
from datetime import UTC, datetime, timedelta

import pytest

from app.database import repository as repo
from app.database.models import ExecutionLog
from app.database.session import get_session, init_db, make_engine
from app.services import maintenance
from tests.test_posts import data

NOW = datetime(2026, 11, 30, 5, 0, tzinfo=UTC)


@pytest.fixture
def file_engine(tmp_path):
    engine = make_engine(f"sqlite:///{(tmp_path / 'live.db').as_posix()}")
    init_db(engine)
    with get_session(engine) as s:
        repo.add_job(s, data(), repo.get_or_create_source(s, "Manual", "manual"))
    return engine


def test_backup_is_a_complete_readable_copy(file_engine, tmp_path):
    target = maintenance.backup_database(file_engine, tmp_path / "bk", now=NOW)
    assert target.name == "app_20261130_050000.db"
    copy = sqlite3.connect(target)
    assert copy.execute("select count(*) from jobs").fetchone()[0] == 1
    assert copy.execute("pragma integrity_check").fetchone()[0] == "ok"
    copy.close()


def test_old_backups_are_pruned(file_engine, tmp_path):
    for i in range(5):
        maintenance.backup_database(file_engine, tmp_path / "bk", keep=3, now=NOW + timedelta(minutes=i))
    names = sorted(p.name for p in (tmp_path / "bk").glob("app_*.db"))
    assert len(names) == 3 and names[-1].endswith("050400.db")


def test_backup_refuses_memory_database():
    with pytest.raises(ValueError):
        maintenance.sqlite_path(make_engine("sqlite://"))


def test_integrity_and_vacuum(file_engine):
    assert maintenance.integrity_check(file_engine) == "ok"
    maintenance.vacuum(file_engine)
    assert maintenance.integrity_check(file_engine) == "ok"


def test_prune_logs_keeps_recent_and_everything_else(file_engine):
    with get_session(file_engine) as s:
        repo.add_log(s, "discovery", "success")
        repo.add_log(s, "discovery", "success")
        s.query(ExecutionLog).first().started_at = NOW - timedelta(days=200)
    with get_session(file_engine) as s:
        assert maintenance.prune_logs(s, 90, NOW) == 1
        assert s.query(ExecutionLog).count() == 1
        assert maintenance.stats(file_engine, s)["jobs"] == 1
