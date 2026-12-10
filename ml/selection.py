"""Read the serving decision produced by the held-out ML-8 comparison."""

import json
import math
from hashlib import sha256
from functools import lru_cache

from ml.config import ARTIFACTS

METRICS_FILE = ARTIFACTS / "metrics.json"


def json_fingerprint(value):
    """Identify a JSON payload consistently across checkout line endings."""
    serialized = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    return sha256(serialized.encode("utf-8")).hexdigest()


def select_engine(baseline_wape, model_wape):
    """Select LightGBM only for a strict WAPE win on a valid comparison."""
    valid = all(isinstance(value, (float, int)) and math.isfinite(value) and value >= 0
                for value in (baseline_wape, model_wape))
    return "lightgbm" if valid and model_wape < baseline_wape else "baseline"


@lru_cache(maxsize=4)
def _read(path, modification_time):
    return json.loads(path.read_text(encoding="utf-8"))


def serving_metrics(quantiles_sha256):
    try:
        metrics = _read(METRICS_FILE, METRICS_FILE.stat().st_mtime_ns)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}
    if metrics.get("serving_selection", {}).get("quantiles_sha256") != quantiles_sha256:
        return {}
    return metrics


def selected_horizons(quantiles_sha256):
    metrics = serving_metrics(quantiles_sha256)
    return {
        int(row["horizon"][:-1]) for row in metrics.get("horizons", [])
        if row["selected"] == "lightgbm" and select_engine(row["baseline"]["wape"], row["model"]["wape"]) == "lightgbm"
    }
