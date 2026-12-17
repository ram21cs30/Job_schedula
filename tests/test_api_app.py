"""The JSON API the React app uses. Temporary database, fake AI, no network."""

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.api import security
from app.config import get_settings
from app.database import repository as repo
from app.database.models import GeneratedPost, Job, PublishedPost
from app.database.session import get_engine, get_session, init_db, make_engine
from app.main import app
from app.services import heartbeat
from app.services.media import cards
from tests.test_posts import FakeProvider, data


@pytest.fixture
def engine():
    eng = make_engine("sqlite://")
    init_db(eng)
    return eng


@pytest.fixture
def api(engine, monkeypatch):
    app.dependency_overrides[get_engine] = lambda: engine
    settings = get_settings()
    monkeypatch.setattr(settings, "dashboard_password", "")
    monkeypatch.setattr(settings, "telegram_bot_token", "")
    monkeypatch.setattr(settings, "linkedin_client_id", "")
    fake = FakeProvider("Acme is hiring a React Developer in Pune, India.")
    monkeypatch.setattr("app.api.posts.provider_from_settings", lambda eng: fake)
    monkeypatch.setattr("app.api.system.installed_ollama_models", lambda timeout=1.5: ["qwen2.5:3b"])
    monkeypatch.setattr("app.api.settings_api.installed_ollama_models", lambda: ["qwen2.5:3b", "llama3.2:3b"])
    yield TestClient(app)
    app.dependency_overrides.clear()


JOB = {"company": "Acme", "title": "React Developer", "location": "Pune, India", "skills": "React, TypeScript",
       "application_link": "https://acme.example/jobs/1", "work_mode": "hybrid", "experience": "2-4 years"}


def make_job(api, **kw) -> int:
    return api.post("/api/jobs", json={**JOB, **kw}).json()["job"]["id"]


def make_post(api, job_id=None, **kw) -> dict:
    job_id = job_id or make_job(api)
    response = api.post("/api/posts", json={"job_id": job_id, **kw})
    assert response.status_code == 201, response.text
    return response.json()


# ---------- auth ----------


def test_no_password_means_open(api):
    assert api.get("/api/auth/status").json() == {"password_required": False, "authenticated": True}
    assert api.get("/api/jobs").status_code == 200


def test_password_login_flow(api, monkeypatch):
    monkeypatch.setattr(get_settings(), "dashboard_password", "pw")
    assert api.get("/api/auth/status").json() == {"password_required": True, "authenticated": False}
    assert api.get("/api/jobs").status_code == 401
    assert api.post("/api/auth/login", json={"password": "wrong"}).status_code == 401

    token = api.post("/api/auth/login", json={"password": "pw"}).json()["token"]
    headers = {"Authorization": f"Bearer {token}"}
    assert api.get("/api/jobs", headers=headers).status_code == 200
    assert api.get("/api/auth/status", headers=headers).json()["authenticated"] is True
    assert api.get("/api/jobs", headers={"Authorization": "Bearer forged.token"}).status_code == 401
    assert api.get("/api/jobs", headers={"X-Password": "pw"}).status_code == 200  # scripts


def test_token_expires_and_cannot_be_forged(monkeypatch):
    monkeypatch.setattr(get_settings(), "dashboard_password", "pw")
    token = security.make_token(now=1_000_000)
    assert security.token_ok(token, now=1_000_100)
    assert not security.token_ok(token, now=1_000_000 + security.SESSION_TTL_SECONDS + 1)
    issued, _sig = token.split(".")
    assert not security.token_ok(f"{issued}.{'0' * 64}", now=1_000_100)
    monkeypatch.setattr(get_settings(), "dashboard_password", "other")
    assert not security.token_ok(token, now=1_000_100)  # a token from another password


def test_every_data_route_needs_the_password(api, monkeypatch):
    monkeypatch.setattr(get_settings(), "dashboard_password", "pw")
    for path in ("/api/overview", "/api/jobs", "/api/posts", "/api/queue", "/api/published",
                 "/api/analytics", "/api/settings/schedule", "/api/maintenance/stats"):  # fmt: skip
        assert api.get(path).status_code == 401, path
    assert api.get("/health").status_code == 200  # health check stays open


# ---------- errors ----------


def test_errors_are_json_with_a_code(api):
    missing = api.get("/api/posts/999")
    assert missing.status_code == 404 and missing.json()["code"] == "LookupError"
    bad = api.post("/api/jobs", json={"company": "A"})
    assert bad.status_code == 422


# ---------- jobs additions ----------


def test_job_fields_for_the_app(api):
    job = api.post("/api/jobs", json={"company": "A", "title": "B"}).json()["job"]
    assert job["missing"] and job["collected_at"].endswith("+00:00") or job["collected_at"].endswith("Z")
    assert api.get("/api/jobs/sources").json() == ["Manual"]


def test_duplicate_review_endpoints(api, engine):
    first = make_job(api)
    with get_session(engine) as s:
        src = repo.get_or_create_source(s, "Other", "manual")
        dup = repo.add_job(s, data(), src, status="duplicate", duplicate_of_id=first)
        dup_id = dup.id
    pairs = api.get("/api/jobs/duplicates").json()
    assert len(pairs) == 1 and pairs[0]["original"]["id"] == first
    assert api.post(f"/api/jobs/{dup_id}/resolve-duplicate", json={"is_duplicate": False}).json()["status"] == "new"
    assert api.get("/api/jobs/duplicates").json() == []


def test_delete_protection_codes(api):
    job_id = make_job(api)
    assert api.delete(f"/api/jobs/{job_id}").status_code == 400
    api.patch(f"/api/jobs/{job_id}/status", json={"status": "posted"})
    assert api.delete(f"/api/jobs/{job_id}", params={"confirm": "true"}).status_code == 409


# ---------- posts ----------


def test_generate_and_read_a_post(api):
    post = make_post(api)
    assert post["status"] == "pending_approval" and post["platform"] == "linkedin"
    assert post["jobs"][0]["title"] == "React Developer" and "https://acme.example/jobs/1" in post["content"]
    assert post["whatsapp_text"].startswith("*") and post["style_label"]
    assert post["created_at"].endswith("+00:00") or post["created_at"].endswith("Z")
    assert api.get(f"/api/posts/{post['id']}").json()["id"] == post["id"]
    assert len(api.get("/api/posts", params={"status": "pending_approval"}).json()) == 1
    assert api.get("/api/posts", params={"status": "published"}).json() == []


def test_second_post_for_the_same_job_is_a_409(api):
    job_id = make_job(api)
    make_post(api, job_id)
    again = api.post("/api/posts", json={"job_id": job_id})
    assert again.status_code == 409 and again.json()["code"] == "PostExistsError"


def test_generate_for_missing_job_and_bad_style(api):
    assert api.post("/api/posts", json={"job_id": 999}).status_code == 404
    assert api.post("/api/posts", json={"job_id": make_job(api), "style": "roundup"}).status_code == 400


def test_edit_approve_reject_flow(api):
    post = make_post(api)
    pid = post["id"]
    edited = api.patch(f"/api/posts/{pid}", json={"content": "Acme pays 99 LPA https://acme.example/jobs/1"}).json()
    assert edited["edited"] and edited["has_errors"]
    blocked = api.post(f"/api/posts/{pid}/approve", json={})
    assert blocked.status_code == 409 and blocked.json()["code"] == "ApprovalBlocked"
    ok = api.post(f"/api/posts/{pid}/approve", json={"override": True}).json()
    assert ok["status"] == "approved" and ok["approved_at"]
    assert api.patch(f"/api/posts/{pid}", json={"content": "x"}).json()["status"] == "pending_approval"
    assert api.post(f"/api/posts/{pid}/reject").json()["approval_status"] == "rejected"
    assert api.patch(f"/api/posts/{pid}", json={"content": "   "}).status_code in (400, 409)


def test_approve_without_a_body(api):
    post = make_post(api)
    assert api.post(f"/api/posts/{post['id']}/approve").json()["status"] == "approved"


def test_regenerate_changes_style(api):
    post = make_post(api, style="professional")
    again = api.post(f"/api/posts/{post['id']}/regenerate", json={"style": "referral"}).json()
    assert again["style"] == "referral" and again["status"] == "pending_approval"


def test_roundup(api):
    ids = [make_job(api, title=f"Role {i}", application_link=f"https://acme.example/{i}") for i in range(3)]
    post = api.post("/api/posts/roundup", json={"job_ids": ids}).json()
    assert post["style"] == "roundup" and post["job_id"] is None and len(post["jobs"]) == 3
    assert api.post("/api/posts/roundup", json={"job_ids": [ids[0]]}).status_code == 422


def test_clone_to_telegram(api):
    post = make_post(api)
    copy = api.post(f"/api/posts/{post['id']}/clone", json={"platform": "telegram"}).json()
    assert copy["platform"] == "telegram" and copy["id"] != post["id"]
    assert api.post(f"/api/posts/{post['id']}/clone", json={"platform": "telegram"}).status_code == 409


def test_styles_list(api):
    styles = api.get("/api/posts/styles").json()
    assert len(styles) == 8 and any(s["key"] == "roundup" and not s["per_job"] for s in styles)


@pytest.mark.skipif(not cards.chromium_available(), reason="Chromium not installed")
def test_image_create_serve_remove(api, tmp_path, monkeypatch):
    from app.services.media import service as media_service

    monkeypatch.setattr(media_service, "MEDIA_DIR", tmp_path)
    monkeypatch.setattr("app.api.posts.MEDIA_ROOT", tmp_path)
    post = make_post(api)
    # attach_image defaults to data/media, so draw into tmp_path directly through the service
    from app.database.session import get_engine as ge

    with get_session(app.dependency_overrides[ge]()) as s:
        media_service.attach_image(s, post["id"], media_dir=tmp_path, template="indigo")
    got = api.get(f"/api/posts/{post['id']}").json()
    assert got["image_url"].startswith(f"/api/posts/{post['id']}/image") and got["image_alt"]
    png = api.get(got["image_url"])
    assert png.status_code == 200 and png.content[:8] == b"\x89PNG\r\n\x1a\n"
    assert api.delete(f"/api/posts/{post['id']}/image").json()["image_url"] is None
    assert api.get(f"/api/posts/{post['id']}/image").status_code == 404


def test_image_endpoint_never_serves_files_outside_the_media_folder(api, engine, tmp_path, monkeypatch):
    secret = tmp_path / "secret.png"
    secret.write_bytes(b"\x89PNG")
    post = make_post(api)
    with get_session(engine) as s:
        s.get(GeneratedPost, post["id"]).image_path = str(secret)
    monkeypatch.setattr("app.api.posts.MEDIA_ROOT", tmp_path / "media")
    assert api.get(f"/api/posts/{post['id']}/image").status_code == 404


# ---------- queue ----------


def approved_post(api) -> int:
    post = make_post(api, job_id=make_job(api, title=f"Role {datetime.now().timestamp()}", application_link=f"https://a.example/{datetime.now().timestamp()}"))
    api.post(f"/api/posts/{post['id']}/approve")
    return post["id"]


def test_schedule_next_slot_and_queue_listing(api):
    pid = approved_post(api)
    slot = api.get("/api/queue/next-slot").json()["when"]
    assert slot
    entry = api.post("/api/queue", json={"post_id": pid}).json()
    assert entry["status"] == "scheduled" and entry["jobs"] and entry["publisher_ready"] is False
    assert api.get("/api/posts/%d" % pid).json()["queue"]["id"] == entry["id"]
    assert [q["id"] for q in api.get("/api/queue", params={"status": "scheduled"}).json()] == [entry["id"]]
    assert api.get("/api/queue", params={"status": "failed"}).json() == []
    assert api.post("/api/queue", json={"post_id": pid}).status_code == 409  # already queued


def test_cannot_schedule_unapproved_post(api):
    post = make_post(api)
    response = api.post("/api/queue", json={"post_id": post["id"]})
    assert response.status_code == 409 and response.json()["code"] == "ScheduleError"


def test_manual_time_rules_and_override(api):
    first, second = approved_post(api), approved_post(api)
    soon = (datetime.now(UTC) + timedelta(days=2)).replace(hour=6, minute=0, second=0, microsecond=0)
    assert api.post("/api/queue", json={"post_id": first, "when": soon.isoformat()}).status_code == 201
    close = soon + timedelta(minutes=30)
    assert api.post("/api/queue", json={"post_id": second, "when": close.isoformat()}).status_code == 409
    assert api.post("/api/queue", json={"post_id": second, "when": close.isoformat(), "ignore_limits": True}).status_code == 201
    past = (datetime.now(UTC) - timedelta(hours=1)).isoformat()
    third = approved_post(api)
    assert api.post("/api/queue", json={"post_id": third, "when": past}).status_code == 409


def test_reschedule_cancel_and_retry(api, engine):
    pid = approved_post(api)
    entry = api.post("/api/queue", json={"post_id": pid}).json()
    later = (datetime.now(UTC) + timedelta(days=5)).replace(hour=7, minute=0, second=0, microsecond=0)
    moved = api.patch(f"/api/queue/{entry['id']}", json={"when": later.isoformat()}).json()
    assert moved["scheduled_for"].startswith(later.strftime("%Y-%m-%dT07:00"))
    cancelled = api.post(f"/api/queue/{entry['id']}/cancel").json()
    assert cancelled["status"] == "cancelled" and api.get(f"/api/posts/{pid}").json()["status"] == "approved"
    assert api.post(f"/api/queue/{entry['id']}/cancel").status_code == 409
    assert api.post(f"/api/queue/{entry['id']}/retry").status_code == 400  # only failed entries


def test_failed_entry_can_be_retried_and_marked_published(api, engine):
    pid = approved_post(api)
    entry = api.post("/api/queue", json={"post_id": pid}).json()
    from app.database.models import ScheduledPost

    with get_session(engine) as s:
        e = s.get(ScheduledPost, entry["id"])
        e.status, e.last_error, e.outcome_unknown = "failed", "timeout", True
        e.post.status = "failed"
    failed = api.get("/api/queue", params={"status": "failed"}).json()[0]
    assert failed["outcome_unknown"] and failed["last_error"] == "timeout"
    assert api.post(f"/api/queue/{entry['id']}/retry").json()["status"] == "scheduled"
    with get_session(engine) as s:
        e = s.get(ScheduledPost, entry["id"])
        e.status = "failed"
        e.post.status = "failed"
    done = api.post(f"/api/posts/{pid}/mark-published", json={"url": "https://li.example/p"}).json()
    assert done["status"] == "published" and done["published"]["method"] == "manual"
    assert api.post(f"/api/posts/{pid}/mark-published").status_code in (400, 409)


# ---------- published and analytics ----------


def test_published_list_and_manual_numbers(api):
    pid = approved_post(api)
    api.post(f"/api/posts/{pid}/mark-published", json={"url": "https://li.example/p"})
    rows = api.get("/api/published").json()
    assert len(rows) == 1 and rows[0]["metrics"] is None and rows[0]["can_fetch_metrics"] is False
    saved = api.post(f"/api/published/{rows[0]['id']}/metrics", json={"impressions": 500, "reactions": 20}).json()
    assert saved["metrics"]["impressions"] == 500 and saved["metrics"]["source"] == "manual"
    assert api.post(f"/api/published/{rows[0]['id']}/metrics", json={}).status_code == 422
    assert api.post(f"/api/published/{rows[0]['id']}/metrics", json={"clicks": -1}).status_code == 422


def test_analytics_overview_never_invents_numbers(api):
    pid = approved_post(api)
    api.post(f"/api/posts/{pid}/mark-published")
    data_ = api.get("/api/analytics").json()
    assert data_["totals"] == {"posts": 1, "with_numbers": 0, "impressions": 0, "interactions": 0}
    assert data_["posts"][0]["impressions"] is None and data_["linkedin_connected"] is False
    record = api.get("/api/published").json()[0]
    api.post(f"/api/published/{record['id']}/metrics", json={"impressions": 700, "reactions": 10, "comments": 2})
    totals = api.get("/api/analytics").json()["totals"]
    assert totals["with_numbers"] == 1 and totals["impressions"] == 700 and totals["interactions"] == 12


def test_collect_without_linkedin_is_a_clean_message(api):
    result = api.post("/api/analytics/collect").json()
    assert result["saved"] == 0 and result["skipped_reason"]


def test_weekly_report_and_safe_reading(api, tmp_path, monkeypatch):
    from app.services.analytics import reports

    monkeypatch.setattr(reports, "REPORT_DIR", tmp_path)
    created = api.post("/api/analytics/report").json()
    assert created["name"].startswith("weekly_") and "Weekly report" in created["text"]
    assert api.get("/api/analytics/reports").json() == [created["name"]]
    assert api.get(f"/api/analytics/reports/{created['name']}").json()["text"] == created["text"]
    assert api.get("/api/analytics/reports/..%2F..%2F.env").status_code == 404
    assert api.get("/api/analytics/reports/secret.txt").status_code == 404


# ---------- settings ----------


@pytest.mark.parametrize("name,field,value", [
    ("discovery", "interval_hours", 3), ("schedule", "max_posts_per_day", 4),
    ("automation", "drafts_per_run", 5), ("ai", "model", "llama3.2:3b"),
])
def test_settings_roundtrip(api, name, field, value):
    current = api.get(f"/api/settings/{name}").json()
    saved = api.put(f"/api/settings/{name}", json={**current, field: value})
    assert saved.status_code == 200 and saved.json()[field] == value
    assert api.get(f"/api/settings/{name}").json()[field] == value


@pytest.mark.parametrize("name,body", [
    ("schedule", {"timezone": "Mars/Base"}), ("schedule", {"slots": ["25:00"]}),
    ("discovery", {"interval_hours": 0}), ("automation", {"platforms": ["myspace"]}),
])
def test_bad_settings_are_rejected_and_not_saved(api, name, body):
    before = api.get(f"/api/settings/{name}").json()
    response = api.put(f"/api/settings/{name}", json=body)
    assert response.status_code == 422 and isinstance(response.json()["detail"], list)
    assert api.get(f"/api/settings/{name}").json() == before


def test_unknown_setting_name(api):
    assert api.get("/api/settings/secrets").status_code == 404
    assert api.put("/api/settings/secrets", json={}).status_code == 404


def test_safe_automation_defaults(api):
    auto = api.get("/api/settings/automation").json()
    assert auto["auto_generate"] is False and auto["require_approval"] is True and auto["auto_publish_enabled"] is False


def test_options_and_ai_helpers(api):
    options = api.get("/api/settings/options").json()
    assert "Asia/Kolkata" in options["timezones"] and options["platforms"] == ["linkedin", "telegram", "facebook", "instagram"]
    assert len(options["styles"]) == 7 and len(options["day_names"]) == 7
    assert api.get("/api/settings/ai/models").json()["installed"] == ["qwen2.5:3b", "llama3.2:3b"]


def test_ai_test_button(api, monkeypatch):
    monkeypatch.setattr("app.api.settings_api.provider_from_settings", lambda eng: FakeProvider("Hello!"))
    result = api.post("/api/settings/ai/test").json()
    assert result["text"] == "Hello!" and result["seconds"] >= 0


def test_linkedin_status_has_no_secrets(api):
    state = api.get("/api/settings/linkedin/status").json()
    assert state["connected"] is False and state["can_login"] is False
    assert "access_token" not in state and "refresh_token" not in state
    assert state["login_url"].endswith("/auth/linkedin/login")
    assert api.post("/api/settings/linkedin/find-pages").status_code == 400  # not logged in
    assert api.post("/api/settings/linkedin/disconnect").status_code == 404
    assert api.post("/api/settings/linkedin/organization", json={"org_id": "123"}).status_code == 400


def test_telegram_status(api):
    assert api.get("/api/settings/telegram").json() == {"configured": False}


# ---------- overview and system ----------


def test_overview_counts_and_banners(api, engine):
    empty = api.get("/api/overview").json()
    assert empty["counts"]["jobs_total"] == 0
    codes = {b["code"] for b in empty["banners"]}
    assert "no_worker" in codes and "no_linkedin_keys" in codes and "no_ollama" not in codes

    pid = approved_post(api)
    api.post("/api/queue", json={"post_id": pid})
    data_ = api.get("/api/overview").json()
    assert data_["counts"]["jobs_total"] == 1 and data_["counts"]["scheduled"] == 1
    assert data_["upcoming"][0]["post_id"] == pid and data_["services"]["ollama"] is True

    with get_session(engine) as s:
        heartbeat.beat(s)
    assert "no_worker" not in {b["code"] for b in api.get("/api/overview").json()["banners"]}
    assert api.get("/api/overview").json()["services"]["worker"] is True


def test_overview_warns_about_failures_and_ollama(api, engine, monkeypatch):
    from app.database.models import ScheduledPost

    pid = approved_post(api)
    entry = api.post("/api/queue", json={"post_id": pid}).json()
    with get_session(engine) as s:
        s.get(ScheduledPost, entry["id"]).status = "failed"
    monkeypatch.setattr("app.api.system.installed_ollama_models", lambda timeout=1.5: [])
    codes = {b["code"] for b in api.get("/api/overview").json()["banners"]}
    assert {"failed", "no_ollama"} <= codes


def test_discovery_run_with_no_sources(api):
    assert api.post("/api/discovery/run").json() == []


def test_maintenance_endpoints(api):
    stats = api.get("/api/maintenance/stats").json()
    assert stats["jobs"] == 0 and "size_bytes" in stats
    assert api.post("/api/maintenance/integrity").json()["result"] == "ok"
    assert api.post("/api/maintenance/prune-logs", json={"days": 90}).json() == {"removed": 0}
    assert api.post("/api/maintenance/prune-logs", json={"days": 1}).status_code == 422
    assert api.post("/api/maintenance/backup").status_code == 422  # memory database cannot be backed up


def test_heartbeat_helper():
    eng = make_engine("sqlite://")
    init_db(eng)
    now = datetime(2026, 11, 30, 5, 0, tzinfo=UTC)
    with get_session(eng) as s:
        assert heartbeat.worker_running(s, now) is False
        heartbeat.beat(s, now)
        assert heartbeat.worker_running(s, now + timedelta(seconds=100)) is True
        assert heartbeat.worker_running(s, now + timedelta(seconds=300)) is False
