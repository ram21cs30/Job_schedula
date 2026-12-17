"""Posting schedule rules. Edited from the dashboard, never hardcoded."""

import re
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, Field, field_validator

SCHEDULE_KEY = "schedule"
SLOT_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
DAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


class ScheduleSettings(BaseModel):
    timezone: str = "Asia/Kolkata"
    slots: list[str] = Field(default_factory=lambda: ["11:00", "16:00"])  # local HH:MM
    days: list[int] = Field(default_factory=lambda: [0, 1, 2, 3, 4])  # 0 = Monday
    max_posts_per_day: int = Field(default=2, ge=1, le=20)
    min_interval_minutes: int = Field(default=120, ge=0, le=1440)

    @field_validator("timezone")
    @classmethod
    def valid_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError(f"unknown timezone '{value}'") from exc
        return value

    @field_validator("slots", mode="before")
    @classmethod
    def valid_slots(cls, value):
        if isinstance(value, str):
            value = value.replace("\n", ",").split(",")
        slots = sorted({str(v).strip() for v in value if str(v).strip()})
        bad = [s for s in slots if not SLOT_RE.match(s)]
        if bad:
            raise ValueError(f"slots must look like 11:00 or 16:30, got {bad}")
        if not slots:
            raise ValueError("add at least one time slot")
        return slots

    @field_validator("days")
    @classmethod
    def valid_days(cls, value: list[int]) -> list[int]:
        if not value or any(d not in range(7) for d in value):
            raise ValueError("pick at least one day, numbered 0 (Monday) to 6 (Sunday)")
        return sorted(set(value))
