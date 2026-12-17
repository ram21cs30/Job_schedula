"""Fact check a post against the job data.

This is a safety net, not a guarantee. It catches the common ways a small AI model makes
things up: new links, new emails, salary, years of experience, benefits, deadlines, work
mode, seniority and technologies that are not in the job.
Level 'error' blocks approval (unless you override). Level 'warning' is shown to you.
"""

import re

from app.models.job import JobData
from app.services.job_processing.normalize import normalize_url

URL_RE = re.compile(r"https?://[^\s)>\]]+|www\.[^\s)>\]]+", re.IGNORECASE)
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
MONEY_RE = re.compile(
    r"(?:₹|rs\.?|inr|usd|\$|€|£)\s?\d[\d,.]*\s?(?:k|lpa|lakhs?|cr|crores?|million|m)?\b"
    r"|\b\d[\d,.]*\s?(?:lpa|lakhs?|ctc|crores?)\b",
    re.IGNORECASE,
)
YEARS_RE = re.compile(r"(\d+)\s*(?:\+|-|–|to)?\s*(\d+)?\s*\+?\s*(?:years?|yrs?)\b", re.IGNORECASE)
DEADLINE_RE = re.compile(
    r"\b(deadline|apply by|last date|closing date|apply before|applications close)\b", re.IGNORECASE
)
HASHTAG_RE = re.compile(r"#\w+")
EMOJI_RE = re.compile("[\U0001f300-\U0001faff☀-➿]")

BENEFITS = [
    "health insurance", "medical insurance", "bonus", "stock options", "esop", "paid leave",
    "free food", "free lunch", "relocation", "work-life balance", "work life balance",
    "flexible hours", "flexible working", "learning budget", "unlimited pto", "equity",
    "competitive salary", "great culture", "fast-growing", "fast growing",
]  # fmt: skip
LEVELS = ["senior", "junior", "lead", "principal", "fresher", "entry-level", "entry level", "intern", "manager"]
WORK_MODES = ["remote", "hybrid", "onsite", "on-site", "work from home", "wfh", "work from office"]
TECH_TERMS = [
    "python", "java", "javascript", "typescript", "react", "angular", "vue", "node.js", "nodejs",
    "django", "flask", "fastapi", "spring", "aws", "azure", "gcp", "docker", "kubernetes",
    "sql", "mysql", "postgresql", "mongodb", "redis", "kafka", "terraform", "ansible", "jenkins",
    "git", "linux", "golang", "rust", "c++", "c#", ".net", "php", "laravel", "swift", "kotlin",
    "android", "ios", "flutter", "tableau", "power bi", "microsoft excel", "ms excel", "snowflake", "spark", "hadoop",
    "tensorflow", "pytorch", "llm", "devops", "selenium", "cypress", "graphql", "next.js",
]  # fmt: skip

# Praise about the company or team that no job data can support.
CLAIMS = [
    "dynamic team", "cutting-edge", "cutting edge", "led by experts", "industry-leading",
    "industry leading", "world-class", "world class", "fast-paced", "innovative team",
    "leading company", "top company", "rockstar", "ninja", "best-in-class", "market leader",
    "award-winning", "exciting journey",
]  # fmt: skip

# Longest post each platform accepts, and how many hashtags are allowed at most.
PLATFORM_LIMITS = {"linkedin": 3000, "instagram": 2200, "facebook": 63206, "telegram": 4096, "whatsapp": 4096}
MAX_LINKEDIN_CHARS = PLATFORM_LIMITS["linkedin"]
INSTAGRAM_MAX_HASHTAGS = 30


def _warn(level: str, code: str, message: str) -> dict:
    return {"level": level, "code": code, "message": message}


def _term_pattern(term: str) -> re.Pattern:
    return re.compile(r"(?<![\w.+#])" + re.escape(term) + r"(?![\w+#])", re.IGNORECASE)


def _job_text(jobs: list[JobData]) -> str:
    parts = []
    for job in jobs:
        parts += [
            job.company, job.title, job.location, job.work_mode, job.experience,
            job.salary, " ".join(job.skills), job.description,
        ]  # fmt: skip
    return " ".join(p for p in parts if p).lower()


def _digits(text: str) -> set[str]:
    return set(re.findall(r"\d+", text))


def validate_post(content: str, jobs: list[JobData], *, roundup: bool = False, platform: str = "linkedin") -> list[dict]:
    warnings: list[dict] = []
    facts = _job_text(jobs)
    lowered = content.lower()

    # --- links and emails (errors) ---
    allowed_urls = {
        normalize_url(u) for j in jobs for u in (j.application_link, j.company_website) if u
    }
    for found in URL_RE.findall(content):
        url = found.rstrip(".,;:!?")
        candidate = normalize_url(url if url.startswith("http") else "https://" + url)
        if candidate not in allowed_urls:
            warnings.append(_warn("error", "unknown_link", f"Link is not in the job data: {url}"))

    allowed_emails = {
        e.lower() for j in jobs for e in (j.recruiter_email, j.application_email) if e
    }
    for email in EMAIL_RE.findall(content):
        if email.lower().rstrip(".") not in allowed_emails:
            warnings.append(_warn("error", "unknown_email", f"Email is not in the job data: {email}"))

    # --- salary (error) ---
    salary_digits = _digits(" ".join(j.salary or "" for j in jobs) + " " + facts)
    for match in MONEY_RE.findall(content):
        if not _digits(match) <= salary_digits:
            warnings.append(_warn("error", "salary_not_in_data", f"Pay figure is not in the job data: {match.strip()}"))

    # --- years of experience (warning) ---
    fact_digits = _digits(facts)
    for first, second in YEARS_RE.findall(content):
        wanted = {first} | ({second} if second else set())
        if not wanted <= fact_digits:
            warnings.append(_warn("warning", "experience_mismatch", f"Years of experience ({'-'.join(sorted(wanted))}) not found in the job data."))

    # --- invented benefits, deadlines, level, work mode, technologies (warnings) ---
    for word in BENEFITS:
        if word in lowered and word not in facts:
            warnings.append(_warn("warning", "benefit_not_in_data", f"Mentions '{word}', which is not in the job data."))

    for phrase in CLAIMS:
        if phrase in lowered and phrase not in facts:
            warnings.append(_warn("warning", "unsupported_claim", f"'{phrase}' is a claim about the company that the job data does not support."))

    if DEADLINE_RE.search(content) and not any(j.expiration_date for j in jobs) and "deadline" not in facts:
        warnings.append(_warn("warning", "deadline_not_in_data", "Mentions a deadline, but the job has no expiry date."))

    for word in LEVELS:
        if _term_pattern(word).search(content) and not _term_pattern(word).search(facts):
            warnings.append(_warn("warning", "level_not_in_data", f"Mentions '{word}', which is not in the job data."))

    for word in WORK_MODES:
        if _term_pattern(word).search(content) and not _term_pattern(word).search(facts):
            warnings.append(_warn("warning", "work_mode_not_in_data", f"Mentions '{word}', which is not in the job data."))

    for term in TECH_TERMS:
        if _term_pattern(term).search(content) and not _term_pattern(term).search(facts):
            warnings.append(_warn("warning", "skill_not_in_data", f"Mentions '{term}', which is not in the job data."))

    # --- shape of the post ---
    if not roundup and not any(j.company.lower() in lowered for j in jobs):
        warnings.append(_warn("warning", "company_not_mentioned", "The company name is not in the post."))
    limit = PLATFORM_LIMITS.get(platform, MAX_LINKEDIN_CHARS)
    if len(content) > limit:
        warnings.append(_warn("error", "too_long", f"Post is {len(content)} characters. {platform.title()} allows {limit}."))
    hashtags = len(HASHTAG_RE.findall(content))
    if platform == "instagram" and hashtags > INSTAGRAM_MAX_HASHTAGS:
        warnings.append(_warn("error", "too_many_hashtags", f"Instagram allows at most {INSTAGRAM_MAX_HASHTAGS} hashtags."))
    elif hashtags > 5:
        warnings.append(_warn("warning", "many_hashtags", "More than 5 hashtags can look spammy."))
    if len(EMOJI_RE.findall(content)) > 3:
        warnings.append(_warn("warning", "many_emojis", "More than 3 emojis can look spammy."))

    # keep each message once
    unique, seen = [], set()
    for item in warnings:
        key = (item["code"], item["message"])
        if key not in seen:
            seen.add(key)
            unique.append(item)
    return unique


def has_errors(warnings: list[dict]) -> bool:
    return any(w["level"] == "error" for w in warnings)
