"""LinkedIn OAuth 2.0 (3-legged authorization code flow).

Docs: https://learn.microsoft.com/en-us/linkedin/shared/authentication/authorization-code-flow
"""

import logging
from dataclasses import dataclass
from urllib.parse import urlencode

import httpx

from app.config import get_settings
from app.utils.http_client import new_client

logger = logging.getLogger(__name__)

AUTH_URL = "https://www.linkedin.com/oauth/v2/authorization"
TOKEN_URL = "https://www.linkedin.com/oauth/v2/accessToken"


class OAuthError(Exception):
    """Login failed. The message never contains secrets."""


@dataclass
class TokenResponse:
    access_token: str
    expires_in: int  # seconds, LinkedIn issues 60-day access tokens
    refresh_token: str | None = None
    refresh_expires_in: int | None = None
    scope: str | None = None


def is_configured() -> bool:
    settings = get_settings()
    return bool(settings.linkedin_client_id and settings.linkedin_client_secret)


def authorization_url(state: str) -> str:
    settings = get_settings()
    if not is_configured():
        raise OAuthError("LINKEDIN_CLIENT_ID and LINKEDIN_CLIENT_SECRET are not set in .env.")
    query = urlencode(
        {
            "response_type": "code",
            "client_id": settings.linkedin_client_id,
            "redirect_uri": settings.linkedin_redirect_uri,
            "state": state,
            "scope": settings.linkedin_scopes,
        }
    )
    return f"{AUTH_URL}?{query}"


def _token_request(form: dict, client: httpx.Client | None) -> TokenResponse:
    own = client is None
    client = client or new_client()
    try:
        response = client.post(
            TOKEN_URL, data=form, timeout=20.0,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )  # fmt: skip
    except httpx.HTTPError as exc:
        raise OAuthError(f"Could not reach LinkedIn ({type(exc).__name__}).") from exc
    finally:
        if own:
            client.close()

    try:
        body = response.json()
    except ValueError:
        body = {}
    if response.status_code != 200 or "access_token" not in body:
        reason = str(body.get("error_description") or body.get("error") or response.status_code)[:200]
        raise OAuthError(f"LinkedIn refused the login: {reason}")
    return TokenResponse(
        access_token=body["access_token"],
        expires_in=int(body.get("expires_in", 0)),
        refresh_token=body.get("refresh_token"),
        refresh_expires_in=body.get("refresh_token_expires_in"),
        scope=body.get("scope"),
    )


def exchange_code(code: str, client: httpx.Client | None = None) -> TokenResponse:
    settings = get_settings()
    return _token_request(
        {
            "grant_type": "authorization_code",
            "code": code,
            "client_id": settings.linkedin_client_id,
            "client_secret": settings.linkedin_client_secret,
            "redirect_uri": settings.linkedin_redirect_uri,
        },
        client,
    )


def refresh_access_token(refresh_token: str, client: httpx.Client | None = None) -> TokenResponse:
    settings = get_settings()
    return _token_request(
        {
            "grant_type": "refresh_token",
            "refresh_token": refresh_token,
            "client_id": settings.linkedin_client_id,
            "client_secret": settings.linkedin_client_secret,
        },
        client,
    )
