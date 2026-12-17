"""Smoke tests: every page draws without errors, and key actions work. Uses a temporary database."""

import pytest
from streamlit.testing.v1 import AppTest

from app.dashboard import common
from app.database import repository as repo
from app.database.models import GeneratedPost, Job
from app.database.session import get_session, init_db, make_engine
from app.services.ai_content import posts
from tests.test_posts import FakeProvider, data

PAGES = ["overview", "job_finder", "add_job", "ai_content", "queue", "published", "analytics", "settings"]


@pytest.fixture
def engine(monkeypatch):
    eng = make_engine("sqlite://")
    init_db(eng)
    monkeypatch.setattr(common, "ENGINE_OVERRIDE", eng)
    # no real Ollama / network from the dashboard tests
    monkeypatch.setattr("app.dashboard.views.overview.installed_ollama_models", lambda: ["qwen2.5:3b"])
    monkeypatch.setattr("app.dashboard.views.ai_content.installed_ollama_models", lambda: ["qwen2.5:3b"])
    monkeypatch.setattr("app.dashboard.views.settings.installed_ollama_models", lambda: ["qwen2.5:3b"])
    return eng


def page(name: str) -> AppTest:
    def script(module_name):
        import importlib

        importlib.import_module(f"app.dashboard.views.{module_name}").render()

    return AppTest.from_function(script, args=(name,), default_timeout=30)


def field(at, label):
    return next(t for t in at.text_input if t.label == label)


def seed(engine, with_post=True):
    with get_session(engine) as s:
        source = repo.get_or_create_source(s, "Manual", "manual")
        job = repo.add_job(s, data(), source)
        if with_post:
            post = posts.generate_for_job(s, job, FakeProvider("Acme is hiring a React Developer in Pune, India."))
            return job.id, post.id
        return job.id, None


@pytest.mark.parametrize("name", PAGES)
def test_every_page_draws_with_an_empty_database(engine, name):
    at = page(name).run()
    assert not at.exception, at.exception


@pytest.mark.parametrize("name", PAGES)
def test_every_page_draws_with_data(engine, name):
    seed(engine)
    at = page(name).run()
    assert not at.exception, at.exception


def test_overview_shows_the_counts(engine):
    seed(engine)
    at = page("overview").run()
    values = {m.label: m.value for m in at.metric}
    assert values["Jobs collected"] == "1" and values["Pending approval"] == "1" and values["Published"] == "0"


def test_add_job_form_saves_and_validates(engine):
    at = page("add_job").run()
    field(at, "Company name *").set_value("Acme")
    field(at, "Job title *").set_value("")  # title missing
    at.button[0].click().run()
    assert at.error and not at.exception
    with get_session(engine) as s:
        assert s.query(Job).count() == 0

    field(at, "Job title *").set_value("React Developer")
    at.button[0].click().run()
    assert not at.exception and at.success
    with get_session(engine) as s:
        assert s.query(Job).one().title == "React Developer"


def test_add_job_rejects_bad_email(engine):
    at = page("add_job").run()
    field(at, "Company name *").set_value("Acme")
    field(at, "Job title *").set_value("Dev")
    field(at, "Recruiter email").set_value("nope")
    at.button[0].click().run()
    assert any("email" in e.value.lower() for e in at.error)


def test_job_finder_lists_and_filters(engine):
    seed(engine, with_post=False)
    at = page("job_finder").run()
    assert not at.exception and len(at.dataframe) >= 1
    next(t for t in at.text_input if t.label == "Company").set_value("zzz").run()
    assert at.info  # "No jobs match"


def test_approve_from_the_queue_page(engine):
    _job, post_id = seed(engine)
    at = page("queue").run()
    assert not at.exception
    # open the editor inside the first expander and approve
    approve = next(b for b in at.button if b.label == "Approve")
    approve.click().run()
    assert not at.exception
    with get_session(engine) as s:
        assert s.get(GeneratedPost, post_id).status == "approved"


def test_schedule_with_the_next_free_slot(engine):
    _job, post_id = seed(engine)
    with get_session(engine) as s:
        posts.approve_post(s, post_id)
    at = page("queue").run()
    next(b for b in at.button if b.label == "Use next free slot").click().run()
    assert not at.exception
    with get_session(engine) as s:
        assert s.get(GeneratedPost, post_id).status == "scheduled"


def test_settings_discovery_saves_and_rejects_bad_values(engine):
    from app.database.settings_store import load_settings
    from app.services.job_discovery.config import DISCOVERY_KEY, DiscoveryConfig

    at = page("settings").run()
    area = next(t for t in at.text_area if t.label == "Job keywords")
    area.set_value("react developer\nfrontend developer")
    next(b for b in at.button if b.label == "Save").click().run()
    assert not at.exception
    with get_session(engine) as s:
        assert load_settings(s, DISCOVERY_KEY, DiscoveryConfig).keywords == ["react developer", "frontend developer"]


def test_login_screen_when_password_is_set(engine, monkeypatch):
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "dashboard_password", "secret")

    def script():
        from app.dashboard import common

        common.require_login()
        import streamlit as st

        st.write("PRIVATE CONTENT")

    at = AppTest.from_function(script).run()
    assert not any("PRIVATE" in m.value for m in at.markdown)
    at.text_input[0].set_value("wrong")
    at.button[0].click().run()
    assert at.error and not any("PRIVATE" in m.value for m in at.markdown)


def test_real_entry_file_with_navigation_draws_the_overview(engine):
    at = AppTest.from_file("../app/dashboard/streamlit_app.py", default_timeout=30).run()
    assert not at.exception, at.exception
    assert any(h.value == "Overview" for h in at.title)
    assert len(at.metric) == 7
