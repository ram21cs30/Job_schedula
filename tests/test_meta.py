"""Instagram and Facebook publishing against a pretend Meta Graph API (no internet)."""

import hashlib
import hmac
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.config import get_settings
from app.database import repository as repo
from app.database.models import GeneratedPost, PublishedPost, ScheduledPost
from app.database.session import get_engine, get_session, init_db, make_engine
from app.database.settings_store import save_settings
from app.main import app
from app.services.ai_content import posts
from app.services.meta import discovery, instagram
from app.services.meta.facebook import FacebookPublisher
from app.services.meta.graph import GraphClient, GraphError
from app.services.meta.images import ImageProblem, to_instagram_jpeg
from app.services.meta.instagram import InstagramPublisher, pick_image_url
from app.services.meta.settings import META_KEY, MetaSettings
from app.services.scheduling import publishing, queue
from app.services.scheduling.settings import ScheduleSettings
from tests.test_posts import FakeProvider, data

NOW = datetime(2026, 11, 30, 5, 0, tzinfo=UTC)
TOKEN = "SECRET-MAIN-TOKEN"
PAGE_TOKEN = "SECRET-PAGE-TOKEN"


@pytest.fixture(autouse=True)
def configured(monkeypatch):
    s = get_settings()
    for name, value in dict(meta_access_token=TOKEN, meta_app_secret="", meta_api_version="v27.0", meta_page_id="", meta_instagram_id="").items():
        monkeypatch.setattr(s, name, value)
    monkeypatch.setattr(instagram, "sleep", lambda _s: None)


@pytest.fixture
def engine():
    eng = make_engine("sqlite://")
    init_db(eng)
    with get_session(eng) as s:
        save_settings(s, META_KEY, MetaSettings(page_id="100", page_name="Demo Page", instagram_id="200", instagram_username="demo_ig"))
    return eng


def png(tmp_path, size=(1080, 1080), mode="RGB", name="card.png"):
    path = tmp_path / name
    Image.new(mode, size, "navy").save(path, "PNG")
    return str(path)


class FakeGraph:
    """A pretend Graph API that remembers what it was asked."""

    def __init__(self, *, statuses=("FINISHED",), publish_status=200, host_status=200, images=None, fail_page_token=False):
        self.calls: list[tuple[str, str, str]] = []  # (method, path, body or query text)
        self.statuses = list(statuses)
        self.publish_status = publish_status
        self.host_status = host_status
        self.images = images or [{"width": 2000, "height": 2000, "source": "https://cdn.test/big.jpg"},
                                 {"width": 1080, "height": 1080, "source": "https://cdn.test/1080.jpg"},
                                 {"width": 540, "height": 540, "source": "https://cdn.test/540.jpg"}]  # fmt: skip
        self.fail_page_token = fail_page_token
        self.client = httpx.Client(transport=httpx.MockTransport(self.handle))

    def paths(self):
        return [(m, p) for m, p, _ in self.calls]

    def body(self, method, path):
        return next(b for m, p, b in self.calls if m == method and p == path)

    def handle(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path.removeprefix("/v27.0")
        text = request.content.decode("latin-1") if request.content else str(request.url.query, "latin-1")
        self.calls.append((request.method, path, text))
        if request.method == "GET" and path == "/100":
            if self.fail_page_token:
                return httpx.Response(400, json={"error": {"code": 100, "message": "nope"}})
            return httpx.Response(200, json={"access_token": PAGE_TOKEN, "id": "100"})
        if path == "/100/photos":
            if self.host_status != 200:
                return httpx.Response(self.host_status, json={"error": {"code": 1, "message": "photo upload failed"}})
            return httpx.Response(200, json={"id": "555", "post_id": "100_999"})
        if request.method == "GET" and path == "/555":
            return httpx.Response(200, json={"images": self.images})
        if request.method == "DELETE" and path == "/555":
            return httpx.Response(200, json={"success": True})
        if path == "/100/feed":
            return httpx.Response(200, json={"id": "100_321"})
        if path == "/200/media":
            return httpx.Response(200, json={"id": "container1"})
        if request.method == "GET" and path == "/container1":
            status = self.statuses.pop(0) if len(self.statuses) > 1 else self.statuses[0]
            return httpx.Response(200, json={"status_code": status})
        if path == "/200/media_publish":
            if self.publish_status != 200:
                return httpx.Response(self.publish_status, json={"error": {"code": 2, "message": "boom"}})
            return httpx.Response(200, json={"id": "media1"})
        if request.method == "GET" and path == "/media1":
            return httpx.Response(200, json={"permalink": "https://www.instagram.com/p/ABC/"})
        return httpx.Response(404, json={"error": {"code": 803, "message": f"unknown path {path}"}})


# ---------- Graph client ----------


def test_token_is_sent_as_a_value_and_never_shown_in_an_error():
    seen = {}

    def handler(request):
        seen["url"] = str(request.url)
        return httpx.Response(400, json={"error": {"code": 190, "message": "Error validating access token"}})

    client = GraphClient(TOKEN, httpx.Client(transport=httpx.MockTransport(handler)))
    with pytest.raises(GraphError) as info:
        client.get("me/accounts")
    assert "access_token=" + TOKEN in seen["url"]
    assert TOKEN not in str(info.value) and "META_ACCESS_TOKEN" in str(info.value)
    assert info.value.permanent and info.value.code == 190


def test_app_secret_proof_is_added_when_a_secret_is_set(monkeypatch):
    monkeypatch.setattr(get_settings(), "meta_app_secret", "shh")
    seen = {}
    client = GraphClient(TOKEN, httpx.Client(transport=httpx.MockTransport(lambda r: (seen.update(q=dict(r.url.params)), httpx.Response(200, json={}))[1])))
    client.get("me")
    assert seen["q"]["appsecret_proof"] == hmac.new(b"shh", TOKEN.encode(), hashlib.sha256).hexdigest()


@pytest.mark.parametrize("handler,kind,rate,server,permanent", [
    (lambda r: httpx.Response(429, json={"error": {"code": 4, "message": "x"}}), "api", True, False, False),
    (lambda r: httpx.Response(400, json={"error": {"code": 17, "message": "x"}}), "api", True, False, False),
    (lambda r: httpx.Response(500, json={"error": {"code": 2, "message": "x"}}), "api", False, True, False),
    (lambda r: httpx.Response(403, json={"error": {"code": 200, "message": "x"}}), "api", False, False, True),
    (lambda r: httpx.Response(400, json={"error": {"code": 100, "message": "bad param"}}), "api", False, False, True),
])
def test_error_kinds(handler, kind, rate, server, permanent):
    client = GraphClient(TOKEN, httpx.Client(transport=httpx.MockTransport(handler)))
    with pytest.raises(GraphError) as info:
        client.post("200/media", {"x": 1})
    assert (info.value.kind, info.value.rate_limited, info.value.server_side, info.value.permanent) == (kind, rate, server, permanent)


def test_permission_error_names_what_is_needed():
    client = GraphClient(TOKEN, httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(403, json={"error": {"code": 200, "message": "x"}}))))
    with pytest.raises(GraphError, match="instagram_content_publish"):
        client.get("me")


def test_connection_problems_are_told_apart():
    def refused(request):
        raise httpx.ConnectError("no route")

    def broke(request):
        raise httpx.ReadTimeout("slow")

    for handler, kind in ((refused, "not_sent"), (broke, "unknown")):
        client = GraphClient(TOKEN, httpx.Client(transport=httpx.MockTransport(handler)))
        with pytest.raises(GraphError) as info:
            client.post("200/media")
        assert info.value.kind == kind and TOKEN not in str(info.value)


# ---------- discovery ----------


def test_discovery_finds_pages_instagram_accounts_and_permissions():
    def handler(request):
        path = request.url.path.removeprefix("/v27.0")
        if path == "/me/accounts":
            return httpx.Response(200, json={"data": [{"id": "100", "name": "Demo Page", "instagram_business_account": {"id": "200", "username": "demo_ig"}}, {"id": "101", "name": "Other"}]})
        if path == "/me/assigned_pages":
            return httpx.Response(200, json={"data": [{"id": "100", "name": "Demo Page"}, {"id": "102", "name": "Third"}]})
        if path == "/me/assigned_instagram_accounts":
            return httpx.Response(200, json={"data": [{"id": "300", "username": "second_ig"}]})
        if path == "/me":
            return httpx.Response(200, json={"id": "61597008817176", "name": "Ram"})
        if path == "/me/permissions":
            return httpx.Response(200, json={"data": [{"permission": "instagram_content_publish", "status": "granted"}, {"permission": "ads_read", "status": "declined"}, {"permission": "instagram_basic", "status": "granted"}]})
        return httpx.Response(404)

    found = discovery.discover(GraphClient(TOKEN, httpx.Client(transport=httpx.MockTransport(handler))))
    assert [p["id"] for p in found.pages] == ["100", "101", "102"]  # no duplicates
    assert found.pages[0]["instagram"] == {"id": "200", "username": "demo_ig"} and found.pages[1]["instagram"] is None
    assert {a["id"] for a in found.instagram_accounts} == {"200", "300"}
    assert found.permissions == ["instagram_basic", "instagram_content_publish"]  # only granted ones
    assert found.notes == []


def test_discovery_explains_what_is_missing():
    client = GraphClient(TOKEN, httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"data": []}))))
    found = discovery.discover(client)
    assert found.pages == [] and found.permissions is None  # an empty list tells us nothing, so it is "unknown"
    assert any("No Page was listed" in n and "Check these ids" in n for n in found.notes)
    assert any("No Instagram account was listed" in n for n in found.notes)


def test_discovery_survives_failing_edges():
    def handler(request):
        if request.url.path.endswith("/me/accounts"):
            return httpx.Response(400, json={"error": {"code": 100, "message": "not for system users"}})
        return httpx.Response(200, json={"data": [{"id": "100", "name": "P"}]})

    found = discovery.discover(GraphClient(TOKEN, httpx.Client(transport=httpx.MockTransport(handler))))
    assert [p["id"] for p in found.pages] == ["100"] and any("me/accounts" in n for n in found.notes)


# ---------- images ----------


def test_card_becomes_a_jpeg(tmp_path):
    out = to_instagram_jpeg(png(tmp_path))
    assert out[:2] == b"\xff\xd8" and len(out) < 8_000_000
    assert Image.open(__import__("io").BytesIO(out)).size == (1080, 1080)


def test_big_images_are_scaled_down_and_transparency_is_flattened(tmp_path):
    import io

    big = Image.open(io.BytesIO(to_instagram_jpeg(png(tmp_path, (2000, 2000)))))
    assert big.size == (1440, 1440)
    assert Image.open(io.BytesIO(to_instagram_jpeg(png(tmp_path, (800, 800), "RGBA", "alpha.png")))).mode == "RGB"


@pytest.mark.parametrize("size,words", [((1200, 640), None), ((1200, 630), None), ((1080, 1350), None), ((1000, 400), "1.91"), ((600, 1200), "4:5"), ((200, 200), "at least 320")])
def test_shape_and_size_rules(tmp_path, size, words):
    path = png(tmp_path, size)
    if words is None:
        assert to_instagram_jpeg(path)
    else:
        with pytest.raises(ImageProblem, match=words):
            to_instagram_jpeg(path)


def test_unreadable_image(tmp_path):
    bad = tmp_path / "x.png"
    bad.write_bytes(b"not an image")
    with pytest.raises(ImageProblem, match="cannot be read"):
        to_instagram_jpeg(bad)


def test_the_biggest_fitting_version_is_chosen():
    images = [{"width": 2000, "source": "big"}, {"width": 1080, "source": "mid"}, {"width": 540, "source": "small"}]
    assert pick_image_url(images) == "mid"
    assert pick_image_url([{"width": 2000, "source": "only"}]) == "only"
    with pytest.raises(GraphError):
        pick_image_url([])


# ---------- Facebook ----------


def test_facebook_text_post_uses_the_page_token(engine):
    graph = FakeGraph()
    result = FacebookPublisher(engine, graph.client).publish("Hello Page")
    assert result.ok and result.external_id == "100_321" and result.url == "https://www.facebook.com/100_321"
    assert graph.paths() == [("GET", "/100"), ("POST", "/100/feed")]
    body = graph.body("POST", "/100/feed")
    assert "message=Hello+Page" in body and PAGE_TOKEN in body and TOKEN not in body


def test_facebook_falls_back_to_the_main_token_when_no_page_token(engine):
    graph = FakeGraph(fail_page_token=True)
    assert FacebookPublisher(engine, graph.client).publish("Hi").ok
    assert TOKEN in graph.body("POST", "/100/feed")


def test_facebook_photo_post_uploads_the_file_directly(engine, tmp_path):
    graph = FakeGraph()
    result = FacebookPublisher(engine, graph.client).publish("With picture", png(tmp_path), "alt")
    assert result.ok and result.external_id == "100_999"
    body = graph.body("POST", "/100/photos")
    assert 'name="source"' in body and 'name="caption"' in body and "With picture" in body and "true" in body
    assert ("POST", "/100/feed") not in graph.paths()


@pytest.mark.parametrize("handler,retryable,unknown", [
    (lambda r: httpx.Response(400, json={"error": {"code": 190, "message": "expired"}}), False, False),
    (lambda r: httpx.Response(403, json={"error": {"code": 200, "message": "no permission"}}), False, False),
    (lambda r: httpx.Response(429, json={"error": {"code": 4, "message": "slow down"}}), True, False),
    (lambda r: httpx.Response(500, json={"error": {"code": 2, "message": "oops"}}), False, True),
])
def test_facebook_failures_are_classified(engine, handler, retryable, unknown):
    def route(request):
        return httpx.Response(200, json={"access_token": "P"}) if request.method == "GET" else handler(request)

    result = FacebookPublisher(engine, httpx.Client(transport=httpx.MockTransport(route))).publish("x")
    assert not result.ok and result.retryable is retryable and result.outcome_unknown is unknown
    assert TOKEN not in (result.error or "") and "P" != result.error


def test_facebook_connection_failure_is_safe_to_retry(engine):
    def route(request):
        if request.method == "GET":
            return httpx.Response(200, json={})
        raise httpx.ConnectError("down")

    result = FacebookPublisher(engine, httpx.Client(transport=httpx.MockTransport(route))).publish("x")
    assert result.retryable and not result.outcome_unknown


def test_facebook_answer_without_an_id_is_treated_as_unknown(engine):
    route = lambda r: httpx.Response(200, json={})  # noqa: E731
    result = FacebookPublisher(engine, httpx.Client(transport=httpx.MockTransport(route))).publish("x")
    assert result.outcome_unknown and not result.ok


def test_facebook_setup_checks(engine, monkeypatch, tmp_path):
    assert FacebookPublisher(engine).is_configured()
    monkeypatch.setattr(get_settings(), "meta_access_token", "")
    assert not FacebookPublisher(engine).is_configured()
    monkeypatch.setattr(get_settings(), "meta_access_token", TOKEN)
    assert "image file is missing" in FacebookPublisher(engine, FakeGraph().client).publish("x", str(tmp_path / "nope.png")).error
    empty = make_engine("sqlite://")
    init_db(empty)
    assert not FacebookPublisher(empty).is_configured()
    assert "Settings > Meta" in FacebookPublisher(empty, FakeGraph().client).publish("x").error


# ---------- Instagram ----------


def test_instagram_happy_path_calls_things_in_the_right_order(engine, tmp_path):
    graph = FakeGraph()
    result = InstagramPublisher(engine, graph.client).publish("Caption #Hiring", png(tmp_path), "Hiring: Dev at Acme")
    assert result.ok and result.external_id == "media1" and result.url == "https://www.instagram.com/p/ABC/"
    assert graph.paths() == [
        ("GET", "/100"),  # page token
        ("POST", "/100/photos"),  # helper photo (unpublished)
        ("GET", "/555"),  # its public address
        ("POST", "/200/media"),  # container
        ("GET", "/container1"),  # is it ready?
        ("POST", "/200/media_publish"),
        ("GET", "/media1"),  # permalink
        ("DELETE", "/555"),  # helper photo removed
    ]
    photo = graph.body("POST", "/100/photos")
    assert "false" in photo and 'filename="card.jpg"' in photo and "image/jpeg" in photo
    container = graph.body("POST", "/200/media")
    assert "image_url=https%3A%2F%2Fcdn.test%2F1080.jpg" in container  # biggest version that fits
    assert "caption=Caption+%23Hiring" in container and "alt_text=Hiring%3A+Dev+at+Acme" in container
    assert graph.body("POST", "/200/media_publish").startswith("creation_id=container1")


def test_instagram_waits_while_the_image_is_processed(engine, tmp_path):
    graph = FakeGraph(statuses=("IN_PROGRESS", "IN_PROGRESS", "FINISHED"))
    assert InstagramPublisher(engine, graph.client).publish("x", png(tmp_path)).ok
    assert [p for _, p in graph.paths()].count("/container1") == 3


def test_instagram_processing_error_is_permanent_and_cleans_up(engine, tmp_path):
    graph = FakeGraph(statuses=("ERROR",))
    result = InstagramPublisher(engine, graph.client).publish("x", png(tmp_path))
    assert not result.ok and not result.retryable and "status ERROR" in result.error
    assert ("POST", "/200/media_publish") not in graph.paths() and ("DELETE", "/555") in graph.paths()


def test_instagram_never_ready_can_be_retried_because_nothing_was_published(engine, tmp_path):
    graph = FakeGraph(statuses=("IN_PROGRESS",))
    result = InstagramPublisher(engine, graph.client).publish("x", png(tmp_path))
    assert result.retryable and not result.outcome_unknown
    assert ("POST", "/200/media_publish") not in graph.paths()


def test_instagram_helper_upload_failure_is_retryable_when_meta_is_down(engine, tmp_path):
    result = InstagramPublisher(engine, FakeGraph(host_status=500).client).publish("x", png(tmp_path))
    assert result.retryable and not result.outcome_unknown  # nothing could be live yet


def test_instagram_publish_step_failures(engine, tmp_path):
    unknown = InstagramPublisher(engine, FakeGraph(publish_status=500).client).publish("x", png(tmp_path))
    assert unknown.outcome_unknown and not unknown.retryable and "may be live" in unknown.error
    refused = InstagramPublisher(engine, FakeGraph(publish_status=403).client).publish("x", png(tmp_path))
    assert not refused.ok and not refused.retryable and not refused.outcome_unknown


def test_instagram_helper_photo_is_removed_even_when_publishing_fails(engine, tmp_path):
    graph = FakeGraph(publish_status=500)
    InstagramPublisher(engine, graph.client).publish("x", png(tmp_path))
    assert ("DELETE", "/555") in graph.paths()


def test_instagram_still_succeeds_if_the_link_or_cleanup_fail(engine, tmp_path):
    graph = FakeGraph()
    original = graph.handle

    def handler(request):
        if request.url.path.endswith("/media1") or request.method == "DELETE":
            return httpx.Response(400, json={"error": {"code": 100, "message": "no"}})
        return original(request)

    graph.client = httpx.Client(transport=httpx.MockTransport(handler))
    result = InstagramPublisher(engine, graph.client).publish("x", png(tmp_path))
    assert result.ok and result.external_id == "media1" and result.url is None


def test_instagram_needs_an_image_and_checks_the_caption_before_calling_meta(engine, tmp_path):
    graph = FakeGraph()
    pub = InstagramPublisher(engine, graph.client)
    assert "need an image" in pub.publish("x").error
    assert "need an image" in pub.publish("x", str(tmp_path / "missing.png")).error
    assert "2200" in pub.publish("x" * 2201, png(tmp_path)).error
    assert "30 hashtags" in pub.publish(" ".join(f"#t{i}" for i in range(31)), png(tmp_path)).error
    assert "1.91" in pub.publish("x", png(tmp_path, (1000, 400), name="wide.png")).error
    assert graph.calls == []  # none of these reached Meta


def test_instagram_needs_the_account_to_be_chosen(engine, monkeypatch, tmp_path):
    empty = make_engine("sqlite://")
    init_db(empty)
    assert not InstagramPublisher(empty).is_configured()
    assert "Settings > Meta" in InstagramPublisher(empty, FakeGraph().client).publish("x", png(tmp_path)).error
    assert InstagramPublisher(engine).is_configured()
    monkeypatch.setattr(get_settings(), "meta_access_token", "")
    assert not InstagramPublisher(engine).is_configured()


def test_ids_in_env_win_over_the_saved_choice(engine, monkeypatch):
    monkeypatch.setattr(get_settings(), "meta_page_id", "111")
    monkeypatch.setattr(get_settings(), "meta_instagram_id", "222")
    from app.services.meta.common import current_ids

    ids = current_ids(engine)
    assert (ids.page_id, ids.instagram_id, ids.instagram_username) == ("111", "222", "demo_ig")


def test_settings_accept_only_numeric_ids():
    with pytest.raises(ValueError):
        MetaSettings(page_id="my-page")
    assert MetaSettings(page_id=" 123 ").page_id == "123"


# ---------- platform rules in the queue and the validator ----------


def make_post(engine, platform, image=None, n=0):
    with get_session(engine) as s:
        src = repo.get_or_create_source(s, "Manual", "manual")
        job = repo.add_job(s, data(title=f"Role {n}", application_link=f"https://acme.example/{n}"), src)
        post = posts.generate_for_job(s, job, FakeProvider(f"Acme is hiring a Role {n}."), platform=platform)
        post.image_path = image
        posts.approve_post(s, post.id)
        return post.id


def test_an_instagram_post_cannot_be_scheduled_without_an_image(engine, tmp_path):
    without = make_post(engine, "instagram", None, 0)
    with_image = make_post(engine, "instagram", png(tmp_path), 1)
    with get_session(engine) as s:
        with pytest.raises(queue.ScheduleError, match="need an image"):
            queue.schedule_post(s, without, ScheduleSettings(), now=NOW)
        assert queue.schedule_post(s, with_image, ScheduleSettings(), now=NOW).id


def test_each_platform_has_its_own_length_limit(engine):
    from app.services.ai_content.validator import validate_post

    long_text = "Acme " + "x" * 2300
    codes = lambda platform: {w["code"] for w in validate_post(long_text, [data()], platform=platform)}  # noqa: E731
    assert "too_long" in codes("instagram") and "too_long" not in codes("facebook") and "too_long" not in codes("linkedin")
    tags = " ".join(f"#t{i}" for i in range(12))
    assert "many_hashtags" in {w["code"] for w in validate_post("Acme " + tags, [data()], platform="linkedin")}
    assert not {w["code"] for w in validate_post("Acme " + tags, [data()], platform="instagram")} & {"too_many_hashtags", "too_long"}
    many = " ".join(f"#t{i}" for i in range(31))
    assert "too_many_hashtags" in {w["code"] for w in validate_post("Acme " + many, [data()], platform="instagram")}


def test_copying_a_post_to_instagram_rechecks_it_for_instagram(engine):
    with get_session(engine) as s:
        src = repo.get_or_create_source(s, "Manual", "manual")
        job = repo.add_job(s, data(), src)
        post = posts.generate_for_job(s, job, FakeProvider("Acme " + "word " * 500))
        copy = posts.clone_to_platform(s, post.id, "instagram")
        assert {w["code"] for w in copy.warnings} >= {"too_long"} and "too_long" not in {w["code"] for w in post.warnings}


# ---------- the whole journey through the queue ----------


def test_an_instagram_post_goes_out_through_the_queue_and_is_recorded(engine, tmp_path):
    post_id = make_post(engine, "instagram", png(tmp_path))
    with get_session(engine) as s:
        entry = queue.schedule_post(s, post_id, ScheduleSettings(), now=NOW)
        queue_id = entry.id
    graph = FakeGraph()
    outcome = publishing.publish_due(engine, {"instagram": InstagramPublisher(engine, graph.client)}, now=NOW + timedelta(days=2))
    assert [o.status for o in outcome] == ["published"]
    with get_session(engine) as s:
        record = s.query(PublishedPost).one()
        assert (record.platform, record.external_id, record.method) == ("instagram", "media1", "api")
        assert s.get(ScheduledPost, queue_id).status == "published" and s.get(GeneratedPost, post_id).status == "published"
    # running again never posts twice
    publishing.publish_due(engine, {"instagram": InstagramPublisher(engine, graph.client)}, now=NOW + timedelta(days=3))
    assert [p for _, p in graph.paths()].count("/200/media_publish") == 1


def test_a_failed_instagram_post_with_unknown_outcome_is_not_retried_by_itself(engine, tmp_path):
    post_id = make_post(engine, "instagram", png(tmp_path))
    with get_session(engine) as s:
        queue.schedule_post(s, post_id, ScheduleSettings(), now=NOW)
    graph = FakeGraph(publish_status=500)
    publishing.publish_due(engine, {"instagram": InstagramPublisher(engine, graph.client)}, now=NOW + timedelta(days=2))
    publishing.publish_due(engine, {"instagram": InstagramPublisher(engine, graph.client)}, now=NOW + timedelta(days=4))
    assert [p for _, p in graph.paths()].count("/200/media_publish") == 1
    with get_session(engine) as s:
        entry = s.query(ScheduledPost).one()
        assert entry.status == "failed" and entry.outcome_unknown


# ---------- API ----------


@pytest.fixture
def api(engine):
    app.dependency_overrides[get_engine] = lambda: engine
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_meta_status_never_contains_the_token(api):
    state = api.get("/api/settings/meta/status").json()
    assert state["token_set"] and state["facebook_ready"] and state["instagram_ready"]
    assert state["page_id"] == "100" and state["instagram_username"] == "demo_ig"
    assert TOKEN not in api.get("/api/settings/meta/status").text


def test_status_without_a_token_says_not_ready(api, monkeypatch):
    monkeypatch.setattr(get_settings(), "meta_access_token", "")
    state = api.get("/api/settings/meta/status").json()
    assert not state["token_set"] and not state["facebook_ready"] and not state["instagram_ready"]
    assert api.post("/api/settings/meta/discover").status_code == 422


def test_discover_endpoint_returns_what_meta_found(api, monkeypatch):
    found = discovery.Discovery(pages=[{"id": "100", "name": "P", "instagram": None}], instagram_accounts=[{"id": "200", "username": "u"}], permissions=["instagram_basic"], notes=["hint"])
    monkeypatch.setattr("app.api.settings_api.meta_discovery.discover", lambda client: found)
    body = api.post("/api/settings/meta/discover").json()
    assert body == {"identity": None, "pages": found.pages, "instagram_accounts": found.instagram_accounts, "permissions": ["instagram_basic"], "notes": ["hint"]}


def test_choosing_accounts_is_saved_and_validated(api):
    saved = api.post("/api/settings/meta/select", json={"page_id": "300", "page_name": "New", "instagram_id": "400", "instagram_username": "new_ig"}).json()
    assert (saved["page_id"], saved["instagram_id"]) == ("300", "400")
    assert api.get("/api/settings/meta/status").json()["instagram_username"] == "new_ig"
    assert api.post("/api/settings/meta/select", json={"page_id": "not-a-number"}).status_code == 422
    assert api.post("/api/settings/meta/select", json={"page_id": ""}).status_code == 422
    assert api.get("/api/settings/meta/status").json()["page_id"] == "300"  # bad input changed nothing


def test_options_and_overview_know_the_new_platforms(api, monkeypatch):
    monkeypatch.setattr("app.api.system.installed_ollama_models", lambda timeout=1.5: ["m"])
    assert api.get("/api/settings/options").json()["platforms"] == ["linkedin", "telegram", "facebook", "instagram"]
    services = api.get("/api/overview").json()["services"]
    assert services["facebook"] is True and services["instagram"] is True
    monkeypatch.setattr(get_settings(), "meta_access_token", "")
    services = api.get("/api/overview").json()["services"]
    assert services["facebook"] is False and services["instagram"] is False


def test_automation_accepts_the_new_platforms(api):
    current = api.get("/api/settings/automation").json()
    saved = api.put("/api/settings/automation", json={**current, "platforms": ["linkedin", "facebook", "instagram"]})
    assert saved.status_code == 200 and saved.json()["platforms"] == ["linkedin", "facebook", "instagram"]


# ---------- who the token is, and checking typed ids ----------


def graph_with(routes):
    def handler(request):
        path = request.url.path.removeprefix("/v27.0")
        answer = routes.get(path)
        if answer is None:
            return httpx.Response(404, json={"error": {"code": 803, "message": f"no route {path}"}})
        return answer(request) if callable(answer) else httpx.Response(200, json=answer)

    return GraphClient(TOKEN, httpx.Client(transport=httpx.MockTransport(handler)))


def test_discovery_says_who_the_token_belongs_to():
    found = discovery.discover(graph_with({"/me": {"id": "61597008817176", "name": "Ram"}}))
    assert found.identity == {"id": "61597008817176", "name": "Ram"}


def test_an_empty_permission_list_is_unknown_not_missing():
    found = discovery.discover(graph_with({"/me/permissions": {"data": []}}))
    assert found.permissions is None  # the screen then says "Meta did not list", not "all missing"


def test_check_ids_confirms_page_and_fills_in_the_linked_instagram():
    client = graph_with({
        "/100": lambda r: httpx.Response(200, json={"id": "100", "name": "SmartVidhya", "instagram_business_account": {"id": "200", "username": "kalkisofthub"}, "access_token": "P"}
                                         if "access_token" in str(r.url) else {"id": "100", "name": "SmartVidhya", "instagram_business_account": {"id": "200", "username": "kalkisofthub"}}),
        "/200": {"id": "200", "username": "kalkisofthub"},
    })
    result = discovery.check_ids(client, "100", "")
    assert result.page == {"id": "100", "name": "SmartVidhya"} and result.can_post_to_page is True
    assert result.instagram_from_page == {"id": "200", "username": "kalkisofthub"} and result.notes == []
    both = discovery.check_ids(client, "100", "200")
    assert both.instagram == {"id": "200", "username": "kalkisofthub"} and both.notes == []


def test_check_ids_explains_each_problem():
    denied = lambda r: httpx.Response(400, json={"error": {"code": 100, "message": "Unsupported get request"}})  # noqa: E731
    no_access = discovery.check_ids(graph_with({"/100": denied}), "100")
    assert no_access.page is None and "Page 100" in no_access.notes[0] and "Unsupported get request" in no_access.notes[0]

    no_link = discovery.check_ids(graph_with({"/100": {"id": "100", "name": "P"}}), "100")
    assert no_link.page and any("no Instagram account linked" in n for n in no_link.notes) and no_link.can_post_to_page is False
    assert any("Page token" in n for n in no_link.notes)

    other = graph_with({"/100": {"id": "100", "name": "P", "instagram_business_account": {"id": "200", "username": "real"}, "access_token": "x"}, "/300": {"id": "300", "username": "typed"}})
    mismatch = discovery.check_ids(other, "100", "300")
    assert any("@real" in n and "not the id you typed" in n for n in mismatch.notes)


def test_check_endpoint(api, monkeypatch):
    monkeypatch.setattr(
        "app.api.settings_api.meta_discovery.check_ids",
        lambda client, page_id, instagram_id: discovery.IdCheck(page={"id": page_id, "name": "SmartVidhya"}, instagram_from_page={"id": "200", "username": "ig"}, can_post_to_page=True),
    )
    body = api.post("/api/settings/meta/check", json={"page_id": "100"}).json()
    assert body["page"]["name"] == "SmartVidhya" and body["instagram_from_page"]["id"] == "200" and body["can_post_to_page"] is True
    assert TOKEN not in str(body)
    assert api.post("/api/settings/meta/check", json={}).status_code == 422
    assert api.post("/api/settings/meta/check", json={"page_id": "abc"}).status_code == 422
    monkeypatch.setattr(get_settings(), "meta_access_token", "")
    assert api.post("/api/settings/meta/check", json={"page_id": "100"}).status_code == 422


# ---------- tokens never reach the logs ----------


def test_secrets_are_hidden_in_log_output(tmp_path, monkeypatch, caplog):
    import logging

    from app.utils import logger as log_module

    text = (
        "HTTP Request: GET https://graph.facebook.com/v27.0/me?access_token=EAAZA4aplmgZB0BTAzIa4tZBY2p0IBODLGCu7aP9xg&appsecret_proof=abc123 "
        "and https://api.telegram.org/bot123456:ABC-def_GHI/sendMessage and Authorization: Bearer abc.def-ghi and code=XYZ789 plain EAAZA4aplmgZB0BTAzIa4tZBY2p0IBODLGCu"
    )
    cleaned = log_module.redact(text)
    for secret in ("EAAZA4aplmgZB0BT", "abc123", "123456:ABC", "abc.def-ghi", "XYZ789"):
        assert secret not in cleaned, secret
    assert "access_token=[hidden]" in cleaned and "/bot[hidden]/sendMessage" in cleaned

    record = logging.LogRecord("httpx", logging.INFO, "x", 1, text, None, None)
    assert "EAAZA4" not in log_module.RedactingFormatter("%(message)s").format(record)


def test_httpx_does_not_log_web_addresses_at_info():
    import logging

    from app.utils.logger import setup_logging

    logging.getLogger().handlers.clear()
    setup_logging()
    assert logging.getLogger("httpx").level == logging.WARNING and logging.getLogger("httpcore").level == logging.WARNING
