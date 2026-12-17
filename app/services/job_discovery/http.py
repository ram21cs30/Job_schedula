"""Polite HTTP: identifies itself, waits between calls, retries, and never leaks URLs with secrets."""

import logging
import time
from urllib.parse import urlsplit

import httpx

from app.services.job_discovery.base import SourceError
from app.utils.http_client import new_client

logger = logging.getLogger(__name__)

USER_AGENT = "JobSchedularBot/1.0 (personal recruitment content tool)"
MIN_DELAY_SECONDS = 1.0  # minimum gap between two calls to the same host

_last_call: dict[str, float] = {}
sleep = time.sleep  # tests replace this so they do not really wait


def safe_url(url: str) -> str:
    """Host and path only. Query strings can hold API keys."""
    parts = urlsplit(url)
    return f"{parts.netloc}{parts.path}"


def _wait_for_turn(host: str) -> None:
    gap = time.monotonic() - _last_call.get(host, 0.0)
    if gap < MIN_DELAY_SECONDS:
        sleep(MIN_DELAY_SECONDS - gap)
    _last_call[host] = time.monotonic()


def polite_get(
    url: str,
    *,
    params: dict | None = None,
    client: httpx.Client | None = None,
    retries: int = 3,
    timeout: float = 20.0,
) -> httpx.Response:
    """GET with a rate limit and retries on timeouts, 429 and 5xx. Raises SourceError."""
    host = urlsplit(url).netloc
    own_client = client is None
    client = client or new_client(follow_redirects=True)
    last_problem = "unknown problem"
    try:
        for attempt in range(1, retries + 1):
            _wait_for_turn(host)
            try:
                response = client.get(
                    url, params=params, timeout=timeout, headers={"User-Agent": USER_AGENT}
                )
            except httpx.TransportError as exc:
                last_problem = f"network error ({type(exc).__name__})"
            else:
                if response.status_code == 429 or response.status_code >= 500:
                    last_problem = f"server answered {response.status_code}"
                    if response.status_code == 429:
                        retry_after = response.headers.get("Retry-After", "")
                        sleep(min(int(retry_after), 60) if retry_after.isdigit() else 5)
                elif response.status_code >= 400:
                    raise SourceError(f"{safe_url(url)} answered {response.status_code}")
                else:
                    return response
            logger.warning("Attempt %s/%s failed for %s: %s", attempt, retries, safe_url(url), last_problem)
            if attempt < retries:
                sleep(2**attempt)
    finally:
        if own_client:
            client.close()
    raise SourceError(f"{safe_url(url)} failed after {retries} tries: {last_problem}")
