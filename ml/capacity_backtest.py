"""Train terminal LightGBM challengers and replay capacity warnings.

Run with python -m ml.capacity_backtest after the ML-4 training stage.
Install matplotlib==3.11.2 for the three PNG reports.
"""

import json

import lightgbm as lgb
import numpy as np
import pandas as pd

from ml.config import (
    CHANNELS, HORIZONS, KEY, ML4_REPORTS, TEST_END, TEST_START, TRAIN_END,
    TUNING_END, VALID_END, VALID_START,
)
from ml.evaluate import _load_models
from ml.events import declared_event_matches
from ml.features import add_context, add_trends, build_features, relative_target
from ml.train import PARAMETERS, THREADS, prepare_training, read_inputs, score_volumes, snapshot_hashes, to_volume


OUTPUT = ML4_REPORTS / "capacity_backtest"
CAPACITY_WARNING = 0.85
HISTORY_GUARD_QUANTILE = 0.95
EVENT_SHRINKAGE = 4
VARIANTS = {
    "trend": {},
    "trend_regularized": {"num_leaves": 23, "min_data_in_leaf": 120, "lambda_l2": 4.0},
}


def fit_challenger(train, tune, original, params):
    columns = original.feature_name() + ["recent_same_hour", "seasonal_change", "weekly_level_change"]
    weights = 1 + train.normal
    training = lgb.Dataset(train[columns], label=relative_target(train.tx_count, train.normal),
                           weight=weights / weights.mean())
    validation = lgb.Dataset(tune[columns], label=relative_target(tune.tx_count, tune.normal), reference=training)
    actual = tune.tx_count.to_numpy()
    normal = tune.normal.to_numpy()
    first_half = tune.ts.dt.day.le(15).to_numpy()
    periods = (first_half, ~first_half)

    def may_wape(ratios, _dataset):
        errors = np.abs(to_volume(ratios, normal) - actual)
        return "mean_may_wape", np.mean([errors[p].sum() / actual[p].sum() for p in periods]), False

    return lgb.train({**PARAMETERS, "objective": original.params["objective"].split()[0], **params},
                     training, num_boost_round=520, valid_sets=[validation],
                     feval=may_wape, callbacks=[lgb.early_stopping(35, verbose=False)])


def learn_event_factors(tx, events):
    history = tx.loc[tx.ts.le(TRAIN_END), [*KEY, "tx_count"]]
    normal = build_features(history, max(HORIZONS))[[*KEY, "normal"]]
    history = history.merge(normal, on=KEY, validate="one_to_one").dropna()
    history = history.loc[history.normal.gt(0)].reset_index(drop=True)
    samples = []
    for event, indices in declared_event_matches(events, history[KEY], history.ts):
        by_channel = history.iloc[indices].groupby("channel", observed=True)[["tx_count", "normal"]].sum()
        samples.append(by_channel.reset_index().assign(category=event["category"], event_id=event["event_id"]))
    samples = pd.concat(samples, ignore_index=True)
    event_totals = samples.groupby(["category", "channel", "event_id"], observed=True).sum()
    event_log_lift = np.log((event_totals.tx_count / event_totals.normal).clip(0.2, 2.5))
    summary = event_log_lift.groupby(level=["category", "channel"], observed=True).agg(["median", "size"])
    summary["factor"] = np.exp(summary["median"] * summary["size"] / (summary["size"] + EVENT_SHRINKAGE))
    return summary.reset_index()


def event_factors(events, features, origins, effects):
    factors = np.ones(len(features))
    for event, indices in declared_event_matches(events, features[KEY], origins):
        channels = features.channel.iloc[indices].astype("string")
        estimates = channels.map(effects.get(event["category"], {})).fillna(1).to_numpy()
        replace = np.abs(np.log(estimates)) > np.abs(np.log(factors[indices]))
        factors[indices[replace]] = estimates[replace]
    return factors


def score_candidates(tune, predictions):
    summaries = {}
    for name, predicted in predictions.items():
        halves = []
        for mask in (tune.ts.dt.day.le(15), tune.ts.dt.day.gt(15)):
            halves.append(score_volumes(tune.tx_count[mask], predicted[mask], tune.normal[mask])["wape"])
        summaries[name] = {
            "wape_may_1_15": halves[0], "wape_may_16_31": halves[1], "selection_wape": float(np.mean(halves)),
            **score_volumes(tune.tx_count, predicted, tune.normal),
        }
    return summaries


def volume_prediction(model, features):
    return to_volume(model.predict(features[model.feature_name()], num_threads=THREADS), features.normal)


def period_points(grid, banks, events, horizon, start, end):
    # Every evaluated origin comes after the previous phase's target cutoff,
    # and all three horizons are compared on exactly the same target hours.
    first = start + pd.Timedelta(hours=max(HORIZONS) - 1)
    selected = grid.loc[grid.ts.between(first, end)].reset_index(drop=True)
    origins = selected.ts - pd.Timedelta(hours=horizon)
    features = add_trends(add_context(selected, events, banks, origins, horizon))
    return features, origins


def total_banks(points, banks):
    columns = ["observed", "previous", "forecast"]
    grouped = points.groupby(["ts", "as_of", "bank_id"], observed=True)
    totals = grouped[columns].sum(min_count=len(CHANNELS)).reset_index()
    totals["capacity"] = totals.bank_id.astype("string").map(banks.set_index("bank_id").capacity_tx_per_hour)
    if totals.capacity.isna().any() or totals.capacity.le(0).any():
        raise ValueError("Every bank needs a positive nominal capacity")
    return totals


def choose_margin(totals):
    comparable = totals.dropna(subset=["observed", "forecast"])
    observed = comparable.observed / comparable.capacity
    predicted = comparable.forecast / comparable.capacity
    crossing = observed.ge(CAPACITY_WARNING)
    required = (CAPACITY_WARNING - predicted[crossing]).max() if crossing.any() else 0
    tail = (observed - predicted).quantile(HISTORY_GUARD_QUANTILE)
    return float(max(0, required, tail)), int(crossing.sum())


def flags(totals, column, margin=0.0):
    return (totals[column] / totals.capacity + margin).ge(CAPACITY_WARNING - 1e-12)


def capacity_scores(totals, column, margin=0.0, truth_threshold=CAPACITY_WARNING):
    comparable = totals.dropna(subset=["observed", column])
    truth = (comparable.observed / comparable.capacity).ge(truth_threshold)
    predicted = flags(comparable, column, margin)
    tp = int((truth & predicted).sum())
    fp = int((~truth & predicted).sum())
    fn = int((truth & ~predicted).sum())
    tn = int((~truth & ~predicted).sum())
    return {
        "n": len(comparable), "observed_crossings": tp + fn, "warnings": tp + fp,
        "tp": tp, "fp": fp, "fn": fn, "tn": tn,
        "recall": tp / (tp + fn) if tp + fn else None,
        "false_alarm_share": fp / (tp + fp) if tp + fp else None,
        "false_positive_rate": fp / (fp + tn) if fp + tn else None,
    }


def warning_report(calibration, test, horizon):
    targeted, calibration_crossings = choose_margin(calibration)
    # The highest June underprediction also guards against rare errors that
    # happened below the warning line. Both margins are frozen before scoring.
    worst_shortfall = ((calibration.observed - calibration.forecast) / calibration.capacity).max()
    margin = max(targeted, float(worst_shortfall))
    test["risk"] = flags(test, "forecast", margin).where(test.forecast.notna())
    test["observed_85"] = test.observed.ge(test.capacity * CAPACITY_WARNING).where(test.observed.notna())
    plot_forecasts(test, horizon, margin, OUTPUT / f"forecast_{horizon}h.png")
    test.to_csv(OUTPUT / f"forecast_{horizon}h.csv", index=False)
    return {
        "calibration_start": str(calibration.ts.min()), "calibration_end": str(calibration.ts.max()),
        "test_start": str(test.ts.min()), "test_end": str(test.ts.max()),
        "margin_fraction_of_capacity": margin, "targeted_margin_fraction": targeted,
        "june_observed_crossings_85": calibration_crossings,
        "calibration_guarded_85": capacity_scores(calibration, "forecast", margin),
        "test_original_85": capacity_scores(test, "previous"),
        "test_selected_85": capacity_scores(test, "forecast"),
        "test_targeted_85": capacity_scores(test, "forecast", targeted),
        "test_guarded_85": capacity_scores(test, "forecast", margin),
        "test_guarded_nominal_capacity": capacity_scores(test, "forecast", margin, truth_threshold=1.0),
        "test_max_observed_fraction": float((test.observed / test.capacity).max()),
    }


def plot_forecasts(totals, horizon, margin, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.dates as mdates
    import matplotlib.pyplot as plt
    from zoneinfo import ZoneInfo

    fig, axes = plt.subplots(2, 1, figsize=(13, 7), sharex=True, layout="constrained")
    fig.suptitle(f"+{horizon} h | Historical replay of nominal capacity warnings", fontsize=17, x=0.53)
    for ax, bank in zip(axes, ("BNK_02", "BNK_05")):
        rows = totals.loc[totals.bank_id.eq(bank)].sort_values("ts")
        rows = rows.loc[rows.ts.ge(rows.ts.max().normalize() - pd.Timedelta(days=13))]
        risks = flags(rows, "forecast", margin)
        crossed = rows.observed.ge(rows.capacity * CAPACITY_WARNING)
        missed = crossed & ~risks
        capacity = rows.capacity.iloc[0]
        ax.set_title(f"{bank}  |  nominal capacity {capacity:,.0f} tx/h", loc="left")
        ax.plot(rows.ts, rows.observed, color="#202b39", lw=1.5, label="Actual")
        ax.plot(rows.ts, rows.forecast, color="#2766ba", lw=1.2, label="LightGBM forecast")
        ax.scatter(rows.ts[risks], rows.forecast[risks], marker="^", color="#c82733", edgecolors="white",
                   linewidths=0.35, s=34, zorder=4, label="Capacity warning")
        ax.scatter(rows.ts[missed], rows.observed[missed], marker="x", color="#75256b",
                   s=38, zorder=4, label="Missed 85% crossing")
        ax.axhline(capacity * CAPACITY_WARNING, color="#995810", lw=1, ls="--", label="85% of nominal capacity")
        ax.axhline(capacity, color="#727b89", lw=1, ls=":", label="Nominal capacity")
        ax.set_ylabel("Transactions / hour")
        ax.grid(axis="y", color="#dce2e7", alpha=0.75)
    axes[0].legend(loc="lower left", ncol=3, fontsize=8)
    tz = ZoneInfo("Africa/Algiers")
    axes[-1].xaxis.set_major_locator(mdates.DayLocator(interval=2, tz=tz))
    axes[-1].xaxis.set_major_formatter(mdates.DateFormatter("%d %b", tz=tz))
    axes[-1].set_xlabel(
        f"Target time in Algeria | Red markers use forecast + {margin:.1%} of nominal capacity versus the 85% warning line"
    )
    fig.savefig(path, dpi=155)
    plt.close(fig)


def run_horizon(horizon, tx, banks, events, original, effects):
    training, tuning = prepare_training(tx.loc[tx.ts.le(TUNING_END)], banks, events, horizon)
    training, tuning = add_trends(training), add_trends(tuning)
    models = {"previous": original}
    for name, params in VARIANTS.items():
        models[name] = fit_challenger(training, tuning, original, params)
        print(f"H{horizon} {name}: {models[name].best_iteration} boosting rounds", flush=True)
    tuning_effect = event_factors(events, tuning, tuning.ts - pd.Timedelta(hours=horizon), effects)
    tuning_predictions = {}
    for name, model in models.items():
        predicted = volume_prediction(model, tuning)
        tuning_predictions[name] = predicted
        tuning_predictions[f"{name}+events"] = predicted * tuning_effect
    tuning_scores = score_candidates(tuning, tuning_predictions)
    winner = min(tuning_scores, key=lambda name: tuning_scores[name]["selection_wape"])
    selected, _, uplift = winner.partition("+")
    print(f"H{horizon} selected from May: {winner}", flush=True)
    grid = build_features(tx, horizon)
    observations = tx.set_index(KEY).tx_count
    totals = []
    volume_test = {}
    for start, end in ((TUNING_END + pd.Timedelta(hours=1), VALID_END), (TEST_START, TEST_END)):
        features, origins = period_points(grid, banks, events, horizon, start, end)
        points = features[KEY].assign(as_of=origins)
        points["observed"] = observations.reindex(pd.MultiIndex.from_frame(points[KEY])).to_numpy()
        factors = event_factors(events, features, origins, effects)
        if start == TEST_START:
            for name, model in models.items():
                prediction = volume_prediction(model, features)
                for candidate, estimate in ((name, prediction), (f"{name}+events", prediction * factors)):
                    valid = points.observed.notna() & np.isfinite(estimate)
                    volume_test[candidate] = score_volumes(points.observed[valid], estimate[valid], features.normal[valid])
        points["previous"] = volume_prediction(original, features)
        points["forecast"] = volume_prediction(models[selected], features)
        if uplift:
            points["forecast"] *= factors
        totals.append(total_banks(points, banks))
    if selected != "previous":
        models[selected].save_model(str(OUTPUT / f"selected_h{horizon}.txt"))
    calibration, test = totals
    result = {
        "selected": winner, "boosting_rounds": {name: model.current_iteration() for name, model in models.items()},
        "may": tuning_scores, "test_volume": volume_test,
        **warning_report(calibration, test, horizon),
    }
    print(f"H{horizon} margin {result['margin_fraction_of_capacity']:.2%}: {result['test_guarded_85']}", flush=True)
    return result


def main():
    _, originals, _ = _load_models()
    fingerprints = snapshot_hashes()
    tx, banks, events = read_inputs(TEST_END)
    OUTPUT.mkdir(parents=True, exist_ok=True)
    learned = learn_event_factors(tx, events)
    learned.to_csv(OUTPUT / "event_factors.csv", index=False)
    effects = {category: rows.set_index("channel").factor.to_dict()
               for category, rows in learned.groupby("category", observed=True)}
    history = total_banks(tx.assign(as_of=tx.ts, observed=tx.tx_count, previous=np.nan, forecast=np.nan), banks)
    fraction = history.observed / history.capacity
    result = {
        "source_sha256": fingerprints, "capacity_warning_threshold": CAPACITY_WARNING,
        "historical_observed_at_nominal_capacity": int(fraction.ge(1).sum()),
        "historical_max_observed_fraction": float(fraction.max()),
        "horizons": {str(h): run_horizon(h, tx, banks, events, originals[h], effects) for h in HORIZONS},
    }
    if snapshot_hashes() != fingerprints:
        raise RuntimeError("Input files changed during the experiment")
    (OUTPUT / "metrics.json").write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
