"""List the Brand Templates your logged-in Canva account can see, with their real ids --
so you copy the id Canva's own API reports, instead of guessing one from a canva.com URL.

Run:  python scripts/list_canva_templates.py
Needs: already logged in to Canva from Settings (Streamlit or React).
"""

import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.database.session import get_engine, get_session, init_db
from app.services.canva import credentials
from app.services.canva.client import CanvaAPIError, CanvaClient
from app.services.canva.credentials import NeedsReauthorization

engine = get_engine()
init_db(engine)

with get_session(engine) as s:
    try:
        token = credentials.get_access_token(s)
    except NeedsReauthorization as exc:
        print(f"Not logged in to Canva: {exc}")
        print("Log in first from Settings > Canva, then run this again.")
        sys.exit(1)

try:
    templates = CanvaClient(token).list_brand_templates()
except CanvaAPIError as exc:
    print(f"Canva refused the request: {exc}")
    print("If this mentions 'permission_denied' or a plan, your Canva plan does not have Brand Template access.")
    sys.exit(1)

if not templates:
    print("No Brand Templates found. Create one in Canva first (see the Settings > Canva tab for the field names it needs).")
else:
    print(f"{len(templates)} Brand Template(s):")
    for t in templates:
        print("=" * 60)
        print(f"id:    {t['id']}")
        print(f"title: {t['title']}")
        print(f"view:  {t.get('view_url', '')}")
    print("=" * 60)
    print("Copy the 'id' value (not the URL) into Settings > Canva > Brand Template id.")
