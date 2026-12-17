import streamlit as st
from sqlalchemy import select

from app.dashboard import common as c
from app.database.models import Job, PublishedPost
from app.services.analytics import collector


def _add_metrics(published_id: int, values: dict) -> None:
    with c.db() as s:
        collector.add_manual_metrics(s, published_id, **values)


def render() -> None:
    c.header("Published Posts", "Everything that went out, and how.")
    with c.db() as s:
        rows = []
        for p in s.scalars(select(PublishedPost).order_by(PublishedPost.published_at.desc()).limit(200)):
            jobs = [s.get(Job, i) for i in p.post.job_ids]
            rows.append(dict(
                id=p.id, post_id=p.post_id, when=p.published_at, platform=p.platform, method=p.method,
                external_id=p.external_id, url=p.external_url, result=p.result, content=p.post.content,
                jobs=", ".join(f"{j.title} at {j.company}" for j in jobs if j),
            ))  # fmt: skip

    if not rows:
        st.info("Nothing has been published yet.", icon=":material/outbox:")
        return

    st.dataframe(
        [{"Published": c.local(r["when"]), "Platform": r["platform"], "How": "API" if r["method"] == "api" else "by hand",
          "Job": r["jobs"], "Post ID": r["external_id"] or "", "Link": r["url"], "Result": r["result"] or ""} for r in rows],
        hide_index=True, use_container_width=True,
        column_config={"Link": st.column_config.LinkColumn("Link", display_text="Open")},
    )

    st.subheader("Details")
    for r in rows[:30]:
        with st.expander(f"{c.local(r['when'])}  ·  {r['platform']}  ·  {r['jobs'] or 'roundup'}"):
            st.code(r["content"], language=None, wrap_lines=True)
            if r["method"] == "manual" or not r["external_id"]:
                st.caption("The numbers for this post cannot be fetched automatically. You can type in what LinkedIn shows you.")
                with st.form(f"metrics_{r['id']}"):
                    cols = st.columns(5)
                    values = {
                        name: cols[i].number_input(label, min_value=0, value=None, step=1, key=f"m_{name}_{r['id']}")
                        for i, (name, label) in enumerate([("impressions", "Impressions"), ("clicks", "Clicks"), ("reactions", "Reactions"), ("comments", "Comments"), ("shares", "Shares")])
                    }
                    if st.form_submit_button("Save numbers"):
                        given = {k: int(v) for k, v in values.items() if v is not None}
                        if not given:
                            st.error("Enter at least one number.")
                        elif c.act(lambda: _add_metrics(r["id"], given), "Numbers saved."):
                            st.rerun()
