import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.database import repository as repo
from app.database.models import Job
from app.database.session import get_session, init_db, make_engine
from app.models.job import JobData
from app.services.job_processing.normalize import make_fingerprint, normalize_url


@pytest.fixture
def engine():
    """A throwaway database in memory. Your real data/app.db is never touched."""
    eng = make_engine("sqlite://")
    init_db(eng)
    return eng


@pytest.fixture
def session(engine):
    with get_session(engine) as s:
        yield s


def sample(**overrides) -> JobData:
    base = dict(
        company="Acme Tech",
        title="React Developer",
        location="Pune",
        skills=["React", "TypeScript"],
        application_link="https://acme.example/jobs/1?utm_source=x",
    )
    base.update(overrides)
    return JobData(**base)


def test_save_and_read_job(session):
    source = repo.get_or_create_source(session, "Manual", "manual")
    job = repo.add_job(session, sample(), source)
    loaded = repo.get_job(session, job.id)
    assert loaded.company == "Acme Tech"
    assert loaded.skills == ["React", "TypeScript"]
    assert loaded.status == "new"
    assert loaded.verification_status == "unverified"
    assert loaded.normalized_url == "https://acme.example/jobs/1"


def test_source_is_reused(session):
    a = repo.get_or_create_source(session, "Manual", "manual")
    b = repo.get_or_create_source(session, "Manual", "manual")
    assert a.id == b.id


def test_invalid_source_type_rejected(session):
    with pytest.raises(ValueError):
        repo.get_or_create_source(session, "X", "carrier_pigeon")


def test_same_source_and_external_id_is_duplicate(session):
    source = repo.get_or_create_source(session, "Remotive", "api")
    repo.add_job(session, sample(), source, external_id="123")
    with pytest.raises(repo.DuplicateJobError):
        repo.add_job(session, sample(title="Other"), source, external_id="123")
    # the first job is still safe and the session still works
    assert len(repo.list_jobs(session)) == 1


def test_manual_jobs_without_external_id_can_repeat(session):
    source = repo.get_or_create_source(session, "Manual", "manual")
    repo.add_job(session, sample(), source)
    repo.add_job(session, sample(), source)
    assert len(repo.list_jobs(session)) == 2


def test_list_filters(session):
    manual = repo.get_or_create_source(session, "Manual", "manual")
    api = repo.get_or_create_source(session, "Remotive", "api")
    repo.add_job(session, sample(), manual)
    repo.add_job(session, sample(company="Beta Corp", title="Java Developer", location="Delhi"), api)

    assert len(repo.list_jobs(session, company="acme")) == 1
    assert len(repo.list_jobs(session, title="developer")) == 2
    assert len(repo.list_jobs(session, location="delhi")) == 1
    assert len(repo.list_jobs(session, source_name="Remotive")) == 1
    assert len(repo.list_jobs(session, status="posted")) == 0


def test_percent_sign_in_filter_is_not_a_wildcard(session):
    manual = repo.get_or_create_source(session, "Manual", "manual")
    repo.add_job(session, sample(), manual)
    assert repo.list_jobs(session, company="%") == []


def test_set_status_and_counts(session):
    source = repo.get_or_create_source(session, "Manual", "manual")
    job = repo.add_job(session, sample(), source)
    repo.set_status(session, job.id, "reviewed")
    assert repo.count_by_status(session) == {"reviewed": 1}
    with pytest.raises(ValueError):
        repo.set_status(session, job.id, "banana")
    with pytest.raises(LookupError):
        repo.set_status(session, 9999, "posted")


def test_database_blocks_bad_status(session):
    source = repo.get_or_create_source(session, "Manual", "manual")
    job = repo.add_job(session, sample(), source)
    with pytest.raises(IntegrityError):
        session.execute(text("UPDATE jobs SET status='banana' WHERE id=:i"), {"i": job.id})


def test_foreign_keys_enforced(session):
    with pytest.raises(IntegrityError):
        session.execute(
            text(
                "INSERT INTO jobs (source_id, company, title, fingerprint, skills, status, "
                "verification_status) VALUES (999, 'A', 'B', 'f', '[]', 'new', 'unverified')"
            )
        )


def test_job_converts_back_to_job_data(session):
    source = repo.get_or_create_source(session, "Manual", "manual")
    job = repo.add_job(session, sample(), source)
    data = job.to_job_data()
    assert data.company == "Acme Tech"
    assert data.source == "Manual"
    assert data.skills == ["React", "TypeScript"]


def test_execution_log(session):
    source = repo.get_or_create_source(session, "Remotive", "api")
    log = repo.add_log(session, "discovery", "success", source=source, items_found=5, items_saved=3)
    assert log.id is not None and log.finished_at is not None


def test_rollback_on_error(engine):
    with pytest.raises(RuntimeError):
        with get_session(engine) as s:
            source = repo.get_or_create_source(s, "Manual", "manual")
            repo.add_job(s, sample(), source)
            raise RuntimeError("boom")
    with get_session(engine) as s:
        assert s.query(Job).count() == 0


# --- normalize helpers ---


def test_normalize_url_removes_tracking_and_slash():
    assert (
        normalize_url("HTTPS://Example.com/Jobs/1/?utm_source=a&id=5&fbclid=z#top")
        == "https://example.com/Jobs/1?id=5"
    )


def test_normalize_url_handles_empty_and_garbage():
    assert normalize_url(None) is None
    assert normalize_url("   ") is None
    assert normalize_url("not a url") is None


def test_fingerprint_ignores_case_and_punctuation():
    a = make_fingerprint("Acme Tech", "React Developer", "Pune")
    b = make_fingerprint("ACME  tech.", "react-developer", "pune")
    c = make_fingerprint("Acme Tech", "React Developer", "Delhi")
    assert a == b
    assert a != c
