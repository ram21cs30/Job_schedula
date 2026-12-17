"""Switches for the automatic workflow. Everything risky is OFF by default."""

from pydantic import BaseModel, Field, field_validator

from app.database.models import PLATFORMS
from app.services.ai_content.styles import PER_JOB_STYLES

AUTOMATION_KEY = "automation"


class AutomationSettings(BaseModel):
    # Write drafts for new jobs by itself. Drafts still wait for you to approve them.
    auto_generate: bool = False
    drafts_per_run: int = Field(default=3, ge=1, le=20)
    platforms: list[str] = Field(default_factory=lambda: ["linkedin"])
    enabled_styles: list[str] = Field(default_factory=lambda: list(PER_JOB_STYLES))
    make_images: bool = True

    # After YOU approve a post, put it in the next free slot without another click.
    auto_schedule_approved: bool = True

    # Publishing without a human. Needs ALL of: auto_publish_enabled, approval not required,
    # a trusted source, and a post with no fact-check warnings at all.
    require_approval: bool = True
    auto_publish_enabled: bool = False
    trusted_sources: list[str] = Field(default_factory=list)

    @field_validator("platforms")
    @classmethod
    def known_platforms(cls, value: list[str]) -> list[str]:
        bad = [p for p in value if p not in PLATFORMS]
        if bad or not value:
            raise ValueError(f"choose at least one platform from {PLATFORMS}")
        return value

    @field_validator("enabled_styles")
    @classmethod
    def known_styles(cls, value: list[str]) -> list[str]:
        if not value or any(v not in PER_JOB_STYLES for v in value):
            raise ValueError(f"choose at least one style from {PER_JOB_STYLES}")
        return value

    @field_validator("trusted_sources", mode="before")
    @classmethod
    def split_sources(cls, value):
        if isinstance(value, str):
            value = value.replace("\n", ",").split(",")
        return [str(v).strip() for v in (value or []) if str(v).strip()]

    @property
    def can_auto_publish(self) -> bool:
        return self.auto_publish_enabled and not self.require_approval
