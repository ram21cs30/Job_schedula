import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from cryptography.fernet import Fernet

from app.config import get_settings
from app.database import repository as repo
from app.database.models import PostAnalytics, PublishedPost
from app.database.session import get_session, init_db, make_engine
from app.services.analytics import collector, reports
from app.services.linkedin import client as li_client
from app.services.linkedin import credentials, oauth
from app.services.scheduling import publishing, queue
from app.services.scheduling.settings import ScheduleSettings
from app.services.ai_content import posts
from tests.test_posts import FakeProvider, data

NOW = datetime(2026, 11, 30, 12, 0, tzinfo=UTC)


@pytest.fixture(autouse=True)
def configured(monkeypatch):
    monkeypatch.setattr(get_settings(), "token_encryption_key", Fernet.generate_key().decode())
    monkeypatch.setattr(get_settings(), "linkedin_organization_id", "")


@pytest.fixture
def engine():
    eng = make_engine("sqlite://")
    init_db(eng)
    return eng


def publish(engine, n, *, title="React Developer", style=None, urn=None, method="api", hour=6, image=False):
    """Create a published post directly."""
    with get_session(engine) as s:
        source = repo.get_or_create_source(s, "Manual", "manual")
        job = repo.add_job(s, data(title=title, application_link=f"https://acme.example/{n}"), source)
        post = posts.generate_for_job(s, job, FakeProvider(f"Opening {n}"), style=style)
        if image:
            post.image_path = "x.png"
        post.status = "published"
        record = PublishedPost(
            post_id=post.id, platform="linkedin", method=method, external_id=urn,
            published_at=NOW - timedelta(days=1, hours=-hour + 12), result="ok",
        )
        s.add(record)
        s.flush()
        return record.id


def connect(engine):
    with get_session(engine) as s:
        credentials.save_tokens(s, oauth.TokenResponse("AT", 86400 * 30), NOW)
        credentials.set_organization(s, "555")


def mock(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


# ---------- categories ----------


@pytest.mark.parametrize("title,expected", [
    ("Senior React Developer", "Frontend"), ("Full Stack Engineer", "Full stack"),
    ("DevOps Engineer", "DevOps / Cloud"), ("Data Analyst", "Data / AI"), ("QA Engineer", "QA / Testing"),
    ("Python Developer", "Backend"), ("Android Developer", "Mobile"), ("Cybersecurity Engineer", "Security"),
    ("Product Manager", "Product / Design / Management"), ("Chef", "Other"),
])
def test_categories(title, expected):
    assert reports.categorize_title(title) == expected


# ---------- API fetch ----------


def stats_payload():
    return {"elements": [{"share": "urn:li:share:1", "totalShareStatistics": {
        "impressionCount": 1200, "uniqueImpressionsCount": 900, "clickCount": 40,
        "likeCount": 30, "commentCount": 5, "shareCount": 2, "engagement": 0.064}}]}


def test_share_statistics_request_and_parse():
    seen = {}

    def handler(request):
        seen["url"] = str(request.url)
        return httpx.Response(200, json=stats_payload())

    result = li_client.LinkedInClient("AT", "202611", mock(handler)).get_share_statistics("555", ["urn:li:share:1"])
    assert result["urn:li:share:1"]["impressionCount"] == 1200
    assert "q=organizationalEntity" in seen["url"] and "shares=List(urn%3Ali%3Ashare%3A1)" in seen["url"]
    assert "urn%3Ali%3Aorganization%3A555" in seen["url"]


def test_share_statistics_permission_error_explains():
    client = mock(lambda r: httpx.Response(403, json={"message": "denied"}))
    with pytest.raises(li_client.LinkedInAPIError, match="r_organization_social"):
        li_client.LinkedInClient("AT", "202611", client).get_share_statistics("555", ["urn:li:share:1"])


def test_collect_saves_snapshot_and_skips_missing(engine):
    connect(engine)
    a = publish(engine, 1, urn="urn:li:share:1")
    publish(engine, 2, urn="urn:li:share:2")  # LinkedIn returns nothing for this one
    result = collector.collect_metrics(engine, mock(lambda r: httpx.Response(200, json=stats_payload())), NOW)
    assert (result.checked, result.saved, result.no_data) == (2, 1, 1)
    with get_session(engine) as s:
        snap = s.query(PostAnalytics).one()
        assert snap.published_id == a and snap.impressions == 1200 and snap.reactions == 30 and snap.source == "api"


def test_collect_ignores_manual_posts_and_old_posts(engine):
    connect(engine)
    publish(engine, 1, urn=None, method="manual")
    with get_session(engine) as s:
        old = publish(engine, 2, urn="urn:li:share:2")
    with get_session(engine) as s:
        s.get(PublishedPost, old).published_at = NOW - timedelta(days=200)
    called = []
    result = collector.collect_metrics(engine, mock(lambda r: called.append(1) or httpx.Response(200, json={})), NOW)
    assert result.checked == 0 and called == []


def test_collect_without_login_is_a_clean_skip(engine):
    result = collector.collect_metrics(engine, mock(lambda r: httpx.Response(500)), NOW)
    assert result.skipped_reason and result.saved == 0


def test_collect_permission_error_is_reported_not_raised(engine):
    connect(engine)
    publish(engine, 1, urn="urn:li:share:1")
    result = collector.collect_metrics(engine, mock(lambda r: httpx.Response(403, json={"message": "x"})), NOW)
    assert result.saved == 0 and "403" in result.errors[0]


def test_manual_metrics(engine):
    rid = publish(engine, 1, method="manual")
    with get_session(engine) as s:
        row = collector.add_manual_metrics(s, rid, impressions=500, reactions=20)
        assert row.source == "manual" and row.comments is None
        with pytest.raises(ValueError):
            collector.add_manual_metrics(s, rid, impressions=-1)
        with pytest.raises(LookupError):
            collector.add_manual_metrics(s, 999, impressions=1)


# ---------- report ----------


def build(engine):
    with get_session(engine) as s:
        return reports.build_report(reports.load_rows(s, NOW - timedelta(days=7), NOW), NOW - timedelta(days=7), NOW, "Asia/Kolkata")


def test_report_with_no_posts_says_so(engine):
    assert "nothing to analyse" in build(engine)


def test_report_without_numbers_does_not_invent_any(engine):
    publish(engine, 1, urn=None, method="manual")
    text = build(engine)
    assert "No numbers are available" in text and "Top posts" not in text and "Avg impressions" not in text


def test_report_with_numbers(engine):
    ids = [publish(engine, i, title="React Developer" if i < 3 else "DevOps Engineer", urn=f"urn:li:share:{i}", hour=5 + i, image=i % 2 == 0)
           for i in range(1, 5)]
    with get_session(engine) as s:
        for n, rid in enumerate(ids, start=1):
            collector.record_snapshot(s, rid, {"impressionCount": n * 100, "likeCount": n, "commentCount": 1, "shareCount": 0})
        collector.add_manual_metrics(s, ids[0], impressions=999, reactions=9)  # newer snapshot wins
    text = build(engine)
    assert "Posts published: **4**" in text and "**4** of 4" in text
    assert "| Frontend | 2 | 2 |" in text and "| DevOps / Cloud | 2 | 2 |" in text
    assert "999" in text  # latest snapshot of post 1
    assert "small sample" in text  # groups of 2 are below the minimum
    assert "with image" in text and "text only" in text


def test_report_marks_posts_missing_numbers(engine):
    rid = publish(engine, 1, urn="urn:li:share:1")
    publish(engine, 2, method="manual")
    with get_session(engine) as s:
        collector.record_snapshot(s, rid, {"impressionCount": 100})
    text = build(engine)
    assert "**1** of 2" in text and "Data limits" in text


def test_generate_weekly_report_writes_file(engine, tmp_path):
    publish(engine, 1, urn="urn:li:share:1")
    text, path = reports.generate_weekly_report(engine, "Asia/Kolkata", NOW, out_dir=tmp_path)
    assert path.exists() and path.read_text(encoding="utf-8") == text and path.name == "weekly_2026-11-30.md"
