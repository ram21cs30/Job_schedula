import streamlit as st
from sqlalchemy import select

from app.dashboard import common as c
from app.dashboard.components import job_label, post_editor
from app.database import repository as repo
from app.database.models import PLATFORMS, GeneratedPost, Job
from app.services.ai_content import posts
from app.services.ai_content.settings import installed_ollama_models, provider_from_settings
from app.services.ai_content.styles import PER_JOB_STYLES, STYLES


def _open_jobs() -> dict[int, str]:
    with c.db() as s:
        jobs = s.scalars(select(Job).where(Job.status.in_(("new", "reviewed"))).order_by(Job.collected_at.desc()).limit(300))
        return {j.id: job_label(j) for j in jobs}


def _generate(job_id: int, style: str | None, platform: str) -> int:
    provider = provider_from_settings(c.engine())
    with c.db() as s:
        return posts.generate_for_job(s, repo.get_job(s, job_id), provider, style=style, platform=platform).id


def _roundup(job_ids: list[int]) -> int:
    provider = provider_from_settings(c.engine())
    with c.db() as s:
        jobs = [repo.get_job(s, i) for i in job_ids]
        return posts.generate_roundup(s, jobs, provider).id


def render() -> None:
    c.header("AI Content", "Write a post with the local model, then edit, approve and copy it.")
    if not installed_ollama_models():
        st.warning("Ollama is not answering, so new posts cannot be written right now. Start Ollama and refresh.", icon=":material/memory:")

    single, roundup = st.tabs(["Post for one job", "Roundup of several jobs"])

    with single:
        jobs = _open_jobs()
        if not jobs:
            st.info("There are no open jobs. Add one on the Add Job page.", icon=":material/work_off:")
        else:
            job_id = st.selectbox("Job", list(jobs), format_func=jobs.get, key="gen_job")
            a, b, e = st.columns([2, 1, 1])
            style = a.selectbox("Style", ["(automatic)", *PER_JOB_STYLES], format_func=lambda k: "Automatic (rotates styles)" if k == "(automatic)" else STYLES[k].label)
            platform = b.selectbox("Platform", [p for p in PLATFORMS if p in ("linkedin", "telegram")])
            e.write("")
            if e.button("Generate post", type="primary", icon=":material/auto_awesome:"):
                with st.spinner("Writing with the local model. This can take up to a minute on this computer."):
                    made = c.act(lambda: _generate(job_id, None if style == "(automatic)" else style, platform), "Post created. Review it below.")
                if made:
                    st.rerun()

            with c.db() as s:
                existing = [
                    (p.id, p.status, p.platform, STYLES[p.style].label)
                    for p in s.scalars(select(GeneratedPost).where(GeneratedPost.job_id == job_id).order_by(GeneratedPost.id.desc()))
                ]
            if not existing:
                st.caption("No post yet for this job.")
            for post_id, status, platform_name, label in existing:
                with st.expander(f"Post #{post_id}  ·  {platform_name}  ·  {label}  ·  {status.replace('_', ' ')}", expanded=(post_id == existing[0][0])):
                    post_editor(post_id, key=f"post_{post_id}")

    with roundup:
        st.write("Several jobs in one post. The list of jobs is written by code from your saved data, so it is always exact. The AI writes only the short intro.")
        choices = _open_jobs()
        picked = st.multiselect("Choose 2 to 8 jobs", list(choices), format_func=choices.get, max_selections=8)
        if st.button("Generate roundup", icon=":material/format_list_bulleted:", disabled=len(picked) < 2):
            with st.spinner("Writing the intro..."):
                made = c.act(lambda: _roundup(picked), "Roundup created. Review it below.")
            if made:
                st.session_state["last_roundup"] = made
        last = st.session_state.get("last_roundup")
        if last:
            post_editor(last, key=f"roundup_{last}")
