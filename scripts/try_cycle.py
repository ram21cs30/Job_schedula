"""Live test of one full cycle: real career board + real local AI. Uses a TEMPORARY memory database.

Run:  python scripts/try_cycle.py [greenhouse-board-name]
Nothing is saved to data/app.db and nothing is published.
"""

import sys

sys.stdout.reconfigure(encoding="utf-8")  # the Windows console cannot print emoji otherwise
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.database.models import GeneratedPost
from app.database.session import get_session, init_db, make_engine
from app.database.settings_store import save_settings
from app.services.ai_content.settings import provider_from_settings
from app.services.automation import workflow
from app.services.automation.settings import AUTOMATION_KEY, AutomationSettings
from app.services.job_discovery.config import DISCOVERY_KEY, DiscoveryConfig

board = sys.argv[1] if len(sys.argv) > 1 else "databricks"
engine = make_engine("sqlite://")
init_db(engine)
with get_session(engine) as s:
    save_settings(s, DISCOVERY_KEY, DiscoveryConfig(
        greenhouse_boards=[board], keywords="software engineer", locations="India", verify_links=False, max_jobs_per_run=5))
    save_settings(s, AUTOMATION_KEY, AutomationSettings(auto_generate=True, drafts_per_run=1, make_images=False))

start = time.time()
result = workflow.run_cycle(engine, provider_from_settings(engine))
print(result)
print(f"Cycle took {time.time() - start:.0f} seconds")
with get_session(engine) as s:
    for post in s.query(GeneratedPost):
        print("=" * 60)
        print(f"style={post.style} status={post.status}")
        print(post.content)
        print("Fact check:", [f"{w['level']}:{w['code']}" for w in post.warnings] or "clean")
