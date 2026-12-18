"""Store the Canva login encrypted, and hand out a valid access token when needed.

Reuses the generic OAuthCredential table (provider='canva'). The Brand Templates posts are
filled into are kept in their own table (CanvaBrandTemplate): you can save several, and one
is picked at random per post for variety.
"""

import logging
import random
from dataclasses import dataclass, field
from datetime import datetime, timedelta

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models import CanvaBrandTemplate, OAuthCredential
from app.services.canva import crypto, oauth
from app.utils.timeutil import as_utc, now_utc

logger = logging.getLogger(__name__)

PROVIDER = "canva"
REFRESH_MARGIN = timedelta(minutes=5)


class NeedsReauthorization(Exception):
    """The saved login is missing or expired. Log in to Canva again from the Settings page."""


@dataclass
class ConnectionStatus:
    """Safe to show in the dashboard. It never contains a token."""

    connected: bool
    expired: bool = False
    expires_at: datetime | None = None
    has_refresh_token: bool = False
    brand_templates: list[CanvaBrandTemplate] = field(default_factory=list)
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
    row.expires_at = now + timedelta(seconds=tokens.expires_in) if tokens.expires_in else None
    row.scope = tokens.scope
    session.add(row)
    session.flush()
    logger.info("Canva login saved (expires %s)", row.expires_at)
    return row


def add_brand_template(session: Session, template_id: str, name: str | None = None) -> CanvaBrandTemplate:
    template_id = template_id.strip()
    if not template_id:
        raise ValueError("Paste the Brand Template id (from its Canva share link).")
    if get_credential(session) is None:
        raise NeedsReauthorization("Log in to Canva first.")
    row = session.scalar(select(CanvaBrandTemplate).where(CanvaBrandTemplate.template_id == template_id))
    if row is None:
        row = CanvaBrandTemplate(template_id=template_id)
        session.add(row)
    row.name = name or None
    session.flush()
    return row


def remove_brand_template(session: Session, template_id: str) -> bool:
    row = session.scalar(select(CanvaBrandTemplate).where(CanvaBrandTemplate.template_id == template_id))
    if row is None:
        return False
    session.delete(row)
    session.flush()
    return True


def list_brand_templates(session: Session) -> list[CanvaBrandTemplate]:
    return list(session.scalars(select(CanvaBrandTemplate).order_by(CanvaBrandTemplate.id)))


def pick_brand_template_id(session: Session) -> str | None:
    """One saved Brand Template id, chosen at random so repeated posts look different."""
    templates = list_brand_templates(session)
    return random.choice(templates).template_id if templates else None


def disconnect(session: Session) -> bool:
    row = get_credential(session)
    if row is None:
        return False
    session.delete(row)
    session.flush()
    logger.info("Canva login removed")
    return True


def connection_status(session: Session, now: datetime | None = None) -> ConnectionStatus:
    now = as_utc(now or now_utc())
    row = get_credential(session)
    if row is None:
        return ConnectionStatus(connected=False)
    expires = as_utc(row.expires_at) if row.expires_at else None
    expired = bool(expires and expires <= now)
    return ConnectionStatus(
        connected=not expired,
        expired=expired,
        expires_at=expires,
        has_refresh_token=bool(row.refresh_token_enc),
        brand_templates=list_brand_templates(session),
        scope=row.scope,
    )


def get_access_token(
    session: Session, now: datetime | None = None, client: httpx.Client | None = None
) -> str:
    """Return a usable access token, refreshing it when Canva allows that."""
    now = as_utc(now or now_utc())
    row = get_credential(session)
    if row is None:
        raise NeedsReauthorization("Not logged in to Canva.")

    expires = as_utc(row.expires_at) if row.expires_at else None
    if expires is None or expires - REFRESH_MARGIN > now:
        return crypto.decrypt(row.access_token_enc)

    if row.refresh_token_enc:
        try:
            tokens = oauth.refresh_access_token(crypto.decrypt(row.refresh_token_enc), client)
        except oauth.OAuthError as exc:
            raise NeedsReauthorization(f"Could not refresh the Canva login: {exc}") from exc
        save_tokens(session, tokens, now)
        return tokens.access_token
    raise NeedsReauthorization("The Canva login expired. Log in again from the Settings page.")
