"""Describe temporal behavior on the active hourly grid produced by ml.clean."""
import argparse
from pathlib import Path

import pandas as pd

RAW_DIR = Path(__file__).resolve().parents[1] / "data" / "raw"
SERIES = ["bank_id", "channel"]
DAYS = ["Lun.", "Mar.", "Mer.", "Jeu.", "Ven.", "Sam.", "Dim."]
LAGS = (1, 24, 168, 336, 672)


def summarize(groups):
    result = groups.agg(active_rows="size", observed_rows="count", mean_tx="mean")
    result["coverage"] = result.observed_rows / result.active_rows
    return result


def analyze_seasonality(frame, calendar):
    tx = frame[["ts", *SERIES, "tx_count"]].sort_values([*SERIES, "ts"]).copy()
    tx["hour"] = tx.ts.dt.hour
    tx["weekday"] = tx.ts.dt.day_of_week
    series = tx.groupby(SERIES, observed=True).tx_count
    series_mean = series.transform("mean")
    tx["relative_to_series_mean"] = tx.tx_count / series_mean.where(series_mean.gt(0))

    date = tx.ts.dt.strftime("%Y-%m-%d")
    month = tx.ts.dt.strftime("%Y-%m")
    week = tx.ts.dt.strftime("%G-W%V")
    grouped_hours = tx.groupby("ts").tx_count
    complete = grouped_hours.count().eq(grouped_hours.size())
    profiles = {}
    for name, key in (("daily", date), ("weekly", week), ("monthly", month)):
        grouped = tx.groupby(key).tx_count
        profile = summarize(grouped)
        profile["observed_tx_total"] = grouped.sum(min_count=1)
        granularity = {"daily": "%Y-%m-%d", "weekly": "%G-W%V", "monthly": "%Y-%m"}[name]
        complete_network = complete.groupby(complete.index.strftime(granularity)).agg(["sum", "size"])
        profile["network_hours_complete"] = complete_network["sum"]
        profile["network_hours_active"] = complete_network["size"]
        profiles[name] = profile.rename_axis({"daily": "date", "weekly": "iso_week", "monthly": "month"}[name])

    cells = summarize(tx.groupby(["weekday", "hour"]).tx_count)
    cells["mean_relative_to_series"] = tx.groupby(["weekday", "hour"]).relative_to_series_mean.mean()
    groups = tx.groupby(["channel", "hour"], observed=True)
    channel_hour = summarize(groups.tx_count)
    channel_hour["mean_relative_to_series"] = groups.relative_to_series_mean.mean()
    bank_hour = summarize(tx.groupby(["bank_id", "hour"], observed=True).tx_count)
    hourly = summarize(tx.groupby("hour").tx_count)
    weekday = summarize(tx.groupby("weekday").tx_count)
    day_of_month = summarize(tx.groupby(tx.ts.dt.day).tx_count).rename_axis("day_of_month")

    rows = []
    for (bank, channel), group in tx.groupby(SERIES, observed=True):
        y = group.tx_count
        for lag in LAGS:
            lagged = y.shift(lag)
            paired = y.notna() & lagged.notna()
            corr = y.corr(lagged) if paired.sum() >= 2 and y[paired].nunique() > 1 and lagged[paired].nunique() > 1 else None
            rows.append((bank, channel, lag, int(paired.sum()), corr))
    correlations = pd.DataFrame(rows, columns=[*SERIES, "lag_hours", "pairs", "pearson_r"])

    comparable = tx[tx.ts.dt.month.le(10)].assign(year=lambda data: data.ts.dt.year)
    season_stability = summarize(comparable.groupby(["year", "weekday", "hour"]).tx_count)
    year_mean = comparable.groupby("year").tx_count.mean()
    season_stability["mean_relative_to_year"] = season_stability.mean_tx / season_stability.index.get_level_values("year").map(year_mean)
    ramadan = pd.Series(False, index=tx.index)
    periods = calendar.loc[calendar.category.eq("Ramadan"), ["start_datetime", "end_datetime"]]
    for start, end in periods.itertuples(index=False, name=None):
        ramadan |= tx.ts.between(pd.Timestamp(start), pd.Timestamp(end))
    ramadan_profile = summarize(tx.groupby([ramadan.rename("ramadan"), "hour"]).tx_count)
    return {**profiles, "hour": hourly, "weekday": weekday, "day_of_month": day_of_month,
            "hour_weekday": cells, "channel_hour": channel_hour, "bank_hour": bank_hour,
            "lag_correlations": correlations, "year_hour_weekday": season_stability, "ramadan_hour": ramadan_profile}


def plots(tables, output):
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ModuleNotFoundError as exc:
        if exc.name != "matplotlib":
            raise
        print("PNG indisponibles. Les données des graphiques sont disponibles en CSV.")
        return

    matrix = tables["hour_weekday"].mean_tx.unstack("hour")
    fig, ax = plt.subplots(figsize=(12, 4.2), layout="constrained")
    image = ax.imshow(matrix, aspect="auto", cmap="YlGnBu", interpolation="nearest")
    ax.set(xticks=range(24), yticks=range(7), yticklabels=DAYS, xlabel="Heure locale (UTC+01)",
           title="Volume moyen par série et par heure observée")
    fig.colorbar(image, ax=ax, label="Transactions par heure-série observée")
    fig.savefig(output / "02_heatmap_hour_weekday.png", dpi=155)
    plt.close(fig)

    monthly = tables["monthly"]
    fig, (top, bottom) = plt.subplots(2, 1, figsize=(11, 6), sharex=True, layout="constrained",
                                       gridspec_kw={"height_ratios": [3, 1]})
    top.plot(monthly.index, monthly.observed_tx_total / 1e6, marker="o", color="#154c67")
    top.set(title="Volumes mensuels observés et couverture", ylabel="Millions de transactions")
    bottom.plot(monthly.index, monthly.coverage * 100, color="#ae4927", marker=".")
    bottom.set(ylabel="Couverture (%)", xlabel="Mois")
    for axis in (top, bottom):
        axis.grid(axis="y", alpha=.25)
    bottom.tick_params(axis="x", rotation=45)
    fig.savefig(output / "02_monthly_volume.png", dpi=155)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(10, 5), layout="constrained")
    for name, rows in tables["channel_hour"].groupby(level="channel", observed=True):
        ax.plot(rows.index.get_level_values("hour"), rows.mean_relative_to_series, label=name)
    ax.axhline(1, color="grey", linestyle=":", linewidth=1)
    ax.set(xticks=range(0, 24, 2), xlabel="Heure locale (UTC+01)", ylabel="Volume / moyenne de la série",
           title="Profils horaires des canaux à échelle comparable")
    ax.legend(ncols=3)
    ax.grid(alpha=.2)
    fig.savefig(output / "02_channel_profiles.png", dpi=155)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("raw_dir", nargs="?", default=RAW_DIR, type=Path)
    parser.add_argument("--output-dir", type=Path)
    args = parser.parse_args()
    processed = args.raw_dir.parent / "processed"
    output = args.output_dir or processed / "eda"
    frame = pd.read_parquet(processed / "tx_clean.parquet")
    calendar = pd.read_csv(args.raw_dir / "calendar_events.csv", encoding="utf-8")
    tables = analyze_seasonality(frame, calendar)
    output.mkdir(parents=True, exist_ok=True)
    for key, value in tables.items():
        value.to_csv(output / f"02_{key}.csv", index=not isinstance(value.index, pd.RangeIndex))
    plots(tables, output)
    print(tables["weekday"].round(3).to_string())
    print(tables["monthly"].tail(3).round(4).to_string())


if __name__ == "__main__":
    main()
