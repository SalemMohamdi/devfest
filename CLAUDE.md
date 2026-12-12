# CLAUDE.md — Transaction Forecast (DevFest Algiers 2026 · SATIM · FinTech)

Rules for every Claude Code session on this repo. **Follow them exactly. If a request conflicts with a rule here, say so before acting.**
Full details: [UNDERSTANDING.md](UNDERSTANDING.md) (challenge rules) · [DATA_NOTES.md](DATA_NOTES.md) (data traps) · [ARCHITECTURE.md](ARCHITECTURE.md) (design + full API contract) · [PLAN.md](docs/team/PLAN.md) / [TASKS.md](docs/team/TASKS.md) (who does what).

## 1. What we build
A web platform that forecasts hourly payment volumes per **bank × channel** at **+1h, +24h, +168h** with an **uncertainty range**, and includes:
- an **event calendar** with bank-declared events and a validation workflow,
- **alerts** ("Pic de volume attendu"),
- **3 roles** with strict **bank isolation**,
- an **append-only audit log**.

Synthetic data only. 3-day hackathon. **A working demo beats an ambitious unfinished one.** Prefer the simplest thing that works.

## 2. Stack (do not add frameworks without the team's OK)
- **Python 3.11**, one venv at repo root, `requirements.txt` (pinned).
- **Backend:** FastAPI, SQLAlchemy 2, SQLite (`backend/app.db`), Pydantic, PyJWT, bcrypt.
- **ML:** pandas, pyarrow, LightGBM, CatBoost, joblib.
- **Frontend:** React 18 + Vite, **JavaScript** (no TypeScript), Mantine UI, Recharts, FullCalendar, react-router.
- **Optional (P3 only):** Gemini or Groq via HTTPX (`ASSISTANT_PROVIDER` in `.env`). **Deployment:** Docker Compose.
- **Not used:** Django, Node backend, PostgreSQL, Celery/Redis, Next.js, Tailwind, Prophet, deep learning.

## 3. Folder structure and owners
```
data/raw/          student-pack CSVs (read-only, never edit) · data/processed/ (git-ignored)
eda/               exploration scripts                                    [M1]
ml/                config, clean, events, features, train, evaluate, predict, uplift; artifacts/ (committed)   [M1]
backend/app/       main, config, db, models, schemas, security, scope, timeutil, routers/, services/          [M2]
backend/scripts/seed.py · backend/tests/                                  [M2, test_isolation with M4]
frontend/src/      api/client.js, auth/, components/, pages/, utils/time.js                                   [M3]
frontend/src/      api/mock/, i18n/fr.js, pages/{Alerts,Audit,Admin,Wall}.jsx                                [M4]
ml_catboost/       team CatBoost ensemble (served with FORECAST_MODEL=catboost) · ai-assistant/  assistant answer package
docs/              model_card [M1] · security_checklist, bugs [M4] · slides, screenshots [team] · team/ (PLAN, TASKS, SUBMISSION_CHECKLIST)
Dockerfile, docker-compose.yml, .dockerignore   one-command demo (README, Option A)
README.md [M4]     CLAUDE.md, ARCHITECTURE.md §7 (contract), requirements.txt, package.json = shared (change only via a small announced PR)
```
**Stay inside the folders of the person you are helping.** If a change needs another owner's folder or a shared file, stop and tell the user. Don't do it silently.

## 4. Commands
```bash
.venv\Scripts\activate                       # Windows (source .venv/bin/activate elsewhere)
pip install -r requirements.txt
python -m ml.clean && python -m ml.train && python -m ml.evaluate
python -m backend.scripts.seed
uvicorn backend.app.main:app --reload --port 8000     # API, Swagger at /docs
cd frontend && npm install && npm run dev             # :5173, proxies /api → :8000
pytest backend/tests
docker compose up --build                             # or the whole app in one container, :8080
```
On Windows, run Python data scripts with `PYTHONIOENCODING=utf-8`.

## 5. Naming conventions
- **Python:** `snake_case` files/functions, `PascalCase` classes. Run modules with `python -m package.module` from the repo root.
- **React:** components `PascalCase.jsx`, one component per file. Hooks `useX.js`. Utils `camelCase.js`.
- **API:** paths under `/api`, lowercase, kebab-case (`/admin/alert-rules`). **JSON keys `snake_case`.**
- **IDs:**
  - `CAL_0001` = calendar event
  - `DEC_0001` = declared event (new ones continue the numbering)
  - `AUD_00001` = audit entry
  - `RUN_0001` = forecast run
  - `ALR_0001` = alert
  - `BNK_01…05` = bank
  - `USR_…` = user
- **Branches:** `ml/…`, `be/…`, `fe/…`, `docs/…`. **Commits:** `area: what changed` (e.g. `be: add approve endpoint`).

## 6. Codes stored in DB/API (ASCII) → French label in the UI (only in `frontend/src/i18n/fr.js`)
| Field | DB/API code ← CSV value |
|---|---|
| role | `central_admin` ← administrateur_central · `bank_admin` ← administrateur_banque · `bank_user` ← utilisateur_banque |
| calendar status | `confirme` ← confirmé · `estime` ← estimé · `propose` ← proposé |
| declared status | `en_attente` · `approuve` ← approuvé · `rejete` ← rejeté |
| visibility | `public` (calendar) · `publie_immediatement` · `soumis_validation` · `organisation_uniquement` |
| impact | `faible` · `moyen` · `eleve` ← élevé |
| label_type | `pic_evenement` · `pic_inexplique` · `incident_baisse` · `maintenance` |
| channel | `TPE` · `GAB` · `ECOMMERCE` · `MOBILE` · `GUICHET` · `ALL` (sum, API only) |
| alert | priority `haute`/`moyenne`/`basse` · status `nouvelle`/`prise_en_compte`/`remplacee` · horizon `1h`/`24h`/`168h` |

Never show a raw code in the UI. Never compare accented strings in code: map CSV values to codes once, in `seed.py` / `ml/clean.py`.

## 7. HARD CONSTRAINTS (from the challenge — breaking them costs points)
1. **Wording:** never write "surcharge", "saturation", "overload", "crash", or anything that claims an infrastructure will fail. Use **"Pic de volume attendu" / "expected volume peak"**. A capacity comparison is allowed **only** as an explicit ratio against `capacity_tx_per_hour` ("Prévision = 92 % de la capacité nominale"). `test_alert_wording.py` enforces this.
2. **Estimates, not certainties:** every forecast shows a range. Every event effect is labelled "Effet estimé — estimation, pas une certitude". Never claim causality.
3. **No automated decisions:** the system suggests ("Vérifier…"). Humans approve events and acknowledge alerts. The AI assistant never writes.
4. **Time:** all timestamps are ISO 8601 with fixed **`+01:00`** (Africa/Algiers, no DST), format `YYYY-MM-DDTHH:MM:SS+01:00`.
   - Use the helpers `backend/app/timeutil.py` (`to_iso`, `parse_iso`) and `frontend/src/utils/time.js`.
   - Never use the browser's local time or naive datetimes for logic.
5. **Bank isolation is enforced on the server**, in **`backend/app/scope.py` only** (`allowed_bank_ids(user)`, `can_see_event(user, event)`).
   - Every route depends on `get_current_user`.
   - A `bank_id` outside scope → **403**.
   - An invisible event → **404**.
   - Forecasts for bank X use only events bank X may see.
   - Never rely on hiding things in the frontend.
6. **Declared events never change the shared calendar without control.** Status comes from `services/validation.py` rules:
   - `soumis_validation` → `en_attente` → central admin approves or rejects.
   - `organisation_uniquement` → visible to its bank only (+ central admin, marked confidentiel) → approved by its own bank admin.
   - `publie_immediatement` → allowed only for low impact (bank user) or low/medium impact (bank admin). Otherwise it is forced to validation.
   - A rejection requires a comment.
7. **Audit everything:** every event create / update (one row per changed field) / approve / reject, alert ack, rule change, user change and forecast run goes through `services/audit.py`.
   - `audit_log` is **append-only**: no update/delete code or endpoint, ever.
8. **Event statuses in the forecast:**
   - Calendar: `confirme` = weight 1 · `estime` = weight `confidence` + wider band · `propose` = scenario only.
   - Declared: `approuve` = counts, on the declaring bank's series and concerned channels only · `en_attente` = scenario only · `rejete` = **never** counts.
9. **Channel launch dates:** no forecast and no history before `launch_<CHANNEL>` of the bank (BNK_02 MOBILE 2025-05-15, BNK_05 ECOMMERCE 2025-09-01).
10. **Roles:** exactly 3 (`central_admin`, `bank_admin`, `bank_user`). Demo with `USR_ADM_00`, BNK_01 and BNK_02 accounts.
11. **Data:** synthetic only. No personal data, no PAN, no individual transactions. Demo passwords come from `.env` (`DEMO_PASSWORD`), never hard-coded in source.
12. **AI assistant (optional):**
    - It receives only platform data already filtered by `scope.py`.
    - It returns drafts only; the user submits them through the normal `POST /api/events`.
    - It has no access to write endpoints.
    - It says it doesn't know when the answer is not in the data.

## 8. Data rules (see DATA_NOTES.md)
- Read CSVs with `encoding="utf-8"`.
- Drop the **196 duplicate** rows on (`timestamp_hour`, `bank_id`, `channel`) → 392,352 rows.
- Empty rows are **feed gaps** → `NaN`/`null`, never 0. Exclude them from training targets and metrics.
- GUICHET zeros (closed Fri/Sat and at night) are real. Use WAPE/MAE, not MAPE.
- Friday is the weekly low. Saturday is a normal/strong day.
- `expected_impact` is a size, not a direction: Eid day **drops** about 50%, pre-Eid **rises**, maintenance drops to about 30%.
- November 2026 is the jury's hidden test month. Its calendar events are mostly `estime` and must still count.

## 9. Forecasting rules (see ARCHITECTURE.md §3)
- **Baseline:** seasonal naive, `y(t−168h)` (fallback `t−336h`).
- **Models:**
  - 3 direct LightGBM models: **H1** (lead 1, lags ≥ 1), **H24** (leads 2–24, lags ≥ 24), **H168** (leads 25–168, lags ≥ 168).
  - All three are built by one `build_features(df, min_lag)`.
  - Target = `log1p(y) − log1p(N)`, where N = mean of the same hour-of-week over the last 4 weeks.
  - **No feature may use data after the origin.**
- **Split by time only:** train ≤ 2026-04-30, validation 2026-05-01 → 06-30, test 2026-07-01 → 10-31. Never a random split. After evaluation, retrain on all data ≤ 2026-10-31.
- **Uncertainty:** 80% band from validation residual quantiles per horizon × channel. Report the coverage on the test set.
- **Events:**
  - Calendar events become *effect-group* features (`ml/events.py`).
  - Declared events use the uplift table (`ml/uplift.py`).
  - Explanations = forecast with vs without the event.
- **Metrics** in `ml/artifacts/metrics.json`: MAE, WAPE, peak recall, false-alarm rate (= 1 − precision), and 80% coverage, per horizon, for baseline and model.
- **Model selection:** serve LightGBM for a horizon **only if** it beats the baseline on test WAPE. Otherwise serve the baseline and say so.
- **Peak:** `yhat ≥ N × (1 + pct)` (default 30%) and `yhat ≥ min_volume` (default 100), or `yhat ≥ abs_threshold`.
- **Demo clock:** `AS_OF` env, default `2026-10-31T23:00:00+01:00`. An earlier `as_of` = replay mode with observed values.
- **`ml.predict.forecast(...)` signature** (docs/team/PLAN.md §2) is a contract between M1 and M2. Don't change it without both.

## 10. API contract (summary — full shapes in ARCHITECTURE.md §7)
Base `/api`, JSON, `Authorization: Bearer <jwt>`, errors `{"detail": "..."}` (400/401/403/404/422).
```
POST /auth/login {user_id,password} → {access_token,user} · GET /auth/me · GET /auth/demo-accounts
GET  /meta · GET /banks
GET  /history?bank_id&channel&start&end&freq=hour|day → {points:[{ts,value|null}]}
POST /forecasts/run {bank_id?,as_of?} → {run_id,as_of,alerts_created,alerts}
GET  /forecasts?bank_id&channel&horizon=168&as_of&scenario=false
     → {run_id,as_of,model,points:[{ts,lead,yhat,lo,hi,baseline,normal,observed,is_peak,scenario_yhat}],explanations:[{event_id,effect_pct,effect_lo_pct,effect_hi_pct,...}],capacity_tx_per_hour}
GET  /forecasts/summary?bank_id → {cards:[{horizon,yhat,lo,hi,normal,pct_vs_normal,next_peak}]}
GET  /events?start&end&source&category&channel&status&bank_id · GET /events/{id} · POST /events · PATCH /events/{id}
POST /events/{id}/approve {comment?} · POST /events/{id}/reject {comment} · GET /events/pending · GET /events/{id}/history
GET  /alerts?bank_id&status&priority&horizon · POST /alerts/{id}/ack {comment}
GET|POST|PATCH /admin/users · GET|POST /admin/categories · GET|PUT /admin/validation-rules · GET|PUT /admin/alert-rules
GET  /audit?entity_id&actor&action&start&end · GET /model/metrics
GET  /forecasts/windows?category&channels&duration_hours&start&bank_id (safest slots) · GET /deviations?bank_id&status · POST /deviations/{id}/dismiss {comment}
GET  /assistant/status · POST /assistant/parse-event {text} → {draft} · POST /assistant/ask {question} → {answer,sources}
```
- Any change to these paths or fields = a **contract change**. Update ARCHITECTURE.md §7, `frontend/src/api/client.js` and `frontend/src/api/mock/` in the same PR, and announce it to the team.
- The frontend calls the API **only** through `frontend/src/api/client.js`.

## 11. Alert format
Title is always **"Pic de volume attendu"**. Each alert has:
- `priority`, `horizon`,
- `reason` (numbers + linked event ids),
- `suggested_action` (by channel, e.g. GAB → "Vérifier l'approvisionnement en espèces des GAB"),
- `pct_vs_normal`,
- `capacity_pct` (only when compared with capacity),
- `status`.

## 12. Priorities and working style
- Build in order **P0 → P1 → P2 → P3** (docs/team/PLAN.md §4). Don't start P3 (assistant, wall, Cloud Run) unless the team says P0+P1 are green.
- Keep fallbacks working: `FORECAST_MODEL=baseline` (API) and `VITE_USE_MOCK=true` (frontend).
- Small changes, small PRs. `main` must always run. Never commit `.env`, `app.db`, `data/processed/`, `node_modules/`, `.venv/`. Do commit `ml/artifacts/`.
- After a backend change, run `pytest backend/tests`. After a UI change, check the page with the 3 roles (central admin, BNK_01 user, BNK_02 user).
- Write code and comments in English. Write UI text in French, via `fr.js`.
- Explain things simply: some team members are beginners.
- Tick the matching box in docs/team/TASKS.md when a task is done.
