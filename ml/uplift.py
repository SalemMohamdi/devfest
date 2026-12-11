"""Learn declared-event volume factors and apply them to point-in-time forecasts."""

import json

import numpy as np
import pandas as pd

from ml.config import ARTIFACTS, HORIZONS, KEY, ML4_REPORTS, RAW, TRAIN_END, algiers_time
from ml.events import _slug, declared_event_matches
from ml.features import build_features

UPLIFT_FILE = ARTIFACTS / "uplift.json"
IMPACTS = ("faible", "moyen", "eleve")
NEUTRAL = {"factor": 1.0, "q25": 1.0, "q75": 1.0, "n_events": 0}


def historical_uplift(table):
    """Read the pre-refit table used in the held-out replay."""
    return {key: value for key, value in table.items() if key != "release"}


def learn_uplift(history, events, categories, cutoff):
    cutoff = algiers_time(cutoff)
    tx = history.loc[history.ts.le(cutoff), [*KEY, "tx_count"]]
    normal = build_features(tx, max(HORIZONS))[[*KEY, "normal"]]
    rows = tx.merge(normal, on=KEY, validate="one_to_one").dropna()
    rows = rows.loc[rows.normal.gt(0)].reset_index(drop=True)
    matches = list(declared_event_matches(events, rows[KEY], rows.ts))
    counts = np.zeros(len(rows), dtype=int)
    for _, positions in matches:
        counts[positions] += 1
    samples = []
    for event, positions in matches:
        if event["end"] > cutoff or event["validated_at"] > event["start"].floor("h"):
            continue
        isolated = positions[counts[positions] == 1]
        if len(isolated):
            totals = rows.iloc[isolated][["tx_count", "normal"]].sum()
            samples.append({"event_id": event["event_id"], "type": _slug(event["category"]),
                            "impact": event["impact"], "actual": totals.tx_count, "normal": totals.normal})
    samples = pd.DataFrame(samples, columns=["event_id", "type", "impact", "actual", "normal"])
    if not samples.empty:
        # Metadata comes from versions known during the event. Use the last
        # represented version and count each declaration only once.
        total = samples.groupby("event_id", sort=False)[["actual", "normal"]].sum()
        samples = samples.drop_duplicates("event_id", keep="last").set_index("event_id").drop(columns=["actual", "normal"])
        samples["lift"] = (total.actual / total.normal).clip(0.2, 2.5)
    else:
        samples["lift"] = pd.Series(dtype=float)

    def summarize(lifts):
        if not len(lifts):
            return NEUTRAL.copy()
        low, median, high = lifts.quantile([.25, .5, .75]).to_numpy()
        return {"factor": float(median), "q25": float(low), "q75": float(high), "n_events": len(lifts)}

    return {"trained_through": cutoff.isoformat(), "n_events": len(samples),
            "by_type": {_slug(name): summarize(samples.loc[samples.type.eq(_slug(name)), "lift"])
                        for name in categories},
            "by_impact": {name: summarize(samples.loc[samples.impact.eq(name), "lift"]) for name in IMPACTS}}


def declared_factors(points, events, as_of, table, *, audit=None, scenario=False):
    """Return the strongest applicable event factor and its interquartile range per point."""
    result = pd.DataFrame({"factor": 1.0, "q25": 1.0, "q75": 1.0, "event_id": None}, index=points.index)
    if not table or points.empty:
        return result
    cutoff = algiers_time(table["trained_through"])
    eligible = ((as_of >= cutoff).to_numpy() if isinstance(as_of, pd.Series)
                else np.full(len(points), algiers_time(as_of) >= cutoff))
    for event, positions in declared_event_matches(events, points[KEY], as_of, audit=audit, scenario=scenario):
        estimate = table["by_type"].get(_slug(event["category"] or ""), NEUTRAL)
        if not estimate["n_events"]:
            estimate = table["by_impact"].get(event["impact"], NEUTRAL)
        previous = result.factor.iloc[positions].to_numpy()
        wins = eligible[positions] & (abs(np.log(estimate["factor"])) > np.abs(np.log(previous)))
        result.iloc[positions[wins]] = [estimate["factor"], estimate["q25"], estimate["q75"], event["event_id"]]
    return result


def main():
    from ml.train import read_inputs, score_volumes, snapshot_hashes

    fingerprints = snapshot_hashes()
    tx, _, events = read_inputs()
    categories = sorted(pd.read_csv(RAW / "declared_events.csv").event_type.unique())
    table = learn_uplift(tx, events, categories, TRAIN_END)
    archived = pd.read_parquet(ML4_REPORTS / "test_predictions.parquet",
                               filters=[("lead", "in", list(HORIZONS))])
    evaluation = {}
    for horizon, group in archived.dropna(subset=["observed", "model"]).groupby("lead"):
        group = group.reset_index(drop=True)
        factors = declared_factors(group, events, group.as_of, table)
        affected = factors.event_id.notna()
        rows = group.loc[affected]
        evaluation[str(horizon)] = {
            "affected_rows": len(rows),
            "original": score_volumes(rows.observed, rows.model, rows.normal),
            "with_uplift": score_volumes(rows.observed, rows.model * factors.loc[affected, "factor"], rows.normal),
        }
    if snapshot_hashes() != fingerprints:
        raise RuntimeError("Source snapshot changed while estimating declared-event effects")
    data = {**table, "source_sha256": fingerprints, "evaluation": evaluation}
    staged = UPLIFT_FILE.with_suffix(".tmp")
    staged.write_text(json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")
    staged.replace(UPLIFT_FILE)
    print(f"{table['n_events']} completed approvals, {len(table['by_type'])} types", flush=True)
    for h, result in evaluation.items():
        print(f"H{h}: {result['affected_rows']} affected forecasts; "
              f"WAPE {result['original']['wape']:.2%} -> {result['with_uplift']['wape']:.2%}", flush=True)


if __name__ == "__main__":
    main()
