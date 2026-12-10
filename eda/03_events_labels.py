"""Step 2 - checks on calendar, declared events, audit log, peak labels, users (statuses, references, coverage)."""
import sys
import unicodedata
from pathlib import Path
import pandas as pd
import numpy as np

pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 30)
pd.set_option("display.max_colwidth", 70)
DATA = Path(sys.argv[1])
rd = lambda n: pd.read_csv(DATA / n)
cal, dec, aud, lab, usr, banks = (rd("calendar_events.csv"), rd("declared_events.csv"), rd("event_audit_log.csv"),
                                  rd("peak_labels_train.csv"), rd("users.csv"), rd("banks.csv"))

print("== unicode normalisation (NFC vs NFD) of status columns")
for name, df, col in [("cal", cal, "validation_status"), ("dec", dec, "visibility"), ("dec", dec, "validation_status"),
                      ("lab", lab, "label_type"), ("cal", cal, "expected_impact"), ("dec", dec, "declared_impact")]:
    vals = df[col].dropna().unique()
    print(name, col, [(v, unicodedata.is_normalized("NFC", v)) for v in vals])

print("\n== timestamp formats in event files")
for name, df, cols in [("cal", cal, ["start_datetime", "end_datetime"]), ("dec", dec, ["start_datetime", "end_datetime", "declared_at", "validated_at"]),
                       ("aud", aud, ["action_timestamp"]), ("lab", lab, ["start_datetime", "end_datetime"])]:
    for c in cols:
        s = df[c].dropna()
        print(name, c, "lens", dict(s.str.len().value_counts()), "non+01", (~s.str.endswith("+01:00")).sum())

for df, cols in [(cal, ["start_datetime", "end_datetime"]), (dec, ["start_datetime", "end_datetime", "declared_at", "validated_at"]),
                 (lab, ["start_datetime", "end_datetime"]), (aud, ["action_timestamp"])]:
    for c in cols:
        df[c] = pd.to_datetime(df[c], format="ISO8601")

print("\n== CALENDAR")
print("range", cal.start_datetime.min(), "->", cal.end_datetime.max())
print("end<start:", (cal.end_datetime < cal.start_datetime).sum())
cal["dur_h"] = (cal.end_datetime - cal.start_datetime).dt.total_seconds() / 3600
print(pd.crosstab(cal.category, cal.validation_status, margins=True))
print(pd.crosstab(cal.category, cal.expected_impact))
print("scope:", cal.scope.value_counts().to_dict())
print("confidence by status:\n", cal.groupby("validation_status").confidence_level.describe()[["count", "min", "mean", "max"]])
print("duration hours describe:\n", cal.dur_h.describe())
print("channels_concerned values:", cal.channels_concerned.value_counts().to_dict())
print("\nRamadan / Eid / Nov-Dec 2026 events:")
mask = cal.category.isin(["Ramadan", "fête religieuse"]) | (cal.start_datetime >= "2026-10-15")
print(cal.loc[mask, ["event_id", "title", "category", "start_datetime", "end_datetime", "validation_status", "confidence_level", "expected_impact", "channels_concerned"]].sort_values("start_datetime").to_string())
print("\nproposé events:")
print(cal.loc[cal.validation_status == "proposé", ["event_id", "title", "start_datetime", "category", "confidence_level"]].to_string())
print("overlapping titles same day?", cal.duplicated(["title"]).sum())

print("\n== DECLARED")
print("range start", dec.start_datetime.min(), "->", dec.end_datetime.max())
print("end<start:", (dec.end_datetime < dec.start_datetime).sum(), "| declared_at after start:", (dec.declared_at > dec.start_datetime).sum())
print(pd.crosstab(dec.visibility, dec.validation_status, margins=True))
print(pd.crosstab(dec.bank_id, dec.visibility))
print("event_type:", dec.event_type.value_counts().to_dict())
print("declared_impact:", dec.declared_impact.value_counts().to_dict())
u = usr.set_index("user_id")
dec["creator_bank"] = dec.created_by.map(u.bank_id)
dec["creator_role"] = dec.created_by.map(u.role)
print("created_by not in users:", (~dec.created_by.isin(usr.user_id)).sum(), "| creator bank != bank_id:", (dec.creator_bank != dec.bank_id).sum())
print("creator role x visibility:\n", pd.crosstab(dec.creator_role, dec.visibility))
dec["validator_role"] = dec.validated_by.map(u.role)
dec["validator_bank"] = dec.validated_by.map(u.bank_id)
print("validator role x visibility:\n", pd.crosstab(dec.validator_role.fillna("NONE"), dec.visibility))
print("validator from other bank:", ((dec.validator_bank.notna()) & (dec.validator_bank != dec.bank_id)).sum())
print("validated_at < declared_at:", (dec.validated_at < dec.declared_at).sum())
print("events in Nov 2026+:")
print(dec.loc[dec.end_datetime >= "2026-11-01", ["declared_event_id", "bank_id", "title", "start_datetime", "end_datetime", "visibility", "validation_status", "declared_impact", "channels_concerned"]].to_string())
print("pending row:\n", dec.loc[dec.validation_status == "en_attente"].T.to_string())
print("rejected rows:\n", dec.loc[dec.validation_status == "rejeté", ["declared_event_id", "bank_id", "title", "visibility", "validated_by"]].to_string())

print("\n== AUDIT LOG")
print("range", aud.action_timestamp.min(), "->", aud.action_timestamp.max())
print(pd.crosstab(aud.action, aud.entity_type))
print("field_changed:", aud.field_changed.value_counts().to_dict())
print("actions per field:\n", pd.crosstab(aud.action, aud.field_changed))
print("actor not in users:", (~aud.actor_user_id.isin(usr.user_id)).sum())
ids = set(cal.event_id) | set(dec.declared_event_id)
print("entity_id not found:", (~aud.entity_id.isin(ids)).sum(), sorted(set(aud.entity_id) - ids)[:10])
print("cal events without CREATE:", len(set(cal.event_id) - set(aud[aud.action == "CREATE"].entity_id)))
print("dec events without CREATE:", len(set(dec.declared_event_id) - set(aud[aud.action == "CREATE"].entity_id)))
print("sorted chronologically?", aud.action_timestamp.is_monotonic_increasing)
print("sample non-create rows:\n", aud[aud.action != "CREATE"].head(12)[["entity_id", "action", "actor_user_id", "action_timestamp", "field_changed", "old_value", "new_value"]].to_string())
# do final statuses in audit match files?
last = aud[aud.field_changed == "validation_status"].sort_values("action_timestamp").groupby("entity_id").new_value.last()
cur = pd.concat([cal.set_index("event_id").validation_status, dec.set_index("declared_event_id").validation_status])
cmp = pd.DataFrame({"audit_last": last, "file": cur}).dropna()
print("status mismatch audit vs file:", (cmp.audit_last != cmp.file).sum())
print(cmp[cmp.audit_last != cmp.file].head(10))

print("\n== PEAK LABELS")
print("range", lab.start_datetime.min(), "->", lab.end_datetime.max())
lab["dur_h"] = (lab.end_datetime - lab.start_datetime).dt.total_seconds() / 3600 + 1
print(pd.crosstab(lab.label_type, lab.bank_id.fillna("national"), margins=True))
print("channel values:", lab.channel.value_counts().to_dict())
print("duration by type:\n", lab.groupby("label_type").dur_h.describe()[["count", "min", "mean", "max"]])
print("linked_event_id null by type:\n", lab.groupby("label_type").linked_event_id.apply(lambda s: s.isna().sum()))
print("linked id prefix:", lab.linked_event_id.dropna().str[:3].value_counts().to_dict())
print("linked id not found:", (~lab.linked_event_id.dropna().isin(ids)).sum())
print(lab.loc[lab.label_type.isin(["maintenance", "incident_baisse", "pic_inexpliqué"])].sort_values("start_datetime").to_string())

print("\n== Null runs in transactions vs maintenance/incident labels")
tx = pd.read_csv(DATA / "transactions_hourly_train.csv", usecols=["timestamp_hour", "bank_id", "channel", "tx_count"]).drop_duplicates(["timestamp_hour", "bank_id", "channel"])
tx["ts"] = pd.to_datetime(tx.timestamp_hour, format="ISO8601")
nul = tx[tx.tx_count.isna()]
nb = nul.groupby(["bank_id", "ts"]).size().reset_index(name="nch")
print("null hours per bank where ALL channels null:", nb.groupby("bank_id").nch.apply(lambda s: (s >= 4).mean()).round(2).to_dict())
def covered(row, types):
    m = lab[lab.label_type.isin(types) & (lab.start_datetime <= row.ts) & (lab.end_datetime >= row.ts) & (lab.bank_id.isna() | (lab.bank_id == row.bank_id))]
    return len(m) > 0
sample = nb.drop_duplicates(["bank_id"]).head(5)
nb["in_label"] = nb.apply(lambda r: covered(r, ["maintenance", "incident_baisse"]), axis=1)
print("null (bank,hour) covered by maintenance/incident label:", nb.in_label.mean().round(3), "of", len(nb))
print("null hours by hour of day:", nb.ts.dt.hour.value_counts().sort_index().to_dict())

print("\n== USERS")
print(pd.crosstab(usr.role, usr.bank_id.fillna("—")))
