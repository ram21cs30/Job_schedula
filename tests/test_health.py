from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health_returns_ok():
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["timezone"] == "Asia/Kolkata"


def test_auto_publish_is_off_by_default():
    body = client.get("/health").json()
    assert body["auto_publish_enabled"] is False
