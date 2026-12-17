from pathlib import Path

import streamlit as st
from pydantic import ValidationError

from app.dashboard import common as c
from app.models.job import JobData
from app.services.job_processing import manual

SAMPLE = Path("docs/sample_jobs.csv")


def _save(data: JobData) -> manual.CreateResult:
    with c.db() as s:
        return manual.create_manual_job(s, data)


def render() -> None:
    c.header("Add Job", "Type a job in by hand, or import many from a CSV file. Only company and title are required.")
    form_tab, csv_tab = st.tabs(["One job", "Import CSV"])

    with form_tab:
        with st.form("add_job", clear_on_submit=False):
            a, b = st.columns(2)
            company = a.text_input("Company name *")
            title = b.text_input("Job title *")
            location = a.text_input("Location", placeholder="Pune, India")
            mode = b.selectbox("Work mode", ["", "onsite", "hybrid", "remote"], format_func=lambda v: v or "Not specified")
            experience = a.text_input("Experience", placeholder="2 to 4 years")
            salary = b.text_input("Salary (only if the job states it)")
            skills = st.text_input("Skills", placeholder="React, TypeScript, REST APIs", help="Separate with commas.")
            description = st.text_area("Description", height=160)
            c1, c2 = st.columns(2)
            link = c1.text_input("Application link", placeholder="https://...")
            website = c2.text_input("Company website", placeholder="https://...")
            app_email = c1.text_input("Application email")
            recruiter = c2.text_input("Recruiter email")
            expires = st.date_input("Expiration date", value=None, help="Leave empty if unknown. Expired jobs are closed automatically.")
            submitted = st.form_submit_button("Save job", type="primary", icon=":material/add:")

        if submitted:
            try:
                data = JobData(
                    company=company, title=title, location=location, work_mode=mode, experience=experience,
                    salary=salary, skills=skills, description=description, application_link=link,
                    company_website=website, application_email=app_email, recruiter_email=recruiter,
                    expiration_date=expires.isoformat() if expires else None,
                )
            except ValidationError as exc:
                st.error(c.explain(exc), icon=":material/error:")
            else:
                result = c.act(lambda: _save(data), "Job saved.")
                if result:
                    st.success(f"Saved as job #{result.job.id}. Open it on the Job Finder page to write a post.", icon=":material/check_circle:")
                    if result.possible_duplicates:
                        st.warning(f"A similar job already exists (job ids {result.possible_duplicates}). Both are kept. Check the Possible duplicates tab.", icon=":material/content_copy:")
                    missing = data.missing_fields()
                    if missing:
                        st.info("Not given, so the post will leave these out: " + ", ".join(missing), icon=":material/info:")

    with csv_tab:
        st.write("Needs at least `company` and `title` columns. Other columns: location, work_mode, experience, salary, skills, description, application_link, application_email, recruiter_email, company_website, expiration_date. Rows that repeat a saved job are skipped. Maximum 500 rows, 1 MB.")
        if SAMPLE.is_file():
            st.download_button("Download a sample file", SAMPLE.read_bytes(), "sample_jobs.csv", "text/csv", icon=":material/download:")
        upload = st.file_uploader("CSV file", type=["csv"])
        if upload is not None and st.button("Import", type="primary", icon=":material/upload:"):
            def run():
                with c.db() as s:
                    return manual.import_csv(s, upload.getvalue())
            result = c.act(run)
            if result is not None:
                st.success(f"{result.created} job(s) imported.", icon=":material/check_circle:")
                if result.skipped:
                    st.dataframe(result.skipped, hide_index=True)
                if result.errors:
                    st.error("Some rows have problems and were not imported:")
                    st.dataframe([{"row": e["row"], "problems": "; ".join(e["problems"])} for e in result.errors], hide_index=True)
