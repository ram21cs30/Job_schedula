"""Common shape for every job source. One adapter per source, so one failure stays isolated."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime

from app.services.job_discovery.config import DiscoveryConfig


class SourceError(Exception):
    """A source could not be read. The message never contains secrets or query strings."""


@dataclass
class RawJob:
    """A job as a source gives it, before validation."""

    external_id: str
    company: str
    title: str
    location: str | None = None
    work_mode: str | None = None
    experience: str | None = None
    salary: str | None = None
    skills: list[str] = field(default_factory=list)
    description: str | None = None
    application_link: str | None = None
    company_website: str | None = None
    posted_at: datetime | None = None


class JobSourceAdapter(ABC):
    name: str  # unique, shown in the dashboard
    source_type: str  # one of SOURCE_TYPES
    base_url: str | None = None
    min_interval_minutes: int = 60  # do not call the source more often than this
    # True when fetch() returns every open job. Jobs missing from the next fetch are then
    # marked expired. Keep False for feeds that only show the latest items.
    complete_listing: bool = False

    @abstractmethod
    def fetch(self, config: DiscoveryConfig) -> list[RawJob]:
        """Return the jobs currently listed. Raise SourceError on failure."""
