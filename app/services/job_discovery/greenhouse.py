"""Greenhouse public Job Board API. One adapter per company board.

Docs: https://developers.greenhouse.io/job-board.html (public, meant for careers pages).
The link we keep is the company's own listing (absolute_url).
"""

from datetime import datetime

import httpx

from app.services.job_discovery.base import JobSourceAdapter, RawJob, SourceError
from app.services.job_discovery.config import DiscoveryConfig
from app.services.job_discovery.http import polite_get
from app.utils.text import html_to_text

API = "https://boards-api.greenhouse.io/v1/boards"


def parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


class GreenhouseAdapter(JobSourceAdapter):
    source_type = "api"
    complete_listing = True

    def __init__(self, board: str, client: httpx.Client | None = None) -> None:
        self.board = board.strip()
        self.name = f"Greenhouse: {self.board}"
        self.base_url = f"{API}/{self.board}/jobs"
        self.client = client

    def _company_name(self) -> str:
        try:
            data = polite_get(f"{API}/{self.board}", client=self.client).json()
            return data.get("name") or self.board.title()
        except (SourceError, ValueError):
            return self.board.title()

    def fetch(self, config: DiscoveryConfig) -> list[RawJob]:
        response = polite_get(self.base_url, params={"content": "true"}, client=self.client)
        try:
            items = response.json().get("jobs", [])
        except ValueError as exc:
            raise SourceError(f"{self.name}: answer was not valid JSON") from exc

        company = self._company_name()
        jobs = []
        for item in items:
            location = (item.get("location") or {}).get("name")
            jobs.append(
                RawJob(
                    external_id=f"{self.board}:{item['id']}",
                    company=company,
                    title=item.get("title", ""),
                    location=location,
                    work_mode="remote" if location and "remote" in location.lower() else None,
                    description=html_to_text(item.get("content")),
                    application_link=item.get("absolute_url"),
                    posted_at=parse_time(item.get("updated_at")),
                )
            )
        return jobs
