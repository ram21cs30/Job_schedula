"""All reads and writes for jobs live here. Other code never writes SQL directly."""

import logging
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database.models import (
    JOB_STATUSES,
    SOURCE_TYPES,
    ExecutionLog,
    Job,
    JobSource,
    utc_now,
)
from app.models.job import JobData
from app.services.job_processing.normalize import make_fingerprint, normalize_url

logger = logging.getLogger(__name__)


class DuplicateJobError(Exception):
    """The same job id from the same source is already saved."""


def get_or_create_source(
    session: Session, name: str, source_type: str, base_url: str | None = None
) -> JobSource:
    if source_type not in SOURCE_TYPES:
        raise ValueError(f"Invalid source_type '{source_type}'. Use one of {SOURCE_TYPES}")
    source = session.scalar(select(JobSource).where(JobSource.name == name))
    if source is None:
        source = JobSource(name=name, source_type=source_type, base_url=base_url)
        session.add(source)
        session.flush()
        logger.info("Created job source '%s' (%s)", name, source_type)
    return source


def apply_job_data(job: Job, data: JobData, expires_at: datetime | None = None) -> None:
    """Copy validated job facts onto a row and refresh the values used for duplicate checks."""
    job.company = data.company
    job.title = data.title
    job.location = data.location
    job.work_mode = data.work_mode
    job.experience = data.experience
    job.salary = data.salary
    job.skills = list(data.skills)
    job.description = data.description
    job.recruiter_email = data.recruiter_email
    job.application_email = data.application_email
    job.application_link = data.application_link
    job.normalized_url = normalize_url(data.application_link)
    job.company_website = data.company_website
    job.expires_at = expires_at
    job.fingerprint = make_fingerprint(data.company, data.title, data.location)


def add_job(
    session: Session,
    data: JobData,
    source: JobSource,
    *,
    external_id: str | None = None,
    posted_at: datetime | None = None,
    expires_at: datetime | None = None,
    status: str = "new",
    duplicate_of_id: int | None = None,
) -> Job:
    """Save one job. Raises DuplicateJobError if (source, external_id) already exists."""
    job = Job(
        source_id=source.id,
        external_id=external_id,
        posted_at=posted_at,
        status=status,
        duplicate_of_id=duplicate_of_id,
    )
    apply_job_data(job, data, expires_at)
    try:
        with session.begin_nested():  # a failed insert rolls back only this job
            session.add(job)
            session.flush()
    except IntegrityError as exc:
        raise DuplicateJobError(
            f"Job already saved: source={source.name}, external_id={external_id}"
        ) from exc
    logger.info("Saved job id=%s '%s' at '%s'", job.id, job.title, job.company)
    return job


def get_job(session: Session, job_id: int) -> Job | None:
    return session.get(Job, job_id)


def list_jobs(
    session: Session,
    *,
    company: str | None = None,
    title: str | None = None,
    location: str | None = None,
    source_name: str | None = None,
    status: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> list[Job]:
    """Newest first. Text filters match part of the word, ignoring case."""
    query = select(Job).order_by(Job.collected_at.desc(), Job.id.desc())
    if company:
        query = query.where(Job.company.icontains(company, autoescape=True))
    if title:
        query = query.where(Job.title.icontains(title, autoescape=True))
    if location:
        query = query.where(Job.location.icontains(location, autoescape=True))
    if source_name:
        query = query.join(JobSource).where(JobSource.name == source_name)
    if status:
        query = query.where(Job.status == status)
    return list(session.scalars(query.limit(limit).offset(offset)))


def find_by_fingerprint(session: Session, fingerprint: str) -> list[Job]:
    return list(session.scalars(select(Job).where(Job.fingerprint == fingerprint)))


def set_status(session: Session, job_id: int, status: str) -> Job:
    if status not in JOB_STATUSES:
        raise ValueError(f"Invalid status '{status}'. Use one of {JOB_STATUSES}")
    job = session.get(Job, job_id)
    if job is None:
        raise LookupError(f"Job {job_id} not found")
    job.status = status
    session.flush()
    return job


def count_by_status(session: Session) -> dict[str, int]:
    rows = session.execute(select(Job.status, func.count()).group_by(Job.status)).all()
    return {status: count for status, count in rows}


def add_log(
    session: Session,
    task: str,
    status: str,
    *,
    source: JobSource | None = None,
    message: str | None = None,
    items_found: int = 0,
    items_saved: int = 0,
) -> ExecutionLog:
    log = ExecutionLog(
        source_id=source.id if source else None,
        task=task,
        status=status,
        message=message,
        items_found=items_found,
        items_saved=items_saved,
        finished_at=utc_now(),
    )
    session.add(log)
    session.flush()
    return log
