from datetime import UTC, datetime, timedelta

import pytest

from app.database import repository as repo
from app.database.models import GeneratedPost, Job, PublishedPost, ScheduledPost
from app.database.session import get_session, init_db, make_engine
from app.services.ai_content import posts
from app.services.publishers.base import PublishResult, Publisher
from app.services.scheduling import publishing, queue, slots
from app.services.scheduling.settings import ScheduleSettings
from tests.test_posts import FakeProvider, data

MON_1030_IST = datetime(2026, 11, 30, 5, 0, tzinfo=UTC)  # Monday 30 Nov 2026, 10:30 in India
SETTINGS = ScheduleSettings()  # 11:00 and 16:00 India time, Monday to Friday, 2 per day, 120 min gap


def ist(day: int, hour: int, minute: int = 0, month: int = 11) -> datetime:
    """A moment given in India time, returned in UTC."""
    return datetime(2026, month, day, hour, minute, tzinfo=UTC) - timedelta(hours=5, minutes=30)


@pytest.fixture
def engine():
    eng = make_engine("sqlite://")
    init_db(eng)
    return eng


def approved_post(engine, n: int = 0, platform: str = "linkedin") -> int:
    with get_session(engine) as s:
        source = repo.get_or_create_source(s, "Manual", "manual")
        job = repo.add_job(s, data(title=f"Role {n}", application_link=f"https://acme.example/{n}"), source)
        post = posts.generate_for_job(s, job, FakeProvider(f"Opening {n}"), platform=platform)
        posts.approve_post(s, post.id)
        return post.id


class FakePublisher(Publisher):
    platform = "linkedin"

    def __init__(self, *results: PublishResult, configured: bool = True, boom: bool = False):
        self.results = list(results) or [PublishResult(ok=True, external_id="urn:li:share:1", url="https://li.example/1")]
        self.configured, self.boom, self.calls = configured, boom, []

    def is_configured(self) -> bool:
        return self.configured

    def publish(self, text, image_path=None, image_alt=None):
        self.calls.append(text)
        if self.boom:
            raise RuntimeError("token=SECRET")
        return self.results[min(len(self.calls) - 1, len(self.results) - 1)]


# ---------- settings ----------


def test_settings_defaults_match_the_brief():
    assert SETTINGS.timezone == "Asia/Kolkata" and SETTINGS.slots == ["11:00", "16:00"]


@pytest.mark.parametrize("bad", [dict(timezone="Mars/Base"), dict(slots=["25:00"]), dict(slots=[]),
                                 dict(days=[]), dict(days=[7]), dict(max_posts_per_day=0)])
def test_bad_settings_rejected(bad):
    with pytest.raises(ValueError):
        ScheduleSettings(**bad)


def test_slots_accept_text_and_are_sorted():
    assert ScheduleSettings(slots="16:00, 09:30").slots == ["09:30", "16:00"]


# ---------- slot finding ----------


def test_first_slot_is_next_one_today(engine):
    with get_session(engine) as s:
        assert slots.next_free_slot(s, SETTINGS, now=MON_1030_IST) == ist(30, 11)


def test_slots_fill_in_order_and_respect_daily_limit(engine):
    ids = [approved_post(engine, i) for i in range(3)]
    with get_session(engine) as s:
        times = [queue.schedule_post(s, pid, SETTINGS, now=MON_1030_IST).scheduled_for for pid in ids]
    assert [t.replace(tzinfo=UTC) for t in times] == [ist(30, 11), ist(30, 16), ist(1, 11, month=12)]


def test_weekend_is_skipped(engine):
    friday_evening = ist(4, 17, month=12)  # Friday 4 Dec, 17:00 India
    with get_session(engine) as s:
        assert slots.next_free_slot(s, SETTINGS, now=friday_evening) == ist(7, 11, month=12)


def test_weekend_can_be_enabled(engine):
    weekend = ScheduleSettings(days=[5, 6])
    with get_session(engine) as s:
        assert slots.next_free_slot(s, weekend, now=MON_1030_IST) == ist(5, 11, month=12)


def test_minimum_gap_skips_close_slots(engine):
    close = ScheduleSettings(slots=["11:00", "12:00", "16:00"], min_interval_minutes=180)
    pid1, pid2 = approved_post(engine, 1), approved_post(engine, 2)
    with get_session(engine) as s:
        queue.schedule_post(s, pid1, close, now=MON_1030_IST)
        second = queue.schedule_post(s, pid2, close, now=MON_1030_IST)
        assert second.scheduled_for.replace(tzinfo=UTC) == ist(30, 16)


def test_no_slot_error(engine):
    with get_session(engine) as s:
        with pytest.raises(LookupError):
            slots.next_free_slot(s, SETTINGS, now=MON_1030_IST, horizon_days=0)


# ---------- queue ----------


def test_only_approved_posts_can_be_scheduled(engine):
    with get_session(engine) as s:
        source = repo.get_or_create_source(s, "Manual", "manual")
        job = repo.add_job(s, data(), source)
        post = posts.generate_for_job(s, job, FakeProvider())
        with pytest.raises(queue.ScheduleError):
            queue.schedule_post(s, post.id, SETTINGS, now=MON_1030_IST)


def test_schedule_marks_post_and_blocks_a_second_entry(engine):
    pid = approved_post(engine)
    with get_session(engine) as s:
        queue.schedule_post(s, pid, SETTINGS, now=MON_1030_IST)
        assert s.get(GeneratedPost, pid).status == "scheduled"
        with pytest.raises(queue.ScheduleError):
            queue.schedule_post(s, pid, SETTINGS, now=MON_1030_IST)


def test_manual_time_rules(engine):
    p1, p2 = approved_post(engine, 1), approved_post(engine, 2)
    with get_session(engine) as s:
        with pytest.raises(queue.ScheduleError):
            queue.schedule_post(s, p1, SETTINGS, when=MON_1030_IST - timedelta(hours=1), now=MON_1030_IST)
        queue.schedule_post(s, p1, SETTINGS, when=ist(30, 14), now=MON_1030_IST)
        with pytest.raises(queue.ScheduleError, match="minimum gap"):
            queue.schedule_post(s, p2, SETTINGS, when=ist(30, 15), now=MON_1030_IST)
        entry = queue.schedule_post(s, p2, SETTINGS, when=ist(30, 15), ignore_limits=True, now=MON_1030_IST)
        assert entry.id is not None


def test_reschedule_and_cancel(engine):
    pid = approved_post(engine)
    with get_session(engine) as s:
        entry = queue.schedule_post(s, pid, SETTINGS, now=MON_1030_IST)
        moved = queue.reschedule(s, entry.id, ist(1, 11, month=12), SETTINGS, now=MON_1030_IST)
        assert moved.scheduled_for.replace(tzinfo=UTC) == ist(1, 11, month=12)
        queue.cancel_scheduled(s, entry.id)
        assert s.get(GeneratedPost, pid).status == "approved"
        with pytest.raises(queue.ScheduleError):
            queue.cancel_scheduled(s, entry.id)
        # and it can be scheduled again
        assert queue.schedule_post(s, pid, SETTINGS, now=MON_1030_IST).id != entry.id


# ---------- publishing ----------


def schedule_now(engine, pid, when=None):
    with get_session(engine) as s:
        return queue.schedule_post(s, pid, SETTINGS, when=when or MON_1030_IST + timedelta(hours=1), now=MON_1030_IST).id


LATER = MON_1030_IST + timedelta(hours=2)


def test_due_post_is_published_and_recorded(engine):
    pid = approved_post(engine)
    qid = schedule_now(engine, pid)
    pub = FakePublisher()
    out = publishing.publish_due(engine, {"linkedin": pub}, now=LATER)
    assert [o.status for o in out] == ["published"] and len(pub.calls) == 1
    with get_session(engine) as s:
        assert s.get(GeneratedPost, pid).status == "published"
        assert s.get(ScheduledPost, qid).status == "published"
        record = s.query(PublishedPost).one()
        assert record.external_id == "urn:li:share:1" and record.method == "api"
        assert s.query(Job).one().status == "posted"


def test_not_yet_due_is_left_alone(engine):
    approved_post(engine)
    schedule_now(engine, 1, when=MON_1030_IST + timedelta(hours=5))
    pub = FakePublisher()
    assert publishing.publish_due(engine, {"linkedin": pub}, now=LATER) == [] and pub.calls == []


def test_running_twice_never_publishes_twice(engine):
    approved_post(engine)
    schedule_now(engine, 1)
    pub = FakePublisher()
    publishing.publish_due(engine, {"linkedin": pub}, now=LATER)
    publishing.publish_due(engine, {"linkedin": pub}, now=LATER + timedelta(minutes=1))
    assert len(pub.calls) == 1


def test_claim_is_atomic(engine):
    approved_post(engine)
    qid = schedule_now(engine, 1)
    with get_session(engine) as s:
        assert publishing._claim(s, qid, LATER) is True
        assert publishing._claim(s, qid, LATER) is False


def test_unconfigured_platform_waits_for_manual_publishing(engine):
    approved_post(engine)
    qid = schedule_now(engine, 1)
    pub = FakePublisher(configured=False)
    assert publishing.publish_due(engine, {"linkedin": pub}, now=LATER) == []
    with get_session(engine) as s:
        assert s.get(ScheduledPost, qid).status == "scheduled"


def test_safe_failure_is_retried_with_backoff_then_succeeds(engine):
    approved_post(engine)
    qid = schedule_now(engine, 1)
    pub = FakePublisher(PublishResult(ok=False, error="429 too many requests", retryable=True),
                        PublishResult(ok=True, external_id="urn:li:share:9"))  # fmt: skip
    first = publishing.publish_due(engine, {"linkedin": pub}, now=LATER)
    assert first[0].status == "retry_scheduled"
    assert publishing.publish_due(engine, {"linkedin": pub}, now=LATER + timedelta(minutes=2)) == []  # backoff
    second = publishing.publish_due(engine, {"linkedin": pub}, now=LATER + timedelta(minutes=6))
    assert second[0].status == "published" and len(pub.calls) == 2
    with get_session(engine) as s:
        assert s.get(ScheduledPost, qid).attempts == 2


def test_retries_stop_after_max_attempts(engine):
    approved_post(engine)
    qid = schedule_now(engine, 1)
    pub = FakePublisher(PublishResult(ok=False, error="429", retryable=True))
    when = LATER
    for _ in range(5):
        publishing.publish_due(engine, {"linkedin": pub}, now=when)
        when += timedelta(hours=2)
    assert len(pub.calls) == 3
    with get_session(engine) as s:
        assert s.get(ScheduledPost, qid).status == "failed"


def test_unknown_outcome_is_never_retried_automatically(engine):
    pid = approved_post(engine)
    qid = schedule_now(engine, 1)
    pub = FakePublisher(PublishResult(ok=False, error="timeout after sending", retryable=True, outcome_unknown=True))
    publishing.publish_due(engine, {"linkedin": pub}, now=LATER)
    publishing.publish_due(engine, {"linkedin": pub}, now=LATER + timedelta(days=1))
    assert len(pub.calls) == 1
    with get_session(engine) as s:
        entry = s.get(ScheduledPost, qid)
        assert entry.status == "failed" and entry.outcome_unknown
        assert s.get(GeneratedPost, pid).status == "failed"


def test_permanent_failure_is_not_retried(engine):
    approved_post(engine)
    qid = schedule_now(engine, 1)
    pub = FakePublisher(PublishResult(ok=False, error="403 access denied"))
    publishing.publish_due(engine, {"linkedin": pub}, now=LATER)
    with get_session(engine) as s:
        assert s.get(ScheduledPost, qid).status == "failed" and not s.get(ScheduledPost, qid).outcome_unknown


def test_publisher_crash_is_contained_and_hides_secrets(engine):
    approved_post(engine)
    qid = schedule_now(engine, 1)
    out = publishing.publish_due(engine, {"linkedin": FakePublisher(boom=True)}, now=LATER)
    assert out[0].status == "failed" and "SECRET" not in out[0].message
    with get_session(engine) as s:
        assert s.get(ScheduledPost, qid).outcome_unknown is True


def test_stale_publishing_entry_is_recovered_as_unknown(engine):
    approved_post(engine)
    qid = schedule_now(engine, 1)
    with get_session(engine) as s:
        publishing._claim(s, qid, LATER)
    with get_session(engine) as s:
        assert publishing.recover_stale(s, LATER + timedelta(minutes=5)) == 0
        assert publishing.recover_stale(s, LATER + timedelta(minutes=30)) == 1
        entry = s.get(ScheduledPost, qid)
        assert entry.status == "failed" and entry.outcome_unknown


def test_unapproved_at_publish_time_is_not_posted(engine):
    pid = approved_post(engine)
    qid = schedule_now(engine, 1)
    with get_session(engine) as s:
        s.get(GeneratedPost, pid).approval_status = "pending"
    pub = FakePublisher()
    publishing.publish_due(engine, {"linkedin": pub}, now=LATER)
    assert pub.calls == []
    with get_session(engine) as s:
        assert s.get(ScheduledPost, qid).status == "failed"


def test_manual_publish_records_and_blocks_double_publish(engine):
    pid = approved_post(engine)
    schedule_now(engine, pid)
    with get_session(engine) as s:
        record = publishing.mark_published_manually(s, pid, "https://li.example/me")
        assert record.method == "manual" and s.get(GeneratedPost, pid).status == "published"
        assert s.query(ScheduledPost).one().status == "published"
        with pytest.raises(posts.PostError):
            publishing.mark_published_manually(s, pid)


def test_retry_failed_after_checking(engine):
    approved_post(engine)
    qid = schedule_now(engine, 1)
    publishing.publish_due(engine, {"linkedin": FakePublisher(PublishResult(ok=False, error="403"))}, now=LATER)
    with get_session(engine) as s:
        publishing.retry_failed(s, qid, now=LATER)
    out = publishing.publish_due(engine, {"linkedin": FakePublisher()}, now=LATER + timedelta(minutes=5))
    assert out[0].status == "published"


def test_cannot_retry_something_already_published(engine):
    pid = approved_post(engine)
    qid = schedule_now(engine, pid)
    publishing.publish_due(engine, {"linkedin": FakePublisher()}, now=LATER)
    with get_session(engine) as s:
        with pytest.raises(posts.PostError):
            publishing.retry_failed(s, qid)
