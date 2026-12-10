"""Phase 1 read-only model audit. Run with python -m eda.05_model_diagnostics."""

import json

import lightgbm as lgb
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from ml.capacity_backtest import (
    CAPACITY_WARNING, OUTPUT as CAPACITY_OUTPUT, event_factors, period_points, volume_prediction,
)
from ml.config import CHANNELS, HORIZONS, KEY, ML4_REPORTS, TEST_END, TEST_START, TRAIN_END
from ml.evaluate import _load_models
from ml.events import declared_event_mask
from ml.features import build_features
from ml.train import LABEL_COLUMNS, peak_flags, read_inputs, score_volumes, snapshot_hashes


OUTPUT = ML4_REPORTS / "phase1_diagnostics"
MODEL_COLUMNS = ("baseline", "original", "current")
DAY_NAMES = ["Lun", "Mar", "Mer", "Jeu", "Ven", "Sam", "Dim"]


def metrics(rows, column):
    values = score_volumes(rows.observed, rows[column], rows.normal)
    tp, fp, fn = (values[k] for k in ("tp", "fp", "fn"))
    denominator = 5 * tp + 4 * fn + fp
    values["f2"] = 5 * tp / denominator if denominator else None
    values["interval_coverage"] = None
    if column == "baseline" and len(rows):
        values["interval_coverage"] = float(
            rows.observed.between(rows.baseline * 0.85, rows.baseline * 1.15).mean()
        )
    return values


def baseline_values(features):
    baseline = features.lag_168.fillna(features.lag_336).fillna(features.lag_504)
    if baseline.isna().any():
        raise ValueError("A target needs the seasonal profile fallback from ml.predict")
    return baseline


def rows_for_horizon(horizon, tx, banks, events, original, experiment, effects, archive):
    features, origins = period_points(build_features(tx, horizon), banks, events, horizon, TEST_START, TEST_END)
    rows = features[KEY].assign(as_of=origins, normal=features.normal)
    rows["baseline"] = baseline_values(features)
    rows["original"] = volume_prediction(original, features)
    name, _, use_events = experiment["selected"].partition("+")
    selected = original if name == "previous" else lgb.Booster(
        model_file=str(CAPACITY_OUTPUT / f"selected_h{horizon}.txt")
    )
    rows["current"] = volume_prediction(selected, features)
    if use_events:
        rows["current"] *= event_factors(events, features, origins, effects)
    compare = rows.merge(archive.loc[archive.lead.eq(horizon)], on=["as_of", *KEY], suffixes=("", "_archive"))
    np.testing.assert_allclose(compare.baseline, compare.baseline_archive, rtol=0, atol=0)
    np.testing.assert_allclose(compare.original, compare.model, rtol=1e-12, atol=1e-9)

    observations = tx.set_index(KEY)
    aligned = observations.reindex(pd.MultiIndex.from_frame(rows[KEY]))
    rows["observed"] = aligned.tx_count.to_numpy()
    for label in LABEL_COLUMNS:
        rows[label] = aligned[label].to_numpy()
    rows["declared"] = declared_event_mask(events, rows[KEY], origins)
    rows["calendar"] = features.event_count.gt(0)
    rows["any_event"] = rows.declared | rows.calendar
    rows["no_event"] = ~rows.any_event
    for group in ("ramadan", "pre_eid", "eid_day", "religious_minor", "pay_period", "pensions", "commercial_sale"):
        rows[group] = features[f"event_{group}"].gt(0)
    rows["religious_holidays"] = rows[["eid_day", "religious_minor"]].any(axis=1)
    train = tx.loc[tx.ts.le(TRAIN_END)]
    p90 = train.groupby(["bank_id", "channel"], observed=True).tx_count.quantile(0.90)
    threshold = p90.reindex(pd.MultiIndex.from_frame(rows[["bank_id", "channel"]])).to_numpy()
    rows["high_volume"] = rows.observed.ge(threshold) & rows.observed.gt(0)
    if not (rows.ts - rows.as_of).eq(pd.Timedelta(hours=horizon)).all():
        raise ValueError("Incorrect forecast lead")
    return rows, len(compare)


def capacity_comparison(rows, banks, horizon):
    totals = rows.groupby(["ts", "as_of", "bank_id"], observed=True)[
        ["observed", "normal", *MODEL_COLUMNS]
    ].sum(min_count=len(CHANNELS)).dropna().reset_index()
    capacity = totals.bank_id.astype("string").map(banks.set_index("bank_id").capacity_tx_per_hour)
    truth = totals.observed.ge(capacity * CAPACITY_WARNING)
    records = []
    for column in MODEL_COLUMNS:
        nominal = totals[column].ge(capacity * CAPACITY_WARNING)
        relative = peak_flags(totals[column], totals.normal)
        for name, alert in (("capacity_85", nominal), ("relative_peak_formula", relative),
                            ("capacity_or_relative_peak", nominal | relative)):
            records.append({
                "horizon": horizon, "model": column, "rule": name, "n": len(totals),
                "tp": int((alert & truth).sum()), "fp": int((alert & ~truth).sum()),
                "fn": int((~alert & truth).sum()), "tn": int((~alert & ~truth).sum()),
                "actual_at_nominal_capacity": int(totals.observed.ge(capacity).sum()),
            })
    return records


def segment_reports(rows, horizon):
    masks = ["any_event", "no_event", "declared", "calendar", "high_volume", "ramadan",
             "religious_holidays", "pre_eid", "pay_period", "pensions", "commercial_sale", *LABEL_COLUMNS]
    segments = {"all": rows, **{name: rows.loc[rows[name]] for name in masks}}
    for bank, group in rows.groupby("bank_id", observed=True):
        segments[f"bank:{bank}"] = group
    for channel, group in rows.groupby("channel", observed=True):
        segments[f"channel:{channel}"] = group
    for (bank, channel), group in rows.groupby(["bank_id", "channel"], observed=True):
        segments[f"series:{bank}/{channel}"] = group
    return [{
        "horizon": horizon, "segment": name, "model": column, **metrics(group, column),
    } for name, group in segments.items() for column in MODEL_COLUMNS]


def diagnostics_plots(samples):
    names = ("observed_forecast", "residual_distribution", "observed_scatter",
             "residual_hour_weekday", "error_bank_channel", "peaks_vs_other")
    figures = {name: plt.subplots(1, 3, figsize=(15, 4.8), layout="constrained") for name in names}
    for i, (horizon, rows) in enumerate(samples.items()):
        residual = rows.current - rows.observed
        is_peak = peak_flags(rows.observed, rows.normal)
        ax = figures["observed_forecast"][1][i]
        series = rows.loc[rows.bank_id.eq("BNK_02") & rows.channel.eq("MOBILE")].sort_values("ts")
        series = series.loc[series.ts.ge(series.ts.max().normalize() - pd.Timedelta(days=6))]
        ax.plot(series.ts, series.observed, label="Observé", color="#26303c")
        ax.plot(series.ts, series.current, label="LightGBM", color="#2c70ac")
        ax.plot(series.ts, series.baseline, label="Baseline", color="#a76c27", alpha=0.65)
        ax.legend(fontsize=8)
        ax.tick_params(axis="x", rotation=25)

        ax = figures["residual_distribution"][1][i]
        for col, color in (("baseline", "#a76c27"), ("current", "#2c70ac")):
            ax.hist((rows[col] - rows.observed).clip(-2000, 2000), bins=65, density=True,
                    histtype="step", label=col, color=color)
        ax.axvline(0, color="#26303c", lw=0.8)
        ax.set_xlabel("Prévision − observé (tx/h, borné à ±2 000)")
        ax.legend(fontsize=8)

        ax = figures["observed_scatter"][1][i]
        ax.hexbin(rows.observed, rows.current, gridsize=45, bins="log", mincnt=1, cmap="Blues")
        maximum = max(rows.observed.max(), rows.current.max())
        ax.plot([0, maximum], [0, maximum], color="#a76c27", ls="--", lw=0.9)
        ax.set(xlabel="Observé (tx/h)", ylabel="Prévu (tx/h)")

        ax = figures["residual_hour_weekday"][1][i]
        weekly = residual.groupby([rows.ts.dt.day_of_week, rows.ts.dt.hour]).mean().unstack()
        limit = max(abs(weekly.min().min()), abs(weekly.max().max()))
        im = ax.imshow(weekly, cmap="RdBu", vmin=-limit, vmax=limit, aspect="auto")
        ax.set(yticks=range(7), yticklabels=DAY_NAMES, xticks=range(0, 24, 4), xlabel="Heure cible")
        figures["residual_hour_weekday"][0].colorbar(im, ax=ax, label="Biais (tx/h)")

        ax = figures["error_bank_channel"][1][i]
        matrix = residual.abs().groupby([rows.bank_id, rows.channel], observed=True).mean().unstack()
        im = ax.imshow(matrix, cmap="Blues", vmin=0, aspect="auto")
        ax.set(yticks=range(len(matrix)), yticklabels=matrix.index, xticks=range(len(matrix.columns)))
        ax.set_xticklabels(matrix.columns, rotation=35, ha="right")
        figures["error_bank_channel"][0].colorbar(im, ax=ax, label="MAE (tx/h)")

        ax = figures["peaks_vs_other"][1][i]
        ax.boxplot([residual[~is_peak], residual[is_peak]], tick_labels=["Autres heures", "Pics observés"],
                   showfliers=False, patch_artist=True, boxprops={"facecolor": "#c9dff1"})
        ax.axhline(0, color="#a76c27", ls="--", lw=0.9)
        ax.set_ylabel("Prévision − observé (tx/h)")
        for _, axes in figures.values():
            axes[i].set_title(f"+{horizon} h")
    titles = ("BNK_02 · MOBILE · dernière semaine d’octobre", "Distribution des erreurs",
              "Volumes observés et prévus", "Biais moyen par jour et heure",
              "Erreur absolue par banque et canal", "Erreur selon le type d’heure")
    for (name, (fig, _)), title in zip(figures.items(), titles):
        fig.suptitle(title, fontsize=15)
        fig.savefig(OUTPUT / f"{name}.png", dpi=150)
        plt.close(fig)


def main():
    fingerprints = snapshot_hashes()
    training, originals, _ = _load_models()
    checkpoint = json.loads((CAPACITY_OUTPUT / "metrics.json").read_text(encoding="utf-8"))
    if checkpoint["source_sha256"] != fingerprints:
        raise ValueError("Capacity experiment was run using different data")
    tx, banks, events = read_inputs(TEST_END)
    learned = pd.read_csv(CAPACITY_OUTPUT / "event_factors.csv")
    effects = {key: group.set_index("channel").factor.to_dict() for key, group in learned.groupby("category")}
    archive = pd.read_parquet(ML4_REPORTS / "test_predictions.parquet",
                              columns=["as_of", *KEY, "lead", "baseline", "model"],
                              filters=[("lead", "in", list(HORIZONS))])
    OUTPUT.mkdir(parents=True, exist_ok=True)
    samples, summary, risks, missed = {}, [], [], []
    for horizon in HORIZONS:
        rows, matched = rows_for_horizon(
            horizon, tx, banks, events, originals[horizon], checkpoint["horizons"][str(horizon)], effects, archive
        )
        common = rows.dropna(subset=["observed", *MODEL_COLUMNS]).copy()
        if common[KEY].duplicated().any():
            raise ValueError("Duplicate target point")
        for column, source in (("original", "previous"), ("current", checkpoint["horizons"][str(horizon)]["selected"])):
            expected = checkpoint["horizons"][str(horizon)]["test_volume"][source]
            np.testing.assert_allclose([metrics(common, column)["wape"], metrics(common, column)["mae"]],
                                       [expected["wape"], expected["mae"]], rtol=1e-10, atol=1e-8)
        actual_peak = peak_flags(common.observed, common.normal)
        hit = peak_flags(common.current, common.normal)
        misses = common.loc[actual_peak & ~hit].copy()
        misses["shortfall_tx"] = misses.observed - misses.current
        misses["observed_to_normal"] = misses.observed / misses.normal
        misses["forecast_to_normal"] = misses.current / misses.normal
        misses["horizon"] = horizon
        missed.append(misses)
        diagnosis = segment_reports(common, horizon)
        for entry in diagnosis:
            if entry["segment"] == "all":
                entry["archived_points_verified"] = matched
                entry["absolute_error_on_observed_peaks"] = float(
                    (common.loc[actual_peak, "observed"] - common.loc[actual_peak, entry["model"]]).abs().sum()
                )
        summary.extend(diagnosis)
        risks.extend(capacity_comparison(rows, banks, horizon))
        samples[horizon] = common
        print(f"H{horizon}: {len(common)} scored rows, {matched} archived forecasts verified, {len(misses)} missed peaks")
    pd.DataFrame(summary).to_csv(OUTPUT / "metrics_by_segment.csv", index=False)
    pd.DataFrame(risks).to_csv(OUTPUT / "capacity_rules.csv", index=False)
    pd.concat(missed, ignore_index=True).sort_values(
        ["horizon", "shortfall_tx"], ascending=[True, False]
    ).to_csv(OUTPUT / "missed_peaks.csv", index=False)
    diagnostics_plots(samples)
    if snapshot_hashes() != fingerprints:
        raise RuntimeError("Input fingerprints changed during the audit")
    metadata = {"source_sha256": fingerprints, "train_cutoff": training["training_cutoff"],
                "tuning_cutoff": training["tuning_cutoff"],
                "test_first": samples[1].ts.min().isoformat(), "test_last": samples[1].ts.max().isoformat(),
                "models": {str(h): checkpoint["horizons"][str(h)]["selected"] for h in HORIZONS},
                "interval_note": "Baseline provisional ±15% band only. No calibrated LightGBM interval.",
                "files": sorted(path.name for path in OUTPUT.glob("*") if path.name != "audit.json")}
    (OUTPUT / "audit.json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
