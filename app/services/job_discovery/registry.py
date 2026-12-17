"""Build the list of source adapters from the saved configuration."""

import httpx

from app.services.job_discovery.base import JobSourceAdapter
from app.services.job_discovery.config import DiscoveryConfig
from app.services.job_discovery.greenhouse import GreenhouseAdapter
from app.services.job_discovery.lever import LeverAdapter
from app.services.job_discovery.rss import RssAdapter


def build_adapters(
    config: DiscoveryConfig, client: httpx.Client | None = None
) -> list[JobSourceAdapter]:
    adapters: list[JobSourceAdapter] = []
    adapters += [GreenhouseAdapter(board, client) for board in config.greenhouse_boards]
    adapters += [LeverAdapter(company, client) for company in config.lever_companies]
    adapters += [RssAdapter(feed, client) for feed in config.rss_feeds]
    return adapters
