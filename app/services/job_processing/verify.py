"""Check that a job link still works. Only public web addresses are ever contacted."""

import ipaddress
import logging
import socket
from urllib.parse import urljoin, urlsplit

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models import Job, utc_now
from app.services.job_discovery.http import USER_AGENT, _wait_for_turn
from app.utils.http_client import new_client

logger = logging.getLogger(__name__)

MAX_REDIRECTS = 3


def is_public_url(url: str) -> bool:
    """False for localhost, private networks and anything that does not resolve.

    Job links come from third-party feeds. This stops a bad link from making this
    computer call something on your own network.
    """
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return False
    try:
        addresses = {info[4][0] for info in socket.getaddrinfo(parts.hostname, None)}
    except OSError:
        return False
    return bool(addresses) and all(
        ipaddress.ip_address(addr).is_global for addr in addresses
    )


def check_link(url: str, client: httpx.Client | None = None) -> str:
    """Return 'verified', 'failed' (page gone) or 'unknown' (could not tell)."""
    own_client = client is None
    client = client or new_client(follow_redirects=False)
    try:
        current = url
        for _ in range(MAX_REDIRECTS + 1):
            if not is_public_url(current):
                return "unknown"
            _wait_for_turn(urlsplit(current).netloc)
            try:
                response = client.get(
                    current, timeout=15.0, headers={"User-Agent": USER_AGENT}
                )
            except httpx.HTTPError:
                return "unknown"
            if response.is_redirect and "location" in response.headers:
                current = urljoin(current, response.headers["location"])
                continue
            if response.status_code in (404, 410):
                return "failed"
            return "verified" if response.status_code < 400 else "unknown"
        return "unknown"
    finally:
        if own_client:
            client.close()


def verify_jobs(session: Session, limit: int = 20, client: httpx.Client | None = None) -> dict:
    """Check some unverified jobs. A dead link marks the job expired."""
    jobs = session.scalars(
        select(Job)
        .where(
            Job.verification_status == "unverified",
            Job.status.in_(("new", "reviewed")),
            Job.application_link.is_not(None),
        )
        .order_by(Job.updated_at)  # jobs we could not check last time go to the back
        .limit(limit)
    )
    counts = {"verified": 0, "failed": 0, "unknown": 0}
    for job in list(jobs):
        result = check_link(job.application_link, client)
        counts[result] += 1
        if result == "unknown":
            job.updated_at = utc_now()
        elif result == "verified":
            job.verification_status = "verified"
        elif result == "failed":
            job.verification_status = "failed"
            job.status = "expired"
            logger.info("Link is gone, job id=%s marked expired", job.id)
    session.flush()
    return counts
