"""Collect jobs: fetch, validate, filter, de-duplicate, save, log.

A failing source never stops the others. Every source run is saved in its own transaction.
"""

import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from pydantic import ValidationError
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.database import repository as repo
from app.database.models import ExecutionLog, Job, JobSource
from app.database.session import get_session
from app.models.job import JobData
from app.services.job_discovery.base import JobSourceAdapter, RawJob, SourceError
from app.services.job_discovery.config import DiscoveryConfig
from app.services.job_discovery.registry import build_adapters
from app.services.job_processing import dedup, filters, verify

logger = logging.getLogger(__name__)


@dataclass
class SourceRun:
    source: str
    fetched: int = 0
    filtered_out: int = 0
    invalid: int = 0
    new: int = 0
    updated: int = 0
    unchanged: int = 0
    duplicates: int = 0
    expired: int = 0
    skipped_recently: bool = False
    error: str | None = None


def to_job_data(raw: RawJob) -> JobData:
    return JobData(
        company=raw.company,
        title=raw.title,
        location=raw.location,
        work_mode=raw.work_mode,
        experience=raw.experience,
        salary=raw.salary,
        skills=raw.skills,
        description=raw.description,
        application_link=raw.application_link,
        company_website=raw.company_website,
    )


def ran_recently(session: Session, adapter: JobSourceAdapter, now: datetime) -> bool:
    """True if this source was read successfully within its minimum interval."""
    cutoff = now - timedelta(minutes=adapter.min_interval_minutes)
    last = session.scalar(
        select(ExecutionLog)
        .join(JobSource, ExecutionLog.source_id == JobSource.id)
        .where(
            JobSource.name == adapter.name,
            ExecutionLog.task == "discovery",
            ExecutionLog.status == "success",
        )
        .order_by(ExecutionLog.started_at.desc())
        .limit(1)
    )
    if last is None:
        return False
    started = last.started_at if last.started_at.tzinfo else last.started_at.replace(tzinfo=UTC)
    return started > cutoff


def _expire_missing(session: Session, source: JobSource, seen_ids: set[str]) -> int:
    """Open jobs that vanished from a complete listing are closed."""
    count = 0
    rows = session.scalars(
        select(Job).where(Job.source_id == source.id, Job.status.in_(("new", "reviewed")))
    )
    for job in rows:
        if job.external_id and job.external_id not in seen_ids:
            job.status = "expired"
            count += 1
    return count


def run_source(
    session: Session,
    adapter: JobSourceAdapter,
    config: DiscoveryConfig,
    *,
    force: bool = False,
    now: datetime | None = None,
) -> SourceRun:
    now = now or datetime.now(UTC)
    run = SourceRun(source=adapter.name)
    source = repo.get_or_create_source(session, adapter.name, adapter.source_type, adapter.base_url)

    if not source.enabled:
        run.skipped_recently = True
        return run
    if not force and ran_recently(session, adapter, now):
        run.skipped_recently = True
        logger.info("Skipping %s: read recently", adapter.name)
        return run

    try:
        raw_jobs = adapter.fetch(config)
    except SourceError as exc:
        run.error = str(exc)
    except Exception as exc:  # any other failure must not stop the other sources
        run.error = f"unexpected {type(exc).__name__}"
    if run.error:
        logger.error("Source %s failed: %s", adapter.name, run.error)
        repo.add_log(session, "discovery", "error", source=source, message=run.error)
        return run

    run.fetched = len(raw_jobs)
    saved = 0
    for raw in raw_jobs:
        try:
            data = to_job_data(raw)
        except ValidationError:
            run.invalid += 1
            continue
        if not filters.matches(config, data):
            run.filtered_out += 1
            continue

        decision = dedup.classify(
            session, source, raw.external_id, data, repost_after_days=config.repost_after_days
        )
        if decision.action == "unchanged":
            run.unchanged += 1
            continue
        if decision.action == "update":
            repo.apply_job_data(decision.existing, data, decision.existing.expires_at)
            if decision.existing.status == "expired":
                decision.existing.status = "new"  # the listing is open again
            run.updated += 1
            continue
        if saved >= config.max_jobs_per_run:
            continue  # per-run limit reached

        try:
            if decision.action == "duplicate":
                repo.add_job(
                    session, data, source, external_id=raw.external_id, posted_at=raw.posted_at,
                    status="duplicate", duplicate_of_id=decision.existing.id,
                )  # fmt: skip
                run.duplicates += 1
            else:
                repo.add_job(
                    session, data, source, external_id=raw.external_id, posted_at=raw.posted_at
                )
                run.new += 1
            saved += 1
        except repo.DuplicateJobError:
            run.unchanged += 1

    if adapter.complete_listing and raw_jobs:
        run.expired = _expire_missing(session, source, {r.external_id for r in raw_jobs})

    repo.add_log(
        session, "discovery", "success", source=source,
        message=(
            f"new={run.new} updated={run.updated} duplicates={run.duplicates} "
            f"filtered={run.filtered_out} invalid={run.invalid} expired={run.expired}"
        ),
        items_found=run.fetched, items_saved=run.new + run.duplicates,
    )  # fmt: skip
    logger.info("Source %s: %s", adapter.name, run)
    return run


def expire_stale(session: Session, max_age_days: int, now: datetime | None = None) -> int:
    """Close open jobs past their expiry date, or older than max_age_days."""
    now = now or datetime.now(UTC)
    oldest = now - timedelta(days=max_age_days)
    count = 0
    for job in session.scalars(select(Job).where(Job.status.in_(("new", "reviewed")))):
        expires = job.expires_at and (job.expires_at if job.expires_at.tzinfo else job.expires_at.replace(tzinfo=UTC))
        born = job.posted_at or job.collected_at
        born = born if born.tzinfo else born.replace(tzinfo=UTC)
        if (expires and expires < now) or born < oldest:
            job.status = "expired"
            count += 1
    session.flush()
    return count


def run_discovery(
    engine: Engine,
    config: DiscoveryConfig,
    adapters: list[JobSourceAdapter] | None = None,
    *,
    force: bool = False,
) -> list[SourceRun]:
    """Run every configured source, then close stale jobs and check some links."""
    adapters = build_adapters(config) if adapters is None else adapters
    runs: list[SourceRun] = []
    for adapter in adapters:
        with get_session(engine) as session:  # separate transaction per source
            runs.append(run_source(session, adapter, config, force=force))

    with get_session(engine) as session:
        expired = expire_stale(session, config.max_age_days)
        if expired:
            logger.info("Closed %s stale jobs", expired)
        if config.verify_links:
            counts = verify.verify_jobs(session)
            logger.info("Link check: %s", counts)
    return runs
