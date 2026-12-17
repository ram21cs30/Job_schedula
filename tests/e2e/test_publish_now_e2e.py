"""'Publish now' in a real browser against a pretend Meta. No worker is needed: the button publishes at once."""

from datetime import UTC, datetime, timedelta

from playwright.sync_api import expect

from tests.e2e.test_frontend import go
from tests.e2e.test_meta_e2e import choose_accounts, make_post, meta, server  # noqa: F401  (fixtures)


def schedule_in_the_future(server, post):
    server.api("POST", f"/api/posts/{post['id']}/approve")
    when = (datetime.now(UTC) + timedelta(days=4)).isoformat()
    assert server.api("POST", "/api/queue", json={"post_id": post["id"], "when": when, "ignore_limits": True}).status_code == 201


def test_publish_now_sends_instagram_and_facebook_posts_from_the_queue(page, server, meta):  # noqa: F811
    choose_accounts(server)
    instagram, facebook = make_post(server, "instagram", 0), make_post(server, "facebook", 1)
    assert server.api("POST", f"/api/posts/{instagram['id']}/image").status_code == 200
    schedule_in_the_future(server, instagram)
    schedule_in_the_future(server, facebook)

    go(page, server, "/queue?tab=scheduled")
    page.get_by_role("row").filter(has_text="instagram").get_by_role("button", name="Publish now").click()
    dialog = page.get_by_role("dialog", name="Publish now to instagram?")
    expect(dialog.get_by_text("public on instagram immediately")).to_be_visible()
    dialog.get_by_role("button", name="Publish now").click()
    expect(dialog.get_by_text("Published.")).to_be_visible()
    dialog.get_by_role("button", name="Close", exact=True).last.click()
    expect(page.get_by_role("dialog")).to_have_count(0)
    assert meta.paths().count("/200/media_publish") == 1 and ("DELETE", "/555") in meta.calls

    page.get_by_role("row").filter(has_text="facebook").get_by_role("button", name="Publish now").click()
    page.get_by_role("dialog", name="Publish now to facebook?").get_by_role("button", name="Publish now").click()
    expect(page.get_by_role("dialog").get_by_text("Published.")).to_be_visible()
    assert "/100/feed" in meta.paths()

    published = {p["platform"]: p for p in server.api("GET", "/api/published").json()}
    assert published["instagram"]["external_url"] == "https://www.instagram.com/p/DEMO/"
    assert published["facebook"]["external_id"] == "100_321"
    assert server.sql("SELECT status FROM jobs ORDER BY id") == [("posted",), ("posted",)]
    go(page, server, "/published")
    expect(page.locator("tbody tr")).to_have_count(2)


def test_publish_now_failure_is_explained_and_nothing_is_recorded(page, server, meta):  # noqa: F811
    choose_accounts(server)
    post = make_post(server, "instagram", 0)
    server.api("POST", f"/api/posts/{post['id']}/image")
    schedule_in_the_future(server, post)
    meta.fail_publish = True

    go(page, server, "/queue?tab=scheduled")
    page.get_by_role("button", name="Publish now").click()
    dialog = page.get_by_role("dialog", name="Publish now to instagram?")
    dialog.get_by_role("button", name="Publish now").click()
    expect(dialog.get_by_role("alert")).to_contain_text("Service temporarily unavailable")
    expect(dialog.get_by_role("alert")).to_contain_text("may be live")  # a server error at the last step: outcome unknown
    assert server.sql("SELECT COUNT(*) FROM published_posts")[0][0] == 0
    assert server.sql("SELECT status, outcome_unknown FROM scheduled_posts") == [("failed", 1)]
    go(page, server, "/queue?tab=attention")
    expect(page.get_by_text("may have published this post even though an error came back")).to_be_visible()
