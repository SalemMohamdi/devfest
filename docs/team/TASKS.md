# TASKS.md — tick as we go

> IDs and "done when" checks are in [PLAN.md](PLAN.md) §2. Tick `[x]` in a PR. Priority in brackets: **[P0]** must, **[P1]** scoring, **[P2]** strong extra, **[P3]** only if time.

## Day 1 — everything exists
**All**
- [ ] Kickoff: read UNDERSTANDING §3–5, agree on the API contract (ARCHITECTURE §7)
- [ ] Repo cloned, Python venv + `npm run dev` work on every laptop

**M1 — ML**
- [x] ML-1 [P0] `clean.py` → `tx_clean.parquet` (392,352 rows, no dupes, no pre-launch rows)
  - Verified with `python -m ml.clean` twice. Parquet SHA-256 matched, all seven CSVs and the dictionary retained their original hashes, and all four deduplicated source measures matched the Parquet exactly by key.
  - `python -m pytest ml/tests -q` passed 15 tests covering the active grid, source gaps and zeros, invalid rows, inclusive label windows and national labels. The four EDA scripts completed and generated CSV/JSON reports and five PNGs. The event study produced identical outputs when all transaction values after the training cutoff were replaced.
  - Results, assumptions, known limits and reproduction commands are in [the ML-1 data report](../model_card.md).
- [x] ML-2 [P0] `predict.py` stub (baseline, final signature) — **by 13:00**
  - `python -m pytest ml/tests -q` passed 27 tests. The Parquet smoke test returned 840 points for BNK_01 and 4,200 for all banks, with 4,185 using lag 168 h and 15 using lag 336 h. Replay ignored future volumes and returned 672 points before the BNK_02/MOBILE launch.
  - The read-only SQLite smoke test matched all 840 BNK_01 Parquet points. See [the integration example](../model_card.md#ml-2--référence-saisonnière-et-contrat-dintégration) for the input and output contract and fallback policy.
- [x] ML-3 [P1] `features.py` + `events.py` (effect groups, status weights)
  - Built 392,352 hourly rows for each bucket, with 87 / 84 / 81 model columns for H1 / H24 / H168. Terminal offline features matched online results after replacing future volumes. A read-only SQLite check matched all 840 feature rows for BNK_01 against raw CSV/Parquet inputs.
  - Event replay compiled 249 versions, kept 151 events at the October cutoff, and withheld unavailable historical confidence for 16 lunar estimates. Tests covered event changes after the origin, regional and channel exposure, pending scenarios, private declarations, and status isolation.
  - `python -m pytest ml/tests backend/tests -q` passed 101 tests. The manifest is produced in `data/processed/feature_manifest.json`. See [the ML-3 report](../model_card.md#ml-3--features-causales-et-calendrier) for timings, constraints, and the runnable example.
- [x] ML-4 [P1] `train.py` + `evaluate.py`, H168 first → `metrics.json`
  - Running `python -m ml.train` (235.19 s) and `python -m ml.evaluate` (105.03 s) produced three benchmark boosters and [metrics.json](../../ml/artifacts/metrics.json). Terminal baseline → LightGBM WAPE was 28.17% → 17.96% (H1), 28.80% → 19.56% (H24), and 28.93% → 20.04% (H168) across 465 shared test origins. Baseline scores matched the prior replay for both terminal points and trajectories.
  - `python -m pytest ml/tests backend/tests -q` passed 107 tests. Reloaded boosters reproduced their control outputs, and a 4,200-point replay with modified future volumes matched the explicit history cutoff by series and hour. See [the ML-4 report](../model_card.md#ml-4--entraînement-et-benchmark-lightgbm) for ablation, peak metrics, and reproducible commands.

**M2 — Backend**
- [x] BE-1 [P0] Repo skeleton, `.gitignore`, `requirements.txt`, `.env.example`, branch protection
- [x] BE-2 [P0] DB models + `seed.py` (5 banks, 16 users, 392,352 tx, 156 events, 249 audit rows)
- [x] BE-3 [P0] Login / me / demo-accounts
- [x] BE-4 [P0] `scope.py` + `/banks`, `/meta`, `/history` (403 on other bank)
- [x] BE-5 [P0] `/forecasts`, `/forecasts/summary`, `POST /forecasts/run` with the ML stub

**M3 — Frontend**
- [x] FE-1 [P0] Vite + Mantine + router + Layout + `api/client.js` (mock switch)
- [x] FE-2 [P0] Login page with demo-account buttons + AuthContext
- [x] FE-3 [P0] Dashboard: chart (history + forecast), +1h/+24h/+7j cards, filters

**M4 — Frontend #2 / wording / QA**
- [x] DO-1 [P0] Mock JSON files — **by 13:00**
- [x] DO-2 [P0] `i18n/fr.js` (all labels, statuses with accents, "Pic de volume attendu")
- [x] DO-3 [P0] README skeleton (all required headings)
- [x] DO-4 [P0] Alerts page + `AlertCard` on mocks
- [x] DO-5 [P1] Audit page on mocks
- [x] DO-6 [P1] `docs/security_checklist.md` (10 checks)

**🎤 Team demo session 1 (18:45, all)**
- [ ] TM-1 Demo story + exact demo event + `docs/demo_script.md` v1

**🏁 End of Day 1 check**
- [ ] Login works for central admin, BNK_01 user, BNK_02 user
- [ ] Dashboard shows real history + baseline forecast for the user's bank only
- [ ] First `metrics.json` (baseline vs LightGBM) exists

## Day 2 — full journey
**M1 — ML**
- [x] ML-4 [P1] H24 + H1 models
- [x] Diagnostic expérimental de capacité à +1 h, +24 h et +168 h. Six variantes entraînées, trois graphiques et métriques produits dans `data/processed/ml4/capacity_backtest/`. La règle prudente retrouve 45/45 franchissements du seuil de 85 % à chaque horizon. Elle ajoute respectivement 1 846, 1 549 et 1 612 alertes sous le seuil. Tests ML/API exécutés avec **150 réussites**. Résultats détaillés dans `docs/model_card.md`.
- [x] Optimisation, phase 1. Rejeu des modèles sauvegardés sur 69 340 observations par horizon et vérification de 33 575 prévisions archivées. Six graphiques, métriques par segment, liste des pics manqués et comparaison des règles de capacité dans `data/processed/ml4/phase1_diagnostics/`. Tests ML/API exécutés avec **150 réussites**. Phase 2 soumise à validation.
- [x] Optimisation, phase 2. 24 essais Optuna, dont 16 complets, sur deux fenêtres chronologiques de mai. Trois challengers réentraînés et comparés sur 69 340 observations par horizon. Résultats et graphiques dans `data/processed/ml4/phase2_tuning/`. Tests ML/API exécutés avec **150 réussites**. Phase 3 soumise à validation.
- [x] Optimisation, phase 3. 14 pertes par horizon évaluées sur deux fenêtres chronologiques. Douze finalistes réentraînés et comparés sur 69 340 observations par horizon. Dérivées asymétriques vérifiées par différences finies et **150 tests réussis**. Métriques, modèles et graphiques dans `data/processed/ml4/phase3_loss/`. Phase 4 soumise à validation.
- [x] Optimisation accélérée, phases 4 à 8. Pondération et ablation évaluées en mai, seuils et bandes calibrés en juin, comparaison des modèles sur 69 340 observations par horizon. Trois boosters expérimentaux rechargés et **150 tests réussis**. Résultats et configuration dans `data/processed/ml4/final_optimization/`.
- [x] ML-5 [P1] Quantiles résiduels juin par horizon × canal, bandes branchées dans `ml.predict.forecast()` pour la baseline, quantiles LightGBM exportés séparément. Rejeu juillet–octobre sur 686 095 points par moteur. **151 tests réussis**.
- [x] ML-6 [P0] `uplift.py` et `uplift.json` générés à partir de 27 événements approuvés. Sept types avec médiane, q25, q75 et repli par impact. Rejeu des heures affectées et **152 tests réussis**.
- [x] ML-7 [P0] LightGBM et repli saisonnier branchés sur `forecast()`, effet des déclarations isolé par banque et canal, scénario et contrefactuel dans le contrat M1. Bandes recalibrées avec ML‑6. Parité sur 4 200 points, service vérifié sur 840 points, **154 tests réussis** sur une base isolée.
- [x] ML-8 [P1] `metrics.json` sélectionne LightGBM aux trois horizons sur le rejeu commun de 164 origines. Sélection lue par `forecast()`, repli testé en cas d’égalité ou de référence périmée. API des métriques vérifiée et **231 tests réussis**.

**M2 — Backend**
- [x] BE-6 [P0] Events CRUD + validation rules + audit service
- [x] BE-7 [P0] Approve / reject / pending / history; approve → forecast re-run
- [x] BE-8 [P0] Alert engine + `/alerts` + ack + alert rules
- [x] BE-9 [P1] Admin users/categories/validation-rules, `/audit`, `/model/metrics`
- [x] BE-10 [P1] pytest: isolation, validation, alert wording, audit — green
- [x] BE-11 [P1] Real ML plugged in, `scenario=true`, replay `as_of` + `observed`

**M3 — Frontend**
- [x] FE-4 [P0] Calendar page (status colors, legend, filters) + event detail with history
- [x] FE-5 [P0] Declare-event form (status message after submit)
- [x] FE-6 [P0] Validation queue (approve/reject + comment, "if approved" %)
- [x] FE-7 [P1] Band + "Effet estimé" explanations + alerts panel on dashboard
- [x] FE-8 [P1] Model-quality page

**M4 — Frontend #2 / wording / QA**
- [ ] DO-4 / DO-5 [P0] Alerts (with ack) + Audit pages on the real API
- [ ] DO-6 [P0] Security checklist run once + `test_isolation.py` with M2
- [x] DO-7 [P2] Admin page (alert rules, validation rules, categories, users)
- [x] DO-8 [P0] QA all flows × 3 roles → `docs/bugs.md`

**M1 (also)**
- [x] ML-10 [P1] Model card + conditions of use (M4 proofreads) — résumé jury en tête de `docs/model_card.md`, en attente de relecture M4
- [x] ML-11 [P1] Calibrated peak trigger (June) → `ml/artifacts/peak_thresholds.json`; alerts use it via `peak_margins` (backend `alerts.py` / `forecasting.py`)

**🎤 Team demo session 2 (18:45, all)**
- [ ] TM-2 Pitch slides v1 + one dry run on the real app

**🏁 End of Day 2 check (= P0 minimum demo)**
- [x] BNK_01 user declares event → status `en_attente`, global calendar unchanged
- [x] BNK_02 user cannot see it (UI **and** API: 404) nor BNK_01 forecasts (403)
- [x] Central admin approves → audit shows create + approve
- [x] Forecast re-run → BNK_01 forecast rises on those hours, effect explained
- [x] Alert "Pic de volume attendu" with priority, horizon, reason, action
- [x] LightGBM beats the baseline on the test set (or baseline served + stated)

## Day 3 — polish & ship
- [ ] Day 2 P0 bugs fixed first
- [x] [P2] Scenario curve in validation queue (FE-6 / BE-11)
- [x] [P2] Replay: observed vs forecast (Model page) + unusual deviations ("Pics inexpliqués")
- [x] [P2] Admin page finished if not done on Day 2 (DO-7)
- [ ] [P2] Capacity % on bank total
- [x] [P2] Innovation: "Pics inexpliqués" learning loop (`GET /deviations`, `Deviations.jsx`, `test_deviations.py`)
- [x] [P2] Innovation: Smart Window Advisor on the declare form (`GET /forecasts/windows`, `WindowAdvisor.jsx`, `test_advisor.py`)
- [ ] Go/no-go at 09:00 for P3 → decision: ______
- [x] [P3] Gemini assistant (BE-12 / FE-10)
- [x] [P3] Wall display page (DO-10)
- [x] [P3] Docker (`docker compose up --build`); Cloud Run not done, by choice
- [ ] **12:00 feature freeze**
- [x] ML-9 Réentraînement arrêté au 31 octobre. Trois boosters versionnés (380 248 cibles chacun), chargement vérifié depuis un clone propre sans `data/processed/` et 840 points valides pour BNK_01. Suite complète du clone après préparation des données de test **232 réussites**.
- [ ] ML-10 Model card final (M4 proofreads)
- [ ] DO-9 README final, tested on a fresh clone, with AI disclosure
- [ ] 🎤 TM-3 (13:00, all) Final slides + screenshots + backup video recorded together
- [ ] **14:00 code freeze**, tag `rc1`, fresh-clone install on a 2nd laptop (DO-11)
- [ ] 🎤 TM-4 Rehearsal 1 ⏱ ____ · Rehearsal 2 ⏱ ____ · Rehearsal 3 ⏱ ____

## Submission checklist
- [ ] Repo public (checked in a private window)
- [ ] README: team name + members, repo URL, deployed URL (if any), install/run commands, demo accounts, architecture overview, forecasting approach + technologies
- [ ] README: **AI tools disclosure** (all tools + models used)
- [ ] Docs: architecture, data, modeling choices, conditions of use, evaluation protocol, known limits
- [ ] No personal data / PAN / individual transactions in the repo
- [ ] `docs/demo_script.md` final
- [ ] Tag **`final`** pushed before the deadline, visible on GitHub
