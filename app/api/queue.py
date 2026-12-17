"""Publishing queue endpoints."""

from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import Engine

from app.api.schemas import JobBrief, UtcDT, job_brief
from app.api.security import auth_guard
from app.database.models import Job, ScheduledPost
from app.database.session import get_engine, get_session
from app.database.settings_store import load_settings
from app.services.publishers.registry import build_publishers
from app.services.scheduling import publishing, queue, slots
from app.services.scheduling.settings import SCHEDULE_KEY, ScheduleSettings
from app.utils.timeutil import as_utc, now_utc

router = APIRouter(prefix="/api/queue", tags=["queue"], dependencies=[Depends(auth_guard)])


class QueueOut(BaseModel):
    id: int
    post_id: int
    platform: str
    scheduled_for: UtcDT
    status: str
    attempts: int
    max_attempts: int
    next_attempt_at: UtcDT | None
    last_error: str | None
    outcome_unknown: bool
    content: str
    post_status: str
    approval_status: str
    image_url: str | None
    jobs: list[JobBrief]
    publisher_ready: bool  # False means the platform is not connected, so this one is published by hand
    due: bool


class ScheduleBody(BaseModel):
    post_id: int
    when: datetime | None = None  # empty means the next free slot
    ignore_limits: bool = False


class RescheduleBody(BaseModel):
    when: datetime
    ignore_limits: bool = False


class RetryBody(BaseModel):
    pass


def _settings(session) -> ScheduleSettings:
    return load_settings(session, SCHEDULE_KEY, ScheduleSettings)


def _out(session, entry: ScheduledPost, ready: dict[str, bool], now: datetime) -> QueueOut:
    post = entry.post
    jobs = [j for j in (session.get(Job, i) for i in post.job_ids) if j]
    return QueueOut(
        id=entry.id, post_id=entry.post_id, platform=entry.platform, scheduled_for=entry.scheduled_for,
        status=entry.status, attempts=entry.attempts, max_attempts=entry.max_attempts,
        next_attempt_at=entry.next_attempt_at, last_error=entry.last_error,
        outcome_unknown=entry.outcome_unknown, content=post.content, post_status=post.status,
        approval_status=post.approval_status,
        image_url=f"/api/posts/{post.id}/image" if post.image_path else None,
        jobs=[job_brief(j) for j in jobs], publisher_ready=ready.get(entry.platform, False),
        due=entry.status == "scheduled" and as_utc(entry.scheduled_for) <= now,
    )  # fmt: skip


def _readiness(engine) -> dict[str, bool]:
    return {name: p.is_configured() for name, p in build_publishers(engine).items()}


@router.get("", response_model=list[QueueOut])
def list_queue(
    status: str | None = Query(default=None, description="comma separated, e.g. scheduled,failed"),
    engine: Engine = Depends(get_engine),
):
    ready, now = _readiness(engine), now_utc()
    statuses = tuple(x.strip() for x in status.split(",") if x.strip()) if status else None
    with get_session(engine) as s:
        return [_out(s, e, ready, now) for e in queue.list_queue(s, statuses=statuses)]


@router.get("/next-slot")
def next_slot(platform: str = "linkedin", engine: Engine = Depends(get_engine)):
    with get_session(engine) as s:
        try:
            return {"when": as_utc(slots.next_free_slot(s, _settings(s), platform))}
        except LookupError:
            return {"when": None}


@router.post("", response_model=QueueOut, status_code=201)
def schedule(body: ScheduleBody, engine: Engine = Depends(get_engine)):
    ready = _readiness(engine)
    with get_session(engine) as s:
        entry = queue.schedule_post(s, body.post_id, _settings(s), when=body.when, ignore_limits=body.ignore_limits)
        return _out(s, entry, ready, now_utc())


@router.patch("/{queue_id}", response_model=QueueOut)
def reschedule(queue_id: int, body: RescheduleBody, engine: Engine = Depends(get_engine)):
    ready = _readiness(engine)
    with get_session(engine) as s:
        entry = queue.reschedule(s, queue_id, body.when, _settings(s), ignore_limits=body.ignore_limits)
        return _out(s, entry, ready, now_utc())


@router.post("/{queue_id}/cancel", response_model=QueueOut)
def cancel(queue_id: int, engine: Engine = Depends(get_engine)):
    ready = _readiness(engine)
    with get_session(engine) as s:
        return _out(s, queue.cancel_scheduled(s, queue_id), ready, now_utc())


class PublishNowOut(BaseModel):
    status: str  # published, retry_scheduled, failed, busy
    message: str
    entry: QueueOut


@router.post("/{queue_id}/publish-now", response_model=PublishNowOut)
def publish_now(queue_id: int, engine: Engine = Depends(get_engine)):
    """Publish one scheduled post right now and report exactly what happened.

    Safe against double posting: the entry is claimed atomically, so the background worker and this
    button can never both publish it."""
    publishers = build_publishers(engine)
    with get_session(engine) as s:
        entry = s.get(ScheduledPost, queue_id)
        if entry is None:
            raise LookupError(f"Queue entry {queue_id} not found")
        if entry.status != "scheduled":
            raise queue.ScheduleError(f"Queue entry {queue_id} is '{entry.status}', only scheduled posts can be published now.")
        publisher = publishers.get(entry.platform)
        if publisher is None or not publisher.is_configured():
            raise queue.ScheduleError(f"{entry.platform} is not connected, so it cannot be published from here. Copy it and publish it by hand.")
        entry.scheduled_for = now_utc() - timedelta(seconds=1)
        entry.next_attempt_at = None
    outcomes = publishing.publish_due(engine, publishers, only={queue_id})
    with get_session(engine) as s:
        entry = s.get(ScheduledPost, queue_id)
        outcome = outcomes[0] if outcomes else None
        return PublishNowOut(
            status=outcome.status if outcome else "busy",
            message=(outcome.message if outcome else "") or ("Another process is publishing this post right now." if not outcome else ""),
            entry=_out(s, entry, {name: p.is_configured() for name, p in publishers.items()}, now_utc()),
        )


@router.post("/{queue_id}/retry", response_model=QueueOut)
def retry(queue_id: int, engine: Engine = Depends(get_engine)):
    """Try a failed entry again. If the earlier outcome was unknown, check your Page first."""
    ready = _readiness(engine)
    with get_session(engine) as s:
        return _out(s, publishing.retry_failed(s, queue_id), ready, now_utc())
