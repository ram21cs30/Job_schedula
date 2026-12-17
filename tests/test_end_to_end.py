"""The whole journey of one job, with fake network, fake AI and a fake publisher."""

from datetime import UTC, datetime, timedelta

import httpx
import pytest

from app.database.models import GeneratedPost, Job, PublishedPost, ScheduledPost
from app.database.session import get_session, init_db, make_engine
from app.database.settings_store import save_settings
from app.services.ai_content import posts
from app.services.analytics import collector, reports
from app.services.automation import workflow
from app.services.automation.settings import AUTOMATION_KEY, AutomationSettings
from app.services.job_discovery import http as http_module
from app.services.job_discovery.config import DISCOVERY_KEY, DiscoveryConfig
from app.services.job_discovery.greenhouse import GreenhouseAdapter
from app.services.publishers.base import PublishResult, Publisher
from app.services.scheduling import publishing, queue
from app.services.scheduling.settings import ScheduleSettings
from tests.test_posts import FakeProvider

MON_1030_IST = datetime(2026, 11, 30, 5, 0, tzinfo=UTC)

BOARD = {"jobs": [
    {"id": 1, "title": "React Developer", "location": {"name": "Pune, India"}, "absolute_url": "https://boards.example/acme/1",
     "content": "&lt;p&gt;Build web apps with React.&lt;/p&gt;", "updated_at": "2026-11-20T10:00:00Z"},
    {"id": 2, "title": "Sales Manager", "location": {"name": "Berlin, Germany"}, "absolute_url": "https://boards.example/acme/2", "content": ""},
]}  # fmt: skip


class RecordingPublisher(Publisher):
    platform = "linkedin"

    def __init__(self):
        self.published = []

    def is_configured(self):
        return True

    def publish(self, text, image_path=None, image_alt=None):
        self.published.append(text)
        return PublishResult(ok=True, external_id=f"urn:li:share:{len(self.published)}", url="https://li.example/p")


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    monkeypatch.setattr(http_module, "sleep", lambda _s: None)
    http_module._last_call.clear()


def test_job_to_published_post_to_report():
    engine = make_engine("sqlite://")
    init_db(engine)
    adapter = GreenhouseAdapter(
        "acme",
        httpx.Client(transport=httpx.MockTransport(
            lambda r: httpx.Response(200, json=BOARD if r.url.path.endswith("/jobs") else {"name": "Acme Corp"})
        )),
    )
    with get_session(engine) as s:
        save_settings(s, DISCOVERY_KEY, DiscoveryConfig(keywords="react", locations="India", verify_links=False))
        save_settings(s, AUTOMATION_KEY, AutomationSettings(auto_generate=True, make_images=False))
        save_settings(s, "schedule", ScheduleSettings())

    # 1. discovery finds only the matching job, 2. a draft is written, 3. nothing is published yet
    cycle = workflow.run_cycle(engine, FakeProvider("Acme Corp is hiring a React Developer in Pune, India."), adapters=[adapter], now=MON_1030_IST)
    assert (cycle.new_jobs, cycle.drafts_created, cycle.scheduled) == (1, 1, 0)
    with get_session(engine) as s:
        post = s.query(GeneratedPost).one()
        assert post.status == "pending_approval" and "https://boards.example/acme/1" in post.content
        assert s.query(Job).count() == 1  # the Berlin sales job was filtered out
        post_id = post.id

    # 4. you read and approve it
    with get_session(engine) as s:
        posts.approve_post(s, post_id)

    # 5. the next cycle schedules it into the 11:00 India slot
    cycle = workflow.run_cycle(engine, FakeProvider("unused"), adapters=[], now=MON_1030_IST)
    assert cycle.scheduled == 1
    with get_session(engine) as s:
        assert s.query(ScheduledPost).one().scheduled_for.replace(tzinfo=UTC) == datetime(2026, 11, 30, 5, 30, tzinfo=UTC)

    # 6. at 10:59 India time nothing is published, at 11:01 it is
    publisher = RecordingPublisher()
    assert publishing.publish_due(engine, {"linkedin": publisher}, now=MON_1030_IST + timedelta(minutes=29)) == []
    outcome = publishing.publish_due(engine, {"linkedin": publisher}, now=MON_1030_IST + timedelta(minutes=31))
    assert [o.status for o in outcome] == ["published"] and len(publisher.published) == 1

    # 7. running everything again never posts twice, and never drafts the same job again
    publishing.publish_due(engine, {"linkedin": publisher}, now=MON_1030_IST + timedelta(hours=2))
    again = workflow.run_cycle(engine, FakeProvider("Acme Corp is hiring"), adapters=[adapter], now=MON_1030_IST + timedelta(hours=3))
    assert len(publisher.published) == 1 and again.drafts_created == 0
    with get_session(engine) as s:
        assert s.query(PublishedPost).count() == 1
        assert s.query(Job).one().status == "posted"
        with pytest.raises(posts.PostError):  # a posted job can never get another post
            posts.generate_for_job(s, s.query(Job).one(), FakeProvider("x"))

    # 8. numbers are typed in by hand, the report uses them and says what it is
    with get_session(engine) as s:
        collector.add_manual_metrics(s, s.query(PublishedPost).one().id, impressions=800, reactions=25, comments=3)
    text, _path = reports.generate_weekly_report(engine, "Asia/Kolkata", MON_1030_IST + timedelta(days=1), out_dir=__import__("pathlib").Path(__import__("tempfile").mkdtemp()))
    assert "Posts published: **1**" in text and "800" in text and "Frontend" in text
