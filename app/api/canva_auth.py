"""Canva login flow (opened in the browser). The status and disconnect calls live in settings_api.py.

Start:     http://127.0.0.1:8000/auth/canva/login
Callback:  the redirect URL you registered in the Canva developer portal (same value as
           CANVA_REDIRECT_URI in .env).
"""

import html
import logging

from fastapi import APIRouter, Depends
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import Engine

from app.database.session import get_engine, get_session
from app.services.canva import credentials, crypto, oauth

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/auth/canva", tags=["canva"])

BACK = "/settings?tab=canva"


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
        return RedirectResponse(oauth.authorization_url())
    except (oauth.OAuthError, crypto.EncryptionNotConfigured) as exc:
        return _page("Cannot start the Canva login", str(exc), 400)


@router.get("/callback")
def callback(
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
    error_description: str | None = None,
    engine: Engine = Depends(get_engine),
):
    if error:
        return _page("Canva login was not completed", (error_description or error)[:200], 400)
    verifier = crypto.check_state(state) if state else None
    if not code or not verifier:
        return _page("Login rejected", "The login link is invalid or expired. Start again from Settings.", 400)

    try:
        tokens = oauth.exchange_code(code, verifier)
        with get_session(engine) as session:
            credentials.save_tokens(session, tokens)
    except (oauth.OAuthError, crypto.EncryptionNotConfigured) as exc:
        return _page("Login failed", str(exc), 400)
    return _page("Canva connected", "Now paste your Brand Template id in Settings. Taking you back...")
