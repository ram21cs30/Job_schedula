"""Live test of job discovery. Reads real career boards, saves into a TEMPORARY memory database.

Run:  python scripts/try_discovery.py greenhouse:stripe lever:spotify
Your real data/app.db is not touched.
"""

import sys

sys.stdout.reconfigure(encoding="utf-8")  # the Windows console cannot print emoji otherwise
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.database import repository as repo
from app.database.session import get_session, init_db, make_engine
from app.services.job_discovery.config import DiscoveryConfig
from app.services.job_processing.pipeline import run_discovery

args = sys.argv[1:] or ["greenhouse:stripe"]
cfg = DiscoveryConfig(
    greenhouse_boards=[a.split(":", 1)[1] for a in args if a.startswith("greenhouse:")],
    lever_companies=[a.split(":", 1)[1] for a in args if a.startswith("lever:")],
    locations=["India"],
    verify_links=False,
    max_jobs_per_run=20,
)

engine = make_engine("sqlite://")
init_db(engine)
for run in run_discovery(engine, cfg, force=True):
    print(run)

with get_session(engine) as session:
    jobs = repo.list_jobs(session, limit=5)
    print(f"\nSaved {len(repo.list_jobs(session, limit=500))} jobs. First {len(jobs)}:")
    for job in jobs:
        print(f"- {job.title} | {job.company} | {job.location} | {job.application_link}")
