"""Step 2 - how much do events / labels move volume? Lift = observed / 'normal' level.
'normal' = median of same bank, channel, hour-of-week over the surrounding +-28 days (excluding nothing; robust enough for EDA)."""
import sys
from pathlib import Path
import pandas as pd
import numpy as np

pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 30)
pd.set_option("display.max_colwidth", 60)
DATA = Path(sys.argv[1])
tx = pd.read_csv(DATA / "transactions_hourly_train.csv").drop_duplicates(["timestamp_hour", "bank_id", "channel"])
tx["ts"] = pd.to_datetime(tx.timestamp_hour, format="ISO8601")
cal = pd.read_csv(DATA / "calendar_events.csv")
dec = pd.read_csv(DATA / "declared_events.csv")
lab = pd.read_csv(DATA / "peak_labels_train.csv")
aud = pd.read_csv(DATA / "event_audit_log.csv")
for df in (cal, dec, lab):
    for c in ("start_datetime", "end_datetime"):
        df[c] = pd.to_datetime(df[c], format="ISO8601")

# 'normal' level: rolling median of the same hour-of-week, 4 weeks before and 4 weeks after (lags of 168h)
tx = tx.sort_values(["bank_id", "channel", "ts"])
def normal(s):
    lags = [s.shift(k * 168) for k in range(-4, 5) if k != 0]
    return pd.concat(lags, axis=1).median(axis=1)
tx["normal"] = tx.groupby(["bank_id", "channel"]).tx_count.transform(normal)
tx["lift"] = tx.tx_count / tx.normal.replace(0, np.nan)

def window_lift(start, end, bank=None, channels=None):
    m = (tx.ts >= start) & (tx.ts <= end)
    if bank is not None and isinstance(bank, str):
        m &= tx.bank_id == bank
    if channels:
        m &= tx.channel.isin(channels)
    sub = tx[m]
    return sub.tx_count.sum() / sub.normal.sum() if sub.normal.sum() else np.nan

print("== CALENDAR events: lift on concerned channels (train period only)")
cal_tr = cal[cal.start_datetime < "2026-11-01"].copy()
cal_tr["lift"] = cal_tr.apply(lambda r: window_lift(r.start_datetime, r.end_datetime, None, r.channels_concerned.split(",")), axis=1)
print(cal_tr.groupby(["category"]).lift.describe()[["count", "mean", "min", "max"]].round(2))
print(cal_tr.groupby(["expected_impact"]).lift.describe()[["count", "mean", "min", "max"]].round(2))
print(cal_tr.groupby(["validation_status"]).lift.describe()[["count", "mean"]].round(2))
print(cal_tr.sort_values("lift", ascending=False)[["event_id", "title", "category", "expected_impact", "lift"]].head(12).to_string())
print("lowest:\n", cal_tr.sort_values("lift")[["event_id", "title", "category", "expected_impact", "lift"]].head(8).to_string())

print("\n== DECLARED events: lift on declaring bank + concerned channels, by status/visibility")
dec_tr = dec[dec.start_datetime < "2026-11-01"].copy()
dec_tr["lift"] = dec_tr.apply(lambda r: window_lift(r.start_datetime, r.end_datetime, r.bank_id, r.channels_concerned.split(",")), axis=1)
print(dec_tr.groupby(["validation_status", "visibility"]).lift.describe()[["count", "mean", "min", "max"]].round(2))
print(dec_tr.groupby(["declared_impact"]).lift.describe()[["count", "mean", "min", "max"]].round(2))
print(dec_tr.groupby(["event_type"]).lift.describe()[["count", "mean", "min", "max"]].round(2))
print("rejected:\n", dec_tr.loc[dec_tr.validation_status == "rejeté", ["declared_event_id", "bank_id", "title", "lift"]].to_string())
print("org-only:\n", dec_tr.loc[dec_tr.visibility == "organisation_uniquement", ["declared_event_id", "bank_id", "title", "lift"]].to_string())

print("\n== LABELS: lift during labelled windows")
lab["lift"] = lab.apply(lambda r: window_lift(r.start_datetime, r.end_datetime, r.bank_id if isinstance(r.bank_id, str) else None, [r.channel]), axis=1)
print(lab.groupby("label_type").lift.describe()[["count", "mean", "min", "max"]].round(2))
print("labelled pic_événement linked to DEC vs CAL:", lab[lab.label_type == "pic_événement"].groupby(lab.linked_event_id.str[:3].fillna("none")).lift.mean().round(2).to_dict())

print("\n== Unlabelled extreme hours (lift>2.5 or <0.3, normal>100) not inside any label/event window")
ext = tx[(tx.normal > 100) & ((tx.lift > 2.5) | (tx.lift < 0.3))]
def in_any(r):
    for df in (lab, cal_tr, dec_tr):
        if ((df.start_datetime <= r.ts) & (df.end_datetime >= r.ts)).any():
            return True
    return False
ext = ext.assign(covered=ext.apply(in_any, axis=1))
print("extreme hours:", len(ext), "covered by some window:", ext.covered.sum())
print(ext[~ext.covered][["timestamp_hour", "bank_id", "channel", "tx_count", "normal", "lift"]].head(15).to_string())

print("\n== Trend: year-over-year growth by bank (Jan-Oct 2026 vs Jan-Oct 2025)")
tx["y"] = tx.ts.dt.year
tx["m"] = tx.ts.dt.month
yo = tx[tx.m <= 10].groupby(["bank_id", "y"]).tx_count.mean().unstack()
yo["yoy"] = (yo[2026] / yo[2025] - 1).round(3)
print(yo.round({2025: 0, 2026: 0, "yoy": 3}))
print("by channel:\n", (tx[tx.m <= 10].groupby(["channel", "y"]).tx_count.mean().unstack().pipe(lambda d: d[2026] / d[2025] - 1)).round(3).to_dict())

print("\n== GUICHET opening pattern (share of zero hours by hour and weekday)")
g = tx[tx.channel == "GUICHET"]
print("zero share by hour:", g.groupby(g.ts.dt.hour).tx_count.apply(lambda s: (s == 0).mean()).round(2).to_dict())
print("zero share by weekday (0=Mon):", g.groupby(g.ts.dt.weekday).tx_count.apply(lambda s: (s == 0).mean()).round(2).to_dict())
print("weekday mean by channel (0=Mon):")
print(tx.groupby(["channel", tx.ts.dt.weekday]).tx_count.mean().unstack().round(0))

print("\n== Audit log entries after training end (2026-10-31T23:00)")
a = aud[aud.action_timestamp > "2026-10-31T23:59:59+01:00"]
print(a[["entity_id", "action", "actor_user_id", "action_timestamp", "old_value", "new_value"]].to_string())
print("old_value distribution for APPROVE/REJECT:", aud[aud.action.isin(["APPROVE", "REJECT"])].old_value.value_counts().to_dict())
aa = aud[aud.action.isin(["APPROVE", "REJECT"])].merge(dec[["declared_event_id", "visibility"]], left_on="entity_id", right_on="declared_event_id")
print(pd.crosstab(aa.visibility, aa.old_value))
print("ORG-ONLY audit approvals actor roles:", aud[aud.entity_id.isin(dec[dec.visibility == "organisation_uniquement"].declared_event_id) & (aud.action == "APPROVE")].actor_user_id.value_counts().to_dict())
