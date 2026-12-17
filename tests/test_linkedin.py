import json
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from app.config import get_settings
from app.database import repository as repo
from app.database.models import OAuthCredential
from app.database.session import get_engine, get_session, init_db, make_engine
from app.main import app
from app.services.ai_content import posts
from app.services.linkedin import client as li_client
from app.services.linkedin import credentials, crypto, oauth
from app.services.linkedin.publisher import LinkedInPublisher
from app.services.linkedin.text import to_little_text
from app.services.publishers.telegram import TelegramPublisher
from tests.test_posts import FakeProvider, data

NOW = datetime(2026, 11, 30, 5, 0, tzinfo=UTC)
KEY = Fernet.generate_key().decode()


@pytest.fixture(autouse=True)
def configured(monkeypatch):
    s = get_settings()
    for name, value in dict(
        token_encryption_key=KEY, linkedin_client_id="cid", linkedin_client_secret="csecret",
        linkedin_redirect_uri="http://localhost:8000/auth/linkedin/callback",
        linkedin_scopes="w_organization_social", linkedin_organization_id="",
        telegram_bot_token="123:ABC", telegram_chat_id="@chan", dashboard_password="",
    ).items():  # fmt: skip
        monkeypatch.setattr(s, name, value)
    monkeypatch.setattr(li_client, "sleep", lambda _s: None)


@pytest.fixture
def engine():
    eng = make_engine("sqlite://")
    init_db(eng)
    return eng


def mock(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


# ---------- text escaping ----------


def test_reserved_characters_are_escaped_but_hashtags_are_not():
    assert to_little_text("Dev (React) @ Acme_Tech #Hiring") == "Dev \\(React\\) \\@ Acme\\_Tech #Hiring"
    assert to_little_text("a*b~c|d{e}[f]<g>") == "a\\*b\\~c\\|d\\{e\\}\\[f\\]\\<g\\>"
    assert to_little_text("C# and #C") == "C\\# and #C"
    assert to_little_text("back\\slash") == "back\\\\slash"


def test_url_underscores_are_escaped():
    assert to_little_text("https://x.com/a?utm_source=b") == "https://x.com/a?utm\\_source=b"


# ---------- crypto ----------


def test_encrypt_roundtrip_and_wrong_key():
    token = crypto.encrypt("secret-token")
    assert "secret-token" not in token and crypto.decrypt(token) == "secret-token"
    with pytest.raises(crypto.EncryptionNotConfigured):
        crypto.decrypt(token, key=Fernet.generate_key().decode())


def test_missing_key_gives_clear_error(monkeypatch):
    monkeypatch.setattr(get_settings(), "token_encryption_key", "")
    with pytest.raises(crypto.EncryptionNotConfigured, match="generate_key"):
        crypto.encrypt("x")
    with pytest.raises(crypto.EncryptionNotConfigured):
        crypto.encrypt("x", key="not-a-key")


def test_oauth_state_is_checked():
    state = crypto.make_state()
    assert crypto.check_state(state) and not crypto.check_state("forged") and not crypto.check_state(state, ttl_seconds=-1)


# ---------- oauth ----------


def test_authorization_url_has_required_parts():
    url = oauth.authorization_url("STATE")
    q = parse_qs(urlsplit(url).query)
    assert url.startswith("https://www.linkedin.com/oauth/v2/authorization?")
    assert q["response_type"] == ["code"] and q["client_id"] == ["cid"] and q["state"] == ["STATE"]
    assert q["scope"] == ["w_organization_social"] and "csecret" not in url


def test_authorization_url_needs_app_keys(monkeypatch):
    monkeypatch.setattr(get_settings(), "linkedin_client_id", "")
    with pytest.raises(oauth.OAuthError):
        oauth.authorization_url("s")


def test_exchange_code_success_and_form_content():
    seen = {}

    def handler(request):
        seen["form"] = parse_qs(request.content.decode())
        return httpx.Response(200, json={"access_token": "AT", "expires_in": 5184000, "refresh_token": "RT",
                                         "refresh_token_expires_in": 31536000, "scope": "w_organization_social"})

    tokens = oauth.exchange_code("CODE", mock(handler))
    assert tokens.access_token == "AT" and tokens.refresh_token == "RT" and tokens.expires_in == 5184000
    assert seen["form"]["grant_type"] == ["authorization_code"] and seen["form"]["code"] == ["CODE"]


def test_oauth_error_message_has_no_secret():
    client = mock(lambda r: httpx.Response(400, json={"error": "invalid_request", "error_description": "bad code"}))
    with pytest.raises(oauth.OAuthError) as info:
        oauth.exchange_code("x", client)
    assert "bad code" in str(info.value) and "csecret" not in str(info.value)


# ---------- credentials ----------


def tokens(**kw):
    base = dict(access_token="AT1", expires_in=3600, refresh_token=None, refresh_expires_in=None, scope="w")
    base.update(kw)
    return oauth.TokenResponse(**base)


def test_tokens_are_stored_encrypted(engine):
    with get_session(engine) as s:
        credentials.save_tokens(s, tokens(refresh_token="RT1", refresh_expires_in=1000), NOW)
        row = s.query(OAuthCredential).one()
        assert "AT1" not in row.access_token_enc and "RT1" not in row.refresh_token_enc
        assert credentials.get_access_token(s, NOW) == "AT1"


def test_status_never_contains_tokens(engine):
    with get_session(engine) as s:
        credentials.save_tokens(s, tokens(access_token="TOPSECRET", expires_in=86400 * 10), NOW)
        status = credentials.connection_status(s, NOW)
        assert status.connected and status.days_left == 10 and "TOPSECRET" not in repr(status)


def test_not_connected_status(engine):
    with get_session(engine) as s:
        assert credentials.connection_status(s, NOW).connected is False
        with pytest.raises(credentials.NeedsReauthorization):
            credentials.get_access_token(s, NOW)


def test_expired_token_is_refreshed(engine):
    def handler(request):
        assert parse_qs(request.content.decode())["grant_type"] == ["refresh_token"]
        return httpx.Response(200, json={"access_token": "AT2", "expires_in": 3600, "refresh_token": "RT2", "refresh_token_expires_in": 9999})

    with get_session(engine) as s:
        credentials.save_tokens(s, tokens(refresh_token="RT1", refresh_expires_in=10**7), NOW - timedelta(days=61))
        assert credentials.get_access_token(s, NOW, mock(handler)) == "AT2"
        assert credentials.get_access_token(s, NOW) == "AT2"  # saved for next time


def test_expired_without_refresh_needs_login(engine):
    with get_session(engine) as s:
        credentials.save_tokens(s, tokens(), NOW - timedelta(days=61))
        assert credentials.connection_status(s, NOW).expired
        with pytest.raises(credentials.NeedsReauthorization):
            credentials.get_access_token(s, NOW)


def test_failed_refresh_needs_login(engine):
    client = mock(lambda r: httpx.Response(400, json={"error": "invalid_grant"}))
    with get_session(engine) as s:
        credentials.save_tokens(s, tokens(refresh_token="RT1", refresh_expires_in=10**7), NOW - timedelta(days=61))
        with pytest.raises(credentials.NeedsReauthorization):
            credentials.get_access_token(s, NOW, client)


def test_organization_selection_and_env_override(engine, monkeypatch):
    with get_session(engine) as s:
        credentials.save_tokens(s, tokens(), NOW)
        with pytest.raises(ValueError):
            credentials.set_organization(s, "abc")
        credentials.set_organization(s, "12345", "Acme")
        assert credentials.organization_id(s) == "12345"
        monkeypatch.setattr(get_settings(), "linkedin_organization_id", "999")
        assert credentials.organization_id(s) == "999"


def test_disconnect_removes_tokens(engine):
    with get_session(engine) as s:
        credentials.save_tokens(s, tokens(), NOW)
        assert credentials.disconnect(s) is True and credentials.disconnect(s) is False


# ---------- client: posting ----------


def test_text_post_request_matches_the_docs():
    seen = {}

    def handler(request):
        seen["headers"], seen["body"] = request.headers, json.loads(request.content)
        return httpx.Response(201, headers={"x-restli-id": "urn:li:share:123"})

    result = li_client.LinkedInClient("AT", "202611", mock(handler)).create_post("777", "Hi (all) #Hiring")
    assert result.ok and result.external_id == "urn:li:share:123"
    assert result.url == "https://www.linkedin.com/feed/update/urn:li:share:123/"
    h, b = seen["headers"], seen["body"]
    assert h["authorization"] == "Bearer AT" and h["linkedin-version"] == "202611"
    assert h["x-restli-protocol-version"] == "2.0.0"
    assert b["author"] == "urn:li:organization:777" and b["lifecycleState"] == "PUBLISHED"
    assert b["visibility"] == "PUBLIC" and b["distribution"]["feedDistribution"] == "MAIN_FEED"
    assert b["commentary"] == "Hi \\(all\\) #Hiring" and "content" not in b


def test_image_post_references_the_image():
    seen = {}
    client = mock(lambda r: (seen.update(body=json.loads(r.content)), httpx.Response(201, headers={"x-restli-id": "u"}))[1])
    li_client.LinkedInClient("AT", "202611", client).create_post("7", "x", "urn:li:image:abc", "alt text")
    assert seen["body"]["content"]["media"] == {"id": "urn:li:image:abc", "altText": "alt text"}


@pytest.mark.parametrize("status,retryable,unknown", [
    (429, True, False), (500, False, True), (503, False, True), (409, False, True),
    (401, False, False), (403, False, False), (422, False, False), (400, False, False),
])
def test_error_classification(status, retryable, unknown):
    client = mock(lambda r: httpx.Response(status, json={"message": "nope"}))
    result = li_client.LinkedInClient("AT", "202611", client).create_post("7", "x")
    assert not result.ok and result.retryable is retryable and result.outcome_unknown is unknown
    assert "AT" not in (result.error or "").replace("ACCESS", "").replace("LinkedIn answered", "")


def test_connection_failure_before_sending_is_safe_to_retry():
    def handler(request):
        raise httpx.ConnectError("no route")

    result = li_client.LinkedInClient("AT", "202611", mock(handler)).create_post("7", "x")
    assert result.retryable and not result.outcome_unknown


def test_timeout_after_sending_is_unknown_and_not_retryable():
    def handler(request):
        raise httpx.ReadTimeout("slow")

    result = li_client.LinkedInClient("AT", "202611", mock(handler)).create_post("7", "x")
    assert result.outcome_unknown and not result.retryable


def test_403_message_explains_what_to_check():
    client = mock(lambda r: httpx.Response(403, json={"message": "ACCESS_DENIED"}))
    assert "w_organization_social" in li_client.LinkedInClient("AT", "202611", client).create_post("7", "x").error


# ---------- client: organizations and images ----------


def test_list_admin_organizations():
    payload = {"elements": [{"organization": "urn:li:organization:111", "role": "ADMINISTRATOR"},
                            {"organization": "urn:li:person:5"}]}  # fmt: skip
    client = mock(lambda r: httpx.Response(200, json=payload))
    assert li_client.LinkedInClient("AT", "202611", client).list_admin_organizations() == ["111"]


def test_list_organizations_forbidden():
    client = mock(lambda r: httpx.Response(403, json={"message": "no scope"}))
    with pytest.raises(li_client.LinkedInAPIError):
        li_client.LinkedInClient("AT", "202611", client).list_admin_organizations()


def make_image(tmp_path):
    path = tmp_path / "card.png"
    path.write_bytes(b"\x89PNG fake")
    return str(path)


def image_handler(states):
    states = list(states)

    def handler(request: httpx.Request):
        if request.url.path == "/rest/images" and request.method == "POST":
            return httpx.Response(200, json={"value": {"uploadUrl": "https://upload.test/put", "image": "urn:li:image:abc"}})
        if request.method == "PUT":
            assert request.content == b"\x89PNG fake" and request.headers["authorization"] == "Bearer AT"
            return httpx.Response(201)
        return httpx.Response(200, json={"status": states.pop(0) if len(states) > 1 else states[0]})

    return handler


def test_upload_image_waits_until_available(tmp_path):
    client = li_client.LinkedInClient("AT", "202611", mock(image_handler(["WAITING_UPLOAD", "PROCESSING", "AVAILABLE"])))
    assert client.upload_image("urn:li:organization:1", make_image(tmp_path)) == "urn:li:image:abc"


def test_upload_image_processing_failed_is_permanent(tmp_path):
    client = li_client.LinkedInClient("AT", "202611", mock(image_handler(["PROCESSING_FAILED"])))
    with pytest.raises(li_client.LinkedInAPIError) as info:
        client.upload_image("urn:li:organization:1", make_image(tmp_path))
    assert info.value.retryable is False


def test_upload_image_never_ready_is_retryable(tmp_path):
    client = li_client.LinkedInClient("AT", "202611", mock(image_handler(["PROCESSING"])))
    with pytest.raises(li_client.LinkedInAPIError) as info:
        client.upload_image("urn:li:organization:1", make_image(tmp_path))
    assert info.value.retryable is True


# ---------- publisher ----------


def connected(engine, org="555"):
    with get_session(engine) as s:
        credentials.save_tokens(s, tokens(access_token="AT", expires_in=86400 * 30))
        credentials.set_organization(s, org)


def test_publisher_needs_keys_login_and_page(engine, monkeypatch):
    pub = LinkedInPublisher(engine)
    assert not pub.is_configured()  # no login yet
    with get_session(engine) as s:
        credentials.save_tokens(s, tokens(expires_in=86400))
    assert not pub.is_configured()  # no page chosen
    with get_session(engine) as s:
        credentials.set_organization(s, "555")
    assert pub.is_configured()
    monkeypatch.setattr(get_settings(), "linkedin_client_secret", "")
    assert not pub.is_configured()


def test_publisher_happy_path_text_only(engine):
    connected(engine)
    client = mock(lambda r: httpx.Response(201, headers={"x-restli-id": "urn:li:share:42"}))
    result = LinkedInPublisher(engine, client).publish("Hello")
    assert result.ok and result.external_id == "urn:li:share:42"


def test_publisher_with_image(engine, tmp_path):
    connected(engine)
    calls = []

    def handler(request):
        calls.append((request.method, request.url.path))
        if request.url.path == "/rest/posts":
            body = json.loads(request.content)
            assert body["content"]["media"]["id"] == "urn:li:image:abc"
            return httpx.Response(201, headers={"x-restli-id": "urn:li:share:7"})
        return image_handler(["AVAILABLE"])(request)

    result = LinkedInPublisher(engine, mock(handler)).publish("Hello", make_image(tmp_path), "alt")
    assert result.ok and calls[-1] == ("POST", "/rest/posts")


def test_publisher_image_failure_posts_nothing(engine, tmp_path):
    connected(engine)
    posted = []

    def handler(request):
        if request.url.path == "/rest/posts":
            posted.append(1)
        if request.url.path == "/rest/images" and request.method == "POST":
            return httpx.Response(503)
        return httpx.Response(200)

    result = LinkedInPublisher(engine, mock(handler)).publish("Hello", make_image(tmp_path))
    assert not result.ok and result.retryable and posted == []


def test_publisher_missing_image_file_fails_cleanly(engine):
    connected(engine)
    result = LinkedInPublisher(engine, mock(lambda r: httpx.Response(201))).publish("Hello", "C:/nope.png")
    assert not result.ok and "missing" in result.error


def test_publisher_expired_login_fails_without_calling_linkedin(engine):
    with get_session(engine) as s:
        credentials.save_tokens(s, tokens(), NOW - timedelta(days=90))
        credentials.set_organization(s, "555")
    called = []
    result = LinkedInPublisher(engine, mock(lambda r: called.append(1) or httpx.Response(201))).publish("Hello")
    assert not result.ok and "Log in" in result.error and called == []


# ---------- telegram ----------


def test_telegram_message_and_photo(tmp_path):
    seen = []

    def handler(request):
        seen.append(request.url.path)
        return httpx.Response(200, json={"result": {"message_id": 9}})

    pub = TelegramPublisher(mock(handler))
    assert pub.is_configured()
    assert pub.publish("Hi").external_id == "9" and seen[-1].endswith("/sendMessage")
    image = tmp_path / "a.png"
    image.write_bytes(b"png")
    assert pub.publish("Hi", str(image)).ok and seen[-1].endswith("/sendPhoto")


def test_telegram_errors_never_contain_the_token():
    pub = TelegramPublisher(mock(lambda r: httpx.Response(400, json={"description": "chat not found"})))
    result = pub.publish("Hi")
    assert not result.ok and "chat not found" in result.error and "123:ABC" not in result.error

    def boom(request):
        raise httpx.ConnectError("failed for https://api.telegram.org/bot123:ABC/sendMessage")

    result = TelegramPublisher(mock(boom)).publish("Hi")
    assert result.retryable and "123:ABC" not in result.error


def test_telegram_not_configured(monkeypatch):
    monkeypatch.setattr(get_settings(), "telegram_chat_id", "")
    assert not TelegramPublisher().is_configured()


# ---------- clone to another platform ----------


def test_clone_post_to_telegram(engine):
    with get_session(engine) as s:
        source = repo.get_or_create_source(s, "Manual", "manual")
        job = repo.add_job(s, data(), source)
        post = posts.generate_for_job(s, job, FakeProvider("Hello"))
        copy = posts.clone_to_platform(s, post.id, "telegram")
        assert copy.platform == "telegram" and copy.content == post.content and copy.status == "pending_approval"
        with pytest.raises(posts.PostExistsError):
            posts.clone_to_platform(s, post.id, "telegram")
        with pytest.raises(posts.PostError):
            posts.clone_to_platform(s, post.id, "myspace")


# ---------- API routes ----------


@pytest.fixture
def api(engine):
    app.dependency_overrides[get_engine] = lambda: engine
    yield TestClient(app, follow_redirects=False)
    app.dependency_overrides.clear()


def test_login_redirects_to_linkedin(api):
    response = api.get("/auth/linkedin/login")
    assert response.status_code in (302, 307) and response.headers["location"].startswith("https://www.linkedin.com/oauth/")


def test_callback_rejects_bad_state_and_errors(api):
    assert api.get("/auth/linkedin/callback", params={"code": "c", "state": "forged"}).status_code == 400
    assert api.get("/auth/linkedin/callback", params={"code": "c"}).status_code == 400
    denied = api.get("/auth/linkedin/callback", params={"error": "user_cancelled_authorize", "error_description": "<b>no</b>"})
    assert denied.status_code == 400 and "<b>no</b>" not in denied.text


def test_callback_success_saves_encrypted_login_and_picks_single_page(api, engine, monkeypatch):
    monkeypatch.setattr(oauth, "exchange_code", lambda code, client=None: tokens(access_token="SECRETAT"))
    monkeypatch.setattr("app.api.auth.LinkedInClient.list_admin_organizations", lambda self: ["424242"])
    response = api.get("/auth/linkedin/callback", params={"code": "c", "state": crypto.make_state()})
    assert response.status_code == 200 and "connected" in response.text and "SECRETAT" not in response.text
    status = api.get("/api/settings/linkedin/status").json()
    assert status["connected"] and status["organization_id"] == "424242"
    assert "SECRETAT" not in json.dumps(status) and "access_token" not in json.dumps(status)


def test_disconnect_requires_password_when_set(api, monkeypatch):
    monkeypatch.setattr(get_settings(), "dashboard_password", "pw")
    assert api.post("/api/settings/linkedin/disconnect").status_code == 401
    assert api.post("/api/settings/linkedin/disconnect", headers={"X-Password": "wrong"}).status_code == 401
    assert api.post("/api/settings/linkedin/disconnect", headers={"X-Password": "pw"}).status_code == 404  # passes guard, not connected


def test_job_writes_are_protected_by_password(api, monkeypatch):
    monkeypatch.setattr(get_settings(), "dashboard_password", "pw")
    body = {"company": "A", "title": "B"}
    assert api.post("/api/jobs", json=body).status_code == 401
    assert api.post("/api/jobs", json=body, headers={"X-Password": "pw"}).status_code == 201
    assert api.get("/api/jobs").status_code == 401  # reading needs the password too
    assert api.get("/api/jobs", headers={"X-Password": "pw"}).status_code == 200
