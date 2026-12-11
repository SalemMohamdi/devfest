"""M1 - one place for ML paths, dates and parameters (ARCHITECTURE.md §3, CLAUDE.md §9).
Importing this module creates no files. Paths are relative to the repo root, never absolute.
"""
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
PROCESSED = ROOT / "data" / "processed"
ARTIFACTS = ROOT / "ml" / "artifacts"

TX_CLEAN = PROCESSED / "tx_clean.parquet"
CLEAN_REPORT = PROCESSED / "clean_report.json"

TZ = "+01:00"  # Africa/Algiers, fixed offset, no daylight saving
CHANNELS = ("TPE", "GAB", "ECOMMERCE", "MOBILE", "GUICHET")
BANKS = ("BNK_01", "BNK_02", "BNK_03", "BNK_04", "BNK_05")
KEY = ["ts", "bank_id", "channel"]
MEASURES = ["tx_count", "approved_count", "declined_count", "amount_dzd"]

HISTORY_START = pd.Timestamp("2025-01-01T00:00:00+01:00")
HISTORY_END = pd.Timestamp("2026-10-31T23:00:00+01:00")  # last observed hour = default demo clock (AS_OF)

# Time split - never random (CLAUDE.md §9)
TRAIN_END = pd.Timestamp("2026-04-30T23:00:00+01:00")
VALID_START, VALID_END = pd.Timestamp("2026-05-01T00:00:00+01:00"), pd.Timestamp("2026-06-30T23:00:00+01:00")
TEST_START, TEST_END = pd.Timestamp("2026-07-01T00:00:00+01:00"), pd.Timestamp("2026-10-31T23:00:00+01:00")

HORIZONS = (1, 24, 168)
# direct models: name -> (first lead, last lead, min_lag)
MODELS = {"H1": (1, 1, 1), "H24": (2, 24, 24), "H168": (25, 168, 168)}

# Peak rule (ARCHITECTURE.md §4) - defaults, overridable by admin alert rules
PEAK_PCT = 0.30
PEAK_MIN_VOLUME = 100
BAND_QUANTILES = (0.10, 0.90)  # 80 % band from validation residuals
SEED = 42

# peak_labels_train.csv label_type -> ASCII code (CLAUDE.md §6). Unknown types raise an error in clean.py.
LABEL_TYPES = {"pic_événement": "pic_evenement", "pic_inexpliqué": "pic_inexplique",
               "incident_baisse": "incident_baisse", "maintenance": "maintenance"}
# label hours removed from the TRAINING target (the model must not learn these drops); kept for evaluation
EXCLUDE_FROM_TRAIN = ("maintenance", "incident_baisse")


def validate_config() -> None:
    assert TRAIN_END < VALID_START <= VALID_END < TEST_START <= TEST_END == HISTORY_END
    assert all(str(t.tz) == "UTC+01:00" for t in (HISTORY_START, HISTORY_END, TRAIN_END, TEST_END))
    for lo, hi, min_lag in MODELS.values():
        # no leakage: a lag must be known at the origin for EVERY lead of the bucket
        assert lo <= hi <= min_lag, "min_lag must be >= the longest lead of its model"
    assert set(EXCLUDE_FROM_TRAIN) <= set(LABEL_TYPES.values())
