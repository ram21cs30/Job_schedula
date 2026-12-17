"""Shapes of the JSON the API sends. Times are always UTC with an offset, so a browser reads them correctly."""

from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, BeforeValidator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models import GeneratedPost, Job, PublishedPost, ScheduledPost
from app.services.ai_content.formatters import to_whatsapp
from app.services.ai_content.styles import STYLES
from app.services.ai_content.validator import has_errors
from app.utils.timeutil import as_utc


def _utc(value):
    return as_utc(value) if isinstance(value, datetime) else value


UtcDT = Annotated[datetime, BeforeValidator(_utc)]


class JobBrief(BaseModel):
    id: int
    title: str
    company: str
    location: str | None = None
    application_link: str | None = None
    source: str | None = None
    status: str


class QueueBrief(BaseModel):
    id: int
    scheduled_for: UtcDT
    status: str
    attempts: int
    last_error: str | None = None
    outcome_unknown: bool


class PublishedBrief(BaseModel):
    id: int
    method: str
    external_id: str | None = None
    external_url: str | None = None
    published_at: UtcDT


class PostOut(BaseModel):
    id: int
    job_id: int | None
    job_ids: list[int]
    platform: str
    style: str
    style_label: str
    cta_type: str | None
    content: str
    ai_content: str
    edited: bool
    warnings: list[dict]
    has_errors: bool
    missing_info: list[str]
    model_name: str | None
    image_url: str | None
    image_alt: str | None
    status: str
    approval_status: str
    created_at: UtcDT
    updated_at: UtcDT
    approved_at: UtcDT | None
    whatsapp_text: str
    jobs: list[JobBrief]
    queue: QueueBrief | None
    published: PublishedBrief | None


def job_brief(job: Job) -> JobBrief:
    return JobBrief(
        id=job.id, title=job.title, company=job.company, location=job.location,
        application_link=job.application_link, source=job.source.name if job.source else None,
        status=job.status,
    )  # fmt: skip


def post_out(session: Session, post: GeneratedPost) -> PostOut:
    jobs = [j for j in (session.get(Job, i) for i in post.job_ids) if j]
    entry = session.scalar(
        select(ScheduledPost).where(ScheduledPost.post_id == post.id).order_by(ScheduledPost.id.desc()).limit(1)
    )
    record = session.scalar(
        select(PublishedPost).where(PublishedPost.post_id == post.id, PublishedPost.platform == post.platform)
    )
    version = int(as_utc(post.updated_at).timestamp())
    return PostOut(
        id=post.id, job_id=post.job_id, job_ids=list(post.job_ids), platform=post.platform,
        style=post.style, style_label=STYLES[post.style].label, cta_type=post.cta_type,
        content=post.content, ai_content=post.ai_content, edited=post.edited,
        warnings=list(post.warnings), has_errors=has_errors(post.warnings),
        missing_info=list(post.missing_info), model_name=post.model_name,
        image_url=f"/api/posts/{post.id}/image?v={version}" if post.image_path else None,
        image_alt=post.image_alt, status=post.status, approval_status=post.approval_status,
        created_at=post.created_at, updated_at=post.updated_at, approved_at=post.approved_at,
        whatsapp_text=to_whatsapp(post.content), jobs=[job_brief(j) for j in jobs],
        queue=QueueBrief(
            id=entry.id, scheduled_for=entry.scheduled_for, status=entry.status, attempts=entry.attempts,
            last_error=entry.last_error, outcome_unknown=entry.outcome_unknown,
        ) if entry else None,
        published=PublishedBrief(
            id=record.id, method=record.method, external_id=record.external_id,
            external_url=record.external_url, published_at=record.published_at,
        ) if record else None,
    )  # fmt: skip
