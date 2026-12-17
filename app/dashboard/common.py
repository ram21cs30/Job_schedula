"""Shared helpers for every dashboard page.

Design: flat style, blue primary (#0369A1), green accent (#16A34A), Fira Sans, Material icons
(no emoji), 4.5:1 text contrast, visible focus (Streamlit default), 150 ms transitions.
"""

import hmac
import html
import logging
import time
from contextlib import contextmanager
from datetime import datetime

import streamlit as st
from pydantic import ValidationError
from sqlalchemy import Engine

from app.config import get_settings
from app.database.session import get_engine, get_session, init_db
from app.database.settings_store import load_settings
from app.services.ai_content.base import AIProviderError
from app.services.ai_content.posts import PostError
from app.services.linkedin.credentials import NeedsReauthorization
from app.services.linkedin.crypto import EncryptionNotConfigured
from app.services.linkedin.oauth import OAuthError
from app.services.job_processing.manual import ConfirmationRequired, JobProtectedError
from app.services.scheduling.settings import SCHEDULE_KEY, ScheduleSettings
from app.utils.timeutil import fmt_local

logger = logging.getLogger(__name__)

ENGINE_OVERRIDE: Engine | None = None  # tests put a temporary database here

KNOWN_ERRORS = (
    PostError, ValueError, LookupError, ConfirmationRequired, JobProtectedError,
    NeedsReauthorization, EncryptionNotConfigured, OAuthError, AIProviderError,
)  # fmt: skip

CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Fira+Sans:wght@400;500;600;700&display=swap');
html, body, [class*="st-"], .stMarkdown, button, input, textarea { font-family: 'Fira Sans', 'Segoe UI', sans-serif; }
.block-container { padding-top: 2rem; padding-bottom: 3rem; max-width: 1200px; }
h1, h2, h3 { letter-spacing: -0.01em; }
.badge { display:inline-block; padding: 2px 10px; border-radius: 999px; font-size: 0.8rem; font-weight: 600; line-height: 1.5; }
.badge.ok { background:#DCFCE7; color:#14532D; } .badge.warn { background:#FEF3C7; color:#78350F; }
.badge.bad { background:#FEE2E2; color:#7F1D1D; } .badge.info { background:#E0F2FE; color:#0C4A6E; }
.badge.mute { background:#E2E8F0; color:#334155; }
.subtle { color:#475569; font-size:0.95rem; margin-top:-0.5rem; }
.stButton > button, .stDownloadButton > button, a[data-testid="stLinkButton"] { transition: background-color 150ms ease, border-color 150ms ease; cursor: pointer; }
@media (prefers-reduced-motion: reduce) { * { transition: none !important; animation: none !important; } }
</style>
"""

BADGE_KIND = {
    "published": "ok", "approved": "ok", "verified": "ok", "success": "ok", "posted": "ok",
    "scheduled": "info", "new": "info", "pending_approval": "warn", "pending": "warn",
    "reviewed": "info", "publishing": "info", "generated": "info", "draft": "mute",
    "failed": "bad", "rejected": "bad", "error": "bad", "expired": "mute", "cancelled": "mute",
    "duplicate": "warn", "unverified": "mute",
}  # fmt: skip


def engine() -> Engine:
    return ENGINE_OVERRIDE or _default_engine()


@st.cache_resource
def _default_engine() -> Engine:
    eng = get_engine()
    init_db(eng)  # adds missing tables only
    return eng


@contextmanager
def db():
    with get_session(engine()) as session:
        yield session


def schedule_settings() -> ScheduleSettings:
    with db() as session:
        return load_settings(session, SCHEDULE_KEY, ScheduleSettings)


def local(value: datetime | None, pattern: str = "%d %b %Y, %I:%M %p") -> str:
    return fmt_local(value, schedule_settings().timezone, pattern)


def badge(text: str, kind: str | None = None) -> str:
    """HTML for a small status label. The text is always escaped."""
    kind = kind or BADGE_KIND.get(text, "mute")
    return f'<span class="badge {kind}">{html.escape(text.replace("_", " "))}</span>'


def header(title: str, subtitle: str = "") -> None:
    st.title(title)
    if subtitle:
        st.markdown(f'<p class="subtle">{html.escape(subtitle)}</p>', unsafe_allow_html=True)


def inject_css() -> None:
    st.markdown(CSS, unsafe_allow_html=True)


def explain(exc: Exception) -> str:
    if isinstance(exc, ValidationError):
        lines = []
        for item in exc.errors():
            where = ".".join(str(p) for p in item["loc"]) or "input"
            lines.append(f"**{where}**: {item['msg'].removeprefix('Value error, ')}")
        return "\n\n".join(lines)
    return str(exc)


def act(fn, success: str | None = None):
    """Run an action. Known problems are shown plainly. Surprises are logged, not shown in detail."""
    try:
        result = fn()
    except ValidationError as exc:
        st.error(explain(exc), icon=":material/error:")
    except KNOWN_ERRORS as exc:
        st.error(explain(exc), icon=":material/error:")
    except Exception:
        logger.exception("Dashboard action failed")
        st.error("Something went wrong. Details are in logs/app.log.", icon=":material/error:")
    else:
        if success:
            st.toast(success, icon=":material/check_circle:")
        return result
    return None


def require_login() -> None:
    """Ask for DASHBOARD_PASSWORD when one is set. Slows down repeated wrong guesses."""
    expected = get_settings().dashboard_password
    if not expected or st.session_state.get("authed"):
        return
    st.title("Sign in")
    with st.form("login"):
        password = st.text_input("Dashboard password", type="password")
        if st.form_submit_button("Sign in", type="primary"):
            if hmac.compare_digest(password.encode(), expected.encode()):
                st.session_state["authed"] = True
                st.rerun()
            time.sleep(1.5)
            st.error("Wrong password.")
    st.stop()
