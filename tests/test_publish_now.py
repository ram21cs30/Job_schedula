"""The 'Publish now' button: one scheduled post goes out immediately, and you see exactly what happened."""

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.database.models import GeneratedPost, Job, PublishedPost, ScheduledPost
from app.database.session import get_engine, get_session, init_db, make_engine
from app.main import app
from app.services.publishers.base import PublishResult, Publisher
from tests.test_posts import FakeProvider


class FakePublisher(Publisher):
    def __init__(self, platform="linkedin", result=None, configured=True):
        self.platform = platform
        self.result = result or PublishResult(ok=True, external_id="urn:li:share:1", url="https://li.example/1")
        self.configured = configured
        self.calls = []

    def is_configured(self):
        return self.configured

    def publish(self, text, image_path=None, image_alt=None):
        self.calls.append(text)
        return self.result


@pytest.fixture
def engine():
    eng = make_engine("sqlite://")
    init_db(eng)
    return eng


@pytest.fixture
def api(engine, monkeypatch):
    app.dependency_overrides[get_engine] = lambda: engine
    monkeypatch.setattr("app.api.posts.provider_from_settings", lambda eng: FakeProvider("Acme is hiring a React Developer."))
    monkeypatch.setattr("app.api.system.installed_ollama_models", lambda timeout=1.5: ["m"])
    yield TestClient(app)
    app.dependency_overrides.clear()


def use(monkeypatch, *publishers):
    monkeypatch.setattr("app.api.queue.build_publishers", lambda eng: {p.platform: p for p in publishers})


def scheduled(api, n=0, platform="linkedin") -> dict:
    job = api.post("/api/jobs", json={"company": "Acme", "title": f"Role {n}", "application_link": f"https://acme.example/{n}"}).json()["job"]
    post = api.post("/api/posts", json={"job_id": job["id"], "platform": platform}).json()
    api.post(f"/api/posts/{post['id']}/approve")
    when = (datetime.now(UTC) + timedelta(days=3, hours=n)).isoformat()
    return api.post("/api/queue", json={"post_id": post["id"], "when": when, "ignore_limits": True}).json()


def test_publishes_right_away_and_records_it(api, engine, monkeypatch):
    pub = FakePublisher()
    use(monkeypatch, pub)
    entry = scheduled(api)
    body = api.post(f"/api/queue/{entry['id']}/publish-now").json()
    assert body["status"] == "published" and body["entry"]["status"] == "published" and len(pub.calls) == 1
    with get_session(engine) as s:
        record = s.query(PublishedPost).one()
        assert (record.external_id, record.method) == ("urn:li:share:1", "api")
        assert s.query(GeneratedPost).one().status == "published" and s.query(Job).one().status == "posted"


def test_a_failure_is_explained_and_nothing_is_recorded(api, engine, monkeypatch):
    use(monkeypatch, FakePublisher(result=PublishResult(ok=False, error="Meta answered 190. The token expired.")))
    entry = scheduled(api)
    body = api.post(f"/api/queue/{entry['id']}/publish-now").json()
    assert body["status"] == "failed" and "token expired" in body["message"] and body["entry"]["last_error"]
    with get_session(engine) as s:
        assert s.query(PublishedPost).count() == 0 and s.query(ScheduledPost).one().status == "failed"


def test_a_safe_failure_is_scheduled_for_a_retry(api, monkeypatch):
    use(monkeypatch, FakePublisher(result=PublishResult(ok=False, error="slow down", retryable=True)))
    entry = scheduled(api)
    body = api.post(f"/api/queue/{entry['id']}/publish-now").json()
    assert body["status"] == "retry_scheduled" and body["entry"]["status"] == "scheduled" and body["entry"]["next_attempt_at"]


def test_an_unknown_outcome_is_flagged_and_never_retried_by_itself(api, monkeypatch):
    use(monkeypatch, FakePublisher(result=PublishResult(ok=False, error="connection broke", outcome_unknown=True)))
    entry = scheduled(api)
    body = api.post(f"/api/queue/{entry['id']}/publish-now").json()
    assert body["status"] == "failed" and body["entry"]["outcome_unknown"] is True


def test_a_platform_that_is_not_connected_is_refused_with_a_reason(api, monkeypatch):
    pub = FakePublisher(configured=False)
    use(monkeypatch, pub)
    entry = scheduled(api)
    response = api.post(f"/api/queue/{entry['id']}/publish-now")
    assert response.status_code == 409 and "not connected" in response.json()["detail"] and pub.calls == []


def test_only_scheduled_posts_can_be_published_now(api, monkeypatch):
    use(monkeypatch, FakePublisher())
    entry = scheduled(api)
    api.post(f"/api/queue/{entry['id']}/cancel")
    assert api.post(f"/api/queue/{entry['id']}/publish-now").status_code == 409
    assert api.post("/api/queue/999/publish-now").status_code == 404


def test_pressing_it_twice_never_posts_twice(api, monkeypatch):
    pub = FakePublisher()
    use(monkeypatch, pub)
    entry = scheduled(api)
    assert api.post(f"/api/queue/{entry['id']}/publish-now").json()["status"] == "published"
    assert api.post(f"/api/queue/{entry['id']}/publish-now").status_code == 409
    assert len(pub.calls) == 1


def test_it_publishes_only_the_chosen_post_not_others_that_are_due(api, engine, monkeypatch):
    pub = FakePublisher()
    use(monkeypatch, pub)
    first, second = scheduled(api, 0), scheduled(api, 1)
    with get_session(engine) as s:
        s.get(ScheduledPost, second["id"]).scheduled_for = datetime.now(UTC) - timedelta(hours=1)  # also due
    assert api.post(f"/api/queue/{first['id']}/publish-now").json()["status"] == "published"
    assert len(pub.calls) == 1
    with get_session(engine) as s:
        assert s.get(ScheduledPost, second["id"]).status == "scheduled"  # left for the worker
