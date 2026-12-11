"""Evaluate volume, nominal capacity and observed-deviation rules."""

import json
from dataclasses import asdict
from hashlib import sha256
from uuid import NAMESPACE_URL, uuid5

import numpy as np
import pandas as pd

from app.anomaly import BANK_UTILIZATION, bank_volume_adjustment, observed_anomaly_rows
from app.db import CHANNELS, ROOT
from app.events import DECLARED
from app.features import HORIZONS
from app.model_runtime import KEY, Q_COLUMNS

PEAK = "Expected Volume Peak"
CAPACITY_RISK = "Capacity Overload Risk"
DEVIATION = "Unusual Deviation"
GROUP = ["bank_id", "horizon_hours", "timestamp_hour"]
BANK_HOUR = ["bank_id", "timestamp_hour"]
OBSERVED_UTILIZATION = "capacity_utilization_observed_pct"
UPLIFT = ["estimated_event_uplift_pct", "uplift_p10_pct", "uplift_p90_pct"]
ALERT_KEYS = ["forecast_run_id", "run_kind", *GROUP, "channel", "alert_category", "display_label", "priority",
              "reason", "suggested_verification_action", "tx_p10", "tx_p90", "top_event_driver", *UPLIFT,
              "capacity_utilization_p90_pct", OBSERVED_UTILIZATION, "risk_score"]
NUMERIC_RULES = [
    "absolute_tx_per_hour", "relative_surge_pct", "capacity_warning_pct", "capacity_critical_pct",
    "capacity_high_p90_pct", "capacity_high_p99_pct", "capacity_critical_p90_pct",
]


def replay_run_id(rules, anomaly_policy=None):
    checksum = sha256(b"observed-bank-capacity-v1")
    if anomaly_policy is not None:
        checksum.update(b"contextual-warning")
        checksum.update(json.dumps(asdict(anomaly_policy), sort_keys=True).encode("utf-8"))
    for horizon in HORIZONS:
        for fold in ("f3", "f4"):
            checksum.update((ROOT / f"models/cv/{fold}/h{horizon}/manifest.json").read_bytes())
    rule_values = rules[["bank_id", "channel", "enabled", *NUMERIC_RULES]].sort_values(["bank_id", "channel"])
    checksum.update(rule_values.to_csv(index=False).encode("utf-8"))
    return uuid5(NAMESPACE_URL, f"transaction-forecast/october-replay/{checksum.hexdigest()}")


def bank_forecasts(channel_forecasts):
    frame = channel_forecasts.copy()
    measures = [*Q_COLUMNS, "reference_tx"]
    counts = frame.groupby(GROUP, observed=True).channel.nunique()
    total = frame.groupby(GROUP, observed=True)[measures].sum(min_count=1).loc[counts.eq(5)]
    if "top_event_driver" in frame:
        driver = frame.loc[frame.top_event_driver.notna()].copy()
        driver["strength"] = driver[UPLIFT[0]].abs().fillna(0)
        top = driver.sort_values(["strength", "tx_p90"]).drop_duplicates(GROUP, keep="last")
        total = total.join(top.set_index(GROUP)[["top_event_driver", *UPLIFT]])
    return total.reset_index()


def bank_observations(observed, banks):
    """Compare complete observed channel totals with nominal bank capacity."""
    columns = KEY + ["tx_count"]
    if "is_active" in observed:
        columns.append("is_active")
    valid = observed.loc[observed.channel.isin(CHANNELS), columns].copy()
    if valid.duplicated(KEY).any():
        raise ValueError("Use one observation per bank, channel and hour.")
    if "is_active" in valid:
        valid["tx_count"] = valid.tx_count.mask(valid.is_active.eq(False).fillna(False), 0)
    total = valid.groupby(BANK_HOUR, observed=True).tx_count.sum(min_count=len(CHANNELS))
    rows = total.dropna().rename("observed_bank_total").reset_index().merge(
        banks[["bank_id", "capacity_tx_per_hour"]], on="bank_id", validate="many_to_one",
    )
    rows[OBSERVED_UTILIZATION] = 100 * rows.observed_bank_total.astype(float).div(rows.capacity_tx_per_hour)
    return rows[BANK_HOUR + ["observed_bank_total", OBSERVED_UTILIZATION]]


def verification(row, region):
    if row.alert_category == "unusual_deviation":
        return "Verify authorization switch latency, decline codes and the telemetry feed."
    if row.top_event_driver == DECLARED[5]:
        return "Verify the schedule and overlap of planned switch or HSM maintenance."
    if row.channel == "GAB":
        return f"Verify GAB cash replenishment and the regional queue for {region}."
    if row.top_event_driver in (DECLARED[0], DECLARED[1], DECLARED[2], DECLARED[3]):
        return "Verify merchant and billing schedules and review the timing of SMS batches."
    if row.alert_category == "capacity_overload_risk":
        return "Verify nominal capacity assumptions and compare with switch and HSM monitoring."
    return "Verify the event calendar and recent volume at the affected channel."


def volume_peaks(frame):
    absolute = frame.tx_p50.ge(frame.absolute_tx_per_hour)
    surge = 100 * (frame.tx_p50.div(frame.reference_tx.where(frame.reference_tx > 0)) - 1)
    relative = surge.ge(frame.relative_surge_pct)
    mask = (absolute | relative) & frame.tx_p50.gt(0)
    triggered = frame.loc[mask].copy()
    triggered["alert_category"], triggered["display_label"] = "expected_volume_peak", PEAK
    triggered["priority"] = np.where((absolute & relative)[mask] | surge[mask].ge(75), "High", "Medium")
    triggered["reason"] = [
        f"Estimated P50 {p50:,.0f} tx/h versus {ref:,.0f} tx/h recent comparable median."
        if relative.loc[k] else f"Estimated P50 {p50:,.0f} tx/h reaches the configured {threshold:,.0f} tx/h threshold."
        for k, p50, ref, threshold in zip(triggered.index, triggered.tx_p50, triggered.reference_tx,
                                           triggered.absolute_tx_per_hour)
    ]
    return triggered


def capacity_risks(frame):
    p50 = 100 * frame.tx_p50.div(frame.capacity_tx_per_hour)
    p90 = 100 * frame.tx_p90.div(frame.capacity_tx_per_hour)
    p99 = 100 * frame.tx_p99.div(frame.capacity_tx_per_hour)
    observed_pct = frame.get(OBSERVED_UTILIZATION, pd.Series(index=frame.index, dtype=float))
    observed_at_capacity = observed_pct.ge(100)
    observed_warning = observed_pct.ge(frame.capacity_warning_pct)
    critical = (p50.ge(frame.capacity_critical_pct) | p90.ge(frame.capacity_critical_p90_pct.fillna(100))
                | observed_at_capacity)
    high = p90.ge(frame.capacity_high_p90_pct.fillna(85)) | p99.ge(frame.capacity_high_p99_pct.fillna(95))
    medium = p90.ge(frame.capacity_warning_pct) | observed_warning
    mask = critical | high | medium
    candidates = frame.loc[mask].copy()
    candidates["alert_category"], candidates["display_label"] = "capacity_overload_risk", CAPACITY_RISK
    candidates["priority"] = np.select([critical[mask], high[mask]], ["Critical", "High"], default="Medium")
    candidates["capacity_utilization_p90_pct"] = p90[mask]
    estimated_risk = np.clip(.2 * p50[mask] + .55 * p90[mask] + .25 * p99[mask], 0, 100)
    candidates["risk_score"] = estimated_risk.mask(observed_at_capacity[mask], 100)
    reasons = []
    for low, mid, upper, nominal, observed, warning in zip(
        p50[mask], p90[mask], p99[mask], candidates.capacity_tx_per_hour, observed_pct[mask],
        candidates.capacity_warning_pct,
    ):
        estimate = f"Estimated P50/P90/P99 utilization {low:.1f}%/{mid:.1f}%/{upper:.1f}% of {nominal:,.0f} tx/h nominal capacity."
        if pd.notna(observed):
            actual = observed * nominal / 100
            message = f"Observed bank total {actual:,.0f} tx/h ({observed:.1f}% of nominal capacity)."
            if observed >= 100:
                message += " Observed load reached nominal capacity."
            elif observed >= warning:
                message += f" Observed load reached the configured {warning:g}% warning threshold."
            estimate = f"{message} {estimate}"
        reasons.append(estimate)
    candidates["reason"] = reasons
    return candidates


def unusual_deviations(forecasts, observed, *, policy=None):
    frame = observed_anomaly_rows(forecasts, observed, policy=policy)
    triggered = frame.loc[frame.anomaly_level.ne("NORMAL")].copy()
    triggered["alert_category"], triggered["display_label"] = "unusual_deviation", DEVIATION
    triggered["priority"] = triggered.anomaly_level.str.title()
    reasons = []
    for row in triggered.itertuples():
        details = [f"Observed {row.tx_count:,.0f} tx/h against estimated P50 {row.tx_p50:,.0f} and P99 {row.tx_p99:,.0f}."]
        if np.isfinite(row.deviation_pct):
            details.append(f"Deviation {row.deviation_pct:+.1f}%.")
        if np.isfinite(row.residual_z_score):
            details.append(f"Residual z-score {row.residual_z_score:.2f}.")
        if policy is not None and row.anomaly_level != "CRITICAL":
            recent = getattr(row, policy.recent_volume_column)
            bank_util = getattr(row, BANK_UTILIZATION, None)
            adjustment = float(bank_volume_adjustment(bank_util, policy))
            multiplier = policy.recent_volume_multiplier - adjustment
            floor = multiplier * recent
            details.append(f"Volume met the recent-activity threshold of {floor:,.0f} tx/h "
                           f"({multiplier:.3g} × the 28-day open-hour P{policy.recent_quantile}).")
            if adjustment > 0:
                details.append(f"Observed bank utilization of {bank_util:.1f}% lowered the channel's volume threshold.")
            if policy.same_hour_multiplier is not None and pd.notna(row.reference_tx) and row.reference_tx > 0:
                ratio = row.tx_count / row.reference_tx
                if ratio > policy.same_hour_multiplier:
                    details.append(f"Volume was {100 * (ratio - 1):.1f}% above the recent same-weekday, same-hour median.")
        details.append(f"{row.consecutive_anomalies} consecutive anomalous hour(s).")
        reasons.append(" ".join(details))
    triggered["reason"] = reasons
    return triggered


def alert_log(forecasts, rules, banks, run_id, kind, *, observed=None, anomaly_policy=None):
    active = rules.loc[rules.enabled.eq(True)].copy()
    active[NUMERIC_RULES] = active[NUMERIC_RULES].apply(pd.to_numeric)
    bank_rules = active.loc[active.channel.isna()].drop(columns="channel")
    channel_rules = active.loc[active.channel.notna()]
    per_channel = forecasts.merge(channel_rules, on=["bank_id", "channel"], validate="many_to_one")
    aggregate = bank_forecasts(forecasts).merge(bank_rules, on="bank_id", validate="many_to_one").merge(
        banks[["bank_id", "capacity_tx_per_hour"]], on="bank_id", validate="many_to_one",
    )
    capacity_enabled = aggregate.capacity_warning_pct.notna() & aggregate.capacity_critical_pct.notna()
    capacity_scope = aggregate.loc[capacity_enabled]
    if observed is not None:
        bank_load = bank_observations(observed, banks)
        capacity_scope = capacity_scope.merge(bank_load, on=BANK_HOUR, how="left", validate="many_to_one")
    candidates = [
        volume_peaks(per_channel), volume_peaks(aggregate.loc[~capacity_enabled]),
        capacity_risks(capacity_scope),
    ]
    if observed is not None:
        context = forecasts
        if anomaly_policy is not None and anomaly_policy.bank_utilization_weight:
            utilization = bank_load[BANK_HOUR + [OBSERVED_UTILIZATION]].rename(
                columns={OBSERVED_UTILIZATION: BANK_UTILIZATION},
            )
            context = forecasts.drop(columns=BANK_UTILIZATION, errors="ignore").merge(
                utilization, on=BANK_HOUR, how="left", validate="many_to_one",
            )
        candidates.append(unusual_deviations(context, observed, policy=anomaly_policy))
    if not any(len(frame) for frame in candidates):
        return pd.DataFrame(columns=ALERT_KEYS)
    alerts = pd.concat([frame for frame in candidates if not frame.empty], ignore_index=True)
    for field in ("channel", "top_event_driver", "capacity_utilization_p90_pct", OBSERVED_UTILIZATION, "risk_score", *UPLIFT):
        if field not in alerts:
            alerts[field] = None
    weights = banks.set_index("bank_id")[[f"weight_{r}" for r in ("Centre", "Ouest", "Est", "Sud")]]
    regions = weights.idxmax(axis=1).str.removeprefix("weight_").to_dict()
    alerts["suggested_verification_action"] = [verification(row, regions[row.bank_id]) for row in alerts.itertuples()]
    alerts["forecast_run_id"], alerts["run_kind"] = str(run_id), kind
    check_terminology(alerts)
    return alerts[ALERT_KEYS]


def check_terminology(alerts):
    unnamed = alerts.capacity_utilization_p90_pct.isna()
    combined = alerts.display_label + " " + alerts.reason + " " + alerts.suggested_verification_action
    if combined[unnamed].str.contains("overload|saturation", case=False).any():
        raise ValueError("Capacity terminology requires a nominal utilization comparison.")
    if not alerts.loc[alerts.alert_category.eq("expected_volume_peak"), "display_label"].eq(PEAK).all():
        raise ValueError("Incorrect volume peak display label.")
