"""LinkedIn login flow (opened in the browser). The status and disconnect calls live in settings_api.py.

Start:     http://127.0.0.1:8000/auth/linkedin/login
Callback:  the redirect URL you registered in the LinkedIn developer portal.
"""

import html
import logging

from fastapi import APIRouter, Depends
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import Engine

from app.config import get_settings
from app.database.session import get_engine, get_session
from app.services.linkedin import credentials, crypto, oauth
from app.services.linkedin.client import LinkedInAPIError, LinkedInClient

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/auth/linkedin", tags=["linkedin"])

BACK = "/settings?tab=linkedin"


def _page(title: str, message: str, status_code: int = 200, back: bool = True) -> HTMLResponse:
    refresh = f"<meta http-equiv='refresh' content='3;url={BACK}'>" if back and status_code == 200 else ""
    body = (
        f"<!doctype html><meta charset='utf-8'>{refresh}<meta name='viewport' content='width=device-width,initial-scale=1'>"
        "<body style=\"font-family:Segoe UI,Arial,sans-serif;max-width:560px;margin:15vh auto;padding:0 16px;color:#0c4a6e\">"
        f"<h1>{html.escape(title)}</h1><p>{html.escape(message)}</p>"
        f"<p><a href='{BACK}'>Back to Settings</a></p></body>"
    )
    return HTMLResponse(body, status_code=status_code)


@router.get("/login")
def login():
    try:
        return RedirectResponse(oauth.authorization_url(crypto.make_state()))
    except (oauth.OAuthError, crypto.EncryptionNotConfigured) as exc:
        return _page("Cannot start the LinkedIn login", str(exc), 400)


@router.get("/callback")
def callback(
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
    error_description: str | None = None,
    engine: Engine = Depends(get_engine),
):
    if error:
        return _page("LinkedIn login was not completed", (error_description or error)[:200], 400)
    if not code or not state or not crypto.check_state(state):
        return _page("Login rejected", "The login link is invalid or expired. Start again from Settings.", 400)

    try:
        tokens = oauth.exchange_code(code)
        with get_session(engine) as session:
            credentials.save_tokens(session, tokens)
            org_ids: list[str] = []
            try:
                org_ids = LinkedInClient(tokens.access_token, get_settings().linkedin_api_version).list_admin_organizations()
            except LinkedInAPIError as exc:
                logger.warning("Could not list Pages: %s", exc)
            note = "Choose your Page in Settings."
            if len(org_ids) == 1:
                credentials.set_organization(session, org_ids[0])
                note = f"Page {org_ids[0]} was selected automatically."
            elif len(org_ids) > 1:
                note = f"You administer {len(org_ids)} Pages. Choose one in Settings."
    except (oauth.OAuthError, crypto.EncryptionNotConfigured) as exc:
        return _page("Login failed", str(exc), 400)
    return _page("LinkedIn connected", f"{note} Taking you back to Settings...")
