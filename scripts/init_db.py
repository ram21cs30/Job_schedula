"""Create the real database file and tables. Safe to run many times, never deletes data.

Run from the project folder:  python scripts/init_db.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import inspect

from app.config import get_settings
from app.database.session import get_engine, init_db

init_db()
tables = inspect(get_engine()).get_table_names()
print("Database:", get_settings().database_url)
print("Tables:", ", ".join(sorted(tables)))
