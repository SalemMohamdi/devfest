"""Phase 3 LightGBM loss comparison. Run python -m ml.loss_backtest."""

import argparse
import json
from dataclasses import dataclass
from time import perf_counter

import lightgbm as lgb
import numpy as np
import pandas as pd

from ml.capacity_backtest import CAPACITY_WARNING, OUTPUT as CAPACITY_OUTPUT, event_factors, period_points
from ml.config import CHANNELS, HORIZONS, KEY, ML4_REPORTS, TEST_END, TEST_START, TRAIN_END, TUNING_END
from ml.features import build_features, relative_target
from ml.train import peak_flags, read_inputs, snapshot_hashes, to_volume
from ml.tune import OUTPUT as TUNING_OUTPUT, baseline_validation, fold_frames, regression_metrics


OUTPUT = ML4_REPORTS / "phase3_loss"
SCREEN_ROUNDS = 160
REFINE_ROUNDS = 420


@dataclass(frozen=True)
class Candidate:
    name: str
    objective: str
    target: str = "ratio"
    value: float | None = None
    peak_weight: bool = False

    @property
    def risk(self):
        return self.objective == "quantile"


CANDIDATES = (
    Candidate("l2", "regression_l2"),
    Candidate("l1", "regression_l1"),
    Candidate("huber", "huber", value=0.90),
    Candidate("poisson", "poisson", target="volume"),
    Candidate("tweedie", "tweedie", target="volume", value=1.5),
    *(Candidate(f"asym_{a:g}", "asymmetric", value=a) for a in (1.0, 1.25, 1.5, 2.0, 3.0)),
    Candidate("peak_weighted_l2", "regression_l2", peak_weight=True),
    *(Candidate(f"q{int(q * 100)}", "quantile", value=q) for q in (0.60, 0.70, 0.80)),
)


def asymmetric_derivatives(predicted, actual, alpha, weight=1.0):
    error = np.asarray(predicted) - np.asarray(actual)
    scale = 2 * np.where(error < 0, alpha, 1.0) * weight
    return scale * error, scale


def check_derivatives():
    predicted = np.array([-0.40, 1.10, 0.30, -0.02])
    actual = np.array([0.00, 0.80, 0.52, -0.35])
    weight = np.array([0.5, 1.1, 2.5, 4.0])
    step = 1e-4
    for alpha in (1.0, 1.25, 1.5, 2.0, 3.0):
        def loss(values):
            error = values - actual
            return weight * np.where(error < 0, alpha, 1.0) * error ** 2

        gradient, hessian = asymmetric_derivatives(predicted, actual, alpha, weight)
        numeric_gradient = (loss(predicted + step) - loss(predicted - step)) / (2 * step)
        numeric_hessian = (loss(predicted + step) - 2 * loss(predicted) + loss(predicted - step)) / step ** 2
        np.testing.assert_allclose(gradient, numeric_gradient, rtol=1e-8, atol=1e-8)
        np.testing.assert_allclose(hessian, numeric_hessian, rtol=1e-7, atol=1e-7)
    # At zero error use the overprediction-side Hessian and a zero gradient.
    np.testing.assert_allclose(asymmetric_derivatives([0], [0], 3), [[0.0], [2.0]])


def settings_for(candidate, base):
    settings = {**base, "objective": candidate.objective}
    if candidate.objective in ("quantile", "huber"):
        settings["alpha"] = candidate.value
    if candidate.objective == "tweedie":
        settings["tweedie_variance_power"] = candidate.value
    if candidate.objective == "asymmetric":
        def objective(prediction, dataset):
            gradient, hessian = asymmetric_derivatives(
                prediction, dataset.get_label(), candidate.value, dataset.get_weight()
            )
            # Match LightGBM's L2 scale for tree regularization.
            return gradient / 2, hessian / 2

        settings["objective"] = objective
    if candidate.objective in ("asymmetric", "regression_l2"):
        settings["boost_from_average"] = False
    return settings


def make_dataset(rows, columns, candidate, settings, reference=None):
    target = rows.tx_count
    if candidate.target == "ratio":
        target = relative_target(target, rows.normal)
    elif target.lt(0).any():
        raise ValueError("Count objectives require nonnegative targets")
    weights = None
    if reference is None:
        weights = 1 + rows.normal
        if candidate.peak_weight:
            weights *= np.where(peak_flags(rows.tx_count, rows.normal), 2.0, 1.0)
        weights = weights / weights.mean()
    return lgb.Dataset(rows[columns], label=target, weight=weights, reference=reference, params={
        "max_bin": settings["max_bin"], "feature_pre_filter": False,
    })


def pinball(actual, prediction, quantile):
    error = actual - prediction
    return float(np.mean(np.maximum(quantile * error, (quantile - 1) * error)))


def candidate_scores(candidate, actual, predicted, normal):
    scores = regression_metrics(actual, predicted, normal)
    if candidate.risk:
        scores["pinball"] = pinball(actual, predicted, candidate.value)
        scores["observed_below_forecast"] = float(np.mean(actual <= predicted))
    return scores


def run_fold(candidate, fold, datasets, settings, rounds):
    _, valid, factors, _ = fold
    train, validation = datasets
    actual, normal = valid.tx_count.to_numpy(), valid.normal.to_numpy()
    total = actual.sum()

    def evaluate(prediction, _dataset):
        volume = to_volume(prediction, normal, target=candidate.target) * factors
        if candidate.risk:
            return "volume_pinball", pinball(actual, volume, candidate.value), False
        return "volume_wape", float(np.abs(actual - volume).sum() / total), False

    start = perf_counter()
    model = lgb.train(settings_for(candidate, settings), train, num_boost_round=rounds,
                      valid_sets=[validation], feval=evaluate,
                      callbacks=[lgb.early_stopping(25, verbose=False)])
    forecast = to_volume(model.predict(valid[model.feature_name()], num_threads=settings["num_threads"]),
                         normal, target=candidate.target) * factors
    return {**candidate_scores(candidate, actual, forecast, normal),
            "iterations": model.best_iteration, "seconds": round(perf_counter() - start, 2)}


def validate(candidate, folds, cache, columns, settings, rounds):
    scores = []
    for i, fold in enumerate(folds):
        key = (i, candidate.target, candidate.peak_weight)
        if key not in cache:
            train, valid, _, _ = fold
            training_data = make_dataset(train, columns, candidate, settings)
            cache[key] = (training_data, make_dataset(valid, columns, candidate, settings, reference=training_data))
        scores.append(run_fold(candidate, fold, cache[key], settings, rounds))
    return {"name": candidate.name, "risk": candidate.risk, "target": candidate.target, "folds": scores,
            "mean_wape": float(np.mean([fold["wape"] for fold in scores])),
            "mean_f2": float(np.mean([fold["f2"] for fold in scores])),
            "seconds": sum(fold["seconds"] for fold in scores)}


def replay_data(tx, banks, events, effects, horizon):
    features, origins = period_points(build_features(tx, horizon), banks, events, horizon, TEST_START, TEST_END)
    index = pd.MultiIndex.from_frame(features[KEY])
    features["observed"] = tx.set_index(KEY).tx_count.reindex(index).to_numpy()
    features = features.dropna(subset=["observed", "normal"])
    factors = event_factors(events, features, origins.loc[features.index], effects)
    baseline = features.lag_168.fillna(features.lag_336).fillna(features.lag_504)
    if baseline.isna().any():
        raise ValueError("Replay has a missing seasonal baseline value")
    return features, factors, baseline.to_numpy()


def capacity_diagnostic(features, banks, forecasts):
    totals = features[KEY].assign(normal=features.normal, observed=features.observed, **forecasts).groupby(
        ["ts", "bank_id"], observed=True
    )[["normal", "observed", *forecasts]].sum(min_count=len(CHANNELS)).dropna().reset_index()
    capacity = totals.bank_id.astype("string").map(banks.set_index("bank_id").capacity_tx_per_hour)
    truth = totals.observed.ge(CAPACITY_WARNING * capacity)
    records = []
    for name in forecasts:
        for rule, flags in (("capacity_85", totals[name].ge(CAPACITY_WARNING * capacity)),
                            ("relative_peak", peak_flags(totals[name], totals.normal))):
            records.append({"model": name, "rule": rule, "n": len(totals), "observed_crossings": int(truth.sum()),
                            "tp": int((truth & flags).sum()), "fp": int((~truth & flags).sum()),
                            "fn": int((truth & ~flags).sum())})
    return records


def run_horizon(horizon):
    start = perf_counter()
    fingerprints = snapshot_hashes()
    tuned = json.loads((TUNING_OUTPUT / f"metrics_h{horizon}.json").read_text(encoding="utf-8"))
    previous = json.loads((CAPACITY_OUTPUT / "metrics.json").read_text(encoding="utf-8"))
    if tuned["source_sha256"] != fingerprints or previous["source_sha256"] != fingerprints:
        raise ValueError("Saved experiments use different source data")
    tx, banks, events = read_inputs(TEST_END)
    table = pd.read_csv(CAPACITY_OUTPUT / "event_factors.csv")
    effects = {name: rows.set_index("channel").factor.to_dict() for name, rows in table.groupby("category")}
    current_won = horizon != 168
    prefix = "current" if current_won else "best"
    key = "current" if current_won else "challenger"
    path = (CAPACITY_OUTPUT / f"selected_h{horizon}.txt" if current_won
            else TUNING_OUTPUT / f"challenger_h{horizon}.txt")
    incumbent = lgb.Booster(model_file=str(path))
    settings = tuned[f"{prefix}_parameters"]
    settings["num_threads"] = 3
    columns = incumbent.feature_name()
    if not tuned["current"].endswith("+events"):
        effects = {}
    folds = list(fold_frames(tx, banks, events, effects, horizon))
    cache = {}
    screen = []
    for candidate in CANDIDATES:
        row = validate(candidate, folds, cache, columns, settings, SCREEN_ROUNDS)
        screen.append(row)
        print(f"H{horizon} {row['name']}: WAPE {row['mean_wape']:.2%}, F2 {row['mean_f2']:.3f} "
              f"({row['seconds']:.0f}s)", flush=True)
        (OUTPUT / f"screen_h{horizon}.json").write_text(json.dumps(screen, indent=2, allow_nan=False), encoding="utf-8")

    central = [row for row in screen if not row["risk"] and row["target"] == "ratio"]
    risk = [row for row in screen if row["risk"]]
    count = [row for row in screen if row["target"] == "volume"]
    shortlisted = {
        min(central, key=lambda x: x["mean_wape"])["name"],
        max(central, key=lambda x: x["mean_f2"])["name"],
        max(risk, key=lambda x: x["mean_f2"])["name"],
        min(count, key=lambda x: x["mean_wape"])["name"],
    }
    refined = []
    for candidate in CANDIDATES:
        if candidate.name in shortlisted:
            result = validate(candidate, folds, cache, columns, settings, REFINE_ROUNDS)
            refined.append(result)
            print(f"H{horizon} confirmed {candidate.name}: WAPE {result['mean_wape']:.2%}, F2 {result['mean_f2']:.3f}",
                  flush=True)

    features, factors, baseline = replay_data(tx, banks, events, effects, horizon)
    observed, normal = features.observed.to_numpy(), features.normal.to_numpy()
    incumbent_forecast = to_volume(incumbent.predict(features[columns], num_threads=3), normal) * factors
    incumbent_scores = regression_metrics(observed, incumbent_forecast, normal)
    old = tuned["test"][key]
    np.testing.assert_allclose([incumbent_scores["wape"], incumbent_scores["mae"]],
                               [old["wape"], old["mae"]], rtol=1e-10, atol=1e-8)
    predictions = {"baseline": baseline, "incumbent": incumbent_forecast}
    test = {"baseline": regression_metrics(observed, baseline, normal), "incumbent": incumbent_scores}
    for row in refined:
        candidate = next(item for item in CANDIDATES if item.name == row["name"])
        rounds = int(np.median([fold["iterations"] for fold in row["folds"]]))
        training = cache[(0, candidate.target, candidate.peak_weight)][0]
        model = lgb.train(settings_for(candidate, settings), training, num_boost_round=rounds)
        forecast = to_volume(model.predict(features[columns], num_threads=3), normal, target=candidate.target) * factors
        predictions[candidate.name] = forecast
        test[candidate.name] = candidate_scores(candidate, observed, forecast, normal)
        row["refit_iterations"] = rounds
        model.save_model(str(OUTPUT / f"h{horizon}_{candidate.name}.txt"))
    incumbent_validation = tuned[f"{prefix}_validation_folds"]
    compatible = [row for row in refined if row["name"] in {item["name"] for item in central}]
    best = min(compatible, key=lambda row: row["mean_wape"])
    incumbent_wape = float(np.mean([f["wape"] for f in incumbent_validation]))
    result = {
        "horizon": horizon, "source_sha256": fingerprints, "reference_model": key,
        "folds": [fold[3] for fold in folds], "screen": screen, "refined": refined,
        "incumbent_validation": incumbent_validation, "incumbent_validation_wape": incumbent_wape,
        "baseline_validation": baseline_validation(tx.loc[tx.ts.le(TUNING_END)], horizon, [fold[3] for fold in folds]),
        "validation_winner": best["name"] if best["mean_wape"] < incumbent_wape else "incumbent",
        "refit_through": TRAIN_END.isoformat(), "test": test,
        "capacity": capacity_diagnostic(features, banks, predictions),
        "seconds": round(perf_counter() - start, 2),
    }
    if fingerprints != snapshot_hashes():
        raise RuntimeError("The input snapshot changed")
    (OUTPUT / f"metrics_h{horizon}.json").write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
    print(f"H{horizon} completed in {result['seconds']:.0f}s; selected on May: {result['validation_winner']}", flush=True)


def write_report():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    reports, scores, capacities, validation = [], [], [], []
    fig, axes = plt.subplots(1, 3, figsize=(16, 5), layout="constrained")
    historical, historical_axes = plt.subplots(1, 3, figsize=(16, 5), layout="constrained")
    for horizon, ax in zip(HORIZONS, axes):
        result = json.loads((OUTPUT / f"metrics_h{horizon}.json").read_text(encoding="utf-8"))
        reports.append(result)
        ax.axvline(result["incumbent_validation_wape"] * 100, color="#566371", ls="--", lw=1,
                   label="WAPE de référence")
        for row in result["screen"]:
            ax.scatter(row["mean_wape"] * 100, row["mean_f2"], color="#a3672a" if row["risk"] else "#2766ba")
            ax.annotate(row["name"], (row["mean_wape"] * 100, row["mean_f2"]), xytext=(4, 3),
                        textcoords="offset points", fontsize=7)
        ax.set(title=f"+{horizon} h", xlabel="WAPE moyenne (%)", ylabel="F2 moyen")
        ax.legend(loc="upper right", fontsize=8)
        for stage in ("screen", "refined"):
            for row in result[stage]:
                validation.extend({"horizon": horizon, "stage": stage, "model": row["name"],
                                   "fold": i + 1, **metrics} for i, metrics in enumerate(row["folds"]))
        scores.extend({"horizon": horizon, "model": name, **row} for name, row in result["test"].items())
        capacities.extend({"horizon": horizon, **row} for row in result["capacity"])
    for result, ax in zip(reports, historical_axes):
        for name, row in result["test"].items():
            color = "#a3672a" if name.startswith("q") else "#2766ba"
            if name in ("baseline", "incumbent"):
                color = "#566371"
            ax.scatter(row["fp"], row["fn"], color=color)
            ax.annotate(name, (row["fp"], row["fn"]), xytext=(4, 3),
                        textcoords="offset points", fontsize=8)
        ax.set(title=f"+{result['horizon']} h", xlabel="Fausses alertes (heures)", ylabel="Pics manqués (heures)")
        ax.margins(x=0.15, y=0.15)
    fig.suptitle("Fonctions de perte · deux fenêtres de validation en mai")
    fig.savefig(OUTPUT / "loss_tradeoffs.png", dpi=150)
    plt.close(fig)
    historical.suptitle("Pics et fausses alertes · rejeu de juillet à octobre")
    historical.savefig(OUTPUT / "historical_alerts.png", dpi=150)
    plt.close(historical)
    pd.DataFrame(scores).to_csv(OUTPUT / "historical_comparison.csv", index=False)
    pd.DataFrame(capacities).to_csv(OUTPUT / "capacity_comparison.csv", index=False)
    pd.DataFrame(validation).to_csv(OUTPUT / "validation_comparison.csv", index=False)
    (OUTPUT / "report.json").write_text(json.dumps(reports, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--horizon", type=int, choices=HORIZONS)
    parser.add_argument("--report", action="store_true")
    args = parser.parse_args()
    check_derivatives()
    OUTPUT.mkdir(parents=True, exist_ok=True)
    if args.report:
        write_report()
    elif args.horizon:
        run_horizon(args.horizon)
    else:
        for horizon in HORIZONS:
            run_horizon(horizon)
        write_report()


if __name__ == "__main__":
    main()
