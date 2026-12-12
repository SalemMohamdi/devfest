"""Estimate lead-up and follow-on volume factors for the live forecast release."""

import json

import numpy as np
import pandas as pd

from ml.clean import clean_transactions, load_raw
from ml.config import DECLARED_PHASE_HOURS, KEY, RAW, algiers_time
from ml.events import EventHistory, _slug, declared_event_matches, normalize_events
from ml.selection import json_fingerprint
from ml.uplift import PHASE_EFFECTS_FILE, UPLIFT_FILE, phase_rows, summarize_lifts, uplift_rows


def _supported_estimate(lifts):
    """Keep recurring shifts that predict held-out events better than a neutral factor."""
    if len(lifts) < 4:
        return None
    estimate = summarize_lifts(lifts)
    if abs(estimate["factor"] - 1) < .05 or estimate["q25"] <= 1 <= estimate["q75"]:
        return None
    values = lifts.to_numpy()
    held_out = np.array([np.median(np.delete(values, i)) for i in range(len(values))])
    if np.abs(values - held_out).sum() >= np.abs(values - 1).sum():
        return None
    return estimate


def learn_phase_effects(history, events, cutoff):
    cutoff = algiers_time(cutoff)
    width = DECLARED_PHASE_HOURS
    rows = uplift_rows(history, cutoff)
    matches = list(declared_event_matches(events, rows[KEY], rows.ts, before_hours=width, after_hours=width))
    counts = np.zeros(len(rows), dtype=np.int16)
    for _, positions in matches:
        counts[positions] += 1

    samples = []
    for event, positions in matches:
        if (event["end"].floor("h") + pd.Timedelta(hours=width) > cutoff
                or event["validated_at"] > event["start"].floor("h")):
            continue
        periods = phase_rows(event, rows.ts, positions[counts[positions] == 1])
        for phase in ("before", "after"):
            observed = rows.iloc[periods[phase]]
            if observed.ts.nunique() < width / 2:
                continue
            samples.append({
                "category": _slug(event["category"]), "phase": phase, "event_id": event["event_id"],
                "actual": observed.tx_count.sum(), "normal": observed.normal.sum(),
            })

    groups = ["category", "phase"]
    totals = pd.DataFrame(samples, columns=[*groups, "event_id", "actual", "normal"])
    by_event = totals.groupby([*groups, "event_id"], as_index=False)[["actual", "normal"]].sum()
    by_event["lift"] = (by_event.actual / by_event.normal).clip(0.2, 2.5)
    profiles = {}
    for (category, phase), group in by_event.groupby(groups):
        estimate = _supported_estimate(group.lift)
        if estimate:
            profiles.setdefault(category, {})[phase] = estimate
    return profiles


def main():
    release = json.loads(UPLIFT_FILE.read_text(encoding="utf-8"))["release"]
    cutoff = release["trained_through"]
    frames = load_raw()
    transactions, _ = clean_transactions(frames["tx"], frames["banks"], frames["labels"])
    calendar, declared, audit = (
        pd.read_csv(RAW / f"{name}.csv") for name in ("calendar_events", "declared_events", "event_audit_log")
    )
    events = EventHistory(normalize_events(calendar, declared), audit)
    artifact = {
        "trained_through": cutoff, "hours": DECLARED_PHASE_HOURS, "uplift_sha256": json_fingerprint(release),
        "by_type": learn_phase_effects(transactions, events, cutoff),
    }
    staged = PHASE_EFFECTS_FILE.with_suffix(".tmp")
    staged.write_text(json.dumps(artifact, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")
    staged.replace(PHASE_EFFECTS_FILE)
    print(json.dumps(artifact["by_type"], indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
