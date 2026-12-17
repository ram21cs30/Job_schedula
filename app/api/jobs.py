"""Job endpoints. Interactive docs: http://127.0.0.1:8000/docs"""

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from pydantic import BaseModel
from sqlalchemy import Engine, select

from app.api.schemas import UtcDT
from app.api.security import auth_guard
from app.database import repository as repo
from app.database.models import JOB_STATUSES, Job, JobSource
from app.database.session import get_engine, get_session
from app.models.job import JobData
from app.services.job_processing import duplicates, manual

router = APIRouter(prefix="/api/jobs", tags=["jobs"], dependencies=[Depends(auth_guard)])


class JobOut(BaseModel):
    id: int
    company: str
    title: str
    location: str | None
    work_mode: str | None
    experience: str | None
    salary: str | None
    skills: list[str]
    description: str | None
    recruiter_email: str | None
    application_email: str | None
    application_link: str | None
    company_website: str | None
    source: str | None
    status: str
    verification_status: str
    duplicate_of_id: int | None = None
    missing: list[str] = []
    collected_at: UtcDT
    expires_at: UtcDT | None


class CreatedOut(BaseModel):
    job: JobOut
    possible_duplicates: list[int]


class JobUpdate(BaseModel):
    """Send only the fields you want to change. Send null to clear an optional field."""

    company: str | None = None
    title: str | None = None
    location: str | None = None
    work_mode: str | None = None
    experience: str | None = None
    salary: str | None = None
    skills: list[str] | str | None = None
    description: str | None = None
    recruiter_email: str | None = None
    application_email: str | None = None
    application_link: str | None = None
    company_website: str | None = None
    expiration_date: str | None = None


class StatusUpdate(BaseModel):
    status: str


class ResolveBody(BaseModel):
    is_duplicate: bool


class DuplicatePair(BaseModel):
    job: JobOut
    original: JobOut | None


def to_out(job: Job) -> JobOut:
    data = job.to_job_data()
    return JobOut(
        id=job.id, company=job.company, title=job.title, location=job.location,
        work_mode=job.work_mode, experience=job.experience, salary=job.salary,
        skills=list(job.skills or []), description=job.description,
        recruiter_email=job.recruiter_email, application_email=job.application_email,
        application_link=job.application_link, company_website=job.company_website,
        source=job.source.name if job.source else None, status=job.status,
        verification_status=job.verification_status, duplicate_of_id=job.duplicate_of_id,
        missing=data.missing_fields(), collected_at=job.collected_at, expires_at=job.expires_at,
    )  # fmt: skip


@router.post("", response_model=CreatedOut, status_code=201)
def create_job(data: JobData, engine: Engine = Depends(get_engine)):
    with get_session(engine) as session:
        result = manual.create_manual_job(session, data)
        return CreatedOut(job=to_out(result.job), possible_duplicates=result.possible_duplicates)


@router.get("", response_model=list[JobOut])
def list_jobs(
    company: str | None = None,
    title: str | None = None,
    location: str | None = None,
    source: str | None = None,
    status: str | None = Query(default=None, description=", ".join(JOB_STATUSES)),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    engine: Engine = Depends(get_engine),
):
    if status and status not in JOB_STATUSES:
        raise HTTPException(status_code=422, detail=f"status must be one of {JOB_STATUSES}")
    with get_session(engine) as session:
        jobs = repo.list_jobs(
            session, company=company, title=title, location=location,
            source_name=source, status=status, limit=limit, offset=offset,
        )  # fmt: skip
        return [to_out(job) for job in jobs]


# Fixed paths come before "/{job_id}" so that "sources" is not read as a job number.


@router.get("/sources", response_model=list[str])
def list_sources(engine: Engine = Depends(get_engine)):
    with get_session(engine) as session:
        return [name for (name,) in session.execute(select(JobSource.name).order_by(JobSource.name))]


@router.get("/duplicates", response_model=list[DuplicatePair])
def pending_duplicates(engine: Engine = Depends(get_engine)):
    with get_session(engine) as session:
        return [
            DuplicatePair(job=to_out(dup), original=to_out(orig) if orig else None)
            for dup, orig in duplicates.pending_duplicates(session)
        ]


@router.post("/import-csv")
def import_csv(file: UploadFile = File(...), engine: Engine = Depends(get_engine)):
    content = file.file.read(manual.MAX_CSV_BYTES + 1)
    with get_session(engine) as session:
        try:
            result = manual.import_csv(session, content)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return {"created": result.created, "skipped": result.skipped, "errors": result.errors}


@router.get("/{job_id}", response_model=JobOut)
def get_job(job_id: int, engine: Engine = Depends(get_engine)):
    with get_session(engine) as session:
        job = repo.get_job(session, job_id)
        if job is None:
            raise HTTPException(status_code=404, detail=f"Job {job_id} not found")
        return to_out(job)


@router.patch("/{job_id}", response_model=JobOut)
def edit_job(job_id: int, body: JobUpdate, engine: Engine = Depends(get_engine)):
    changes = body.model_dump(exclude_unset=True)
    with get_session(engine) as session:
        return to_out(manual.update_job(session, job_id, changes))  # errors are mapped in errors.py


@router.patch("/{job_id}/status", response_model=JobOut)
def change_status(job_id: int, body: StatusUpdate, engine: Engine = Depends(get_engine)):
    with get_session(engine) as session:
        return to_out(repo.set_status(session, job_id, body.status))


@router.post("/{job_id}/resolve-duplicate", response_model=JobOut)
def resolve_duplicate(job_id: int, body: ResolveBody, engine: Engine = Depends(get_engine)):
    with get_session(engine) as session:
        return to_out(duplicates.resolve_duplicate(session, job_id, is_duplicate=body.is_duplicate))


@router.delete("/{job_id}")
def delete_job(job_id: int, confirm: bool = False, engine: Engine = Depends(get_engine)):
    with get_session(engine) as session:
        manual.delete_job(session, job_id, confirm=confirm)
    return {"deleted": job_id}
