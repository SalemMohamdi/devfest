"""Apply the empirical forecast bands exported by ml.calibrate_bands."""

import json
from functools import lru_cache

import numpy as np

from ml.config import ARTIFACTS, MODELS

BAND_FILE = ARTIFACTS / "quantiles.json"


@lru_cache(maxsize=4)
def _read(path, modification_time):
    return json.loads(path.read_text(encoding="utf-8"))


def band_metadata():
    try:
        return _read(BAND_FILE, BAND_FILE.stat().st_mtime_ns)
    except FileNotFoundError:
        return {}


def load_bands(origin, engine="seasonal_naive"):
    data = band_metadata()
    if not data:
        return None
    if origin.isoformat() < data["calibrated_through"]:
        return None
    return data["engines"].get(engine)


def bounds(yhat, leads, channels, bands, uncertainty=0):
    volume = np.asarray(yhat, dtype=float)
    leads, channels = np.asarray(leads), np.asarray(channels)
    uncertainty = np.broadcast_to(np.asarray(uncertainty), volume.shape)
    lower, upper = volume * .85, volume * 1.15
    if bands is None:
        return lower, upper
    for first, last, horizon in MODELS.values():
        rates = bands.get(str(horizon), {})
        for channel, cell in rates.items():
            mask = (leads >= first) & (leads <= last) & (channels == channel)
            q10, q90 = cell["q10"], cell["q90"]
            center = np.log1p(volume[mask])
            spread = 1 + uncertainty[mask]
            lower[mask] = np.maximum(np.expm1(center + min(0, q10) * spread), 0)
            upper[mask] = np.expm1(center + max(0, q90) * spread)
    return np.minimum(volume, lower), np.maximum(volume, upper)
