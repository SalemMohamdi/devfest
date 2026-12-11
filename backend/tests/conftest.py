"""Tests run on a throwaway COPY of backend/app.db, so tests that write (forecast runs, events, audit rows)
never change the demo database and test_seed's counts stay exact.
This runs before any test module imports the app, so DATABASE_URL is set in time.
"""
import os
import sqlite3
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
_src = ROOT / "backend" / "app.db"

if _src.exists() and "DATABASE_URL" not in os.environ:
    _tmp = Path(tempfile.mkdtemp(prefix="devfest_test_")) / "test.db"
    with sqlite3.connect(_src) as src, sqlite3.connect(_tmp) as dst:
        src.backup(dst)  # consistent copy, WAL included
    os.environ["DATABASE_URL"] = f"sqlite:///{_tmp.as_posix()}"


def pytest_collection_modifyitems(items):
    """Run test_seed.py first: it checks the exact seeded counts, before other tests add users/events/rows."""
    items.sort(key=lambda item: 0 if item.fspath.basename == "test_seed.py" else 1)
