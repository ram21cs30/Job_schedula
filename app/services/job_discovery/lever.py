"""Lever public Postings API. One adapter per company.

Docs: https://github.com/lever/postings-api (public postings). We keep hostedUrl as the link.
"""

from datetime import UTC, datetime

import httpx

from app.services.job_discovery.base import JobSourceAdapter, RawJob, SourceError
from app.services.job_discovery.config import DiscoveryConfig
from app.services.job_discovery.http import polite_get

API = "https://api.lever.co/v0/postings"

WORK_MODES = {"remote": "remote", "hybrid": "hybrid", "on-site": "onsite", "onsite": "onsite"}


def format_salary(item: dict) -> str | None:
    salary = item.get("salaryRange")
    if not salary or not salary.get("min"):
        return None
    currency = salary.get("currency", "")
    interval = (salary.get("interval") or "").replace("per-", "per ")
    return f"{currency} {salary['min']:,} to {salary.get('max', salary['min']):,} {interval}".strip()


class LeverAdapter(JobSourceAdapter):
    source_type = "api"
    complete_listing = True

    def __init__(self, company: str, client: httpx.Client | None = None) -> None:
        self.company_slug = company.strip()
        self.name = f"Lever: {self.company_slug}"
        self.base_url = f"{API}/{self.company_slug}"
        self.client = client

    def fetch(self, config: DiscoveryConfig) -> list[RawJob]:
        response = polite_get(self.base_url, params={"mode": "json"}, client=self.client)
        try:
            items = response.json()
        except ValueError as exc:
            raise SourceError(f"{self.name}: answer was not valid JSON") from exc
        if not isinstance(items, list):
            raise SourceError(f"{self.name}: unexpected answer shape")

        jobs = []
        for item in items:
            categories = item.get("categories") or {}
            created = item.get("createdAt")
            jobs.append(
                RawJob(
                    external_id=f"{self.company_slug}:{item['id']}",
                    company=self.company_slug.replace("-", " ").title(),
                    title=item.get("text", ""),
                    location=categories.get("location"),
                    work_mode=WORK_MODES.get((item.get("workplaceType") or "").lower()),
                    experience=None,
                    salary=format_salary(item),
                    description=item.get("descriptionPlain"),
                    application_link=item.get("hostedUrl"),
                    posted_at=datetime.fromtimestamp(created / 1000, UTC) if created else None,
                )
            )
        return jobs
