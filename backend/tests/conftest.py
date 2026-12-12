"""Tests run on a throwaway database, never on the demo backend/app.db.

The throwaway database is freshly seeded from data/raw/*.csv (about 7 s), so the tests don't depend on what
was clicked in the demo (an event approved, a rule changed...): the seeded state is always the same.
If the raw CSVs are missing, it falls back to a copy of backend/app.db (as before).
This runs before any test module imports the app, so DATABASE_URL is set in time.
"""
import os
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
_demo_db = ROOT / "backend" / "app.db"
_raw = ROOT / "data" / "raw" / "transactions_hourly_train.csv"


def _fresh_seed(url: str) -> bool:
    """Run the normal seed script into the throwaway database. True if it worked."""
    env = {**os.environ, "DATABASE_URL": url, "PYTHONIOENCODING": "utf-8"}
    done = subprocess.run([sys.executable, "-m", "backend.scripts.seed"], cwd=ROOT, env=env,
                          capture_output=True, text=True, encoding="utf-8")
    return done.returncode == 0


if "DATABASE_URL" not in os.environ:
    _tmp = Path(tempfile.mkdtemp(prefix="devfest_test_")) / "test.db"
    _url = f"sqlite:///{_tmp.as_posix()}"
    if _raw.exists() and _fresh_seed(_url):
        os.environ["DATABASE_URL"] = _url
    elif _demo_db.exists():
        with sqlite3.connect(_demo_db) as src, sqlite3.connect(_tmp) as dst:
            src.backup(dst)  # consistent copy, WAL included
        os.environ["DATABASE_URL"] = _url


def pytest_collection_modifyitems(items):
    """Run test_seed.py first: it checks the exact seeded counts, before other tests add users/events/rows."""
    items.sort(key=lambda item: 0 if item.fspath.basename == "test_seed.py" else 1)
