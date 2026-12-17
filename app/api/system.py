"""Login, overview, discovery and maintenance endpoints."""

from functools import lru_cache

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import Engine, func, select

from app.api import security
from app.api.security import auth_guard
from app.database.models import GeneratedPost, Job, PublishedPost, ScheduledPost
from app.database.session import get_engine, get_session
from app.database.settings_store import load_settings
from app.services import heartbeat, maintenance
from app.services.ai_content.settings import installed_ollama_models
from app.services.job_discovery.config import DISCOVERY_KEY, DiscoveryConfig
from app.services.job_processing import pipeline
from app.services.linkedin import credentials, oauth
from app.services.media.cards import chromium_available
from app.services.publishers.registry import build_publishers
from app.services.publishers.telegram import TelegramPublisher
from app.services.scheduling import queue
from app.utils.timeutil import as_utc, now_utc

public = APIRouter(prefix="/api/auth", tags=["auth"])
router = APIRouter(prefix="/api", tags=["system"], dependencies=[Depends(auth_guard)])

_chromium_ready = lru_cache(maxsize=1)(chromium_available)  # starting the check is slow, so remember it


class LoginBody(BaseModel):
    password: str


class PruneBody(BaseModel):
    days: int = Field(default=90, ge=7, le=3650)


@public.get("/status")
def auth_status(authorization: str | None = Header(default=None), x_password: str | None = Header(default=None)):
    """Tells the app whether a password is needed and whether this browser is already signed in."""
    return {
        "password_required": security.password_required(),
        "authenticated": security.is_authenticated(authorization, x_password),
    }


@public.post("/login")
def login(body: LoginBody):
    if not security.password_required():
        return {"token": "", "expires_in": 0}
    if not security.password_ok(body.password):
        raise HTTPException(status_code=401, detail="Wrong password.")
    return {"token": security.make_token(), "expires_in": security.SESSION_TTL_SECONDS}


def _count(session, model, *where) -> int:
    return session.scalar(select(func.count()).select_from(model).where(*where)) or 0


@router.get("/overview")
def overview(engine: Engine = Depends(get_engine)):
    now = now_utc()
    publishers = {name: p.is_configured() for name, p in build_publishers(engine).items()}
    models = installed_ollama_models(timeout=1.5)
    with get_session(engine) as s:
        counts = {
            "jobs_total": _count(s, Job),
            "jobs_new": _count(s, Job, Job.status == "new"),
            "posts_generated": _count(s, GeneratedPost),
            "pending_approval": _count(s, GeneratedPost, GeneratedPost.status == "pending_approval"),
            "scheduled": _count(s, ScheduledPost, ScheduledPost.status == "scheduled"),
            "published": _count(s, PublishedPost),
            "failed": _count(s, ScheduledPost, ScheduledPost.status == "failed"),
        }
        entries = queue.list_queue(s, statuses=("scheduled",))
        due_manual = sum(1 for e in entries if as_utc(e.scheduled_for) <= now and not publishers.get(e.platform, False))
        upcoming = [
            {"id": e.id, "post_id": e.post_id, "platform": e.platform, "scheduled_for": as_utc(e.scheduled_for),
             "status": e.status, "preview": e.post.content[:140]}
            for e in entries[:5]
        ]  # fmt: skip
        link = credentials.connection_status(s)
        worker_ok = heartbeat.worker_running(s)

    banners = []
    if counts["failed"]:
        banners.append({"level": "error", "code": "failed", "message": f"{counts['failed']} post(s) failed to publish.", "to": "/queue?tab=attention"})
    if due_manual:
        banners.append({"level": "info", "code": "manual_due", "message": f"{due_manual} post(s) are due, but that platform is not connected. Copy and publish them by hand.", "to": "/queue?tab=attention"})
    if not oauth.is_configured():
        banners.append({"level": "info", "code": "no_linkedin_keys", "message": "LinkedIn app keys are not set. Everything works except direct publishing.", "to": "/settings?tab=linkedin"})
    elif link.expired:
        banners.append({"level": "warning", "code": "linkedin_expired", "message": "The LinkedIn login has expired. Log in again.", "to": "/settings?tab=linkedin"})
    elif link.connected and link.days_left is not None and link.days_left <= 7:
        banners.append({"level": "warning", "code": "linkedin_expiring", "message": f"The LinkedIn login expires in {link.days_left} day(s).", "to": "/settings?tab=linkedin"})
    if not models:
        banners.append({"level": "warning", "code": "no_ollama", "message": "The local AI (Ollama) is not answering, so posts cannot be written.", "to": "/settings?tab=ai"})
    if not worker_ok:
        banners.append({"level": "warning", "code": "no_worker", "message": "The background worker is not running, so nothing is discovered or published automatically. Start it with: python run.py all", "to": None})

    return {
        "counts": counts,
        "upcoming": upcoming,
        "banners": banners,
        "services": {
            "ollama": bool(models), "models": models, "worker": worker_ok, "images": _chromium_ready(),
            "linkedin_keys": oauth.is_configured(), "linkedin_connected": link.connected,
            "telegram": TelegramPublisher().is_configured(),
            "facebook": publishers.get("facebook", False),
            "instagram": publishers.get("instagram", False),
        },
    }


# ---------- discovery ----------


@router.post("/discovery/run")
def run_discovery(engine: Engine = Depends(get_engine)):
    """Read the career boards and feeds from your settings now, ignoring the minimum interval."""
    with get_session(engine) as s:
        config = load_settings(s, DISCOVERY_KEY, DiscoveryConfig)
    runs = pipeline.run_discovery(engine, config, force=True)
    return [
        {"source": r.source, "fetched": r.fetched, "new": r.new, "updated": r.updated, "duplicates": r.duplicates,
         "filtered_out": r.filtered_out, "invalid": r.invalid, "expired": r.expired, "error": r.error}
        for r in runs
    ]  # fmt: skip


# ---------- maintenance ----------


@router.get("/maintenance/stats")
def maintenance_stats(engine: Engine = Depends(get_engine)):
    with get_session(engine) as s:
        return maintenance.stats(engine, s)


@router.post("/maintenance/backup")
def maintenance_backup(engine: Engine = Depends(get_engine)):
    return {"path": str(maintenance.backup_database(engine))}


@router.post("/maintenance/integrity")
def maintenance_integrity(engine: Engine = Depends(get_engine)):
    return {"result": maintenance.integrity_check(engine)}


@router.post("/maintenance/prune-logs")
def maintenance_prune(body: PruneBody, engine: Engine = Depends(get_engine)):
    with get_session(engine) as s:
        return {"removed": maintenance.prune_logs(s, body.days)}
