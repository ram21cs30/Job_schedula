from datetime import timedelta
from pathlib import Path

import streamlit as st

from app.dashboard import common as c
from app.services.analytics import collector, reports
from app.services.linkedin import credentials
from app.utils.timeutil import now_utc


def _fetch():
    return collector.collect_metrics(c.engine())


def render() -> None:
    c.header("Analytics", "Only real numbers. Nothing here is estimated.")
    tz = c.schedule_settings().timezone

    with c.db() as s:
        rows = reports.load_rows(s, now_utc() - timedelta(days=90), now_utc() + timedelta(days=1))
        link = credentials.connection_status(s)

    measured = [r for r in rows if r.has_metrics]
    cards = [
        ("Posts (90 days)", len(rows)),
        ("With numbers", len(measured)),
        ("Total impressions", sum(r.impressions or 0 for r in measured)),
        ("Total interactions", sum(r.interactions or 0 for r in measured)),
    ]
    for column, (label, value) in zip(st.columns(4), cards):
        with column, st.container(border=True):
            st.metric(label, value)

    if not link.connected:
        st.info(
            "LinkedIn is not connected, so numbers cannot be fetched automatically. "
            "Even when connected, LinkedIn only returns numbers if your app has an analytics permission "
            "(r_organization_social or rw_organization_admin). For posts you published by hand you can type in the numbers "
            "on the Published Posts page.",
            icon=":material/info:",
        )

    a, b = st.columns(2)
    if a.button("Fetch numbers from LinkedIn now", icon=":material/sync:"):
        with st.spinner("Asking LinkedIn..."):
            result = c.act(_fetch)
        if result is not None:
            if result.skipped_reason:
                st.warning(result.skipped_reason)
            elif result.errors:
                st.error(result.errors[0], icon=":material/error:")
            else:
                st.success(f"Checked {result.checked} post(s): {result.saved} updated, {result.no_data} had no data from LinkedIn.")
    if b.button("Write this week's report", icon=":material/summarize:"):
        c.act(lambda: reports.generate_weekly_report(c.engine(), tz), "Report saved.")

    if measured:
        st.subheader("Impressions per post")
        st.bar_chart(
            {f"{c.local(r.published_at, '%d %b %H:%M')}  {r.title[:24]}": r.impressions or 0 for r in measured},
            horizontal=True,
        )
        st.subheader("All posts")
        st.dataframe(
            [{"Published": c.local(r.published_at), "Job": r.title, "Style": r.style, "CTA": r.cta_type or "",
              "Image": "yes" if r.has_image else "no", "Impressions": r.impressions, "Clicks": r.clicks,
              "Reactions": r.reactions, "Comments": r.comments, "Shares": r.shares,
              "Source of numbers": r.metrics_source or "none"} for r in rows],
            hide_index=True, use_container_width=True,
        )
    elif rows:
        st.write("No numbers have been collected for these posts yet.")

    st.subheader("Weekly reports")
    files = sorted(reports.REPORT_DIR.glob("weekly_*.md"), reverse=True)
    if not files:
        st.write("No report yet. The worker writes one every Monday at 09:00, or press the button above.")
    else:
        chosen = st.selectbox("Report", files, format_func=lambda p: Path(p).stem.replace("weekly_", "Week ending "))
        st.markdown(Path(chosen).read_text(encoding="utf-8"))
