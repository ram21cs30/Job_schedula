"""Publish due posts safely.

Rules that protect you from double posts:
1. A queue entry is claimed with one atomic update (scheduled -> publishing). Only one worker wins.
2. The claim is saved BEFORE the platform is called, and the result is saved after.
3. A failure is retried only when we know the post was not created.
4. If the outcome is unknown (timeout, server error, crash), the entry stops as 'failed' with a
   warning. You check the page, then mark it published or retry it by hand.
5. The database allows only one published row per post and platform.
"""

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database.models import Job, PublishedPost, ScheduledPost
from app.database.session import get_session
from app.services.ai_content.formatters import for_platform
from app.services.ai_content.posts import PostError
from app.services.publishers.base import PublishResult, Publisher
from app.utils.timeutil import as_utc, now_utc

logger = logging.getLogger(__name__)

BACKOFF_MINUTES = (5, 15, 45)
STALE_AFTER = timedelta(minutes=15)  # a 'publishing' entry older than this means the worker died


@dataclass
class Outcome:
    queue_id: int
    status: str  # published, retry_scheduled, failed
    message: str = ""


def _mark_jobs_posted(session: Session, job_ids: list[int]) -> None:
    for job in session.scalars(select(Job).where(Job.id.in_(job_ids))):
        if job.status in ("new", "reviewed"):
            job.status = "posted"


def _claim(session: Session, queue_id: int, now: datetime) -> bool:
    """Atomic: only one caller can move this entry from scheduled to publishing."""
    result = session.execute(
        update(ScheduledPost)
        .where(ScheduledPost.id == queue_id, ScheduledPost.status == "scheduled")
        .values(status="publishing", locked_at=now, attempts=ScheduledPost.attempts + 1)
    )
    session.flush()
    return result.rowcount == 1


def recover_stale(session: Session, now: datetime | None = None) -> int:
    """An entry stuck in 'publishing' means the worker stopped midway. Outcome is unknown."""
    now = as_utc(now or now_utc())
    count = 0
    for entry in session.scalars(select(ScheduledPost).where(ScheduledPost.status == "publishing")):
        if entry.locked_at and as_utc(entry.locked_at) < now - STALE_AFTER:
            entry.status = "failed"
            entry.outcome_unknown = True
            entry.last_error = (
                "The worker stopped while publishing. The post may or may not be live. "
                "Check your page, then mark it published or retry."
            )
            entry.post.status = "failed"
            count += 1
            logger.warning("Queue id=%s was stuck in publishing, marked failed (unknown)", entry.id)
    session.flush()
    return count


def _record_result(session: Session, queue_id: int, result: PublishResult, now: datetime) -> Outcome:
    entry = session.get(ScheduledPost, queue_id)
    post = entry.post

    if result.ok:
        session.add(
            PublishedPost(
                post_id=post.id, queue_id=entry.id, platform=entry.platform, method="api",
                external_id=result.external_id, external_url=result.url,
                published_at=now, result="ok",
            )
        )  # fmt: skip
        entry.status, entry.last_error = "published", None
        post.status = "published"
        _mark_jobs_posted(session, post.job_ids)
        logger.info("Published post id=%s on %s", post.id, entry.platform)
        return Outcome(entry.id, "published")

    entry.last_error = (result.error or "Unknown error")[:1000]
    if result.retryable and not result.outcome_unknown and entry.attempts < entry.max_attempts:
        wait = BACKOFF_MINUTES[min(entry.attempts - 1, len(BACKOFF_MINUTES) - 1)]
        entry.status = "scheduled"
        entry.next_attempt_at = now + timedelta(minutes=wait)
        entry.locked_at = None
        logger.warning("Post id=%s failed, retry in %s min: %s", post.id, wait, entry.last_error)
        return Outcome(entry.id, "retry_scheduled", entry.last_error)

    entry.status = "failed"
    entry.outcome_unknown = result.outcome_unknown
    post.status = "failed"
    logger.error("Post id=%s failed: %s", post.id, entry.last_error)
    return Outcome(entry.id, "failed", entry.last_error)


def publish_due(
    engine,
    publishers: dict[str, Publisher],
    *,
    now: datetime | None = None,
    only: set[int] | None = None,
) -> list[Outcome]:
    """Publish every entry that is due. Platforms without a configured publisher are left alone.

    With `only`, just those queue ids are considered (used by the "Publish now" button)."""
    now = as_utc(now or now_utc())
    ready = {name for name, p in publishers.items() if p.is_configured()}
    outcomes: list[Outcome] = []

    with get_session(engine) as session:
        recover_stale(session, now)
        due_ids = [
            row.id
            for row in session.scalars(
                select(ScheduledPost)
                .where(
                    ScheduledPost.status == "scheduled",
                    ScheduledPost.scheduled_for <= now,
                    ScheduledPost.platform.in_(ready),
                )
                .order_by(ScheduledPost.scheduled_for)
            )
            if (only is None or row.id in only) and (row.next_attempt_at is None or as_utc(row.next_attempt_at) <= now)
        ]

    for queue_id in due_ids:
        with get_session(engine) as session:  # claim is committed before we call the platform
            if not _claim(session, queue_id, now):
                continue  # someone else has it
            entry = session.get(ScheduledPost, queue_id)
            post = entry.post
            platform = entry.platform
            if post.approval_status != "approved":
                entry.status, entry.last_error = "failed", "The post is no longer approved."
                post.status = "failed"
                outcomes.append(Outcome(queue_id, "failed", entry.last_error))
                continue
            closed = session.scalars(
                select(Job.id).where(Job.id.in_(post.job_ids), Job.status.in_(("expired", "rejected", "duplicate")))
            ).all()
            if closed:
                entry.status = "failed"
                entry.last_error = f"A job in this post is no longer open (job ids {list(closed)}). Not published."
                post.status = "cancelled"
                outcomes.append(Outcome(queue_id, "failed", entry.last_error))
                continue
            text = for_platform(post.content, platform)
            image_path, image_alt = post.image_path, post.image_alt

        try:
            result = publishers[platform].publish(text, image_path, image_alt)
        except Exception as exc:  # a publisher bug must never leave the entry half done
            result = PublishResult(
                ok=False, outcome_unknown=True,
                error=f"Unexpected {type(exc).__name__} while publishing. The post may be live.",
            )  # fmt: skip

        with get_session(engine) as session:
            outcomes.append(_record_result(session, queue_id, result, now))
    return outcomes


# ---------- manual actions ----------


def mark_published_manually(
    session: Session, post_id: int, url: str | None = None, platform: str | None = None
) -> PublishedPost:
    """You posted it yourself (copy and paste). Record it so it is never posted again."""
    from app.database.models import GeneratedPost

    post = session.get(GeneratedPost, post_id)
    if post is None:
        raise LookupError(f"Post {post_id} not found")
    if post.status not in ("approved", "scheduled", "failed"):
        raise PostError(f"Post {post_id} is '{post.status}' and cannot be marked as published.")
    platform = platform or post.platform
    record = PublishedPost(
        post_id=post.id, platform=platform, method="manual", external_url=url or None,
        published_at=now_utc(), result="published by hand",
    )  # fmt: skip
    try:
        with session.begin_nested():
            session.add(record)
            session.flush()
    except IntegrityError as exc:
        raise PostError(f"Post {post_id} is already recorded as published on {platform}.") from exc

    for entry in session.scalars(
        select(ScheduledPost).where(
            ScheduledPost.post_id == post.id,
            ScheduledPost.status.in_(("scheduled", "publishing", "failed")),
        )
    ):
        entry.status = "published"
        record.queue_id = entry.id
    post.status = "published"
    _mark_jobs_posted(session, post.job_ids)
    session.flush()
    return record


def retry_failed(session: Session, queue_id: int, now: datetime | None = None) -> ScheduledPost:
    """You decided to try again. If the earlier outcome was unknown, check your page first."""
    now = as_utc(now or now_utc())
    entry = session.get(ScheduledPost, queue_id)
    if entry is None:
        raise LookupError(f"Queue entry {queue_id} not found")
    if entry.status != "failed":
        raise PostError(f"Queue entry {queue_id} is '{entry.status}', only failed entries can be retried.")
    already = session.scalar(
        select(PublishedPost).where(
            PublishedPost.post_id == entry.post_id, PublishedPost.platform == entry.platform
        )
    )
    if already is not None:
        raise PostError("This post is already recorded as published.")
    entry.status = "scheduled"
    entry.attempts = 0
    entry.next_attempt_at = None
    entry.outcome_unknown = False
    entry.scheduled_for = now + timedelta(minutes=1)
    entry.post.status = "scheduled"
    session.flush()
    return entry
