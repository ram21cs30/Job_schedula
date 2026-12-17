"""Duplicate detection.

Outcomes for a collected job:
  unchanged  same source id, nothing changed
  update     same source id, content changed (an updated listing)
  duplicate  same apply link, or same company + title + location, seen recently
  new        never seen, or the same job came back after repost_after_days (a repost)

Nothing is deleted. Duplicates are saved with status 'duplicate' so you can review them.
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models import Job, JobSource
from app.models.job import JobData
from app.services.job_processing.normalize import make_fingerprint, normalize_url


@dataclass
class Decision:
    action: str  # new, unchanged, update, duplicate
    existing: Job | None = None
    reason: str = ""


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def has_changed(job: Job, data: JobData) -> bool:
    return (
        job.title != data.title
        or job.location != data.location
        or job.description != data.description
        or job.application_link != data.application_link
        or job.salary != data.salary
        or job.work_mode != data.work_mode
        or list(job.skills or []) != list(data.skills)
    )


def classify(
    session: Session,
    source: JobSource,
    external_id: str | None,
    data: JobData,
    *,
    repost_after_days: int = 45,
    now: datetime | None = None,
) -> Decision:
    now = now or datetime.now(UTC)

    if external_id:
        same = session.scalar(
            select(Job).where(Job.source_id == source.id, Job.external_id == external_id)
        )
        if same is not None:
            return Decision("update" if has_changed(same, data) else "unchanged", same)

    url = normalize_url(data.application_link)
    matches: list[Job] = []
    reason = ""
    if url:
        matches = list(
            session.scalars(select(Job).where(Job.normalized_url == url, Job.status != "duplicate"))
        )
        reason = "same apply link"
    if not matches:
        fingerprint = make_fingerprint(data.company, data.title, data.location)
        matches = list(
            session.scalars(
                select(Job).where(Job.fingerprint == fingerprint, Job.status != "duplicate")
            )
        )
        reason = "same company, title and location"
    if not matches:
        return Decision("new")

    original = min(matches, key=lambda job: _aware(job.collected_at))
    newest = max(_aware(job.collected_at) for job in matches)
    if now - newest > timedelta(days=repost_after_days):
        return Decision("new", original, "repost")
    return Decision("duplicate", original, reason)
