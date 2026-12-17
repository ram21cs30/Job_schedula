import streamlit as st
from sqlalchemy import func, select

from app.dashboard import common as c
from app.database.models import GeneratedPost, Job, PublishedPost, ScheduledPost
from app.services.ai_content.settings import installed_ollama_models
from app.services.linkedin import credentials, oauth
from app.services.publishers.registry import build_publishers
from app.services.scheduling import queue
from app.utils.timeutil import as_utc, now_utc


def _count(session, model, *where) -> int:
    return session.scalar(select(func.count()).select_from(model).where(*where)) or 0


def render() -> None:
    c.header("Overview", "What is happening with your jobs and posts right now.")

    with c.db() as s:
        numbers = {
            "Jobs collected": _count(s, Job),
            "New jobs": _count(s, Job, Job.status == "new"),
            "Posts generated": _count(s, GeneratedPost),
            "Pending approval": _count(s, GeneratedPost, GeneratedPost.status == "pending_approval"),
            "Scheduled": _count(s, ScheduledPost, ScheduledPost.status == "scheduled"),
            "Published": _count(s, PublishedPost),
            "Failed": _count(s, ScheduledPost, ScheduledPost.status == "failed"),
        }
        upcoming = [
            (e.scheduled_for, e.platform, e.post.content, e.status)
            for e in queue.list_queue(s, statuses=("scheduled",), limit=5)
        ]
        link = credentials.connection_status(s)
        publishers = build_publishers(c.engine())
        now = now_utc()
        due_manual = [
            e for e in queue.list_queue(s, statuses=("scheduled",))
            if as_utc(e.scheduled_for) <= now and not publishers[e.platform].is_configured()
        ]
        due_manual_count = len(due_manual)

    # --- things that need attention ---
    if numbers["Failed"]:
        st.error(f"{numbers['Failed']} post(s) failed to publish. Open the Queue page, tab 'Needs attention'.", icon=":material/error:")
    if due_manual_count:
        st.info(f"{due_manual_count} post(s) are due, but that platform is not connected. Copy and publish them by hand from the Queue page.", icon=":material/content_paste:")
    if not oauth.is_configured():
        st.info("LinkedIn app keys are not set yet. You can still write, approve, schedule and copy posts. Direct publishing needs LinkedIn API access (see Settings).", icon=":material/link_off:")
    elif link.expired:
        st.warning("The LinkedIn login has expired. Log in again from Settings.", icon=":material/schedule:")
    elif link.connected and link.days_left is not None and link.days_left <= 7:
        st.warning(f"The LinkedIn login expires in {link.days_left} day(s). Log in again from Settings.", icon=":material/schedule:")
    if not installed_ollama_models():
        st.warning("The local AI (Ollama) is not answering. Start Ollama to write posts.", icon=":material/memory:")

    # --- numbers ---
    labels = list(numbers)
    for row in (labels[:4], labels[4:]):
        for column, label in zip(st.columns(4), row):
            with column, st.container(border=True):
                st.metric(label, numbers[label])

    # --- next publications ---
    st.subheader("Upcoming publications")
    if not upcoming:
        st.write("Nothing is scheduled. Approve a post, then schedule it from the Queue page.")
    else:
        st.dataframe(
            [
                {"When": c.local(when), "Platform": platform, "Post": text[:90].replace("\n", " "), "Status": status}
                for when, platform, text, status in upcoming
            ],
            hide_index=True, use_container_width=True,
        )
