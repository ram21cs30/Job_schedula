from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

import streamlit as st
from sqlalchemy import select

from app.dashboard import common as c
from app.dashboard.components import post_editor
from app.database.models import GeneratedPost, ScheduledPost
from app.services.ai_content.formatters import for_platform
from app.services.publishers.registry import build_publishers
from app.services.scheduling import publishing, queue, slots
from app.utils.timeutil import as_utc, now_utc

PREVIEW = 120


def _preview(text: str) -> str:
    flat = text.replace("\n", " ")
    return flat if len(flat) <= PREVIEW else flat[:PREVIEW] + "..."


def _pick_time(key: str, default: datetime | None = None) -> datetime:
    """A date and time chosen in your timezone, returned as UTC."""
    zone = ZoneInfo(c.schedule_settings().timezone)
    base = (default or now_utc() + timedelta(hours=1)).astimezone(zone)
    a, b = st.columns(2)
    day = a.date_input("Date", value=base.date(), key=f"{key}_d")
    clock = b.time_input("Time", value=time(base.hour, base.minute), key=f"{key}_t", step=300)
    return datetime.combine(day, clock, tzinfo=zone).astimezone(as_utc(now_utc()).tzinfo)


# ---------- tabs ----------


def _approval_tab() -> None:
    with c.db() as s:
        rows = [(p.id, p.platform, p.content, len(p.warnings), any(w["level"] == "error" for w in p.warnings))
                for p in s.scalars(select(GeneratedPost).where(GeneratedPost.status == "pending_approval").order_by(GeneratedPost.created_at))]
    if not rows:
        st.write("Nothing is waiting for approval.")
    for post_id, platform, text, warn_count, has_error in rows:
        label = f"#{post_id}  ·  {platform}  ·  {_preview(text)}" + (f"  ·  {warn_count} fact-check message(s)" if warn_count else "")
        with st.expander(label):
            post_editor(post_id, key=f"q_pend_{post_id}")


def _schedule_tab() -> None:
    settings = c.schedule_settings()
    with c.db() as s:
        rows = [(p.id, p.platform, p.content) for p in s.scalars(select(GeneratedPost).where(GeneratedPost.status == "approved").order_by(GeneratedPost.approved_at))]
        try:
            suggestion = slots.next_free_slot(s, settings)
        except LookupError:
            suggestion = None
    if not rows:
        st.write("No approved posts are waiting to be scheduled.")
        return
    if suggestion:
        st.caption(f"Next free slot: {c.local(suggestion)} ({settings.timezone}).")
    for post_id, platform, text in rows:
        with st.container(border=True):
            st.markdown(f"**#{post_id}** · {platform}")
            st.write(_preview(text))
            a, b = st.columns([1, 2])
            if a.button("Use next free slot", key=f"auto_{post_id}", type="primary", icon=":material/event_available:"):
                if c.act(lambda: _schedule(post_id, None, False), "Scheduled."):
                    st.rerun()
            with b.expander("Pick a date and time myself"):
                when = _pick_time(f"pick_{post_id}")
                ignore = st.checkbox("Ignore the daily limit and minimum gap", key=f"ign_{post_id}")
                if st.button("Schedule at this time", key=f"set_{post_id}", icon=":material/schedule:"):
                    if c.act(lambda: _schedule(post_id, when, ignore), "Scheduled."):
                        st.rerun()


def _schedule(post_id: int, when: datetime | None, ignore: bool):
    with c.db() as s:
        return queue.schedule_post(s, post_id, c.schedule_settings(), when=when, ignore_limits=ignore)


def _queue_tab() -> None:
    with c.db() as s:
        rows = [(e.id, e.post_id, e.platform, e.scheduled_for, e.status, e.attempts, e.next_attempt_at, e.post.content, e.post.approval_status)
                for e in queue.list_queue(s, statuses=("scheduled", "publishing"))]
    if not rows:
        st.write("The queue is empty.")
        return
    st.dataframe(
        [{"Queue ID": q, "Post": p, "Platform": plat, "Date": c.local(when, "%d %b %Y"), "Time": c.local(when, "%I:%M %p"),
          "Status": status, "Approval": appr, "Tries": tries, "Post text": _preview(text)}
         for q, p, plat, when, status, tries, _n, text, appr in rows],
        hide_index=True, use_container_width=True,
    )
    for queue_id, post_id, platform, when, status, *_ in rows:
        if status != "scheduled":
            continue
        with st.expander(f"Change queue entry #{queue_id}  (post #{post_id}, {c.local(when)})"):
            new_time = _pick_time(f"re_{queue_id}", as_utc(when))
            ignore = st.checkbox("Ignore the daily limit and minimum gap", key=f"reign_{queue_id}")
            a, b = st.columns(2)
            if a.button("Move to this time", key=f"move_{queue_id}", icon=":material/update:"):
                if c.act(lambda: _reschedule(queue_id, new_time, ignore), "Rescheduled."):
                    st.rerun()
            if b.button("Cancel scheduling", key=f"cancel_{queue_id}", icon=":material/event_busy:"):
                if c.act(lambda: _cancel(queue_id), "Cancelled. The post is approved again."):
                    st.rerun()


def _reschedule(queue_id: int, when: datetime, ignore: bool):
    with c.db() as s:
        return queue.reschedule(s, queue_id, when, c.schedule_settings(), ignore_limits=ignore)


def _cancel(queue_id: int):
    with c.db() as s:
        return queue.cancel_scheduled(s, queue_id)


def _attention_tab() -> None:
    publishers = build_publishers(c.engine())
    now = now_utc()
    with c.db() as s:
        entries = [(e.id, e.post_id, e.platform, e.status, e.scheduled_for, e.last_error, e.outcome_unknown, e.post.content, e.post.image_path)
                   for e in queue.list_queue(s, statuses=("scheduled", "failed"))]
    shown = 0
    for queue_id, post_id, platform, status, when, error, unknown, text, image in entries:
        due_manual = status == "scheduled" and as_utc(when) <= now and not publishers[platform].is_configured()
        if status != "failed" and not due_manual:
            continue
        shown += 1
        with st.container(border=True):
            if status == "failed":
                st.markdown(f"**Post #{post_id}** failed on {platform}  {c.badge('failed')}", unsafe_allow_html=True)
                st.error(error or "Unknown error", icon=":material/error:")
                if unknown:
                    st.warning("LinkedIn may have published this post even though an error came back. Open your Page and check before retrying, or you may post it twice.", icon=":material/warning:")
            else:
                st.markdown(f"**Post #{post_id}** is due on {platform}, but {platform} is not connected. Copy it and publish it yourself.")
            st.code(for_platform(text, platform), language=None, wrap_lines=True)
            url = st.text_input("Link to the live post (optional)", key=f"url_{queue_id}")
            a, b = st.columns(2)
            if a.button("I published it myself", key=f"manual_{queue_id}", type="primary", icon=":material/task_alt:"):
                if c.act(lambda: _mark_manual(post_id, platform, url), "Recorded as published."):
                    st.rerun()
            if status == "failed" and b.button("Try again", key=f"retry_{queue_id}", icon=":material/replay:"):
                if c.act(lambda: _retry(queue_id), "Back in the queue. It will go out in about a minute."):
                    st.rerun()
    if not shown:
        st.write("Nothing needs your attention.")


def _mark_manual(post_id: int, platform: str, url: str):
    with c.db() as s:
        return publishing.mark_published_manually(s, post_id, url or None, platform)


def _retry(queue_id: int):
    with c.db() as s:
        return publishing.retry_failed(s, queue_id)


def render() -> None:
    c.header("Post Queue", "Approve posts, choose when they go out, and handle problems.")
    tabs = st.tabs(["Needs approval", "Ready to schedule", "Scheduled", "Needs attention"])
    with tabs[0]:
        _approval_tab()
    with tabs[1]:
        _schedule_tab()
    with tabs[2]:
        _queue_tab()
    with tabs[3]:
        _attention_tab()
