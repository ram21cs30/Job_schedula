"""Helpers that make job data comparable (used for duplicate detection)."""

import hashlib
import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

TRACKING_PARAMS = {"fbclid", "gclid", "ref", "source", "src", "trk", "mc_cid", "mc_eid"}


def normalize_url(url: str | None) -> str | None:
    """Lowercase host, drop tracking params, fragment and trailing slash."""
    if not url or not url.strip():
        return None
    parts = urlsplit(url.strip())
    if not parts.netloc:
        return None
    query = [
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=True)
        if not k.lower().startswith("utm_") and k.lower() not in TRACKING_PARAMS
    ]
    path = parts.path.rstrip("/")
    return urlunsplit(
        (parts.scheme.lower() or "https", parts.netloc.lower(), path, urlencode(sorted(query)), "")
    )


def _clean(text: str | None) -> str:
    text = (text or "").lower()
    text = re.sub(r"[^a-z0-9\s]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def make_fingerprint(company: str, title: str, location: str | None) -> str:
    """Same company, title and location give the same fingerprint."""
    raw = f"{_clean(company)}|{_clean(title)}|{_clean(location)}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()
