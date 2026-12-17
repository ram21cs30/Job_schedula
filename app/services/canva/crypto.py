"""Encrypt secrets stored in the database, and carry the PKCE code_verifier through the OAuth redirect.

Separate from app.services.linkedin.crypto so each provider stays self-contained, but the same
TOKEN_ENCRYPTION_KEY and Fernet scheme is reused.
"""

import json
import secrets

from cryptography.fernet import Fernet, InvalidToken

from app.config import get_settings

PURPOSE = "canva-oauth"


class EncryptionNotConfigured(Exception):
    """TOKEN_ENCRYPTION_KEY is missing or invalid."""


def _fernet(key: str | None = None) -> Fernet:
    key = key if key is not None else get_settings().token_encryption_key
    if not key:
        raise EncryptionNotConfigured(
            "TOKEN_ENCRYPTION_KEY is not set. Run 'python scripts/generate_key.py' and put the line in .env."
        )
    try:
        return Fernet(key.encode())
    except (ValueError, TypeError) as exc:
        raise EncryptionNotConfigured("TOKEN_ENCRYPTION_KEY is not a valid key.") from exc


def encrypt(value: str, key: str | None = None) -> str:
    return _fernet(key).encrypt(value.encode()).decode()


def decrypt(token: str, key: str | None = None) -> str:
    try:
        return _fernet(key).decrypt(token.encode()).decode()
    except InvalidToken as exc:
        raise EncryptionNotConfigured(
            "Stored token cannot be decrypted (the key changed). Log in to Canva again."
        ) from exc


def new_pkce_verifier() -> str:
    """A high-entropy, URL-safe string, as Canva's PKCE flow requires."""
    return secrets.token_urlsafe(64)[:128]


def make_state(verifier: str, key: str | None = None) -> str:
    """A signed, expiring value for the OAuth 'state' check. Also carries the PKCE verifier,
    so nothing needs to be kept in a server-side session between /login and /callback."""
    return encrypt(json.dumps({"p": PURPOSE, "v": verifier}), key)


def check_state(state: str, key: str | None = None, ttl_seconds: int = 600) -> str | None:
    """Return the PKCE verifier if the state is genuine and not expired, else None."""
    try:
        raw = _fernet(key).decrypt(state.encode(), ttl=ttl_seconds)
        payload = json.loads(raw)
    except (InvalidToken, EncryptionNotConfigured, ValueError):
        return None
    if payload.get("p") != PURPOSE:
        return None
    return payload.get("v")
