"""ML-1 - clean the raw transactions into data/processed/tx_clean.parquet.

    python -m ml.clean

What it does (ARCHITECTURE.md §3.2, DATA_NOTES.md):
1. removes exact duplicate rows on (ts, bank_id, channel); a key with DIFFERENT values is an error, never a random pick
2. builds a regular hourly grid per bank x channel, from max(history start, channel launch) to the history end
   -> no row before launch; unavailable targets have is_missing = is_gap = True
3. adds one boolean column per peak label type (lbl_*), end hour INCLUSIVE; an empty bank_id = all banks
4. train_target_ok = observed AND not maintenance / incident_baisse (labels are for evaluation only, never features)
5. writes the parquet + a JSON report (row counts, gaps, zeros, sha256 of the raw files)
Raw CSVs are only read, never changed.
"""
import hashlib
import json
import sys

import numpy as np
import pandas as pd

from ml.config import (BANKS, CHANNELS, CLEAN_REPORT, EXCLUDE_FROM_TRAIN, HISTORY_END, HISTORY_START, KEY,
                       LABEL_TYPES, MEASURES, PROCESSED, RAW, TX_CLEAN, validate_config)

LABEL_COLS = [f"lbl_{c}" for c in LABEL_TYPES.values()]


def sha256(path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_raw(raw_dir=RAW) -> dict[str, pd.DataFrame]:
    tx = pd.read_csv(raw_dir / "transactions_hourly_train.csv", encoding="utf-8",
                     dtype={"bank_id": "string", "channel": "string"})
    banks = pd.read_csv(raw_dir / "banks.csv", encoding="utf-8")
    labels = pd.read_csv(raw_dir / "peak_labels_train.csv", encoding="utf-8")
    return {"tx": tx, "banks": banks, "labels": labels}


def to_ts(s: pd.Series) -> pd.Series:
    """ISO strings with +01:00 -> tz-aware timestamps (fixed +01:00). Anything else is an error."""
    valid = s.astype("string").str.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?\+01:00", na=False)
    if not valid.all():
        raise ValueError(f"invalid ISO timestamps with required +01:00 offset: {s[~valid].head().tolist()}")
    return pd.to_datetime(s, format="ISO8601")


def launch_dates(banks: pd.DataFrame) -> dict[tuple[str, str], pd.Timestamp]:
    if banks.empty or banks.bank_id.duplicated().any() or not banks.bank_id.isin(BANKS).all():
        raise ValueError("invalid or duplicate bank_id in banks")
    launches = banks.set_index("bank_id")[[f"launch_{channel}" for channel in CHANNELS]].apply(to_ts)
    if any(not times.eq(times.dt.floor("h")).all() for _, times in launches.items()):
        raise ValueError("channel launch timestamps not aligned on the hour")
    return {(bank, channel): row[f"launch_{channel}"] for bank, row in launches.iterrows() for channel in CHANNELS}


def label_mask(grid: pd.DataFrame, labels: pd.DataFrame) -> pd.DataFrame:
    """One boolean column per label type. Labels can overlap; each type is independent."""
    unknown = set(labels.label_type) - set(LABEL_TYPES)
    if unknown:
        raise ValueError(f"unknown label_type values: {unknown}")
    if labels.label_id.isna().any() or labels.label_id.duplicated().any():
        raise ValueError("invalid or duplicate label_id")
    national = labels.bank_id.isna() | labels.bank_id.eq("")
    if not (national | labels.bank_id.isin(grid.bank_id.unique())).all() or not labels.channel.isin(CHANNELS).all():
        raise ValueError("unknown bank or channel in labels")
    out = pd.DataFrame(False, index=grid.index, columns=LABEL_COLS)
    start, end = to_ts(labels.start_datetime), to_ts(labels.end_datetime)
    if end.lt(start).any():
        raise ValueError("label ending before it starts")
    for lab, first, last in zip(labels.itertuples(index=False), start, end):
        hit = (grid.channel == lab.channel) & (grid.ts >= first) & (grid.ts <= last)  # end inclusive
        if isinstance(lab.bank_id, str) and lab.bank_id:
            hit &= grid.bank_id == lab.bank_id
        out.loc[hit, f"lbl_{LABEL_TYPES[lab.label_type]}"] = True
    return out


def clean_transactions(tx: pd.DataFrame, banks: pd.DataFrame, labels: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    rep: dict = {"rows_raw": len(tx)}
    tx = tx.rename(columns={"timestamp_hour": "ts"}).copy()

    # --- checks on the raw values
    launch = launch_dates(banks)
    bad_bank = set(tx.bank_id) - set(banks.bank_id)
    bad_ch = set(tx.channel) - set(CHANNELS)
    if bad_bank or bad_ch:
        raise ValueError(f"unknown bank_id {bad_bank} or channel {bad_ch}")
    tx["ts"] = to_ts(tx.ts)
    if not tx.ts.eq(tx.ts.dt.floor("h")).all():
        raise ValueError("timestamps not aligned on the hour")

    # --- 1. duplicates: identical rows are dropped; same key + different values = error
    exact = tx.duplicated()
    rep["exact_duplicates_removed"] = int(exact.sum())
    tx = tx[~exact]
    conflicts = tx.duplicated(KEY, keep=False)
    if conflicts.any():
        raise ValueError(f"{int(conflicts.sum())} rows share a key with different values:\n{tx[conflicts].head()}")

    # Validate source rows before reindexing, including rows outside the output window.
    measures = tx[MEASURES].apply(pd.to_numeric, errors="raise")
    missing = measures.isna()
    if (missing.any(axis=1) & ~missing.all(axis=1)).any():
        raise ValueError("partially missing transaction measures")
    observed = measures.loc[~missing.any(axis=1)]
    if (observed < 0).any().any() or not np.isfinite(observed.to_numpy(dtype=float)).all():
        raise ValueError("negative or non-finite transaction measures")
    rep["identity_violations"] = int(observed.tx_count.ne(observed.approved_count + observed.declined_count).sum())
    if rep["identity_violations"]:
        raise ValueError(f"{rep['identity_violations']} rows violate tx_count = approved_count + declined_count")
    tx = tx.assign(**measures)

    # --- 2. regular grid per series, starting at the channel launch
    rep["rows_before_launch_dropped"] = 0
    parts = []
    for (bank, ch), first in sorted(launch.items()):
        start = max(HISTORY_START, first)
        hours = pd.date_range(start, HISTORY_END, freq="h")
        parts.append(pd.DataFrame({"ts": hours, "bank_id": bank, "channel": ch}))
        pre = (tx.bank_id == bank) & (tx.channel == ch) & (tx.ts < start)
        rep["rows_before_launch_dropped"] += int(pre.sum())
    grid = pd.concat(parts, ignore_index=True)
    rep["rows_after_launch_window_outside_history"] = int(((tx.ts < HISTORY_START) | (tx.ts > HISTORY_END)).sum())

    df = grid.merge(tx[KEY + MEASURES], on=KEY, how="left", validate="one_to_one", indicator=True)
    rep["hours_missing_from_file"] = int((df._merge == "left_only").sum())  # hour absent from the CSV
    df = df.drop(columns="_merge")
    df["is_missing"] = df.tx_count.isna()
    df["is_gap"] = df.is_missing  # compatibility with existing consumers

    # --- 3-4. labels and training mask
    df = pd.concat([df, label_mask(df, labels)], axis=1)
    df["train_target_ok"] = ~df.is_gap & ~df[[f"lbl_{c}" for c in EXCLUDE_FROM_TRAIN]].any(axis=1)

    df["bank_id"] = df.bank_id.astype("category")
    df["channel"] = pd.Categorical(df.channel, categories=list(CHANNELS))
    df = df.sort_values(["bank_id", "channel", "ts"], kind="stable").reset_index(drop=True)

    rep.update({
        "rows_clean": len(df),
        "series": int(df.groupby(["bank_id", "channel"], observed=True).ngroups),
        "period": [df.ts.min().isoformat(), df.ts.max().isoformat()],
        "gap_rows": int(df.is_gap.sum()),
        "observed_targets": int((~df.is_gap).sum()),
        "observed_tx_count_sum": float(df.tx_count.sum()),
        "zero_rows": int((df.tx_count == 0).sum()),
        "zero_rows_by_channel": {k: int(v) for k, v in df[df.tx_count == 0].channel.value_counts().items() if v},
        "label_hours": {c: int(df[c].sum()) for c in LABEL_COLS},
        "train_target_ok": int(df.train_target_ok.sum()),
        "first_ts_by_series": {f"{b}/{c}": t.isoformat() for (b, c), t in
                               df.groupby(["bank_id", "channel"], observed=True).ts.min().items()
                               if t > HISTORY_START},
    })
    return df, rep


def clean_all(raw_dir=RAW, processed_dir=PROCESSED) -> dict:
    validate_config()
    source_files = sorted(raw_dir.glob("*.csv"))
    if (raw_dir / "data_dictionary.md").is_file():
        source_files.append(raw_dir / "data_dictionary.md")
    before = {path.name: sha256(path) for path in source_files}
    raw = load_raw(raw_dir)
    df, rep = clean_transactions(raw["tx"], raw["banks"], raw["labels"])
    if before != {path.name: sha256(path) for path in source_files}:
        raise RuntimeError("raw data changed while cleaning")
    rep["raw_sha256"] = {name: digest for name, digest in before.items() if name.endswith(".csv")}
    if "data_dictionary.md" in before:
        rep["dictionary_sha256"] = before["data_dictionary.md"]
    processed_dir.mkdir(parents=True, exist_ok=True)
    df.to_parquet(processed_dir / TX_CLEAN.name, index=False)
    (processed_dir / CLEAN_REPORT.name).write_text(json.dumps(rep, indent=2, ensure_ascii=False), encoding="utf-8")
    return rep


def main() -> None:
    rep = clean_all()
    skip = {"raw_sha256", "first_ts_by_series"}
    print("ML-1 clean report")
    for k, v in rep.items():
        if k not in skip:
            print(f"  {k}: {v}")
    print(f"  series starting after history start (launch): {rep['first_ts_by_series']}")
    print(f"-> {TX_CLEAN.relative_to(TX_CLEAN.parents[2])}  ({rep['rows_clean']:,} rows)")


if __name__ == "__main__":
    sys.exit(main())
