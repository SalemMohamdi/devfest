# DATA_NOTES.md — What is really in the dataset

> All numbers below come from the scripts in [`eda/`](eda/) (run with `py -I eda/0X_*.py data/student_pack`).
> Nothing here is guessed. Re-run the scripts if the data changes.
>
> - `eda/01_profile.py` — shape, types, nulls, duplicates of every CSV
> - `eda/02_transactions.py` — time coverage, launch dates, gaps, consistency, capacity
> - `eda/03_events_labels.py` — calendar, declared events, audit log, peak labels, users
> - `eda/04_event_effects.py` — how much events/labels actually move volume ("lift")

---

## 0. Summary — the 12 traps to remember

| # | Trap | What to do |
|---|---|---|
| 1 | **196 exact duplicate rows** in `transactions_hourly_train.csv` | `drop_duplicates(["timestamp_hour","bank_id","channel"])` before anything. |
| 2 | **1,353 rows with empty values** = **feed gaps**: a whole bank goes missing for 2–7 hours (all channels at once). They are **not** zeros and **not** labelled maintenance. | Treat as *missing*. Don't train on them, don't count them as drops. For lag features, fill by interpolation or same-hour-last-week. |
| 3 | **Channel launch dates**: BNK_02 MOBILE starts **2025-05-15**, BNK_05 ECOMMERCE starts **2025-09-01**. Before that, rows are **absent** (not 0). | Never forecast volume before `launch_<CHANNEL>`. Short history + ramp-up after launch → the model is weaker there; say so in the docs. |
| 4 | **Strong growth trend**: Jan–Oct 2026 vs 2025: MOBILE **+47%**, ECOMMERCE **+21%**, TPE **+16%**, GAB +2%, GUICHET **−11%**. By bank: BNK_05 **+45%**, BNK_02 **+35%**, BNK_03 +18%, BNK_04 +13%, BNK_01 +11%. | Tree models (LightGBM) **cannot extrapolate** a trend. Predict a **ratio to a recent level** (e.g. to the last 4 weeks), or add a trend term. Never use a random split. |
| 5 | **GUICHET (counter) is closed** Friday + Saturday and outside ~07:00–17:00 → ~68% of its rows are 0. | Zeros there are normal. Use MAE (not MAPE) on GUICHET, or skip GUICHET in MAPE. Forecast must be 0 when closed. |
| 6 | **Friday is the weekend low** (all channels drop, e.g. GAB −38%). Saturday ECOMMERCE/TPE are **high**. | Day-of-week × hour features are essential. Don't assume Saturday/Sunday = weekend. |
| 7 | **`expected_impact` is a size, not a direction.** Eid days are labelled `élevé` but volume **drops ~50%** (lift 0.45–0.56). The days *before* Eid rise +34% to +62%. Declared "maintenance ou incident planifié" events drop volume to ~30%. | Learn a **signed effect per category** from history. Never just add "+X%" for `élevé`. |
| 8 | **Almost all Nov 2026 calendar events are `estimé`** (pensions, pay period, Black Friday, Omra). Only Nov 1 holiday and the Nov 14 match are `confirmé`. | If we ignore `estimé` events, we miss the jury month's main peaks. Use them, weighted by `confidence_level`. |
| 9 | **Rejected declared events still show a lift in the data** (1.02–1.27), because they overlap other events like pay periods. | The rule is still: **rejected = no effect on the forecast**. Don't "learn" from rejected events. Explain this in the docs. |
| 10 | **Regional scope** (`Centre (Alger)`, `Ouest (Oran)`, …) exists in the calendar, but transactions have **no region column**. | Map a regional event to banks with `weight_<Region>` from `banks.csv` (scale the effect), or keep it national. Keep it simple. |
| 11 | The **audit log goes beyond the training end** (11 rows in Nov 2026: creation + approval of DEC_0014, 0026, 0027, 0036, 0050). | That's fine. These are "future declared events" we can use for the November forecast. Just don't use Nov *volumes* (there are none). |
| 12 | **Accents**: files are valid **UTF-8 (NFC)**, but the Windows console shows `confirm�`. | Always read with `encoding="utf-8"`. Compare statuses with exact strings like `"approuvé"`. Use `PYTHONIOENCODING=utf-8` on Windows. Consider ASCII codes in the DB (see §8). |

---

## 1. Files at a glance

| File | Rows | Cols | Nulls | Duplicates | Role |
|---|---|---|---|---|---|
| `banks.csv` | 5 | 21 | 0 | 0 | Bank list: market share, growth, **capacity_tx_per_hour**, regional weights, channel mix, **channel launch dates** |
| `users.csv` | 16 | 6 | 1 (`bank_id` of central admin, normal) | 0 | Demo accounts and roles |
| `transactions_hourly_train.csv` | 392,548 | 7 | 1,353 rows (all 4 value columns) | **196 full-row dupes** | Hourly volume per bank × channel |
| `calendar_events.csv` | 106 | 13 | 0 | 0 | Central calendar 2025-01-01 → 2026-12-31 |
| `declared_events.csv` | 50 | 15 | 1 (`validated_by/at` of the pending event, normal) | 0 | Events declared by banks |
| `event_audit_log.csv` | 249 | 10 | 156 `old_value` (CREATE rows, normal) | 0 | History of creates/updates/validations |
| `peak_labels_train.csv` | 82 | 7 | 31 `bank_id` (= national), 18 `linked_event_id` | 0 | Known peaks / drops / maintenance |

All timestamps in all files are 25 characters long, ISO 8601, and end with `+01:00`. None are malformed and none use another offset.

---

## 2. `banks.csv` — 5 banks

| bank | type | market share | growth | **capacity tx/h** | observed max tx/h (all channels) | max / capacity | hours ≥ 80% cap |
|---|---|---|---|---|---|---|---|
| **BNK_01** (Demo 1, public, large) | publique grande | 0.33 | 8% | 21,200 | 18,933 | 0.89 | 31 |
| **BNK_02** (Demo 2, digital private) | privée | 0.16 | 24% | 12,400 | 11,521 | **0.93** | **226** |
| BNK_03 (postal) | postale | 0.30 | 14% | 21,600 | 19,731 | 0.91 | 53 |
| BNK_04 (public) | publique | 0.15 | 10% | 9,800 | 8,491 | 0.87 | 12 |
| BNK_05 (private challenger) | privée | 0.06 | 28% | 4,800 | 4,497 | **0.94** | 145 |

- **No hour in history goes above capacity.** BNK_02 and BNK_05 often come close (≥ 80%). With growth, **Nov 2026 forecasts may reach or cross capacity** for these two banks. In that case we **may** talk about the capacity comparison ("forecast = 97% of nominal capacity"), because we compare with `capacity_tx_per_hour`. Otherwise we always say **"expected volume peak"**.
- Channel launch dates: almost all are before 2025, so they don't matter for training. **Only two launches fall inside the history**: BNK_02 MOBILE (2025-05-15) and BNK_05 ECOMMERCE (2025-09-01). Rows before those dates are simply **missing** (25 combos, 23 complete with 16,056 rows, those two with 12,840 and 10,224).
- Use `share_<CHANNEL>` and `weight_<Region>` only as metadata / for regional events. The real channel mix is in the transactions.

## 3. `users.csv` — 16 accounts

| role | count | banks |
|---|---|---|
| `administrateur_central` | 1 (`USR_ADM_00`) | none |
| `administrateur_banque` | 5 (`USR_B0x_ADM`) | one per bank |
| `utilisateur_banque` | 10 (`USR_B0x_U01`, `U02`) | two per bank |

- **No passwords** in the file. We must create demo passwords ourselves (seed script, documented in the README).
- Emails are fake (`@satim-sim.dz`, `@banque-sim.dz`).
- Demo banks are **BNK_01** and **BNK_02** (per the data dictionary).

## 4. `transactions_hourly_train.csv` — the main table

- **Coverage**: `2025-01-01T00:00+01:00` → `2026-10-31T23:00+01:00`, **16,056 distinct hours, none missing globally**. 5 banks × 5 channels.
- **Columns**: `tx_count = approved_count + declined_count` is always true (0 exceptions). No negative values. All counts are integers stored as floats. `amount_dzd` covers **approved** transactions only.
- **Duplicates**: 196 exact copies, spread over all banks and channels. Remove them.
- **Nulls (feed gaps)**: 1,353 rows = 336 runs of 2–7 hours (median 4). **In 100% of cases all channels of a bank are null at the same time**, at any hour of the day. **0%** of them fall inside a maintenance/incident label → these are **data-collection gaps, not real drops**.
- **Daily pattern (all banks)**: low at 03:00–04:00 (~6,600 tx/h), peaks at 10:00–11:00 (~28,300) and **18:00 (~29,200)**, high until 21:00.
- **Weekly pattern**: Friday is ~28% below other days. Saturday is a normal/strong day (ECOMMERCE and TPE are highest on Saturday).
- **Monthly pattern**: volume is lowest around days 7–13 and highest around **days 20–25 (salary period)**. There is a smaller bump on days 1–3 (pensions).
- **Trend**: mean volume/hour rises from ~15,700 (Jan 2025) to ~24,800 (Sep 2026). See trap #4 for growth by channel and bank.
- **Ramadan** changes the daily shape. Volume shifts to the evening and night (e.g. max hour 2026-03-19 21:00 = 59,547 tx for all banks, the last night before Eid al-Fitr).
- **Decline rate** by channel: ECOMMERCE ~8.5%, MOBILE ~4.2%, GAB ~3.2%, TPE ~2.8%, GUICHET ~1.5%. **Median ticket**: GUICHET ~35k DZD, GAB ~17k, ECOMMERCE ~6.4k, MOBILE ~6k, TPE ~5.4k.
- **Outliers**: 99.9% of hours are within ×0.0–×3.2 of the usual level. Out of 3,268 extreme hours (×2.5 or more, or ×0.3 or less), **3,253 fall inside a known event/label window**. The labels and events explain almost every extreme.

## 5. `calendar_events.csv` — 106 central events

- Range 2025-01-01 → 2026-12-31. Durations go from 2 hours (football match) to 1,311 hours (tourist season). **Events overlap a lot** (Ramadan + pre-Eid + pay period at the same time), so our features must allow several active events per hour.
- `responsible_user` is always `USR_ADM_00`.
- **Status × category**:

| category | confirmé | estimé | proposé |
|---|---|---|---|
| salaires/pensions/prestations | 44 | 4 | 0 |
| fête religieuse | 14 | 2 | 0 |
| jour férié national | 10 | 0 | 0 |
| sport | 8 | 0 | 0 |
| échéance administrative ou financière | 7 | 0 | **1** |
| activité touristique | 5 | 1 | 0 |
| soldes et campagnes commerciales | 5 | 1 | 0 |
| Ramadan | 2 | 0 | 0 |
| rentrée scolaire | 2 | 0 | 0 |
| **total** | **97** | **8** | **1** |

- `confidence_level`: confirmé 0.90–1.00, estimé 0.68–0.90, proposé 0.74.
- **All 8 `estimé` and the 1 `proposé` event are in Nov–Dec 2026** (the future). In the training period, every event is `confirmé`. Lunar dates were `estimé` first, then switched to `confirmé` (audit action `CONFIRM_LUNAR`).
- Scope: 95 national, 11 regional (Centre, Ouest, Est, Littoral, Grand Sud).
- **Measured effect ("lift" = observed / usual level on the concerned channels)**:

| category | mean lift | min | max |
|---|---|---|---|
| soldes et campagnes commerciales | **1.27** | 1.12 | 1.59 (Black Friday 2025) |
| Ramadan (whole month) | 1.19 | 1.17 | 1.20 |
| échéance administrative | 1.14 | 1.02 | 1.19 |
| salaires/pensions | 1.12 | 0.85 | 1.60 |
| rentrée scolaire | 1.10 | 1.10 | 1.10 |
| fête religieuse | 0.99 | **0.45** (Eid al-Adha day) | **1.62** (pre-Eid al-Fitr) |
| jour férié national | 0.98 | 0.80 | 1.07 |
| activité touristique | 0.98 | 0.87 | 1.14 |
| sport | 0.96 | 0.68 (final, during match) | 1.76 (qualifier) |

  → Effects are **real but mixed in sign**. A per-category learned effect (or ML features per category) works better than a fixed table.

- **Events inside the jury period (Nov 2026)**:

| id | title | dates | status | impact |
|---|---|---|---|---|
| CAL_0010 | Revolution anniversary (holiday) | Nov 1 | confirmé | moyen |
| CAL_0073 | Pensions & allowances, start of month | Nov 1–5 | **estimé** | moyen |
| CAL_0027 | Lunar entry Joumada Ethania (Omra) | Nov 11–12 | **estimé** | faible |
| CAL_0098 | National team international match | Nov 14, 20:00–22:00 | confirmé | moyen |
| CAL_0074 | Monthly pay period | Nov 20–28 | **estimé** | élevé |
| CAL_0090 | Black Friday / Cyber weekend | Nov 26–30 | **estimé** | élevé |

## 6. `declared_events.csv` — 50 bank-declared events

- Range 2025-02-10 → 2026-11-28. No end-before-start, no event declared after its start.
- **Visibility × status** (this is the workflow we must reproduce):

| visibility | approuvé | rejeté | en_attente | validated by |
|---|---|---|---|---|
| `publié_immédiatement` | 16 | 0 | 0 | central admin (auto-approved; audit `old_value = créé`) |
| `soumis_validation` | 21 | **4** | **1** | central admin (audit `old_value = en_attente`) |
| `organisation_uniquement` | 8 | 0 | 0 | **the bank's own admin** (audit `old_value = créé`) |

- Who declares: bank **users** made 41 declarations (24 submitted for validation, 9 published immediately, 8 org-only). Bank **admins** made 9 (7 published immediately, 2 submitted).
- Per bank: BNK_01 14, BNK_02 13, BNK_03 9, BNK_04 7, BNK_05 7. Every creator belongs to the declaring bank. No validator ever belongs to another bank.
- `event_type` values: promotion commerçant (11), campagne de souscription (9), campagne de factures (8), tranche AADL (6), mise en service d'un service numérique (6), maintenance ou incident planifié (5), billetterie en ligne (5).
- **Measured lift on the declaring bank + concerned channels**:

| event_type | mean lift |
|---|---|
| billetterie en ligne (online ticketing) | **1.68** (up to 2.25) |
| tranche AADL (housing payment) | **1.50** |
| campagne de souscription | 1.35 |
| campagne de factures / promotion commerçant | 1.14 |
| mise en service d'un service numérique | 1.06 |
| **maintenance ou incident planifié** | **0.30** (a drop!) |

- **Rejected events still had lift 1.02–1.27** (trap #9). The **org-only** events also had real lift (1.00–1.63). They are real for their bank, so they may be used **only in that bank's own forecast**.
- **Declared events in Nov 2026** (jury month):

| id | bank | title (short) | dates | visibility | status |
|---|---|---|---|---|---|
| DEC_0014 | **BNK_01** | AADL 3 first payment opening | Nov 10–12 | soumis_validation | approuvé |
| DEC_0043 | BNK_04 | Agricultural insurance campaign | Nov 5–7 | soumis_validation | **en_attente** |
| DEC_0026 | **BNK_02** | Gold cardholders cashback | Nov 15–16 | **organisation_uniquement** | approuvé |
| DEC_0027 | **BNK_02** | Super Cup / Algerian Cup online ticketing | Nov 18–19 | soumis_validation | approuvé |
| DEC_0036 | BNK_03 | Mobile tax-stamp & passport payment | Nov 24–25 | soumis_validation | approuvé |
| DEC_0050 | BNK_05 | Black Friday flash sale | Nov 26–28 | soumis_validation | approuvé |

  → DEC_0026 is a perfect **isolation demo**: BNK_01 must never see it, and it must affect only BNK_02's forecast. DEC_0043 is a perfect **pending demo**.

## 7. `event_audit_log.csv` — 249 rows

- Actions: `CREATE` (156 = every calendar + declared event, none missing), `APPROVE` (45), `REJECT` (4), `UPDATE_IMPACT` (17), `UPDATE_DATES` (11), `CONFIRM_LUNAR` (16, calendar estimé → confirmé).
- `field_changed` ∈ {`validation_status`, `declared_impact`, `start_datetime`}.
- Sorted by time, from 2024-12-15 → 2026-11-19. All actors exist in `users.csv`, and all entity ids exist.
- **The last status in the audit log always matches the status in the event files** (0 mismatches). It is a consistent source we can load as the initial history.
- Small inconsistency: the "before" status is `créé` for auto-published/org-only events and `en_attente` for submitted ones. We'll keep both values as they are.

## 8. `peak_labels_train.csv` — 82 labels

| label_type | count | duration (h) | mean lift | meaning |
|---|---|---|---|---|
| `pic_événement` | 65 | 3–696 (mean 136) | 1.29 | peak explained by an event (`linked_event_id`: 30 CAL, 34 DEC… 6 with none) |
| `pic_inexpliqué` | 4 | 2–3 | **2.51** | short unexplained spike |
| `maintenance` | 8 | 3–5 | 0.24 | planned maintenance, usually at night |
| `incident_baisse` | 5 | 2–3 | 0.18 | unplanned drop |

- 31 labels have no bank = national. Channels: TPE 23, GAB 22, ECOMMERCE 22, MOBILE 12, GUICHET 3. Labels end 2026-10-28.
- **Use them for evaluation**: (a) "did we forecast the `pic_événement` hours as peaks?" (peak recall), (b) "do maintenance/incident drops wrongly train the model?" → mask or flag those hours in training, (c) show the 4 `pic_inexpliqué` as *unusual deviations* in the dashboard.
- Label hours ≠ null hours: the feed gaps (trap #2) are **not** labelled.

---

## 9. Practical decisions this data suggests (input for Step 3)

1. **Clean step** (one script, run once): dedupe → mark feed gaps as missing → drop pre-launch rows → write a clean Parquet/SQLite table.
2. **Granularity**: model at **bank × channel × hour** (25 series, ~390k rows, fits in memory). The bank total and the national total are sums. This also makes bank isolation natural.
3. **Split by time**: e.g. train ≤ 2026-06-30, **test = 2026-07-01 → 2026-10-31** (4 months, includes summer, Mawlid, school start, pay periods), then retrain on everything for November.
4. **Baseline**: "same hour last week" (seasonal naive, lag 168h). It is simple and honest, and it already captures day × hour.
5. **Target**: volume **relative to recent level** (e.g. ratio to the mean of the last 28 days, same hour), to handle growth (trap #4).
6. **Event features**: one column per **category** (or event_type), with values 0/1 or `confidence_level`. Add "days before event" for pre-Eid. Only `approuvé` declared events count (plus `organisation_uniquement` only for its own bank). Rejected events never count.
7. **Metrics**: MAE and WAPE (weighted % error, robust to zeros) per horizon. Peak recall and false-alarm rate, using labels + a "top 5% hours" definition.
8. **Wording**: capacity exists in `banks.csv`, so we *can* show "% of nominal capacity". But alerts stay "expected volume peak" unless we explicitly show that ratio.
9. **Store statuses as ASCII codes in the DB** (`confirme`, `estime`, `propose`, `approuve`, `rejete`, `en_attente`, `publie_immediatement`, `soumis_validation`, `organisation_uniquement`). Show the French label with accents only in the UI. This avoids encoding bugs across Python/JS/DB.
