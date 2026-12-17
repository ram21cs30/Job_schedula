"""Saved posts: generate, regenerate, edit, approve and reject. Every post needs approval."""

import logging
import random

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models import GeneratedPost, Job, utc_now
from app.models.job import JobData
from app.services.ai_content import generator
from app.services.ai_content.base import AIProvider
from app.services.ai_content.styles import STYLES, pick_style
from app.services.ai_content.validator import has_errors, validate_post

logger = logging.getLogger(__name__)

EDITABLE = ("draft", "generated", "pending_approval", "approved", "cancelled")
CLOSED_JOB_STATUSES = ("duplicate", "rejected", "expired", "posted")
MAX_ROUNDUP_JOBS = 8


class PostError(Exception):
    """Base class for post problems that are shown to the user."""


class PostExistsError(PostError):
    """This job already has a post for this platform."""


class PostLockedError(PostError):
    """The post is already scheduled or published and cannot be changed."""


class ApprovalBlocked(PostError):
    """The post has fact-check errors. Fix it, or approve with override."""


def _recent(session: Session, platform: str, limit: int) -> list[GeneratedPost]:
    return list(
        session.scalars(
            select(GeneratedPost)
            .where(GeneratedPost.platform == platform)
            .order_by(GeneratedPost.created_at.desc(), GeneratedPost.id.desc())
            .limit(limit)
        )
    )


def _openings(posts: list[GeneratedPost]) -> list[str]:
    return [p.ai_content.strip().splitlines()[0] for p in posts if p.ai_content.strip()][:5]


def _model_name(provider: AIProvider) -> str | None:
    return getattr(provider, "model", None)


def _get(session: Session, post_id: int) -> GeneratedPost:
    post = session.get(GeneratedPost, post_id)
    if post is None:
        raise LookupError(f"Post {post_id} not found")
    return post


def _jobs_of(session: Session, post: GeneratedPost) -> list[JobData]:
    ids = post.job_ids or ([post.job_id] if post.job_id else [])
    return [j.to_job_data() for j in (session.get(Job, i) for i in ids) if j]


def generate_for_job(
    session: Session,
    job: Job,
    provider: AIProvider,
    *,
    style: str | None = None,
    platform: str = "linkedin",
    rng: random.Random | None = None,
    allowed_styles: list[str] | None = None,
) -> GeneratedPost:
    """Create a post for a job. One live post per job and platform, so nothing is posted twice."""
    if style is not None and (style not in STYLES or not STYLES[style].per_job):
        raise PostError(f"Unknown style '{style}'.")
    if job.status in CLOSED_JOB_STATUSES:
        raise PostError(f"This job is '{job.status}', so no post can be made for it.")

    existing = session.scalar(
        select(GeneratedPost).where(
            GeneratedPost.job_id == job.id,
            GeneratedPost.platform == platform,
            GeneratedPost.approval_status != "rejected",
            GeneratedPost.status != "cancelled",
        )
    )
    if existing is not None:
        raise PostExistsError(
            f"Job {job.id} already has post {existing.id} for {platform} (status {existing.status}). "
            "Regenerate or cancel that post instead."
        )

    recent = _recent(session, platform, 20)
    chosen = style or pick_style([p.style for p in recent], rng, allowed_styles)
    built = generator.build_post(
        job.to_job_data(),
        provider,
        chosen,
        avoid_openings=_openings(recent),
        recent_cta_types=[p.cta_type for p in recent[:3] if p.cta_type],
        rng=rng,
    )
    post = GeneratedPost(
        job_id=job.id,
        job_ids=[job.id],
        platform=platform,
        style=built.style,
        cta_type=built.cta_type,
        content=built.content,
        ai_content=built.content,
        warnings=built.warnings,
        missing_info=built.missing,
        model_name=_model_name(provider),
    )
    session.add(post)
    if job.status == "new":
        job.status = "reviewed"
    session.flush()
    logger.info("Created post id=%s for job id=%s (style %s)", post.id, job.id, built.style)
    return post


def generate_roundup(
    session: Session,
    jobs: list[Job],
    provider: AIProvider,
    *,
    platform: str = "linkedin",
    rng: random.Random | None = None,
) -> GeneratedPost:
    if not 2 <= len(jobs) <= MAX_ROUNDUP_JOBS:
        raise PostError(f"A roundup needs 2 to {MAX_ROUNDUP_JOBS} jobs.")
    closed = [j.id for j in jobs if j.status in CLOSED_JOB_STATUSES]
    if closed:
        raise PostError(f"These jobs are not open: {closed}")

    recent = _recent(session, platform, 3)
    built = generator.build_roundup(
        [j.to_job_data() for j in jobs],
        provider,
        recent_cta_types=[p.cta_type for p in recent if p.cta_type],
        rng=rng,
    )
    post = GeneratedPost(
        job_id=None,
        job_ids=[j.id for j in jobs],
        platform=platform,
        style="roundup",
        cta_type=built.cta_type,
        content=built.content,
        ai_content=built.content,
        warnings=built.warnings,
        missing_info=[],
        model_name=_model_name(provider),
    )
    session.add(post)
    session.flush()
    return post


def _require_editable(post: GeneratedPost) -> None:
    if post.status not in EDITABLE:
        raise PostLockedError(f"Post {post.id} is '{post.status}' and can no longer be changed.")


def _reset_for_review(post: GeneratedPost) -> None:
    post.status = "pending_approval"
    post.approval_status = "pending"
    post.approved_at = None


def regenerate_post(
    session: Session,
    post_id: int,
    provider: AIProvider,
    *,
    style: str | None = None,
    rng: random.Random | None = None,
) -> GeneratedPost:
    """Write the post again (optionally in another style). It goes back to review."""
    post = _get(session, post_id)
    _require_editable(post)
    if post.style == "roundup":
        jobs = session.scalars(select(Job).where(Job.id.in_(post.job_ids))).all()
        built = generator.build_roundup([j.to_job_data() for j in jobs], provider, rng=rng)
    else:
        if style is not None and (style not in STYLES or not STYLES[style].per_job):
            raise PostError(f"Unknown style '{style}'.")
        others = [p for p in _recent(session, post.platform, 20) if p.id != post.id]
        built = generator.build_post(
            session.get(Job, post.job_id).to_job_data(),
            provider,
            style or pick_style([p.style for p in others] + [post.style], rng),
            avoid_openings=_openings([post] + others),
            recent_cta_types=[p.cta_type for p in others[:3] if p.cta_type],
            rng=rng,
        )
    post.style, post.cta_type = built.style, built.cta_type
    post.content = post.ai_content = built.content
    post.warnings, post.missing_info = built.warnings, built.missing
    post.model_name = _model_name(provider)
    post.edited = False
    _reset_for_review(post)
    session.flush()
    return post


def edit_post(session: Session, post_id: int, content: str) -> GeneratedPost:
    """Save your own wording. The fact check runs again and the post returns to review."""
    post = _get(session, post_id)
    _require_editable(post)
    content = content.strip()
    if not content:
        raise PostError("The post text cannot be empty.")
    post.content = content
    post.edited = content != post.ai_content
    post.warnings = validate_post(
        content, _jobs_of(session, post), roundup=post.style == "roundup", platform=post.platform
    )
    _reset_for_review(post)
    session.flush()
    return post


def approve_post(session: Session, post_id: int, *, override: bool = False) -> GeneratedPost:
    post = _get(session, post_id)
    if post.status not in ("draft", "generated", "pending_approval", "approved"):
        raise PostLockedError(f"Post {post.id} is '{post.status}' and cannot be approved.")
    if has_errors(post.warnings) and not override:
        problems = "; ".join(w["message"] for w in post.warnings if w["level"] == "error")
        raise ApprovalBlocked(f"Fix these first, or approve with override: {problems}")
    post.status = "approved"
    post.approval_status = "approved"
    post.approved_at = utc_now()
    session.flush()
    logger.info("Post id=%s approved%s", post.id, " (override)" if override else "")
    return post


def reject_post(session: Session, post_id: int) -> GeneratedPost:
    post = _get(session, post_id)
    _require_editable(post)
    post.status = "cancelled"
    post.approval_status = "rejected"
    session.flush()
    return post


def list_posts(
    session: Session,
    *,
    status: str | None = None,
    platform: str | None = None,
    limit: int = 100,
) -> list[GeneratedPost]:
    query = select(GeneratedPost).order_by(GeneratedPost.created_at.desc(), GeneratedPost.id.desc())
    if status:
        query = query.where(GeneratedPost.status == status)
    if platform:
        query = query.where(GeneratedPost.platform == platform)
    return list(session.scalars(query.limit(limit)))


def clone_to_platform(session: Session, post_id: int, platform: str) -> GeneratedPost:
    """Copy an existing post for another platform (for example LinkedIn -> Telegram).

    The copy needs its own approval. A job can have only one live post per platform.
    """
    from app.database.models import PLATFORMS

    if platform not in PLATFORMS:
        raise PostError(f"Unknown platform '{platform}'. Use one of {PLATFORMS}.")
    source = _get(session, post_id)
    if source.platform == platform:
        raise PostError("The post is already for that platform.")
    existing = session.scalar(
        select(GeneratedPost).where(
            GeneratedPost.platform == platform,
            GeneratedPost.approval_status != "rejected",
            GeneratedPost.status != "cancelled",
            GeneratedPost.job_id == source.job_id if source.job_id else GeneratedPost.job_ids == source.job_ids,
        )
    )
    if existing is not None:
        raise PostExistsError(f"There is already a {platform} post (id {existing.id}) for this job.")
    copy = GeneratedPost(
        job_id=source.job_id,
        job_ids=list(source.job_ids),
        platform=platform,
        style=source.style,
        cta_type=source.cta_type,
        content=source.content,
        ai_content=source.ai_content,
        edited=source.edited,
        warnings=validate_post(
            source.content, _jobs_of(session, source), roundup=source.style == "roundup", platform=platform
        ),  # each platform has its own limits
        missing_info=list(source.missing_info),
        model_name=source.model_name,
        image_path=source.image_path,
        image_alt=source.image_alt,
    )
    session.add(copy)
    session.flush()
    return copy
