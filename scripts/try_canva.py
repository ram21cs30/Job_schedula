"""Live test: exercise every Canva route against your real, saved login and print which one
ran (or why each was skipped), so you don't need to create a real job/post to check it.

Run:  python scripts/try_canva.py
Uses the real database (the same login you saved from Settings > Canva). Writes one test
file to data/media/try_canva.png and does NOT touch any job or post.
"""

import logging
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")  # the Windows console cannot print emoji otherwise
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.database.session import get_engine, get_session, init_db
from app.models.job import JobData
from app.services.canva import credentials
from app.services.canva.generator import generate_post_media
from app.utils.logger import setup_logging

setup_logging()
logging.getLogger("app.services.canva").setLevel(logging.DEBUG)  # show exactly why a route is skipped

job = JobData(
    company="Acme Tech",
    title="React Developer",
    location="Pune, India",
    work_mode="hybrid",
    experience="2 to 4 years",
    skills=["React", "TypeScript", "REST APIs"],
)

engine = get_engine()
init_db(engine)

with get_session(engine) as s:
    status = credentials.connection_status(s)
    print("=" * 60)
    print("Canva login status")
    print(f"  connected:           {status.connected}")
    print(f"  brand_templates:     {[t.template_id for t in status.brand_templates]}")
    print(f"  scope:               {status.scope}")
    print("=" * 60)

    result = generate_post_media(s, [job], brand="Acme Tech", dest=Path("data/media/try_canva.png"))

print("=" * 60)
if result is None:
    print("No Canva route produced a file. Read the log lines above:")
    print(" - DEBUG lines starting 'Canva route ... skipped' are expected and tell you what to set up.")
    print(" - WARNING lines mean something was configured but the call failed (read the message).")
    print("Either way, real posts still get the local card -- nothing is broken for publishing.")
else:
    path, alt = result
    print(f"Success: {path}")
    print(f"Alt text: {alt}")
    print("Open the file above to see the result.")
