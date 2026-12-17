"""Optional password for the dashboard and the API.

Set DASHBOARD_PASSWORD in .env to turn it on. The browser app logs in once and then sends a signed,
expiring token. Scripts can send the password itself in the X-Password header.
"""

import hashlib
import hmac
import time

from fastapi import Header, HTTPException

from app.config import get_settings

SESSION_TTL_SECONDS = 12 * 3600


def password_required() -> bool:
    return bool(get_settings().dashboard_password)


def _key() -> bytes:
    settings = get_settings()
    return hashlib.sha256(f"session:{settings.dashboard_password}:{settings.token_encryption_key}".encode()).digest()


def _sign(payload: str) -> str:
    return hmac.new(_key(), payload.encode(), hashlib.sha256).hexdigest()


def password_ok(candidate: str | None) -> bool:
    expected = get_settings().dashboard_password
    return bool(expected) and candidate is not None and hmac.compare_digest(candidate.encode(), expected.encode())


def make_token(now: float | None = None) -> str:
    issued = str(int(now if now is not None else time.time()))
    return f"{issued}.{_sign(issued)}"


def token_ok(token: str | None, now: float | None = None) -> bool:
    if not token or "." not in token or not password_required():
        return False
    issued, signature = token.split(".", 1)
    if not issued.isdigit() or not hmac.compare_digest(signature, _sign(issued)):
        return False
    return (now if now is not None else time.time()) - int(issued) <= SESSION_TTL_SECONDS


def is_authenticated(authorization: str | None, x_password: str | None) -> bool:
    if not password_required():
        return True
    bearer = authorization.removeprefix("Bearer ").strip() if authorization else None
    return token_ok(bearer) or password_ok(x_password)


def auth_guard(
    authorization: str | None = Header(default=None), x_password: str | None = Header(default=None)
) -> None:
    """Use on every route that reads or changes data."""
    if not is_authenticated(authorization, x_password):
        raise HTTPException(status_code=401, detail="Please sign in.")


write_guard = auth_guard  # old name, kept for the job endpoints
