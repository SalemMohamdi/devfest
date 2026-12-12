# Transaction Forecast — DevFest Algiers 2026 (SATIM challenge, FinTech track)

> Skeleton README. **Owner: M4.** Sections marked _TODO_ get filled during the hackathon (see PLAN.md §7 for the required content).

**Team:** _TODO team name_ · _TODO members_
**Repository:** https://github.com/SalemMohamdi/devfest · **Deployed app:** _TODO (if any)_

## Quick start (jury) — about 10 minutes

**You need:** Git, **Python 3.11**, **Node 18+** (we use 22). Nothing else: the synthetic data (`data/raw/`) and the trained models (`ml/artifacts/`) are in the repo, no training and no API key needed.

**1. Get the code and install** (Windows PowerShell; takes a few minutes, mostly the Python packages)
```powershell
git clone https://github.com/SalemMohamdi/devfest.git
cd devfest
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
```
Mac / Linux: `bash scripts/setup.sh` instead of the last line. The script creates `.venv`, installs `requirements.txt`, creates `.env` from `.env.example`, runs `npm install` in `frontend/` and ends with `READY`. If it stops with an install error (usually a network hiccup), run the same line again.

**2. Create the database** (under a minute)
```powershell
.venv\Scripts\python.exe -m backend.scripts.seed
```

**3. Start the API** — leave this window open
```powershell
.venv\Scripts\python.exe -m uvicorn backend.app.main:app --port 8000
```

**4. Start the web app** — in a **second** window, in the `devfest` folder
```powershell
cd frontend; npm run dev
```

**5. Open http://localhost:5173** and log in. Every account uses the password `DEMO_PASSWORD` from `.env` (`change-me` by default). The login page has one button per account, which fills in the id.

| Try this account | To see |
|---|---|
| `USR_ADM_00` | SATIM central admin: all banks, validation queue, model quality, audit, administration |
| `USR_B01_U01` | A BNK_01 operator: only BNK_01, declares events, acknowledges alerts |
| `USR_B02_U01` | A BNK_02 operator: must never see BNK_01's data |

Mac / Linux: use `.venv/bin/python` instead of `.venv\Scripts\python.exe`. API documentation (Swagger): http://localhost:8000/docs.

### Enable the assistant

To test with Gemini, select the provider and add its key in the repository-root `.env`. Restart FastAPI after changing providers or keys.

```dotenv
ASSISTANT_PROVIDER=gemini
GEMINI_API_KEY=your_gemini_key
GEMINI_MODEL=gemini-3.5-flash-lite
DEMO_MODE=true
```

For Groq, use `ASSISTANT_PROVIDER=groq` and `GROQ_API_KEY`. Its default model is `openai/gpt-oss-120b`.

Open **Assistant** from the sidebar with the frontend connected to the API (`VITE_USE_MOCK=false`). The page displays the active provider and model. Try **Prochain pic**, **Brouillon AADL** or **Simuler une approbation** as a validator. The declaration form handles submission and approval. The What-if chart uses the app’s forecast engine and keeps the comparison in memory.

**A 5-minute tour**
1. **`USR_B01_U01` → Tableau de bord.** Forecast for the next 7 days with its 80 % range, the +1 h / +24 h / +7 jours cards, and the estimated effect of calendar events.
2. **`USR_B01_U01` → Déclarer un événement:** *Billetterie en ligne*, Nov 5 10:00 → 22:00, channel E-commerce, impact *Élevé*, diffusion *Publié immédiatement*. The server forces it to **En attente**: a bank can't change the shared forecast on its own. On the dashboard, the "si approuvé" switch shows what it would change.
3. **`USR_B02_U01` → Calendrier.** The BNK_01 event is not there (the API answers 404 for it, and 403 for BNK_01's forecast).
4. **`USR_ADM_00` → Validation.** The card shows the estimated effect if approved. Rejecting needs a comment. Approve it.
5. **`USR_B01_U01` → Tableau de bord, then Alertes.** The forecast now rises on Nov 5 with "Effet estimé", and a "Pic de volume attendu" alert suggests what to check. Acknowledge it; the event's history and the audit log record who did what.

**Reset everything** at any time: stop the API (`Ctrl+C`), run step 2 again, restart step 3.

**Automated tests** (optional, about a minute and a half):
```powershell
.venv\Scripts\python.exe -m pytest backend/tests ml/tests -q
```
On a fresh clone: 241 passed, 2 skipped (those two check the cleaned data file, made by `python -m ml.clean`).

## Problem
SATIM connects Algerian banks for card, ATM, online and mobile payments. The number of payments per hour moves with the hour, the day of the week, pay days, holidays, Ramadan, Eid, matches and campaigns. Today teams react when a rush arrives. This platform helps them **see it coming**:

1. **Forecasts** hourly volumes per bank × channel at **+1 h, +24 h and +7 days**, always with an **80 % range**.
2. Keeps a shared **event calendar** and lets banks **declare their own events**, under a human validation workflow.
3. Shows history and forecast on one **dashboard**, and raises **"Pic de volume attendu"** alerts with a suggested check.
4. **Separates banks** on the server: a bank never sees another bank's private data.
5. Records every decision in an **append-only audit log**.

All data is synthetic. Details: [UNDERSTANDING.md](UNDERSTANDING.md).

## Current status
| Area | Done | Left |
|---|---|---|
| Backend (FastAPI) | BE-1 → BE-12: login, isolation, history, events + validation, approve/reject, alerts, admin, audit, forecasting and the optional Gemini or Groq assistant | — |
| ML | ML-1 → ML-10: cleaning, features, LightGBM ×3, calibrated bands, declared-event effects, per-horizon selection, final retrain, model card | — |
| Frontend (React) | FE-1 → FE-8: layout, login, dashboard (with "Effet estimé" and "si approuvé"), calendar, declare form, validation queue, model quality · Alerts, Audit and Administration pages | — |
| Tests & QA | 243 passing (`pytest backend/tests ml/tests`) · DO-8 QA pass with every role, bugs fixed ([docs/bugs.md](docs/bugs.md)) | manual UI pass of `docs/security_checklist.md` · fresh-clone test on a 2nd laptop |

How it all works, with diagrams: [docs/HOW_IT_WORKS.md](docs/HOW_IT_WORKS.md).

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

## Run (team, day to day)
Same as the quick start, with auto-reload for development:
```powershell
.venv\Scripts\python.exe -m backend.scripts.seed                                   # database (clean demo data)
.venv\Scripts\python.exe -m uvicorn backend.app.main:app --reload --port 8000      # API  -> http://localhost:8000/docs
cd frontend; npm run dev                                                           # UI   -> http://localhost:5173
.venv\Scripts\python.exe -m pytest backend/tests ml/tests -q                       # tests
```

**Rebuilding the ML** (M1 only, not needed to run the app): `python -m ml.clean` then the training and selection steps in [docs/model_card.md](docs/model_card.md). This retrains the models and **overwrites the committed files in `ml/artifacts/`**.

**Frontend without the backend (mock data):**
```powershell
cd frontend; $env:VITE_USE_MOCK="true"; npm run dev
```
It reads the JSON files in `frontend/src/api/mock/`. Filters are ignored and nothing is saved: use it to build pages, not to check behaviour.

**Useful `.env` switches**

| Key | Default | Effect |
|---|---|---|
| `AS_OF` | `2026-10-31T23:00:00+01:00` | The demo clock ("now"). An earlier `as_of` in the API = replay mode with observed values. |
| `FORECAST_MODEL` | `catboost` | `catboost` = team CatBoost ensemble, `lightgbm` = M1's LightGBM, `baseline` = built-in "same hour last week" (safe fallback). Restart the API after changing it. If the chosen model can't answer, the run falls back: catboost → lightgbm → baseline. |
| `DEMO_MODE` | `true` | Shows the demo-account buttons on the login page (`GET /api/auth/demo-accounts`). |
| `DEMO_PASSWORD` | — | Password of every demo account. Never written in the code. |
| `VITE_DEMO_PASSWORD` (in `frontend/.env`) | empty | Makes the demo buttons log in with one click. Leave empty in any shared or deployed build: Vite copies it into the browser bundle. |

**Before a demo:** `python -m backend.scripts.seed` gives a clean database (test events, runs and alerts are removed).

## Demo accounts
Password = `DEMO_PASSWORD` from your `.env`. With `DEMO_MODE=true` the login page shows one button per account.

| user_id | Role | Bank | Can do |
|---|---|---|---|
| `USR_ADM_00` | Central admin (SATIM) | all | sees all banks and the all-banks total; validates events sent for validation; admin pages, audit |
| `USR_B01_ADM` … `USR_B05_ADM` | Bank admin | its bank | own bank only; validates its bank's internal events; audit of its bank |
| `USR_B01_U01` … `USR_B05_U01` | Bank user | its bank | own bank only; declares events, acknowledges alerts |

Demo script accounts: `USR_ADM_00`, `USR_B01_U01` / `USR_B01_ADM`, `USR_B02_U01`.

## Innovation: Smart Window Advisor (decision support)
Most forecasting tools stop at a passive alert ("Pic de volume attendu mardi"). Ours also helps a bank **plan around** the peaks. On **Déclarer un événement**, when a bank picks a movable event (**maintenance, campagne de factures, promotion commerçant**) and its channels, the button **"Trouver le créneau le moins risqué"** scans the bank's **+168 h forecast** (the same model, ranges and event effects as the dashboard) and proposes the **3 safest non-overlapping slots**:
- **Maintenance** (measured effect ×0.31, volume drops): fewest transactions exposed on the chosen channels.
- **Campaigns / promotions** (volume rises): lowest projected peak, using the prudent end of the 80 % range plus the category's measured effect, shown as a **% of nominal capacity**.
- Each option shows the gain vs the slot the user typed (e.g. "−80 % vs votre créneau"), and whether it crosses any expected peak hour.

Human in the loop: "Utiliser ce créneau" only fills the form's dates; the user reviews and submits through the normal validation rules. The route `GET /api/forecasts/windows` is read-only, scoped to the user's own bank (403 otherwise), and covered by `backend/tests/test_advisor.py`.

## Innovation: "Pics inexpliqués" (learning loop)
After the fact, the platform compares last week's **real volumes** with the **forecast made 7 days earlier**, for each bank × channel, and lists the periods where reality left the 80 % range **by a lot** (≥ ×1.8 or ≤ ×0.5 the forecast, ≥ 100 tx) with **no known event** covering them. The thresholds come from the student pack's own labels: the labelled `pic_inexpliqué` spikes average ×2.5 and the `incident_baisse` drops ×0.18.
- **"Déclarer la cause"** opens the declare form pre-filled (dates, channel, numbers). Once declared, the deviation moves to "Événement connu", so the calendar fills its gaps and the next forecasts can use it.
- **"Ignorer"** needs a comment and is written to the audit log.
- The central admin sees the count per bank. A bank only sees its own deviations (403 otherwise). We never claim a cause: an overlapping event is shown as "un événement connu couvre cette période".

Route `GET /api/deviations`, page **Pics inexpliqués**, tests in `backend/tests/test_deviations.py`.

## Architecture · Forecasting approach · Results
See [ARCHITECTURE.md](ARCHITECTURE.md), [DATA_NOTES.md](DATA_NOTES.md), [docs/model_card.md](docs/model_card.md), [docs/HOW_IT_WORKS.md](docs/HOW_IT_WORKS.md).

**Stack.** FastAPI + SQLAlchemy + SQLite · LightGBM + pandas · React 18 + Vite + Mantine + Recharts + FullCalendar. All times are ISO 8601 with a fixed `+01:00` (Algiers).

**Security.** Bank isolation is decided in one file, `backend/app/scope.py`: a bank outside your scope gives **403**, an event you may not see gives **404**. A forecast for bank X only uses the events bank X may see. Tests call every protected route with the wrong user and with no token.

**Forecasting.**
- **Baseline to beat:** the same hour last week.
- **Models:** three direct LightGBM models, one per horizon, each using only data known at forecast time (lags ≥ 1 h, ≥ 24 h, ≥ 168 h). They learn the gap from the **usual level** (same hour of the week, average of the last 4 weeks).
- **Events:** calendar events are model features. Declared events apply as an effect measured on history per category, only on the declaring bank's series. Every effect is shown as "Effet estimé, pas une certitude".
- **Range:** 80 % bands calibrated on June errors.
- **Split by time:** train ≤ April 2026, validation May–June, test July–October. Final models retrained up to October 31. November is never used.

**Results on the test set** (164 forecast origins, July–October 2026, same hours for both engines):

| Horizon | WAPE baseline → LightGBM | MAE (tx/h) | False-alarm rate | 80 % range coverage | Served |
|---|---:|---:|---:|---:|---|
| +1 h | 27.8 % → **17.6 %** | 262 → **166** | 81 % → **47 %** | 83.0 % | LightGBM |
| +24 h | 28.6 % → **18.7 %** | 273 → **179** | 83 % → **38 %** | 81.8 % | LightGBM |
| +168 h | 28.7 % → **19.7 %** | 271 → **186** | 78 % → **35 %** | 81.9 % | LightGBM |

LightGBM is served at a horizon only because it beats the baseline there. Limit to state honestly: most real peaks are still missed by both engines (peak recall 9–19 %).

**Second model: CatBoost ensemble** (`ml_catboost/`, `FORECAST_MODEL=catboost`). CatBoost + LightGBM quantile models (weight 0.1 / 0.9) with per bank × channel calibrated ranges, built by the team. It serves the live demo clock and replays from 30/09/2026 (the October checkpoint, trained up to 30/09, so the replay week on the Model page is a true out-of-sample check); earlier replays use LightGBM. Team measurement on **October 2026 only** (models trained up to 30/09), so not the same test period as the table above:

| Horizon | WAPE baseline → CatBoost ensemble | MAE (tx/h) | Peak recall | False-alarm rate | 80 % range coverage |
|---|---:|---:|---:|---:|---:|
| +1 h | 28.6 % → **17.8 %** | 257 → **160** | 11.6 % | 47 % | 80.0 % |
| +24 h | 28.6 % → **18.3 %** | 257 → **164** | 7.8 % | 49 % | 80.5 % |
| +168 h | 28.5 % → **18.5 %** | 256 → **166** | 8.1 % | 43 % | 81.4 % |

Peaks here use the team's rule (forecast ≥ 1.35 × usual level); the app alerts at +30 % (editable in Administration).

## AI tools disclosure
The in-app assistant uses Gemini or Groq to interpret questions and structure event drafts. The app calculates forecast answers and attaches sources. _TODO: list other AI tools used during development._
