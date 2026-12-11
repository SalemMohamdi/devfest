"""Estimate descriptive event associations using only observations through the train cutoff."""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

if not __package__:
    # Keep the documented direct invocation, including python -I eda/04_event_effects.py.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ml.config import RAW, TRAIN_END

GROUPS = {
    "Ramadan": "ramadan", "fête religieuse": "religious_minor", "jour férié national": "public_holiday",
    "salaires/pensions/prestations": "pay_period", "rentrée scolaire": "school_start", "sport": "sport",
    "soldes et campagnes commerciales": "commercial_sale", "activité touristique": "tourism",
    "échéance administrative ou financière": "admin_deadline",
}


def effect_group(category, title):
    title = title.casefold()
    if category == "fête religieuse":
        if title.startswith("pré-aïd"):
            return "pre_eid"
        if title.startswith("aïd"):
            return "eid_day"
    if category == "salaires/pensions/prestations" and "pensions" in title:
        return "pensions"
    return GROUPS[category]


def known_windows(calendar, declared, audit, cutoff):
    """Use audit state at window start. Exclude windows with ambiguous historical dates."""
    central = calendar.rename(columns={"event_id": "id", "expected_impact": "impact"}).assign(
        source="calendar", bank_id=None, visibility="public", declared_at=None, validated_at=None)
    local = declared.rename(columns={"declared_event_id": "id", "event_type": "category", "declared_impact": "impact"})
    local = local.assign(source="declared", scope="bank")
    events = pd.concat([central, local], ignore_index=True)
    history = {event: group for event, group in audit.sort_values(["action_timestamp", "audit_id"]).groupby("entity_id")}
    summary = {}
    windows = []
    for event in events.itertuples(index=False):
        start, end = pd.Timestamp(event.start_datetime), pd.Timestamp(event.end_datetime)
        counts = summary.setdefault(event.source, {})
        if end > cutoff:
            reason = "window_after_train_cutoff"
        else:
            audit_rows = history.get(event.id, audit.iloc[:0])
            known = audit_rows.loc[audit_rows.action_timestamp.le(start)]
            created = known.action.eq("CREATE").any()
            if pd.notna(event.declared_at):
                created &= pd.Timestamp(event.declared_at) <= start
            if not created:
                reason = "not_known_at_start"
            elif (audit_rows.field_changed.isin(["start_datetime", "end_datetime"]) &
                  audit_rows.action_timestamp.gt(start)).any():
                reason = "date_revised_after_start"
            else:
                states = known.loc[known.field_changed.eq("validation_status"), "new_value"]
                status = states.iloc[-1] if len(states) else None
                allowed = {"confirmé", "estimé"} if event.source == "calendar" else {"approuvé"}
                validated_at = None if pd.isna(event.validated_at) else pd.Timestamp(event.validated_at)
                if status not in allowed or (event.source == "declared" and (validated_at is None or validated_at > start)):
                    reason = "not_eligible_at_start"
                else:
                    reason = "eligible_at_start"
                    impacts = audit_rows.loc[audit_rows.field_changed.isin(["declared_impact", "expected_impact"])]
                    revisions = impacts.loc[impacts.action_timestamp.gt(start)]
                    impact = event.impact if revisions.empty else revisions.old_value.iloc[0]
                    windows.append({
                        "id": event.id, "source": event.source, "bank_id": event.bank_id,
                        "scope": event.scope, "visibility": event.visibility,
                        "category": event.category,
                        "effect_group": effect_group(event.category, event.title) if event.source == "calendar" else event.category,
                        "start": start, "end": end,
                        "channels": [channel.strip() for channel in event.channels_concerned.split(",")],
                        "status_at_start": status, "impact_at_start": impact,
                    })
        counts[reason] = counts.get(reason, 0) + 1
    return windows, summary


def on_series(grid, event):
    channels = grid.channel.isin(event["channels"])
    return channels if event["source"] == "calendar" else channels & grid.bank_id.eq(event["bank_id"])


def aggregate_effects(rows, keys):
    columns = [*keys, "events", "matched_rows", "unmatched_observed_rows", "median", "q25", "q75"]
    if rows.empty:
        return pd.DataFrame(columns=columns)
    # Give each event the same weight regardless of its window length.
    per_event = rows.groupby([*keys, "id"], dropna=False).agg(
        observed=("observed", "sum"), reference=("reference", "sum"),
        matched_rows=("matched_rows", "sum"), unmatched_observed_rows=("unmatched_observed_rows", "sum"))
    per_event["ratio"] = per_event.observed / per_event.reference.where(per_event.reference.gt(0))
    result = per_event.groupby(level=keys, dropna=False).agg(
        events=("ratio", "count"), matched_rows=("matched_rows", "sum"),
        unmatched_observed_rows=("unmatched_observed_rows", "sum"), median=("ratio", "median"),
        q25=("ratio", lambda rows: rows.quantile(.25)), q75=("ratio", lambda rows: rows.quantile(.75)))
    return result.reset_index()[columns]


def analyze_event_effects(history, calendar, declared, audit, cutoff=TRAIN_END):
    grid = history.loc[history.ts.le(cutoff)].sort_values(["bank_id", "channel", "ts"]).reset_index(drop=True)
    audit = audit.assign(action_timestamp=pd.to_datetime(audit.action_timestamp, format="ISO8601"))
    windows, summary = known_windows(calendar, declared, audit, cutoff)
    grid["overlaps"] = 0
    for event in windows:
        active = on_series(grid, event) & grid.ts.between(event["start"], event["end"])
        grid.loc[active, "overlaps"] += 1

    usual = grid.tx_count.where(grid.overlaps.eq(0) & ~grid.lbl_maintenance & ~grid.lbl_incident_baisse)
    grouped = usual.groupby([grid.bank_id, grid.channel], observed=True)
    previous_weeks = pd.concat([grouped.shift(168 * lag).rename(lag) for lag in range(1, 5)], axis=1)
    enough = previous_weeks.notna().sum(axis=1).ge(2)
    normal = previous_weeks.median(axis=1)
    grid["reference"] = normal.where(enough & normal.gt(0))
    records = []
    for event in windows:
        # Private declarations bound concurrent windows locally without appearing in association exports.
        if event["visibility"] == "organisation_uniquement":
            continue
        # The volumes lack a region dimension. Regional calendar windows are retained for
        # potential-overlap counting across all banks, without claiming a regional lift.
        if event["source"] == "calendar" and event["scope"] != "national":
            continue
        series = on_series(grid, event)
        ranges = {
            "before_24h": (grid.ts.ge(event["start"] - pd.Timedelta(hours=24)) & grid.ts.lt(event["start"])),
            "during": grid.ts.between(event["start"], event["end"]),
            "after_24h": (grid.ts.gt(event["end"]) & grid.ts.le(event["end"] + pd.Timedelta(hours=24))),
        }
        for phase, mask in ranges.items():
            sub = grid.loc[series & mask & grid.tx_count.notna()]
            concurrent = sub.overlaps.gt(1 if phase == "during" else 0)
            for confounded, exposure in sub.groupby(concurrent):
                for (bank, channel), group in exposure.groupby(["bank_id", "channel"], observed=True):
                    matched = group.loc[group.reference.notna()]
                    records.append({
                        "id": event["id"], "source": event["source"], "category": event["category"],
                        "effect_group": event["effect_group"], "status_at_start": event["status_at_start"],
                        "impact_at_start": event["impact_at_start"], "bank_id": bank, "channel": channel,
                        "phase": phase, "concurrent_event": bool(confounded), "matched_rows": len(matched),
                        "unmatched_observed_rows": len(group) - len(matched),
                        "observed": matched.tx_count.sum(min_count=1), "reference": matched.reference.sum(min_count=1),
                    })
    measurements = pd.DataFrame(records)
    base = ["source", "effect_group", "phase", "concurrent_event"]
    reports = {
        "effects": aggregate_effects(measurements, base),
        "effects_by_bank_channel": aggregate_effects(measurements, [*base, "bank_id", "channel"]),
        "effects_by_status_impact": aggregate_effects(measurements, [*base, "status_at_start", "impact_at_start"]),
    }
    coverage = {
        "train_end_inclusive": cutoff.isoformat(), "eligible_windows_by_source": summary,
        "calendar_scope_counts": calendar.scope.value_counts().to_dict(),
        "eligible_regional_windows_as_possible_overlap": sum(e["source"] == "calendar" and e["scope"] != "national"
                                                             for e in windows),
        "eligible_private_windows_as_overlap_only": sum(e["visibility"] == "organisation_uniquement" for e in windows),
        "train_series_hours_with_multiple_events": int(grid.overlaps.gt(1).sum()),
        "train_series_hours_with_usable_reference": int(grid.reference.notna().sum()),
        "audit_actions_after_train": int(audit.action_timestamp.gt(cutoff).sum()),
    }
    return reports, coverage


def plot_effects(report, output):
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ModuleNotFoundError as exc:
        if exc.name != "matplotlib":
            raise
        print("PNG indisponible. Les données du graphique sont disponibles en CSV.")
        return
    rows = report.loc[report.phase.eq("during") & ~report.concurrent_event & report.events.ge(2)].copy()
    rows = rows.sort_values(["source", "median"])
    if rows.empty:
        return
    fig, ax = plt.subplots(figsize=(10, max(4.5, .46 * len(rows))), layout="constrained")
    y = np.arange(len(rows))
    ax.errorbar(rows["median"], y, xerr=[rows["median"] - rows.q25, rows.q75 - rows["median"]],
                fmt="o", color="#154c67", capsize=3)
    ax.axvline(1, linestyle="--", linewidth=1, color="#ae4927")
    ax.set(yticks=y, yticklabels=[f"{group.replace('_', ' ')}  (n={n})" for group, n in
                                 zip(rows.effect_group, rows.events)],
           xlabel="Volume observé / référence historique (médiane et intervalle interquartile)",
           title="Associations pendant les événements sans chevauchement identifié")
    ax.grid(axis="x", alpha=.2)
    fig.savefig(output / "04_event_effects.png", dpi=155)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("raw_dir", nargs="?", default=RAW, type=Path)
    parser.add_argument("--output-dir", type=Path)
    args = parser.parse_args()
    processed = args.raw_dir.parent / "processed"
    output = args.output_dir or processed / "eda"
    history = pd.read_parquet(processed / "tx_clean.parquet")
    calendar, declared, audit = (pd.read_csv(args.raw_dir / f"{name}.csv", encoding="utf-8")
                                 for name in ("calendar_events", "declared_events", "event_audit_log"))
    reports, coverage = analyze_event_effects(history, calendar, declared, audit)
    output.mkdir(parents=True, exist_ok=True)
    for key, table in reports.items():
        table.to_csv(output / f"04_{key}.csv", index=False)
    (output / "04_point_in_time.json").write_text(json.dumps(coverage, ensure_ascii=False, indent=2), encoding="utf-8")
    plot_effects(reports["effects"], output)
    print(json.dumps(coverage, ensure_ascii=False, indent=2))
    print(reports["effects"].query("phase == 'during' and not concurrent_event").round(3).to_string(index=False))


if __name__ == "__main__":
    main()
