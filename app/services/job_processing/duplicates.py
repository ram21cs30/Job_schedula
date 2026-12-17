"""Review of possible duplicates. Nothing is ever deleted here."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models import Job


def pending_duplicates(session: Session) -> list[tuple[Job, Job]]:
    """(possible duplicate, original) pairs waiting for your decision."""
    rows = session.scalars(
        select(Job)
        .where(Job.status == "duplicate", Job.duplicate_of_id.is_not(None))
        .order_by(Job.collected_at.desc())
    )
    return [(job, session.get(Job, job.duplicate_of_id)) for job in rows]


def resolve_duplicate(session: Session, job_id: int, *, is_duplicate: bool) -> Job:
    """is_duplicate=True: keep the record but never post it (status 'rejected').
    is_duplicate=False: it is a different job, so it goes back to 'new'."""
    job = session.get(Job, job_id)
    if job is None:
        raise LookupError(f"Job {job_id} not found")
    if job.status != "duplicate":
        raise ValueError("This job is not waiting for duplicate review.")
    if is_duplicate:
        job.status = "rejected"
    else:
        job.status = "new"
        job.duplicate_of_id = None
    session.flush()
    return job
