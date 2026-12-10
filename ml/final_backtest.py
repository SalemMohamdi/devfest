"""Compact phases 4–8. Run python -m ml.final_backtest."""

import argparse
import json

import lightgbm as lgb
import numpy as np
import pandas as pd

from ml.capacity_backtest import OUTPUT as CAPACITY_OUTPUT, event_factors, period_points
from ml.config import HORIZONS, KEY, ML4_REPORTS, TEST_END, TEST_START, TRAIN_END, TUNING_END, VALID_END
from ml.features import build_features, relative_target
from ml.loss_backtest import CANDIDATES, OUTPUT as LOSS_OUTPUT, capacity_diagnostic, settings_for
from ml.train import peak_flags, read_inputs, snapshot_hashes, to_volume
from ml.tune import OUTPUT as TUNING_OUTPUT, f2_score, fold_frames, regression_metrics

OUTPUT = ML4_REPORTS / "final_optimization"
ROUNDS = 120


def train_data(rows, columns, multiplier, params):
    rows = rows.sort_values(["bank_id", "channel", "ts"])
    peaks = peak_flags(rows.tx_count, rows.normal) | rows.lbl_pic_evenement | rows.lbl_pic_inexplique
    # Normalize peak bonuses by consecutive episode length within each series.
    flags = rows[KEY].assign(peak=peaks)
    groups = flags.groupby(["bank_id", "channel"], observed=True)
    starts = flags.peak.ne(groups.peak.shift()) | groups.ts.diff().ne(pd.Timedelta(hours=1))
    runs = starts.cumsum()
    lengths = flags.peak.groupby(runs).transform("size").to_numpy()
    weights = (1 + rows.normal) * (1 + (multiplier - 1) * peaks / np.sqrt(lengths))
    return lgb.Dataset(rows[columns], label=relative_target(rows.tx_count, rows.normal),
                       weight=weights / weights.mean(),
                       params={"max_bin": params["max_bin"], "feature_pre_filter": False})


def fit(rows, valid, uplift, columns, multiplier, params):
    train = train_data(rows, columns, multiplier, params)
    tuning = lgb.Dataset(valid[columns], label=relative_target(valid.tx_count, valid.normal), reference=train)

    def volume_error(raw, _):
        error = np.abs(valid.tx_count.to_numpy() - to_volume(raw, valid.normal) * uplift)
        return "wape", float(error.sum() / valid.tx_count.sum()), False

    model = lgb.train(params, train, num_boost_round=ROUNDS, valid_sets=[tuning],
                      feval=volume_error, callbacks=[lgb.early_stopping(20, verbose=False)])
    return model, regression_metrics(valid.tx_count, predict(model, valid, uplift), valid.normal)


def predict(model, data, effect):
    return to_volume(model.predict(data[model.feature_name()], num_threads=3), data.normal) * effect


def threshold_scores(actual, prediction, normal, threshold):
    truth = peak_flags(actual, normal)
    alert = (normal > 0) & (prediction >= 100) & (prediction >= (1 + threshold) * normal)
    tp, fp, fn, tn = (int(v.sum()) for v in (truth & alert, ~truth & alert, truth & ~alert, ~truth & ~alert))
    return {"threshold": float(threshold), "tp": tp, "fp": fp, "fn": fn, "tn": tn,
            "precision": tp / (tp + fp) if tp + fp else 0,
            "recall": tp / (tp + fn) if tp + fn else None,
            "fpr": fp / (fp + tn) if fp + tn else None,
            "f2": f2_score({"tp": tp, "fp": fp, "fn": fn}),
            "alerts": tp + fp}


def pareto(rows):
    fields = ("wape", "negative_f2", "fpr", "absolute_bias")
    return [name for name, row in rows.items() if not any(
        all(other[k] <= row[k] for k in fields) and any(other[k] < row[k] for k in fields)
        for alternative, other in rows.items() if alternative != name
    )]


def run(h):
    hashes = snapshot_hashes()
    phase2 = json.loads((TUNING_OUTPUT / f"metrics_h{h}.json").read_text())
    phase3 = json.loads((LOSS_OUTPUT / f"metrics_h{h}.json").read_text())
    if any(r["source_sha256"] != hashes for r in (phase2, phase3)):
        raise ValueError("Experimental inputs differ from saved reports")
    tx, banks, events = read_inputs(TEST_END)
    learned = pd.read_csv(CAPACITY_OUTPUT / "event_factors.csv")
    effects = {name: rows.set_index("channel").factor.to_dict() for name, rows in learned.groupby("category")}
    reference_path = (TUNING_OUTPUT / f"challenger_h{h}.txt" if h == 168
                      else CAPACITY_OUTPUT / f"selected_h{h}.txt")
    reference = lgb.Booster(model_file=str(reference_path))
    winner = phase3["validation_winner"]
    base = phase2["best_parameters" if h == 168 else "current_parameters"]
    objective = (next(c for c in CANDIDATES if c.name == winner) if winner != "incumbent"
                 else next(c for c in CANDIDATES if c.name == "l1"))
    params = settings_for(objective, {**base, "num_threads": 3})
    columns = reference.feature_name()
    reduced = [c for c in columns if not c.startswith("event_")]
    folds = list(fold_frames(tx, banks, events, effects, h))
    labels = ["lbl_pic_evenement", "lbl_pic_inexplique"]
    folds = [(train.merge(tx[[*KEY, *labels]], on=KEY, validate="one_to_one"), valid, effect, metadata)
             for train, valid, effect, metadata in folds]
    models = {"reference": reference}
    if winner != "incumbent":
        models["phase3"] = lgb.Booster(model_file=str(LOSS_OUTPUT / f"h{h}_{winner}.txt"))
    validation = {"reference": phase3["incumbent_validation"]}
    if winner != "incumbent":
        validation["phase3"] = next(x["folds"] for x in phase3["refined"] if x["name"] == winner)
    for name, weight, features in (("control", 1, columns), ("peak_x2", 2, columns),
                                    ("peak_x4", 4, columns), ("without_calendar", 1, reduced)):
        runs = [fit(train, valid, uplift, features, weight, params) for train, valid, uplift, _ in folds]
        validation[name] = [score for _, score in runs]
        models[name] = runs[0][0]
        print(f"H{h} {name} complete", flush=True)
    means = {name: {k: float(np.mean([x[k] for x in scores])) for k in ("wape", "f2", "fpr", "bias")}
             for name, scores in validation.items()}
    frontier = pareto({k: {**v, "negative_f2": -v["f2"], "absolute_bias": abs(v["bias"])}
                       for k, v in means.items()})
    best = min(means, key=lambda name: means[name]["wape"])
    # A centrally scored forecast is chosen in May before seeing the threshold calibration.
    selected = models[best]
    grid = build_features(tx, h)
    observed = tx.set_index(KEY).tx_count

    def period(start, end):
        x, origins = period_points(grid, banks, events, h, start, end)
        x["observed"] = observed.reindex(pd.MultiIndex.from_frame(x[KEY])).to_numpy()
        x = x.dropna(subset=["observed", "normal"])
        factor = event_factors(events, x, origins.loc[x.index], effects)
        return x, factor

    june, june_effect = period(TUNING_END + pd.Timedelta(hours=1), VALID_END)
    june_forecast = predict(selected, june, june_effect)
    thresholds = [threshold_scores(june.observed, june_forecast, june.normal, t)
                  for t in np.arange(5, 101, 5) / 100]
    choices = {}
    for cap in (.05, .10, .15):
        eligible = [s for s in thresholds if s["precision"] >= .30 and s["fpr"] <= cap]
        choices[str(cap)] = (max(eligible, key=lambda s: (s["recall"], s["f2"])) if eligible else
                             max(thresholds, key=lambda s: s["f2"]))
        choice = choices[str(cap)]
        choice = choices[str(cap)] = {**choice, "constraints_met": bool(eligible),
                                      "recall_target_met": choice["recall"] >= .90}
    chosen = choices["0.1"]["threshold"]
    residual = june.observed.to_numpy() - june_forecast
    q10, q90 = np.quantile(residual, [.10, .90])
    test, test_effect = period(TEST_START, TEST_END)
    q80 = lgb.Booster(model_file=str(LOSS_OUTPUT / f"h{h}_q80.txt"))
    forecasts = {"baseline": test.lag_168.fillna(test.lag_336).fillna(test.lag_504).to_numpy(),
                 **{name: predict(model, test, test_effect) for name, model in models.items()}}
    yhat = forecasts[best]
    lower, upper = np.maximum(yhat + q10, 0), np.maximum(yhat + q90, 0)
    final = {name: regression_metrics(test.observed, forecast, test.normal) for name, forecast in forecasts.items()}
    selected.save_model(str(OUTPUT / f"model_h{h}.txt"))
    capacity = capacity_diagnostic(test, banks, {"baseline": forecasts["baseline"], "central": yhat,
                                                "q80": predict(q80, test, test_effect)})
    result = {"horizon": h, "source_sha256": hashes, "training_cutoff": TRAIN_END.isoformat(),
              "validation": means, "pareto": frontier, "selected": best, "june_threshold_grid": thresholds,
              "june_choices": choices, "test": final,
              "test_tuned_threshold": threshold_scores(test.observed, yhat, test.normal, chosen),
              "residual_quantiles": [float(q10), float(q90)],
              "test_interval_coverage": float(np.mean((test.observed >= lower) & (test.observed <= upper))),
              "capacity": capacity}
    if snapshot_hashes() != hashes:
        raise RuntimeError("Source snapshot changed during the run")
    (OUTPUT / f"h{h}.json").write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")


def report():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    results = [json.loads((OUTPUT / f"h{h}.json").read_text()) for h in HORIZONS]
    earlier = json.loads((CAPACITY_OUTPUT / "metrics.json").read_text())
    comparisons, configs = [], []
    for result in results:
        h = result["horizon"]
        old = earlier["horizons"][str(h)]
        phase2 = json.loads((TUNING_OUTPUT / f"metrics_h{h}.json").read_text())
        phase3 = json.loads((LOSS_OUTPUT / f"metrics_h{h}.json").read_text())
        sources = {
            **result["test"], "original_ml4": old["test_volume"]["previous"],
            "phase2_challenger": phase2["test"]["challenger"],
            **{f"phase3_{name}": scores for name, scores in phase3["test"].items()
               if name not in ("baseline", "incumbent")},
        }
        for name, scores in sources.items():
            if scores["n"] != result["test"]["reference"]["n"]:
                raise ValueError("Models do not have the same observed evaluation sample")
            comparisons.append({"horizon": h, "candidate": name, **scores, "f2": f2_score(scores)})
        configs.append({"horizon": h, "forecast_candidate": result["selected"],
                        "model_file": f"model_h{h}.txt", "training_cutoff": result["training_cutoff"],
                        "threshold": result["june_choices"]["0.1"],
                        "interval_residual_q10_q90": result["residual_quantiles"]})
    pd.DataFrame(comparisons).to_csv(OUTPUT / "comparison.csv", index=False)
    (OUTPUT / "selection.json").write_text(json.dumps(configs, indent=2, allow_nan=False), encoding="utf-8")
    (OUTPUT / "metrics.json").write_text(json.dumps(results, indent=2, allow_nan=False), encoding="utf-8")
    fig, axes = plt.subplots(1, 3, figsize=(14, 4), layout="constrained")
    for result, ax in zip(results, axes):
        grid = pd.DataFrame(result["june_threshold_grid"])
        for metric, label in (("recall", "Rappel"), ("precision", "Précision"), ("f2", "F2"), ("fpr", "Taux de faux positifs")):
            ax.plot(grid.threshold * 100, grid[metric] * 100, label=label)
        ax.axvline(result["june_choices"]["0.1"]["threshold"] * 100, color="gray", ls="--")
        ax.set(title=f"+{result['horizon']} h", xlabel="Hausse au-dessus du niveau habituel (%)", ylabel="%")
        ax.legend(fontsize=8)
    fig.savefig(OUTPUT / "thresholds.png", dpi=150)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--horizon", type=int, choices=HORIZONS)
    parser.add_argument("--report", action="store_true")
    args = parser.parse_args()
    OUTPUT.mkdir(parents=True, exist_ok=True)
    if args.report:
        report()
    elif args.horizon:
        run(args.horizon)
    else:
        for h in HORIZONS:
            run(h)
        report()


if __name__ == "__main__":
    main()
