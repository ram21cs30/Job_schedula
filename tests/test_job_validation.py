import pytest
from pydantic import ValidationError

from app.models.job import JobData


def make(**kw) -> JobData:
    return JobData(**{"company": "Acme", "title": "Engineer", **kw})


def test_blank_optional_fields_become_none():
    job = make(location="   ", salary="", application_link="")
    assert job.location is None and job.salary is None and job.application_link is None


def test_text_is_trimmed():
    job = make(company="  Acme  ", title=" Dev ")
    assert job.company == "Acme" and job.title == "Dev"


@pytest.mark.parametrize("raw", ["remote", "Remote", "REMOTE"])
def test_work_mode_normalised(raw):
    assert make(work_mode=raw).work_mode == "remote"


def test_work_mode_variants():
    assert make(work_mode="On-site").work_mode == "onsite"
    assert make(work_mode="on site").work_mode == "onsite"


def test_bad_work_mode_rejected():
    with pytest.raises(ValidationError):
        make(work_mode="underwater")


@pytest.mark.parametrize("email", ["abc", "a@b", "a b@c.com", "@x.com"])
def test_bad_email_rejected(email):
    with pytest.raises(ValidationError):
        make(recruiter_email=email)


def test_good_email_accepted():
    assert make(application_email="hr@acme.com").application_email == "hr@acme.com"


@pytest.mark.parametrize("link", ["acme.com/jobs", "javascript:alert(1)", "ftp://x.com", "http://"])
def test_bad_link_rejected(link):
    with pytest.raises(ValidationError):
        make(application_link=link)


def test_skills_from_text_are_split_and_deduplicated():
    job = make(skills="React, TypeScript; react | CSS,,")
    assert job.skills == ["React", "TypeScript", "CSS"]


def test_too_many_skills_rejected():
    with pytest.raises(ValidationError):
        make(skills=[f"s{i}" for i in range(31)])


@pytest.mark.parametrize("raw", ["2026-12-31", "31/12/2026", "31-12-2026"])
def test_date_formats_accepted(raw):
    assert make(expiration_date=raw).expiration_date == "2026-12-31"


def test_bad_date_rejected():
    with pytest.raises(ValidationError):
        make(expiration_date="next friday")


def test_company_and_title_required():
    with pytest.raises(ValidationError):
        JobData(company="  ", title="Dev")
    with pytest.raises(ValidationError):
        JobData(company="Acme", title="")
