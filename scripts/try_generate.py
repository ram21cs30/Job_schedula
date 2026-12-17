"""Live test: ask the real Ollama model to write posts in several styles.

Run:  python scripts/try_generate.py [style ...]
Nothing is saved.
"""

import sys

sys.stdout.reconfigure(encoding="utf-8")  # the Windows console cannot print emoji otherwise
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.models.job import JobData
from app.services.ai_content.base import AIProviderError
from app.services.ai_content.factory import get_provider
from app.services.ai_content.generator import build_post

job = JobData(
    company="Acme Tech",
    title="React Developer",
    location="Pune, India",
    work_mode="hybrid",
    experience="2 to 4 years",
    skills=["React", "TypeScript", "REST APIs"],
    application_link="https://example.com/careers/react-developer",
    # salary and recruiter email are NOT given, so they must not appear.
)

provider = get_provider()
for style in sys.argv[1:] or ["professional", "skill_focused", "referral"]:
    start = time.time()
    try:
        built = build_post(job, provider, style)
    except AIProviderError as exc:
        print(f"AI error: {exc}")
        sys.exit(1)
    print("=" * 60)
    print(f"STYLE: {style}   ({time.time() - start:.0f} sec)")
    print("-" * 60)
    print(built.content)
    print("-" * 60)
    print("Fact check:", [f"{w['level']}:{w['code']}" for w in built.warnings] or "clean")
