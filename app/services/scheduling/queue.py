"""The publishing queue: schedule, reschedule, cancel."""

import logging
import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database.models import GeneratedPost, ScheduledPost
from app.services.ai_content.posts import PostError
from app.services.scheduling import slots
from app.services.scheduling.settings import ScheduleSettings
from app.utils.timeutil import as_utc, now_utc

logger = logging.getLogger(__name__)


class ScheduleError(PostError):
    """The post cannot be scheduled (not approved, bad time, breaks the rules)."""


def _approved_post(session: Session, post_id: int) -> GeneratedPost:
    post = session.get(GeneratedPost, post_id)
    if post is None:
        raise LookupError(f"Post {post_id} not found")
    if post.approval_status != "approved" or post.status != "approved":
        raise ScheduleError(f"Post {post_id} must be approved first (status '{post.status}').")
    return post


def schedule_post(
    session: Session,
    post_id: int,
    settings: ScheduleSettings,
    *,
    when: datetime | None = None,
    ignore_limits: bool = False,
    now: datetime | None = None,
) -> ScheduledPost:
    """Put an approved post in the queue.

    With no time given, the next free slot is used. With a time, it must be in the future and
    follow the daily limit and minimum gap, unless ignore_limits is set.
    """
    now = as_utc(now or now_utc())
    post = _approved_post(session, post_id)
    if post.platform == "instagram" and not post.image_path:
        raise ScheduleError("Instagram posts need an image. Create an image card for this post first.")

    if when is None:
        when = slots.next_free_slot(session, settings, post.platform, now=now)
    else:
        when = as_utc(when)
        if when < now + slots.MIN_LEAD:
            raise ScheduleError("Pick a time in the future.")
        if not ignore_limits:
            problems = slots.problems_for(when, slots.taken_times(session, post.platform), settings)
            if problems:
                raise ScheduleError(" ".join(problems))

    entry = ScheduledPost(
        post_id=post.id,
        platform=post.platform,
        scheduled_for=when,
        idempotency_key=uuid.uuid4().hex,
    )
    try:
        with session.begin_nested():
            session.add(entry)
            session.flush()
    except IntegrityError as exc:
        raise ScheduleError(f"Post {post_id} is already in the queue.") from exc
    post.status = "scheduled"
    session.flush()
    logger.info("Post id=%s scheduled for %s UTC (queue id=%s)", post.id, when, entry.id)
    return entry


def _active(session: Session, queue_id: int) -> ScheduledPost:
    entry = session.get(ScheduledPost, queue_id)
    if entry is None:
        raise LookupError(f"Queue entry {queue_id} not found")
    if entry.status != "scheduled":
        raise ScheduleError(f"Queue entry {queue_id} is '{entry.status}' and cannot be changed.")
    return entry


def reschedule(
    session: Session,
    queue_id: int,
    when: datetime,
    settings: ScheduleSettings,
    *,
    ignore_limits: bool = False,
    now: datetime | None = None,
) -> ScheduledPost:
    now = as_utc(now or now_utc())
    entry = _active(session, queue_id)
    when = as_utc(when)
    if when < now + slots.MIN_LEAD:
        raise ScheduleError("Pick a time in the future.")
    if not ignore_limits:
        problems = slots.problems_for(
            when, slots.taken_times(session, entry.platform), settings,
            ignore_id_time=entry.scheduled_for,
        )  # fmt: skip
        if problems:
            raise ScheduleError(" ".join(problems))
    entry.scheduled_for = when
    entry.next_attempt_at = None
    session.flush()
    return entry


def cancel_scheduled(session: Session, queue_id: int) -> ScheduledPost:
    """Remove from the queue. The post goes back to 'approved'."""
    entry = _active(session, queue_id)
    entry.status = "cancelled"
    entry.post.status = "approved"
    session.flush()
    return entry


def list_queue(
    session: Session, *, statuses: tuple[str, ...] | None = None, limit: int = 200
) -> list[ScheduledPost]:
    query = select(ScheduledPost).order_by(ScheduledPost.scheduled_for)
    if statuses:
        query = query.where(ScheduledPost.status.in_(statuses))
    return list(session.scalars(query.limit(limit)))
