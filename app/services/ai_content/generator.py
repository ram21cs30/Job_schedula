"""Build a LinkedIn recruitment post from job data.

Safety design:
- The AI writes only the hook and the body text.
- The call to action, apply link, email and hashtags are added by code from real job data.
- Any link, email or hashtag the AI writes by itself is removed.
- The finished post is fact-checked against the job data (see validator.py).
"""

import logging
import random
import re
from dataclasses import dataclass, field

from app.models.job import JobData
from app.services.ai_content import styles as style_module
from app.services.ai_content.base import AIProvider
from app.services.ai_content.validator import validate_post

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = (
    "You write LinkedIn hiring posts for a company page. "
    "Use ONLY the facts you are given. Never invent company details, salary, "
    "benefits, qualifications, deadlines, links or email addresses. "
    "If a fact is not given, do not mention it. "
    "Do not write hashtags, links, email addresses or a call to action. "
    "Write in clear, simple, professional English."
)

URL_PATTERN = re.compile(r"https?://\S+|www\.\S+", re.IGNORECASE)
EMAIL_PATTERN = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")


@dataclass
class BuiltPost:
    content: str  # the final text
    ai_text: str  # only what the AI wrote, cleaned
    style: str
    cta_type: str | None
    warnings: list[dict] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)


def build_facts(job: JobData) -> str:
    """List only the facts that were supplied."""
    lines = [f"Company: {job.company}", f"Job title: {job.title}"]
    if job.location:
        lines.append(f"Location: {job.location}")
    if job.work_mode:
        lines.append(f"Work mode: {job.work_mode}")
    if job.experience:
        lines.append(f"Experience: {job.experience}")
    if job.salary:
        lines.append(f"Salary: {job.salary}")
    if job.skills:
        lines.append("Skills: " + ", ".join(job.skills))
    if job.description:
        lines.append(f"Description: {job.description[:1500]}")
    if job.expiration_date:
        lines.append(f"Apply before: {job.expiration_date}")
    return "\n".join(lines)


def build_prompt(
    job: JobData, style_key: str = "professional", avoid_openings: list[str] | None = None
) -> str:
    style = style_module.STYLES[style_key]
    avoid = ""
    if avoid_openings:
        listed = "\n".join(f"- {line}" for line in avoid_openings if line)
        avoid = f"\nDo NOT start the same way as these recent posts:\n{listed}\n"
    return (
        "Write a LinkedIn post announcing this job opening.\n\n"
        f"FACTS:\n{build_facts(job)}\n\n"
        f"STYLE: {style.instruction}\n"
        "RULES:\n"
        "- Start with one short attention-grabbing line.\n"
        f"- Maximum {style.max_words} words. Plain text, short lines, at most {style.max_emojis} emoji.\n"
        "- Use only the facts above. If something is not listed, leave it out.\n"
        "- Do NOT include hashtags, links, email addresses or a call to action."
        f"{avoid}"
    )


def clean_body(text: str) -> str:
    """Remove anything the AI should not have written."""
    text = text.strip().strip('"').strip()
    text = re.sub(r"^```\w*\n?|```$", "", text).strip()
    text = URL_PATTERN.sub("", text)
    text = EMAIL_PATTERN.sub("", text)
    text = re.sub(r"#\w+", "", text)  # hashtags are added by code
    lines = [ln.rstrip() for ln in text.splitlines()]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def _tag(text: str) -> str:
    """'react js' -> '#ReactJs', 'Node.js' -> '#Nodejs', '' -> ''."""
    words = text.title() if text.islower() else text
    cleaned = re.sub(r"[^A-Za-z0-9]", "", words)
    return f"#{cleaned}" if cleaned else ""


def build_hashtags(job: JobData, limit: int = 5) -> list[str]:
    candidates = ["Hiring", job.title]
    if job.location:
        candidates.append(job.location.split(",")[0].split(";")[0])
    if job.work_mode and job.work_mode.lower() == "remote":
        candidates.append("RemoteJobs")
    candidates.extend(job.skills[:3])

    tags: list[str] = []
    for item in candidates:
        tag = _tag(item)
        if tag and len(tag) <= 40 and tag.lower() not in {t.lower() for t in tags}:
            tags.append(tag)
    return tags[:limit]


def build_apply_block(job: JobData) -> str:
    lines = []
    if job.application_link:
        lines.append(f"Apply here: {job.application_link}")
    if job.application_email:
        lines.append(f"Send your CV to: {job.application_email}")
    if job.recruiter_email and job.recruiter_email != job.application_email:
        lines.append(f"Contact: {job.recruiter_email}")
    return "\n".join(lines)


def can_apply(job: JobData) -> bool:
    return bool(job.application_link or job.application_email or job.recruiter_email)


def build_post(
    job: JobData,
    provider: AIProvider,
    style_key: str = "professional",
    *,
    avoid_openings: list[str] | None = None,
    recent_cta_types: list[str] | None = None,
    rng: random.Random | None = None,
) -> BuiltPost:
    """Write one post for one job and fact-check it."""
    style = style_module.STYLES[style_key]
    logger.info("Generating '%s' post for '%s' at '%s'", style_key, job.title, job.company)
    body = clean_body(
        provider.generate(build_prompt(job, style_key, avoid_openings), system=SYSTEM_PROMPT)
    )

    cta_type, cta_text = style_module.pick_cta(
        style, can_apply=can_apply(job), recent_types=recent_cta_types or [], rng=rng
    )
    parts = [body, cta_text]
    apply_block = build_apply_block(job)
    if apply_block:
        parts.append(apply_block)
    hashtags = " ".join(build_hashtags(job))
    if hashtags:
        parts.append(hashtags)
    content = "\n\n".join(parts)

    return BuiltPost(
        content=content,
        ai_text=body,
        style=style_key,
        cta_type=cta_type,
        warnings=validate_post(content, [job]),
        missing=job.missing_fields(),
    )


def generate_post(job: JobData, provider: AIProvider, style_key: str = "professional") -> str:
    """Return only the final post text."""
    return build_post(job, provider, style_key).content


# ---------- roundup (several jobs in one post) ----------


def build_roundup(
    jobs: list[JobData],
    provider: AIProvider,
    *,
    recent_cta_types: list[str] | None = None,
    rng: random.Random | None = None,
) -> BuiltPost:
    """The AI writes a short intro. The job list is written by code, so it is always exact."""
    style = style_module.STYLES["roundup"]
    roles = "\n".join(f"- {j.title}" for j in jobs)
    prompt = (
        f"Write a short LinkedIn intro for a post sharing {len(jobs)} job openings.\n"
        f"The roles are:\n{roles}\n\n"
        f"STYLE: {style.instruction}\n"
        f"RULES: Maximum {style.max_words} words, at most {style.max_emojis} emoji. "
        "Do not list the jobs, do not add hashtags, links, emails or a call to action."
    )
    intro = clean_body(provider.generate(prompt, system=SYSTEM_PROMPT))

    lines = []
    for job in jobs:
        where = f" ({job.location})" if job.location else ""
        link = f"\n  {job.application_link}" if job.application_link else ""
        lines.append(f"• {job.title} at {job.company}{where}{link}")

    cta_type, cta_text = style_module.pick_cta(
        style, can_apply=False, recent_types=recent_cta_types or [], rng=rng
    )
    content = "\n\n".join([intro, "\n".join(lines), cta_text, "#Hiring #JobOpenings #Careers"])
    return BuiltPost(
        content=content,
        ai_text=intro,
        style="roundup",
        cta_type=cta_type,
        warnings=validate_post(content, jobs, roundup=True),
        missing=[],
    )
