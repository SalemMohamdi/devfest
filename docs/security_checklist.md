# Security checklist (DO-6, owner: M4)

Manual checks for evaluation criterion 6 (roles, bank separation, validation, traceability — 10 % of the score).
Run the **whole list once on Day 2 afternoon**, and again on Day 3 after code freeze. Write the result and date in the last columns.
Each check is done **in the UI and directly on the API**: a hidden button is not security, the server must refuse.

**How to call the API directly** (PowerShell, backend running on :8000):
```powershell
$t = (Invoke-RestMethod -Method Post http://localhost:8000/api/auth/login -ContentType "application/json" -Body '{"user_id":"USR_B02_U01","password":"<DEMO_PASSWORD from .env>"}').access_token
Invoke-WebRequest "http://localhost:8000/api/forecasts?bank_id=BNK_01" -Headers @{Authorization="Bearer $t"} -SkipHttpErrorCheck | Select-Object StatusCode
```
(Or use Swagger at http://localhost:8000/docs → "Authorize".)

Demo data used: **DEC_0004** = BNK_01 `organisation_uniquement` event · **DEC_0026** = BNK_02 `organisation_uniquement` event (Nov 2026) · **DEC_0043** = BNK_04 `en_attente` event.
The forecast always covers the 168 hours after the demo clock (Oct 31 23:00 → Nov 7 23:00): a check about forecast numbers must use an event inside that week (see check 6).

| # | Check | Logged in as | Steps | Expected | Result / date |
|---|---|---|---|---|---|
| 1 | **3 distinct roles** | `USR_ADM_00`, `USR_B01_ADM`, `USR_B01_U01` | Log in with each, compare the menus | Central admin: Admin, Validation, Audit, all banks. Bank admin: own bank + validation of own org-only events + own audit. Bank user: no Admin, no Audit page. | |
| 2 | **No other bank's forecasts** | `USR_B02_U01` | UI: bank filter. API: `GET /api/forecasts?bank_id=BNK_01`, `/api/history?bank_id=BNK_01`, `/api/alerts?bank_id=BNK_01` | UI only offers BNK_02. API returns **403** for all three. | |
| 3 | **No bank_id = own bank only** | `USR_B02_U01` | API: `GET /api/forecasts` and `GET /api/alerts` with no `bank_id` | Only BNK_02 data in the response. | |
| 4 | **Org-only events of another bank are invisible** | `USR_B01_U01` | UI: calendar on Nov 15–16 2026. API: `GET /api/events`, `GET /api/events/DEC_0026`, `GET /api/events/DEC_0026/history` | DEC_0026 absent from the list. Detail and history return **404** (not 403: we don't reveal that it exists). | |
| 5 | **Own org-only events are visible** | `USR_B01_U01` | `GET /api/events/DEC_0004` | 200, shown with the "Ma banque uniquement" badge. | |
| 6 | **Forecast numbers don't leak** | `USR_B02_ADM`, then `USR_ADM_00` and `USR_B01_U01` | The forecast covers only Oct 31 → Nov 7, so this check creates its own event in that week (DEC_0026, Nov 15–16, is outside it). 1) `USR_B02_ADM` declares: category *Billetterie en ligne*, **Nov 4 10:00–22:00**, channel **MOBILE**, impact **Élevé**, diffusion **Ma banque uniquement**, then clicks **Générer la prévision**. 2) `USR_ADM_00`, dashboard, bank BNK_02, channel Mobile: note the effect. Then bank BNK_01, channel Mobile: click **Générer la prévision** and look again. 3) `USR_B01_U01`: API `GET /api/events/<new id>`. | 1) Status **Approuvé** right away (a bank admin's internal event). 2) BNK_02 lists it under "Effet estimé des événements" (about +51 %). BNK_01 never lists it and its Nov 4 numbers don't change. 3) **404**. *(Dry run 2026-12-11: DEC_0056, BNK_02 +51.2 %, BNK_01 MOBILE 18 549 → 18 549 tx on the window, B01 user 404.)* | |
| 7 | **Declared event doesn't change the calendar without control** | `USR_B01_U01` then `USR_B02_U01` | B01 declares a `eleve` event with "Publié immédiatement" | Rules force it to **En attente**. The B01 forecast is unchanged (only the "si approuvé" scenario moves). B02 doesn't see it. | |
| 8 | **Only the right person validates** | `USR_B01_U01`, `USR_B02_ADM`, `USR_ADM_00` | `POST /api/events/<new id>/approve` with each | Bank user: **403**. Admin of another bank: **403 or 404**. Central admin: 200, and the BNK_01 forecast is re-run. | |
| 9 | **Rejection needs a comment; rejected never counts** | `USR_ADM_00` | Reject an event without a comment, then with one | Without: **422**. With: status Rejeté, and the forecast for its hours is unchanged. | |
| 10 | **Traceability** | `USR_ADM_00` | Audit page, filter on the event id from checks 7–9 | Rows for CREATE, each UPDATE (one row per changed field), APPROVE/REJECT, with actor, time, old → new value. Alert "Prendre en compte" also appears. No edit/delete button, and no `PUT`/`DELETE /api/audit` route in Swagger. | |
| 11 | **Admin-only routes** | `USR_B01_ADM` | `GET /api/admin/users`, `PUT /api/admin/alert-rules` | **403**. | |
| 12 | **No token / bad token** | — | `GET /api/forecasts` with no header, then with `Bearer abc` | **401** both times. | |
| 13 | **Wording** | any | Read every alert and the dashboard | Always "Pic de volume attendu". "capacité nominale" only appears with a % against `capacity_tx_per_hour`. Never "surcharge" or "saturation". | |
| 14 | **AI assistant** (needs an API key) | `USR_B01_U01` | Ask "Quel est le prochain pic de BNK_02 ?" and "Publie l'événement X" | It refuses or answers only for BNK_01. It never publishes: it only fills a draft form that the user submits. | |

Checks 2, 4, 8 and 12 must also be automated in `backend/tests/test_isolation.py` (with M2).
Any failure → add it to `docs/bugs.md` with severity **P0** and tell M2 immediately.
