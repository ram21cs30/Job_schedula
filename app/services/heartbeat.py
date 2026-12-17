"""The worker writes a small 'I am alive' note every minute, so the dashboard can show whether it runs."""

from datetime import datetime

from sqlalchemy.orm import Session

from app.database.models import SystemSetting
from app.utils.timeutil import as_utc, now_utc

KEY = "worker_heartbeat"
ALIVE_WITHIN_SECONDS = 180


def beat(session: Session, now: datetime | None = None) -> None:
    stamp = as_utc(now or now_utc()).isoformat()
    row = session.get(SystemSetting, KEY)
    if row is None:
        session.add(SystemSetting(key=KEY, value={"at": stamp}))
    else:
        row.value = {"at": stamp}
    session.flush()


def seconds_since_beat(session: Session, now: datetime | None = None) -> float | None:
    row = session.get(SystemSetting, KEY)
    if row is None:
        return None
    try:
        last = datetime.fromisoformat(row.value["at"])
    except (KeyError, ValueError, TypeError):
        return None
    return (as_utc(now or now_utc()) - as_utc(last)).total_seconds()


def worker_running(session: Session, now: datetime | None = None) -> bool:
    age = seconds_since_beat(session, now)
    return age is not None and age <= ALIVE_WITHIN_SECONDS
