import pytest
from pydantic import ValidationError

from app.database import repository as repo
from app.database.session import get_session, init_db, make_engine
from app.models.job import JobData
from app.services.job_processing import manual


@pytest.fixture
def session():
    engine = make_engine("sqlite://")  # temporary, in memory
    init_db(engine)
    with get_session(engine) as s:
        yield s


def job_data(**kw) -> JobData:
    return JobData(**{"company": "Acme", "title": "React Developer", "location": "Pune", **kw})


def test_create_sets_expiry_in_utc(session):
    result = manual.create_manual_job(session, job_data(expiration_date="2026-12-31"))
    expires = result.job.expires_at
    # 23:59:59 India time is 18:29:59 UTC the same day
    assert (expires.year, expires.month, expires.day) == (2026, 12, 31)
    assert (expires.hour, expires.minute) == (18, 29)
    assert result.possible_duplicates == []


def test_second_identical_job_is_flagged_not_blocked(session):
    first = manual.create_manual_job(session, job_data())
    second = manual.create_manual_job(session, job_data())
    assert second.possible_duplicates == [first.job.id]
    assert len(repo.list_jobs(session)) == 2


def test_update_changes_only_given_fields(session):
    job = manual.create_manual_job(session, job_data(salary="10 LPA", skills=["React"])).job
    updated = manual.update_job(session, job.id, {"location": "Delhi"})
    assert updated.location == "Delhi"
    assert updated.salary == "10 LPA"
    assert updated.skills == ["React"]


def test_update_refreshes_fingerprint_and_url(session):
    job = manual.create_manual_job(session, job_data()).job
    old = job.fingerprint
    manual.update_job(session, job.id, {"title": "Java Developer", "application_link": "https://x.com/a/?utm_source=z"})
    assert job.fingerprint != old
    assert job.normalized_url == "https://x.com/a"


def test_update_can_clear_a_field(session):
    job = manual.create_manual_job(session, job_data(salary="10 LPA")).job
    assert manual.update_job(session, job.id, {"salary": None}).salary is None


def test_update_rejects_bad_value_and_keeps_old(session):
    job = manual.create_manual_job(session, job_data(recruiter_email="hr@acme.com")).job
    with pytest.raises(ValidationError):
        manual.update_job(session, job.id, {"recruiter_email": "nope"})
    assert job.recruiter_email == "hr@acme.com"


def test_update_cannot_blank_title(session):
    job = manual.create_manual_job(session, job_data()).job
    with pytest.raises(ValidationError):
        manual.update_job(session, job.id, {"title": ""})


def test_update_unknown_field_and_missing_job(session):
    job = manual.create_manual_job(session, job_data()).job
    with pytest.raises(ValueError):
        manual.update_job(session, job.id, {"status": "posted"})
    with pytest.raises(LookupError):
        manual.update_job(session, 999, {"title": "X"})


def test_update_keeps_expiry_date_unchanged(session):
    job = manual.create_manual_job(session, job_data(expiration_date="2026-12-31")).job
    manual.update_job(session, job.id, {"location": "Delhi"})
    assert job.expires_at.day == 31 and job.expires_at.hour == 18


# --- delete safety ---


def test_delete_needs_confirmation(session):
    job = manual.create_manual_job(session, job_data()).job
    with pytest.raises(manual.ConfirmationRequired):
        manual.delete_job(session, job.id)
    assert repo.get_job(session, job.id) is not None


def test_delete_with_confirmation(session):
    job = manual.create_manual_job(session, job_data()).job
    manual.delete_job(session, job.id, confirm=True)
    assert repo.get_job(session, job.id) is None


def test_posted_job_is_protected(session):
    job = manual.create_manual_job(session, job_data()).job
    repo.set_status(session, job.id, "posted")
    with pytest.raises(manual.JobProtectedError):
        manual.delete_job(session, job.id, confirm=True)


def test_job_with_duplicate_links_is_protected(session):
    original = manual.create_manual_job(session, job_data()).job
    copy = manual.create_manual_job(session, job_data()).job
    copy.duplicate_of_id = original.id
    session.flush()
    with pytest.raises(manual.JobProtectedError):
        manual.delete_job(session, original.id, confirm=True)


def test_delete_missing_job(session):
    with pytest.raises(LookupError):
        manual.delete_job(session, 999, confirm=True)


# --- CSV import ---

GOOD_CSV = (
    "Company Name,Job Title,Location,Mode,Skills,Apply Link\n"
    "Acme,React Developer,Pune,Hybrid,React; TypeScript,https://acme.example/1\n"
    "Beta,Java Developer,Delhi,remote,Java,https://beta.example/2\n"
)


def test_csv_import_with_friendly_headers(session):
    result = manual.import_csv(session, GOOD_CSV)
    assert result.created == 2 and not result.errors and not result.skipped
    jobs = repo.list_jobs(session, source_name="CSV Import")
    assert {j.company for j in jobs} == {"Acme", "Beta"}
    assert next(j for j in jobs if j.company == "Acme").skills == ["React", "TypeScript"]


def test_csv_bad_row_does_not_stop_the_rest(session):
    csv_text = (
        "company,title,recruiter_email\n"
        "Acme,Dev,not-an-email\n"
        "Beta,Dev,hr@beta.com\n"
        ",Dev,\n"
    )
    result = manual.import_csv(session, csv_text)
    assert result.created == 1
    assert [e["row"] for e in result.errors] == [2, 4]
    assert "recruiter_email" in result.errors[0]["problems"][0]


def test_csv_skips_jobs_already_saved(session):
    manual.create_manual_job(session, job_data(company="Acme", title="React Developer", location="Pune"))
    result = manual.import_csv(session, GOOD_CSV)
    assert result.created == 1
    assert result.skipped[0]["row"] == 2


def test_csv_skips_repeats_inside_the_file(session):
    csv_text = "company,title\nAcme,Dev\nacme,dev\n"
    result = manual.import_csv(session, csv_text)
    assert result.created == 1 and len(result.skipped) == 1


def test_csv_needs_required_columns(session):
    with pytest.raises(ValueError):
        manual.import_csv(session, "name,city\nA,B\n")
    with pytest.raises(ValueError):
        manual.import_csv(session, "")


def test_csv_utf8_with_bom_and_size_limit(session):
    bom = ("﻿company,title\nAcme,Dev\n").encode("utf-8")
    assert manual.import_csv(session, bom).created == 1
    with pytest.raises(ValueError):
        manual.import_csv(session, b"x" * (manual.MAX_CSV_BYTES + 1))


def test_csv_row_limit(session):
    rows = "\n".join(f"Co{i},Dev{i}" for i in range(manual.MAX_CSV_ROWS + 5))
    result = manual.import_csv(session, "company,title\n" + rows)
    assert result.created == manual.MAX_CSV_ROWS
    assert result.skipped and "limit" in result.skipped[0]["reason"]


def test_csv_import_is_logged(session):
    manual.import_csv(session, GOOD_CSV)
    from app.database.models import ExecutionLog

    log = session.query(ExecutionLog).one()
    assert log.task == "csv_import" and log.items_saved == 2
