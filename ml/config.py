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
HOUR_DTYPE = pd.DatetimeTZDtype(unit="ns", tz=TZ)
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
TUNING_END = pd.Timestamp("2026-05-31T23:00:00+01:00")
ML4_MODELS = ARTIFACTS / "tmp" / "ml4"
ML4_REPORTS = PROCESSED / "ml4"
BACKTEST_ORIGIN_STEP_HOURS = 6
BACKTEST_HISTORY_HOURS = 6 * 168

HORIZONS = (1, 24, 168)
# direct models: name -> (first lead, last lead, min_lag)
MODELS = {"H1": (1, 1, 1), "H24": (2, 24, 24), "H168": (25, 168, 168)}

# ML-3 feature schema and hourly lookbacks.
FEATURE_VERSION = 1
NORMAL_LAGS = (168, 336, 504, 672)
BASE_LAGS = (1, 2, 3, 24, 48, *NORMAL_LAGS)
ROLLING_WINDOWS = (24, 168, 672)
RECENT_WINDOWS = {1: 3, 24: 24}
BANK_TYPES = ("publique grande", "privée", "postale", "publique")
BANK_FEATURES = ("market_share", "annual_growth_rate", "weight_centre", "weight_ouest",
                 "weight_est", "weight_sud")

CALENDAR_CATEGORY_GROUPS = {
    "ramadan": "ramadan",
    "fete_religieuse": "by_title",
    "jour_ferie_national": "public_holiday",
    "salaires_pensions_prestations": "by_title",
    "rentree_scolaire": "school_start",
    "sport": "sport",
    "soldes_et_campagnes_commerciales": "commercial_sale",
    "activite_touristique": "tourism",
    "echeance_administrative_ou_financiere": "admin_deadline",
}
EFFECT_GROUPS = ("ramadan", "pre_eid", "eid_day", "religious_minor", "public_holiday",
                 "pay_period", "pensions", "school_start", "sport", "commercial_sale",
                 "tourism", "admin_deadline")
EVENT_BEFORE_HOURS = (24, 48, 72)
EVENT_AFTER_HOURS = (24, 48)
DECLARED_PHASE_HOURS = 12  # hours in each of the lead-up and follow-on periods
REGION_WEIGHTS = {
    "centre": "weight_centre", "ouest": "weight_ouest", "est": "weight_est",
    "sud": "weight_sud", "littoral": "weight_littoral", "grand_sud": "weight_grand_sud",
}
IMPACT_ORDER = {"faible": 1, "moyen": 2, "eleve": 3}

# Peak rule (ARCHITECTURE.md §4) - defaults, overridable by admin alert rules
PEAK_PCT = 0.30
PEAK_MIN_VOLUME = 100
PEAK_THRESHOLD_FILE = ARTIFACTS / "peak_thresholds.json"  # ML-11: calibrated forecast trigger per horizon
BAND_QUANTILES = (0.10, 0.90)  # 80 % band from validation residuals
FORECAST_DECIMALS = 1  # precision used by the API for forecast volumes
SEED = 42

# peak_labels_train.csv label_type -> ASCII code (CLAUDE.md §6). Unknown types raise an error in clean.py.
LABEL_TYPES = {"pic_événement": "pic_evenement", "pic_inexpliqué": "pic_inexplique",
               "incident_baisse": "incident_baisse", "maintenance": "maintenance"}
# label hours removed from the TRAINING target (the model must not learn these drops); kept for evaluation
EXCLUDE_FROM_TRAIN = ("maintenance", "incident_baisse")


def validate_config() -> None:
    assert TRAIN_END < VALID_START <= TUNING_END < VALID_END < TEST_START <= TEST_END == HISTORY_END
    assert all(str(t.tz) == "UTC+01:00" for t in (HISTORY_START, HISTORY_END, TRAIN_END, TEST_END))
    for lo, hi, min_lag in MODELS.values():
        # no leakage: a lag must be known at the origin for EVERY lead of the bucket
        assert lo <= hi <= min_lag, "min_lag must be >= the longest lead of its model"
    assert set(EXCLUDE_FROM_TRAIN) <= set(LABEL_TYPES.values())
    assert min(NORMAL_LAGS) >= max(HORIZONS)
    assert set(CALENDAR_CATEGORY_GROUPS.values()) - {"by_title"} <= set(EFFECT_GROUPS)


def hourly_lags(min_lag: int) -> tuple[int, ...]:
    """The explicit lag columns for an architecture horizon bucket."""
    if min_lag not in HORIZONS:
        raise ValueError(f"min_lag must be one of {HORIZONS}")
    extra = (min_lag, min_lag + 1, min_lag + 24, min_lag + 168)
    return tuple(sorted(lag for lag in set(BASE_LAGS + extra) if lag >= min_lag))


def history_lookback(min_lag: int) -> int:
    longest_roll = min_lag + max(ROLLING_WINDOWS) - 1
    return max(*hourly_lags(min_lag), longest_roll)


def algiers_time(value) -> pd.Timestamp:
    timestamp = pd.Timestamp(value)
    if pd.isna(timestamp) or timestamp.tzinfo is None:
        raise ValueError("An explicit UTC offset is required")
    return timestamp.tz_convert(TZ)


def algiers_times(values: pd.Series, *, nullable: bool = False) -> pd.Series:
    if not nullable and values.isna().any():
        raise ValueError("A timestamp is missing")
    if isinstance(values.dtype, pd.DatetimeTZDtype):
        return values.astype(HOUR_DTYPE)
    text = values.astype("string")
    if not text.dropna().str.contains(r"(?:Z|[+-]\d{2}:\d{2})$").all():
        raise ValueError("An explicit UTC offset is required")
    return pd.to_datetime(text, format="ISO8601", utc=True).astype(HOUR_DTYPE)
