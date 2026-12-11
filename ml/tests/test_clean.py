"""ML-1 tests.  pytest ml/tests
Part 1 uses tiny hand-made inputs (edge cases). Part 2 checks the real parquet (skipped until `python -m ml.clean` ran).
"""
import json

import pandas as pd
import pytest

from ml.clean import clean_transactions, sha256
from ml.config import CLEAN_REPORT, KEY, RAW, TX_CLEAN

BANKS = pd.DataFrame([{"bank_id": b, **{f"launch_{c}": "2024-01-01T00:00:00+01:00"
                                         for c in ("TPE", "GAB", "ECOMMERCE", "MOBILE", "GUICHET")}}
                      for b in ("BNK_01", "BNK_02", "BNK_03", "BNK_04", "BNK_05")])
BANKS.loc[BANKS.bank_id == "BNK_02", "launch_MOBILE"] = "2025-05-15T00:00:00+01:00"
NO_LABELS = pd.DataFrame(columns=["label_id", "start_datetime", "end_datetime", "bank_id", "channel",
                                  "label_type", "linked_event_id"])


def tx(rows):
    return pd.DataFrame(rows, columns=["timestamp_hour", "bank_id", "channel", "tx_count", "approved_count",
                                       "declined_count", "amount_dzd"])


def row(ts, bank="BNK_01", ch="TPE", n=100.0):
    declined = min(5.0, n)
    return [ts, bank, ch, n, n - declined, declined, n * 1000]


def cell(df, ts, bank="BNK_01", ch="TPE"):
    return df[(df.ts == pd.Timestamp(ts)) & (df.bank_id == bank) & (df.channel == ch)].iloc[0]


def test_exact_duplicate_dropped_and_missing_hour_is_nan_not_zero():
    raw = tx([row("2025-01-01T00:00:00+01:00"), row("2025-01-01T00:00:00+01:00"),
              row("2025-01-01T02:00:00+01:00", n=0.0)])
    df, rep = clean_transactions(raw, BANKS, NO_LABELS)
    assert rep["exact_duplicates_removed"] == 1
    assert df.duplicated(KEY).sum() == 0
    gap = cell(df, "2025-01-01T01:00:00+01:00")  # hour absent from the file
    assert gap.is_gap and gap.is_missing and pd.isna(gap.tx_count) and not gap.train_target_ok
    zero = cell(df, "2025-01-01T02:00:00+01:00")  # a real zero stays a zero
    assert zero.tx_count == 0 and not zero.is_gap


def test_conflicting_duplicate_is_an_error():
    raw = tx([row("2025-01-01T00:00:00+01:00", n=100.0), row("2025-01-01T00:00:00+01:00", n=101.0)])
    with pytest.raises(ValueError, match="share a key"):
        clean_transactions(raw, BANKS, NO_LABELS)


def test_no_row_before_launch():
    raw = tx([row("2025-05-14T23:00:00+01:00", "BNK_02", "MOBILE"), row("2025-05-15T00:00:00+01:00", "BNK_02", "MOBILE")])
    df, rep = clean_transactions(raw, BANKS, NO_LABELS)
    mob = df[(df.bank_id == "BNK_02") & (df.channel == "MOBILE")]
    assert mob.ts.min() == pd.Timestamp("2025-05-15T00:00:00+01:00")
    assert rep["rows_before_launch_dropped"] == 1


def test_wrong_offset_is_rejected():
    with pytest.raises(ValueError, match=r"\+01:00"):
        clean_transactions(tx([row("2025-01-01T00:00:00Z")]), BANKS, NO_LABELS)


@pytest.mark.parametrize(("column", "value", "message"), [
    ("timestamp_hour", None, r"\+01:00"),
    ("timestamp_hour", "2025-01-01T00:00:00.1+01:00", "not aligned"),
    ("declined_count", None, "partially missing"),
    ("declined_count", 10.0, "violate tx_count"),
    ("amount_dzd", float("inf"), "non-finite"),
])
def test_malformed_measure_or_timestamp_is_rejected(column, value, message):
    raw = tx([row("2025-01-01T00:00:00+01:00")])
    raw[column] = value
    with pytest.raises(ValueError, match=message):
        clean_transactions(raw, BANKS, NO_LABELS)


def test_reference_rejects_duplicate_banks():
    banks = pd.concat([BANKS, BANKS.iloc[[0]]])
    with pytest.raises(ValueError, match="duplicate bank_id"):
        clean_transactions(tx([row("2025-01-01T00:00:00+01:00")]), banks, NO_LABELS)


def test_reversed_label_window_is_rejected():
    labels = pd.DataFrame([["L1", "2025-01-01T09:00:00+01:00", "2025-01-01T08:00:00+01:00",
                            None, "GAB", "maintenance", None]], columns=NO_LABELS.columns)
    with pytest.raises(ValueError, match="ending before"):
        clean_transactions(tx([row("2025-01-01T00:00:00+01:00")]), BANKS, labels)


def test_labels_end_inclusive_and_national_broadcast():
    labels = pd.DataFrame([
        ["L1", "2025-01-01T08:00:00+01:00", "2025-01-01T10:00:00+01:00", None, "GAB", "maintenance", None],
        ["L2", "2025-01-01T08:00:00+01:00", "2025-01-01T08:00:00+01:00", "BNK_03", "TPE", "pic_événement", "CAL_0001"],
    ], columns=NO_LABELS.columns)
    df, _ = clean_transactions(tx([row("2025-01-01T00:00:00+01:00")]), BANKS, labels)
    assert cell(df, "2025-01-01T10:00:00+01:00", "BNK_05", "GAB").lbl_maintenance  # national, end hour included
    assert not cell(df, "2025-01-01T07:00:00+01:00", "BNK_05", "GAB").lbl_maintenance  # before start
    assert not cell(df, "2025-01-01T11:00:00+01:00", "BNK_05", "GAB").lbl_maintenance
    assert not cell(df, "2025-01-01T09:00:00+01:00", "BNK_05", "TPE").lbl_maintenance  # other channel
    assert cell(df, "2025-01-01T08:00:00+01:00", "BNK_03", "TPE").lbl_pic_evenement
    assert not cell(df, "2025-01-01T08:00:00+01:00", "BNK_01", "TPE").lbl_pic_evenement  # other bank


def test_unknown_label_type_is_an_error():
    labels = pd.DataFrame([["L1", "2025-01-01T08:00:00+01:00", "2025-01-01T09:00:00+01:00", None, "GAB", "panne", None]],
                          columns=NO_LABELS.columns)
    with pytest.raises(ValueError, match="unknown label_type"):
        clean_transactions(tx([row("2025-01-01T00:00:00+01:00")]), BANKS, labels)


# ---------------- Part 2: the real output ----------------
real = pytest.mark.skipif(not TX_CLEAN.exists(), reason="run `python -m ml.clean` first")


@real
def test_real_parquet():
    df = pd.read_parquet(TX_CLEAN)
    assert len(df) == 392_352
    assert df.duplicated(KEY).sum() == 0
    assert str(df.ts.dt.tz) == "UTC+01:00"
    assert df.is_gap.sum() == 1353 and df.tx_count.isna().sum() == 1353
    assert df.is_missing.equals(df.is_gap.rename("is_missing"))
    assert set(df[df.tx_count == 0].channel.unique()) == {"GUICHET"}
    assert df.tx_count.eq(0).sum() == 55_440
    assert df.tx_count.sum() == 323_199_582
    assert (df.train_target_ok == (~df.is_gap & ~(df.lbl_incident_baisse | df.lbl_maintenance))).all()
    series = df.groupby(["bank_id", "channel"], observed=True).ts
    assert series.diff().dropna().eq(pd.Timedelta(hours=1)).all()
    first = series.min()
    assert first[("BNK_02", "MOBILE")] == pd.Timestamp("2025-05-15T00:00:00+01:00")
    assert first[("BNK_05", "ECOMMERCE")] == pd.Timestamp("2025-09-01T00:00:00+01:00")


@real
def test_raw_files_unchanged_since_clean():
    rep = json.loads(CLEAN_REPORT.read_text(encoding="utf-8"))
    assert rep["raw_sha256"] == {p.name: sha256(p) for p in sorted(RAW.glob("*.csv"))}
    assert rep["dictionary_sha256"] == sha256(RAW / "data_dictionary.md")
