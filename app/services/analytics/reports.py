"""Weekly report built only from data we really have.

Where a number is missing (for example posts published by hand with no numbers entered), the
report says so. Small groups are marked, because comparing 1 post with 2 posts proves nothing.
"""

import logging
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.database.models import GeneratedPost, Job, PostAnalytics, PublishedPost
from app.database.session import get_session
from app.utils.timeutil import as_utc, fmt_local, now_utc, to_local

logger = logging.getLogger(__name__)

REPORT_DIR = Path("data/reports")
MIN_SAMPLE = 3

CATEGORIES = [  # first match wins
    ("Full stack", r"full[\s-]?stack"),
    ("Frontend", r"front[\s-]?end|react|angular|vue|\bui\b"),
    ("Mobile", r"android|ios|mobile|flutter"),
    ("DevOps / Cloud", r"devops|cloud|azure|aws|\bsre\b|platform engineer"),
    ("Data / AI", r"\bdata\b|machine learning|\bml\b|\bai\b|analyst|scientist"),
    ("QA / Testing", r"\bqa\b|\btest|quality|sdet"),
    ("Security", r"security|cyber"),
    ("Backend", r"back[\s-]?end|python|java\b|node|django|\.net|golang|php|software engineer|developer"),
    ("Product / Design / Management", r"product|design|manager|\bux\b|lead"),
]  # fmt: skip


def categorize_title(title: str) -> str:
    lowered = title.lower()
    for name, pattern in CATEGORIES:
        if re.search(pattern, lowered):
            return name
    return "Other"


@dataclass
class Row:
    published_id: int
    platform: str
    method: str
    published_at: datetime
    style: str
    cta_type: str | None
    has_image: bool
    category: str
    title: str
    impressions: int | None = None
    clicks: int | None = None
    reactions: int | None = None
    comments: int | None = None
    shares: int | None = None
    engagement: float | None = None
    metrics_source: str | None = None

    @property
    def has_metrics(self) -> bool:
        return self.impressions is not None or self.reactions is not None

    @property
    def interactions(self) -> int | None:
        parts = [v for v in (self.reactions, self.comments, self.shares) if v is not None]
        return sum(parts) if parts else None


def load_rows(session: Session, since: datetime, until: datetime) -> list[Row]:
    rows: list[Row] = []
    published = session.scalars(
        select(PublishedPost)
        .where(PublishedPost.published_at >= since, PublishedPost.published_at < until)
        .order_by(PublishedPost.published_at)
    )
    for record in published:
        post: GeneratedPost = record.post
        job = session.get(Job, post.job_ids[0]) if post.job_ids else None
        title = "Job roundup" if post.style == "roundup" else (job.title if job else "")
        latest = session.scalar(
            select(PostAnalytics)
            .where(PostAnalytics.published_id == record.id)
            .order_by(PostAnalytics.fetched_at.desc(), PostAnalytics.id.desc())
            .limit(1)
        )
        row = Row(
            published_id=record.id, platform=record.platform, method=record.method,
            published_at=as_utc(record.published_at), style=post.style, cta_type=post.cta_type,
            has_image=bool(post.image_path),
            category="Roundup" if post.style == "roundup" else categorize_title(title),
            title=title,
        )  # fmt: skip
        if latest:
            row.impressions, row.clicks, row.reactions = latest.impressions, latest.clicks, latest.reactions
            row.comments, row.shares, row.engagement = latest.comments, latest.shares, latest.engagement
            row.metrics_source = latest.source
        rows.append(row)
    return rows


def _avg(values: list) -> float | None:
    values = [v for v in values if v is not None]
    return sum(values) / len(values) if values else None


def _fmt(value: float | None, digits: int = 0) -> str:
    return "n/a" if value is None else f"{value:.{digits}f}"


def group_table(rows: list[Row], key, title: str) -> str:
    groups: dict[str, list[Row]] = {}
    for row in rows:
        groups.setdefault(str(key(row)), []).append(row)
    lines = [f"### {title}", "", "| Group | Posts | With numbers | Avg impressions | Avg interactions | Note |", "|---|---|---|---|---|---|"]
    for name, items in sorted(groups.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        measured = [r for r in items if r.has_metrics]
        note = "no numbers" if not measured else ("small sample" if len(measured) < MIN_SAMPLE else "")
        lines.append(
            f"| {name} | {len(items)} | {len(measured)} | {_fmt(_avg([r.impressions for r in measured]))} "
            f"| {_fmt(_avg([r.interactions for r in measured]), 1)} | {note} |"
        )
    return "\n".join(lines)


def build_report(rows: list[Row], start: datetime, end: datetime, timezone: str) -> str:
    out = [f"# Weekly report: {fmt_local(start, timezone, '%d %b')} to {fmt_local(end - timedelta(seconds=1), timezone, '%d %b %Y')}", ""]
    if not rows:
        out += ["No posts were published in this period, so there is nothing to analyse.", ""]
        return "\n".join(out)

    measured = [r for r in rows if r.has_metrics]
    by_platform = ", ".join(f"{p}: {sum(1 for r in rows if r.platform == p)}" for p in sorted({r.platform for r in rows}))
    manual = sum(1 for r in rows if r.method == "manual")
    out += [
        "## Summary", "",
        f"- Posts published: **{len(rows)}** ({by_platform})",
        f"- Published by hand: {manual}",
        f"- Posts with numbers: **{len(measured)}** of {len(rows)}",
        "",
    ]
    if len(measured) < len(rows):
        out += [
            "> **Data limits.** Numbers come from LinkedIn's API (needs an approved analytics permission) or "
            "from values you typed in. Posts without numbers are counted above but left out of every average below. "
            "Nothing is estimated.", "",
        ]
    if not measured:
        out += ["No numbers are available yet, so there is no performance comparison this week.", ""]
        return "\n".join(out)

    top = sorted(measured, key=lambda r: r.impressions or 0, reverse=True)[:5]
    out += ["## Top posts by impressions", "", "| Posted | Job | Style | Impressions | Interactions |", "|---|---|---|---|---|"]
    for r in top:
        out.append(f"| {fmt_local(r.published_at, timezone, '%d %b %H:%M')} | {r.title or '-'} | {r.style} | {_fmt(r.impressions)} | {_fmt(r.interactions)} |")
    out += ["", "## Comparisons", "", f"Groups with fewer than {MIN_SAMPLE} measured posts are marked 'small sample'. Treat them as hints, not conclusions.", ""]
    out += [group_table(rows, lambda r: r.category, "By job category"), ""]
    out += [group_table(rows, lambda r: r.style, "By post style"), ""]
    out += [group_table(rows, lambda r: r.cta_type or "none", "By call to action"), ""]
    out += [group_table(rows, lambda r: to_local(r.published_at, timezone).strftime("%H:00"), "By hour posted"), ""]
    out += [group_table(rows, lambda r: "with image" if r.has_image else "text only", "By format"), ""]
    return "\n".join(out)


def generate_weekly_report(
    engine: Engine, timezone: str, now: datetime | None = None, days: int = 7, out_dir: Path = REPORT_DIR
) -> tuple[str, Path]:
    now = as_utc(now or now_utc())
    since = now - timedelta(days=days)
    with get_session(engine) as session:
        text = build_report(load_rows(session, since, now), since, now, timezone)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"weekly_{to_local(now, timezone):%Y-%m-%d}.md"
    path.write_text(text, encoding="utf-8")
    logger.info("Weekly report saved to %s", path)
    return text, path
