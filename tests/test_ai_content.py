import pytest

from app.models.job import JobData
from app.services.ai_content.base import AIProvider
from app.services.ai_content.generator import (
    build_facts,
    build_hashtags,
    clean_body,
    generate_post,
)


class FakeProvider(AIProvider):
    """Stands in for Ollama so tests run fast and offline."""

    def __init__(self, answer: str) -> None:
        self.answer = answer
        self.last_prompt = ""

    def generate(self, prompt: str, system: str | None = None) -> str:
        self.last_prompt = prompt
        return self.answer


@pytest.fixture
def job() -> JobData:
    return JobData(
        company="Acme Tech",
        title="React Developer",
        location="Pune, India",
        skills=["React", "TypeScript"],
        application_link="https://acme.example/jobs/1",
    )


def test_facts_include_only_supplied_fields(job):
    facts = build_facts(job)
    assert "Acme Tech" in facts
    assert "Salary" not in facts
    assert "Experience" not in facts


def test_missing_fields_are_reported(job):
    missing = job.missing_fields()
    assert "experience" in missing
    assert "location" not in missing


def test_ai_invented_link_and_email_are_removed():
    dirty = "Join us! Apply at https://fake.com or mail hr@fake.com #spam"
    cleaned = clean_body(dirty)
    assert "fake.com" not in cleaned
    assert "#spam" not in cleaned


def test_real_link_added_by_code(job):
    provider = FakeProvider("We are hiring! Visit https://fake.com")
    post = generate_post(job, provider)
    assert "https://acme.example/jobs/1" in post
    assert "fake.com" not in post


def test_no_apply_block_when_no_contact():
    job = JobData(company="Acme", title="Engineer")
    post = generate_post(job, FakeProvider("Hiring now."))
    assert "Apply here" not in post
    assert "Send your CV" not in post


def test_hashtags_are_clean_and_unique(job):
    tags = build_hashtags(job)
    assert "#Hiring" in tags
    assert "#ReactDeveloper" in tags
    assert len(tags) == len({t.lower() for t in tags})


def test_empty_company_rejected():
    with pytest.raises(ValueError):
        JobData(company="", title="Engineer")
