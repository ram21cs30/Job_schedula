"""Fetch real post numbers from LinkedIn. Nothing is estimated or filled in."""

import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta

import httpx
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database.models import PostAnalytics, PublishedPost
from app.database.session import get_session
from app.services.linkedin import credentials
from app.services.linkedin.client import LinkedInAPIError, LinkedInClient
from app.services.linkedin.crypto import EncryptionNotConfigured
from app.utils.timeutil import as_utc, now_utc

logger = logging.getLogger(__name__)

BATCH = 10
LOOKBACK_DAYS = 90


@dataclass
class CollectResult:
    checked: int = 0
    saved: int = 0
    no_data: int = 0  # LinkedIn returned nothing for these posts
    skipped_reason: str | None = None
    errors: list[str] = field(default_factory=list)


def _int(value) -> int | None:
    return int(value) if isinstance(value, (int, float)) else None


def record_snapshot(session: Session, published_id: int, stats: dict, now: datetime | None = None) -> PostAnalytics:
    row = PostAnalytics(
        published_id=published_id,
        fetched_at=as_utc(now or now_utc()),
        impressions=_int(stats.get("impressionCount")),
        unique_impressions=_int(stats.get("uniqueImpressionsCount")),
        clicks=_int(stats.get("clickCount")),
        reactions=_int(stats.get("likeCount")),
        comments=_int(stats.get("commentCount")),
        shares=_int(stats.get("shareCount")),
        engagement=float(stats["engagement"]) if isinstance(stats.get("engagement"), (int, float)) else None,
        source="api",
    )
    session.add(row)
    session.flush()
    return row


def add_manual_metrics(
    session: Session, published_id: int, *, impressions: int | None = None, clicks: int | None = None,
    reactions: int | None = None, comments: int | None = None, shares: int | None = None,
) -> PostAnalytics:
    """Numbers you read from LinkedIn yourself (for posts published by hand). Marked 'manual'."""
    if session.get(PublishedPost, published_id) is None:
        raise LookupError(f"Published post {published_id} not found")
    values = dict(impressions=impressions, clicks=clicks, reactions=reactions, comments=comments, shares=shares)
    if any(v is not None and v < 0 for v in values.values()):
        raise ValueError("Numbers cannot be negative.")
    row = PostAnalytics(published_id=published_id, source="manual", fetched_at=now_utc(), **values)
    session.add(row)
    session.flush()
    return row


def collect_metrics(
    engine: Engine, http_client: httpx.Client | None = None, now: datetime | None = None
) -> CollectResult:
    """Fetch numbers for recent API-published LinkedIn posts and save a snapshot of each."""
    now = as_utc(now or now_utc())
    result = CollectResult()

    with get_session(engine) as session:
        try:
            token = credentials.get_access_token(session, now, http_client)
        except (credentials.NeedsReauthorization, EncryptionNotConfigured) as exc:
            result.skipped_reason = str(exc)
            return result
        org_id = credentials.organization_id(session)
        if not org_id:
            result.skipped_reason = "No LinkedIn Page is selected."
            return result
        targets = {
            row.id: row.external_id
            for row in session.scalars(
                select(PublishedPost).where(
                    PublishedPost.platform == "linkedin",
                    PublishedPost.method == "api",
                    PublishedPost.external_id.is_not(None),
                    PublishedPost.published_at >= now - timedelta(days=LOOKBACK_DAYS),
                )
            )
        }

    client = LinkedInClient(token, get_settings().linkedin_api_version, http_client)
    ids = list(targets)
    for start in range(0, len(ids), BATCH):
        chunk = ids[start : start + BATCH]
        try:
            stats = client.get_share_statistics(org_id, [targets[i] for i in chunk])
        except LinkedInAPIError as exc:
            result.errors.append(str(exc))
            break  # the same permission problem would repeat for every batch
        with get_session(engine) as session:
            for published_id in chunk:
                result.checked += 1
                found = stats.get(targets[published_id])
                if found is None:
                    result.no_data += 1
                    continue
                record_snapshot(session, published_id, found, now)
                result.saved += 1
    logger.info("Analytics: %s", result)
    return result
