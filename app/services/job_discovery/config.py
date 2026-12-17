"""What to search for. Saved in the database and edited from the dashboard."""

from pydantic import BaseModel, Field, field_validator

DISCOVERY_KEY = "discovery"


class RssFeedConfig(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    url: str
    # Some feeds write the title as "Company: Job title". Turn this on for those.
    company_in_title: bool = False

    @field_validator("url")
    @classmethod
    def must_be_http(cls, value: str) -> str:
        if not value.startswith(("http://", "https://")):
            raise ValueError("feed url must start with http:// or https://")
        return value


class DiscoveryConfig(BaseModel):
    # Words that must appear in the job title or skills. Empty means accept every job.
    keywords: list[str] = Field(default_factory=list)
    # A job passes if its location contains one of these. Empty means accept every location.
    locations: list[str] = Field(default_factory=lambda: ["India"])
    # Words like junior, senior, lead. Empty means no experience filter.
    experience_levels: list[str] = Field(default_factory=list)

    # Company career boards on public job-board APIs. Add the board names you want.
    greenhouse_boards: list[str] = Field(default_factory=list)
    lever_companies: list[str] = Field(default_factory=list)
    rss_feeds: list[RssFeedConfig] = Field(default_factory=list)

    max_jobs_per_run: int = Field(default=50, ge=1, le=500)
    interval_hours: int = Field(default=6, ge=1, le=168)
    max_age_days: int = Field(default=30, ge=1, le=365)  # older jobs are marked expired
    repost_after_days: int = Field(default=45, ge=1, le=365)  # same job after this = repost
    verify_links: bool = True

    @field_validator(
        "keywords", "locations", "experience_levels", "greenhouse_boards", "lever_companies",
        mode="before",
    )  # fmt: skip
    @classmethod
    def clean_list(cls, value):
        if isinstance(value, str):
            value = value.replace("\n", ",").split(",")
        return [str(v).strip() for v in (value or []) if str(v).strip()]
