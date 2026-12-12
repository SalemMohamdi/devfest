# How the platform works today

This file describes the code **as it runs now**. It is not the target design: for that, see [ARCHITECTURE.md](../ARCHITECTURE.md).
Diagrams are written in [Mermaid](https://mermaid.js.org/). GitHub and VS Code (with a Mermaid extension) draw them.
Everything here was checked against the source files named in each section.

**Contents**
1. [Big picture](#1-big-picture)
2. [What is live](#2-what-is-live)
3. [One request, from click to database](#3-one-request-from-click-to-database)
4. [Bank isolation](#4-bank-isolation-scopepy)
5. [Event lifecycle and validation rules](#5-event-lifecycle-and-validation-rules)
6. [Forecast runs](#6-forecast-runs)
7. [Alert engine](#7-alert-engine)
8. [Demo story: declare → approve → new forecast](#8-demo-story-declare--approve--new-forecast)
9. [ML pipeline](#9-ml-pipeline)
10. [Database](#10-database)
11. [Frontend](#11-frontend)
12. [Time: always +01:00](#12-time-always-0100)
13. [Tests that guard all this](#13-tests-that-guard-all-this)

---

## 1. Big picture

```mermaid
flowchart LR
    subgraph Browser["Browser · React 18 + Vite (port 5173)"]
        Pages["Pages<br/>Dashboard · Calendar · Declare<br/>Validation · Alerts · Audit<br/>Pics inexpliqués · Assistant"]
        Client["api/client.js<br/>(the only file that calls the API)"]
        Mock[("api/mock/*.json")]
        Pages --> Client
        Client -. "VITE_USE_MOCK=true" .-> Mock
    end

    subgraph API["FastAPI (port 8000) · backend/app"]
        Sec["security.py<br/>JWT check → current user"]
        Scope["scope.py<br/>which banks / events<br/>this user may see"]
        Routers["routers/<br/>auth · meta · history · forecasts<br/>events · alerts · deviations · assistant<br/>admin · audit · model"]
        Services["services/<br/>validation · forecasting<br/>alerts · advisor · deviations<br/>assistant · audit"]
        Sec --> Routers
        Routers --> Scope
        Routers --> Services
    end

    DB[("SQLite<br/>backend/app.db")]
    ML["ml_catboost/ · ml/predict.py<br/>forecast()"]
    Metrics[("ml/artifacts/<br/>metrics.json")]

    Client -- "/api/* + Bearer token<br/>(Vite proxy → :8000)" --> Sec
    Services --> DB
    Services -- "per bank, only the events<br/>that bank may use" --> ML
    Routers -- "GET /model/metrics" --> Metrics
```

- The browser never talks to the database or to the ML code. Everything goes through the API.
- In development, Vite serves the React app on port 5173 and forwards every `/api/...` call to FastAPI on port 8000 ([vite.config.js](../frontend/vite.config.js)). So the browser sees a single address and there's no CORS problem.
- **With Docker** there is no Vite server: FastAPI serves the built website and the API from one address, http://localhost:8080 ([Dockerfile](../Dockerfile), [docker-compose.yml](../docker-compose.yml)). Reloading a page such as `/calendar` returns the app (`WebApp` in `main.py`); an unknown `/api/...` address stays a 404.
- **Mock mode** (`VITE_USE_MOCK=true`): `client.js` answers from the JSON files in `frontend/src/api/mock/` and never calls the API. It lets the frontend run without the backend. Filters are ignored and nothing is saved.
- `backend/app.db` is built by `python -m backend.scripts.seed` from the CSVs in `data/raw/`.

---

## 2. What is live

| Part | State today | Where |
|---|---|---|
| Login, 3 roles, JWT | **Live** | `security.py`, `routers/auth.py` |
| Bank isolation (403 / 404) | **Live**, tested route by route | `scope.py`, `tests/test_isolation.py` |
| History per bank × channel, feed gaps as `null` | **Live** | `routers/history.py` |
| Events: declare, edit, approve, reject, history | **Live** | `routers/events.py`, `services/validation.py` |
| Append-only audit log | **Live** | `services/audit.py`, `routers/audit.py` |
| Model chosen by `FORECAST_MODEL` | **`catboost`** in `.env.example` and Docker (team ensemble); falls back to `lightgbm`, then `baseline` | `services/catboost_forecast.py`, `ml_catboost/` |
| LightGBM models | **Live** at +1 h, +24 h and +168 h (`ml9_per_horizon_selection`), trained up to 2026-10-31 | `ml/predict.py`, `ml/artifacts/model_h*.txt` |
| Replay before the release date | **Live**: models trained only up to 2026-04-30 (`ml8_replay_to_2026_04_30`) | `ml/artifacts/replay/` |
| Calibrated 80 % bands | **Live** (`quantiles.json`): real coverage on the test set 82–83 % | `ml/calibrate_bands.py`, `ml/bands.py` |
| Event effect in the numbers, "si approuvé" curve, "Effet estimé" explanations | **Live** (BE-11): effects in the dashboard's event list, "si approuvé" comparison in the validation queue (FE-6) and the assistant | `services/forecasting.py`, `ml/uplift.py`, `EventEffects.jsx` |
| Forecast runs (168 h), cards, alerts | **Live** | `services/forecasting.py`, `services/alerts.py` |
| Smart Window Advisor (7b), Pics inexpliqués (7c) | **Live** | `services/advisor.py`, `services/deviations.py` |
| AI assistant (Gemini or Groq): answers from platform data, event drafts | **Optional**, needs an API key; never writes | `routers/assistant.py`, `ai-assistant/` |
| Pages: Login, Dashboard, Forecasts, Calendar, Declare, Validation, Alerts, Pics inexpliqués, Banks, Assistant, Audit, Model quality, Administration, Wall | **Live** | `frontend/src/pages/` |

**Safe fallback.** If the model files are missing or don't match their fingerprints, `ml/predict.py` serves "same hour last week + declared-event effects" and the run is labelled `seasonal_baseline_with_uplift`. If `ml/predict.py` itself fails, the backend uses its own baseline (`baseline_seasonal_naive`). The demo never breaks, and the label always says what really ran.

---

## 3. One request, from click to database

Example: a BNK_01 user opens the dashboard.

```mermaid
sequenceDiagram
    autonumber
    actor U as BNK_01 user
    participant P as Dashboard.jsx
    participant C as api/client.js
    participant S as security.py
    participant R as routers/forecasts.py
    participant Sc as scope.py
    participant F as services/forecasting.py
    participant DB as SQLite

    U->>P: opens "/"
    P->>C: getForecast({channel, horizon: 168})
    C->>S: GET /api/forecasts (Authorization: Bearer JWT)
    S->>S: verify signature + expiry (JWT_SECRET)
    S->>DB: reload user USR_B01_U01 (still active?)
    alt bad / expired token, or user deactivated
        S-->>C: 401
        C-->>P: clear token, go to /login
    end
    S->>R: current user
    R->>Sc: resolve_bank_ids(user, bank_id=None)
    Sc-->>R: ["BNK_01"] (bank roles: own bank only)
    R->>F: ensure_runs(BNK_01, as_of)
    F->>DB: latest run for BNK_01 at this as_of?
    opt no run yet
        F->>F: create_run (see section 6)
    end
    R->>DB: read forecast_points of that run (+ observed values in replay)
    R-->>C: {run_id, model, points[168], capacity_tx_per_hour}
    C-->>P: data → chart + cards
```

Points to remember:
- **The token is checked on every call, and the user is reloaded from the database.** Deactivating a user in the admin page blocks them at their next click, without waiting for the token to expire.
- **The frontend never decides what a user may see.** It doesn't even send `bank_id` for bank roles. If it did send another bank, the server would answer 403.
- **A test makes sure no route forgets the login check:** `test_isolation.py` reads the OpenAPI list of all protected routes and calls each one with no token and with a fake token. All of them must answer 401.

---

## 4. Bank isolation (`scope.py`)

All "who may see what" decisions live in **one file**, [backend/app/scope.py](../backend/app/scope.py). Routers call it and never re-implement it.

### 4.1 Which banks' numbers (`resolve_bank_ids`)

```mermaid
flowchart TD
    Q["Request with bank_id = ?"] --> A{"bank_id sent?"}
    A -- "no" --> B{"central admin?"}
    B -- "yes" --> ALL["ALL = sum of the 5 banks"]
    B -- "no" --> OWN["the user's own bank"]
    A -- "ALL" --> C{"central admin?"}
    C -- "yes" --> ALL
    C -- "no" --> F1["403 · consolidated total<br/>is for the central admin only"]
    A -- "BNK_x" --> D{"BNK_x in allowed_bank_ids(user)?"}
    D -- "yes" --> ONE["that bank"]
    D -- "no" --> F2["403 · bank_id outside your scope"]
```

`allowed_bank_ids(user)` is all 5 banks for `central_admin`, and only `[user.bank_id]` for `bank_admin` and `bank_user`.
This applies to `/history`, `/forecasts`, `/forecasts/summary`, `/forecasts/run` and `/alerts`.

### 4.2 Which events (`can_see_event`)

```mermaid
flowchart TD
    E["Event"] --> S{"source = calendar?"}
    S -- "yes" --> Y1["visible to everyone"]
    S -- "no (declared)" --> CA{"user is central admin?"}
    CA -- "yes" --> Y2["visible<br/>(org-only shown as 🔒 confidentiel)"]
    CA -- "no" --> OB{"event.bank_id = user.bank_id?"}
    OB -- "yes" --> Y3["visible<br/>(own bank: any status)"]
    OB -- "no" --> AP{"status = approuve AND<br/>visibility ≠ organisation_uniquement?"}
    AP -- "yes" --> Y4["visible"]
    AP -- "no" --> N["hidden<br/>→ absent from lists, 404 on /events/{id}"]
```

An invisible event gives **404, not 403**. A 403 would confirm that the event exists. Example from the seed: BNK_02's internal event `DEC_0026` doesn't exist as far as BNK_01 can tell.

### 4.3 Which events count in a bank's forecast (`_counting_events`)

[services/forecasting.py](../backend/app/services/forecasting.py) gives the model, **for each bank separately**, only:
- calendar events with status `confirme` or `estime`;
- declared events with status `approuve` **from that same bank**.

It never passes `rejete` events or another bank's declared events. `propose` and `en_attente` events are kept for the future "scenario" curve only. So one bank's private information can't move another bank's forecast.

---

## 5. Event lifecycle and validation rules

Two kinds of events share the `events` table:
- **Calendar events** (`CAL_xxxx`) are the shared national calendar (holidays, Ramadan, pay days…). Only the central admin creates them, with status `confirme`, `estime` or `propose`.
- **Declared events** (`DEC_xxxx`) are declared by a bank for its own customers (online ticketing, AADL tranche, maintenance…). Their status is **never chosen by the client**. The server computes it.

### 5.1 How the server picks the status of a new declared event

[services/validation.py](../backend/app/services/validation.py) `decide(role, visibility, impact)` reads the `validation_rules` table. These are the values seeded now; the central admin can change them on the admin page:

| Who declares | Chosen visibility | Auto-approved if impact ≤ | Otherwise validated by |
|---|---|---|---|
| bank user | publié immédiatement | `faible` | central admin, and visibility forced to `soumis_validation` |
| bank admin | publié immédiatement | `moyen` | central admin, and visibility forced to `soumis_validation` |
| bank user | ma banque uniquement | never | **own bank admin** |
| bank admin | ma banque uniquement | `eleve` (always) | — |
| anyone | soumis à validation | never | central admin |

Example tested in FE-5: a BNK_01 user declares a **moyen** event as "publié immédiatement". It comes back `en_attente` + `soumis_validation`, with the reason "publication immédiate non autorisée".

### 5.2 States of a declared event

```mermaid
stateDiagram-v2
    direction LR
    [*] --> decide: POST /events
    state decide <<choice>>
    decide --> approuve: rule allows auto-approval
    decide --> en_attente: needs a human

    en_attente --> en_attente: PATCH (author / bank admin / central)<br/>one audit row per changed field
    en_attente --> approuve: POST /approve<br/>(comment optional)
    en_attente --> rejete: POST /reject<br/>(comment REQUIRED)

    approuve --> [*]
    rejete --> [*]

    note right of en_attente
        does NOT change the forecast
        (scenario only)
    end note
    note right of approuve
        counts in the forecast of the
        declaring bank, its channels only
        → approve triggers a new forecast run
    end note
    note right of rejete
        never counts
        visible to the declaring bank only
    end note
```

Who may approve or reject (`can_validate`):
- a `organisation_uniquement` event: its own bank admin, or the central admin;
- everything else: the central admin only.

Approving or rejecting an event that is no longer `en_attente` gives **409**. The validation page then reloads its queue.

### 5.3 Audit trail of one event

Every step writes to `audit_log` through `services/audit.py` `record(...)`:

| Step | Rows written |
|---|---|
| create | 1 × `CREATE` (comment = the rule applied) |
| edit | 1 row **per changed field** (`UPDATE_DATES`, `UPDATE_IMPACT`, `UPDATE`) with old → new values |
| approve / reject | 1 × `APPROVE` / `REJECT`, `validation_status` old → new, plus the comment |
| alert acknowledged | 1 × `ACK` |
| forecast run | 1 × `FORECAST_RUN` |
| rule / user / category change | 1 × `RULE_UPDATE` / `USER_*` |

The table is **append-only**. No route updates or deletes it, and `test_audit.py` checks both the routes and the backend source code for that.

---

## 6. Forecast runs

A **run** is one batch of forecasts for one or more banks, made at a point in time `as_of`. It covers 168 hourly points × (5 channels + bank total) per bank. Runs are stored, so every number on screen can be traced back to a `run_id`.

```mermaid
flowchart TD
    T1["GET /forecasts or /forecasts/summary"] --> ER["ensure_runs(banks, as_of)"]
    T2["POST /forecasts/run<br/>('Générer la prévision' button)"] --> CR
    T3["POST /events/{id}/approve"] --> CR
    ER --> HAS{"run exists for every bank<br/>at this as_of?"}
    HAS -- "yes" --> READ["read forecast_points"]
    HAS -- "no" --> LOCK["take _RUN_LOCK, check again<br/>(two parallel requests → one run)"]
    LOCK --> CR["create_run"]

    CR --> CBQ{"FORECAST_MODEL=catboost<br/>and as_of ≥ 2026-09-30 23:00?"}
    CBQ -- "yes" --> CBF["catboost_forecast: for each bank,<br/>ml_catboost.model.forecast(calendar +<br/>that bank's own declarations)"]
    CBF --> CBOK{"answer OK?"}
    CBOK -- "yes" --> PTSC["points + explanations<br/>model_version = catboost_ensemble<br/>(replay: catboost_ensemble_replay_to_2026_09_30)"]
    CBOK -- "no (file missing / error)" --> MODE
    CBQ -- "no (replay or other model)" --> MODE
    PTSC --> SAVE
    MODE{"FORECAST_MODEL=baseline?"}
    MODE -- "no" --> MLF["ml_forecast: for each bank, call<br/>ml.predict.forecast + explain(history 6 weeks,<br/>that bank's counting events,<br/>its scenario events, banks, as_of)"]
    MLF --> OK{"import and call OK?"}
    OK -- "yes" --> PTS["points + explanations from ml.predict<br/>model_version = ml.predict.model_label(as_of)<br/>(today: ml9_per_horizon_selection)"]
    OK -- "no (missing / exception)" --> BL
    MODE -- "yes" --> BL["backend baseline:<br/>y(t−168h), band ±15 %"]
    BL --> PTS2["points, model = baseline_seasonal_naive"]

    PTS --> SAVE["save run + points + explanations<br/>audit FORECAST_RUN"]
    PTS2 --> SAVE
    SAVE --> NOW{"as_of = AS_OF<br/>(demo clock)?"}
    NOW -- "yes" --> AL["alert engine (section 7)<br/>old open alerts → remplacee"]
    NOW -- "no (replay)" --> NOAL["no alerts<br/>(replay must not replace today's alerts)"]
```

Details that matter:
- **Demo clock.** `AS_OF` in `.env` (default `2026-10-31T23:00:00+01:00`) is "now" for the whole app. An earlier `as_of` is **replay mode**: the API also returns the `observed` value next to each forecast.
- **Two models, one switch.** `FORECAST_MODEL` in `.env`: `catboost` (team ensemble in `ml_catboost/`, CatBoost + LightGBM quantiles + calibrated ranges; live demo clock with the release models, replays from 2026-09-30 with the October checkpoint trained up to 30/09), `lightgbm` (M1's `ml/predict.py`) or `baseline`. The CatBoost adapter `services/catboost_forecast.py` translates database codes into the CSV vocabulary the model was trained on, and passes only the shared calendar + that bank's own declarations (same isolation rule as LightGBM). Its alerts use the plain +30 % rule.
- **Fallback.** CatBoost can't answer (replay before 2026-09-30, file missing, error) → LightGBM. LightGBM missing or crashes → the backend's own baseline. The demo can't break because of the model.
- **Never a false label.** The backend never writes "lightgbm" itself. It stores what `ml.predict.model_label(as_of)` says really ran at that date:
  - `ml9_per_horizon_selection`: the final LightGBM models (live runs);
  - `ml8_replay_to_2026_04_30`: the models trained up to April 30 (replays before the release date);
  - `seasonal_baseline_with_uplift`: no model file could be loaded.
- **Two lists of events per bank.** The **counting** events (section 4.3) change `yhat`. The **scenario** events (that bank's own `en_attente` declarations + calendar `propose` events) only feed `scenario_yhat`, the "si approuvé" curve.
- **Explanations.** For each event, `ml.predict.explain()` compares the forecast with and without it over the event's hours. The result (`effect_pct` with a low–high range) is stored in `forecast_explanations` with the run, so the numbers on screen always match their run. `GET /forecasts` returns them with the note "Effet estimé, pas une certitude". Pending and proposed events only appear when `scenario=true` is asked.
- **Event times in a live run.** `ml/predict.py` ignores an event whose created/updated/validated time is after the forecast origin, so backtests never peek at the future. But events created in the app carry the real wall-clock time, which is after the demo clock. So for a **live** run only, the backend caps those times at `as_of`. Replay runs keep the real times and stay point-in-time.
- **Launch dates.** No point is produced before a channel's launch (BNK_02 MOBILE 2025-05-15, BNK_05 ECOMMERCE 2025-09-01).
- **Each point** stores `yhat`, `lo`/`hi` (band), `baseline`, `normal` (average of the same hour of the week over the last 4 weeks), `is_peak` and `scenario_yhat` (empty when the bank has no pending or proposed event).

---

## 7. Alert engine

[services/alerts.py](../backend/app/services/alerts.py) runs after every run at the demo clock.

```mermaid
flowchart TD
    P["168 points per bank × channel<br/>and per bank total"] --> R["pick the alert rule:<br/>bank+channel › bank › channel › default"]
    R --> PK{"peak hour?<br/>yhat ≥ normal × (1 + pct)<br/>AND yhat ≥ min_volume<br/>OR yhat ≥ abs_threshold"}
    PK -- "bank total only" --> CAP{"yhat ≥ capacity_pct %<br/>of capacity_tx_per_hour?"}
    CAP -- "yes" --> G
    PK -- "yes" --> G["group peak hours<br/>(a dip of ≤ 2 h doesn't split a group)<br/>→ one alert per group"]
    G --> H["horizon from the first hour's lead:<br/>1 → 1h · ≤ 24 → 24h · else 168h"]
    H --> PR{"priority"}
    PR -- "≥ +60 %, or capacity ≥ 90 %,<br/>or (lead ≤ 24 and ≥ +40 %)" --> HI["haute"]
    PR -- "≥ +30 %" --> MO["moyenne"]
    PR -- "else" --> LO["basse"]
    HI --> OUT
    MO --> OUT
    LO --> OUT["Alert: title 'Pic de volume attendu'<br/>reason (numbers + linked events)<br/>suggested_action by channel<br/>pct_vs_normal · capacity_pct"]
    OUT --> ACK["status nouvelle → a human acknowledges<br/>(POST /alerts/{id}/ack + comment) → prise_en_compte<br/>next run → remplacee"]
```

Seeded default rule: `pct_increase 30 %`, `min_volume 100`, no absolute threshold, `capacity_pct 85 %`.

Suggested actions are suggestions only ("Vérifier…"), one per channel:

| Channel | Suggested action |
|---|---|
| GAB | Vérifier l'approvisionnement en espèces des GAB |
| ECOMMERCE | Vérifier la supervision de la passerelle e-commerce et l'astreinte |
| TPE | Prévenir le support commerçants |
| MOBILE | Vérifier la supervision de l'application mobile |
| GUICHET | Prévoir le renfort des agences |
| bank total | Vérifier la supervision des canaux et l'astreinte de la banque |

**Wording rule.** The title is always "Pic de volume attendu". Capacity only ever appears as a ratio, for example "Prévision = 92 % de la capacité nominale". `test_alert_wording.py` fails if a forbidden word such as "surcharge", "saturation", "overload" or "crash" appears in the engine, in the generated alerts or in `fr.js`.

**Alert volume.** With the stub forecast ("same hour last week"), one run for all banks gave **321** alerts, 95 of them at night. The team decided not to tune anything until LightGBM was served. Counted again with LightGBM: **24 alerts** for all 5 banks, all linked to an event. QA then showed that one 12-hour event could still make several alerts when the forecast dipped for an hour, so peak hours separated by a dip of up to 2 hours now stay in one alert (`MAX_GAP_HOURS` in `services/alerts.py`). Last count: **14 alerts** for all 5 banks, 3 starting at night, all linked to an event. No threshold change was needed.

### 7b. From alerting to decision support: Smart Window Advisor

Alerts say *when* a peak is expected. The advisor answers the next question a bank asks: *when should I schedule my maintenance or my campaign so it hurts least?*

```mermaid
flowchart LR
  F["Declare form<br/>category + channels + duration"] -->|GET /forecasts/windows| S{"scope.py<br/>own bank only"}
  S -->|403 other bank| X[refused]
  S --> R["bank's live run<br/>(same model as dashboard)"]
  R --> E["uplift.json<br/>measured effect of the category"]
  E --> M{"effect < 1 ?"}
  M -->|maintenance ×0.31| A["minimise transactions exposed<br/>Σ yhat on chosen channels"]
  M -->|campaign / promotion| B["minimise projected peak<br/>P90 + effect, % of capacity"]
  A --> T["top 3 non-overlapping slots<br/>+ gain vs the user's slot"]
  B --> T
  T -->|"Utiliser ce créneau" fills dates only| F
```

- **Same numbers as the rest of the app.** It reads the bank's stored forecast run (`ensure_runs`), so the slots match the dashboard and alerts.
- **Two criteria, chosen from data, not by hand.** The category's effect comes from M1's measured table (`ml/artifacts/uplift.json`): maintenance divides volume by about 3 (×0.31), so what matters is how many transactions are exposed. Campaigns raise volume, so what matters is the resulting peak, taken prudently at the top of the 80 % range and shown only as a ratio to nominal capacity.
- **Works as soon as the category is chosen.** With no channel selected yet, it analyses the whole bank and says so. Changing the channels, length or start clears the previous answer.
- **Suggests, never decides.** Nothing is written; the user still submits the event through the normal validation rules. `test_advisor.py` checks scope, ranking, no overlap, read-only behaviour and wording.

### 7c. After the fact: "Pics inexpliqués" (learning loop)

The advisor helps *before* an event; this closes the loop *after* it, by asking banks for the events the calendar is missing.

```mermaid
flowchart LR
  R["forecast made 7 days ago<br/>(replay run, same model)"] --> C{"each hour, bank × channel<br/>outside 80 % range AND<br/>≥ ×1.8 or ≤ ×0.5 AND ≥ 100 tx?"}
  O["observed volumes"] --> C
  C -->|yes, grouped like alerts| D{"event the bank may see<br/>on that channel and period?"}
  D -->|yes| K["Événement connu"]
  D -->|no| T["À traiter"]
  T -->|"Déclarer la cause"<br/>pre-filled form → POST /events| K
  T -->|"Ignorer" + comment<br/>audited DISMISS| I["Ignoré"]
```

- **Why these thresholds.** About 19 % of hours fall outside an 80 % range by design, so "outside the range" alone would list 300+ periods a week. The student pack's labels show what a real anomaly looks like: `pic_inexpliqué` ×2.5, `incident_baisse` ×0.18. Requiring ×1.8 / ×0.5 keeps about 16 periods a week for the 5 banks, before removing those an event covers.
- **Isolation.** A deviation of bank X is only explained by events bank X may see (`scope.bank_can_see_event`, rejected events never count), and only bank X (and the central admin) can see or dismiss it.
- **Nothing automatic.** The page points out a gap; a person declares the cause through the normal validation rules or dismisses it with a comment. Only that decision is stored (`deviation_reviews`) and audited.

---

## 8. Demo story: declare → approve → new forecast

```mermaid
sequenceDiagram
    autonumber
    actor B1 as BNK_01 user
    actor B2 as BNK_02 user
    actor A as Central admin
    participant API as FastAPI
    participant V as validation.py
    participant DB as SQLite
    participant F as forecasting + alerts

    B1->>API: POST /events (moyen, "publié immédiatement")
    API->>V: decide(bank_user, publie_immediatement, moyen)
    V-->>API: en_attente + soumis_validation (rule: only faible is auto)
    API->>DB: insert DEC_xxxx, audit CREATE
    API-->>B1: "Votre événement est en attente de validation"

    B2->>API: GET /events/DEC_xxxx
    API-->>B2: 404 (pending event of another bank)
    B2->>API: GET /forecasts?bank_id=BNK_01
    API-->>B2: 403

    A->>API: GET /events/pending
    API-->>A: [DEC_xxxx, ...]
    A->>API: POST /events/DEC_xxxx/approve
    API->>DB: status approuve, validated_by, audit APPROVE
    API->>F: create_run(BNK_01, AS_OF)
    F->>DB: new RUN_xxxx + points + alerts (old ones → remplacee)
    API-->>A: event (approuve)
    Note over F: BNK_01's forecast rises on the event's hours only<br/>(online ticketing ≈ +51 %), with "Effet estimé" + range.<br/>BNK_02's forecast does not move.
```

Every step works today. The workflow is tested in `backend/tests/test_approval.py`, the numbers in `backend/tests/test_ml_integration.py`, and the screens in the browser (FE-5 and FE-6 checks). Before approval, the validation page already shows "Si approuvé : +X %" from the scenario curve.

---

## 9. ML pipeline

Owner M1. All of it is in `ml/`. Full details and conditions of use: [model_card.md](model_card.md).

```mermaid
flowchart LR
    RAW[("data/raw/*.csv<br/>read-only")] --> CL["clean.py"]
    CL --> PQ[("data/processed/<br/>tx_clean.parquet<br/>392,352 rows")]
    PQ --> FE["features.py<br/>build_features(df, min_lag)"]
    EV["events.py<br/>calendar effect groups"] --> FE
    FE --> TR["train.py · tune.py<br/>3 LightGBM models<br/>H1 · H24 · H168"]
    TR --> UP["uplift.py<br/>declared-event factors"]
    UP --> UJ[("uplift.json")]
    TR --> CB["calibrate_bands.py<br/>80 % bands from June residuals"]
    CB --> QJ[("quantiles.json")]
    TR --> SEL["select_models.py<br/>baseline vs LightGBM<br/>on 164 test origins"]
    SEL --> MJ[("metrics.json<br/>selected per horizon")]
    SEL --> RF["refit.py<br/>retrain up to 2026-10-31"]
    RF --> MD[("ml/artifacts/model_h1/24/168.txt<br/>+ replay/ (to 2026-04-30)")]

    MD --> PR["predict.py<br/>forecast() · explain() · model_label()"]
    UJ --> PR
    QJ --> PR
    MJ --> PR
    PR --> BE["backend runs"]
    MJ --> API["GET /api/model/metrics"]
```

**Cleaning (`clean.py`)**
- removes 196 duplicate rows, leaving 392,352;
- keeps 1,353 feed-gap hours as missing, never 0;
- keeps 55,440 real GUICHET zeros (branches closed on Friday, Saturday and at night);
- produces no row before a channel's launch.

**Training setup (`train.py`)**
- One model per horizon. H1 uses lags ≥ 1 h, H24 lags ≥ 24 h, H168 lags ≥ 168 h, so a model never uses data it wouldn't have at forecast time.
- The target is `log1p(y) − log1p(normal)`: the model learns "how far from usual", not raw volumes.
- The split is by time only: train ≤ 2026-04-30, validation May–June, test July–October 2026. November is the jury's month and is never used.

**How events enter the numbers**
- **Calendar events** (holidays, Ramadan, pay days…) are features of the LightGBM models. Their effect only exists when the models are loaded.
- **Declared events** (ticketing, maintenance…) are applied after the model as a factor measured on history per category (`uplift.json`), on the declaring bank's series and channels only.

**Safety checks inside `predict.py`.** It loads a model file only if its SHA-256 matches the one recorded in `metrics.json` / `quantiles.json`, and only if `uplift.json` matches too. A changed or mismatched file is ignored, and the label falls back to `seasonal_baseline_with_uplift`.

**Results on the test set** (`metrics.json`, stage "ML-8 serving selection": 164 forecast origins from July to October 2026, the same observed hours for both engines):

| Horizon | WAPE baseline → LightGBM | MAE (tx/h) baseline → LightGBM | Peak recall baseline → LightGBM | False-alarm rate baseline → LightGBM | 80 % band coverage | Served |
|---|---:|---:|---:|---:|---:|---|
| 1h | 0.278 → **0.176** | 262 → **166** | 0.14 → **0.19** | 0.81 → **0.47** | 83.0 % | LightGBM |
| 24h | 0.286 → **0.187** | 273 → **179** | 0.12 → **0.15** | 0.83 → **0.38** | 81.8 % | LightGBM |
| 168h | 0.287 → **0.197** | 271 → **186** | 0.15 → 0.09 | 0.78 → **0.35** | 81.9 % | LightGBM |

How to read it:
- **WAPE** is the total absolute error divided by total volume: 0.18 means 18 % of the volume, lower is better. LightGBM cuts the error by about a third at every horizon, which is why `select_models.py` serves it at all three (rule: LightGBM only if its WAPE is strictly lower).
- **False alarms** fall by more than half. That is why the alert count dropped from 321 to 24 (section 7).
- **Coverage** of 82–83 % means the "80 %" range really contains the true value about 8 times in 10.
- **Peak recall stays low** for both engines: most real peaks are still missed, and at +168 h LightGBM catches fewer than the baseline. Say this honestly in the demo; the model card does.

---

## 10. Database

`backend/app.db` (SQLite), defined in [backend/app/models.py](../backend/app/models.py) and filled by [backend/scripts/seed.py](../backend/scripts/seed.py).

```mermaid
erDiagram
    banks ||--o{ users : "employs (bank roles)"
    banks ||--o{ transactions_hourly : "has"
    banks ||--o{ events : "declares (DEC_)"
    event_categories ||--o{ events : "classifies"
    users ||--o{ events : "created_by"
    users ||--o{ audit_log : "actor"
    forecast_runs ||--o{ forecast_points : "contains"
    forecast_runs ||--o{ alerts : "produces"
    forecast_runs ||--o{ forecast_explanations : "explains"
    banks ||--o{ alerts : "concerns"

    banks {
        string bank_id PK "BNK_01..05"
        int capacity_tx_per_hour
        string launch_mobile "per channel"
        string launch_ecommerce
    }
    users {
        string user_id PK "USR_..."
        string role "central_admin | bank_admin | bank_user"
        string bank_id FK "null for central admin"
        string password_hash "bcrypt"
        bool active
    }
    transactions_hourly {
        string ts "+01:00"
        string bank_id FK
        string channel "TPE GAB ECOMMERCE MOBILE GUICHET"
        float tx_count "null = feed gap"
    }
    event_categories {
        string code PK
        string effect_group "declared_uplift for bank categories"
        string source "calendar | declared"
    }
    events {
        string event_id PK "CAL_ / DEC_"
        string source
        string bank_id FK "null for calendar"
        string status "confirme estime propose | en_attente approuve rejete"
        string visibility
        string impact "faible moyen eleve"
        string channels
        float confidence "estime only"
    }
    audit_log {
        string audit_id PK "AUD_00001"
        string entity_id
        string action
        string field_changed
        string old_value
        string new_value
        string comment
    }
    validation_rules {
        string role
        string visibility
        string max_impact_auto
        string validator_role
    }
    alert_rules {
        string bank_id "null = any"
        string channel "null = any"
        float pct_increase
        float min_volume
        float capacity_pct
    }
    forecast_runs {
        string run_id PK "RUN_0001"
        string as_of
        string bank_ids
        string model_version
    }
    forecast_points {
        string run_id FK
        string bank_id
        string channel "null = bank total"
        int lead "1..168"
        float yhat
        float lo
        float hi
        float normal
        bool is_peak
        float scenario_yhat
    }
    forecast_explanations {
        string run_id FK
        string bank_id
        string event_id
        string status
        float effect_pct "with vs without the event"
        float effect_lo_pct
        float effect_hi_pct
    }
    alerts {
        string alert_id PK "ALR_0001"
        string run_id FK
        string priority "haute moyenne basse"
        string horizon "1h 24h 168h"
        string status "nouvelle prise_en_compte remplacee"
        string linked_event_ids
    }
```

Seeded content:
- 5 banks and 16 users;
- 392,352 hourly rows;
- 156 events: 106 calendar, 50 declared;
- 249 audit rows from the CSV history;
- 16 categories, 6 validation rules, 1 default alert rule.

**Reset to this clean state** (it removes test events, runs and alerts):
```powershell
.venv\Scripts\python.exe -m backend.scripts.seed
```

---

## 11. Frontend

```mermaid
flowchart TD
    M["main.jsx<br/>MantineProvider (theme.js) · BrowserRouter · AuthProvider"] --> APP["App.jsx<br/>routes built from routes.js MENU"]
    APP --> LG["/login → Login.jsx<br/>demo-account buttons"]
    APP --> RA["RequireAuth<br/>no token → /login<br/>role not allowed → 'Accès refusé'"]
    RA --> LAY["Layout.jsx<br/>header (brand, demo clock, alert bell, user)<br/>sidebar filtered by role"]
    LAY --> D["/ Dashboard<br/>(useOperationalData)"]
    LAY --> FC["/forecasts Forecasts"]
    LAY --> BK["/banks Banks"]
    RA --> WL["/wall Wall (full screen,<br/>same data as the dashboard)"]
    LAY --> CA["/calendar Calendar + EventDetail drawer"]
    LAY --> DE["/declare DeclareEvent"]
    LAY --> VA["/validation Validation"]
    LAY --> AL["/alerts Alerts (M4)"]
    LAY --> DV["/deviations Pics inexpliqués"]
    LAY --> AS["AssistantWidget: round button, bottom right<br/>opens a chat panel (full page: /assistant)"]
    LAY --> AU["/audit Audit (M4)"]
    LAY --> MQ["/model ModelQuality<br/>(reads /api/model/metrics)"]
    LAY --> AD["/admin Admin (central admin only)<br/>alert rules · validation rules ·<br/>categories · accounts"]
```

Which roles see which page ([frontend/src/routes.js](../frontend/src/routes.js)):

| Page | central_admin | bank_admin | bank_user |
|---|:-:|:-:|:-:|
| Tableau de bord, Prévisions, Assistant (round button), Calendrier, Déclarer, Alertes, Pics inexpliqués, Banques, Qualité du modèle, Mur d'exploitation | ✓ | ✓ | ✓ |
| Validation, Audit | ✓ | ✓ | — |
| Administration | ✓ | — | — |

This menu filter only keeps the screens tidy. **Security is on the server.** A bank user who types `/audit` sees "Accès refusé", and even a hand-made API call gets 403.

What each page does:
- **Visual identity** ([theme.js](../frontend/src/theme.js)): SATIM-inspired deep red on white and light grey. Red marks what matters (forecast, peaks, active menu); green = normal, orange = warning. The PeakCast logo is our own, not an official SATIM one. Icons are drawn in `components/Icon.jsx` (no icon package added).
- **Dashboard** (data from `hooks/useOperationalData.js`; the forecast is read first, then alerts and events, because the first GET of a forecast creates the run and its alerts):
  - 4 key figures: latest observed hour (vs the same hour a week earlier), expected volume over 24 h or 7 days (vs the usual level), **next expected peak** (date, % vs usual, channel, expected tx/h, linked event), alerts to handle (count, highest priority);
  - the chart: history flowing into the forecast, a "Maintenant" line, the forecast zone tinted, 80 % band, red dots on peak hours with the highest one labelled, shaded events; 24 h / 7 days switch;
  - "Prochains pics": the next peak periods = the alerts of the latest run (same peak rule as the chart);
  - "Événements à venir": next 7 days, with status, impact, the estimated effect from the forecast's explanations (hidden in the all-banks view, where each bank has its own), and a badge when the event overlaps a peak;
  - "Alertes à traiter": open alerts, highest priority first.
- **Prévisions:** the same forecast with hour/day granularity (no band in day view: quantiles can't be added), +1 h / +24 h / +7 j figures, a day-by-day table and the model's reliability on the test months (WAPE vs the reference, band coverage, false alarms) from `/model/metrics`.
- **Banques:** the banks in scope (`GET /banks`), their capacity, channels with launch dates and open alerts.
- **Mur d'exploitation** (`/wall`): full-screen, read-only, large text for an office screen; status banner, latest volume, next peak, chart, alerts, events; refreshed every 5 minutes.
- **Calendar:**
  - FullCalendar month and week views, events coloured by status (6 distinct styles);
  - filters and a legend;
  - a click opens the event's details and its audit history.
- **Declare:** the form, with the visibility choices explained. After submitting, it shows the status the **server** decided and why.
- **Assistant** (`AssistantWidget.jsx`, `AssistantChat.jsx`, state in `hooks/useAssistant.js`): one conversation shared by the floating panel and the full page. It survives changing pages and is cleared at logout. The suggested questions stay above the input.
- **Validation:** the pending queue, Approve (comment optional) or Reject (reason required), with the estimated effect if approved.

`api/client.js`:
- holds the token in `localStorage` (`tf_token`);
- adds it to every call;
- on any 401, clears it and sends the user to the login page;
- turns API errors into French messages.

All UI text comes from `i18n/fr.js` (M4).

---

## 12. Time: always +01:00

- Every timestamp in the database and the API looks like `2026-11-05T10:00:00+01:00` (Algiers, no daylight saving).
- **Backend:** `backend/app/timeutil.py` (`to_iso`, `parse_iso`). A date without an offset, or with another offset, gets **422**.
- **Frontend:** `utils/time.js` does date arithmetic in UTC plus a fixed one-hour shift. It never uses the laptop's own time zone, so the app shows the same hours in Algiers, Paris or anywhere else.
- **FullCalendar** is given the times without "+01:00" and told they are UTC, so 10:00 Algiers always shows as 10:00.
- **The declare form** gets "2026-11-20T09:00" from the browser's date field and adds ":00+01:00" itself.

---

## 13. Tests that guard all this

```powershell
.venv\Scripts\python.exe -m pytest backend/tests ml/tests -q
```

| File | What it proves |
|---|---|
| `test_seed.py` | the seed loads the exact counts (runs first) |
| `test_auth.py` | login, `/me`, demo accounts, bad password and fake token give 401 |
| `test_isolation.py` | security checklist items 1–9, 11, 12: 403 / 404 per role, every protected route gives 401 without a token |
| `test_validation.py` | the 6 rule rows of section 5.1 |
| `test_events.py` | create, edit, filters, one audit row per changed field |
| `test_approval.py` | the full demo story of section 8 |
| `test_forecasts.py` | 168 points, 3 cards, replay, launch dates, one run for parallel requests |
| `test_ml_integration.py` | the real model: pending → only "si approuvé" moves; approved → +20 % or more on the event hours only; BNK_02 unchanged; rejected never counts; honest model label; calendar effects explained; replay stays point-in-time |
| `test_alerts.py` / `test_alert_wording.py` | peak, grouping and priority rules, the wording rule |
| `test_admin.py` / `test_audit.py` | admin routes, append-only audit |
| `test_catboost.py` / `test_auto_refresh.py` | the CatBoost engine and its fallbacks; a forecast is recomputed when an event changes |
| `test_advisor.py` / `test_deviations.py` | safest slots, unexplained deviations, their scope and audit |
| `test_assistant.py` | assistant answers stay in the user's scope and write nothing |
| `test_web_app.py` | the website served by FastAPI: page reload works, real 404s stay 404s |
| `ml/tests/` | cleaning counts, no future data in features, `predict()` output, model selection and fingerprints |

Last full run (2026-12-12): **312 passed**. The assistant package has its own 42 tests: `cd ai-assistant`, then `python -m unittest discover -s tests`.
