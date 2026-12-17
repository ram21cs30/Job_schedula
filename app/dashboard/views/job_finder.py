import streamlit as st

from app.dashboard import common as c
from app.dashboard.components import job_label
from app.database import repository as repo
from app.database.models import JOB_STATUSES, Job, JobSource
from app.database.settings_store import load_settings
from app.models.job import JobData
from app.services.ai_content import posts
from app.services.ai_content.settings import provider_from_settings
from app.services.job_discovery.config import DISCOVERY_KEY, DiscoveryConfig
from app.services.job_processing import duplicates, manual, pipeline
from sqlalchemy import select


def _table(jobs: list[Job]) -> None:
    st.dataframe(
        [
            {
                "ID": j.id, "Company": j.company, "Job title": j.title, "Location": j.location or "",
                "Experience": j.experience or "", "Source": j.source.name, "Link": j.application_link,
                "Collected": c.local(j.collected_at, "%d %b %Y"), "Status": j.status.replace("_", " "),
            }
            for j in jobs
        ],
        hide_index=True, use_container_width=True,
        column_config={"Link": st.column_config.LinkColumn("Link", display_text="Open")},
    )


def _job_detail(job_id: int) -> None:
    with c.db() as s:
        job = repo.get_job(s, job_id)
        if job is None:
            st.warning("That job no longer exists.")
            return
        d = job.to_job_data()
        status, verification, source = job.status, job.verification_status, job.source.name
        original = job.duplicate_of_id

    st.markdown(f"**{d.title}** at **{d.company}**  &nbsp; {c.badge(status)} {c.badge(verification)}", unsafe_allow_html=True)
    st.caption(f"Source: {source}" + (f"  ·  possible duplicate of job #{original}" if original else ""))
    if d.description:
        with st.expander("Description"):
            st.text(d.description)
    st.write(f"Skills: {', '.join(d.skills) or 'none given'}  |  Missing: {', '.join(d.missing_fields()) or 'nothing'}")

    a, b, e = st.columns(3)
    if a.button("Write a post", key=f"gen_{job_id}", type="primary", icon=":material/edit_note:"):
        with st.spinner("Writing with the local model. This can take up to a minute."):
            def run():
                provider = provider_from_settings(c.engine())
                with c.db() as s:
                    return posts.generate_for_job(s, repo.get_job(s, job_id), provider).id
            if c.act(run, "Post created. Review it on the AI Content page or the Queue page."):
                st.rerun()
    new_status = b.selectbox("Change status", JOB_STATUSES, index=JOB_STATUSES.index(status), key=f"st_{job_id}", label_visibility="collapsed")
    if e.button("Save status", key=f"savest_{job_id}", icon=":material/save:", disabled=new_status == status):
        def set_status():
            with c.db() as s:
                repo.set_status(s, job_id, new_status)
        c.act(set_status, "Status saved.")
        st.rerun()

    with st.expander("Edit this job"):
        with st.form(f"edit_{job_id}"):
            company = st.text_input("Company", d.company)
            title = st.text_input("Job title", d.title)
            location = st.text_input("Location", d.location or "")
            mode = st.selectbox("Work mode", ["", "onsite", "hybrid", "remote"], index=["", "onsite", "hybrid", "remote"].index(d.work_mode or ""))
            experience = st.text_input("Experience", d.experience or "")
            salary = st.text_input("Salary", d.salary or "")
            skills = st.text_input("Skills (comma separated)", ", ".join(d.skills))
            link = st.text_input("Application link", d.application_link or "")
            email = st.text_input("Application email", d.application_email or "")
            recruiter = st.text_input("Recruiter email", d.recruiter_email or "")
            if st.form_submit_button("Save changes", type="primary"):
                changes = dict(
                    company=company, title=title, location=location or None, work_mode=mode or None,
                    experience=experience or None, salary=salary or None, skills=skills,
                    application_link=link or None, application_email=email or None, recruiter_email=recruiter or None,
                )

                def save():
                    with c.db() as s:
                        manual.update_job(s, job_id, changes)
                if c.act(save, "Job updated."):
                    st.rerun()

    with st.expander("Delete this job"):
        st.write("Posted jobs and jobs that other jobs point to as duplicates cannot be deleted. Change the status to 'rejected' or 'expired' instead.")
        sure = st.checkbox("I understand this cannot be undone", key=f"sure_{job_id}")
        if st.button("Delete job", key=f"del_{job_id}", disabled=not sure, icon=":material/delete:"):
            def delete():
                with c.db() as s:
                    manual.delete_job(s, job_id, confirm=True)
            if c.act(delete, "Job deleted."):
                st.rerun()


def _duplicates_tab() -> None:
    with c.db() as s:
        pairs = [
            (dup.id, dup.title, dup.company, dup.source.name, orig.id if orig else None, orig.title if orig else "(deleted)")
            for dup, orig in duplicates.pending_duplicates(s)
        ]
    if not pairs:
        st.write("No possible duplicates are waiting for review.")
        return
    st.caption("A possible duplicate has the same apply link, or the same company, title and location as an earlier job. Nothing is deleted.")
    for dup_id, title, company, source, orig_id, orig_title in pairs:
        with st.container(border=True):
            st.markdown(f"**#{dup_id}** {title} at {company} ({source})  \nlooks like **#{orig_id}** {orig_title}")
            a, b = st.columns(2)
            if a.button("Same job, hide it", key=f"dup_yes_{dup_id}", icon=":material/content_copy:"):
                c.act(lambda: _resolve(dup_id, True), "Marked as a duplicate. It will not be posted.")
                st.rerun()
            if b.button("Different job, keep it", key=f"dup_no_{dup_id}", icon=":material/call_split:"):
                c.act(lambda: _resolve(dup_id, False), "Kept as a separate job.")
                st.rerun()


def _resolve(job_id: int, is_duplicate: bool) -> None:
    with c.db() as s:
        duplicates.resolve_duplicate(s, job_id, is_duplicate=is_duplicate)


def _discover_now() -> list:
    with c.db() as s:
        config = load_settings(s, DISCOVERY_KEY, DiscoveryConfig)
    return pipeline.run_discovery(c.engine(), config, force=True)


def render() -> None:
    c.header("Job Finder", "Collected and added jobs. Filter, open, edit and write posts.")

    with c.db() as s:
        sources = [name for (name,) in s.execute(select(JobSource.name).order_by(JobSource.name))]
    f1, f2, f3, f4, f5 = st.columns(5)
    company = f1.text_input("Company")
    title = f2.text_input("Job title")
    location = f3.text_input("Location")
    source = f4.selectbox("Source", ["All", *sources])
    status = f5.selectbox("Status", ["All", *JOB_STATUSES])

    with c.db() as s:
        jobs = repo.list_jobs(
            s, company=company or None, title=title or None, location=location or None,
            source_name=None if source == "All" else source, status=None if status == "All" else status, limit=300,
        )
        labels = {j.id: job_label(j) for j in jobs}
        if jobs:
            _table(jobs)
    if not jobs:
        st.info("No jobs match. Add one on the Add Job page, or run discovery.", icon=":material/search_off:")

    tabs = st.tabs(["Open a job", "Possible duplicates", "Find new jobs"])
    with tabs[0]:
        if labels:
            chosen = st.selectbox("Job", list(labels), format_func=labels.get)
            _job_detail(chosen)
    with tabs[1]:
        _duplicates_tab()
    with tabs[2]:
        st.write("Reads the career boards and feeds you set up in Settings. Sources you read a short while ago are skipped by the minimum-interval rule unless you force a run.")
        if st.button("Run discovery now", icon=":material/travel_explore:"):
            with st.spinner("Reading your job sources..."):
                runs = c.act(_discover_now)
            if runs is not None:
                if not runs:
                    st.info("No sources are set up yet. Add career boards in Settings, tab 'Job discovery'.")
                for run in runs:
                    line = f"**{run.source}**: {run.fetched} read, {run.new} new, {run.duplicates} possible duplicates, {run.updated} updated, {run.filtered_out} filtered out"
                    st.error(f"{run.source}: {run.error}", icon=":material/error:") if run.error else st.write(line)
