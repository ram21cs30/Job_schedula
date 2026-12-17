import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from app.database import repository as repo
from app.database.models import ExecutionLog, Job
from app.database.session import get_session, init_db, make_engine
from app.services.job_discovery import http as http_module
from app.services.job_discovery.base import JobSourceAdapter, RawJob, SourceError
from app.services.job_discovery.config import DiscoveryConfig, RssFeedConfig
from app.services.job_discovery.greenhouse import GreenhouseAdapter
from app.services.job_discovery.http import polite_get, safe_url
from app.services.job_discovery.lever import LeverAdapter
from app.services.job_discovery.registry import build_adapters
from app.services.job_discovery.rss import RssAdapter
from app.services.job_processing import duplicates, pipeline, verify
from app.services.job_processing.filters import matches
from app.models.job import JobData
from app.utils.text import html_to_text


@pytest.fixture(autouse=True)
def no_real_waiting(monkeypatch):
    monkeypatch.setattr(http_module, "sleep", lambda _s: None)
    http_module._last_call.clear()


@pytest.fixture
def engine():
    eng = make_engine("sqlite://")
    init_db(eng)
    return eng


def client_for(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


# ---------- helpers ----------


def test_html_to_text_handles_escaped_html():
    text = html_to_text("&lt;p&gt;Hello &amp;amp; welcome&lt;/p&gt;&lt;ul&gt;&lt;li&gt;React&lt;/li&gt;&lt;/ul&gt;")
    assert "Hello & welcome" in text and "React" in text and "<" not in text


def test_html_to_text_empty_and_scripts():
    assert html_to_text("   ") is None
    assert html_to_text(None) is None
    assert "alert" not in html_to_text("<p>Hi</p><script>alert(1)</script>")


def test_safe_url_drops_query():
    assert safe_url("https://api.x.com/v1/jobs?app_key=SECRET") == "api.x.com/v1/jobs"


# ---------- polite_get ----------


def test_retries_then_succeeds():
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(503) if len(calls) < 3 else httpx.Response(200, json={"ok": 1})

    assert polite_get("https://x.test/a", client=client_for(handler)).json() == {"ok": 1}
    assert len(calls) == 3


def test_gives_up_with_safe_message():
    def handler(request):
        return httpx.Response(500)

    with pytest.raises(SourceError) as info:
        polite_get("https://x.test/a?app_key=SECRET", params=None, client=client_for(handler))
    assert "SECRET" not in str(info.value)


def test_client_error_is_not_retried():
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(404)

    with pytest.raises(SourceError):
        polite_get("https://x.test/a", client=client_for(handler))
    assert len(calls) == 1


# ---------- adapters ----------

GREENHOUSE_JOBS = {
    "jobs": [
        {"id": 1, "title": "React Developer", "location": {"name": "Bengaluru, India"},
         "absolute_url": "https://boards.greenhouse.io/acme/jobs/1",
         "updated_at": "2026-11-01T10:00:00-05:00",
         "content": "&lt;p&gt;Build UIs with &lt;b&gt;React&lt;/b&gt;&lt;/p&gt;"},
        {"id": 2, "title": "Sales Manager", "location": {"name": "Remote - US"},
         "absolute_url": "https://boards.greenhouse.io/acme/jobs/2", "content": ""},
    ]
}  # fmt: skip


def greenhouse_handler(request: httpx.Request) -> httpx.Response:
    if request.url.path.endswith("/jobs"):
        return httpx.Response(200, json=GREENHOUSE_JOBS)
    return httpx.Response(200, json={"name": "Acme Corp"})


def test_greenhouse_parsing():
    jobs = GreenhouseAdapter("acme", client_for(greenhouse_handler)).fetch(DiscoveryConfig())
    assert [j.external_id for j in jobs] == ["acme:1", "acme:2"]
    first = jobs[0]
    assert first.company == "Acme Corp" and first.location == "Bengaluru, India"
    assert "React" in first.description and "<" not in first.description
    assert first.posted_at is not None
    assert jobs[1].work_mode == "remote"


def test_lever_parsing():
    payload = [
        {"id": "abc", "text": "Python Developer", "categories": {"location": "Pune, India"},
         "hostedUrl": "https://jobs.lever.co/acme/abc", "descriptionPlain": "Write Python",
         "workplaceType": "hybrid", "createdAt": 1790000000000,
         "salaryRange": {"min": 1000000, "max": 2000000, "currency": "INR", "interval": "per-year-salary"}}
    ]  # fmt: skip
    adapter = LeverAdapter("acme-co", client_for(lambda r: httpx.Response(200, json=payload)))
    job = adapter.fetch(DiscoveryConfig())[0]
    assert job.company == "Acme Co" and job.work_mode == "hybrid"
    assert job.application_link == "https://jobs.lever.co/acme/abc"
    assert "INR" in job.salary


def test_lever_rejects_weird_answer():
    adapter = LeverAdapter("acme", client_for(lambda r: httpx.Response(200, json={"error": "x"})))
    with pytest.raises(SourceError):
        adapter.fetch(DiscoveryConfig())


RSS = """<?xml version="1.0"?><rss version="2.0"><channel><title>Jobs</title>
<item><title>Acme: Data Analyst</title><link>https://jobs.example/1</link>
<guid>1</guid><description>&lt;p&gt;SQL and Excel&lt;/p&gt;</description>
<pubDate>Mon, 02 Nov 2026 10:00:00 GMT</pubDate></item></channel></rss>"""


def test_rss_parsing_with_company_in_title():
    feed = RssFeedConfig(name="Demo", url="https://jobs.example/feed", company_in_title=True)
    adapter = RssAdapter(feed, client_for(lambda r: httpx.Response(200, text=RSS)))
    job = adapter.fetch(DiscoveryConfig())[0]
    assert (job.company, job.title) == ("Acme", "Data Analyst")
    assert job.posted_at.year == 2026 and "SQL" in job.description


def test_rss_garbage_is_an_error():
    feed = RssFeedConfig(name="Demo", url="https://jobs.example/feed")
    adapter = RssAdapter(feed, client_for(lambda r: httpx.Response(200, text="not xml at all")))
    with pytest.raises(SourceError):
        adapter.fetch(DiscoveryConfig())


def test_registry_builds_one_adapter_per_entry():
    cfg = DiscoveryConfig(
        greenhouse_boards="a, b", lever_companies=["c"],
        rss_feeds=[RssFeedConfig(name="r", url="https://x.test/f")],
    )  # fmt: skip
    names = [a.name for a in build_adapters(cfg)]
    assert names == ["Greenhouse: a", "Greenhouse: b", "Lever: c", "RSS: r"]


def test_rss_config_rejects_bad_url():
    with pytest.raises(ValueError):
        RssFeedConfig(name="x", url="ftp://nope")


# ---------- filters ----------


def job(**kw) -> JobData:
    return JobData(**{"company": "Acme", "title": "Senior React Developer", "location": "Pune, India", **kw})


def test_keyword_filter():
    cfg = DiscoveryConfig(keywords=["React Developer", "DevOps"])
    assert matches(cfg, job())
    assert not matches(cfg, job(title="Sales Manager"))
    assert matches(DiscoveryConfig(keywords=[]), job(title="Anything"))


def test_keyword_matches_skills_and_whole_words_only():
    cfg = DiscoveryConfig(keywords=["react"])
    assert matches(cfg, job(title="Frontend Engineer", skills=["React"]))
    assert not matches(cfg, job(title="Reactor Operator"))


def test_location_filter():
    cfg = DiscoveryConfig(locations=["India"])
    assert matches(cfg, job())
    assert not matches(cfg, job(location="Berlin, Germany"))
    assert matches(cfg, job(location=None))  # unknown location is not rejected
    assert matches(DiscoveryConfig(locations=[]), job(location="Berlin"))


def test_experience_filter():
    cfg = DiscoveryConfig(experience_levels=["senior", "lead"])
    assert matches(cfg, job())
    assert not matches(cfg, job(title="Junior React Developer"))


# ---------- pipeline ----------


class FakeAdapter(JobSourceAdapter):
    source_type = "api"

    def __init__(self, name, jobs=None, error=None, complete=False):
        self.name, self._jobs, self._error, self.complete_listing = name, jobs or [], error, complete

    def fetch(self, config):
        if self._error:
            raise self._error
        return self._jobs


def raw(i, title="React Developer", company="Acme", location="Pune, India", link=None, **kw):
    return RawJob(external_id=str(i), company=company, title=title, location=location,
                  application_link=link or f"https://acme.example/jobs/{i}", **kw)  # fmt: skip


CFG = DiscoveryConfig(locations=[], verify_links=False)


def run(engine, adapter, cfg=CFG, force=True):
    with get_session(engine) as s:
        return pipeline.run_source(s, adapter, cfg, force=force)


def test_new_jobs_saved_and_logged(engine):
    result = run(engine, FakeAdapter("S", [raw(1), raw(2, title="Java Developer")]))
    assert result.new == 2
    with get_session(engine) as s:
        assert len(repo.list_jobs(s)) == 2
        log = s.query(ExecutionLog).one()
        assert log.status == "success" and log.items_saved == 2


def test_same_run_twice_adds_nothing(engine):
    adapter = FakeAdapter("S", [raw(1)])
    run(engine, adapter)
    second = run(engine, adapter)
    assert second.new == 0 and second.unchanged == 1


def test_updated_listing_is_updated_not_duplicated(engine):
    run(engine, FakeAdapter("S", [raw(1)]))
    result = run(engine, FakeAdapter("S", [raw(1, salary="20 LPA")]))
    assert result.updated == 1
    with get_session(engine) as s:
        jobs = repo.list_jobs(s)
        assert len(jobs) == 1 and jobs[0].salary == "20 LPA"


def test_same_link_from_other_source_is_duplicate(engine):
    run(engine, FakeAdapter("A", [raw(1, link="https://acme.example/jobs/1?utm_source=x")]))
    result = run(engine, FakeAdapter("B", [raw(99, title="Totally different", link="https://acme.example/jobs/1")]))
    assert result.duplicates == 1
    with get_session(engine) as s:
        pairs = duplicates.pending_duplicates(s)
        assert len(pairs) == 1 and pairs[0][1].title == "React Developer"


def test_same_company_title_location_is_duplicate(engine):
    run(engine, FakeAdapter("A", [raw(1, link="https://a.example/1")]))
    result = run(engine, FakeAdapter("B", [raw(7, link="https://b.example/7")]))
    assert result.duplicates == 1


def test_different_location_is_a_different_job(engine):
    run(engine, FakeAdapter("A", [raw(1, link="https://a.example/1")]))
    result = run(engine, FakeAdapter("B", [raw(7, location="Delhi, India", link="https://b.example/7")]))
    assert result.new == 1 and result.duplicates == 0


def test_old_match_counts_as_repost(engine):
    run(engine, FakeAdapter("A", [raw(1, link="https://a.example/1")]))
    with get_session(engine) as s:
        s.query(Job).update({"collected_at": datetime.now(UTC) - timedelta(days=90)})
    result = run(engine, FakeAdapter("B", [raw(7, link="https://b.example/7")]))
    assert result.new == 1 and result.duplicates == 0


def test_failing_source_does_not_stop_others(engine):
    cfg = DiscoveryConfig(locations=[], verify_links=False)
    adapters = [FakeAdapter("Bad", error=SourceError("boom")), FakeAdapter("Good", [raw(1)])]
    runs = pipeline.run_discovery(engine, cfg, adapters, force=True)
    assert runs[0].error == "boom" and runs[1].new == 1
    with get_session(engine) as s:
        statuses = {log.status for log in s.query(ExecutionLog)}
        assert statuses == {"error", "success"}


def test_unexpected_crash_is_contained_and_message_is_safe(engine):
    result = run(engine, FakeAdapter("Bad", error=RuntimeError("key=SECRET")))
    assert result.error == "unexpected RuntimeError" and "SECRET" not in result.error


def test_invalid_and_filtered_jobs_are_counted(engine):
    cfg = DiscoveryConfig(keywords=["react"], locations=[], verify_links=False)
    jobs = [raw(1), raw(2, title="Sales Manager"), raw(3, link="not a link")]
    result = run(engine, FakeAdapter("S", jobs), cfg)
    assert (result.new, result.filtered_out, result.invalid) == (1, 1, 1)


def test_max_jobs_per_run(engine):
    cfg = DiscoveryConfig(locations=[], verify_links=False, max_jobs_per_run=2)
    result = run(engine, FakeAdapter("S", [raw(i, title=f"Dev {i}") for i in range(5)]), cfg)
    assert result.new == 2


def test_recently_read_source_is_skipped(engine):
    adapter = FakeAdapter("S", [raw(1)])
    run(engine, adapter, force=True)
    again = run(engine, adapter, force=False)
    assert again.skipped_recently and again.fetched == 0


def test_jobs_missing_from_complete_listing_expire(engine):
    run(engine, FakeAdapter("S", [raw(1), raw(2, title="Java Developer")], complete=True))
    result = run(engine, FakeAdapter("S", [raw(2, title="Java Developer")], complete=True))
    assert result.expired == 1
    with get_session(engine) as s:
        assert {j.external_id: j.status for j in repo.list_jobs(s)} == {"1": "expired", "2": "new"}


def test_incomplete_listing_never_expires_jobs(engine):
    run(engine, FakeAdapter("S", [raw(1), raw(2, title="Java Developer")], complete=False))
    result = run(engine, FakeAdapter("S", [raw(2, title="Java Developer")], complete=False))
    assert result.expired == 0


def test_expire_stale_by_age_and_date(engine):
    run(engine, FakeAdapter("S", [raw(1), raw(2, title="Java Developer")]))
    with get_session(engine) as s:
        old, other = repo.list_jobs(s)[::-1]
        old.collected_at = datetime.now(UTC) - timedelta(days=60)
        other.expires_at = datetime.now(UTC) - timedelta(days=1)
    with get_session(engine) as s:
        assert pipeline.expire_stale(s, max_age_days=30) == 2


def test_resolve_duplicate(engine):
    run(engine, FakeAdapter("A", [raw(1, link="https://a.example/1")]))
    run(engine, FakeAdapter("B", [raw(7, link="https://b.example/7")]))
    with get_session(engine) as s:
        dup, _orig = duplicates.pending_duplicates(s)[0]
        dup_id = dup.id
        assert duplicates.resolve_duplicate(s, dup_id, is_duplicate=False).status == "new"
    with get_session(engine) as s:
        with pytest.raises(ValueError):
            duplicates.resolve_duplicate(s, dup_id, is_duplicate=True)


def test_nothing_is_deleted_when_confirming_duplicate(engine):
    run(engine, FakeAdapter("A", [raw(1, link="https://a.example/1")]))
    run(engine, FakeAdapter("B", [raw(7, link="https://b.example/7")]))
    with get_session(engine) as s:
        dup, _ = duplicates.pending_duplicates(s)[0]
        duplicates.resolve_duplicate(s, dup.id, is_duplicate=True)
    with get_session(engine) as s:
        assert len(repo.list_jobs(s)) == 2 and duplicates.pending_duplicates(s) == []


# ---------- link verification ----------


def test_private_addresses_are_blocked():
    for url in ("http://127.0.0.1/x", "http://localhost/x", "http://192.168.1.5/x",
                "http://169.254.169.254/latest", "ftp://example.com", "http://[::1]/"):  # fmt: skip
        assert not verify.is_public_url(url), url


def test_check_link_results(monkeypatch):
    monkeypatch.setattr(verify, "is_public_url", lambda url: True)
    codes = {"/ok": 200, "/gone": 404, "/busy": 503}
    client = client_for(lambda r: httpx.Response(codes[r.url.path]))
    assert verify.check_link("https://x.test/ok", client) == "verified"
    assert verify.check_link("https://x.test/gone", client) == "failed"
    assert verify.check_link("https://x.test/busy", client) == "unknown"


def test_redirect_into_private_network_is_not_followed(monkeypatch):
    monkeypatch.setattr(verify, "is_public_url", lambda url: "internal" not in url)
    client = client_for(lambda r: httpx.Response(302, headers={"location": "http://internal.local/secret"}))
    assert verify.check_link("https://x.test/a", client) == "unknown"


def test_dead_link_expires_job(engine, monkeypatch):
    monkeypatch.setattr(verify, "is_public_url", lambda url: True)
    run(engine, FakeAdapter("S", [raw(1), raw(2, title="Java Developer")]))
    client = client_for(lambda r: httpx.Response(404 if r.url.path.endswith("/1") else 200))
    with get_session(engine) as s:
        counts = verify.verify_jobs(s, client=client)
    assert counts == {"verified": 1, "failed": 1, "unknown": 0}
    with get_session(engine) as s:
        assert {j.external_id: j.status for j in repo.list_jobs(s)} == {"1": "expired", "2": "new"}


# ---------- config storage ----------


def test_config_roundtrip_and_bad_data_falls_back(engine):
    from app.database.models import SystemSetting
    from app.database.settings_store import load_settings, save_settings

    with get_session(engine) as s:
        save_settings(s, "discovery", DiscoveryConfig(keywords="react, java", interval_hours=3))
    with get_session(engine) as s:
        loaded = load_settings(s, "discovery", DiscoveryConfig)
        assert loaded.keywords == ["react", "java"] and loaded.interval_hours == 3
        s.get(SystemSetting, "discovery").value = {"interval_hours": 0}  # invalid
    with get_session(engine) as s:
        assert load_settings(s, "discovery", DiscoveryConfig).interval_hours == 6


def test_long_text_is_cut_inside_the_limit():
    assert len(html_to_text("word " * 5000, max_chars=10000)) <= 10000


def test_long_multi_city_location_is_accepted():
    cities = "; ".join(f"City{i}, India" for i in range(20))
    assert JobData(company="A", title="B", location=cities).location == cities
