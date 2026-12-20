import random
import struct

import pytest

from app.database import repository as repo
from app.database.session import get_session, init_db, make_engine
from app.models.job import JobData
from app.services.ai_content import posts
from app.services.media import cards, service
from tests.test_posts import FakeProvider, data


def png_size(path) -> tuple[int, int]:
    raw = path.read_bytes()
    assert raw[:8] == b"\x89PNG\r\n\x1a\n"
    return struct.unpack(">II", raw[16:24])


def test_render_handles_special_characters_safely(tmp_path):
    evil = JobData(company="<script>alert(1)</script>", title='"><img src=x onerror=alert(1)>', skills=["<b>x</b>"])
    out = cards.render_card(cards.card_from_job(evil, brand="<i>Brand</i>"), tmp_path / "c.png", "midnight")
    assert png_size(out) == (1080, 1080)


def test_card_uses_only_supplied_facts():
    job = JobData(company="Acme", title="Dev")
    texts = cards.visible_texts(cards.card_from_job(job))
    assert "Acme" in texts and "Dev" in texts
    assert cards.facts(cards.card_from_job(job)) == []


def test_unknown_template_rejected(tmp_path):
    with pytest.raises(ValueError):
        cards.render_card(cards.Card(title="a", company="b"), tmp_path / "c.png", "neon")


def test_five_themes_and_rotation_avoids_recent():
    assert len(cards.THEME_NAMES) == 5
    rng = random.Random(1)
    for _ in range(30):
        assert cards.pick_template(["midnight", "indigo"], rng) not in ("midnight", "indigo")


def test_alt_text():
    card = cards.card_from_job(data())
    assert cards.alt_text(card) == "Hiring: React Developer at Acme in Pune, India"
    roundup = cards.card_for_roundup([data(), data(company="Beta", title="Java Dev")])
    assert "2 job openings" in cards.alt_text(roundup) and "Java Dev at Beta" in cards.alt_text(roundup)


def test_roundup_card_lists_at_most_five_roles():
    many = [data(title=f"Role {i}") for i in range(8)]
    assert len(cards.card_for_roundup(many).roles) == 5


@pytest.mark.parametrize("size,expected", [("square", (1080, 1080)), ("landscape", (1200, 630))])
def test_render_makes_png_of_right_size(tmp_path, size, expected):
    out = cards.render_card(cards.card_from_job(data()), tmp_path / "c.png", "emerald", size)
    assert png_size(out) == expected


def test_attach_image_to_post(tmp_path):
    engine = make_engine("sqlite://")
    init_db(engine)
    with get_session(engine) as s:
        source = repo.get_or_create_source(s, "Manual", "manual")
        job = repo.add_job(s, data(), source)
        post = posts.generate_for_job(s, job, FakeProvider())
        service.attach_image(s, post.id, media_dir=tmp_path, template="indigo")
        assert post.image_path.endswith("post_%d_indigo.png" % post.id)
        assert png_size(tmp_path / f"post_{post.id}_indigo.png") == (1080, 1080)
        assert "React Developer" in post.image_alt
        service.remove_image(s, post.id)
        assert post.image_path is None


def test_scheduled_post_image_is_locked(tmp_path):
    engine = make_engine("sqlite://")
    init_db(engine)
    with get_session(engine) as s:
        source = repo.get_or_create_source(s, "Manual", "manual")
        post = posts.generate_for_job(s, repo.add_job(s, data(), source), FakeProvider())
        post.status = "scheduled"
        with pytest.raises(posts.PostLockedError):
            service.attach_image(s, post.id, media_dir=tmp_path)
