# Transaction Forecast — DevFest Algiers 2026 (SATIM challenge, FinTech track)

> Skeleton README. **Owner: M4.** Sections marked _TODO_ get filled during the hackathon (see PLAN.md §7 for the required content).

**Team:** _TODO team name_ · _TODO members_
**Repository:** https://github.com/SalemMohamdi/devfest · **Deployed app:** _TODO (if any)_

## Problem
_TODO (short version of UNDERSTANDING.md §1)_

## Setup (every member, once)

**You need:** Git, **Python 3.11**, **Node 18+** (we use 22), VS Code (recommended).

```powershell
git clone https://github.com/SalemMohamdi/devfest.git
cd devfest
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1     # Windows
```
```bash
bash scripts/setup.sh                                          # Mac / Linux / Git Bash
```
The script creates `.venv`, installs `requirements.txt`, creates `.env` from `.env.example`, runs `npm install` in `frontend/` (once it exists) and prints a readiness check.

Then, in every new terminal:
```powershell
.\.venv\Scripts\Activate.ps1        # Windows  (Mac/Linux: source .venv/bin/activate)
python scripts\check_env.py         # should print READY
```

> **OneDrive warning:** don't keep the repo inside a OneDrive / Google Drive synced folder — `.venv` and `node_modules` (thousands of files) make it very slow and can corrupt files. Clone it to e.g. `C:\dev\devfest`.

### Staying in sync
| When | Do |
|---|---|
| Start of each work block | `git checkout main && git pull` then `git checkout -b <area>/<task>` |
| Someone changed `requirements.txt` | `pip install -r requirements.txt` (venv active) |
| Someone changed `frontend/package.json` | `cd frontend && npm install` |
| Someone changed `.env.example` | copy the new keys into your `.env` |
| DB schema or seed changed | `python -m backend.scripts.seed` (rebuilds `backend/app.db`) |
| Before opening a PR | `git pull origin main` into your branch, run it, `pytest backend/tests` |

**Adding a Python package:** install it, add it **with its exact version** to `requirements.txt`, in a small PR announced in the team chat. Same for npm packages (`npm install x` updates `package.json` + `package-lock.json`: commit both).

## Run
```powershell
python -m ml.clean; python -m ml.train; python -m ml.evaluate   # ML (artifacts are committed, optional)
python -m backend.scripts.seed                                  # database
uvicorn backend.app.main:app --reload --port 8000               # API  -> http://localhost:8000/docs
cd frontend; npm run dev                                        # UI   -> http://localhost:5173
pytest backend/tests
```

## Demo accounts
_TODO table (user_id, role, bank) — password = `DEMO_PASSWORD` from `.env`_

## Architecture · Forecasting approach · Results
See [ARCHITECTURE.md](ARCHITECTURE.md), [DATA_NOTES.md](DATA_NOTES.md), `docs/model_card.md`. _TODO short summary + results table_

## AI tools disclosure
_TODO: list every AI tool and model used during development (e.g. Claude Code with Claude Opus 5.5 for planning, data analysis and code; Gemini for the in-app assistant if built)._
