"""Generic RSS or Atom job feed. You choose the feed, so you must check that its terms allow this use."""

from datetime import UTC, datetime
from time import mktime

import feedparser
import httpx

from app.services.job_discovery.base import JobSourceAdapter, RawJob, SourceError
from app.services.job_discovery.config import DiscoveryConfig, RssFeedConfig
from app.services.job_discovery.http import polite_get
from app.utils.text import html_to_text


class RssAdapter(JobSourceAdapter):
    source_type = "rss"

    def __init__(self, feed: RssFeedConfig, client: httpx.Client | None = None) -> None:
        self.feed = feed
        self.name = f"RSS: {feed.name}"
        self.base_url = feed.url
        self.client = client

    def fetch(self, config: DiscoveryConfig) -> list[RawJob]:
        response = polite_get(self.feed.url, client=self.client)
        parsed = feedparser.parse(response.content)
        if parsed.bozo and not parsed.entries:
            raise SourceError(f"{self.name}: not a readable feed")

        jobs = []
        for entry in parsed.entries:
            link = entry.get("link")
            title = (entry.get("title") or "").strip()
            company = (entry.get("author") or self.feed.name).strip()
            if self.feed.company_in_title and ":" in title:
                company, title = (part.strip() for part in title.split(":", 1))
            published = entry.get("published_parsed")
            jobs.append(
                RawJob(
                    external_id=entry.get("id") or link or title,
                    company=company,
                    title=title,
                    description=html_to_text(entry.get("summary")),
                    application_link=link,
                    posted_at=(
                        datetime.fromtimestamp(mktime(published), UTC) if published else None
                    ),
                )
            )
        return jobs
