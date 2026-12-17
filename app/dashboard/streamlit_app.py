"""Dashboard entry point.  Run with:  python run.py dashboard"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # so 'import app' works when Streamlit runs this file

import streamlit as st  # noqa: E402

from app.dashboard import common as c  # noqa: E402
from app.dashboard.views import add_job, ai_content, analytics, job_finder, overview, published, queue, settings  # noqa: E402
from app.utils.logger import setup_logging  # noqa: E402

setup_logging()
st.set_page_config(page_title="Job Scheduler", page_icon=":material/work:", layout="wide")
c.inject_css()
c.require_login()

navigation = st.navigation(
    {
        "Work": [
            st.Page(overview.render, title="Overview", icon=":material/dashboard:", url_path="overview", default=True),
            st.Page(job_finder.render, title="Job Finder", icon=":material/search:", url_path="jobs"),
            st.Page(add_job.render, title="Add Job", icon=":material/add_circle:", url_path="add-job"),
            st.Page(ai_content.render, title="AI Content", icon=":material/auto_awesome:", url_path="ai-content"),
            st.Page(queue.render, title="Post Queue", icon=":material/schedule_send:", url_path="queue"),
        ],
        "Results": [
            st.Page(published.render, title="Published", icon=":material/outbox:", url_path="published"),
            st.Page(analytics.render, title="Analytics", icon=":material/insights:", url_path="analytics"),
        ],
        "System": [
            st.Page(settings.render, title="Settings", icon=":material/settings:", url_path="settings"),
        ],
    }
)
navigation.run()
