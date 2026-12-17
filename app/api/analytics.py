"""Analytics and weekly reports."""

import re
from datetime import timedelta
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import Engine

from app.api.security import auth_guard
from app.database.session import get_engine, get_session
from app.database.settings_store import load_settings
from app.services.analytics import collector, reports
from app.services.linkedin import credentials
from app.services.scheduling.settings import SCHEDULE_KEY, ScheduleSettings
from app.utils.timeutil import now_utc

router = APIRouter(prefix="/api/analytics", tags=["analytics"], dependencies=[Depends(auth_guard)])

REPORT_NAME = re.compile(r"^weekly_\d{4}-\d{2}-\d{2}\.md$")


@router.get("")
def overview(days: int = 90, engine: Engine = Depends(get_engine)):
    days = max(1, min(days, 365))
    with get_session(engine) as s:
        rows = reports.load_rows(s, now_utc() - timedelta(days=days), now_utc() + timedelta(days=1))
        connected = credentials.connection_status(s).connected
    measured = [r for r in rows if r.has_metrics]
    return {
        "days": days,
        "linkedin_connected": connected,
        "totals": {
            "posts": len(rows),
            "with_numbers": len(measured),
            "impressions": sum(r.impressions or 0 for r in measured),
            "interactions": sum(r.interactions or 0 for r in measured),
        },
        "posts": [
            {
                "published_id": r.published_id, "published_at": r.published_at, "platform": r.platform,
                "method": r.method, "title": r.title, "style": r.style, "cta_type": r.cta_type,
                "category": r.category, "has_image": r.has_image, "impressions": r.impressions,
                "clicks": r.clicks, "reactions": r.reactions, "comments": r.comments, "shares": r.shares,
                "engagement": r.engagement, "metrics_source": r.metrics_source,
            }
            for r in rows
        ],
    }


@router.post("/collect")
def collect(engine: Engine = Depends(get_engine)):
    """Fetch numbers from LinkedIn. Works only when your app has an analytics permission."""
    result = collector.collect_metrics(engine)
    return {
        "checked": result.checked, "saved": result.saved, "no_data": result.no_data,
        "skipped_reason": result.skipped_reason, "errors": result.errors,
    }


@router.post("/report")
def write_report(engine: Engine = Depends(get_engine)):
    with get_session(engine) as s:
        tz = load_settings(s, SCHEDULE_KEY, ScheduleSettings).timezone
    text, path = reports.generate_weekly_report(engine, tz, out_dir=reports.REPORT_DIR)
    return {"name": Path(path).name, "text": text}


@router.get("/reports")
def list_reports():
    return sorted((p.name for p in reports.REPORT_DIR.glob("weekly_*.md")), reverse=True)


@router.get("/reports/{name}")
def read_report(name: str):
    if not REPORT_NAME.match(name):  # blocks paths like ../../.env
        raise HTTPException(status_code=404, detail="Report not found.")
    path = reports.REPORT_DIR / name
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Report not found.")
    return {"name": name, "text": path.read_text(encoding="utf-8")}
