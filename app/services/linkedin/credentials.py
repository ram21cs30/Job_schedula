"""Store LinkedIn login tokens encrypted, and hand out a valid access token when needed."""

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database.models import OAuthCredential
from app.services.linkedin import crypto, oauth
from app.utils.timeutil import as_utc, now_utc

logger = logging.getLogger(__name__)

PROVIDER = "linkedin"
REFRESH_MARGIN = timedelta(minutes=5)


class NeedsReauthorization(Exception):
    """The saved login is missing or expired. Log in to LinkedIn again from the Settings page."""


@dataclass
class ConnectionStatus:
    """Safe to show in the dashboard. It never contains a token."""

    connected: bool
    expired: bool = False
    expires_at: datetime | None = None
    days_left: int | None = None
    has_refresh_token: bool = False
    organization_id: str | None = None
    organization_name: str | None = None
    scope: str | None = None


def get_credential(session: Session) -> OAuthCredential | None:
    return session.scalar(select(OAuthCredential).where(OAuthCredential.provider == PROVIDER))


def save_tokens(
    session: Session, tokens: oauth.TokenResponse, now: datetime | None = None
) -> OAuthCredential:
    now = as_utc(now or now_utc())
    row = get_credential(session) or OAuthCredential(provider=PROVIDER)
    row.access_token_enc = crypto.encrypt(tokens.access_token)
    if tokens.refresh_token:
        row.refresh_token_enc = crypto.encrypt(tokens.refresh_token)
        row.refresh_expires_at = (
            now + timedelta(seconds=int(tokens.refresh_expires_in)) if tokens.refresh_expires_in else None
        )
    row.expires_at = now + timedelta(seconds=tokens.expires_in) if tokens.expires_in else None
    row.scope = tokens.scope
    session.add(row)
    session.flush()
    logger.info("LinkedIn login saved (expires %s)", row.expires_at)
    return row


def set_organization(session: Session, org_id: str, name: str | None = None) -> OAuthCredential:
    org_id = org_id.strip()
    if not org_id.isdigit():
        raise ValueError("The organization id is a number, for example 12345678.")
    row = get_credential(session)
    if row is None:
        raise NeedsReauthorization("Log in to LinkedIn first.")
    row.organization_id, row.organization_name = org_id, (name or None)
    session.flush()
    return row


def organization_id(session: Session) -> str | None:
    """The Page to post as. A value in .env wins over the saved one."""
    env_value = get_settings().linkedin_organization_id.strip()
    if env_value:
        return env_value
    row = get_credential(session)
    return row.organization_id if row else None


def disconnect(session: Session) -> bool:
    row = get_credential(session)
    if row is None:
        return False
    session.delete(row)
    session.flush()
    logger.info("LinkedIn login removed")
    return True


def connection_status(session: Session, now: datetime | None = None) -> ConnectionStatus:
    now = as_utc(now or now_utc())
    row = get_credential(session)
    if row is None:
        return ConnectionStatus(connected=False, organization_id=organization_id(session))
    expires = as_utc(row.expires_at) if row.expires_at else None
    expired = bool(expires and expires <= now)
    return ConnectionStatus(
        connected=not expired,
        expired=expired,
        expires_at=expires,
        days_left=None if expires is None else max((expires - now).days, 0),
        has_refresh_token=bool(row.refresh_token_enc),
        organization_id=organization_id(session),
        organization_name=row.organization_name,
        scope=row.scope,
    )


def get_access_token(
    session: Session, now: datetime | None = None, client: httpx.Client | None = None
) -> str:
    """Return a usable access token, refreshing it when LinkedIn allows that."""
    now = as_utc(now or now_utc())
    row = get_credential(session)
    if row is None:
        raise NeedsReauthorization("Not logged in to LinkedIn.")

    expires = as_utc(row.expires_at) if row.expires_at else None
    if expires is None or expires - REFRESH_MARGIN > now:
        return crypto.decrypt(row.access_token_enc)

    if row.refresh_token_enc and (
        row.refresh_expires_at is None or as_utc(row.refresh_expires_at) > now
    ):
        try:
            tokens = oauth.refresh_access_token(crypto.decrypt(row.refresh_token_enc), client)
        except oauth.OAuthError as exc:
            raise NeedsReauthorization(f"Could not refresh the LinkedIn login: {exc}") from exc
        save_tokens(session, tokens, now)
        return tokens.access_token
    raise NeedsReauthorization("The LinkedIn login expired. Log in again from the Settings page.")
