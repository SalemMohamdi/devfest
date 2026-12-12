# ARCHITECTURE.md — Transaction Forecast (SATIM challenge)

> Based on [UNDERSTANDING.md](UNDERSTANDING.md) (the rules) and [DATA_NOTES.md](DATA_NOTES.md) (the data traps).
> Goal: **simple enough for 4 people to finish in 3 days**, and strong on the scoring criteria.

---

## 0. Assumptions (defaults, change them here if wrong)

| Topic | Default chosen |
|---|---|
| Team | **M1** = data/ML (Python, pandas). **M2** = backend (Python API + DB). **M3** = frontend core screens (React). **M4** = frontend #2 (admin/ops pages), UI wording, QA, README. **Demo & pitch = whole team together.** |
| Stack | **Python 3.11 + FastAPI + SQLite + LightGBM** · **React (Vite, JavaScript) + Mantine UI + Recharts + FullCalendar** |
| Timing | 3 working days (~10 h each). Deadline = end of Day 3 afternoon. Code freeze 3 hours before. |
| Machines | Python 3.10+ and Node 18+ on every laptop. Plain commands, or Docker (one command, see README). |
| Deployment | **Docker Compose on one machine**: one container, FastAPI serves the API and the built website. The same image could run on Google Cloud Run later (not done). |
| AI assistant | Optional Gemini or Groq integration for the synthetic demo. |
| Git | One GitHub repo, short-lived feature branches, pull requests, one person merges. |
| Language | **UI in French** (data and jury are French-speaking; we show `confirmé`, `pic de volume attendu`). **Code, API and docs in English.** |

---

## 1. The big picture

### 1.1 Components

```mermaid
flowchart LR
    subgraph Browser["Browser — React app (frontend/)"]
        LOGIN[Login<br/>demo accounts]
        DASH[Dashboard<br/>history + forecast + band<br/>+1h / +24h / +7d cards]
        CAL[Event calendar<br/>+ declare event]
        VAL[Validation queue]
        ALR[Alerts]
        MQ[Model quality]
        ADM[Admin: users, rules,<br/>thresholds, audit log]
        WALL[Wall display<br/>optional]
    end

    subgraph API["FastAPI backend (backend/app)"]
        AUTH[Auth JWT<br/>+ role/bank scope]
        EVT[Events service<br/>validation rules]
        FC[Forecast service]
        AL[Alert engine]
        AUD[Audit service<br/>append-only]
        AI[Assistant<br/>optional, read-only + drafts]
    end

    subgraph ML["ml/ (Python package)"]
        CLEAN[clean.py]
        FEAT[features.py<br/>events.py]
        TRAIN[train.py<br/>evaluate.py]
        PRED[predict.py]
        ART[(artifacts/<br/>models + metrics.json)]
    end

    DB[(SQLite app.db<br/>banks, users, transactions,<br/>events, audit_log, alerts,<br/>forecast runs, rules)]
    CSV[(data/raw CSVs)]
    PROVIDER[[Gemini or Groq API<br/>optional]]

    Browser -- "REST /api (JSON, JWT)" --> AUTH
    AUTH --> EVT & FC & AL & AUD & AI
    EVT --> AUD
    EVT -- "event approved → re-run" --> FC
    FC --> PRED
    PRED --> ART
    FC --> AL
    AL --> AUD
    API <--> DB
    CSV -- "seed.py (once)" --> DB
    CSV -- "clean.py" --> TRAIN
    TRAIN --> ART
    AI -. "synthetic questions and scoped catalog" .-> PROVIDER
```

Same thing as ASCII, for the terminal:

```
 ┌──────────── React app (Vite, :5173) ────────────┐
 │ Login · Dashboard · Calendar · Declare · Alerts │
 │ Validation · Model quality · Admin · Audit      │
 └───────────────────────┬─────────────────────────┘
                         │  /api/*  JSON + JWT
 ┌───────────────────────▼─────────────────────────┐
 │ FastAPI (:8000)                                 │
 │  auth+scope ─ events+validation ─ audit         │
 │  forecast service ─ alert engine ─ (assistant)  │
 └──────┬──────────────────────┬───────────────────┘
        │ SQLAlchemy           │ import
 ┌──────▼──────┐        ┌──────▼───────────────────┐
 │ SQLite      │        │ ml/  clean → features →  │
 │ app.db      │        │ train/evaluate → predict │
 └──────▲──────┘        │ artifacts/*.txt, json    │
        │ seed.py       └──────▲───────────────────┘
 ┌──────┴──────────────────────┴───┐
 │ data/raw/*.csv (student pack)   │
 └─────────────────────────────────┘
```

### 1.2 How a request flows (the demo journey)

1. Bank user declares an event → `POST /api/events` → the **validation rules** decide the status (`en_attente`, or published) → written to `events` + `audit_log`.
2. Central admin approves → `POST /api/events/{id}/approve` → audit entry → **forecast re-run** for that bank.
3. Forecast service builds features (history + events allowed for that bank) → `ml.predict` → stores a **forecast run** (points + bands).
4. Alert engine compares the forecast with the thresholds → creates **alerts** ("Pic de volume attendu …") → audit entry.
5. Dashboard reads `/api/forecasts` and `/api/alerts`, and shows the event's **estimated effect** ("+38 %, range +20 % to +55 %").

### 1.3 Technology choices — what we picked, why, and what we rejected

| Piece | Choice | Why | Rejected (and why) |
|---|---|---|---|
| Backend language | **Python** | The ML is in Python. One language for API + ML means no bridge. M1 and M2 can help each other. | Node/Express (would need a Python ML microservice next to it) |
| API framework | **FastAPI** | Very little code. Pydantic validates inputs. **Swagger at `/docs` is our live API contract.** | Django (heavy, admin/ORM setup takes time), Flask (no built-in validation/docs) |
| Database | **SQLite** via **SQLAlchemy 2** | No install, one file, enough for 392k rows. SQLAlchemy lets us switch to PostgreSQL later ("evolution potential"). | PostgreSQL (setup on 4 laptops, Docker needed), MongoDB (relational data, joins on bank/user) |
| Auth | **JWT bearer tokens** (PyJWT) + **bcrypt** passwords | Simple, stateless, easy to test with curl. | Keycloak/OAuth (a day of setup), sessions/cookies (CORS pain in dev) |
| ML model | **LightGBM** (one global model for all 25 bank×channel series) | Fast (training in seconds to minutes on a laptop), handles missing values, mixes time + event features, gives **feature importance** (explainability). | Prophet/ARIMA per series (25 models, weak on hourly multi-seasonality + many overlapping events), LSTM/Transformers (slow to tune, hard to explain, risky in 3 days) |
| Baseline | **Seasonal naive** = same hour last week (lag 168 h) | The standard honest baseline for hourly data with a weekly cycle. Simple to explain. | Mean/last value (too weak, the "win" would not be credible) |
| Uncertainty | **Empirical residual quantiles** (split-conformal style) per horizon × channel | 20 lines of code, honest, and coverage can be checked on the test set. | 3 extra quantile models per horizon (9 models, slower). This is our upgrade path if time allows. |
| Frontend | **React + Vite**, **JavaScript** | Team knows React. Vite starts instantly. | Next.js (SSR not needed), TypeScript (adds friction for a beginner; we keep one `api.js` file as the typed contract instead), Angular/Vue (team skills) |
| UI kit | **Mantine** | Ready-made tables, forms, date pickers, notifications, badges. Looks professional with no CSS work. | Tailwind (more hand-made UI), MUI (heavier), plain CSS (slow) |
| Charts | **Recharts** | `ComposedChart` = observed line + forecast line + **shaded band** in one component. | Chart.js (bands are harder), D3 (too low-level) |
| Calendar | **FullCalendar** (month + list views) | A good-looking calendar in 30 lines, colors per status. | Writing our own grid |
| Mobile | **Responsive web pages** (Mantine is responsive) | No second codebase. | Flutter/Android app (separate project, no time) |
| AI (optional) | **Gemini or Groq** via HTTPX, selected with `ASSISTANT_PROVIDER` in `.env` | Structured intent and event-draft fields. FastAPI resolves them against platform data. | A local LLM or model-controlled writes |
| Hosting | **Docker Compose** (1 container: FastAPI serves the built React files) | One command, one URL, no account needed. Portable to Cloud Run. | Kubernetes, separate frontend hosting |
| Background jobs | **None**: forecasts run on request (≈ 4,200 points in < 1 s) | Fewer moving parts. | Celery/Redis/Kafka (overkill) |

---

## 2. Repository folder structure

One Python environment at the repo root (backend imports `ml` directly). One Node project in `frontend/`.

```
transaction-forecast/
├── README.md                 # setup, run, demo accounts, architecture summary, AI disclosure
├── UNDERSTANDING.md  DATA_NOTES.md  ARCHITECTURE.md  CLAUDE.md
├── Dockerfile  docker-compose.yml  .dockerignore   # one-command demo (README, Option A)
├── requirements.txt          # API, forecasting and test dependencies
├── .env.example              # JWT_SECRET, AS_OF, DEMO_PASSWORD, ASSISTANT_PROVIDER, provider keys and models
├── data/
│   ├── raw/                  # the 7 student-pack CSVs + data_dictionary.md (committed, read-only)
│   └── processed/            # clean parquet files (git-ignored, produced by ml/clean.py)
├── eda/                      # Step 2 scripts (01_profile … 04_event_effects)
├── ml/                       # OWNER: M1
│   ├── config.py             # dates of the split, horizons, thresholds, paths
│   ├── clean.py              # dedupe, gaps → NaN, drop pre-launch, write parquet
│   ├── events.py             # event → "effect group" mapping, status weights, hourly event matrix
│   ├── features.py           # time features, lags (by min_lag), level, event features
│   ├── train.py              # trains H1 / H24 / H168 models + residual quantiles
│   ├── evaluate.py           # backtest: baseline vs model, peaks, false alarms, coverage → metrics.json
│   ├── predict.py            # predict(history_df, events_df, as_of, bank_ids) → DataFrame of points
│   ├── uplift.py             # declared-event effect table (learned from history)
│   └── artifacts/            # model_h1.txt, model_h24.txt, model_h168.txt, quantiles.json, uplift.json, metrics.json (committed)
├── backend/                  # OWNER: M2
│   ├── app/
│   │   ├── main.py           # FastAPI app, CORS, routers, serves frontend/dist in prod
│   │   ├── config.py         # settings from .env
│   │   ├── db.py             # engine, session
│   │   ├── models.py         # SQLAlchemy tables (§6)
│   │   ├── schemas.py        # Pydantic request/response models = API contract (§7)
│   │   ├── security.py       # hashing, JWT, get_current_user, require_role
│   │   ├── scope.py          # allowed_bank_ids(user), can_see_event(user, event)  ← ONLY place for isolation rules
│   │   ├── timeutil.py       # to_iso(), parse_iso(): always +01:00
│   │   ├── routers/          # auth, meta, history, forecasts, events, alerts, admin, audit, model, assistant
│   │   └── services/         # validation.py, audit.py, forecasting.py, catboost_forecast.py, alerts.py, advisor.py, deviations.py, assistant_*.py
│   ├── scripts/seed.py       # CSV → app.db (banks, users + demo passwords, transactions, events, audit log)
│   └── tests/                # test_isolation.py, test_validation.py, test_alert_wording.py, test_audit.py
├── frontend/                 # OWNER: M3 (core screens) + M4 (mocks, fr.js, Alerts/Audit/Admin/Wall pages)
│   ├── package.json  vite.config.js   # proxy /api → http://localhost:8000
│   └── src/
│       ├── api/client.js     # ONE function per endpoint; VITE_USE_MOCK=true → returns src/api/mock/*.json
│       ├── api/mock/         # example responses copied from §7 (lets M3 work before the backend exists)
│       ├── auth/AuthContext.jsx
│       ├── i18n/fr.js        # labels: statuses with accents, "Pic de volume attendu", etc.
│       ├── utils/time.js     # ISO +01:00 formatting/parsing (never browser local time)
│       ├── components/       # Layout, Filters, ForecastChart, HorizonCards, EventForm, EventBadge, AlertCard, MetricTable
│       └── pages/            # Login, Dashboard, Calendar, DeclareEvent, Validation, Alerts, ModelQuality, Admin, Audit, Wall, Assistant
└── docs/
    ├── demo_script.md        # minute-by-minute demo (OWNER: whole team, written together)
    ├── model_card.md         # protocol, metrics, known limits (OWNER: M1, proofread by M4)
    ├── security_checklist.md # manual isolation/validation/audit checks (OWNER: M4)
    ├── bugs.md               # QA bug list (OWNER: M4)
    ├── team/                 # PLAN.md, TASKS.md, SUBMISSION_CHECKLIST.md (internal)
    ├── slides/               # pitch slides (OWNER: whole team)
    └── screenshots/          # backup if the live demo fails
```

**Ownership rule:** each folder has one owner who merges changes to it. Others open pull requests or ask.

---

## 3. Forecasting approach

### 3.1 Words used below
- **Series** = one bank × one channel (5 × 5 = **25 series**). Bank totals and the national total are **sums** of series.
- **Origin / `as_of`** = the moment "now" from which we forecast. Data ends at `2026-10-31T23:00+01:00`, so the **demo clock** defaults to that time. It can be moved back in time for **replay** (then we can compare with observed volumes).
- **Lead** = how many hours ahead (1 … 168).
- **Normal level `N(t)`** = average of the same hour-of-week over the last 4 weeks (lags 168, 336, 504, 672 h). It is known in advance for all leads ≤ 168 h. It is our "usual level" for peaks and %-increase.

### 3.2 Data preparation (`ml/clean.py`)
1. Drop the 196 duplicate rows.
2. Feed gaps (empty rows) → keep as `NaN`. Never 0. They are excluded from training targets and metrics. LightGBM handles NaN in features.
3. No row before `launch_<CHANNEL>`. Forecasts before launch = **no value** (API returns nothing for that series).
4. Training mask: also exclude `maintenance` / `incident_baisse` label hours from the **training target**, so the model doesn't learn fake drops. They stay in the evaluation as "known unusual periods".
5. Output `data/processed/tx_clean.parquet`.

### 3.3 Baseline
**Seasonal naive**: `ŷ(t) = y(t − 168 h)` (same hour, last week). If that value is missing (gap), use `t − 336 h`. It covers all horizons ≤ 168 h directly.

### 3.4 ML model: 3 "direct" LightGBM models, one per horizon bucket

Instead of predicting hour by hour and feeding predictions back in ("recursive", error piles up), we train **3 direct models**. Each model only uses lags that are already known at the origin for its bucket:

| Model | Used for leads | Allowed lags (min_lag) | Extra lag features |
|---|---|---|---|
| **H1** | 1 h | ≥ 1 h | lag 1, 2, 3, 24, 168 · ratio "last 3 h vs same 3 h last week" |
| **H24** | 2 – 24 h | ≥ 24 h | lag 24, 48, 168 · ratio "last 24 h vs same day last week" |
| **H168** | 25 – 168 h | ≥ 168 h | lag 168, 336 |

All three use the **same code** (`build_features(df, min_lag)`). The 7-day curve is stitched: lead 1 from H1, leads 2–24 from H24, leads 25–168 from H168.

**Target** (handles the growth trend, trap #4): `target = log1p(y) − log1p(N)`. This is "how many % above or below the normal level". The forecast is `ŷ = expm1(log1p(N) + prediction)`, clipped at ≥ 0. Trees cannot extrapolate raw growth, but they can predict a *ratio* to a level that already includes the growth.

**Features (all models):**
- Time: hour, day of week, hour × day-of-week (trees learn it), **is_friday**, day of month, days to/from the month's 20th (pay period).
- Series: `bank_id`, `channel` (categorical), `log1p(N)`.
- Calendar events → one column per **effect group** (§3.6). Value = status weight × channel match × regional weight.

**Declared bank events** are **not** model features. There are too few of them (50) for the model to learn 7 types reliably. They go through a separate, explainable **uplift table** (§3.6). Their windows are excluded from the training target, so the model doesn't learn them as noise.

### 3.5 Train / test split (by time, never random)

```
2025-01-01 ──────────────── 2026-04-30 │ 2026-05-01 ─ 2026-06-30 │ 2026-07-01 ──────── 2026-10-31
            TRAIN                      │ VALIDATION              │ TEST (4 months, never touched
                                       │ (early stopping +       │  until the final evaluation)
                                       │  residual quantiles)    │
```
- Test = Jul–Oct 2026: summer, Mawlid (Aug 25), school start, 4 pay periods, and many labels. It is the **closest period to the jury's November**.
- After evaluation: **retrain on everything ≤ 2026-10-31** → final models in `ml/artifacts/` for the November forecast and the demo.
- Optional 2nd fold (if time): test = Feb–Mar 2026 (**Ramadan + Eid al-Fitr**), trained on data before Feb 2026. This shows how the model behaves on the hardest period.
- Known limit to document: only **one** previous Ramadan/Eid in history (2025).

### 3.6 Events → forecast

**Effect groups** (`ml/events.py`). Categories alone are not enough, because Eid day (volume **drops**) and pre-Eid (volume **rises**) share the category `fête religieuse`. So we map each event to a group with simple rules on category + title keywords:

| Group | From |
|---|---|
| `ramadan` | category Ramadan |
| `pre_eid` | title starts with "Pré-Aïd" |
| `eid_day` | title starts with "Aïd" |
| `religious_minor` | other `fête religieuse` (Mawlid, Achoura, Mouharram, lunar entries) |
| `public_holiday` | `jour férié national` |
| `pay_period` / `pensions` | `salaires/pensions/prestations` (by title: "Paie" vs "Pensions") |
| `school_start`, `sport`, `commercial_sale`, `tourism`, `admin_deadline` | one per remaining category |

An admin-created event with a **new category** is mapped by the admin to one of these groups (one dropdown in the category admin page).

**How each status counts:**

| Source | Status | Effect in the main forecast | Shown in calendar | Shown as "scenario" |
|---|---|---|---|---|
| Calendar | `confirmé` | ✅ weight = 1 | ✅ solid color | – |
| Calendar | `estimé` | ✅ weight = `confidence_level` (0.68–0.90), and the band is widened | ✅ striped / "estimé" badge | – |
| Calendar | `proposé` | ❌ not in main forecast | ✅ dashed / "proposé" badge | ✅ |
| Declared | `approuvé` + `publié_immédiatement` / `soumis_validation` | ✅ on the **declaring bank's** series (concerned channels only) | ✅ to everyone (public) | – |
| Declared | `approuvé` + `organisation_uniquement` | ✅ on the declaring bank's series only | ✅ **only to that bank** (+ central admin, marked "confidentiel") | – |
| Declared | `en_attente` | ❌ | ✅ only to the declaring bank + validators, "en attente" badge | ✅ "if approved: +X %" |
| Declared | `rejeté` | ❌ **never** | only to the declaring bank, "rejeté" badge | ❌ |

- **Scenario** = `GET /api/forecasts?...&scenario=true` returns a second curve that also includes pending/proposed events. In Validation, the approval preview compares the current forecast with approval of one selected declaration on its affected channels.
- **Declared-event uplift** (`ml/uplift.py`): factor = median measured lift of **approved** past declared events of the same `event_type` (from DATA_NOTES: ticketing ≈ 1.68, AADL ≈ 1.50, subscription ≈ 1.35, bills/promo ≈ 1.14, digital launch ≈ 1.06, **maintenance ≈ 0.30**). The 25 %–75 % range of that lift becomes the effect range. Unknown type → fallback by `declared_impact`. The factor is applied to the concerned channels during the event window. It is capped (0.2 – 2.5). The live release also uses category-specific factors for the twelve hours before and after the event when the synthetic history supports them.
- **Explainability**: for every event touching the forecast window, we compute **forecast with vs without the event** (we run predict twice). We show "Effet estimé : +38 % (fourchette +20 % à +55 %) — estimation, pas une certitude". This works the same way for ML-feature events and uplift events.

### 3.7 Uncertainty range
On the validation period, compute the errors in log-ratio space for each `horizon bucket × channel`, and keep their **10th and 90th percentiles** (`q10`, `q90`). Band: `lo = ŷ·e^{q10}`, `hi = ŷ·e^{q90}` → an **80 % interval**. For `estimé` events, the band is widened by `(1 − confidence)`. We **check coverage** on the test set (target ≈ 80 %) and show it on the Model page.

### 3.8 Peaks, deviations and metrics

- **Expected peak (forecast)**: `ŷ ≥ N × (1 + p)` with `p` = configurable % (default **+30 %**) **and** `ŷ ≥ min_volume` (default 100 tx/h, so we don't alert at 4 a.m. on +30 % of 20 transactions), **or** `ŷ ≥ absolute threshold` (per bank × channel, set by the admin).
- **Observed peak (truth for metrics)**: same rule applied to the observed `y`.
- **Unusual deviation** (on history/replay): observed outside the 80 % band by more than 20 % → flagged "écart inhabituel" (up or down) on the chart. Checked against the `incident_baisse`, `maintenance` and `pic_inexpliqué` labels.

**Metrics (`ml/evaluate.py` → `metrics.json`, shown on the Model page):**

| Metric | Meaning | Per |
|---|---|---|
| **MAE** | mean absolute error in transactions/hour | horizon (+1h, +24h, +168h) × model (baseline, LightGBM) × channel |
| **WAPE** | Σ\|error\| / Σ actual: a % error that works with GUICHET zeros (MAPE does not) | same |
| **Peak recall** ("détection des pics") | share of observed peak hours that we forecast as peaks | horizon |
| **False-alarm rate** | share of forecast peak hours that were **not** observed peaks (= 1 − precision) | horizon |
| **Interval coverage** | share of observed values inside the 80 % band | horizon |
| **Label check** | share of `pic_événement` windows with ≥ 1 forecast peak hour; behavior in maintenance/incident windows | label type |

We keep LightGBM **only if** it beats the baseline on test WAPE for each horizon. Otherwise the API serves the baseline for that horizon (the rule "keep the best on a separate test set" is respected automatically and written into `metrics.json`).

---

## 4. Alerts

Generated on every forecast run (`services/alerts.py`), per bank × channel **and** per bank total:

- **Rules** (table `alert_rules`, edited by the central admin): `pct_increase` (default 30 %), `min_volume`, `abs_threshold` (per bank × channel, optional), `capacity_pct` (default 85 %, bank total vs `capacity_tx_per_hour`).
- Consecutive peak hours are grouped into **one alert** with `start`, `end`, `max ŷ`, `+% vs normal`.
- **Horizon** of the alert = lead of its first hour → `+1h`, `+24h` or `+7j`.
- **Priority**: `haute` if +60 % or more, or capacity ≥ 90 %, or (lead ≤ 24 h and ≥ +40 %). `moyenne` if +30 % or more. Otherwise `basse`.
- **Text**: title is **always** "Pic de volume attendu" (expected volume peak). The reason gives numbers + linked events ("+45 % vs niveau habituel, lié à : DEC_0051 Billetterie…"). When the capacity rule fires: "Prévision = 92 % de la capacité nominale (capacity_tx_per_hour)". **Never** "surcharge", "saturation" or "overload". A unit test checks this.
- **Suggested verification action** (by channel): GAB → "Vérifier l'approvisionnement en espèces des GAB". ECOMMERCE → "Vérifier la supervision de la passerelle e-commerce et l'astreinte". TPE → "Prévenir le support commerçants". MOBILE → "Vérifier la supervision de l'application mobile". GUICHET → "Prévoir le renfort des agences". Capacity → "Vérifier la marge de capacité avec l'équipe infrastructure".
- **Human control**: alerts have a status `nouvelle → prise_en_compte` (acknowledged by a person, with a comment, audited). The system never acts by itself.
- A new run marks the previous run's open alerts for the same scope as `remplacée` (superseded), so alerts don't pile up.

---

## 5. Roles, bank isolation, validation, audit

### 5.1 Permissions

| Action | Central admin | Bank admin | Bank user |
|---|---|---|---|
| See forecasts / history / alerts | all banks + **consolidated** total | **own bank only** | **own bank only** |
| See calendar events (central) | all | all | all |
| See declared events | all (org-only ones marked "confidentiel") | public ones + **all of own bank** | public ones + **all of own bank** |
| Declare an event | ✅ (creates calendar events directly) | ✅ for own bank | ✅ for own bank |
| Approve / reject `soumis_validation` | ✅ | ❌ | ❌ |
| Approve own bank's `organisation_uniquement` | ✅ | ✅ (own bank only) | ❌ |
| Edit own event before validation | ✅ | ✅ (own bank) | ✅ (own events) |
| Manage users, categories, validation rules, alert thresholds | ✅ | ❌ | ❌ |
| Acknowledge alerts | ✅ | ✅ own bank | ✅ own bank |
| Read audit log | all | own bank's entities | ❌ (sees the history of their own events only) |

### 5.2 How isolation is enforced (server side, one place)
- Every endpoint gets `user = Depends(get_current_user)`.
- `scope.allowed_bank_ids(user)` → central: all 5 banks. Bank roles: `[user.bank_id]`.
- Any `bank_id` query parameter **outside** that list → **403**. No `bank_id` → we use the allowed list (a bank user automatically gets only their own bank).
- `scope.can_see_event(user, event)` is the **only** visibility function. Every events query uses it (list, detail, calendar, scenario, assistant context). An invisible event returns **404** (we don't reveal that it exists).
- The forecast for bank X is built only with events that bank X can see. So the **numbers** can't leak another bank's org-only event either.
- `tests/test_isolation.py` (pytest): log in as BNK_02 user → `GET /api/forecasts?bank_id=BNK_01` = 403. `GET /api/events/DEC_0004` (BNK_01 org-only) = 404. The BNK_01 org-only event is absent from `GET /api/events`. Audit as a bank user = 403.

### 5.3 Validation rules (table `validation_rules`, editable by the central admin)
Default rules (match what we see in the data, see DATA_NOTES §6):

| Declared by | Visibility chosen | Impact | Result |
|---|---|---|---|
| bank user or bank admin | `organisation_uniquement` | any | bank admin: `approuvé` at once. Bank user: `en_attente` → own bank admin validates. |
| bank admin | `publié_immédiatement` | faible / moyen | `approuvé` at once (published) |
| bank user | `publié_immédiatement` | faible | `approuvé` at once (published) |
| anyone | `publié_immédiatement` | above the allowed level | **forced to** `soumis_validation` → `en_attente` |
| anyone | `soumis_validation` | any | `en_attente` → central admin validates |
| central admin | (calendar event) | any | stored with the chosen status `confirmé` / `estimé` / `proposé` |

So a declared event **never changes the shared calendar without control**: high-impact events always need validation.

### 5.4 Audit log (append-only)
- Table `audit_log` has the same columns as `event_audit_log.csv`, and is **seeded from it** (249 rows of history).
- Written by `services/audit.py` on: event `CREATE`, `UPDATE_DATES`, `UPDATE_IMPACT`, `UPDATE` (other fields), `APPROVE`, `REJECT`, `CONFIRM_LUNAR`; alert `ACK`; admin changes `RULE_UPDATE`, `USER_CREATE`; `FORECAST_RUN`; `ASSISTANT_DRAFT`.
- **No API to edit or delete** audit rows.

---

## 6. Data model (SQLite tables)

Statuses are stored as **ASCII codes**. The UI shows French labels with accents (DATA_NOTES trap #12).

| Table | Key columns |
|---|---|
| `banks` | bank_id PK, name, type, capacity_tx_per_hour, weight_centre/ouest/est/sud, launch_tpe/gab/ecommerce/mobile/guichet |
| `users` | user_id PK, role (`central_admin`/`bank_admin`/`bank_user`), bank_id FK null, full_name, email, password_hash, active |
| `transactions_hourly` | ts, bank_id, channel, tx_count (null = gap), approved_count, declined_count, amount_dzd · UNIQUE(ts, bank_id, channel) |
| `event_categories` | code PK, label_fr, effect_group, source (`calendar`/`declared`) |
| `events` | **one table for both sources**: event_id PK (`CAL_xxxx` / `DEC_xxxx`), source, bank_id (null for calendar), title, category, start, end, scope, channels (CSV), impact (`faible`/`moyen`/`eleve`), description, source_comment, status (`confirme`/`estime`/`propose`/`en_attente`/`approuve`/`rejete`), visibility (`public`/`publie_immediatement`/`soumis_validation`/`organisation_uniquement`), confidence, created_by, responsible_user, validated_by, validated_at, created_at, updated_at |
| `audit_log` | audit_id PK, entity_type, entity_id, action, actor_user_id, action_timestamp, field_changed, old_value, new_value, comment |
| `validation_rules` | id, role, visibility, max_impact_auto, result |
| `alert_rules` | id, bank_id null (= default), channel null, pct_increase, min_volume, abs_threshold, capacity_pct |
| `forecast_runs` | run_id PK, as_of, created_at, created_by, bank_ids, model_version, scenario flag |
| `forecast_points` | run_id, bank_id, channel, ts, lead, yhat, lo, hi, baseline, normal, is_peak |
| `alerts` | alert_id PK, run_id, bank_id, channel (null = bank total), start, end, horizon, priority, title, reason, suggested_action, pct_vs_normal, capacity_pct null, linked_event_ids, status, ack_by, ack_at, ack_comment |

Time is stored as ISO 8601 text with `+01:00` (sortable, no timezone surprises). The API always returns `YYYY-MM-DDTHH:MM:SS+01:00`.

---

## 7. API contract (backend ⇄ frontend)

**Base URL** `/api` · JSON · auth header `Authorization: Bearer <token>` on every route except login · times in ISO 8601 `+01:00` · errors `{"detail": "message"}` with 400 / 401 / 403 / 404 / 422.
Enums: `channel ∈ TPE|GAB|ECOMMERCE|MOBILE|GUICHET|ALL` · `role ∈ central_admin|bank_admin|bank_user` · statuses as in §6.
The live, exact version is FastAPI's **`/docs`** (Swagger). This section is the agreement the team builds against **from hour 1**. M3 copies the examples into `frontend/src/api/mock/`.

### 7.1 Auth & reference
| Method | Path | Who | Request | Response |
|---|---|---|---|---|
| POST | `/auth/login` | public | `{user_id, password}` | `{access_token, user:{user_id, role, bank_id, full_name}}` |
| GET | `/auth/me` | any | – | `user` |
| GET | `/auth/demo-accounts` | public (demo mode only) | – | `[{user_id, role, bank_id, full_name}]` (no passwords) |
| GET | `/meta` | any | – | `{as_of, channels[], categories[{code,label_fr,effect_group}], statuses{...}, impacts[], horizons:["1h","24h","168h"]}` |
| GET | `/banks` | any | – | banks the user may see: `[{bank_id, name, capacity_tx_per_hour, launches{...}}]` |

### 7.2 History & forecasts
| Method | Path | Who | Request | Response |
|---|---|---|---|---|
| GET | `/history` | any (scoped) | `?bank_id&channel=ALL&start&end&freq=hour\|day` | `{bank_id, channel, freq, points:[{ts, value}]}` (gaps = `null`) |
| POST | `/forecasts/run` | any (scoped) | `{bank_id?: "BNK_01", as_of?: ts}` | `{run_id, as_of, created_at, alerts_created, alerts:[alert]}` |
| GET | `/forecasts` | any (scoped) | `?bank_id&channel=ALL&horizon=168&as_of&scenario=false` | see below |
| GET | `/forecasts/summary` | any (scoped) | `?bank_id` | `{as_of, cards:[{horizon:"1h"\|"24h"\|"168h", yhat, lo, hi, normal, pct_vs_normal, next_peak:{ts, yhat}\|null}]}` |
| GET | `/forecasts/windows` | any (scoped, one bank) | `?category&channels=GAB,TPE&duration_hours&start?&bank_id?` | Smart Window Advisor, read-only: `{run_id, model, bank_id, mode:"reduction"\|"addition", factor, factor_lo, factor_hi, capacity_tx_per_hour, horizon_start, horizon_end, requested:window\|null, windows:[window ×3], note}`, `window = {start, end, volume, peak_channels, projected_peak, capacity_pct, peak_hours, rank, is_requested, change_pct, capacity_points}`. Category must be a declared one (422). Central admin must give `bank_id` (400). |

`GET /forecasts` response (`alert_series` = how many bank × channel series of the total reach the alert rule at that hour: the "Alertes prévues" dots of the replay chart; `is_peak` = the total itself reaches it):
```json
{
  "run_id": "RUN_0007", "as_of": "2026-10-31T23:00:00+01:00", "model": "lightgbm",
  "bank_id": "BNK_01", "channel": "ALL",
  "points": [
    {"ts": "2026-11-01T00:00:00+01:00", "lead": 1, "yhat": 5120, "lo": 4700, "hi": 5560,
     "baseline": 4980, "normal": 5010, "observed": null, "is_peak": false, "scenario_yhat": null,
     "alert_series": 0}
  ],
  "explanations": [
    {"event_id": "DEC_0051", "title": "Billetterie finale…", "status": "approuve",
     "effect_pct": 38.0, "effect_lo_pct": 20.0, "effect_hi_pct": 55.0,
     "start": "2026-11-05T10:00:00+01:00", "end": "2026-11-06T22:00:00+01:00",
     "note": "Effet estimé, pas une certitude"}
  ],
  "capacity_tx_per_hour": 21200
}
```
`observed` is filled when `as_of` is in the past (**replay mode**, to compare observed vs forecast).

### 7.3 Events
| Method | Path | Who | Request | Response |
|---|---|---|---|---|
| GET | `/events` | any (filtered by `can_see_event`) | `?start&end&source&category&channel&status&bank_id` | `[event]` |
| GET | `/events/{id}` | any (404 if not visible) | – | `event` |
| POST | `/events` | any | `{title, category, start, end, scope, channels[], impact, description, source_comment, visibility, confidence?, status?}`. `bank_id` comes from the user; `status` is only for the central admin (calendar) | `event` with the status decided by the rules + `{"rule_applied": "..."}` |
| PATCH | `/events/{id}` | owner before validation, central admin | partial fields | `event` (each changed field → audit row) |
| GET | `/events/{id}/approval-preview` | validator (see §5.1) | – | `{as_of, bank_id, channels, window, phases, fallback, points:[{ts, lead, yhat, scenario_yhat}]}` |
| GET | `/events/{id}/what-if` | users with access to the event and the bank forecast | `?action=remove\|move\|impact\|confirm&bank_id&start&impact` | `{as_of, bank_id, channels, scenario_period, fallback, points:[{ts, lead, yhat, scenario_yhat}]}` |
| POST | `/events/{id}/approve` | validator (see §5.1) | `{comment?}` | `event` (+ forecast re-run for that bank) |
| POST | `/events/{id}/reject` | validator | `{comment}` (required) | `event` |
| GET | `/events/pending` | validators | – | `[event]` the user is allowed to validate |
| GET | `/events/{id}/history` | anyone who sees the event | – | `[audit_entry]` |

The approval preview computes both curves at the demo clock using the same history and approved events. The second curve treats the selected declaration as approved at its declared impact. Volumes are summed across the event's channels with forecast coverage. `window` is the inclusive pair of scheduled event hours within the 168-hour horizon, or `null` outside it. `phases` provides inclusive hour pairs for `before`, `during` and `after` when the schedule or a forecast effect falls within that horizon. A preview can display a lead-up or follow-on effect even when the schedule falls outside the horizon. `fallback` signals that the historical baseline was used. The request is read-only.

The Calendar what-if compares one in-memory change at a time over the same 168-hour forecast. Removal and moving apply to approved declarations and to confirmed or estimated calendar events. Moving requires `start` and preserves the duration. Impact changes apply to confirmed or estimated calendar events and require `impact`. Confirmation applies to estimated or proposed calendar events. Declared events use the declaring bank. Shared calendar events use one accessible bank, defaulting to the user's bank or the first bank for central admins. `scenario_period` gives the simulated dates, with `null` for removal. The request is read-only. Both previews use the same CatBoost, LightGBM and seasonal fallback order as forecast runs.

`event` object:
```json
{"event_id": "DEC_0051", "source": "declared", "bank_id": "BNK_01", "title": "…", "category": "billetterie en ligne",
 "start": "…+01:00", "end": "…+01:00", "scope": "national", "channels": ["ECOMMERCE", "MOBILE"],
 "impact": "eleve", "description": "…", "source_comment": "…", "status": "en_attente",
 "visibility": "soumis_validation", "confidence": null, "created_by": "USR_B01_U01",
 "responsible_user": "USR_B01_U01", "validated_by": null, "validated_at": null,
 "created_at": "…", "updated_at": "…", "can_edit": true, "can_validate": false}
```

### 7.4 Alerts
| Method | Path | Who | Request | Response |
|---|---|---|---|---|
| GET | `/alerts` | any (scoped) | `?bank_id&status=nouvelle&priority&horizon` | `[alert]` |
| POST | `/alerts/{id}/ack` | any (scoped) | `{comment}` | `alert` |

`alert` object:
```json
{"alert_id": "ALR_0012", "run_id": "RUN_0007", "bank_id": "BNK_01", "channel": "ECOMMERCE",
 "start": "2026-11-05T10:00:00+01:00", "end": "2026-11-05T22:00:00+01:00", "horizon": "168h",
 "priority": "haute", "title": "Pic de volume attendu",
 "reason": "Prévision max 2 450 tx/h, +52 % vs niveau habituel ; lié à DEC_0051 (approuvé)",
 "suggested_action": "Vérifier la supervision de la passerelle e-commerce et l'astreinte",
 "pct_vs_normal": 52.0, "capacity_pct": null, "linked_event_ids": ["DEC_0051"],
 "status": "nouvelle", "ack_by": null, "ack_at": null, "ack_comment": null}
```

### 7.4b Pics inexpliqués (unexplained deviations)
| Method | Path | Who | Request | Response |
|---|---|---|---|---|
| GET | `/deviations` | any (scoped) | `?bank_id&status=a_traiter\|explique\|ignore` | `{window_start, window_end, model, spike_factor, drop_factor, min_volume, counts:{BNK_x:{a_traiter, explique, ignore}}, items:[deviation], note}` |
| POST | `/deviations/{id}/dismiss` | any (own bank; central: any) | `{comment}` (≥ 3 chars) | `deviation` with `status:"ignore"`, `review` (audited `DISMISS`; 409 if not `a_traiter`) |

`deviation = {deviation_id:"DEV_BNK_01_GAB_2026102620_H", bank_id, channel, direction:"hausse"|"baisse", start, end, hours, peak_ts, observed, yhat, lo, hi, ratio, gap_volume, status, linked_event_ids:[…], linked_events:[{event_id, title, status}], review:{actor_user_id, reviewed_at, comment}|null}`. Window = the forecast made at demo clock − 7 days vs observed up to the demo clock. Deviations are computed, not stored; only reviews are (`deviation_reviews`). "Déclarer la cause" uses the normal `POST /events`.

### 7.5 Admin, audit, model
| Method | Path | Who | Request / Response |
|---|---|---|---|
| GET/POST/PATCH | `/admin/users[/{id}]` | central admin | user CRUD (no delete: `active=false`) |
| GET/POST | `/admin/categories` | central admin | `{code, label_fr, effect_group, source}` |
| GET/PUT | `/admin/validation-rules` | central admin | `[rule]` |
| GET/PUT | `/admin/alert-rules` | central admin | `[alert_rule]` |
| GET | `/audit` | central admin; bank admin (own bank's entities) | `?entity_id&actor&action&start&end` → `[audit_entry]` |
| GET | `/model/metrics` | any | content of `metrics.json`: `{split:{train,val,test}, horizons:[{horizon, baseline:{mae,wape}, model:{mae,wape}, selected, coverage_80, peak_recall, false_alarm_rate}], by_channel:[…], labels:[…], feature_importance:[{feature, gain}]}` |

### 7.6 Optional
| Method | Path | Who | Notes |
|---|---|---|---|
| GET | `/assistant/status` | any signed-in user | `{status}` reports availability for the synthetic demo. |
| POST | `/assistant/parse-event` | any | `{text}` → `{draft: <event fields>, warnings[]}`. **Nothing is saved.** The user reviews it in the normal form, then calls `POST /events`. |
| POST | `/assistant/ask` | any (scoped) | `{question, bank_id?, channel?, reference?}` → grounded answer and sources, with structured forecast details, a draft or a scenario when relevant. |

The wall display (`/wall` in the web app) has no route of its own: it reuses the dashboard's data.

---

## 8. AI assistant (optional, Day 3) — guardrails
1. The selected provider receives the synthetic question, the Algiers demo clock and scoped platform references. FastAPI gathers forecast, alert and event evidence for the signed-in user.
2. The user edits and submits the draft through the existing declaration form. Normal validation rules apply, and submission records `ASSISTANT_DRAFT` in the audit log.
3. The assistant cites platform data for its answers. A missing reference or inadequate evidence produces a clarification or an unavailable response.
4. A user clicks **Comparer les prévisions** to run the existing read-only What-if routes for the event and their role. The pending approval preview accepts an optional simulated `impact`.
5. The Assistant page displays the selected provider and model. Configuration status checks `DEMO_MODE` and the selected provider’s API key.

---

## 9. Running it (target commands for the README)

```bash
python -m venv .venv && .venv\Scripts\activate          # Windows (source .venv/bin/activate on Mac/Linux)
pip install -r requirements.txt
python -m ml.clean && python -m ml.train && python -m ml.evaluate   # → ml/artifacts/
python -m backend.scripts.seed                           # → backend/app.db
uvicorn backend.app.main:app --reload --port 8000        # API + /docs
cd frontend && npm install && npm run dev                # http://localhost:5173
pytest backend/tests                                     # isolation, validation, wording, audit
```

---

## 10. Known limits (to copy into `docs/model_card.md`)
- Only ~22 months of history: one previous Ramadan/Eid at most, so the yearly effects are uncertain.
- Declared-event effects are learned from few examples (≈ 5 per type). They are **rough estimates**.
- Regional events are mapped to banks with indicative regional weights. There is no regional volume data.
- New channels (BNK_02 MOBILE, BNK_05 ECOMMERCE) have short histories and a ramp-up.
- Feed gaps are treated as missing. We do not forecast data-collection outages.
- No technical metrics (latency, errors), so we never claim an infrastructure will saturate. Capacity comparisons use only the nominal `capacity_tx_per_hour`.
