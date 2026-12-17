"""Canva OAuth 2.0 with PKCE (3-legged, "Users sign in with Canva" app type).

Docs: https://www.canva.dev/docs/connect/authentication/
"""

import base64
import hashlib
import logging
from dataclasses import dataclass
from urllib.parse import urlencode

import httpx

from app.config import get_settings
from app.services.canva import crypto
from app.utils.http_client import new_client

logger = logging.getLogger(__name__)

AUTH_URL = "https://www.canva.com/api/oauth/authorize"
TOKEN_URL = "https://api.canva.com/rest/v1/oauth/token"


class OAuthError(Exception):
    """Login failed. The message never contains secrets."""


@dataclass
class TokenResponse:
    access_token: str
    expires_in: int  # seconds
    refresh_token: str | None = None
    scope: str | None = None


def is_configured() -> bool:
    settings = get_settings()
    return bool(settings.canva_client_id and settings.canva_client_secret)


def _challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode()).digest()
    return base64.urlsafe_b64encode(digest).decode().rstrip("=")


def authorization_url() -> str:
    """Build the login link. The PKCE verifier travels inside the signed 'state', so nothing
    needs to be stored server-side between this call and the callback."""
    settings = get_settings()
    if not is_configured():
        raise OAuthError("CANVA_CLIENT_ID and CANVA_CLIENT_SECRET are not set in .env.")
    verifier = crypto.new_pkce_verifier()
    query = urlencode(
        {
            "code_challenge": _challenge(verifier),
            "code_challenge_method": "s256",
            "scope": settings.canva_scopes,
            "response_type": "code",
            "client_id": settings.canva_client_id,
            "state": crypto.make_state(verifier),
            "redirect_uri": settings.canva_redirect_uri,
        }
    )
    return f"{AUTH_URL}?{query}"


def _token_request(form: dict, client: httpx.Client | None) -> TokenResponse:
    settings = get_settings()
    own = client is None
    client = client or new_client()
    try:
        response = client.post(
            TOKEN_URL, data=form, timeout=20.0,
            auth=(settings.canva_client_id, settings.canva_client_secret),
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )  # fmt: skip
    except httpx.HTTPError as exc:
        raise OAuthError(f"Could not reach Canva ({type(exc).__name__}).") from exc
    finally:
        if own:
            client.close()

    try:
        body = response.json()
    except ValueError:
        body = {}
    if response.status_code != 200 or "access_token" not in body:
        reason = str(body.get("error_description") or body.get("error") or response.status_code)[:200]
        raise OAuthError(f"Canva refused the login: {reason}")
    return TokenResponse(
        access_token=body["access_token"],
        expires_in=int(body.get("expires_in", 0)),
        refresh_token=body.get("refresh_token"),
        scope=body.get("scope"),
    )


def exchange_code(code: str, verifier: str, client: httpx.Client | None = None) -> TokenResponse:
    settings = get_settings()
    return _token_request(
        {
            "grant_type": "authorization_code",
            "code": code,
            "code_verifier": verifier,
            "redirect_uri": settings.canva_redirect_uri,
        },
        client,
    )


def refresh_access_token(refresh_token: str, client: httpx.Client | None = None) -> TokenResponse:
    return _token_request({"grant_type": "refresh_token", "refresh_token": refresh_token}, client)
