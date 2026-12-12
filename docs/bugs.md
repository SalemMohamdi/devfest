# Bugs and QA log (DO-8)

How to use this file: one row per bug. **Severity:** P0 = breaks the demo or a security / challenge rule · P1 = wrong or misleading number or wording on a demo screen · P2 = visible but minor · P3 = polish.
Every P0 must have an owner before the next sync. When a bug is fixed, set **Status** to `fixed (date)` and keep the row.

## Bug list

| ID | Found | What happens | Where | Sev. | Owner | Status |
|---|---|---|---|---|---|---|
| BUG-01 | 2026-12-11, QA pass | The validation queue says **"Si approuvé : +7 %"** for DEC_0054 (BNK_01, ticketing) and DEC_0043 (BNK_04), but the API's estimated effect is **+51 %** and **+38 %**. The page compares the scenario with the forecast on the **bank total (all channels)**, so an event that concerns one channel is diluted. The dashboard shows +51 % for the same event, so the two screens disagree. **Fix:** show the event's own `effect_pct` (and range) from `GET /forecasts?bank_id=…&scenario=true` → `explanations`. | `frontend/src/pages/Validation.jsx` → `scenarioPct()` | P1 | M3 (FE-6) | **fixed (2026-12-11)**: the card uses the event's own `effect_pct` from the scenario forecast; now +51 % and +38 %, same as the dashboard. The old curve calculation stays only as a fallback for mock data. |
| BUG-02 | 2026-12-11, QA pass | One approved 12-hour event (DEC_0055, Nov 6 10:00–22:00, ECOMMERCE) produced **4 separate alerts** on the same channel (ALR_0597 → ALR_0600: 10–14 h, 16–17 h, 19–20 h, 22 h). The engine groups consecutive peak hours only, so a 1–2 hour dip splits one event into several alerts. **Fix:** merge groups of the same bank × channel separated by ≤ 2 h, or that share the same linked event. Recount alerts afterwards (today 24 per run). | `backend/app/services/alerts.py` | P2 | M2 | **fixed (2026-12-11)**: peak hours separated by a dip of up to 2 hours (`MAX_GAP_HOURS`) stay in one alert. DEC_0055 now makes **1** alert (10:00 → 22:00). A run for all banks: 24 → **14** alerts, all linked to an event. Test: `test_short_dips_do_not_split_an_alert`. |
| BUG-03 | 2026-12-11, QA pass | The Audit page shows raw codes inside comments of the 249 seeded rows, e.g. "Déclaration initiale (**soumis_validation**) : …". CLAUDE.md §6: never show a raw code. The comment text is written by the seed from the CSV. **Fix:** in `seed.py`, write the French label of the visibility in that comment (or have the Audit page replace known codes). | `backend/scripts/seed.py` (comment text) · `frontend/src/pages/Audit.jsx` | P2 | M2 | **fixed (2026-12-11)** in `seed.py`: the 34 comments get the French label ("soumis à validation", "ma banque uniquement"). Shows after the next `python -m backend.scripts.seed` (existing audit rows are never edited: append-only). Test: `test_seeded_audit_comments_have_no_raw_code`. |
| BUG-04 | 2026-12-11, FE-8 | The Model page lists the most influential factors with their technical names (`lag_1`, `recent_vs_week_log_ratio`, `event_eid_day`…). CLAUDE.md §6: no raw code on screen. **Fix:** French names for the top factors in `fr.js` (e.g. `model.features`), used by the page. | `frontend/src/pages/ModelQuality.jsx`, `frontend/src/i18n/fr.js` | P2 | M4 (labels) + M3 | **fixed (2026-12-11)**: `featureLabel()` in `fr.js` gives a French name to all 90 model inputs (fixed names in `fr.model.features`, rules for the families: "Volume il y a 1 j", "Volume sur 1 sem. (moyenne)", "Événement : Jour de l'Aïd"…). The Model page uses it; no raw name left on screen. |
| BUG-05 | 2026-12-11, FE-7 | The dashboard panel of event effects is titled "Événements liés" because `fr.js` has no key for it. **Fix:** add e.g. `forecast.effectsTitle: "Effet estimé des événements"` and use it in `EventEffects.jsx`. | `frontend/src/components/EventEffects.jsx` | P3 | M4 | **fixed (2026-12-11)**: new key `forecast.effectsTitle` = "Effet estimé des événements", used by `EventEffects.jsx`. |
| BUG-06 | 2026-12-11, QA pass | Security checklist **check 6** can't be run as written: DEC_0026 (Nov 15–16) is outside the 168 hours forecast from the demo clock (Oct 31 23:00 → Nov 7 23:00), so no forecast covers it. **Fix:** rewrite check 6 with an event inside Nov 1–7 (e.g. declare one for BNK_02 in that week), or run it in replay. The isolation itself is tested: BNK_02's events are never sent to BNK_01's forecast (`test_isolation.py`, `test_ml_integration.py`). | `docs/security_checklist.md` | P2 | M4 | **fixed (2026-12-11)**: check 6 rewritten with an event created inside the forecast week (BNK_02 admin, internal, Nov 4, MOBILE). Dry run passed: DEC_0056, BNK_02 +51.2 %, BNK_01 unchanged, B01 user 404. |
| BUG-07 | 2026-12-11, after fixes | `test_ml_integration.py` failed when the demo database already held a BNK_01 declared event on the test's time slot (DEC_0054, Nov 3): its effect hid the test event's. | `backend/tests/test_ml_integration.py` | P2 | M2 | **fixed (2026-12-11)**: the test now picks a day of the forecast week with no other BNK_01 declared event. 243 tests pass. |
| NOTE-01 | 2026-12-11, after fixes | Not a bug, a model choice to know for the demo: when two declared events of the same bank overlap, `ml/predict.py` keeps the **strongest** factor per hour (it does not multiply them). So each of two identical overlapping events shows an estimated effect of about 0 %, because removing one changes nothing. | `ml/predict.py` (line ~384), `ml/uplift.py` | — | M1 (to confirm / document in the model card) | open |
| NOTE-02 | 2026-12-12, automatic refresh | Same root as NOTE-01, but between an **approved** and a **pending** event: when a bank has a pending event overlapping an approved one (same hours, same channel), `explain()` compares "with / without" over approved + pending together (it adds the pending events when a scenario is asked). Removing either changes nothing, so the approved event gets **no « Effet estimé » line**, although it does raise the main forecast. Suggestion: compute the explanations of approved/confirmed events on the official events only, and the pending ones on top of them. | `ml/predict.py` `explain()` (lines ~399-416) | — | M1 | open |

**No P0 bug found.** Every security rule tested held (see the log below).

## Before the demo (not bugs)

- The demo database now holds QA and test data: events **DEC_0051 → DEC_0056**, extra forecast runs and alerts. Reset it: `python -m backend.scripts.seed`.
- The default alert rule is back at **+30 %** (it was set to +20 % and back during the DO-7 check; both changes are in the audit log).

## QA log — 2026-12-11

Setup: real API (`ml9_per_horizon_selection`, LightGBM), real frontend on :5173, demo clock `AS_OF = 2026-10-31T23:00+01:00`. Automated tests at the same time: **241 passed** (`pytest backend/tests ml/tests`).

### 1. Every page × role (in the browser)

Each page was opened logged in as the role, then checked for: the page loads, access refused where it should be, no raw code and no forbidden word ("surcharge", "saturation", "overload", "crash", `undefined`, `NaN`, `null`).

| Page | `USR_ADM_00` (central admin) | `USR_B01_ADM` (bank admin) | `USR_B01_U01` (bank user) | `USR_B02_U01` (bank user) |
|---|---|---|---|---|
| Menu | 8 entries (all) | 7 (no Administration) | 5 (no Validation, Audit, Administration) | 5 (same as B01 user) |
| Tableau de bord | ✓ | ✓ | ✓ | ✓ |
| Calendrier | ✓ | ✓ | ✓ | ✓ |
| Déclarer un événement | ✓ | — | ✓ | — |
| Validation | ✓ (BUG-01) | ✓ (own internal events only; queue empty) | refused ✓ | — |
| Alertes | ✓ | ✓ | ✓ | ✓ |
| Qualité du modèle | ✓ (BUG-04) | — | ✓ | — |
| Audit | ✓ (BUG-03) | ✓ (BUG-03) | refused ✓ | refused ✓ |
| Administration | ✓ | refused ✓ | refused ✓ | — |

"—" = not opened in this pass. "refused ✓" = typed the address directly: the page shows "Accès refusé" and the API answers 403.

### 2. Full journey: declare → validate → forecast → alert → acknowledge (live API, 5 accounts)

All 22 steps passed. Event used: **DEC_0055** (ticketing, BNK_01, ECOMMERCE, Nov 6 10:00–22:00, impact élevé).

| # | Step | Result |
|---|---|---|
| 1 | BNK_01 user declares it as "Publié immédiatement" | forced to **En attente / Soumis à validation** ✓ |
| 2 | BNK_02 user opens it | **404** ✓ |
| 3 | BNK_01 forecast while pending | unchanged (10 341 → 10 341 tx on the event hours) ✓ |
| 4 | "Si approuvé" curve | rises 10 341 → 15 634 ✓ |
| 5 | Central admin's queue | listed ✓ |
| 6 | BNK_01 user approves | **403** ✓ |
| 7 | BNK_02 admin approves | **404** ✓ |
| 8 | Reject without a comment | **422** ✓ |
| 9–10 | Central admin approves | approved, and a new forecast run is made ✓ |
| 11 | BNK_01 forecast | rises on the event hours, "Effet estimé : +51.2 %" ✓ |
| 12 | BNK_02 forecast | never contains the event ✓ |
| 13 | BNK_02 user opens it after approval | 200 (public now) ✓ |
| 14–15 | BNK_01 alerts | only BNK_01, 4 linked to DEC_0055 (BUG-02) ✓ |
| 16 | BNK_01 user acknowledges ALR_0597 with a comment | 200 ✓ |
| 17 | BNK_02 user acknowledges a BNK_01 alert | refused ✓ |
| 18 | Event history | CREATE then APPROVE ✓ |
| 19 | BNK_01 admin's audit | no actor from another bank (55 rows) ✓ |
| 20 | BNK_01 user opens the audit | **403** ✓ |
| 21 | BNK_01 admin / user on admin routes | **403** ✓ |
| 22 | BNK_01 user opens DEC_0026 (BNK_02 internal) | **404** ✓ |

### 3. Earlier checks reused (same day)

- DO-7: changing the default threshold +30 % → +20 % gives 24 → 56 alerts; restored to 30 %.
- FE-7 / FE-8: effects panel, "si approuvé" switch and Model page checked as BNK_01 user, numbers equal to `metrics.json`.
- No server error during the pass. The only browser console error is the expected 403 when the bank user opens a blocked page.

### Not covered by this pass

- Manual UI checks 1 and 5 of `docs/security_checklist.md` are covered by the menu table above and by the calendar badge seen in FE-4; the checklist's "Result / date" column is still to be filled in by M4.
- Phone / small screen layout.
- Creating a category, creating or deactivating an account from the Administration page (the API side is covered by `test_admin.py`).
