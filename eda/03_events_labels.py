"""Describe bank/channel behavior, known anomalies, and event workflow distributions."""
import argparse
import json
from pathlib import Path

import pandas as pd

RAW_DIR = Path(__file__).resolve().parents[1] / "data" / "raw"
SERIES = ["bank_id", "channel"]
MEASURES = ["tx_count", "approved_count", "declined_count", "amount_dzd"]
LABEL_COLUMNS = {"pic_événement": "lbl_pic_evenement", "pic_inexpliqué": "lbl_pic_inexplique",
                 "incident_baisse": "lbl_incident_baisse", "maintenance": "lbl_maintenance"}


def analyze_series(frame, banks, labels):
    tx = frame.copy()
    tx["zero"] = tx.tx_count.eq(0)
    groups = tx.groupby(SERIES, observed=True)
    stats = groups.agg(first_hour=("ts", "min"), last_hour=("ts", "max"), active_rows=("ts", "size"),
                       observed_rows=("tx_count", "count"), mean_tx=("tx_count", "mean"),
                       median_tx=("tx_count", "median"), max_tx=("tx_count", "max"), zeros=("zero", "sum"))
    stats[["p95_tx", "p99_tx"]] = groups.tx_count.quantile([.95, .99]).unstack().to_numpy()
    stats["observed_total"] = groups.tx_count.sum(min_count=1)
    stats["observed_share_in_bank"] = stats.observed_total / stats.groupby(level="bank_id", observed=True).observed_total.transform("sum")
    stats["coverage"] = stats.observed_rows / stats.active_rows
    launches = banks.set_index("bank_id")
    stats["launch"] = [launches.loc[bank, f"launch_{channel}"] for bank, channel in stats.index]
    positive = tx.loc[tx.tx_count.gt(0)]
    volumes = positive.groupby(SERIES, observed=True)[["tx_count", "declined_count"]].sum(min_count=1)
    stats["decline_rate_when_positive"] = volumes.declined_count / volumes.tx_count

    jan_oct = tx[tx.ts.dt.month.le(10)]
    growth = jan_oct.groupby([*SERIES, jan_oct.ts.dt.year.rename("year")], observed=True).tx_count.agg(
        mean_tx="mean", n_observed="count").unstack("year")
    stats["jan_oct_2026_vs_2025_mean_change"] = growth["mean_tx"][2026] / growth["mean_tx"][2025].where(growth["mean_tx"][2025].gt(0)) - 1
    stats["n_jan_oct_2025"] = growth["n_observed"][2025]
    stats["n_jan_oct_2026"] = growth["n_observed"][2026]
    for label in LABEL_COLUMNS.values():
        stats[label + "_hours"] = groups[label].sum()
    aggregate_growth = {}
    for field in SERIES:
        aggregate = jan_oct.groupby([field, jan_oct.ts.dt.year.rename("year")], observed=True).tx_count.agg(
            mean_tx="mean", n_observed="count").unstack("year")
        aggregate_growth[f"growth_by_{field}"] = pd.DataFrame({
            "mean_tx_2025": aggregate["mean_tx"][2025], "mean_tx_2026": aggregate["mean_tx"][2026],
            "observed_2025": aggregate["n_observed"][2025], "observed_2026": aggregate["n_observed"][2026],
            "relative_change": aggregate["mean_tx"][2026] / aggregate["mean_tx"][2025].where(aggregate["mean_tx"][2025].gt(0)) - 1,
        })

    counter = tx.loc[tx.channel.eq("GUICHET") & tx.tx_count.notna()]
    counter_stats = counter.groupby(
        ["bank_id", counter.ts.dt.day_of_week.rename("weekday"), counter.ts.dt.hour.rename("hour")],
        observed=True).zero.agg(n_observed="size", zeros="sum")
    counter_stats["zero_share"] = counter_stats.zeros / counter_stats.n_observed

    by_hour = tx.groupby(["bank_id", "ts"], observed=True).tx_count
    bank_hours = by_hour.agg(active_channels="size", observed_channels="count")
    bank_hours["observed_total"] = by_hour.sum(min_count=1)
    full = bank_hours.loc[bank_hours.active_channels.eq(bank_hours.observed_channels)].copy()
    bank_ids = full.index.get_level_values("bank_id").astype("object")
    full["nominal_capacity_tx_per_hour"] = bank_ids.map(launches.capacity_tx_per_hour)
    full["nominal_capacity_ratio"] = full.observed_total / full.nominal_capacity_tx_per_hour
    grouped = full.groupby(level="bank_id", observed=True)
    capacity = grouped.agg(hours_complete=("observed_total", "size"), observed_max_tx_per_hour=("observed_total", "max"),
                           capacity_tx_per_hour=("nominal_capacity_tx_per_hour", "first"),
                           max_nominal_ratio=("nominal_capacity_ratio", "max"),
                           hours_at_least_80_pct=("nominal_capacity_ratio", lambda ratio: ratio.ge(.8).sum()),
                           hours_above_nominal=("nominal_capacity_ratio", lambda ratio: ratio.gt(1).sum()))
    capacity["hours_incomplete"] = bank_hours.groupby(level="bank_id", observed=True).size() - capacity.hours_complete
    top_bank_hours = full.reset_index().sort_values("observed_total", ascending=False).groupby(
        "bank_id", observed=True).head(5).sort_values(["bank_id", "observed_total"], ascending=[True, False])
    top_series_hours = (tx.loc[tx.tx_count.notna()].sort_values("tx_count", ascending=False)
                        .groupby(SERIES, observed=True).head(5)
                        .sort_values([*SERIES, "tx_count"], ascending=[True, True, False])
                        [["bank_id", "channel", "ts", "tx_count", *LABEL_COLUMNS.values()]].reset_index(drop=True))

    label_rows = []
    for kind, column in LABEL_COLUMNS.items():
        subset = tx.loc[tx[column]]
        observed = subset.tx_count.dropna()
        label_rows.append({
            "label_type": kind, "source_labels": int(labels.label_type.eq(kind).sum()),
            "national_labels": int((labels.label_type.eq(kind) & labels.bank_id.isna()).sum()),
            "labelled_series_hours": len(subset), "observed": len(observed),
            "median_tx": observed.median(), "p95_tx": observed.quantile(.95),
            "max_tx": observed.max(), "zero": int(observed.eq(0).sum()),
        })
    anomalies = pd.DataFrame(label_rows)

    missing = bank_hours.loc[bank_hours.observed_channels.lt(bank_hours.active_channels)].reset_index()
    missing["run"] = missing.groupby("bank_id", observed=True).ts.diff().ne(pd.Timedelta(hours=1)).cumsum()
    gap_runs = missing.groupby(["bank_id", "run"], observed=True).ts.agg(start="min", end="max", hours="size")
    gaps = {
        "bank_hours_with_gap": len(missing),
        "all_active_channels_missing": int(missing.observed_channels.eq(0).sum()),
        "runs": len(gap_runs),
        "min_run_hours": int(gap_runs.hours.min()) if len(gap_runs) else 0,
        "max_run_hours": int(gap_runs.hours.max()) if len(gap_runs) else 0,
        "gap_series_hours_with_incident_or_maintenance": int((tx.is_gap & (tx.lbl_incident_baisse | tx.lbl_maintenance)).sum()),
    }
    correlations = tx[MEASURES].corr().rename_axis("measure")
    return {"bank_channel": stats, "counter_zero": counter_stats, "capacity": capacity,
            "top_bank_hours": top_bank_hours, "top_series_hours": top_series_hours,
            "anomalies": anomalies, "gap_runs": gap_runs, "measure_correlations": correlations,
            **aggregate_growth}, gaps


def plot_mix(stats, output):
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ModuleNotFoundError as exc:
        if exc.name != "matplotlib":
            raise
        print("PNG indisponible. Les données du graphique sont disponibles en CSV.")
        return
    matrix = stats.mean_tx.unstack("channel")
    fig, ax = plt.subplots(figsize=(8.6, 5), layout="constrained")
    image = ax.imshow(matrix, aspect="auto", cmap="Blues")
    for i in range(len(matrix.index)):
        for j in range(len(matrix.columns)):
            value = matrix.iat[i, j]
            ax.text(j, i, f"{value:,.0f}".replace(",", " "), ha="center", va="center",
                    color="white" if value > .5 * matrix.max().max() else "#152434")
    ax.set(xticks=range(len(matrix.columns)), xticklabels=matrix.columns,
           yticks=range(len(matrix.index)), yticklabels=matrix.index,
           title="Volumes moyens observés par banque et canal")
    fig.colorbar(image, ax=ax, label="Transactions par heure observée")
    fig.savefig(output / "03_bank_channel.png", dpi=155)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("raw_dir", nargs="?", default=RAW_DIR, type=Path)
    parser.add_argument("--output-dir", type=Path)
    args = parser.parse_args()
    processed = args.raw_dir.parent / "processed"
    output = args.output_dir or processed / "eda"
    frame = pd.read_parquet(processed / "tx_clean.parquet")
    banks, labels, calendar, declared, audit, users = (
        pd.read_csv(args.raw_dir / f"{name}.csv", encoding="utf-8")
        for name in ("banks", "peak_labels_train", "calendar_events", "declared_events", "event_audit_log", "users"))
    tables, gaps = analyze_series(frame, banks, labels)
    calendars = calendar.assign(duration_hours=(pd.to_datetime(calendar.end_datetime)
                                                 - pd.to_datetime(calendar.start_datetime)).dt.total_seconds() / 3600)
    tables.update({
        "calendar_status": pd.crosstab(calendar.category, calendar.validation_status),
        "calendar_scope": calendar.groupby("scope").size().rename("events").to_frame(),
        "calendar_confidence_duration": calendars.groupby("validation_status")[["confidence_level", "duration_hours"]].agg(
            ["count", "min", "median", "max"]),
        "declared_status": pd.crosstab(declared.visibility, declared.validation_status),
        "declared_event_types": declared.groupby("event_type").size().rename("events").to_frame(),
        "labels_by_bank": pd.crosstab(labels.label_type, labels.bank_id.fillna("national")),
        "audit_actions": pd.crosstab(audit.action, audit.entity_type),
        "users_roles": pd.crosstab(users.role, users.bank_id.fillna("central")),
    })
    output.mkdir(parents=True, exist_ok=True)
    for key, value in tables.items():
        value.to_csv(output / f"03_{key}.csv", index=not isinstance(value.index, pd.RangeIndex))
    (output / "03_feed_gaps.json").write_text(json.dumps(gaps, indent=2), encoding="utf-8")
    plot_mix(tables["bank_channel"], output)
    print(json.dumps(gaps, indent=2))
    print(tables["capacity"].round(3).to_string())
    print(tables["anomalies"].round(3).to_string())


if __name__ == "__main__":
    main()
