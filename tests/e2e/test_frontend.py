"""The React app in a real browser, talking to the real Python server (temporary database, fake AI)."""

import re
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

from playwright.sync_api import expect

from tests.e2e.harness import LiveServer

JOB = {"company": "Acme Tech", "title": "React Developer", "location": "Pune, India", "work_mode": "hybrid",
       "experience": "2 to 4 years", "skills": "React, TypeScript", "application_link": "https://acme.example/jobs/1"}


def job(n: int = 0, **kw) -> dict:
    return {**JOB, "title": f"Role {n}", "application_link": f"https://acme.example/jobs/{n}", **kw}


def seed_jobs(server, count=1) -> list[int]:
    return [server.api("POST", "/api/jobs", json=job(i)).json()["job"]["id"] for i in range(count)]


def approved_post(server, n=0) -> dict:
    job_id = server.api("POST", "/api/jobs", json=job(n)).json()["job"]["id"]
    post = server.api("POST", "/api/posts", json={"job_id": job_id}).json()
    server.api("POST", f"/api/posts/{post['id']}/approve")
    return post


def go(page, server, path="/"):
    page.goto(server.url + path)
    page.wait_for_load_state("networkidle")


def open_post(page, n=1):
    """Open post #n in the list. A single waiting post is already open, so only click when it is closed."""
    header = page.get_by_role("button", name=re.compile(rf"^#{n}(?!\d)"))
    if header.get_attribute("aria-expanded") != "true":
        header.click()
    expect(header).to_have_attribute("aria-expanded", "true")


def toast(page, text):
    expect(page.locator(".toast").filter(has_text=text).first).to_be_visible()


# ---------- shell ----------


def test_overview_and_navigation(page, server):
    go(page, server)
    expect(page.get_by_role("heading", name="Overview")).to_be_visible()
    expect(page.get_by_text("The background worker is not running")).to_be_visible()
    for label, heading in [("Job Finder", "Job Finder"), ("Add Job", "Add Job"), ("AI Content", "AI Content"), ("Post Queue", "Post Queue"),
                           ("Published", "Published Posts"), ("Analytics", "Analytics"), ("Settings", "Settings")]:  # fmt: skip
        page.get_by_role("navigation", name="Pages").get_by_role("link", name=label).click()
        expect(page.get_by_role("heading", name=heading, exact=True)).to_be_visible()
    assert not page.problems, page.problems


def test_unknown_address_shows_not_found(page, server):
    go(page, server, "/nope/at/all")
    expect(page.get_by_role("heading", name="Page not found")).to_be_visible()
    page.get_by_role("link", name="Go to Overview").click()
    expect(page.get_by_role("heading", name="Overview")).to_be_visible()


def test_api_paths_are_not_swallowed_by_the_app(server):
    assert server.api("GET", "/api/nothing-here").status_code == 404
    assert server.api("GET", "/health").json()["status"] == "ok"


def test_theme_and_sidebar_choices_survive_a_reload(page, server):
    go(page, server)
    page.get_by_role("button", name="Dark mode").click()
    expect(page.locator("html")).to_have_attribute("data-theme", "dark")
    page.get_by_role("button", name="Collapse menu").click()
    expect(page.locator(".app")).to_have_class(re.compile("collapsed"))
    page.reload()
    expect(page.locator("html")).to_have_attribute("data-theme", "dark")
    expect(page.locator(".app")).to_have_class(re.compile("collapsed"))
    page.get_by_role("button", name="Light mode").click()
    expect(page.locator("html")).to_have_attribute("data-theme", "light")


def test_mobile_menu_opens_and_closes_after_choosing_a_page(make_page, server):
    page = make_page(viewport=(390, 844))
    go(page, server)
    sidebar = page.get_by_label("Main navigation")
    page.get_by_role("button", name="Open menu").click()
    expect(sidebar).to_have_class(re.compile("open"))
    page.get_by_role("navigation", name="Pages").get_by_role("link", name="Add Job").click()
    expect(page.get_by_role("heading", name="Add Job", exact=True)).to_be_visible()
    expect(sidebar).not_to_have_class(re.compile("open"))
    # no sideways scrolling on a phone
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1")


def test_no_sideways_scroll_on_a_phone_for_every_page(make_page, server):
    seed_jobs(server, 2)
    page = make_page(viewport=(390, 844))
    for path in ["/", "/jobs", "/add-job", "/ai-content", "/queue", "/published", "/analytics", "/settings", "/settings?tab=discovery", "/settings?tab=automation"]:
        go(page, server, path)
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1"), path


# ---------- jobs ----------


def test_add_job_checks_input_then_saves(page, server):
    go(page, server, "/add-job")
    page.get_by_role("button", name="Save job").click()
    expect(page.get_by_text("Company name is required.")).to_be_visible()
    expect(page.get_by_text("Job title is required.")).to_be_visible()

    page.get_by_label("Company name").fill("Acme Tech")
    page.get_by_label("Job title").fill("React Developer")
    page.get_by_label("Recruiter email").fill("not-an-email")
    page.get_by_role("button", name="Save job").click()
    expect(page.get_by_text("is not a valid email address")).to_be_visible()
    assert server.sql("SELECT COUNT(*) FROM jobs")[0][0] == 0

    page.get_by_label("Recruiter email").fill("hr@acme.example")
    page.get_by_label("Skills").fill("React, TypeScript")
    page.get_by_role("button", name="Save job").click()
    expect(page.get_by_text("Saved as job #1.")).to_be_visible()
    expect(page.get_by_text("Not given, so the post will leave these out")).to_be_visible()
    assert server.sql("SELECT company, title FROM jobs") == [("Acme Tech", "React Developer")]
    expect(page.get_by_label("Company name")).to_have_value("")  # ready for the next job


def test_second_identical_job_is_flagged_but_kept(page, server):
    server.api("POST", "/api/jobs", json=JOB)
    go(page, server, "/add-job")
    page.get_by_label("Company name").fill(JOB["company"])
    page.get_by_label("Job title").fill(JOB["title"])
    page.get_by_label("Location").fill(JOB["location"])
    page.get_by_role("button", name="Save job").click()
    expect(page.get_by_text("A similar job already exists")).to_be_visible()
    assert server.sql("SELECT COUNT(*) FROM jobs")[0][0] == 2


def test_csv_import_reports_good_skipped_and_bad_rows(page, server):
    go(page, server, "/add-job")
    page.get_by_role("tab", name="Import CSV").click()
    csv_bytes = b"company,title,recruiter_email\nAcme,Dev,\nBeta,QA,not-an-email\nacme,dev,\n"
    page.get_by_label("CSV file").set_input_files(files=[{"name": "jobs.csv", "mimeType": "text/csv", "buffer": csv_bytes}])
    page.get_by_role("button", name="Import").click()
    expect(page.get_by_text("1 job(s) imported.")).to_be_visible()
    expect(page.get_by_text("Row 3: recruiter_email: is not a valid email address")).to_be_visible()
    expect(page.get_by_text("Row 4: same job already saved")).to_be_visible()
    assert server.sql("SELECT COUNT(*) FROM jobs")[0][0] == 1


def test_csv_with_wrong_columns_shows_a_clear_error(page, server):
    go(page, server, "/add-job")
    page.get_by_role("tab", name="Import CSV").click()
    page.get_by_label("CSV file").set_input_files(files=[{"name": "x.csv", "mimeType": "text/csv", "buffer": b"a,b\n1,2\n"}])
    page.get_by_role("button", name="Import").click()
    expect(page.get_by_role("alert").filter(has_text="company")).to_be_visible()


def test_jobs_filter_open_edit_status_and_delete(page, server):
    for i, (company, title) in enumerate([("Acme", "React Developer"), ("Beta", "Java Developer"), ("Gamma", "Data Analyst")]):
        server.api("POST", "/api/jobs", json=job(i, company=company, title=title))
    go(page, server, "/jobs")
    expect(page.locator("tbody tr")).to_have_count(3)

    page.get_by_label("Company").fill("beta")
    expect(page.locator("tbody tr")).to_have_count(1)
    page.get_by_role("button", name="Clear filters").click()
    expect(page.locator("tbody tr")).to_have_count(3)

    page.get_by_role("row", name=re.compile("Open Data Analyst")).click()
    dialog = page.get_by_role("dialog")
    expect(dialog.get_by_text("Source: Manual")).to_be_visible()

    dialog.get_by_label("Change status").select_option("reviewed")
    dialog.get_by_role("button", name="Save status").click()
    toast(page, "Status saved")
    assert server.sql("SELECT status FROM jobs WHERE title='Data Analyst'") == [("reviewed",)]

    dialog.get_by_role("tab", name="Edit").click()
    dialog.get_by_label("Location").fill("Chennai, India")
    dialog.get_by_label("Recruiter email").fill("bad")
    dialog.get_by_role("button", name="Save changes").click()
    expect(dialog.get_by_text("is not a valid email address")).to_be_visible()
    dialog.get_by_label("Recruiter email").fill("")
    dialog.get_by_role("button", name="Save changes").click()
    toast(page, "Job updated")
    assert server.sql("SELECT location FROM jobs WHERE title='Data Analyst'") == [("Chennai, India",)]

    dialog.get_by_role("tab", name="Delete").click()
    dialog.get_by_role("button", name="Delete this job").click()
    confirm = page.get_by_role("dialog", name="Delete this job?")
    confirm.get_by_role("button", name="Cancel").click()
    assert server.sql("SELECT COUNT(*) FROM jobs")[0][0] == 3  # cancel really cancels
    dialog.get_by_role("button", name="Delete this job").click()
    confirm.get_by_role("button", name="Delete", exact=True).click()
    toast(page, "Job deleted")
    assert server.sql("SELECT COUNT(*) FROM jobs")[0][0] == 2


def test_a_posted_job_cannot_be_deleted_and_the_reason_is_shown(page, server):
    [job_id] = seed_jobs(server)
    server.api("PATCH", f"/api/jobs/{job_id}/status", json={"status": "posted"})
    go(page, server, "/jobs")
    page.get_by_role("row", name=re.compile("Open Role 0")).click()
    dialog = page.get_by_role("dialog").first
    dialog.get_by_role("tab", name="Delete").click()
    dialog.get_by_role("button", name="Delete this job").click()
    page.get_by_role("dialog", name="Delete this job?").get_by_role("button", name="Delete", exact=True).click()
    toast(page, "already posted")
    assert server.sql("SELECT COUNT(*) FROM jobs")[0][0] == 1


def test_possible_duplicates_can_be_reviewed(page, server):
    a, b = seed_jobs(server, 2)
    server.sql("UPDATE jobs SET status='duplicate', duplicate_of_id=? WHERE id=?", a, b)
    go(page, server, "/jobs?tab=duplicates")
    expect(page.get_by_text("Possible duplicate #2")).to_be_visible()
    page.get_by_role("button", name="Different job, keep it").click()
    toast(page, "Kept as a separate job")
    expect(page.get_by_text("No possible duplicates")).to_be_visible()
    assert server.sql("SELECT status FROM jobs WHERE id=?", b) == [("new",)]


def test_discovery_with_no_sources_explains_what_to_do(page, server):
    go(page, server, "/jobs?tab=discovery")
    page.get_by_role("button", name="Run discovery now").click()
    expect(page.get_by_text("No sources are set up yet")).to_be_visible()


# ---------- posts ----------


def test_write_edit_check_approve_and_schedule_a_post(page, server):
    seed_jobs(server)
    go(page, server, "/ai-content")
    page.get_by_role("button", name="Generate post").click()
    text = page.get_by_label("Post text")
    expect(text).to_have_value(re.compile("Acme Tech is hiring a Role 0"))
    assert "https://acme.example/jobs/0" in text.input_value()  # the link comes from the saved job

    approve = page.get_by_role("button", name="Approve")
    text.fill(text.input_value() + "\nWe pay 99 LPA.")
    expect(approve).to_be_disabled()  # unsaved changes: save first
    page.get_by_role("button", name="Save edits").click()
    toast(page, "Saved")
    expect(page.get_by_text("Pay figure is not in the job data")).to_be_visible()
    expect(approve).to_be_disabled()  # a fact-check error blocks approval
    page.get_by_label("I read the red messages").check()
    expect(approve).to_be_enabled()

    text.fill(re.sub(r"\nWe pay 99 LPA\.", "", text.input_value()))
    page.get_by_role("button", name="Save edits").click()
    toast(page, "Saved")
    expect(approve).to_be_enabled()
    approve.click()
    toast(page, "Approved")
    assert server.sql("SELECT status FROM generated_posts") == [("approved",)]

    go(page, server, "/queue?tab=schedule")
    page.get_by_role("button", name=re.compile("Use the next free slot")).click()
    toast(page, "Scheduled")
    assert server.sql("SELECT status FROM scheduled_posts") == [("scheduled",)]
    assert server.sql("SELECT status FROM generated_posts") == [("scheduled",)]


def test_next_slot_follows_the_schedule_settings(page, server):
    approved_post(server)
    server.api("PUT", "/api/settings/schedule", json={"timezone": "Asia/Kolkata", "slots": ["09:30"], "days": [0, 1, 2, 3, 4, 5, 6], "max_posts_per_day": 2, "min_interval_minutes": 60})
    go(page, server, "/queue?tab=schedule")
    page.get_by_role("button", name=re.compile("Use the next free slot")).click()
    toast(page, "Scheduled")
    when = server.sql("SELECT scheduled_for FROM scheduled_posts")[0][0]
    assert when.split(" ")[1].startswith("04:00")  # 09:30 India is 04:00 UTC


def test_pick_a_time_follows_your_timezone_and_the_daily_rules(page, server):
    first, second = approved_post(server, 0), approved_post(server, 1)
    day = (datetime.now(UTC) + timedelta(days=3)).strftime("%Y-%m-%d")
    go(page, server, "/queue?tab=schedule")

    def pick(post_id, clock, ignore=False):
        card = page.locator(".card").filter(has_text=f"#{post_id}")
        if not card.get_by_label("Date", exact=True).is_visible():
            card.get_by_role("button", name="Pick a time myself").click()
        card.get_by_label("Date", exact=True).fill(day)
        card.get_by_label(re.compile("Time")).fill(clock)
        if ignore:
            card.get_by_label("Ignore the daily limit").check()
        card.get_by_role("button", name="Schedule at this time").click()
        return card

    pick(first["id"], "14:00")
    expect(page.locator(".card").filter(has_text=f"#{first['id']}")).to_have_count(0)  # it left the "ready" list
    assert server.sql("SELECT scheduled_for FROM scheduled_posts")[0][0] == f"{day} 08:30:00.000000"  # 14:00 India

    card = pick(second["id"], "14:30")
    expect(card.get_by_text("Too close to another post")).to_be_visible()
    assert server.sql("SELECT COUNT(*) FROM scheduled_posts")[0][0] == 1
    pick(second["id"], "14:30", ignore=True)
    expect(page.locator(".card").filter(has_text=f"#{second['id']}")).to_have_count(0)
    assert server.sql("SELECT COUNT(*) FROM scheduled_posts")[0][0] == 2


def test_reschedule_and_cancel_from_the_queue(page, server):
    post = approved_post(server)
    server.api("POST", "/api/queue", json={"post_id": post["id"]})
    go(page, server, "/queue?tab=scheduled")
    page.get_by_role("button", name="Change time").click()
    dialog = page.get_by_role("dialog")
    day = (datetime.now(UTC) + timedelta(days=6)).strftime("%Y-%m-%d")
    dialog.get_by_label("Date", exact=True).fill(day)
    dialog.get_by_label(re.compile("Time")).fill("16:00")
    dialog.get_by_role("button", name="Move to this time").click()
    toast(page, "Rescheduled")
    assert server.sql("SELECT scheduled_for FROM scheduled_posts")[0][0] == f"{day} 10:30:00.000000"

    page.get_by_role("table").get_by_role("button", name="Cancel").click()
    page.get_by_role("dialog", name="Cancel this scheduled post?").get_by_role("button", name="Cancel scheduling").click()
    toast(page, "Scheduling cancelled")
    assert server.sql("SELECT status FROM generated_posts") == [("approved",)]
    expect(page.get_by_text("The queue is empty")).to_be_visible()


def test_reject_a_post_with_confirmation(page, server):
    seed_jobs(server)
    post = server.api("POST", "/api/posts", json={"job_id": 1}).json()
    go(page, server, "/queue?tab=approval")
    open_post(page, post["id"])
    page.get_by_role("button", name="Reject").click()
    page.get_by_role("dialog", name="Reject this post?").get_by_role("button", name="Cancel").click()
    expect(page.get_by_role("dialog")).to_have_count(0)
    assert server.sql("SELECT approval_status FROM generated_posts") == [("pending",)]
    page.get_by_role("button", name="Reject").click()
    page.get_by_role("dialog", name="Reject this post?").get_by_role("button", name="Reject").click()
    toast(page, "Post rejected")
    assert server.sql("SELECT approval_status, status FROM generated_posts") == [("rejected", "cancelled")]


def test_unsaved_edits_survive_moving_between_pages(page, server):
    seed_jobs(server)
    server.api("POST", "/api/posts", json={"job_id": 1})
    go(page, server, "/queue?tab=approval")
    open_post(page, 1)
    page.get_by_label("Post text").fill("My own words, not saved yet")
    page.get_by_role("navigation", name="Pages").get_by_role("link", name="Overview").click()
    page.get_by_role("navigation", name="Pages").get_by_role("link", name="Post Queue").click()
    open_post(page, 1)
    expect(page.get_by_label("Post text")).to_have_value("My own words, not saved yet")
    expect(page.get_by_text("You have changes that are not saved yet.")).to_be_visible()


def test_regenerate_asks_before_replacing_your_edits(page, server):
    seed_jobs(server)
    post = server.api("POST", "/api/posts", json={"job_id": 1}).json()
    server.api("PATCH", f"/api/posts/{post['id']}", json={"content": "Acme Tech wrote this by hand."})
    go(page, server, "/queue?tab=approval")
    open_post(page, 1)
    page.get_by_text("More: rewrite, image, copy, other platforms").click()
    page.get_by_role("button", name="Regenerate").click()
    dialog = page.get_by_role("dialog", name="Rewrite and lose your edits?")
    dialog.get_by_role("button", name="Rewrite").click()
    toast(page, "Rewritten")
    expect(page.get_by_label("Post text")).to_have_value(re.compile("Acme Tech is hiring a Role 0"))


def test_image_card_copy_and_other_platform(page, server):
    seed_jobs(server)
    server.api("POST", "/api/posts", json={"job_id": 1})
    go(page, server, "/queue?tab=approval")
    open_post(page, 1)
    page.get_by_text("More: rewrite, image, copy, other platforms").click()
    page.get_by_role("button", name="Create image card").click()
    toast(page, "Image created")
    image = page.get_by_alt_text(re.compile("Hiring: Role 0 at Acme Tech"))
    expect(image).to_be_visible()
    assert page.evaluate("document.querySelector('img.post-image').naturalWidth") == 1080
    page.get_by_role("button", name="Remove image").click()
    toast(page, "Image removed")
    expect(image).to_have_count(0)

    page.get_by_role("button", name="Create copy").click()
    toast(page, "Copy for telegram created")
    assert server.sql("SELECT platform FROM generated_posts ORDER BY id") == [("linkedin",), ("telegram",)]


def test_copy_button_puts_the_text_on_the_clipboard(make_page, server):
    seed_jobs(server)
    server.api("POST", "/api/posts", json={"job_id": 1})
    page = make_page()
    page.context.grant_permissions(["clipboard-read", "clipboard-write"])
    go(page, server, "/queue?tab=approval")
    open_post(page, 1)
    page.get_by_text("More: rewrite, image, copy, other platforms").click()
    page.get_by_role("button", name="Copy", exact=True).first.click()
    expect(page.get_by_role("button", name="Copied").first).to_be_visible()
    assert "Acme Tech is hiring" in page.evaluate("navigator.clipboard.readText()")


def test_roundup_of_several_jobs(page, server):
    seed_jobs(server, 3)
    go(page, server, "/ai-content")
    page.get_by_role("tab", name="Roundup of several jobs").click()
    button = page.get_by_role("button", name="Generate roundup")
    expect(button).to_be_disabled()
    page.get_by_label(re.compile("#1 ")).check()
    expect(button).to_be_disabled()  # needs at least two
    page.get_by_label(re.compile("#2 ")).check()
    button.click()
    toast(page, "Roundup created")
    expect(page.get_by_label("Post text")).to_have_value(re.compile("• Role 0 at Acme Tech"))
    assert server.sql("SELECT style, job_id FROM generated_posts") == [("roundup", None)]


def test_generating_twice_for_one_job_shows_why_not(page, server):
    seed_jobs(server)
    server.api("POST", "/api/posts", json={"job_id": 1})
    go(page, server, "/ai-content")
    page.get_by_role("button", name="Generate post").click()
    expect(page.get_by_role("alert").filter(has_text="already has post 1")).to_be_visible()
    assert server.sql("SELECT COUNT(*) FROM generated_posts")[0][0] == 1


def test_the_ai_being_down_is_explained(make_page, tmp_path):
    from tests.e2e.harness import FakeOllama

    fake = FakeOllama()
    live = LiveServer(tmp_path, ollama=fake).start()
    try:
        seed_jobs(live)
        fake.stop()  # Ollama "stops"
        page = make_page()
        go(page, live, "/ai-content")
        expect(page.get_by_text("Ollama is not answering")).to_be_visible()
        page.get_by_role("button", name="Generate post").click()
        expect(page.get_by_role("alert").filter(has_text="Cannot reach Ollama")).to_be_visible()
        assert live.sql("SELECT COUNT(*) FROM generated_posts")[0][0] == 0
    finally:
        live.stop()


# ---------- hands-on publishing, published list, analytics ----------


def due_post(server) -> dict:
    post = approved_post(server)
    server.api("POST", "/api/queue", json={"post_id": post["id"]})
    server.sql("UPDATE scheduled_posts SET scheduled_for=?", (datetime.now(UTC) - timedelta(hours=1)).strftime("%Y-%m-%d %H:%M:%S.%f"))
    return post


def test_due_post_with_no_linkedin_is_published_by_hand_and_tracked(page, server):
    post = due_post(server)
    go(page, server, "/")
    expect(page.get_by_text("1 post(s) are due, but that platform is not connected")).to_be_visible()

    go(page, server, "/queue?tab=attention")
    expect(page.get_by_text("linkedin is not connected. Copy it and publish it yourself.")).to_be_visible()
    page.get_by_label("Link to the live post").fill("https://www.linkedin.com/feed/update/demo/")
    page.get_by_role("button", name="I published it myself").click()
    toast(page, "Recorded as published")
    expect(page.get_by_text("Nothing needs your attention")).to_be_visible()
    assert server.sql("SELECT method, external_url FROM published_posts") == [("manual", "https://www.linkedin.com/feed/update/demo/")]
    assert server.sql("SELECT status FROM jobs") == [("posted",)]

    go(page, server, "/published")
    expect(page.get_by_text("Role 0 at Acme Tech")).to_be_visible()
    page.get_by_role("row", name=re.compile("Open the post published")).click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_role("button", name="Save numbers").click()
    expect(dialog.get_by_text("Enter at least one number.")).to_be_visible()
    dialog.get_by_label("Impressions").fill("900")
    dialog.get_by_label("Reactions").fill("30")
    dialog.get_by_label("Comments").fill("5")
    dialog.get_by_role("button", name="Save numbers").click()
    toast(page, "Numbers saved")
    expect(dialog.get_by_text("900 impressions")).to_be_visible()
    expect(dialog.get_by_text("typed by you").first).to_be_visible()

    go(page, server, "/analytics")
    expect(page.get_by_text("900", exact=True).first).to_be_visible()
    expect(page.get_by_text("35", exact=True)).to_be_visible()  # 30 + 5 interactions
    expect(page.get_by_text("LinkedIn is not connected, so numbers cannot be fetched")).to_be_visible()
    page.get_by_role("button", name="Fetch numbers from LinkedIn").click()
    toast(page, "Nothing fetched")
    page.get_by_role("button", name=re.compile("Write this week")).click()
    toast(page, "Report written")
    expect(page.get_by_role("heading", name=re.compile("^Weekly report:"))).to_be_visible()
    expect(page.get_by_text("small sample").first).to_be_visible()


def test_failed_post_with_unknown_outcome_warns_before_retry(page, server):
    post = approved_post(server)
    server.api("POST", "/api/queue", json={"post_id": post["id"]})
    server.sql("UPDATE scheduled_posts SET status='failed', outcome_unknown=1, last_error='timeout after sending'")
    server.sql("UPDATE generated_posts SET status='failed'")
    go(page, server, "/queue?tab=attention")
    expect(page.get_by_text("timeout after sending")).to_be_visible()
    expect(page.get_by_text("may have published this post even though an error came back")).to_be_visible()
    page.get_by_role("button", name="Try again").click()
    toast(page, "Back in the queue")
    assert server.sql("SELECT status FROM scheduled_posts") == [("scheduled",)]


def test_overview_counts_follow_the_work(page, server):
    approved_post(server, 0)
    due_post(server)  # second job, scheduled and due
    go(page, server)
    expect(page.get_by_role("link", name="Jobs collected: 2")).to_be_visible()
    expect(page.get_by_role("link", name="Scheduled: 1")).to_be_visible()
    expect(page.get_by_role("navigation", name="Pages").get_by_text("0")).to_have_count(0)


# ---------- settings ----------


def test_schedule_settings_save_and_reject_bad_values(page, server):
    go(page, server, "/settings?tab=schedule")
    page.get_by_label("Posting times").fill("25:99")
    page.get_by_role("button", name="Save").click()
    expect(page.get_by_role("alert").filter(has_text="slots must look like")).to_be_visible()
    assert server.api("GET", "/api/settings/schedule").json()["slots"] == ["11:00", "16:00"]  # unchanged

    page.get_by_label("Posting times").fill("09:00, 14:30")
    page.get_by_label("Maximum posts per day").fill("3")
    page.get_by_role("button", name="Saturday").click()
    page.get_by_role("button", name="Save").click()
    toast(page, "Saved")
    saved = server.api("GET", "/api/settings/schedule").json()
    assert saved["slots"] == ["09:00", "14:30"] and saved["max_posts_per_day"] == 3 and 5 in saved["days"]
    page.reload()
    expect(page.get_by_label("Posting times")).to_have_value("09:00, 14:30")


def test_changing_the_timezone_changes_how_times_are_shown(page, server):
    post = approved_post(server)
    server.api("POST", "/api/queue", json={"post_id": post["id"], "when": (datetime.now(UTC) + timedelta(days=2)).replace(hour=6, minute=0, second=0, microsecond=0).isoformat()})
    go(page, server, "/queue?tab=scheduled")
    expect(page.get_by_role("table").get_by_text("11:30 am")).to_be_visible()  # 06:00 UTC in India
    server.api("PUT", "/api/settings/schedule", json={"timezone": "UTC", "slots": ["11:00"], "days": [0, 1, 2, 3, 4], "max_posts_per_day": 2, "min_interval_minutes": 120})
    page.reload()
    expect(page.get_by_role("table").get_by_text("06:00 am")).to_be_visible()


def test_discovery_settings_save_lists_and_feeds(page, server):
    go(page, server, "/settings?tab=discovery")
    page.get_by_label("Job keywords").fill("react developer\nfrontend developer")
    page.get_by_label("Greenhouse boards").fill("stripe\nairbnb")
    page.get_by_role("button", name="Add a feed").click()
    page.get_by_label("Name").fill("Demo")
    page.get_by_label("Feed address").fill("not a link")
    page.get_by_role("button", name="Save").click()
    expect(page.get_by_role("alert").filter(has_text="feed url must start with")).to_be_visible()
    page.get_by_label("Feed address").fill("https://jobs.example/feed.xml")
    page.get_by_role("button", name="Save").click()
    toast(page, "Saved")
    saved = server.api("GET", "/api/settings/discovery").json()
    assert saved["keywords"] == ["react developer", "frontend developer"] and saved["greenhouse_boards"] == ["stripe", "airbnb"]
    assert saved["rss_feeds"][0]["url"] == "https://jobs.example/feed.xml"
    page.get_by_role("button", name="Remove feed Demo").click()
    page.get_by_role("button", name="Save").click()
    toast(page, "Saved")
    assert server.api("GET", "/api/settings/discovery").json()["rss_feeds"] == []


def test_automation_defaults_are_safe_and_the_auto_publish_warning_appears(page, server):
    go(page, server, "/settings?tab=automation")
    approval = page.get_by_role("switch", name=re.compile("Every post needs my approval"))
    auto = page.get_by_role("switch", name=re.compile("Allow automatic publishing"))
    expect(approval).to_be_checked()
    expect(auto).not_to_be_checked()
    page.get_by_text("Every post needs my approval").click()  # the switch itself is visually hidden, its label is the target
    page.get_by_text("Allow automatic publishing").click()
    expect(approval).not_to_be_checked()
    expect(auto).to_be_checked()
    expect(page.get_by_text("Automatic publishing is ON for trusted sources")).to_be_visible()
    page.get_by_role("button", name="Telegram", exact=False).first.click()
    page.get_by_role("button", name="Save").click()
    toast(page, "Saved")
    saved = server.api("GET", "/api/settings/automation").json()
    assert saved["require_approval"] is False and saved["auto_publish_enabled"] is True and "telegram" in saved["platforms"]


def test_ai_model_can_be_chosen_and_tested(page, server):
    go(page, server, "/settings?tab=ai")
    page.get_by_label("Local model (Ollama)").select_option("fake-model:1b")
    page.get_by_role("button", name="Save").click()
    toast(page, "Saved")
    assert server.api("GET", "/api/settings/ai").json()["model"] == "fake-model:1b"
    page.get_by_role("button", name="Test the model").click()
    expect(page.get_by_text("Fresh openings this week.")).to_be_visible()
    assert server.ollama.requests >= 1


def test_linkedin_panel_is_honest_about_what_is_missing(page, server):
    go(page, server, "/settings?tab=linkedin")
    expect(page.get_by_text("App keys in .env")).to_be_visible()
    expect(page.get_by_text("Approval is not guaranteed")).to_be_visible()
    expect(page.get_by_role("button", name="Log in to LinkedIn")).to_be_disabled()
    expect(page.get_by_text("Set LINKEDIN_CLIENT_ID")).to_be_visible()
    expect(page.get_by_text("Page to post as")).to_have_count(0)  # only shown when connected
    html = page.content()
    assert "access_token" not in html and "refresh_token" not in html and "Bearer" not in html


def test_maintenance_backup_and_health(page, server, tmp_path):
    seed_jobs(server, 2)
    go(page, server, "/settings?tab=maintenance")
    page.get_by_role("button", name="Back up the database now").click()
    toast(page, "Backup saved")
    assert list(Path(server.workdir, "data", "backups").glob("app_*.db"))
    page.get_by_role("button", name="Check database health").click()
    expect(page.get_by_text("Integrity check: ok")).to_be_visible()
    page.get_by_role("button", name="Clean old logs").click()
    toast(page, "Logs cleaned")


# ---------- password ----------


def test_password_protects_the_app_and_images_still_load(browser):
    with tempfile.TemporaryDirectory() as tmp:
        server = LiveServer(Path(tmp), password="s3cret").start()
        try:
            server.api("POST", "/api/jobs", json=JOB)
            server.api("POST", "/api/posts", json={"job_id": 1})
            server.api("POST", "/api/posts/1/image")
            context = browser.new_context()
            page = context.new_page()
            go(page, server, "/jobs")
            expect(page.get_by_role("heading", name="Job Scheduler")).to_be_visible()  # login screen, not the data
            assert "Acme Tech" not in page.content()

            page.get_by_label("Password").fill("wrong")
            page.get_by_role("button", name="Sign in").click()
            expect(page.get_by_role("alert").filter(has_text="Wrong password")).to_be_visible()
            page.get_by_label("Password").fill("s3cret")
            page.get_by_role("button", name="Sign in").click()
            expect(page.get_by_role("heading", name="Job Finder")).to_be_visible()  # back on the page you asked for
            expect(page.get_by_role("row", name=re.compile("Open Role|Open React Developer"))).to_be_visible()

            page.reload()  # stays signed in for this tab
            expect(page.get_by_role("heading", name="Job Finder")).to_be_visible()

            go(page, server, "/queue?tab=approval")
            open_post(page, 1)
            image = page.locator("img.post-image")
            expect(image).to_be_visible()
            assert image.get_attribute("src").startswith("blob:")  # downloaded with the token
            assert page.evaluate("document.querySelector('img.post-image').naturalWidth") == 1080

            page.get_by_role("button", name="Sign out").click()
            expect(page.get_by_label("Password")).to_be_visible()
            page.reload()
            expect(page.get_by_label("Password")).to_be_visible()  # signing out really ended the session
            context.close()
        finally:
            server.stop()


def test_a_session_that_expires_sends_you_back_to_sign_in(browser):
    with tempfile.TemporaryDirectory() as tmp:
        server = LiveServer(Path(tmp), password="s3cret").start()
        try:
            page = browser.new_page()
            go(page, server, "/")
            page.get_by_label("Password").fill("s3cret")
            page.get_by_role("button", name="Sign in").click()
            expect(page.get_by_role("heading", name="Overview")).to_be_visible()
            page.evaluate("sessionStorage.setItem('auth.token', 'forged.token')")
            page.get_by_role("navigation", name="Pages").get_by_role("link", name="Job Finder").click()
            page.reload()
            expect(page.get_by_label("Password")).to_be_visible()
            page.close()
        finally:
            server.stop()


# ---------- keyboard and accessibility basics ----------


def test_keyboard_can_open_a_job_and_escape_closes_it(page, server):
    seed_jobs(server)
    go(page, server, "/jobs")
    page.get_by_role("row", name=re.compile("Open Role 0")).focus()
    page.keyboard.press("Enter")
    dialog = page.get_by_role("dialog")
    expect(dialog).to_be_visible()
    page.keyboard.press("Escape")
    expect(dialog).to_have_count(0)


def test_tabs_work_with_arrow_keys(page, server):
    go(page, server, "/settings")
    page.get_by_role("tab", name="Job discovery").focus()
    page.keyboard.press("ArrowRight")
    expect(page.get_by_role("tab", name="Schedule")).to_have_attribute("aria-selected", "true")
    expect(page.get_by_text("Posting schedule")).to_be_visible()
    page.keyboard.press("End")
    expect(page.get_by_role("tab", name="Maintenance")).to_have_attribute("aria-selected", "true")


def test_every_page_has_one_main_landmark_one_h1_and_labelled_inputs(page, server):
    seed_jobs(server)
    for path in ["/", "/jobs", "/add-job", "/ai-content", "/queue", "/published", "/analytics", "/settings", "/settings?tab=schedule", "/settings?tab=automation"]:
        go(page, server, path)
        assert page.locator("main").count() == 1, path
        assert page.locator("h1").count() == 1, path
        unlabelled = page.evaluate(
            """() => [...document.querySelectorAll('input:not([type=hidden]), select, textarea')]
                 .filter(el => !el.labels?.length && !el.getAttribute('aria-label') && !el.getAttribute('aria-labelledby')).map(el => el.outerHTML.slice(0, 80))"""
        )
        assert not unlabelled, (path, unlabelled)
    assert not page.problems, page.problems
