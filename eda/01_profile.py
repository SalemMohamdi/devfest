"""Profile the complete student pack and verify keys, relationships and audit coverage."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

RAW_DIR = Path(__file__).resolve().parents[1] / "data" / "raw"
TX_KEY = ["timestamp_hour", "bank_id", "channel"]
MEASURES = ["tx_count", "approved_count", "declined_count", "amount_dzd"]
CHANNELS = ["TPE", "GAB", "ECOMMERCE", "MOBILE", "GUICHET"]
PRIMARY_KEYS = {
    "banks": ["bank_id"],
    "users": ["user_id"],
    "transactions_hourly_train": TX_KEY,
    "calendar_events": ["event_id"],
    "declared_events": ["declared_event_id"],
    "event_audit_log": ["audit_id"],
    "peak_labels_train": ["label_id"],
}
TIMES = {
    "banks": [f"launch_{channel}" for channel in CHANNELS],
    "users": ["created_at"],
    "transactions_hourly_train": ["timestamp_hour"],
    "calendar_events": ["start_datetime", "end_datetime"],
    "declared_events": ["start_datetime", "end_datetime", "declared_at", "validated_at"],
    "event_audit_log": ["action_timestamp"],
    "peak_labels_train": ["start_datetime", "end_datetime"],
}


def inventory(frame, key, time_columns):
    unique = frame.drop_duplicates()
    timestamp_quality = {}
    for column in time_columns:
        raw = frame[column].dropna()
        parsed = pd.to_datetime(raw, format="ISO8601", utc=True, errors="coerce")
        timestamp_quality[column] = {
            "invalid": int(parsed.isna().sum()),
            "wrong_offset": int((~raw.str.endswith("+01:00")).sum()),
            "first": raw.min() if len(raw) else None,
            "last": raw.max() if len(raw) else None,
        }
    numbers = frame.select_dtypes(include="number")
    return {
        "rows": len(frame),
        "columns": len(frame.columns),
        "dtypes": frame.dtypes.astype(str).to_dict(),
        "nulls": frame.isna().sum().to_dict(),
        "distinct_values": frame.nunique().to_dict(),
        "numeric_quantiles": json.loads(numbers.quantile([.01, .5, .95, .99, 1]).to_json()),
        "primary_key": key,
        "null_key_rows": int(frame[key].isna().any(axis=1).sum()),
        "exact_duplicates": len(frame) - len(unique),
        "conflicting_keys": len(unique.loc[unique.duplicated(key, keep=False), key].drop_duplicates()),
        "timestamps": timestamp_quality,
    }


def invalid_reference(values, allowed, optional=False):
    invalid = ~values.isin(allowed)
    if optional:
        invalid &= values.notna()
    return int(invalid.sum())


def profile(raw_dir):
    tables = {name: pd.read_csv(raw_dir / f"{name}.csv", encoding="utf-8") for name in PRIMARY_KEYS}
    banks, users, tx, calendar, declared, audit, labels = tables.values()
    report = {name: inventory(frame, PRIMARY_KEYS[name], TIMES[name]) for name, frame in tables.items()}
    events = pd.concat([calendar.event_id, declared.declared_event_id])
    audit_ids = {"calendar_event": calendar.event_id, "declared_event": declared.declared_event_id}
    fk = {
        "tx_bank": invalid_reference(tx.bank_id, banks.bank_id),
        "users_bank": invalid_reference(users.bank_id, banks.bank_id, optional=True),
        "calendar_responsible": invalid_reference(calendar.responsible_user, users.user_id),
        "declared_bank": invalid_reference(declared.bank_id, banks.bank_id),
        "declared_created_by": invalid_reference(declared.created_by, users.user_id),
        "declared_validated_by": invalid_reference(declared.validated_by, users.user_id, optional=True),
        "audit_actor": invalid_reference(audit.actor_user_id, users.user_id),
        "audit_entity": sum(int((~group.entity_id.isin(audit_ids.get(kind, []))).sum())
                            for kind, group in audit.groupby("entity_type", dropna=False)),
        "label_bank": invalid_reference(labels.bank_id, banks.bank_id, optional=True),
        "label_event": invalid_reference(labels.linked_event_id, events, optional=True),
    }
    bank_weights = banks.filter(regex=r"^weight_")
    channel_shares = banks.filter(regex=r"^share_")
    markets = banks.market_share
    user_bank = users.drop_duplicates("user_id", keep=False).set_index("user_id").bank_id
    validator_bank = declared.validated_by.map(user_bank)
    known_validation = declared.validation_status.isin(["approuvé", "rejeté"])
    status_rules = {
        "users_email_duplicate": int(users.email.duplicated().sum()),
        "users_bank_role_inconsistent": int(users.role.eq("administrateur_central").ne(users.bank_id.isna()).sum()),
        "users_role_unknown": int((~users.role.isin(["administrateur_central", "administrateur_banque",
                                                    "utilisateur_banque"])).sum()),
        "declared_creator_bank_mismatch": int(declared.created_by.map(user_bank).ne(declared.bank_id).sum()),
        "declared_validator_wrong_bank": int((validator_bank.notna() & validator_bank.ne(declared.bank_id)).sum()),
        "declared_validation_inconsistent": int((declared.validated_by.notna().ne(known_validation)
                                                  | declared.validated_at.notna().ne(known_validation)).sum()),
        "declared_after_start": int(declared.declared_at.gt(declared.start_datetime).sum()),
        "declared_validation_precedes_creation": int(declared.validated_at.fillna(declared.declared_at)
                                                       .lt(declared.declared_at).sum()),
        "bank_capacity_invalid": int((~np.isfinite(banks.capacity_tx_per_hour)
                                      | banks.capacity_tx_per_hour.le(0)).sum()),
        "bank_regional_weights_invalid": int((~np.isclose(bank_weights.sum(axis=1), 1)
                                               | ~bank_weights.ge(0).all(axis=1)).sum()),
        "bank_channel_shares_invalid": int((~np.isclose(channel_shares.sum(axis=1), 1)
                                              | ~channel_shares.ge(0).all(axis=1)).sum()),
        "bank_market_share_invalid": bool(not np.isclose(markets.sum(), 1) or not markets.between(0, 1).all()),
        "calendar_confidence_invalid": int((~calendar.confidence_level.between(0, 1)).sum()),
        "event_id_collision": int(events.duplicated().sum()),
        "label_channel_invalid": invalid_reference(labels.channel, CHANNELS),
    }
    for name, frame, enums in (
        ("calendar", calendar, {"validation_status": ["confirmé", "estimé", "proposé"],
                                "expected_impact": ["faible", "moyen", "élevé"]}),
        ("declared", declared, {"validation_status": ["approuvé", "rejeté", "en_attente"],
                                "declared_impact": ["faible", "moyen", "élevé"],
                                "visibility": ["soumis_validation", "publié_immédiatement", "organisation_uniquement"]}),
        ("labels", labels, {"label_type": ["pic_événement", "pic_inexpliqué", "incident_baisse", "maintenance"]}),
    ):
        status_rules[f"{name}_end_before_start"] = int(frame.end_datetime.lt(frame.start_datetime).sum())
        for column, allowed in enums.items():
            status_rules[f"{name}_{column}_invalid"] = invalid_reference(frame[column], allowed)
        if "channels_concerned" in frame:
            tokens = frame.channels_concerned.str.split(",").explode().str.strip()
            status_rules[f"{name}_channels_invalid"] = invalid_reference(tokens, CHANNELS)

    distinct = tx.drop_duplicates()
    incomplete = distinct[MEASURES].isna()
    matched = distinct.dropna(subset=MEASURES[:3])
    launches = banks.drop_duplicates("bank_id", keep=False).set_index("bank_id")[
        [f"launch_{channel}" for channel in CHANNELS]].stack()
    launches.index = pd.MultiIndex.from_tuples([(bank, field.removeprefix("launch_")) for bank, field in launches.index])
    distinct = distinct.assign(
        launch=launches.reindex(pd.MultiIndex.from_frame(distinct[["bank_id", "channel"]])).to_numpy(),
    )
    before_launch = distinct.launch.notna() & distinct.timestamp_hour.lt(distinct.launch.fillna(""))
    start = pd.Timestamp(distinct.timestamp_hour.min())
    end = pd.Timestamp(distinct.timestamp_hour.max())
    period_hours = len(pd.date_range(start, end, freq="h"))
    active_expected = sum(len(pd.date_range(max(start, pd.Timestamp(value)), end, freq="h")) for value in launches)
    active_keys = distinct.loc[distinct.launch.notna() & ~before_launch, TX_KEY].drop_duplicates()
    tx_stats = {
        "unique_rows": len(distinct),
        "distinct_hours": int(distinct.timestamp_hour.nunique()),
        "theoretical_hours_all_channels": period_hours * len(launches),
        "hours_excluded_by_launch": period_hours * len(launches) - active_expected,
        "expected_active_hours": active_expected,
        "expected_active_hours_missing_from_source": active_expected - len(active_keys),
        "non_hourly_timestamps": int((~distinct.timestamp_hour.str.fullmatch(r".*T\d{2}:00:00\+01:00", na=False)).sum()),
        "invalid_channels": invalid_reference(distinct.channel, CHANNELS),
        "rows_before_launch": int(before_launch.sum()),
        "all_measures_missing": int(incomplete.all(axis=1).sum()),
        "partial_missing": int((incomplete.any(axis=1) & ~incomplete.all(axis=1)).sum()),
        "negative_measure_rows": int(distinct[MEASURES].lt(0).any(axis=1).sum()),
        "infinite_measure_rows": int(np.isinf(distinct[MEASURES].to_numpy(dtype=float)).any(axis=1).sum()),
        "identity_violations": int(matched.tx_count.ne(matched.approved_count + matched.declined_count).sum()),
        "zero_rows": int(distinct.tx_count.eq(0).sum()),
        "observed_transactions": float(distinct.tx_count.sum()),
    }
    ordered = audit.sort_values(["action_timestamp", "audit_id"])
    creates = ordered.loc[ordered.action.eq("CREATE")]
    final_status = pd.concat([calendar.set_index("event_id").validation_status,
                              declared.set_index("declared_event_id").validation_status])
    audit_status = ordered.loc[ordered.field_changed.eq("validation_status")].groupby("entity_id").new_value.last()
    previous = ordered.groupby(["entity_id", "field_changed"]).new_value.shift()
    known_previous = previous.notna()
    final_field_checks = {}
    for field in ("declared_impact", "start_datetime"):
        recorded = ordered.loc[ordered.field_changed.eq(field)].groupby("entity_id").new_value.last()
        current = declared.set_index("declared_event_id")[field]
        if field == "start_datetime":
            current = pd.concat([current, calendar.set_index("event_id").start_datetime])
        final_field_checks[field] = int(recorded.ne(current.reindex(recorded.index)).sum())
    audit_stats = {
        "creates_per_source": creates.entity_type.value_counts().to_dict(),
        "events_without_create": int((~events.isin(creates.entity_id)).sum()),
        "duplicate_create_rows": int(creates.entity_id.duplicated().sum()),
        "final_status_mismatches": int(final_status.ne(audit_status.reindex(final_status.index)).sum()),
        "final_revised_field_mismatches": final_field_checks,
        "broken_old_to_new_chain": int((known_previous & previous.ne(ordered.old_value)).sum()),
        "actions": audit.action.value_counts().to_dict(),
        "audited_fields": audit.field_changed.value_counts().to_dict(),
        "declared_create_states": creates.loc[creates.entity_type.eq("declared_event")].new_value.value_counts().to_dict(),
        "after_observed_history": int(audit.action_timestamp.gt(distinct.timestamp_hour.max()).sum()),
    }
    availability = distinct.assign(month=distinct.timestamp_hour.str.slice(0, 7)).groupby(
        ["bank_id", "channel", "month"], dropna=False).tx_count.agg(active_rows="size", observed="count").reset_index()
    availability["missing"] = availability.active_rows - availability.observed
    report = {
        "files": report, "foreign_key_violations": fk, "metadata_checks": status_rules,
        "transactions": tx_stats, "audit": audit_stats,
        "sha256": {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                   for p in sorted(raw_dir.glob("*")) if p.is_file() and p.suffix in {".csv", ".md"}},
    }
    return report, availability


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("raw_dir", nargs="?", default=RAW_DIR, type=Path)
    parser.add_argument("--output-dir", type=Path)
    args = parser.parse_args()
    output = args.output_dir or args.raw_dir.parent / "processed" / "eda"
    report, availability = profile(args.raw_dir)
    output.mkdir(parents=True, exist_ok=True)
    (output / "01_profile.json").write_text(json.dumps(report, ensure_ascii=False, allow_nan=False, indent=2),
                                           encoding="utf-8")
    availability.to_csv(output / "01_missing_by_series_month.csv", index=False)
    print(json.dumps({key: report[key] for key in ("transactions", "foreign_key_violations", "metadata_checks", "audit")},
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
