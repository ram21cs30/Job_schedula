"""Time helpers. The database stores UTC. Show times in your own timezone."""

from datetime import UTC, datetime
from zoneinfo import ZoneInfo


def now_utc() -> datetime:
    return datetime.now(UTC)


def as_utc(value: datetime) -> datetime:
    """SQLite returns datetimes without a timezone. They are always UTC."""
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def to_local(value: datetime, timezone: str) -> datetime:
    return as_utc(value).astimezone(ZoneInfo(timezone))


def fmt_local(value: datetime | None, timezone: str, pattern: str = "%d %b %Y, %I:%M %p") -> str:
    return "" if value is None else to_local(value, timezone).strftime(pattern)
