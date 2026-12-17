"""Take screenshots of every page of the React app, with sample data, in a temporary server.

Run:  python scripts/ui_screenshots.py <output folder>
Nothing touches your real database. Needs: cd frontend && npm run build, and Chromium.
"""

import sys
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from playwright.sync_api import sync_playwright

from tests.e2e.harness import LiveServer

JOBS = [
    dict(company="Acme Tech", title="Senior React Developer", location="Pune, India", work_mode="hybrid", experience="3 to 5 years", skills="React, TypeScript, REST APIs", application_link="https://example.com/careers/react", description="Build fast web apps with React and TypeScript."),
    dict(company="Beta Corp", title="Python Backend Engineer", location="Bengaluru, India", work_mode="remote", experience="2+ years", skills="Python, FastAPI, SQL", application_link="https://example.com/careers/python"),
    dict(company="Gamma Labs", title="DevOps Engineer", location="Hyderabad, India", work_mode="onsite", skills="Azure, Docker, Terraform", application_link="https://example.com/careers/devops"),
    dict(company="Delta Systems", title="Data Analyst", location="Mumbai, India", skills="SQL, Excel, Tableau", application_link="https://example.com/careers/data"),
    dict(company="Omega Cloud", title="QA Automation Engineer", location="Noida, India", skills="Selenium, Cypress", application_link="https://example.com/careers/qa"),
]


def seed(server: LiveServer) -> None:
    ids = [server.api("POST", "/api/jobs", json=j).json()["job"]["id"] for j in JOBS]
    posts = [server.api("POST", "/api/posts", json={"job_id": i}).json() for i in ids[:4]]
    server.api("POST", f"/api/posts/{posts[0]['id']}/approve")
    server.api("POST", f"/api/posts/{posts[1]['id']}/approve")
    server.api("POST", "/api/queue", json={"post_id": posts[0]["id"]})
    server.api("POST", f"/api/posts/{posts[0]['id']}/image")
    server.api("POST", "/api/posts/roundup", json={"job_ids": ids[:3]})
    # one post published by hand, with numbers typed in
    server.api("POST", f"/api/posts/{posts[1]['id']}/mark-published", json={"url": "https://www.linkedin.com/feed/update/demo/"})
    published = server.api("GET", "/api/published").json()[0]
    server.api("POST", f"/api/published/{published['id']}/metrics", json={"impressions": 1240, "clicks": 48, "reactions": 63, "comments": 7, "shares": 4})
    server.api("POST", "/api/analytics/report")
    # a failed one for the attention tab
    server.sql("UPDATE scheduled_posts SET scheduled_for=? WHERE status='scheduled'", (datetime.now(UTC) - timedelta(hours=2)).strftime("%Y-%m-%d %H:%M:%S.%f"))


def main(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        server = LiveServer(Path(tmp)).start()
        try:
            seed(server)
            with sync_playwright() as p:
                browser = p.chromium.launch()
                shots = [("overview", "/"), ("jobs", "/jobs"), ("add-job", "/add-job"), ("ai-content", "/ai-content"),
                         ("queue-approval", "/queue?tab=approval"), ("queue-schedule", "/queue?tab=schedule"),
                         ("queue-scheduled", "/queue?tab=scheduled"), ("queue-attention", "/queue?tab=attention"),
                         ("published", "/published"), ("analytics", "/analytics"),
                         ("settings-discovery", "/settings?tab=discovery"), ("settings-automation", "/settings?tab=automation"),
                         ("settings-linkedin", "/settings?tab=linkedin")]  # fmt: skip
                for theme, size, suffix in (("light", (1440, 900), ""), ("dark", (1440, 900), "-dark"), ("light", (390, 844), "-mobile")):
                    context = browser.new_context(viewport={"width": size[0], "height": size[1]}, color_scheme=theme)
                    page = context.new_page()
                    for name, path in shots:
                        if suffix and name not in ("overview", "jobs", "queue-approval", "queue-schedule", "settings-automation"):
                            continue
                        page.goto(server.url + path)
                        page.wait_for_load_state("networkidle")
                        page.wait_for_timeout(500)
                        page.screenshot(path=str(out / f"{name}{suffix}.png"), full_page=True)
                    context.close()
                browser.close()
        finally:
            server.stop()
    print("Screenshots saved to", out)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
