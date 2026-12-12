# UNDERSTANDING.md — SATIM "Transaction Forecast" (DevFest Algiers 2026, FinTech track)

> Source: the organisers' challenge PDF "4. DevFest challenge - SATIM_ TRANSACTION FORECAST" (14 pages, not kept in the repo), plus `data/raw/data_dictionary.md`.
> This file explains the challenge in plain words. Read it before you write any code.

---

## 1. The problem in simple words

People pay by card at shops, take cash from ATMs, buy things online and pay with their phones. **SATIM** runs the system that connects Algerian banks for these payments. The number of payments is not the same every hour. It goes up and down with:

- the **hour of the day** (more at noon, fewer at 3 a.m.),
- the **day of the week** (Friday is different in Algeria),
- **pay days** (salaries and pensions), **public holidays**, **Ramadan** and **Eid**, **school start**, **football matches**, **sales campaigns**…

Today, teams react when a rush arrives. The challenge asks us to **see the rush coming**. We must build a small web platform that:

1. **Predicts** how many transactions there will be in the **next hour**, the **next 24 hours** and the **next 7 days**, for each bank and each channel.
2. **Keeps a calendar of events** (holidays, Ramadan, campaigns…) that change the volume, and lets banks **declare their own events**.
3. **Shows it all on a dashboard** (past + forecast on the same chart).
4. **Raises alerts** when a high volume is expected.
5. **Separates banks**: Bank A must never see Bank B's private data.

All the data is **fake (synthetic)**. We connect to no real system.

### Words you will meet

| Term | Meaning in plain words |
|---|---|
| **Transaction volume** | How many payments happen in a given hour (`tx_count`). |
| **Time series** | A list of values measured at regular times (here: one value per hour). |
| **Forecast** | A prediction of future values. |
| **Horizon** | How far ahead we predict: **+1h** (next hour), **+24h** (next day), **+168h** (next 7 days = 7 × 24). |
| **Seasonality** | A pattern that repeats: every day (night is quiet), every week (weekends), every year (Ramadan, summer). |
| **Baseline model** | A very simple "dumb" prediction we must beat, e.g. "same hour last week". It proves our ML model adds value. |
| **Machine learning (ML) model** | A program that learns patterns from past data (e.g. LightGBM, a fast "decision tree" model). |
| **Train / test split** | We hide the last part of the history (test), train on the earlier part (train), and check our error on the hidden part. Split **by time**, never randomly, or the model "sees the future". |
| **Uncertainty range / prediction interval** | Instead of "1,000 tx", we say "between 850 and 1,150 tx, with 80% confidence". |
| **Peak** | An hour where volume is much higher than usual. |
| **Anomaly / unusual deviation** | Volume far from the usual level (up *or* down), e.g. an incident or a maintenance. |
| **False alarm (false positive)** | We announced a peak, but no peak happened. |
| **False-alarm rate** | Share of our peak alerts that were wrong. |
| **Peak detection (recall)** | Share of real peaks that we announced in advance. |
| **MAE / MAPE** | Error metrics. MAE = average gap in transactions. MAPE = average gap in %. |
| **Channel** | The way people pay: `TPE` (card terminal in shops), `GAB` (ATM), `ECOMMERCE` (online), `MOBILE` (phone app), `GUICHET` (bank counter). |
| **Capacity** (`capacity_tx_per_hour`) | The maximum transactions per hour a bank's system can handle (in `banks.csv`). |
| **Role-based access (RBAC)** | Each user has a role, and the role decides what they can see and do. |
| **Bank isolation** | One bank can never read another bank's private data. |
| **Audit log** | A permanent journal: who created / changed / validated what, and when. |
| **Validation workflow** | A declared event waits for an admin to approve or reject it before it becomes public. |

---

## 2. Mandatory features (checklist)

- [ ] **F1 — Forecasting engine**
  - [ ] Forecasts for **+1h**, **+24h**, **+168h (7 days)**
  - [ ] Uses hour/day, day of week, seasonality, public holidays, declared events
  - [ ] **Uncertainty range** on each forecast
  - [ ] Compares a **simple baseline** with **at least one ML model**, keeps the best one on a **separate test set**
  - [ ] Detects **expected peaks** and **unusual deviations**
  - [ ] Shows event effects as **estimates**, not certain cause → effect
- [ ] **F2 — Event calendar**
  - [ ] One central calendar of payment-related events
  - [ ] Statuses: `confirmé` (confirmed), `estimé` (estimated), `proposé` (proposed)
  - [ ] Fields: title, category, start & end date-time, scope, affected channels, expected impact (`faible`/`moyen`/`élevé` = low/medium/high), description, source/comment, validation status, responsible user
  - [ ] Preloaded with holidays, religious festivals, Ramadan, school start, sport, etc. (`calendar_events.csv`)
- [ ] **F3 — User-declared events**
  - [ ] Authorized users add missing events (e.g. ticketing campaign, payment deadline)
  - [ ] Never changes the global calendar without control. Three visibility modes: `publié_immédiatement` (published now), `soumis_validation` (waits for admin), `organisation_uniquement` (only the declaring bank sees it)
  - [ ] Validation statuses: `approuvé`, `rejeté`, `en_attente` (approved / rejected / pending)
  - [ ] History of creations and modifications (audit log)
- [ ] **F4 — Dashboard**
  - [ ] History **and** forecast on the **same time axis** (observed vs forecast)
  - [ ] Visual calendar of events and risk periods
  - [ ] Filters: period, event category, channel, scope (bank)
  - [ ] Model quality indicators: **forecast error**, **peak detection**, **false-alarm rate**
- [ ] **F5 — Configurable alerts**
  - [ ] Trigger when forecast > **absolute threshold** OR > **configurable % increase**
  - [ ] Each alert shows: **priority**, **horizon**, **reason**, **suggested verification action**
  - [ ] Wording: **"expected volume peak"** — never "overload / saturation" unless compared with `capacity_tx_per_hour`
- [ ] **F6 — Roles and bank access**
  - [ ] 3 roles: `administrateur_central` (central admin), `administrateur_banque` (bank admin), `utilisateur_banque` (bank user)
  - [ ] At least **1 central admin + 2 simulated banks** (`BNK_01`, `BNK_02` are the demo banks)
  - [ ] Each bank sees only its authorized forecasts, declares its own events, tracks their validation status
  - [ ] No access to other banks' data
  - [ ] Central admin manages: accounts, event categories, validation rules, thresholds, access rights
  - [ ] Consolidated (all-banks) view limited to authorized information
- [ ] **F7 — Documentation and delivery**
  - [ ] Short docs: architecture, data, modeling choices, conditions of use, **known model limits**
  - [ ] Public Git repo accessible to judges

### Optional (only if time allows)
- [ ] AI assistant (Gemini / Google AI Studio): free text → structured event *submitted for validation*; summarizes alerts; answers "What is the next expected peak?" — **human validation always, platform data only**
- [ ] Synthetic technical metrics (latency, error rate, CPU) to show volume vs overload risk
- [ ] Mobile supervision view (Flutter / Android)
- [ ] Wall-display view (big numbers, auto-refresh)

---

## 3. Hard constraints and rules (breaking these costs points)

### Wording
1. Say **"expected volume peak"** (in French UI: *"pic de volume attendu"*). **Never** say "overload", "saturation", "the system will crash"… **unless** the forecast is explicitly compared with the bank's `capacity_tx_per_hour`. If we do compare, say e.g. "forecast = 92% of nominal capacity".
2. Forecasts and event effects are **estimates**, not certainties. Always show a range and words like "estimated", "expected", "likely".

### Time
3. All timestamps: **ISO 8601**, timezone **Africa/Algiers = fixed UTC+01:00**, **no daylight saving**. Format `YYYY-MM-DDTHH:MM:SS+01:00`.
4. Training history: `2025-01-01T00:00+01:00` → `2026-10-31T23:00+01:00` (16,056 hours).
5. The jury keeps **November 2026** (`2026-11-01` → `2026-11-30`, 720 hours) as a **hidden final test**. Our model must be able to forecast that month.
6. **Channels have launch dates** (`launch_<CHANNEL>` in `banks.csv`). No volume exists before launch → forecasts must be **0 / absent** before launch.

### Security
7. **Bank isolation**: a bank user/admin must **never** see another bank's confidential data or its `organisation_uniquement` events. Enforce on the **server**, not only by hiding buttons.
8. **3 distinct roles**, at least 1 central admin + 2 banks, demonstrated live.
9. A declared event **never changes the global calendar without control** (published now / waits for validation / own bank only — according to profile and sensitivity).
10. **Audit log**: every event creation, modification, validation and rejection is recorded (who, what, when, old value, new value).

### Decisions
11. **No automated critical decision.** The system suggests ("check ATM cash levels"), a human decides.
12. Event **statuses must be handled correctly** in forecasts and calendar:
    - calendar: `confirmé` / `estimé` / `proposé`
    - declared: `approuvé` / `rejeté` / `en_attente`
    - (Our proposal for Step 3: rejected events never affect the forecast; pending/proposed ones are shown but treated differently — to be decided in ARCHITECTURE.md.)

### AI (if used)
13. AI only receives **synthetic** data, **never publishes** an event or **changes** a forecast by itself, needs **human validation**, answers **only from platform data**.

### Data & delivery
14. Synthetic data only. No personal data, no card numbers (PAN), no individual transactions.
15. Out of scope: real systems, real payment infrastructure, production capacity planning.
16. Must be buildable in 3 days.
17. Public Git repo, README, **last commit tagged `final`** before the deadline, **disclose all AI tools/models** used during development.

### Model evaluation (required by the jury)
18. Our **own test protocol** on a held-out (hidden) part of the history: split, metrics, baseline — written down so judges can check.
19. Report: **forecast error**, **peak detection**, **false-alarm rate**, for **+1h, +24h, +168h**, with **uncertainty**.
20. Use `peak_labels_train.csv` (`pic_événement`, `pic_inexpliqué`, `incident_baisse`, `maintenance`) to check how the model behaves on known unusual periods.
21. Do our own data-quality check and exploratory analysis **before** training.

---

## 4. Scoring criteria and what they mean for us

| # | Criterion | Weight | What it means for us |
|---|---|---|---|
| 1 | **Forecast quality** — error on test data vs a simple baseline | **20%** | The biggest single item. We need a clear table: "baseline MAPE X% → our model Y%" for each horizon. A clean time-based split. Beating the baseline matters more than a fancy model. |
| 2 | **Event handling** — calendar, adding events, effect on forecasts | 15% | Adding an event must **visibly change the forecast** (and the chart). Statuses must behave correctly. |
| 3 | **Dashboard usefulness** — readability, filters, calendar, alerts, decision support | 15% | Clean chart (observed vs forecast + band), working filters, event calendar, alert list with suggested actions. |
| 4 | **Innovation & explainability** — methods, interpretation, uncertainty | 15% | Show **why** a forecast is high ("+35% estimated, linked to *Eid al-Fitr*"), show uncertainty bands, feature importance. |
| 5 | **Feasibility, demo & pitch** — architecture, demo robustness, pitch, future | 15% | The demo **must not crash**. Rehearse. Have seed data and a backup video/screenshots. Clear "next steps". |
| 6 | **Security & access** — roles, bank separation, validation, traceability | 10% | Show live: bank B cannot see bank A's private event (even via API URL), audit log entries appear. |
| 7 | **AI & Google technologies** — relevance, human control | 10% | Optional features, but **10% of the score**. A small Gemini assistant with "submit for validation" is worth it **if** the core works. Also count: Google Cloud Run / Firebase hosting if used. |

**Takeaway:** 65% of the score (criteria 1–3, 5) is about a solid forecast + events + dashboard + smooth demo. Build those first. Security (10%) is cheap if designed from day one. AI (10%) comes last.

---

## 5. The exact live demo journey the jury expects

The PDF asks for the **full journey** — *add an event → generate a forecast → visualize it → trigger an alert* — plus roles and the dashboard. It suggests this accelerated scenario:

> "a bank declares an event, it is validated, the forecast updates, an alert fires, and observed volumes are compared with the forecast."

Our demo script (draft, ~5–7 minutes):

1. **Login as a bank user of BNK_01** → sees only BNK_01 forecasts and its own events. *(Roles + isolation)*
2. **Dashboard**: history + forecast on the same chart with the uncertainty band, +1h / +24h / +7d cards, event calendar, filters by channel/period/category. *(F4)*
3. **Declare an event** (e.g. "Ticketing campaign — football final", channels `ECOMMERCE, MOBILE`, impact `élevé`, visibility `soumis_validation`). Status = `en_attente`. Show the global calendar is **not** changed yet. *(F3, control)*
4. **Login as BNK_02 user** → cannot see BNK_01's private event or data (try the API URL too → 403 Forbidden). *(Isolation)*
5. **Login as central admin** → validation queue → **approve** the event. Audit log shows creation + approval with who/when. *(Validation + traceability)*
6. **Regenerate the forecast** → the forecast for those hours goes up, with an explanation "estimated event effect: +X%". *(F1, F2)*
7. **An alert fires**: "Expected volume peak — BNK_01 / ECOMMERCE — +24h — priority High — reason: forecast +45% vs usual level, linked to declared event DEC_xxx — suggested action: check e-commerce gateway monitoring and staff on-call." *(F5, wording)*
8. **Model quality page**: baseline vs ML error per horizon, peak detection, false-alarm rate; and **observed vs forecast** on a past period (e.g. Ramadan 2026 or a labelled peak). *(Criterion 1, 4)*
9. *(Optional)* AI assistant: type "Our bank runs a promo on Nov 20 for online payments" → it creates a **draft** event → human clicks "submit for validation". Ask "What is the next expected peak?". *(Criterion 7)*
10. Close with business value + next steps (real capacity metrics, more banks, streaming data).

---

## 6. Open questions for later steps (not blocking now)

- How exactly do `estimé` / `proposé` / `en_attente` events affect the forecast? (Proposal in ARCHITECTURE.md.)
- Do we forecast per bank × channel (fine-grained) and sum up, or one total model? (Data check in Step 2.)
- Does the jury run our model on November 2026 themselves? The dictionary says they keep that period — so our repo should make it **easy to produce a November 2026 forecast file** in a documented format.
