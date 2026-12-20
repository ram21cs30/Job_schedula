"""The photo library: stored as bytes in the database, not on disk, so it survives a redeploy
(Render's free tier wipes local files on every deploy - see app/services/media/library.py)."""

import pytest
from fastapi.testclient import TestClient

from app.database.session import get_engine, get_session, init_db, make_engine
from app.main import app
from app.services.media import library

PNG_1PX = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108020000009077"
    "53de0000000c4944415408d763f8ffff3f0005fe02fea739666700000000494"
    "54e44ae426082"
)


@pytest.fixture
def engine():
    eng = make_engine("sqlite://")
    init_db(eng)
    return eng


def test_add_list_pick_remove_round_trip(engine):
    with get_session(engine) as s:
        assert library.pick_random_image(s) is None
        row = library.add_image(s, PNG_1PX, "photo.png")
        assert row.id is not None and row.content_type == "image/png"

    with get_session(engine) as s:
        assert [r.filename for r in library.list_images(s)] == ["photo.png"]
        picked = library.pick_random_image(s)
        assert picked is not None and picked.read() == PNG_1PX

    with get_session(engine) as s:
        assert library.remove_image(s, row.id) is True
        assert library.remove_image(s, row.id) is False
        assert library.list_images(s) == []


def test_rejects_too_large_or_wrong_type(engine):
    with get_session(engine) as s:
        with pytest.raises(ValueError):
            library.add_image(s, b"x" * (library.MAX_IMAGE_BYTES + 1), "photo.png")
        with pytest.raises(ValueError):
            library.add_image(s, PNG_1PX, "photo.txt")


@pytest.fixture
def api(engine, monkeypatch):
    app.dependency_overrides[get_engine] = lambda: engine
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_upload_serve_remove_via_api(api):
    uploaded = api.post(
        "/api/media-library", files={"file": ("photo.png", PNG_1PX, "image/png")}
    ).json()
    assert uploaded["filename"] == "photo.png"

    listed = api.get("/api/media-library").json()
    assert len(listed) == 1 and listed[0]["id"] == uploaded["id"]

    served = api.get(uploaded["url"])
    assert served.status_code == 200 and served.content == PNG_1PX

    assert api.delete(f"/api/media-library/{uploaded['id']}").json() == {"removed": True}
    assert api.get(uploaded["url"]).status_code == 404
