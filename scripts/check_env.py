"""Quick check that this laptop is ready. Run: python scripts/check_env.py"""
import importlib
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ok = True


def report(good, msg):
    global ok
    ok &= good
    print(("  OK   " if good else "  FAIL ") + msg)


report(sys.version_info[:2] == (3, 11), f"Python {sys.version.split()[0]} (expected 3.11)")
report(sys.prefix != sys.base_prefix, f"running inside a virtual env ({sys.prefix})")
for mod in ["fastapi", "uvicorn", "sqlalchemy", "pydantic", "jwt", "bcrypt", "pandas", "pyarrow", "lightgbm", "catboost", "pytest", "httpx"]:
    try:
        m = importlib.import_module(mod)
        report(True, f"{mod} {getattr(m, '__version__', '')}")
    except Exception as e:  # noqa: BLE001
        report(False, f"{mod} not importable: {e}")

node = shutil.which("node")
if node:
    v = subprocess.run([node, "--version"], capture_output=True, text=True).stdout.strip()
    report(int(v.lstrip("v").split(".")[0]) >= 18, f"node {v} (need 18+)")
else:
    report(False, "node not found (needed for the frontend)")

report((ROOT / ".env").exists(), ".env exists (copy .env.example)")
csvs = sorted(p.name for p in (ROOT / "data" / "raw").glob("*.csv"))
report(len(csvs) == 7, f"data/raw has {len(csvs)}/7 CSV files")

print("\nREADY" if ok else "\nSome checks failed - see above.")
sys.exit(0 if ok else 1)
