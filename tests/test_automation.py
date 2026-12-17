from datetime import UTC, datetime, timedelta

import pytest
from apscheduler.schedulers.background import BackgroundScheduler

from app import worker
from app.database import repository as repo
from app.database.models import GeneratedPost, Job, PublishedPost, ScheduledPost
from app.database.session import get_session, init_db, make_engine
from app.database.settings_store import save_settings
from app.models.job import JobData
from app.services.ai_content import posts
from app.services.ai_content.base import AIProvider, AIProviderError
from app.services.automation import workflow
from app.services.automation.settings import AUTOMATION_KEY, AutomationSettings
from app.services.job_discovery.base import JobSourceAdapter, RawJob
from app.services.job_discovery.config import DISCOVERY_KEY, DiscoveryConfig
from app.services.publishers.base import PublishResult, Publisher
from app.services.scheduling import publishing
from app.services.scheduling.settings import SCHEDULE_KEY, ScheduleSettings
from tests.test_posts import FakeProvider, data

NOW = datetime(2026, 11, 30, 5, 0, tzinfo=UTC)  # Monday 10:30 India


@pytest.fixture
def engine():
    eng = make_engine("sqlite://")
    init_db(eng)
    return eng


def settings(engine, **kw):
    with get_session(engine) as s:
        save_settings(s, AUTOMATION_KEY, AutomationSettings(make_images=False, **kw))


def add_jobs(engine, n=3, source="Manual", source_type="manual", **kw):
    with get_session(engine) as s:
        src = repo.get_or_create_source(s, source, source_type)
        return [
            repo.add_job(s, data(title=f"Role {i}", application_link=f"https://acme.example/{source.replace(chr(32), chr(45))}/{i}", **kw), src).id
            for i in range(n)
        ]


class Down(AIProvider):
    def generate(self, prompt, system=None):
        raise AIProviderError("Ollama is not running")


class Source(JobSourceAdapter):
    name, source_type = "Fake source", "api"

    def fetch(self, config):
        return [RawJob(external_id="1", company="Acme", title="React Developer", location="Pune", application_link="https://acme.example/new")]


# ---------- settings ----------


def test_defaults_are_safe():
    s = AutomationSettings()
    assert not s.auto_generate and s.require_approval and not s.auto_publish_enabled and not s.can_auto_publish


def test_auto_publish_needs_both_switches():
    assert not AutomationSettings(auto_publish_enabled=True).can_auto_publish
    assert not AutomationSettings(require_approval=False).can_auto_publish
    assert AutomationSettings(auto_publish_enabled=True, require_approval=False).can_auto_publish


@pytest.mark.parametrize("bad", [dict(platforms=[]), dict(platforms=["myspace"]), dict(enabled_styles=["roundup"]), dict(drafts_per_run=0)])
def test_bad_automation_settings(bad):
    with pytest.raises(ValueError):
        AutomationSettings(**bad)


# ---------- cycle ----------


def test_nothing_happens_when_automation_is_off(engine):
    add_jobs(engine)
    result = workflow.run_cycle(engine, FakeProvider(), adapters=[], now=NOW)
    assert result.drafts_created == 0
    with get_session(engine) as s:
        assert s.query(GeneratedPost).count() == 0


def test_drafts_wait_for_approval_and_respect_the_limit(engine):
    settings(engine, auto_generate=True, drafts_per_run=2)
    add_jobs(engine, 3)
    result = workflow.run_cycle(engine, FakeProvider("Hello Acme"), adapters=[], now=NOW)
    assert result.drafts_created == 2 and result.scheduled == 0 and result.auto_approved == 0
    with get_session(engine) as s:
        assert {p.status for p in s.query(GeneratedPost)} == {"pending_approval"}


def test_second_cycle_does_not_duplicate_posts(engine):
    settings(engine, auto_generate=True, drafts_per_run=10)
    add_jobs(engine, 2)
    workflow.run_cycle(engine, FakeProvider("Hello Acme"), adapters=[], now=NOW)
    again = workflow.run_cycle(engine, FakeProvider("Hello Acme"), adapters=[], now=NOW)
    assert again.drafts_created == 0
    with get_session(engine) as s:
        assert s.query(GeneratedPost).count() == 2


def test_ai_down_is_reported_and_stops_drafting(engine):
    settings(engine, auto_generate=True)
    add_jobs(engine, 3)
    result = workflow.run_cycle(engine, Down(), adapters=[], now=NOW)
    assert result.drafts_created == 0 and "Ollama is not running" in result.errors[0] and len(result.errors) == 1


def test_discovery_then_draft_in_one_cycle(engine):
    settings(engine, auto_generate=True)
    with get_session(engine) as s:
        save_settings(s, DISCOVERY_KEY, DiscoveryConfig(locations=[], verify_links=False))
    result = workflow.run_cycle(engine, FakeProvider("Hello Acme"), adapters=[Source()], now=NOW)
    assert result.new_jobs == 1 and result.drafts_created == 1


def test_failed_discovery_does_not_stop_drafting(engine):
    class Broken(Source):
        def fetch(self, config):
            raise RuntimeError("boom")

    settings(engine, auto_generate=True)
    add_jobs(engine, 1)
    result = workflow.run_cycle(engine, FakeProvider("Hello Acme"), adapters=[Broken()], now=NOW)
    assert result.drafts_created == 1 and any("Fake source" in e for e in result.errors)


def test_extra_platforms_get_copies_that_need_their_own_approval(engine):
    settings(engine, auto_generate=True, platforms=["linkedin", "telegram"])
    add_jobs(engine, 1)
    workflow.run_cycle(engine, FakeProvider("Hello Acme"), adapters=[], now=NOW)
    with get_session(engine) as s:
        assert sorted((p.platform, p.status) for p in s.query(GeneratedPost)) == [("linkedin", "pending_approval"), ("telegram", "pending_approval")]


def test_recently_posted_duplicate_job_is_skipped(engine):
    settings(engine, auto_generate=True)
    first, second = add_jobs(engine, 1), None
    with get_session(engine) as s:
        src = repo.get_or_create_source(s, "Other", "manual")
        copy = repo.add_job(s, data(title="Role 0", application_link="https://other.example/x"), src)  # same company/title/location
        s.get(Job, first[0]).status = "posted"
        second = copy.id
    workflow.run_cycle(engine, FakeProvider("Hello Acme"), adapters=[], now=NOW)
    with get_session(engine) as s:
        assert s.query(GeneratedPost).filter_by(job_id=second).count() == 0


def test_approved_post_is_scheduled_automatically(engine):
    settings(engine, auto_generate=False, auto_schedule_approved=True)
    [job_id] = add_jobs(engine, 1)
    with get_session(engine) as s:
        post = posts.generate_for_job(s, s.get(Job, job_id), FakeProvider("Hello Acme"))
        posts.approve_post(s, post.id)
    result = workflow.run_cycle(engine, None, adapters=[], now=NOW)
    assert result.scheduled == 1
    with get_session(engine) as s:
        entry = s.query(ScheduledPost).one()
        assert entry.scheduled_for.replace(tzinfo=UTC) == datetime(2026, 11, 30, 5, 30, tzinfo=UTC)  # 11:00 India


def test_auto_schedule_can_be_switched_off(engine):
    settings(engine, auto_schedule_approved=False)
    [job_id] = add_jobs(engine, 1)
    with get_session(engine) as s:
        posts.approve_post(s, posts.generate_for_job(s, s.get(Job, job_id), FakeProvider("Hello Acme")).id)
    assert workflow.run_cycle(engine, None, adapters=[], now=NOW).scheduled == 0


def test_post_for_a_job_that_expired_is_cancelled_not_scheduled(engine):
    settings(engine)
    [job_id] = add_jobs(engine, 1)
    with get_session(engine) as s:
        post = posts.generate_for_job(s, s.get(Job, job_id), FakeProvider("Hello Acme"))
        posts.approve_post(s, post.id)
        s.get(Job, job_id).status = "expired"
    result = workflow.run_cycle(engine, None, adapters=[], now=NOW)
    assert result.scheduled == 0 and result.cancelled_closed == 1


def test_expired_job_is_not_published_even_if_already_queued(engine):
    settings(engine)
    [job_id] = add_jobs(engine, 1)
    with get_session(engine) as s:
        posts.approve_post(s, posts.generate_for_job(s, s.get(Job, job_id), FakeProvider("Hello Acme")).id)
    workflow.run_cycle(engine, None, adapters=[], now=NOW)
    with get_session(engine) as s:
        s.get(Job, job_id).status = "expired"

    class Pub(Publisher):
        platform, calls = "linkedin", []

        def is_configured(self):
            return True

        def publish(self, text, image_path=None, image_alt=None):
            self.calls.append(text)
            return PublishResult(ok=True)

    pub = Pub()
    out = publishing.publish_due(engine, {"linkedin": pub}, now=NOW + timedelta(hours=1))
    assert pub.calls == [] and "no longer open" in out[0].message


# ---------- auto publish rules ----------


def full_auto(engine, **kw):
    settings(engine, auto_generate=True, auto_publish_enabled=True, require_approval=False, trusted_sources=["Trusted"], **kw)


def test_trusted_clean_post_is_approved_and_scheduled_without_a_human(engine):
    full_auto(engine)
    add_jobs(engine, 1, source="Trusted", source_type="api")
    result = workflow.run_cycle(engine, FakeProvider("Acme is hiring a Role 0 in Pune, India"), adapters=[], now=NOW)
    assert (result.drafts_created, result.auto_approved, result.scheduled) == (1, 1, 1)


def test_untrusted_source_still_needs_a_human(engine):
    full_auto(engine)
    add_jobs(engine, 1, source="Somewhere else", source_type="api")
    result = workflow.run_cycle(engine, FakeProvider("Acme is hiring"), adapters=[], now=NOW)
    assert result.auto_approved == 0 and result.scheduled == 0


def test_any_warning_blocks_auto_approval(engine):
    full_auto(engine)
    add_jobs(engine, 1, source="Trusted", source_type="api")
    result = workflow.run_cycle(engine, FakeProvider("Join our dynamic team at Acme!"), adapters=[], now=NOW)
    assert result.drafts_created == 1 and result.auto_approved == 0


def test_trusted_source_without_the_switches_still_needs_a_human(engine):
    settings(engine, auto_generate=True, trusted_sources=["Trusted"])  # defaults: approval required
    add_jobs(engine, 1, source="Trusted", source_type="api")
    assert workflow.run_cycle(engine, FakeProvider("Acme is hiring"), adapters=[], now=NOW).auto_approved == 0


# ---------- worker ----------


def test_worker_registers_all_tasks_with_settings_from_the_database(engine):
    with get_session(engine) as s:
        save_settings(s, DISCOVERY_KEY, DiscoveryConfig(interval_hours=3))
        save_settings(s, SCHEDULE_KEY, ScheduleSettings(timezone="Asia/Kolkata"))
    scheduler = worker.build_scheduler(engine, publishers={}, scheduler=BackgroundScheduler(timezone="Asia/Kolkata"))
    ids = {job.id for job in scheduler.get_jobs()}
    assert ids == {"cycle", "publish", "analytics", "weekly", "maintenance", "reload"}
    assert scheduler.get_job("cycle").trigger.interval == timedelta(hours=3)
    assert scheduler.get_job("publish").trigger.interval == timedelta(seconds=60)
    assert scheduler.get_job("cycle").max_instances == 1


def test_a_crashing_task_does_not_raise():
    def boom():
        raise RuntimeError("x")

    worker._safe("boom", boom)()  # must not raise


def test_reload_picks_up_new_interval(engine):
    scheduler = worker.build_scheduler(engine, publishers={}, scheduler=BackgroundScheduler(timezone="Asia/Kolkata"))
    scheduler.start(paused=True)
    try:
        with get_session(engine) as s:
            save_settings(s, DISCOVERY_KEY, DiscoveryConfig(interval_hours=12))
        scheduler.get_job("reload").func()
        assert scheduler.get_job("cycle").trigger.interval == timedelta(hours=12)
    finally:
        scheduler.shutdown(wait=False)
