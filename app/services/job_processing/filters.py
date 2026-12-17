"""Decide whether a collected job matches what you asked for."""

import re

from app.models.job import JobData
from app.services.job_discovery.config import DiscoveryConfig


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9+#.]+", text.lower())


def matches_keywords(config: DiscoveryConfig, data: JobData) -> bool:
    """Each keyword needs all its words in the title or skills. Any one keyword is enough."""
    if not config.keywords:
        return True
    haystack = set(_words(data.title + " " + " ".join(data.skills)))
    return any(all(word in haystack for word in _words(keyword)) for keyword in config.keywords)


def matches_location(config: DiscoveryConfig, data: JobData) -> bool:
    if not config.locations or not data.location:
        return True  # no filter, or the job gives no location so we cannot judge
    where = data.location.lower()
    return any(place.lower() in where for place in config.locations)


def matches_experience(config: DiscoveryConfig, data: JobData) -> bool:
    if not config.experience_levels:
        return True
    text = " ".join(filter(None, [data.title, data.experience])).lower()
    return any(level.lower() in text for level in config.experience_levels)


def matches(config: DiscoveryConfig, data: JobData) -> bool:
    return (
        matches_keywords(config, data)
        and matches_location(config, data)
        and matches_experience(config, data)
    )
