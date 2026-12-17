import re
import tempfile
from pathlib import Path

import pytest

from app.services.media.cards import chromium_available
from tests.e2e.harness import ROOT, LiveServer

DIST = ROOT / "frontend" / "dist" / "index.html"

try:
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover
    sync_playwright = None


def pytest_collection_modifyitems(items):
    skip = None
    if not DIST.is_file():
        skip = pytest.mark.skip(reason="Build the React app first: cd frontend && npm run build")
    elif sync_playwright is None or not chromium_available():
        skip = pytest.mark.skip(reason="Playwright and Chromium are needed")
    for item in items:
        if "e2e" in str(item.fspath).replace("\\", "/"):
            item.add_marker(pytest.mark.e2e)
            if skip:
                item.add_marker(skip)


@pytest.fixture(scope="session")
def browser():
    with sync_playwright() as p:
        instance = p.chromium.launch()
        yield instance
        instance.close()


@pytest.fixture
def server():
    with tempfile.TemporaryDirectory() as tmp:
        live = LiveServer(Path(tmp)).start()
        try:
            yield live
        finally:
            live.stop()


class Problems(list):
    """Console errors and failed requests seen while a test ran."""


@pytest.fixture
def make_page(browser):
    contexts = []

    def make(viewport=(1280, 800), color_scheme="light"):
        context = browser.new_context(viewport={"width": viewport[0], "height": viewport[1]}, color_scheme=color_scheme)
        context.set_default_timeout(15_000)
        page = context.new_page()
        page.problems = Problems()
        ignore = re.compile(r"fonts\.(googleapis|gstatic)\.com")
        page.on("console", lambda m: m.type == "error" and not ignore.search(m.text) and page.problems.append(f"console: {m.text}"))
        page.on("pageerror", lambda e: page.problems.append(f"page error: {e}"))
        page.on("requestfailed", lambda r: not ignore.search(r.url) and page.problems.append(f"request failed: {r.url}"))
        contexts.append(context)
        return page

    yield make
    for context in contexts:
        context.close()


@pytest.fixture
def page(make_page):
    return make_page()
