import random

import pytest

from app.database import repository as repo
from app.database.session import get_session, init_db, make_engine
from app.models.job import JobData
from app.services.ai_content import posts
from app.services.ai_content.base import AIProvider
from app.services.ai_content.formatters import for_platform, to_whatsapp
from app.services.ai_content.generator import build_post, build_roundup
from app.services.ai_content.styles import CTAS, PER_JOB_STYLES, STYLES, pick_cta, pick_style
from app.services.ai_content.validator import has_errors, validate_post


class FakeProvider(AIProvider):
    model = "fake-model"

    def __init__(self, *answers: str) -> None:
        self.answers = list(answers) or ["Hiring now: React Developer at Acme."]
        self.prompts: list[str] = []

    def generate(self, prompt, system=None):
        self.prompts.append(prompt)
        return self.answers[(len(self.prompts) - 1) % len(self.answers)]


def data(**kw) -> JobData:
    base = dict(
        company="Acme", title="React Developer", location="Pune, India", work_mode="hybrid",
        experience="2-4 years", skills=["React", "TypeScript"],
        application_link="https://acme.example/jobs/1", description="Build web apps with React.",
    )  # fmt: skip
    base.update(kw)
    return JobData(**base)


def codes(warnings) -> set[str]:
    return {w["code"] for w in warnings}


# ---------- validator ----------


def test_clean_post_has_no_warnings():
    text = "Acme is hiring a React Developer in Pune, India. 2-4 years, hybrid.\nApply here: https://acme.example/jobs/1"
    assert validate_post(text, [data()]) == []


def test_invented_link_and_email_are_errors():
    w = validate_post("Acme: apply at https://evil.example or mail hr@evil.com", [data()])
    assert {"unknown_link", "unknown_email"} <= codes(w) and has_errors(w)


def test_real_link_with_tracking_params_is_accepted():
    w = validate_post("Acme: https://acme.example/jobs/1?utm_source=x", [data()])
    assert "unknown_link" not in codes(w)


def test_invented_salary_is_an_error():
    assert "salary_not_in_data" in codes(validate_post("Acme pays ₹25 LPA", [data()]))
    assert "salary_not_in_data" in codes(validate_post("Acme pays $120k", [data()]))


def test_real_salary_is_accepted():
    job = data(salary="₹20 LPA to 25 LPA")
    assert "salary_not_in_data" not in codes(validate_post("Acme pays 20 LPA to 25 LPA", [job]))


def test_wrong_experience_is_flagged():
    assert "experience_mismatch" in codes(validate_post("Acme needs 7+ years", [data()]))
    assert "experience_mismatch" not in codes(validate_post("Acme needs 2-4 years", [data()]))


def test_invented_benefits_deadline_level_mode_and_tech():
    text = "Acme offers health insurance, bonus. Senior role, remote. Apply by Friday. Python and AWS."
    found = codes(validate_post(text, [data()]))
    assert {"benefit_not_in_data", "level_not_in_data", "work_mode_not_in_data",
            "deadline_not_in_data", "skill_not_in_data"} <= found  # fmt: skip


def test_tech_names_do_not_match_inside_other_words():
    # 'java' must not be found inside 'javascript', and facts may mention it
    job = data(skills=["JavaScript"], title="JavaScript Developer")
    assert "skill_not_in_data" not in codes(validate_post("Acme needs JavaScript", [job]))
    assert "skill_not_in_data" in codes(validate_post("Acme needs Java", [job]))


def test_shape_warnings():
    assert "company_not_mentioned" in codes(validate_post("We are hiring", [data()]))
    assert "too_long" in codes(validate_post("Acme " + "x" * 3000, [data()]))
    assert "many_hashtags" in codes(validate_post("Acme #a #b #c #d #e #f", [data()]))
    assert "many_emojis" in codes(validate_post("Acme 🎉🎉🎉🎉", [data()]))


# ---------- styles and CTA ----------


def test_there_are_eight_styles_and_one_is_roundup():
    assert len(STYLES) == 8 and "roundup" in STYLES and "roundup" not in PER_JOB_STYLES


def test_pick_style_prefers_unused_styles():
    rng = random.Random(1)
    used = PER_JOB_STYLES[:-1]
    assert pick_style(used, rng) == PER_JOB_STYLES[-1]


def test_apply_cta_only_when_there_is_a_way_to_apply():
    rng = random.Random(3)
    for _ in range(20):
        kind, _text = pick_cta(STYLES["short_direct"], can_apply=False, recent_types=[], rng=rng)
        assert kind != "apply"


def test_cta_avoids_recent_type_when_possible():
    rng = random.Random(5)
    for _ in range(20):
        kind, _ = pick_cta(STYLES["professional"], can_apply=True, recent_types=["apply"], rng=rng)
        assert kind == "share"
    assert all(CTAS[k] for k in CTAS)


def test_every_style_builds_a_post():
    for key in PER_JOB_STYLES:
        built = build_post(data(), FakeProvider("Hello team"), key, rng=random.Random(1))
        assert built.style == key and built.content.startswith("Hello team")
        assert "https://acme.example/jobs/1" in built.content


def test_prompt_contains_style_and_avoid_list_but_no_missing_facts():
    provider = FakeProvider()
    build_post(data(), provider, "referral", avoid_openings=["Big news!"])
    prompt = provider.prompts[0]
    assert "refer" in prompt.lower() and "Big news!" in prompt and "Salary" not in prompt


def test_ai_invented_content_is_removed_before_checking():
    provider = FakeProvider("Great role! Mail hr@evil.com or visit https://evil.example #spam")
    built = build_post(data(), provider)
    assert "evil" not in built.content and "#spam" not in built.content
    assert not has_errors(built.warnings)


def test_roundup_list_is_written_by_code():
    jobs = [data(), data(company="Beta", title="Java Developer", application_link="https://beta.example/2")]
    built = build_roundup(jobs, FakeProvider("Fresh openings this week!"))
    assert "• React Developer at Acme (Pune, India)" in built.content
    assert "https://beta.example/2" in built.content
    assert not has_errors(built.warnings)


def test_whatsapp_format():
    assert to_whatsapp("Hiring now\n\nApply") == "*Hiring now*\n\nApply"
    assert for_platform("x", "linkedin") == "x" and for_platform("Hi\nthere", "whatsapp").startswith("*Hi*")


# ---------- saved posts ----------


@pytest.fixture
def session():
    engine = make_engine("sqlite://")
    init_db(engine)
    with get_session(engine) as s:
        yield s


def make_job(session, **kw):
    source = repo.get_or_create_source(session, "Manual", "manual")
    return repo.add_job(session, data(**kw), source)


def test_generate_saves_a_pending_post_and_marks_job_reviewed(session):
    job = make_job(session)
    post = posts.generate_for_job(session, job, FakeProvider(), rng=random.Random(1))
    assert post.status == "pending_approval" and post.approval_status == "pending"
    assert post.model_name == "fake-model" and post.job_ids == [job.id]
    assert job.status == "reviewed"


def test_second_post_for_same_job_is_blocked(session):
    job = make_job(session)
    posts.generate_for_job(session, job, FakeProvider())
    with pytest.raises(posts.PostExistsError):
        posts.generate_for_job(session, job, FakeProvider())


def test_rejected_post_allows_a_new_one(session):
    job = make_job(session)
    first = posts.generate_for_job(session, job, FakeProvider())
    posts.reject_post(session, first.id)
    assert posts.generate_for_job(session, job, FakeProvider()).id != first.id


def test_closed_jobs_cannot_get_posts(session):
    job = make_job(session)
    repo.set_status(session, job.id, "expired")
    with pytest.raises(posts.PostError):
        posts.generate_for_job(session, job, FakeProvider())


def test_unknown_style_rejected(session):
    job = make_job(session)
    with pytest.raises(posts.PostError):
        posts.generate_for_job(session, job, FakeProvider(), style="roundup")


def test_regenerate_changes_text_and_resets_approval(session):
    job = make_job(session)
    post = posts.generate_for_job(session, job, FakeProvider("First version"), style="professional")
    posts.approve_post(session, post.id)
    again = posts.regenerate_post(session, post.id, FakeProvider("Second version"), style="referral")
    assert again.content.startswith("Second version") and again.style == "referral"
    assert again.status == "pending_approval" and again.approved_at is None


def test_edit_marks_edited_rechecks_and_resets_approval(session):
    job = make_job(session)
    post = posts.generate_for_job(session, job, FakeProvider())
    posts.approve_post(session, post.id)
    edited = posts.edit_post(session, post.id, "Acme pays ₹99 LPA. https://acme.example/jobs/1")
    assert edited.edited and edited.status == "pending_approval"
    assert "salary_not_in_data" in codes(edited.warnings)
    assert edited.ai_content != edited.content


def test_empty_edit_rejected(session):
    post = posts.generate_for_job(session, make_job(session), FakeProvider())
    with pytest.raises(posts.PostError):
        posts.edit_post(session, post.id, "   ")


def test_approval_blocked_by_errors_unless_override(session):
    post = posts.generate_for_job(session, make_job(session), FakeProvider())
    posts.edit_post(session, post.id, "Acme pays ₹99 LPA")
    with pytest.raises(posts.ApprovalBlocked):
        posts.approve_post(session, post.id)
    approved = posts.approve_post(session, post.id, override=True)
    assert approved.status == "approved" and approved.approved_at is not None


def test_scheduled_post_is_locked(session):
    post = posts.generate_for_job(session, make_job(session), FakeProvider())
    post.status = "scheduled"
    for action in (
        lambda: posts.edit_post(session, post.id, "new"),
        lambda: posts.regenerate_post(session, post.id, FakeProvider()),
        lambda: posts.reject_post(session, post.id),
        lambda: posts.approve_post(session, post.id),
    ):
        with pytest.raises(posts.PostLockedError):
            action()


def test_missing_post(session):
    with pytest.raises(LookupError):
        posts.approve_post(session, 999)


def test_roundup_saved_and_validated(session):
    jobs = [make_job(session), make_job(session, title="Java Developer", application_link="https://acme.example/2")]
    post = posts.generate_roundup(session, jobs, FakeProvider("New openings!"))
    assert post.job_id is None and post.job_ids == [j.id for j in jobs] and post.style == "roundup"
    edited = posts.edit_post(session, post.id, post.content + "\nhttps://evil.example")
    assert "unknown_link" in codes(edited.warnings)


def test_roundup_needs_two_to_eight_open_jobs(session):
    job = make_job(session)
    with pytest.raises(posts.PostError):
        posts.generate_roundup(session, [job], FakeProvider())
    closed = make_job(session, title="Old role")
    repo.set_status(session, closed.id, "expired")
    with pytest.raises(posts.PostError):
        posts.generate_roundup(session, [job, closed], FakeProvider())


def test_posts_vary_across_jobs(session):
    styles_seen = set()
    for i in range(len(PER_JOB_STYLES)):
        job = make_job(session, title=f"Role {i}", application_link=f"https://acme.example/{i}")
        styles_seen.add(posts.generate_for_job(session, job, FakeProvider(f"Opening {i}")).style)
    assert styles_seen == set(PER_JOB_STYLES)


def test_list_posts_filters(session):
    a = posts.generate_for_job(session, make_job(session), FakeProvider())
    posts.approve_post(session, a.id)
    assert len(posts.list_posts(session, status="approved")) == 1
    assert posts.list_posts(session, status="published") == []


def test_unsupported_company_praise_is_flagged():
    found = codes(validate_post("Acme is a dynamic team with cutting-edge tech", [data()]))
    assert "unsupported_claim" in found


def test_excel_as_a_verb_is_not_a_technology():
    assert "skill_not_in_data" not in codes(validate_post("Acme needs you to excel in React", [data()]))
    assert "skill_not_in_data" in codes(validate_post("Acme needs Microsoft Excel", [data()]))
