"""One automatic cycle: discover -> draft -> (approval rules) -> schedule.

Publishing is a separate, frequent task (see worker.py). Each step is isolated, so one failing
step never stops the others.
"""

import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.database.models import GeneratedPost, Job, ScheduledPost
from app.database.session import get_session
from app.database.settings_store import load_settings
from app.services.ai_content import posts
from app.services.ai_content.base import AIProvider, AIProviderError
from app.services.automation.settings import AUTOMATION_KEY, AutomationSettings
from app.services.job_discovery.config import DISCOVERY_KEY, DiscoveryConfig
from app.services.job_processing import pipeline
from app.services.media import cards, service as media_service
from app.services.scheduling import queue
from app.services.scheduling.settings import SCHEDULE_KEY, ScheduleSettings
from app.utils.timeutil import as_utc, now_utc

logger = logging.getLogger(__name__)


@dataclass
class CycleResult:
    sources_run: int = 0
    new_jobs: int = 0
    drafts_created: int = 0
    auto_approved: int = 0
    scheduled: int = 0
    cancelled_closed: int = 0
    notes: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def jobs_needing_posts(
    session: Session, platform: str, limit: int, repost_after_days: int, now: datetime
) -> list[Job]:
    """Open jobs with no live post. Jobs that match something posted recently are skipped."""
    recently_posted = set(
        session.scalars(
            select(Job.fingerprint).where(
                Job.status == "posted", Job.updated_at >= now - timedelta(days=repost_after_days)
            )
        )
    )
    has_post = select(GeneratedPost.job_id).where(
        GeneratedPost.platform == platform,
        GeneratedPost.job_id.is_not(None),
        GeneratedPost.approval_status != "rejected",
        GeneratedPost.status != "cancelled",
    )
    candidates = session.scalars(
        select(Job)
        .where(Job.status == "new", Job.verification_status != "failed", Job.id.not_in(has_post))
        .order_by(Job.collected_at.desc())
    )
    picked = []
    for job in candidates:
        if job.fingerprint in recently_posted:
            continue
        picked.append(job)
        if len(picked) >= limit:
            break
    # jobs whose link was checked come first
    return sorted(picked, key=lambda j: j.verification_status != "verified")


def _can_auto_approve(settings: AutomationSettings, job: Job, post: GeneratedPost) -> bool:
    return (
        settings.can_auto_publish
        and job.source.name in settings.trusted_sources
        and not post.warnings  # any fact-check message at all means a human must look
    )


def draft_posts(
    session: Session, provider: AIProvider, settings: AutomationSettings,
    repost_after_days: int, now: datetime, result: CycleResult, *, images_available: bool,
) -> set[int]:
    """Create drafts. Returns ids of posts that were approved automatically."""
    auto_approved: set[int] = set()
    primary, *others = settings.platforms
    for job in jobs_needing_posts(session, primary, settings.drafts_per_run, repost_after_days, now):
        try:
            post = posts.generate_for_job(
                session, job, provider, platform=primary, allowed_styles=settings.enabled_styles
            )
        except AIProviderError as exc:
            result.errors.append(f"AI unavailable: {exc}")
            break  # the model is down, so the remaining jobs would fail the same way
        except posts.PostError as exc:
            result.notes.append(f"Job {job.id} skipped: {exc}")
            continue
        result.drafts_created += 1
        if settings.make_images and images_available:
            try:
                media_service.attach_image(session, post.id)
            except Exception as exc:  # a missing image must not stop the post
                result.notes.append(f"Image for post {post.id} failed ({type(exc).__name__}).")
        created = [post]
        for platform in others:
            try:
                created.append(posts.clone_to_platform(session, post.id, platform))
            except posts.PostError as exc:
                result.notes.append(f"Post {post.id} not copied to {platform}: {exc}")
        for item in created:
            if _can_auto_approve(settings, job, item):
                posts.approve_post(session, item.id)
                auto_approved.add(item.id)
                result.auto_approved += 1
    return auto_approved


def schedule_approved(
    session: Session, settings: AutomationSettings, schedule: ScheduleSettings,
    auto_approved: set[int], now: datetime, result: CycleResult,
) -> None:
    waiting = session.scalars(
        select(GeneratedPost)
        .where(GeneratedPost.status == "approved", GeneratedPost.approval_status == "approved")
        .order_by(GeneratedPost.approved_at)
    )
    for post in list(waiting):
        if not (settings.auto_schedule_approved or post.id in auto_approved):
            continue
        closed = session.scalar(
            select(Job.id).where(Job.id.in_(post.job_ids), Job.status.in_(("expired", "rejected", "duplicate"))).limit(1)
        )
        if closed:
            post.status = "cancelled"
            result.cancelled_closed += 1
            result.notes.append(f"Post {post.id} cancelled: its job is no longer open.")
            continue
        try:
            queue.schedule_post(session, post.id, schedule, now=now)
            result.scheduled += 1
        except LookupError as exc:  # no free slot at all
            result.notes.append(str(exc))
            break
        except queue.ScheduleError as exc:
            result.notes.append(f"Post {post.id} not scheduled: {exc}")


def run_cycle(
    engine: Engine,
    provider: AIProvider | None = None,
    *,
    adapters=None,
    now: datetime | None = None,
    images_available: bool | None = None,
) -> CycleResult:
    now = as_utc(now or now_utc())
    result = CycleResult()

    with get_session(engine) as session:
        config = load_settings(session, DISCOVERY_KEY, DiscoveryConfig)
        settings = load_settings(session, AUTOMATION_KEY, AutomationSettings)
        schedule = load_settings(session, SCHEDULE_KEY, ScheduleSettings)

    # 1. discovery
    try:
        from app.services.job_discovery.registry import build_adapters

        adapters = build_adapters(config) if adapters is None else adapters
        if adapters:
            runs = pipeline.run_discovery(engine, config, adapters)
            result.sources_run = sum(1 for r in runs if not r.skipped_recently)
            result.new_jobs = sum(r.new for r in runs)
            result.errors += [f"{r.source}: {r.error}" for r in runs if r.error]
    except Exception as exc:
        logger.exception("Discovery step failed")
        result.errors.append(f"Discovery failed ({type(exc).__name__}).")

    # 2. drafts
    auto_approved: set[int] = set()
    if settings.auto_generate and provider is not None:
        try:
            if images_available is None:
                images_available = cards.chromium_available() if settings.make_images else False
            with get_session(engine) as session:
                auto_approved = draft_posts(
                    session, provider, settings, config.repost_after_days, now, result,
                    images_available=bool(images_available),
                )
        except Exception as exc:
            logger.exception("Draft step failed")
            result.errors.append(f"Drafting failed ({type(exc).__name__}).")

    # 3. schedule approved posts
    try:
        with get_session(engine) as session:
            schedule_approved(session, settings, schedule, auto_approved, now, result)
    except Exception as exc:
        logger.exception("Scheduling step failed")
        result.errors.append(f"Scheduling failed ({type(exc).__name__}).")

    logger.info("Cycle finished: %s", result)
    return result
