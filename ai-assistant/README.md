# Forecast assistant

The package builds French answers and source references from saved forecast, alert, and event records. Its functions accept ordinary Python dictionaries and return JSON-compatible results.

| Question | Function | Evidence |
|---|---|---|
| Quel est le prochain pic prévu ? | `answer_next_peak` | The first future hour flagged by the platform, with its volume and range. |
| Quelle est la prévision à 10 h ? | `explain_forecast_hour` | The saved main estimate at the requested hour, its range, and the usual level when available. |
| Pourquoi cette alerte ? | `explain_alert` | The recorded reason, alert status, priority, horizon, suggested check, and linked events visible to the user. |
| Que vérifier pendant la relève ? | `summarize_alerts` | New alerts overlapping the requested period, with a default of 24 hours and priority ordered before time. |
| Quelles heures sont à surveiller ? | `forecast_watchlist` | Bank/channel forecast hours where the main estimate sits below the volume threshold and the upper bound reaches it. |
| Y a-t-il une déclaration qui chevauche cette période ? | `find_event_overlaps` | Visible declarations for the selected bank with overlapping hours and shared channels. |

## Run the sample tests

From the repository root, with Python 3.11 or later:

```bash
cd ai-assistant
python3 -m unittest discover -s tests -v
```

The tests use synthetic forecasts, alerts, and events. They require only Python's standard library.

## Connect it to the app

The backend adapter resolves the requested scope using the signed-in user's permissions and supplies saved records the user may see. Use `ALL` only for an authorized consolidated view. The forecast snapshot uses the existing fields `run_id`, `bank_id`, `channel`, `as_of`, and `points`. Read it from saved data because the normal forecast route can generate a run when one is missing.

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

Each reply includes `answer`, `status`, and `sources`. The frontend can resolve alert and event source IDs to its existing links. An empty checked result has its own status, such as `no_alerts` or `no_watch`. An unavailable or out-of-scope record returns `unavailable` with an empty source list.
