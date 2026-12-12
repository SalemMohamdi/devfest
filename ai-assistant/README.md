# Forecast assistant

The package builds French answers and source references from saved forecast, alert, and event records. Its functions accept ordinary Python dictionaries and return JSON-compatible results.

| Question | Function | Evidence |
|---|---|---|
| Quel est le prochain pic prévu ? | `answer_next_peak` | The first future hour flagged by the platform, with its volume and range. |
| Quelle est la prévision à 10 h ? | `explain_forecast_hour` | The saved main estimate at the requested hour, its range, and the usual level when available. |
| Pourquoi ce volume à +1 h, +24 h ou +168 h ? | `explain_forecast` | Saved hourly forecasts, comparison to the usual level, event estimates, uncertainty, historical evaluation and any verified hourly contributions. |
| Est-ce comparable à l’Aïd de l’an dernier ? | `compare_past_event` | Forecast and historical volumes aligned by relative hour in comparable recurring events. |
| Pourquoi le volume observé diffère-t-il ? | `explain_deviation` | A replay observation, its deviation from the saved forecast, and overlapping event or label records as hypotheses. |
| Pourquoi cette alerte ? | `explain_alert` | The recorded reason, alert status, priority, horizon, suggested check, and linked events visible to the user. |
| Que vérifier pendant la relève ? | `summarize_alerts` | New alerts overlapping the requested period, with a default of 24 hours and priority ordered before time. |
| Quelles heures sont à surveiller ? | `forecast_watchlist` | Bank/channel forecast hours where the main estimate sits below the volume threshold and the upper bound reaches it. |
| Y a-t-il une déclaration qui chevauche cette période ? | `find_event_overlaps` | Visible declarations for the selected bank with overlapping hours and shared channels. |
| Que veut dire « vers le 15 » pour le brouillon ? | `interpret_event_date` | An estimated date hint and any competing days that need clarification. |

## Run the sample tests

From the repository root, with Python 3.11 or later:

```bash
cd ai-assistant
python3 -m unittest discover -s tests -v
```

The tests use synthetic forecasts, alerts, and events. They require only Python's standard library.

## Run it in the app

Set `ASSISTANT_PROVIDER=gemini` and `GEMINI_API_KEY` in the root `.env`, restart FastAPI and click the round assistant button at the bottom right. For Groq, set `ASSISTANT_PROVIDER=groq` and `GROQ_API_KEY`. The selected provider extracts an intent or draft from a synthetic question. FastAPI resolves bank and channel scope and supplies the facts. It uses the saved forecast when current and computes an in-memory forecast when a saved run is unavailable. The user opens the declaration form to submit a draft or starts a read-only comparison with the **Comparer les prévisions** button.

```python
from forecast_assistant import answer_next_peak

reply = answer_next_peak(
    saved_forecast,
    authorized_bank_id=resolved_bank_id,
    channel=selected_channel,
)
```

For `explain_alert`, pass the saved alert and the current visible linked events. Pass a forecast with its `explanations` only when it matches the alert's bank and run. The recorded reason describes the peak against its usual level. Any event-effect figure describes the estimated effect over that event's hours and channels. The threshold used at creation is unavailable in the saved alert unless it appears in its recorded reason.

For `summarize_alerts`, pass the current platform `as_of` and an optional `hours` window. For `forecast_watchlist`, pass the effective volume rule that the app resolved for the bank and channel. It uses the configured absolute threshold and relative rule with its minimum volume. Its `hours` list includes timestamps, estimates, ranges, and thresholds for display.

For `find_event_overlaps`, pass a concrete authorized bank, the proposed `start` and `end`, the `channels`, and visible event records. Its `events` list shows matching periods and shared channels for review.

## Forecast explanations and replay

- `explain_forecast` returns the exact saved +1, +24 and +168 hour points, or a single point with `at`. Pass an `audience` of `operations`, `bank_admin`, `bank_user` or `manager` for different wording. Pass the saved model metrics and `history_span_hours` when known. Evaluation scores describe historical test points for the recorded engine, and limited evidence gets an explicit confidence note.
- `hours[].attribution.top_drivers` and `hours[].attribution.breakdown` provide the data for a drivers tab. Pass `PointAttribution` records for the same run, bank, channel and hour. Their base and signed contributions are in tx/h. The reply checks that they add up to the saved estimate and reports discrepancies. The contribution percentages use the total forecast as the denominator.
- The CatBoost adapter computes hourly contributions using the served ensemble and checks that they reconcile with the forecast. It shows signed shares for seasonal factors and event features. Individual event effects use a comparison with that event removed. Historical model importance and the recorded event-period effects remain available at their original level of detail.
- `compare_past_event` takes a visible event ID and authorized hourly history for the same series. It matches a confirmed earlier occurrence with the same category and title apart from years. It pairs the saved forecast and observations at equal offsets from each event's start and reports the number of hours compared. Missing observations are skipped and observed zeros count.
- `explain_deviation` uses the point's saved `observed` value. Its optional `labels` follow the column names in `peak_labels_train.csv`. It cites observations, visible rejected declarations, maintenance windows and historical annotations as evidence for hypotheses.
- `interpret_event_date` supplies an `estime` hint for a calendar draft. For example, « vers le 15 » yields an indicative day of 15 and asks for confirmation of the month and hours. Persisting changes to a calendar entry or submitting a bank declaration uses the existing human-controlled workflow.

Each reply includes `answer`, `status`, and `sources`. The frontend can resolve alert and event source IDs to its existing links. An empty checked result has its own status, such as `no_alerts` or `no_watch`. An unavailable or out-of-scope record returns `unavailable` with an empty source list.
