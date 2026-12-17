"""Instagram and Facebook in a real browser and with the real worker, against a pretend Meta."""

import re
import tempfile
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from playwright.sync_api import expect

from tests.e2e.harness import FakeMeta, LiveServer
from tests.e2e.test_frontend import go, toast

JOB = {"company": "Acme Tech", "title": "React Developer", "location": "Pune, India", "skills": "React, TypeScript",
       "application_link": "https://acme.example/jobs/1"}


@pytest.fixture
def meta():
    fake = FakeMeta()
    yield fake
    fake.stop()


@pytest.fixture
def server(meta):
    with tempfile.TemporaryDirectory() as tmp:
        live = LiveServer(Path(tmp), meta=meta).start()
        try:
            yield live
        finally:
            live.stop()


def choose_accounts(server):
    server.api("POST", "/api/settings/meta/select", json={"page_id": "100", "page_name": "Demo Page", "instagram_id": "200", "instagram_username": "demo_ig"})


def make_post(server, platform, n=0):
    job_id = server.api("POST", "/api/jobs", json={**JOB, "title": f"Role {n}", "application_link": f"https://acme.example/{n}"}).json()["job"]["id"]
    return server.api("POST", "/api/posts", json={"job_id": job_id, "platform": platform}).json()


def test_find_my_accounts_checks_permissions_and_saves_the_choice(page, server):
    go(page, server, "/settings?tab=meta")
    expect(page.get_by_text("Facebook: not set up")).to_be_visible()
    expect(page.get_by_text("Instagram: not set up")).to_be_visible()
    assert "FAKE-META-TOKEN" not in page.content()  # the token never reaches the browser

    page.get_by_role("button", name="Find my accounts").click()
    expect(page.get_by_text("Missing: pages_manage_posts")).to_be_visible()
    expect(page.get_by_label("Granted permissions")).to_contain_text("instagram_content_publish")
    expect(page.get_by_label(re.compile("Demo Page"))).to_be_checked()
    expect(page.get_by_role("radio", name=re.compile("^@demo_ig"))).to_be_checked()
    page.get_by_role("button", name="Use this Page and Instagram account").click()
    toast(page, "Saved")
    expect(page.get_by_text("Facebook: ids saved")).to_be_visible()
    expect(page.get_by_text("Instagram: ids saved")).to_be_visible()
    assert server.sql("SELECT value FROM system_settings WHERE key='meta'")[0][0].count("demo_ig") == 1
    assert "/me/permissions" in server.meta.paths()
    assert not any(m in ("POST", "DELETE") for m, _ in server.meta.calls)  # finding accounts only reads

    go(page, server, "/")
    expect(page.get_by_text("Instagram", exact=True)).to_be_visible()
    row = page.locator("li").filter(has_text="Instagram")
    expect(row.get_by_text("ready", exact=True)).to_be_visible()


def test_typed_ids_are_checked_with_the_token_and_the_linked_instagram_is_offered(page, server):
    go(page, server, "/settings?tab=meta")
    page.get_by_label("Facebook Page id").fill("100")
    page.get_by_role("button", name="Check these ids").click()
    result = page.get_by_label("Result of the check")
    expect(result.get_by_text("Page found")).to_contain_text("Demo Page")
    expect(result.get_by_text("The token can post as this Page")).to_be_visible()
    result.get_by_role("button", name="Use this one").click()
    expect(page.get_by_label("Instagram account id")).to_have_value("200")
    page.get_by_role("button", name="Check these ids").click()
    expect(result.get_by_text("Instagram found")).to_contain_text("@demo_ig")
    page.get_by_role("button", name="Save ids").click()
    expect(page.get_by_text("Instagram: ids saved")).to_be_visible()
    assert not any(m in ("POST", "DELETE") for m, _ in server.meta.calls)  # checking only reads
    assert "FAKE-META-TOKEN" not in page.content() and "FAKE-PAGE-TOKEN" not in page.content()


def test_find_accounts_shows_who_the_token_belongs_to(page, server):
    go(page, server, "/settings?tab=meta")
    page.get_by_role("button", name="Find my accounts").click()
    expect(page.get_by_text("This token belongs to")).to_contain_text("Ram")


def test_the_panel_explains_a_missing_token(browser):
    with tempfile.TemporaryDirectory() as tmp:
        plain = LiveServer(Path(tmp)).start()  # no Meta token in this one
        try:
            page = browser.new_page()
            go(page, plain, "/settings?tab=meta")
            expect(page.get_by_role("button", name="Find my accounts")).to_be_disabled()
            expect(page.get_by_text("Add META_ACCESS_TOKEN to .env")).to_be_visible()
            page.close()
        finally:
            plain.stop()


def test_instagram_posts_need_an_image_before_they_can_be_scheduled(page, server):
    choose_accounts(server)
    post = make_post(server, "instagram")
    server.api("POST", f"/api/posts/{post['id']}/approve")

    go(page, server, "/queue?tab=schedule")
    page.get_by_role("button", name=re.compile("Use the next free slot")).click()
    expect(page.get_by_role("alert").filter(has_text="Instagram posts need an image")).to_be_visible()
    assert server.sql("SELECT COUNT(*) FROM scheduled_posts")[0][0] == 0

    server.api("POST", f"/api/posts/{post['id']}/image")  # the image card
    page.get_by_role("button", name=re.compile("Use the next free slot")).click()
    toast(page, "Scheduled")
    assert server.sql("SELECT status FROM scheduled_posts") == [("scheduled",)]


def test_copying_a_post_to_instagram_and_facebook_warns_about_instagram_limits(page, server):
    choose_accounts(server)
    post = make_post(server, "linkedin")
    server.api("PATCH", f"/api/posts/{post['id']}", json={"content": "Acme Tech is hiring. " + "word " * 500})
    go(page, server, "/queue?tab=approval")
    page.get_by_role("button", name=re.compile(rf"^#{post['id']}(?!\d)")).click()
    page.get_by_text("More: rewrite, image, copy, other platforms").click()
    page.get_by_label("Copy this post to another platform").select_option("instagram")
    page.get_by_role("button", name="Create copy").click()
    toast(page, "Copy for instagram created")
    copies = server.api("GET", "/api/posts", params={"platform": "instagram"}).json()
    assert len(copies) == 1 and any(w["code"] == "too_long" for w in copies[0]["warnings"])
    assert server.api("GET", "/api/posts", params={"platform": "linkedin"}).json()[0]["has_errors"] is False


def test_the_real_worker_publishes_to_instagram_and_facebook(page, server, meta):
    choose_accounts(server)
    instagram = make_post(server, "instagram", 0)
    facebook = make_post(server, "facebook", 1)
    assert server.api("POST", f"/api/posts/{instagram['id']}/image").status_code == 200
    for post in (instagram, facebook):
        server.api("POST", f"/api/posts/{post['id']}/approve")
        assert server.api("POST", "/api/queue", json={"post_id": post["id"]}).status_code == 201
    past = (datetime.now(UTC) - timedelta(hours=1)).strftime("%Y-%m-%d %H:%M:%S.%f")
    server.sql("UPDATE scheduled_posts SET scheduled_for=?", past)

    server.start_worker()  # publishes what is due, checking once a minute
    deadline = time.time() + 120
    while time.time() < deadline and len(server.api("GET", "/api/published").json()) < 2:
        time.sleep(2)
    published = {p["platform"]: p for p in server.api("GET", "/api/published").json()}
    log = (server.workdir / "worker.log").read_text(errors="replace")[-1500:] if (server.workdir / "worker.log").exists() else ""
    assert set(published) == {"instagram", "facebook"}, log

    assert published["instagram"]["external_id"] == "media1" and published["instagram"]["method"] == "api"
    assert published["instagram"]["external_url"] == "https://www.instagram.com/p/DEMO/"
    assert published["facebook"]["external_id"] == "100_321"
    paths = meta.paths()
    assert paths.index("/100/photos") < paths.index("/200/media") < paths.index("/200/media_publish")  # helper photo, container, publish
    assert paths.count("/200/media_publish") == 1 and "/100/feed" in paths and ("DELETE", "/555") in meta.calls
    assert server.sql("SELECT status FROM generated_posts ORDER BY id") == [("published",), ("published",)]
    assert server.sql("SELECT status FROM jobs ORDER BY id") == [("posted",), ("posted",)]

    go(page, server, "/published")
    expect(page.get_by_role("row", name=re.compile("Open the post published")).first).to_be_visible()
    expect(page.locator("tbody tr")).to_have_count(2)
    expect(page.get_by_role("cell", name="instagram")).to_be_visible()
    expect(page.get_by_role("cell", name="facebook")).to_be_visible()
