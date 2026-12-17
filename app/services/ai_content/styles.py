"""Post styles and calls to action (CTAs).

The AI writes the hook and the body. CTAs, apply details and hashtags are added by code,
so a style can never make the AI invent a link, an email or a promise.
"""

import random
from dataclasses import dataclass


@dataclass(frozen=True)
class Style:
    key: str
    label: str
    instruction: str
    max_words: int
    max_emojis: int
    cta_types: tuple[str, ...]  # preferred CTA kinds, see CTAS
    per_job: bool = True


STYLES: dict[str, Style] = {
    s.key: s
    for s in [
        Style(
            "professional", "Professional recruitment",
            "Formal and clear. One hook line, then 3 or 4 short lines with the key details.",
            110, 2, ("apply", "share"),
        ),
        Style(
            "short_direct", "Short and direct",
            "Very short. One hook line, then one line with role, company and location.",
            55, 1, ("apply",),
        ),
        Style(
            "job_seeker", "Engaging, job-seeker style",
            "Speak to the reader as 'you', for example 'Looking for your next role?'. Friendly, "
            "then the key details in 2 or 3 short lines.",
            100, 2, ("apply", "question"),
        ),
        Style(
            "skill_focused", "Skill-focused",
            "Start with the role, then list the required skills as short lines starting with "
            "'•'. Use only the skills given.",
            90, 1, ("question", "apply"),
        ),
        Style(
            "career_opportunity", "Career opportunity",
            "Present the role as a career opportunity, but describe only the role itself and the "
            "facts given. Do not promise growth, learning, benefits or culture.",
            100, 2, ("apply", "question"),
        ),
        Style(
            "referral", "Referral-oriented",
            "Ask readers to think of someone suitable and refer them. Mention the role and the "
            "main requirement.",
            80, 2, ("tag", "share"),
        ),
        Style(
            "company_hiring", "Company-specific hiring",
            "Write as '<company> is hiring'. The only fact about the company is its name. "
            "Then give the role details.",
            90, 2, ("apply", "share"),
        ),
        Style(
            "roundup", "Multi-job roundup",
            "Write only a short intro (maximum 30 words) for a post that shares several openings.",
            30, 2, ("share", "question"), per_job=False,
        ),
    ]
}  # fmt: skip

PER_JOB_STYLES = [key for key, style in STYLES.items() if style.per_job]

CTAS: dict[str, list[str]] = {
    "apply": [
        "Interested? Apply using the details below.",
        "Think this fits you? Send in your application.",
        "Ready for the next step? Apply below.",
    ],
    "share": [
        "Know someone who would be great for this? Share this post with them.",
        "Help us reach the right people by sharing this with your network.",
    ],
    "tag": [
        "Know the right person for this role? Tag them in the comments.",
        "Someone in your network may be a great fit. Tag them below.",
    ],
    "question": [
        "What do you look for in your next role? Tell us in the comments.",
        "Which part of this role interests you most? Share in the comments.",
    ],
}


def pick_style(
    recent_styles: list[str],
    rng: random.Random | None = None,
    allowed: list[str] | None = None,
) -> str:
    """Prefer styles that were used least recently, so posts do not all look the same."""
    rng = rng or random
    pool = [k for k in PER_JOB_STYLES if allowed is None or k in allowed] or PER_JOB_STYLES
    counts = {key: recent_styles.count(key) for key in pool}
    fewest = min(counts.values())
    return rng.choice([key for key, n in counts.items() if n == fewest])


def pick_cta(
    style: Style,
    *,
    can_apply: bool,
    recent_types: list[str],
    rng: random.Random | None = None,
) -> tuple[str, str]:
    """Return (cta_type, text). Apply CTAs are used only when there is a way to apply."""
    rng = rng or random
    types = [t for t in style.cta_types if can_apply or t != "apply"] or ["share"]
    fresh = [t for t in types if t not in recent_types]
    cta_type = rng.choice(fresh or types)
    return cta_type, rng.choice(CTAS[cta_type])
