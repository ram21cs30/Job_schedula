"""Manual job input: add, edit, delete and CSV import."""

import csv
import io
import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime, time
from zoneinfo import ZoneInfo

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import repository as repo
from app.database.models import Job
from app.models.job import JobData
from app.services.job_processing.normalize import make_fingerprint, normalize_url

logger = logging.getLogger(__name__)

MANUAL_SOURCE = "Manual"
CSV_SOURCE = "CSV Import"
MAX_CSV_BYTES = 1_000_000
MAX_CSV_ROWS = 500

# Names people may use in a CSV header -> our field names.
CSV_ALIASES = {
    "company_name": "company",
    "job_title": "title",
    "position": "title",
    "job_location": "location",
    "mode": "work_mode",
    "exp": "experience",
    "skill": "skills",
    "job_description": "description",
    "link": "application_link",
    "apply_link": "application_link",
    "url": "application_link",
    "apply_email": "application_email",
    "website": "company_website",
    "expiry_date": "expiration_date",
    "expires": "expiration_date",
}


class JobProtectedError(Exception):
    """The job must not be deleted (it has history that must be kept)."""


class ConfirmationRequired(Exception):
    """Delete was called without confirm=True."""


@dataclass
class CreateResult:
    job: Job
    possible_duplicates: list[int] = field(default_factory=list)


@dataclass
class ImportResult:
    created: int = 0
    skipped: list[dict] = field(default_factory=list)  # {"row": n, "reason": "..."}
    errors: list[dict] = field(default_factory=list)  # {"row": n, "problems": [...]}


def _expiry_datetime(data: JobData) -> datetime | None:
    """End of the chosen day in your timezone, stored as UTC."""
    day = data.expiry_date()
    if day is None:
        return None
    local = datetime.combine(day, time(23, 59, 59), tzinfo=ZoneInfo(get_settings().timezone))
    return local.astimezone(UTC)


def create_manual_job(session: Session, data: JobData) -> CreateResult:
    """Save one job. A matching job is reported as a possible duplicate, not blocked."""
    source = repo.get_or_create_source(session, MANUAL_SOURCE, "manual")
    fingerprint = make_fingerprint(data.company, data.title, data.location)
    similar = [job.id for job in repo.find_by_fingerprint(session, fingerprint)]
    job = repo.add_job(session, data, source, expires_at=_expiry_datetime(data))
    return CreateResult(job=job, possible_duplicates=similar)


def update_job(session: Session, job_id: int, changes: dict) -> Job:
    """Change only the given fields. A value of None clears an optional field."""
    job = repo.get_job(session, job_id)
    if job is None:
        raise LookupError(f"Job {job_id} not found")

    current = job.to_job_data().model_dump()
    current["expiration_date"] = job.expires_at and _local_date(job.expires_at)
    allowed = set(JobData.model_fields) - {"source"}
    unknown = set(changes) - allowed
    if unknown:
        raise ValueError(f"Cannot change: {', '.join(sorted(unknown))}")

    data = JobData(**{**current, **changes})  # full re-validation, raises ValidationError

    repo.apply_job_data(job, data, _expiry_datetime(data))
    session.flush()
    logger.info("Updated job id=%s (%s)", job.id, ", ".join(sorted(changes)))
    return job


def _local_date(value: datetime) -> str:
    aware = value if value.tzinfo else value.replace(tzinfo=UTC)
    return aware.astimezone(ZoneInfo(get_settings().timezone)).date().isoformat()


def delete_job(session: Session, job_id: int, *, confirm: bool = False) -> None:
    """Delete only after confirmation, and never a job that has history."""
    job = repo.get_job(session, job_id)
    if job is None:
        raise LookupError(f"Job {job_id} not found")
    if not confirm:
        raise ConfirmationRequired("Deleting needs confirm=true.")
    if job.status == "posted":
        raise JobProtectedError(
            "This job was already posted. It is kept for history. Mark it 'rejected' or 'expired' instead."
        )
    pointing_here = session.scalar(
        select(func.count()).select_from(Job).where(Job.duplicate_of_id == job_id)
    )
    if pointing_here:
        raise JobProtectedError(
            f"{pointing_here} other job(s) are marked as duplicates of this job. Resolve them first."
        )
    session.delete(job)
    session.flush()
    logger.info("Deleted job id=%s '%s' at '%s'", job_id, job.title, job.company)


def _clean_header(name: str) -> str:
    key = (name or "").strip().lower().replace(" ", "_").replace("-", "_")
    return CSV_ALIASES.get(key, key)


def import_csv(session: Session, content: bytes | str) -> ImportResult:
    """Import many jobs. A bad row is reported and skipped, the rest are still saved.

    A row that has the same company, title and location as a saved job is skipped.
    Add such a job by hand if you really want it twice.
    """
    if isinstance(content, bytes):
        if len(content) > MAX_CSV_BYTES:
            raise ValueError("CSV file is too large (limit 1 MB).")
        try:
            content = content.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise ValueError("CSV must be saved as UTF-8 text.") from exc

    reader = csv.DictReader(io.StringIO(content))
    if not reader.fieldnames:
        raise ValueError("CSV is empty.")
    headers = {_clean_header(h) for h in reader.fieldnames}
    if not {"company", "title"} <= headers:
        raise ValueError("CSV needs at least 'company' and 'title' columns.")

    source = repo.get_or_create_source(session, CSV_SOURCE, "csv")
    result = ImportResult()
    seen: set[str] = set()

    for number, raw in enumerate(reader, start=2):  # row 1 is the header
        if number - 1 > MAX_CSV_ROWS:
            result.skipped.append({"row": number, "reason": f"over the {MAX_CSV_ROWS} row limit"})
            break
        row = {_clean_header(k): (v or "") for k, v in raw.items() if k}
        try:
            data = JobData(**{k: v for k, v in row.items() if k in JobData.model_fields})
        except ValidationError as exc:
            problems = [f"{'.'.join(map(str, e['loc']))}: {e['msg'].removeprefix('Value error, ')}" for e in exc.errors()]
            result.errors.append({"row": number, "problems": problems})
            continue

        fingerprint = make_fingerprint(data.company, data.title, data.location)
        if fingerprint in seen or repo.find_by_fingerprint(session, fingerprint):
            result.skipped.append({"row": number, "reason": "same job already saved"})
            continue
        seen.add(fingerprint)
        repo.add_job(session, data, source, expires_at=_expiry_datetime(data))
        result.created += 1

    repo.add_log(
        session,
        "csv_import",
        "success",
        source=source,
        message=f"{len(result.errors)} bad rows, {len(result.skipped)} skipped",
        items_found=result.created + len(result.errors) + len(result.skipped),
        items_saved=result.created,
    )
    return result
