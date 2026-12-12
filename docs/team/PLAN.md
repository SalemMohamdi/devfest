# PLAN.md — 3-day team plan

> Read with [ARCHITECTURE.md](../../ARCHITECTURE.md) (what we build) and [TASKS.md](TASKS.md) (the checklist we tick).
> Times assume a **09:00 start** each day and a **deadline at the end of Day 3 afternoon**. Shift all times if the real schedule differs.
> Members: **M1** = data/ML · **M2** = backend (+ integrator/merger) · **M3** = frontend (core screens) · **M4** = frontend #2 (admin/ops screens) + UI wording + QA + README.
> **Demo, pitch, slides, backup video and rehearsals are done by the whole team together** in fixed slots (§3 "Team demo sessions").
> Replace "M1…M4" with real names in the table below.

| Code | Name | Role | Owns (folders/files) |
|---|---|---|---|
| M1 | _name_ | Data & ML | `ml/`, `eda/`, `docs/model_card.md` |
| M2 | _name_ | Backend + **Git integrator** (merges PRs) | `backend/`, `requirements.txt`, `.env.example` |
| M3 | _name_ | Frontend: core screens | `frontend/` shell, `components/`, pages `Login`, `Dashboard`, `Calendar`, `DeclareEvent`, `Validation`, `ModelQuality` |
| M4 | _name_ | Frontend #2 + wording + QA + README | `frontend/src/api/mock/`, `frontend/src/i18n/fr.js`, pages `Alerts`, `Audit`, `Admin`, `Wall`, `README.md`, `docs/bugs.md`, `docs/security_checklist.md`, `backend/tests/test_isolation.py` (with M2) |
| **Team** | all | Demo & pitch | `docs/demo_script.md`, `docs/slides/`, `docs/screenshots/` (M2 merges) |

---

## 1. Timeline and milestones

### Day 1 — "Everything exists, nothing is pretty"
| Time | What |
|---|---|
| 09:00–09:45 | **Kickoff** (all). Read UNDERSTANDING §3–5 together. Agree on the API contract (ARCHITECTURE §7). Create the repo (M2), move the CSVs to `data/raw/`. Everyone clones it and runs "hello world" (Python venv + `npm run dev`). |
| 09:45–13:00 | Parallel work: M1 clean + baseline · M2 DB models + seed + login · M3 app skeleton + login page + chart with mock data · M4 mock JSON files + `fr.js` labels + README skeleton |
| 13:00 | **Sync 1** (15 min): show what runs. M1 delivers the **`ml.predict` stub** (baseline only, final signature) so M2 can plug it in. |
| 13:15–18:00 | M1 features + first LightGBM + evaluation · M2 `/history`, `/events` (read), `/forecasts` (with the stub), scope rules · M3 dashboard on real `/history` + horizon cards · M4 Alerts + Audit pages on mocks, security checklist |
| 18:00 | **Sync 2 = merge + integration** (45 min): M2 merges all PRs, then we run it all together on one laptop. |
| 18:45 | **Team demo session 1** (30 min, all): agree on the demo story and the exact demo event, write `docs/demo_script.md` v1 together. |

**✅ Milestone end of Day 1:** login works for the 3 roles · dashboard shows real history + **baseline forecast** for the user's bank only · first LightGBM metrics vs baseline exist in `metrics.json` (even if not yet better).

### Day 2 — "The full journey works end to end"
| Time | What |
|---|---|
| 09:00 | **Stand-up** (10 min): yesterday / today / blockers. |
| 09:10–13:00 | M1 3 horizon models + bands + event groups + uplift table · M2 `POST /events` + validation rules + approve/reject + audit + forecast run + alert engine · M3 calendar + declare form + validation queue · M4 Alerts + Audit pages on the real API + isolation tests (pytest, with M2) |
| 13:00 | **Sync 3 = first end-to-end test**: declare → approve → re-run → alert, on one laptop. List the bugs. |
| 13:30–18:00 | M1 real `predict()` + `explain()` (with/without event) plugged into the backend · M2 alerts + rules endpoints + bug fixes · M3 model-quality page, band + explanation on the chart, filters · M4 Admin page (thresholds, rules, users, categories) + QA of every flow with the 3 roles → bug list |
| 18:00 | **Sync 4 = merge + full journey test**. Anything P0 still broken is the **first job of Day 3**. |
| 18:45 | **Team demo session 2** (45 min, all): pitch slides v1 (5–7 slides) + one full dry run of the demo script on the real app. |

**✅ Milestone end of Day 2:** **the minimum demo (P0) runs end to end** · LightGBM beats the baseline on the test set (or we serve the baseline for that horizon, see Risk R1) · isolation tests pass.

### Day 3 — "Polish, extras, rehearse, ship"
| Time | What |
|---|---|
| 09:00 | Stand-up. Fix P0 bugs first. |
| 09:15–12:00 | P1/P2 polish: scenario curve, replay "observed vs forecast", admin rules page, capacity %. **Extras only if P0 + P1 are green** (assistant, wall display, Cloud Run). |
| 12:00 | **Feature freeze.** No new features after this. Only fixes, docs, screenshots. |
| 12:00–13:00 | Fixes + docs: README final + AI disclosure (M4), model card (M1), final retrain on all data (M1). |
| 13:00–14:00 | **Team demo session 3** (all): final slides, screenshots, **record the backup video together** (one drives, one narrates, two watch for mistakes). |
| 14:00 | **Code freeze.** M2 merges the last PRs and tags a release candidate. Fresh clone + install test on a **second laptop**. |
| 14:00–16:00 | **Rehearse the pitch + demo 3 times** (timed). Fix only demo-breaking bugs. |
| Deadline − 1 h | **Tag `final`** and push it. Check that the repo is public and the tag is visible on GitHub. |

**✅ Milestone end of Day 3:** tag `final` pushed · README complete · demo rehearsed 3× · backup video and screenshots ready.

---

## 2. Work per member

Each task has an ID (used in TASKS.md), a **done when** check, and its dependencies.

### M1 — Data & ML (owns `ml/`, `eda/`)
| ID | Task (in order) | Depends on | Done when |
|---|---|---|---|
| ML-1 | `ml/config.py` + `ml/clean.py`: dedupe, gaps → NaN, drop pre-launch rows, label mask → `data/processed/tx_clean.parquet` | repo + `data/raw/` | Parquet has 392,352 rows. No duplicates on (ts, bank, channel). No row before the launch dates. The script prints a short report. |
| ML-2 | `ml/predict.py` **stub**: final function signature (below) and baseline only (lag 168) | ML-1 | M2 can call it and gets 168 h × allowed series with `yhat`, `lo`, `hi` (lo/hi = ±15 % for now). **Delivered by Sync 1.** |
| ML-3 | `ml/features.py` (time, level N, lags by `min_lag`) + `ml/events.py` (effect groups, status weights, hourly event matrix) | ML-1 | `build_features(df, min_lag)` returns one row per (series, hour) with no future leakage. A unit check: every lag column ≥ min_lag. |
| ML-4 | `ml/train.py` + `ml/evaluate.py`: H168 model first, then H24, H1; split train/val/test; baseline vs model; MAE, WAPE, peak recall, false-alarm rate → `metrics.json` | ML-3 | `python -m ml.train && python -m ml.evaluate` runs in < 10 min and writes `metrics.json` with the 3 horizons. |
| ML-5 | Bands: residual quantiles on the validation set → `quantiles.json`; coverage on test | ML-4 | The test coverage of the 80 % band is printed (target 70–90 %). |
| ML-6 | `ml/uplift.py`: declared-event uplift table (`uplift.json`) | ML-1 | The table has the 7 event types + fallback by impact, with q25/q75. |
| ML-7 | Real `predict()` + `explain()` (forecast with vs without each event), scenario option, channel launch respected, ≥ 0 clip | ML-4..6 | With a fake approved "billetterie en ligne" event for BNK_01 ECOMMERCE, the forecast for those hours goes up, and `explain()` returns its % with a range. |
| ML-8 | Model selection rule: per horizon, keep LightGBM only if its test WAPE < baseline's; write `selected` into `metrics.json` | ML-4 | `predict()` reads `selected` and serves the right model. |
| ML-9 | Final retrain on all data ≤ 2026-10-31, commit artifacts. Optional: Ramadan backtest fold. | ML-8 | `ml/artifacts/` is committed. The backend works from a fresh clone **without** retraining. |
| ML-10 | `docs/model_card.md`: protocol, metrics table, feature importance, known limits, conditions of use (estimates only, no automated decisions) | ML-8 | A judge can understand the split, baseline, metrics and limits in 2 minutes. M4 proofreads it. |

**Contract M1 → M2** (frozen at Sync 1, M1 owns it):
```python
# ml/predict.py
def forecast(history: pd.DataFrame,      # cols: ts, bank_id, channel, tx_count (from DB)
             events: pd.DataFrame,       # visible + counting events for these banks (cols as in `events` table)
             banks: pd.DataFrame,        # banks table (launch dates, capacity, regional weights)
             as_of: pd.Timestamp,        # forecast origin (+01:00)
             bank_ids: list[str],
             scenario_events: pd.DataFrame | None = None  # pending/proposed events for the "if approved" curve
            ) -> pd.DataFrame:           # cols: bank_id, channel, ts, lead, yhat, lo, hi, baseline, normal, is_peak, scenario_yhat
def explain(...same inputs...) -> list[dict]  # [{event_id, effect_pct, effect_lo_pct, effect_hi_pct}]
```

### M2 — Backend + integrator (owns `backend/`, `requirements.txt`)
| ID | Task (in order) | Depends on | Done when |
|---|---|---|---|
| BE-1 | Repo setup: folders from ARCHITECTURE §2, `.gitignore`, `requirements.txt`, `.env.example`, branch protection on `main` | – | Everyone has cloned it and runs `uvicorn` with a `/api/health` endpoint. |
| BE-2 | `models.py` + `db.py` + `scripts/seed.py`: all tables, CSV import (dedupe, ASCII status codes), demo passwords from `.env` | BE-1 | `python -m backend.scripts.seed` creates `app.db` with 5 banks, 16 users, 392,352 tx rows, 156 events, 249 audit rows. |
| BE-3 | `security.py` + `/auth/login`, `/auth/me`, `/auth/demo-accounts` | BE-2 | Login as `USR_B01_U01` returns a token. A bad password returns 401. |
| BE-4 | `scope.py` (`allowed_bank_ids`, `can_see_event`) + `/banks`, `/meta`, `/history` | BE-3 | BNK_02 user asking `bank_id=BNK_01` → 403. Central admin gets the consolidated total. |
| BE-5 | `/forecasts`, `/forecasts/summary`, `POST /forecasts/run` using the ML stub, store runs/points | BE-4, ML-2 | The dashboard gets 168 points + 3 cards for its bank. |
| BE-6 | `/events` (list, detail, create, patch) + `services/validation.py` (rules table) + `services/audit.py` | BE-4 | Bank user declares a `moyen` event as `publié_immédiatement` → forced to `en_attente`. Each field change makes one audit row. |
| BE-7 | `/events/{id}/approve`, `/reject`, `/events/pending`, `/events/{id}/history`; approve triggers a forecast re-run for that bank | BE-6, BE-5 | Approve → audit row + new run with the event's effect. Reject requires a comment. |
| BE-8 | `services/alerts.py` + `/alerts`, `/alerts/{id}/ack`, `/admin/alert-rules` | BE-5 | A run with a +40 % hour creates one "Pic de volume attendu" alert with priority, horizon, reason, action. Ack is audited. |
| BE-9 | `/admin/users`, `/admin/categories`, `/admin/validation-rules`, `/audit`, `/model/metrics` | BE-6 | Central admin can change the +30 % threshold, and the next run uses it. |
| BE-10 | Tests with M4: `test_isolation.py`, `test_validation.py`, `test_alert_wording.py`, `test_audit.py` | BE-7, BE-8 | `pytest backend/tests` is green. |
| BE-11 | Plug in the real `ml.predict` (ML-7), `scenario=true`, replay with `as_of` + `observed` | ML-7 | The chart shows the band, the "if approved" curve and observed values in replay mode. |
| BE-12 | (P3) `/assistant/*` with Gemini, `/wall`, Dockerfile + Cloud Run | P0–P2 green | Only after the feature-freeze check at Day 3 09:00. |

### M3 — Frontend (owns `frontend/`)
| ID | Task (in order) | Depends on | Done when |
|---|---|---|---|
| FE-1 | Vite + React + Mantine + router + `Layout` (sidebar by role), `api/client.js` with `VITE_USE_MOCK` switch | BE-1 (repo) | `npm run dev` shows the layout. The mock switch works. |
| FE-2 | `Login` page: demo-account buttons (one per role and bank) + `AuthContext` (token, role, bank) | FE-1 | Logging in as each role shows a different menu. |
| FE-3 | `Dashboard`: `ForecastChart` (observed line + forecast line + band, event shading), `HorizonCards` (+1h/+24h/+7j), `Filters` (bank if central, channel, period, category), small "latest alerts" panel (reuses M4's `AlertCard`) | FE-2, mocks (M4) | It works on mocks in the morning and on the real API after Sync 2. |
| FE-4 | `Calendar` page (FullCalendar, color by status, legend, filters) + `EventDetail` drawer with its history | BE-6 | Statuses are visually distinct: confirmé / estimé / proposé / en attente / approuvé / rejeté. |
| FE-5 | `DeclareEvent` form (all required fields, visibility explained in plain words, result message shows the status given by the rules) | BE-6 | A user sees "Votre événement est en attente de validation" after submitting. |
| FE-6 | `Validation` page (pending queue, "if approved: +X %" scenario, approve/reject with comment) | BE-7, BE-11 | The admin approves, and the dashboard shows the new forecast after a refresh. |
| FE-7 | Explanations on the dashboard ("Effet estimé : +38 % (+20 % à +55 %) — estimation") + alerts panel | BE-8, BE-11 | Every alert/explanation shows the "estimation" wording. |
| FE-8 | `ModelQuality` page: baseline vs LightGBM table per horizon, peaks, false alarms, coverage, feature importance, replay chart | BE-9 | It reads `/model/metrics`. The numbers match `metrics.json`. |
| FE-10 | (P3) `Assistant` page, responsive check on a phone | P0–P2 green | – |

### M4 — Frontend #2 + wording + QA + README (owns mocks, `fr.js`, 4 pages, README)
M4's pages are **tables and forms** (Mantine `Table`, `TextInput`, `Select`, `Badge`): simple, high-value screens. M3 is the go-to person for help, and the backup.

| ID | Task (in order) | Depends on | Done when |
|---|---|---|---|
| DO-1 | `frontend/src/api/mock/*.json` copied from ARCHITECTURE §7 examples (login, meta, history, forecasts, events, alerts, audit, metrics) | contract | M3 can build every page without the backend. **By 13:00 Day 1.** |
| DO-2 | `frontend/src/i18n/fr.js`: **every UI label in one file**: statuses with accents (`en_attente` → "En attente", `eleve` → "Élevé"…), roles, channels, priorities, "Pic de volume attendu", "Effet estimé — estimation, pas une certitude". M4 is the **wording guardian**: proofreads all UI text, no "surcharge"/"saturation". | – | M3 imports labels from `fr.js`. No status code is shown raw in the UI. |
| DO-3 | `README.md` skeleton: team, problem, features, stack, how to run, demo accounts, architecture link, AI disclosure section | – | All headings from the submission rules (§7 below) exist. |
| DO-4 | `Alerts` page: `AlertCard` component (priority color, horizon, reason, suggested action, linked events) + list with filters (priority, horizon, status) + "Prendre en compte" button with comment | FE-1, DO-1 → BE-8 | Works on mocks Day 1, on the real API Day 2. M3 reuses `AlertCard` on the dashboard. |
| DO-5 | `Audit` page: table of audit entries with filters (entity, actor, action, dates); old → new value shown clearly | FE-1, DO-1 → BE-9 | Shows the 249 seeded rows plus new ones right after a validation. |
| DO-6 | `docs/security_checklist.md` (10 manual checks: roles, isolation via UI **and** API URL, org-only events, validation rule, audit) + write `test_isolation.py` with M2 | BE-4 | Checklist run once on Day 2 afternoon. The pytest file is green. |
| DO-7 | `Admin` page: alert rules (+%, min volume, thresholds, capacity %), validation rules, categories → effect group, users list (activate/deactivate) | BE-9 | The admin changes the +30 % threshold, re-runs, and sees a different number of alerts. |
| DO-8 | Day 2 QA: run every flow with the 3 roles, keep `docs/bugs.md` (who, what, severity, owner) | Sync 3 | Every P0 bug has an owner. |
| DO-9 | README final: install/run commands **tested on a fresh clone**, demo accounts table, results table (from `metrics.json`), AI tools disclosure; proofread `model_card.md` | Day 3 12:00 | A newcomer can run the app from the README alone. |
| DO-10 | (P3) `Wall` page: big numbers per bank (next expected peak, open alerts), auto-refresh 60 s, dark theme | P0–P2 green | Readable from 3 meters. |
| DO-11 | Final checklist (§7) on a fresh clone | Day 3 14:00 | Every box is ticked. |

### Team — Demo & pitch (all 4 together, in the fixed sessions of §3)
| ID | Task | When | Done when |
|---|---|---|---|
| TM-1 | Demo story + exact demo event + `docs/demo_script.md` v1 (start from UNDERSTANDING §5) | Day 1 18:45 | Anyone can run the demo by reading it. |
| TM-2 | Pitch slides v1 (5–7 slides: problem, solution, live demo, model results, security, next steps) + first dry run | Day 2 18:45 | Pitch ≤ 3 min without the demo. |
| TM-3 | Final slides, screenshots, **backup video** recorded together | Day 3 13:00 | The video is in a shared folder (not in git if > 50 MB). |
| TM-4 | 3 timed rehearsals. Decide who says what and who clicks. | Day 3 14:00–16:00 | Demo + pitch fit the time slot with no surprise. |

---

## 3. Sync points

| When | Who | Length | Purpose |
|---|---|---|---|
| Day 1 09:00 | all | 45 min | Kickoff, contract, repo, setup on every laptop |
| Day 1 13:00 | all | 15 min | Show progress. **ML stub delivered.** Mocks done. |
| Day 1 18:00 | all | 45 min | **Merge + integration** on one laptop. Fix blockers. |
| Day 1 18:45 | all | 30 min | 🎤 **Team demo session 1**: demo story + script v1 (TM-1) |
| Day 2 09:00 | all | 10 min | Stand-up |
| Day 2 13:00 | all | 30 min | **First end-to-end journey** + bug list |
| Day 2 18:00 | all | 45 min | **Merge + full journey test.** P0 must pass. |
| Day 2 18:45 | all | 45 min | 🎤 **Team demo session 2**: slides v1 + dry run (TM-2) |
| Day 3 09:00 | all | 10 min | Stand-up. **Go/no-go for extras** (only if P0+P1 are green). |
| Day 3 12:00 | all | 10 min | **Feature freeze** |
| Day 3 13:00 | all | 60 min | 🎤 **Team demo session 3**: final slides, screenshots, backup video (TM-3) |
| Day 3 14:00 | all | 2 h | **Code freeze**, fresh-clone test, 🎤 3 rehearsals (TM-4) |
| Deadline − 1 h | M2 | – | **Tag `final`** |

Between syncs: post in the team chat when you open a PR, when you change something in the API contract (that needs **everyone's OK**), and when you're blocked for more than 30 minutes.

---

## 4. Priority order — always have something that works

Build in this order. Never start a lower level while a higher level is broken.

**P0 — minimum demo (must work by Day 2 evening)**
1. Login with the 3 roles. Bank isolation enforced in the API (403/404).
2. Dashboard: history + forecast (baseline is acceptable) on the same chart, for the user's scope.
3. Declare an event → rules give it a status → central admin approves → forecast re-run → event effect visible.
4. Alert fires with "Pic de volume attendu", priority, horizon, reason, suggested action.
5. Audit log shows create + approve.
6. Calendar list of events with their statuses.

**P1 — what wins points (Day 2 afternoon → Day 3 morning)**
7. LightGBM beats the baseline. Model-quality page with error, peak recall, false-alarm rate per horizon.
8. Uncertainty band on the chart + "estimated effect" explanations.
9. Filters (period, channel, category, bank for the central admin). FullCalendar view with status colors.
10. pytest isolation/validation/wording tests green. README + model card.

**P2 — strong extras (Day 3 morning)**
11. "If approved" scenario curve in the validation queue.
12. Replay mode: observed vs forecast on a past period + "unusual deviation" markers.
13. Admin page: thresholds, validation rules, categories.
14. Capacity % for the bank total ("92 % de la capacité nominale").

**P3 — nice to have (only after the Day 3 09:00 go/no-go)**
15. Gemini assistant (parse event → draft, "next expected peak?").
16. Wall-display page (auto-refresh).
17. Cloud Run deployment / Docker.
18. Mobile-friendly check, Ramadan backtest fold.

**Fallback switches (so the demo never breaks):**
- `FORECAST_MODEL=baseline` in `.env` → the API serves baseline + uplift (event effects still visible) if LightGBM breaks.
- `VITE_USE_MOCK=true` → the frontend works without the backend (last-resort demo).
- Backup video + screenshots in `docs/screenshots/`.

---

## 5. Main risks and how we avoid them

| # | Risk | Prevention / plan B |
|---|---|---|
| R1 | LightGBM doesn't beat the baseline | Ratio-to-level target, direct models, start with H168 (easiest to beat). The selection rule serves the baseline for any horizon where we lose, **and we say it honestly**. |
| R2 | Adding an event doesn't visibly change the forecast | Declared events go through the explicit uplift table (always visible). Test ML-7 on Day 2 morning. Choose a demo event with a big type effect (online ticketing ≈ +68 %). |
| R3 | Bank data leak (= failing criterion 6) | One `scope.py` used everywhere + pytest tests + M4's manual checklist. Never filter only in the frontend. |
| R4 | Frontend waits for the backend | The API contract is frozen on Day 1 and mocks are ready by Day 1 13:00. |
| R5 | Backend waits for the ML | The ML stub with the final signature is delivered by Day 1 13:00. |
| R6 | Integration chaos on the last day | Merges at every sync (3 per day). Full journey test every evening. Feature freeze Day 3 12:00. |
| R7 | Timezone / date bugs | Always `+01:00` ISO strings, one helper `to_iso()` in backend and frontend. Never use the browser's local time for logic. |
| R8 | Accent / encoding bugs | ASCII codes in the DB, French labels only in `i18n/fr.js`. Read CSVs with `encoding="utf-8"`. |
| R9 | Install fails on someone's laptop / demo laptop dies | `requirements.txt` with pinned versions. Install tested on 2 laptops on Day 1. Committed model artifacts (no retraining needed). Backup video. |
| R10 | Scope creep (AI assistant eats Day 2) | The AI is P3, behind the Day 3 go/no-go. |
| R11 | Wording mistake ("surcharge") | `test_alert_wording.py` + one `fr.js` label file. M4 proofreads every UI string. |
| R12 | A member is sick/stuck | Each folder has a backup: ML ↔ M2, backend ↔ M1, frontend ↔ M4. Anyone blocked 30 min asks in chat. |

---

## 6. Git rules (4 people)

1. **`main` is always runnable.** No direct pushes to `main`. Branch protection: PR required.
2. **Branch names**: `<area>/<short-desc>`, e.g. `ml/clean`, `be/events-validation`, `fe/dashboard-chart`, `docs/readme`. Short-lived (≤ half a day).
3. **Before you start**: `git checkout main && git pull`, then `git checkout -b <branch>`. **Before your PR**: `git pull origin main` into your branch, run it, then push.
4. **Pull requests**: small, one topic, with a one-line "how to test". **M2 merges** all PRs (M1 is the backup merger). The owner of a folder must agree to PRs that touch it.
5. **No conflicts by design**: everyone works in their own folder (§ owner table). **Shared files** (`requirements.txt`, `frontend/package.json`, `CLAUDE.md`, the API contract in `ARCHITECTURE.md` §7, `.env.example`) only change in a separate small PR, announced in chat.
6. **Never commit**: `.env`, `backend/app.db`, `data/processed/`, `node_modules/`, `.venv/`, videos. They are in `.gitignore`. **Do commit** `ml/artifacts/` (small model files) so judges can run without training.
7. **Commit messages**: `area: what changed` (e.g. `be: add approve/reject endpoints`).
8. **Tags**: `rc1` at code freeze. **`final`** on the last commit before the deadline:
   ```
   git tag -a final -m "DevFest 2026 final submission"
   git push origin final
   ```
   If a fix comes after: `git tag -d final && git push origin :refs/tags/final`, then tag again (only **before** the deadline).

---

## 7. Final checklist (from the submission rules)

**Repository**
- [ ] Public Git repository, accessible to the judges (test in a private browser window).
- [ ] Contains: source code, forecasting solution (`ml/`), web dashboard (`frontend/`), all config files (`requirements.txt`, `package.json`, `.env.example`).
- [ ] Last commit tagged **`final`** before the deadline, and the tag is visible on GitHub.
- [ ] Synthetic dataset only. No personal data, no card numbers (PAN), no individual transactions.

**README.md**
- [ ] Team name and members.
- [ ] Repository URL. Deployed app URL (if any).
- [ ] Install and run commands (tested on a fresh clone).
- [ ] Demo accounts (role, bank) and how to reproduce the demo.
- [ ] Architecture overview (diagram + link to ARCHITECTURE.md).
- [ ] Forecasting approach and technologies used.
- [ ] **AI tools disclosure**: every AI tool and model used during development (e.g. Claude Code with Claude Opus 5.5, plus Gemini if the assistant is built), and what they were used for.

**Documentation (Feature 7)**
- [ ] Architecture, data (DATA_NOTES), modeling choices, **conditions of use** (estimates only, no automated decisions, synthetic data).
- [ ] **Evaluation protocol**: split dates, baseline, metrics, results table for +1h / +24h / +168h.
- [ ] **Known model limits** (ARCHITECTURE §10).

**Demo**
- [ ] `docs/demo_script.md` final, timed.
- [ ] Shows: forecasts +1h, +24h, +7 days · peak detection · configurable alerts · event calendar incl. declared events · roles with isolated data for 2 banks · validation · audit · observed vs forecast.
- [ ] Rehearsed 3 times. Backup video + screenshots ready.
- [ ] Pitch slides: business value, feasibility, next steps.
