"""Published posts and the numbers typed in for them."""

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import Engine, select

from app.api.schemas import JobBrief, UtcDT, job_brief
from app.api.security import auth_guard
from app.database.models import Job, PostAnalytics, PublishedPost
from app.database.session import get_engine, get_session
from app.services.analytics import collector

router = APIRouter(prefix="/api/published", tags=["published"], dependencies=[Depends(auth_guard)])


class Metrics(BaseModel):
    impressions: int | None
    unique_impressions: int | None
    clicks: int | None
    reactions: int | None
    comments: int | None
    shares: int | None
    engagement: float | None
    source: str
    fetched_at: UtcDT


class PublishedOut(BaseModel):
    id: int
    post_id: int
    platform: str
    method: str
    external_id: str | None
    external_url: str | None
    published_at: UtcDT
    result: str | None
    content: str
    style: str
    jobs: list[JobBrief]
    metrics: Metrics | None
    can_fetch_metrics: bool


class MetricsBody(BaseModel):
    impressions: int | None = Field(default=None, ge=0)
    clicks: int | None = Field(default=None, ge=0)
    reactions: int | None = Field(default=None, ge=0)
    comments: int | None = Field(default=None, ge=0)
    shares: int | None = Field(default=None, ge=0)


def latest_metrics(session, published_id: int) -> Metrics | None:
    row = session.scalar(
        select(PostAnalytics).where(PostAnalytics.published_id == published_id)
        .order_by(PostAnalytics.fetched_at.desc(), PostAnalytics.id.desc()).limit(1)
    )  # fmt: skip
    if row is None:
        return None
    return Metrics(
        impressions=row.impressions, unique_impressions=row.unique_impressions, clicks=row.clicks,
        reactions=row.reactions, comments=row.comments, shares=row.shares, engagement=row.engagement,
        source=row.source, fetched_at=row.fetched_at,
    )  # fmt: skip


def published_out(session, record: PublishedPost) -> PublishedOut:
    jobs = [j for j in (session.get(Job, i) for i in record.post.job_ids) if j]
    return PublishedOut(
        id=record.id, post_id=record.post_id, platform=record.platform, method=record.method,
        external_id=record.external_id, external_url=record.external_url, published_at=record.published_at,
        result=record.result, content=record.post.content, style=record.post.style,
        jobs=[job_brief(j) for j in jobs], metrics=latest_metrics(session, record.id),
        can_fetch_metrics=record.platform == "linkedin" and record.method == "api" and bool(record.external_id),
    )  # fmt: skip


@router.get("", response_model=list[PublishedOut])
def list_published(engine: Engine = Depends(get_engine)):
    with get_session(engine) as s:
        rows = s.scalars(select(PublishedPost).order_by(PublishedPost.published_at.desc()).limit(300))
        return [published_out(s, r) for r in rows]


@router.post("/{published_id}/metrics", response_model=PublishedOut, status_code=201)
def add_metrics(published_id: int, body: MetricsBody, engine: Engine = Depends(get_engine)):
    """Numbers you read from LinkedIn yourself. They are stored as 'manual' and shown as such."""
    values = body.model_dump(exclude_none=True)
    if not values:
        raise ValueError("Enter at least one number.")
    with get_session(engine) as s:
        collector.add_manual_metrics(s, published_id, **values)
        return published_out(s, s.get(PublishedPost, published_id))
