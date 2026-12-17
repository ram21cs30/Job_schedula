"""Plain job data with validation. Used by manual input, CSV import and the AI service."""

import re
from datetime import date, datetime
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator

EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
WORK_MODES = {"onsite", "hybrid", "remote"}
DATE_FORMATS = ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y")
OPTIONAL_TEXT_FIELDS = (
    "location", "work_mode", "experience", "salary", "description",
    "recruiter_email", "application_email", "application_link",
    "company_website", "source", "expiration_date",
)  # fmt: skip


def _check_url(value: str) -> str:
    parts = urlsplit(value)
    if parts.scheme not in ("http", "https") or not parts.netloc or " " in value:
        raise ValueError("must be a full link starting with http:// or https://")
    return value


class JobData(BaseModel):
    """Facts about one job. Only company and title are required."""

    model_config = ConfigDict(str_strip_whitespace=True)

    company: str = Field(min_length=1, max_length=200)
    title: str = Field(min_length=1, max_length=300)
    location: str | None = Field(default=None, max_length=500)
    work_mode: str | None = None  # onsite, hybrid or remote
    experience: str | None = Field(default=None, max_length=100)
    salary: str | None = Field(default=None, max_length=100)
    skills: list[str] = Field(default_factory=list, max_length=30)
    description: str | None = Field(default=None, max_length=10000)
    recruiter_email: str | None = Field(default=None, max_length=200)
    application_email: str | None = Field(default=None, max_length=200)
    application_link: str | None = Field(default=None, max_length=1000)
    company_website: str | None = Field(default=None, max_length=500)
    source: str | None = Field(default=None, max_length=100)
    expiration_date: str | None = None  # stored as YYYY-MM-DD

    @field_validator(*OPTIONAL_TEXT_FIELDS, mode="before")
    @classmethod
    def blank_means_missing(cls, value):
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("skills", mode="before")
    @classmethod
    def split_skills(cls, value):
        """Accept a list, or text like 'React, TypeScript; CSS'. Remove blanks and repeats."""
        if value is None:
            return []
        if isinstance(value, str):
            value = re.split(r"[,;|]", value)
        seen: dict[str, str] = {}
        for item in value:
            skill = str(item).strip()
            if skill:
                seen.setdefault(skill.lower(), skill)
        return list(seen.values())

    @field_validator("work_mode")
    @classmethod
    def check_work_mode(cls, value):
        if value is None:
            return None
        key = re.sub(r"[\s_-]", "", value.lower())
        if key not in WORK_MODES:
            raise ValueError("must be onsite, hybrid or remote")
        return key

    @field_validator("recruiter_email", "application_email")
    @classmethod
    def check_email(cls, value):
        if value is not None and not EMAIL_PATTERN.match(value):
            raise ValueError("is not a valid email address")
        return value

    @field_validator("application_link", "company_website")
    @classmethod
    def check_link(cls, value):
        return None if value is None else _check_url(value)

    @field_validator("expiration_date")
    @classmethod
    def check_date(cls, value):
        if value is None:
            return None
        for fmt in DATE_FORMATS:
            try:
                return datetime.strptime(value, fmt).date().isoformat()
            except ValueError:
                continue
        raise ValueError("must be a date like 2026-12-31 or 31/12/2026")

    def expiry_date(self) -> date | None:
        return date.fromisoformat(self.expiration_date) if self.expiration_date else None

    def missing_fields(self) -> list[str]:
        """Names of useful fields that were not supplied."""
        checks = {
            "location": self.location,
            "work_mode": self.work_mode,
            "experience": self.experience,
            "skills": self.skills,
            "application_link or email": (
                self.application_link or self.application_email or self.recruiter_email
            ),
        }
        return [name for name, value in checks.items() if not value]
