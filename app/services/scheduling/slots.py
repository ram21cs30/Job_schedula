"""Find the next time a post may go out, following your schedule rules."""

from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models import PublishedPost, ScheduledPost
from app.services.scheduling.settings import ScheduleSettings
from app.utils.timeutil import as_utc, now_utc, to_local

MIN_LEAD = timedelta(minutes=1)  # a slot must be at least this far in the future


def taken_times(session: Session, platform: str) -> list[datetime]:
    """Times that already count: waiting in the queue, or really published."""
    queued = session.scalars(
        select(ScheduledPost.scheduled_for).where(
            ScheduledPost.platform == platform,
            ScheduledPost.status.in_(("scheduled", "publishing")),
        )
    )
    published = session.scalars(
        select(PublishedPost.published_at).where(PublishedPost.platform == platform)
    )
    return [as_utc(t) for t in [*queued, *published]]


def problems_for(
    when: datetime,
    taken: list[datetime],
    settings: ScheduleSettings,
    *,
    ignore_id_time: datetime | None = None,
) -> list[str]:
    """Why this time breaks the rules. Empty list means it is fine."""
    when = as_utc(when)
    taken = [t for t in taken if ignore_id_time is None or t != as_utc(ignore_id_time)]
    local_day = to_local(when, settings.timezone).date()
    found = []
    same_day = [t for t in taken if to_local(t, settings.timezone).date() == local_day]
    if len(same_day) >= settings.max_posts_per_day:
        found.append(f"Already {len(same_day)} post(s) on {local_day:%d %b}. The daily limit is {settings.max_posts_per_day}.")
    gap = timedelta(minutes=settings.min_interval_minutes)
    if any(abs(t - when) < gap for t in taken):
        found.append(f"Too close to another post. The minimum gap is {settings.min_interval_minutes} minutes.")
    return found


def next_free_slot(
    session: Session,
    settings: ScheduleSettings,
    platform: str = "linkedin",
    *,
    now: datetime | None = None,
    horizon_days: int = 60,
) -> datetime:
    """The earliest allowed slot (UTC). Raises LookupError if nothing is free in the horizon."""
    now = as_utc(now or now_utc())
    zone = ZoneInfo(settings.timezone)
    taken = taken_times(session, platform)
    first_day = now.astimezone(zone).date()

    for offset in range(horizon_days):
        day = first_day + timedelta(days=offset)
        if day.weekday() not in settings.days:
            continue
        for slot in settings.slots:
            hour, minute = map(int, slot.split(":"))
            candidate = datetime.combine(day, time(hour, minute), tzinfo=zone).astimezone(now.tzinfo)
            if candidate < now + MIN_LEAD:
                continue
            if not problems_for(candidate, taken, settings):
                return candidate
    raise LookupError(f"No free slot in the next {horizon_days} days. Check your schedule settings.")
