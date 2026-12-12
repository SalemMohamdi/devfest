# Submission checklist — Challenge 04 · Transaction Forecast

Checked against the challenge PDF (14 pages) on the local repository. ✅ = done and verified · ⚠️ = done but weak · ❌ = missing.

## 1. What the submission must contain (PDF p. 13–14)

| Requirement | Status | Where / what to do |
|---|---|---|
| Public Git repository with source, forecasting solution, web dashboard, config files | ✅ code is there | Make sure the repo is **public** before the deadline. |
| Team name and members | ❌ **to fill** | README, `_TODO_` line at the top. |
| Repository URL | ✅ | README, top. |
| Deployed application URL (if available) | ✅ none, by choice | README says so. The jury runs `docker compose up --build`. |
| Install and run commands | ✅ | README "Quick start (jury)": Option A Docker, Option B without Docker. |
| Forecasting approach and technologies | ✅ | README "Forecasting and results" + `docs/model_card.md`. |
| **Disclosure of all AI tools and models used during development** | ⚠️ **to complete** | README lists Claude Code and the in-app Gemini / Groq. Each member adds what else they used (last `_TODO_`). |
| README: setup, architecture, how to reproduce the demo | ✅ | README + `docs/HOW_IT_WORKS.md`. |
| **Last commit tagged `final`** | ❌ | `git tag final` then `git push origin final`, after the last merge. The jury evaluates that commit only. |
| No personal data, PAN or individual transactions | ✅ | Only the synthetic student pack; demo password comes from `.env`. |

## 2. Mandatory journey (PDF p. 2, 8, 10)

"Add an event → generate a forecast → visualize it → trigger an alert" — ✅ verified on the API and the UI (README Quick start steps 1–5; DO-8 in `docs/bugs.md`).
Three roles, one central admin, two banks — ✅ (`USR_ADM_00`, `USR_B01_*`, `USR_B02_*`).

## 3. Evaluation criteria

| # | Criterion (weight) | What we have | Status | Improvement |
|---|---|---|---|---|
| 1 | **Forecast quality (20 %)** | Time split train ≤ 2026-04-30 / val May–June / test Jul–Oct. LightGBM beats the seasonal baseline at all 3 horizons on test WAPE: **17.6 % vs 27.8 % (+1 h), 18.7 % vs 28.6 % (+24 h), 19.7 % vs 28.7 % (+7 days)**. MAE, 80 % band coverage (82–83 %), false-alarm rate (35–47 % vs 78–83 %) reported. | ✅ / ⚠️ | **Peak recall is low: 19 % (+1 h), 15 % (+24 h), 9 % (+7 days, below the baseline's 15 %).** The model under-predicts extremes. Say it openly in the pitch and the model card ("we favour few false alarms"), or ask M1 whether a lower peak threshold for alerts raises recall without too many false alarms. |
| 2 | **Event handling (15 %)** | Calendar with confirmé / estimé / proposé; declared events with the 3 visibility rules; approved event changes the forecast (+38 % in the demo); "si approuvé" scenario; estimated effect with range. | ✅ | Show one event with a negative effect (Eid / maintenance) in the demo: proves effects aren't just "+". |
| 3 | **Dashboard usefulness (15 %)** | History + forecast on one time scale, band, peaks, events, alerts, next-peak card. Filters: bank (central), channel, **category (added today)**, period 24 h / 7 days. Model quality line on the dashboard (**added today**). Calendar page, wall screen. | ✅ | Optional: the "observed vs forecast" replay is only on the Model page; mention it in the demo. |
| 4 | **Innovation & explainability (15 %)** | Direct models per horizon, log-ratio to usual level, quantile bands calibrated on validation, effect = forecast with vs without the event, French factor names, "estimation, pas une certitude" everywhere. **Smart Window Advisor** and **"Pics inexpliqués"** learning loop. | ✅ | In the pitch, explain one effect in one sentence ("+38 %: forecast with the event vs without it, range from past similar events"). |
| 5 | **Feasibility, demo & pitch (15 %)** | Working prototype, one-command Docker demo, mock fallback, 312 automated tests, jury slides (`docs/slides/transaction_forecast_jury.html`). | ⚠️ | Script (`docs/demo_script.md`), screenshots and backup video are ready. Left: **3 timed rehearsals by the team**. |
| 6 | **Security & access (10 %)** | Isolation in `scope.py` only (403/404), 3 roles, validation rules, append-only audit, 14-point checklist with automated tests. | ✅ | Fill the "Result / date" column of `docs/security_checklist.md` after the final run. |
| 7 | **AI & Google technologies (10 %)** | Assistant page with Gemini or Groq: questions answered from platform data only, free text → event draft the user submits. | ⚠️ | Needs an API key in `.env` on the demo laptop. **Set `ASSISTANT_PROVIDER=gemini` for the demo**: the default is Groq, which is not a Google technology. |

## 4. Edge cases the jury will check (PDF p. 11–12)

| Check | Status |
|---|---|
| Labelled unusual periods (`pic_evenement`, `pic_inexplique`, `incident_baisse`, `maintenance`) used to test the model | ✅ `metrics.json` → `labels`; model card |
| Each event status handled in forecast and calendar | ✅ tests in `test_ml_integration.py`, `test_isolation.py` |
| No forecast before channel launch dates | ✅ tested |
| Wording "Pic de volume attendu", capacity only as a ratio | ✅ `test_alert_wording.py` |
| Known model limits documented | ✅ `docs/model_card.md` "Limites connues" — add the low peak recall there |
| Data quality / exploratory analysis before training | ✅ `eda/01–05` + model card |
| AI assistant receives only synthetic data, never writes | ✅ `test_assistant.py`, `ai-assistant/tests/test_read_only.py` |

## 5. To do before the deadline, in order

1. **README (5 min):** fill the two `_TODO_` lines: team name and members, other AI tools used.
2. **Gemini key** in `.env` on the demo laptop, with `ASSISTANT_PROVIDER=gemini`. Check the Assistant page once.
3. **Backup video:** `docs/demo/peakcast_demo.mp4` is git-ignored like every video. Copy it to the demo laptop and a USB stick. Screenshots are done (`docs/screenshots/`).
4. **Slides:** numbers now match the served model (CatBoost, October 2026) and the demo. Read the notes once (`N` key) and share out who says what.
5. **Security checklist:** fill the "Result / date" column of `docs/security_checklist.md`.
6. **Second laptop:** follow the README Quick start once, Docker and non-Docker.
7. **Freeze:** merge everything to `main`, make the repo public (check in a private window), `git tag final`, push the tag.
