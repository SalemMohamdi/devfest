"""DO-1 (M4) - build the frontend mock API responses from the REAL CSVs.

Shapes follow the API contract in ARCHITECTURE.md §7 exactly, so M3 can build pages before the backend exists.
Forecast numbers are a simple rule (mix of last week + 4-week average), NOT the ML model: every file that
contains invented numbers has "_mock": true.

Run from the repo root:   python scripts/make_mocks.py
Output:                   frontend/src/api/mock/*.json
"""
import json
import re
import unicodedata
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
OUT = ROOT / "frontend" / "src" / "api" / "mock"
AS_OF = pd.Timestamp("2026-10-31T23:00:00+01:00")
CHANNELS = ["TPE", "GAB", "ECOMMERCE", "MOBILE", "GUICHET"]

# ---------- CSV value -> ASCII code (CLAUDE.md §6) ----------
CODE = {
    "administrateur_central": "central_admin", "administrateur_banque": "bank_admin", "utilisateur_banque": "bank_user",
    "confirmé": "confirme", "estimé": "estime", "proposé": "propose",
    "approuvé": "approuve", "rejeté": "rejete", "en_attente": "en_attente", "créé": "cree",
    "publié_immédiatement": "publie_immediatement", "soumis_validation": "soumis_validation",
    "organisation_uniquement": "organisation_uniquement",
    "faible": "faible", "moyen": "moyen", "élevé": "eleve",
}


def code(v):
    return CODE.get(v, v) if isinstance(v, str) else v


def slug(text):
    t = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "_", t.lower()).strip("_")


def iso(ts):
    return None if pd.isna(ts) else pd.Timestamp(ts).isoformat()


def clean(v):
    """JSON-safe value: NaN -> None, numpy -> python."""
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return None
    if isinstance(v, (np.integer,)):
        return int(v)
    if isinstance(v, (np.floating,)):
        return None if np.isnan(v) else float(v)
    return v


def write(name, obj):
    path = OUT / name
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"  {name:32s} {path.stat().st_size / 1024:7.1f} KB")


# ---------- load ----------
rd = lambda n: pd.read_csv(RAW / n, encoding="utf-8")
banks, users, cal, dec, aud, lab = (rd("banks.csv"), rd("users.csv"), rd("calendar_events.csv"),
                                    rd("declared_events.csv"), rd("event_audit_log.csv"), rd("peak_labels_train.csv"))
tx = rd("transactions_hourly_train.csv").drop_duplicates(["timestamp_hour", "bank_id", "channel"])
tx["ts"] = pd.to_datetime(tx.timestamp_hour, format="ISO8601")
for df, cols in [(cal, ["start_datetime", "end_datetime"]), (dec, ["start_datetime", "end_datetime", "declared_at", "validated_at"]),
                 (aud, ["action_timestamp"])]:
    for c in cols:
        df[c] = pd.to_datetime(df[c], format="ISO8601")

OUT.mkdir(parents=True, exist_ok=True)
print("writing mocks to", OUT)

# ---------- auth / reference ----------
def user_obj(r):
    return {"user_id": r.user_id, "role": code(r.role), "bank_id": clean(r.bank_id) if isinstance(r.bank_id, str) else None,
            "full_name": r.full_name}


demo_accounts = [user_obj(r) for r in users.itertuples()]
u_b01 = next(u for u in demo_accounts if u["user_id"] == "USR_B01_U01")
write("auth_demo_accounts.json", demo_accounts)
write("auth_login.json", {"access_token": "mock-token-USR_B01_U01", "user": u_b01})
write("auth_me.json", u_b01)

banks_out = [{"bank_id": b.bank_id, "name": b.bank_name, "capacity_tx_per_hour": int(b.capacity_tx_per_hour),
              "launches": {ch: getattr(b, f"launch_{ch}") for ch in CHANNELS}} for b in banks.itertuples()]
write("banks.json", banks_out)

cal_cats = sorted(cal.category.unique())
dec_cats = sorted(dec.event_type.unique())
EFFECT_GROUP = {"Ramadan": "ramadan", "fête religieuse": "religious (pre_eid / eid_day / religious_minor by title)",
                "jour férié national": "public_holiday", "rentrée scolaire": "school_start",
                "salaires/pensions/prestations": "pay_period / pensions (by title)", "sport": "sport",
                "soldes et campagnes commerciales": "commercial_sale", "activité touristique": "tourism",
                "échéance administrative ou financière": "admin_deadline"}
categories = ([{"code": slug(c), "label_fr": c, "effect_group": EFFECT_GROUP.get(c, "other"), "source": "calendar"} for c in cal_cats]
              + [{"code": slug(c), "label_fr": c, "effect_group": "declared_uplift", "source": "declared"} for c in dec_cats])
write("admin_categories.json", categories)
write("meta.json", {
    "as_of": iso(AS_OF), "channels": CHANNELS,
    "categories": [{k: c[k] for k in ("code", "label_fr", "effect_group")} for c in categories],
    "statuses": {"calendar": ["confirme", "estime", "propose"], "declared": ["en_attente", "approuve", "rejete"],
                 "visibility": ["public", "publie_immediatement", "soumis_validation", "organisation_uniquement"],
                 "alert": ["nouvelle", "prise_en_compte", "remplacee"]},
    "impacts": ["faible", "moyen", "eleve"], "horizons": ["1h", "24h", "168h"],
})

# ---------- history + simple mock forecast ----------
def bank_total(bank_id):
    s = tx[tx.bank_id == bank_id].groupby("ts").tx_count.sum(min_count=1)  # all channels null -> NaN (feed gap)
    return s.asfreq("h")


DEMO_EVENT = {"event_id": "DEC_0051", "bank_id": "BNK_01", "start": pd.Timestamp("2026-11-05T10:00:00+01:00"),
              "end": pd.Timestamp("2026-11-05T22:00:00+01:00"), "factor": 1.45}


def mock_forecast(bank_id, with_demo_event):
    s = bank_total(bank_id)
    pts = []
    for lead in range(1, 169):
        ts = AS_OF + pd.Timedelta(hours=lead)
        lags = [s.get(ts - pd.Timedelta(hours=168 * k), np.nan) for k in (1, 2, 3, 4)]
        baseline = lags[0] if not np.isnan(lags[0]) else lags[1]
        normal = float(np.nanmean(lags))
        yhat = (0.5 * baseline + 0.5 * normal) * 1.02
        if with_demo_event and bank_id == DEMO_EVENT["bank_id"] and DEMO_EVENT["start"] <= ts <= DEMO_EVENT["end"]:
            yhat *= DEMO_EVENT["factor"]
        is_peak = yhat >= normal * 1.3 and yhat >= 100
        pts.append({"ts": iso(ts), "lead": lead, "yhat": round(yhat), "lo": round(yhat * 0.88), "hi": round(yhat * 1.12),
                    "baseline": round(baseline), "normal": round(normal), "observed": None, "is_peak": bool(is_peak),
                    "scenario_yhat": None})
    return pts


def forecast_response(bank_id, run_id, pts, explanations):
    cap = int(banks.set_index("bank_id").loc[bank_id, "capacity_tx_per_hour"])
    return {"_mock": True, "run_id": run_id, "as_of": iso(AS_OF), "model": "mock", "bank_id": bank_id, "channel": "ALL",
            "points": pts, "explanations": explanations, "capacity_tx_per_hour": cap}


hist = bank_total("BNK_01")
hist = hist[(hist.index >= AS_OF - pd.Timedelta(days=14) + pd.Timedelta(hours=1)) & (hist.index <= AS_OF)]
write("history.json", {"bank_id": "BNK_01", "channel": "ALL", "freq": "hour",
                       "points": [{"ts": iso(t), "value": clean(v)} for t, v in hist.items()]})

pts01 = mock_forecast("BNK_01", with_demo_event=True)
expl = [{"event_id": "DEC_0051", "title": "Billetterie en ligne finale Coupe d'Algérie (démo)", "status": "approuve",
         "effect_pct": 45.0, "effect_lo_pct": 25.0, "effect_hi_pct": 68.0,
         "start": iso(DEMO_EVENT["start"]), "end": iso(DEMO_EVENT["end"]), "note": "Effet estimé, pas une certitude"}]
write("forecasts.json", forecast_response("BNK_01", "RUN_0002", pts01, expl))
# "before approval" version with the "if approved" scenario curve (validation queue)
pts01_before = mock_forecast("BNK_01", with_demo_event=False)
for p, q in zip(pts01_before, pts01):
    p["scenario_yhat"] = q["yhat"] if q["yhat"] != p["yhat"] else None
write("forecasts_scenario.json", forecast_response("BNK_01", "RUN_0001", pts01_before, []))
write("forecasts_bnk02.json", forecast_response("BNK_02", "RUN_0003", mock_forecast("BNK_02", False), []))


def summary(pts):
    cards = []
    for h, lead in (("1h", 1), ("24h", 24), ("168h", 168)):
        p = pts[lead - 1]
        nxt = next((q for q in pts[:lead] if q["is_peak"]), None)
        cards.append({"horizon": h, "yhat": p["yhat"], "lo": p["lo"], "hi": p["hi"], "normal": p["normal"],
                      "pct_vs_normal": round(100 * (p["yhat"] / p["normal"] - 1), 1),
                      "next_peak": {"ts": nxt["ts"], "yhat": nxt["yhat"]} if nxt else None})
    return cards


write("forecasts_summary.json", {"_mock": True, "as_of": iso(AS_OF), "bank_id": "BNK_01", "cards": summary(pts01)})

# ---------- alerts (from the mock forecast peaks + hand-made examples for every status/priority) ----------
ACTION = {"GAB": "Vérifier l'approvisionnement en espèces des GAB",
          "ECOMMERCE": "Vérifier la supervision de la passerelle e-commerce et l'astreinte",
          "TPE": "Prévenir le support commerçants", "MOBILE": "Vérifier la supervision de l'application mobile",
          "GUICHET": "Prévoir le renfort des agences", None: "Vérifier la marge de capacité avec l'équipe infrastructure"}


def horizon_of(lead):
    return "1h" if lead <= 1 else "24h" if lead <= 24 else "168h"


alerts, n = [], 1
peak_pts = [p for p in pts01 if p["is_peak"]]
groups = []
for p in peak_pts:
    if groups and p["lead"] == groups[-1][-1]["lead"] + 1:
        groups[-1].append(p)
    else:
        groups.append([p])
for g in groups:
    top = max(g, key=lambda p: p["yhat"])
    pct = round(100 * (top["yhat"] / top["normal"] - 1), 1)
    linked = ["DEC_0051"] if any(DEMO_EVENT["start"].isoformat() <= p["ts"] <= DEMO_EVENT["end"].isoformat() for p in g) else []
    prio = "haute" if pct >= 60 or (g[0]["lead"] <= 24 and pct >= 40) else "moyenne" if pct >= 30 else "basse"
    reason = f"Prévision max {top['yhat']:,} tx/h".replace(",", " ") + f", +{pct:.0f} % vs niveau habituel"
    if linked:
        reason += " ; lié à DEC_0051 (approuvé)"
    alerts.append({"alert_id": f"ALR_{n:04d}", "run_id": "RUN_0002", "bank_id": "BNK_01", "channel": None,
                   "start": g[0]["ts"], "end": g[-1]["ts"], "horizon": horizon_of(g[0]["lead"]), "priority": prio,
                   "title": "Pic de volume attendu", "reason": reason, "suggested_action": ACTION[None] if not linked else ACTION["ECOMMERCE"],
                   "pct_vs_normal": pct, "capacity_pct": round(100 * top["yhat"] / 21200, 1) if top["yhat"] >= 0.85 * 21200 else None,
                   "linked_event_ids": linked, "status": "nouvelle", "ack_by": None, "ack_at": None, "ack_comment": None})
    n += 1
examples = [
    {"channel": "GAB", "start": "2026-11-01T08:00:00+01:00", "end": "2026-11-01T13:00:00+01:00", "horizon": "24h", "priority": "moyenne",
     "reason": "Prévision max 4 120 tx/h, +34 % vs niveau habituel ; lié à CAL_0073 (estimé)", "pct": 34.0, "linked": ["CAL_0073"],
     "status": "nouvelle"},
    {"channel": "ECOMMERCE", "start": "2026-11-01T00:00:00+01:00", "end": "2026-11-01T00:00:00+01:00", "horizon": "1h", "priority": "basse",
     "reason": "Prévision 610 tx/h, +31 % vs niveau habituel", "pct": 31.0, "linked": [], "status": "prise_en_compte",
     "ack": ("USR_B01_ADM", "2026-10-31T23:10:00+01:00", "Vu, astreinte e-commerce prévenue")},
    {"channel": "MOBILE", "start": "2026-11-03T18:00:00+01:00", "end": "2026-11-03T21:00:00+01:00", "horizon": "168h", "priority": "basse",
     "reason": "Prévision max 980 tx/h, +30 % vs niveau habituel", "pct": 30.0, "linked": [], "status": "remplacee"},
]
for e in examples:
    ack = e.get("ack", (None, None, None))
    alerts.append({"alert_id": f"ALR_{n:04d}", "run_id": "RUN_0001" if e["status"] == "remplacee" else "RUN_0002", "bank_id": "BNK_01",
                   "channel": e["channel"], "start": e["start"], "end": e["end"], "horizon": e["horizon"], "priority": e["priority"],
                   "title": "Pic de volume attendu", "reason": e["reason"], "suggested_action": ACTION[e["channel"]],
                   "pct_vs_normal": e["pct"], "capacity_pct": None, "linked_event_ids": e["linked"], "status": e["status"],
                   "ack_by": ack[0], "ack_at": ack[1], "ack_comment": ack[2]})
    n += 1
for a in alerts:
    a["_mock"] = True
write("alerts.json", alerts)
write("forecast_run.json", {"_mock": True, "run_id": "RUN_0002", "as_of": iso(AS_OF), "created_at": "2026-10-31T23:05:00+01:00",
                            "alerts_created": len([a for a in alerts if a["run_id"] == "RUN_0002"]),
                            "alerts": [a for a in alerts if a["run_id"] == "RUN_0002"]})

# ---------- events (as seen by a BNK_01 bank user) ----------
created_at = aud[aud.action == "CREATE"].set_index("entity_id").action_timestamp
updated_at = aud.groupby("entity_id").action_timestamp.max()


def cal_obj(r):
    return {"event_id": r.event_id, "source": "calendar", "bank_id": None, "title": r.title, "category": slug(r.category),
            "start": iso(r.start_datetime), "end": iso(r.end_datetime), "scope": r.scope, "channels": r.channels_concerned.split(","),
            "impact": code(r.expected_impact), "description": r.description, "source_comment": r.source,
            "status": code(r.validation_status), "visibility": "public", "confidence": float(r.confidence_level),
            "created_by": r.responsible_user, "responsible_user": r.responsible_user, "validated_by": None, "validated_at": None,
            "created_at": iso(created_at.get(r.event_id)), "updated_at": iso(updated_at.get(r.event_id)),
            "can_edit": False, "can_validate": False}


def dec_obj(r, viewer_bank="BNK_01", validator=False):
    own = r.bank_id == viewer_bank
    status = code(r.validation_status)
    return {"event_id": r.declared_event_id, "source": "declared", "bank_id": r.bank_id, "title": r.title, "category": slug(r.event_type),
            "start": iso(r.start_datetime), "end": iso(r.end_datetime), "scope": "national", "channels": r.channels_concerned.split(","),
            "impact": code(r.declared_impact), "description": r.description, "source_comment": "",
            "status": status, "visibility": code(r.visibility), "confidence": None, "created_by": r.created_by,
            "responsible_user": r.created_by, "validated_by": clean(r.validated_by) if isinstance(r.validated_by, str) else None,
            "validated_at": iso(r.validated_at), "created_at": iso(r.declared_at), "updated_at": iso(updated_at.get(r.declared_event_id, r.declared_at)),
            "can_edit": own and status == "en_attente", "can_validate": validator and status == "en_attente"}


lo, hi = pd.Timestamp("2026-10-01T00:00:00+01:00"), pd.Timestamp("2026-12-31T23:59:00+01:00")
events = [cal_obj(r) for r in cal.itertuples() if r.end_datetime >= lo]
# bank-user visibility rule (scope.can_see_event): own bank -> everything; other banks -> only approved & not org-only
for r in dec.itertuples():
    if r.end_datetime < lo:
        continue
    visible = r.bank_id == "BNK_01" or (r.validation_status == "approuvé" and r.visibility != "organisation_uniquement")
    if visible:
        events.append(dec_obj(r))
demo_pending = {"event_id": "DEC_0051", "source": "declared", "bank_id": "BNK_01",
                "title": "Billetterie en ligne finale Coupe d'Algérie (démo)", "category": slug("billetterie en ligne"),
                "start": iso(DEMO_EVENT["start"]), "end": iso(DEMO_EVENT["end"]), "scope": "national", "channels": ["ECOMMERCE", "MOBILE"],
                "impact": "eleve", "description": "Ouverture de la billetterie en ligne pour la finale ; forte demande attendue.",
                "source_comment": "Déclaré par l'équipe e-commerce BNK_01", "status": "en_attente", "visibility": "soumis_validation",
                "confidence": None, "created_by": "USR_B01_U01", "responsible_user": "USR_B01_U01", "validated_by": None, "validated_at": None,
                "created_at": "2026-10-31T21:00:00+01:00", "updated_at": "2026-10-31T21:00:00+01:00", "can_edit": True, "can_validate": False}
events.append(demo_pending)
events.sort(key=lambda e: e["start"])
write("events.json", events)
write("event_detail.json", demo_pending)
write("event_create_response.json", {**demo_pending, "rule_applied": "Impact élevé : soumis à validation de l'administration centrale"})

pending = [dec_obj(r, viewer_bank=None, validator=True) for r in dec.itertuples() if r.validation_status == "en_attente"]
pending.append({**demo_pending, "can_edit": False, "can_validate": True})
write("events_pending.json", pending)

# ---------- audit ----------
def audit_obj(r):
    return {"audit_id": r.audit_id, "entity_type": r.entity_type, "entity_id": r.entity_id, "action": r.action,
            "actor_user_id": r.actor_user_id, "action_timestamp": iso(r.action_timestamp), "field_changed": r.field_changed,
            "old_value": code(r.old_value) if isinstance(r.old_value, str) else None, "new_value": code(r.new_value), "comment": r.comment}


audit_rows = [audit_obj(r) for r in aud.itertuples()]
audit_rows.append({"audit_id": "AUD_00250", "entity_type": "declared_event", "entity_id": "DEC_0051", "action": "CREATE",
                   "actor_user_id": "USR_B01_U01", "action_timestamp": "2026-10-31T21:00:00+01:00", "field_changed": "validation_status",
                   "old_value": None, "new_value": "en_attente", "comment": "Déclaration (démo) : billetterie en ligne finale"})
write("audit.json", list(reversed(audit_rows))[:60])  # newest first, like the real endpoint
write("event_history.json", [a for a in audit_rows if a["entity_id"] == "DEC_0014"])

# ---------- model metrics: baseline numbers REAL (seasonal naive on the test period), model numbers PLACEHOLDER ----------
s = tx.sort_values("ts").set_index("ts")
rows = []
for (b, ch), g in s.groupby(["bank_id", "channel"]):
    y = g.tx_count.asfreq("h")
    base = y.shift(168)
    normal = pd.concat([y.shift(168 * k) for k in (1, 2, 3, 4)], axis=1).mean(axis=1)
    rows.append(pd.DataFrame({"y": y, "yhat": base, "n": normal, "channel": ch}))
ev = pd.concat(rows)
ev = ev[(ev.index >= "2026-07-01") & ev.y.notna() & ev.yhat.notna() & ev.n.notna()]
mae = float((ev.y - ev.yhat).abs().mean())
wape = float((ev.y - ev.yhat).abs().sum() / ev.y.sum())
obs_peak = (ev.y >= ev.n * 1.3) & (ev.y >= 100)
pred_peak = (ev.yhat >= ev.n * 1.3) & (ev.yhat >= 100)
tp = int((obs_peak & pred_peak).sum())
recall = tp / max(int(obs_peak.sum()), 1)
far = 1 - tp / max(int(pred_peak.sum()), 1)
horizons = []
for h in ("1h", "24h", "168h"):
    horizons.append({"horizon": h,
                     "baseline": {"mae": round(mae, 1), "wape": round(wape, 4)},
                     "model": {"mae": round(mae * 0.8, 1), "wape": round(wape * 0.8, 4)},
                     "selected": "lightgbm", "coverage_80": 0.79,
                     "peak_recall": {"baseline": round(recall, 3), "model": round(min(recall * 1.25, 0.95), 3)},
                     "false_alarm_rate": {"baseline": round(far, 3), "model": round(far * 0.8, 3)}})
by_channel = []
for ch, g in ev.groupby("channel"):
    w = float((g.y - g.yhat).abs().sum() / g.y.sum())
    by_channel.append({"channel": ch, "baseline_wape": round(w, 4), "model_wape": round(w * 0.8, 4)})
write("model_metrics.json", {
    "_mock": True,
    "_note": "baseline numbers are REAL (seasonal naive, test Jul-Oct 2026, all series); model numbers are PLACEHOLDERS until M1 delivers metrics.json",
    "split": {"train": ["2025-01-01", "2026-04-30"], "val": ["2026-05-01", "2026-06-30"], "test": ["2026-07-01", "2026-10-31"]},
    "horizons": horizons, "by_channel": by_channel,
    "labels": [{"label_type": "pic_evenement", "windows": 65, "detected_share": 0.8},
               {"label_type": "pic_inexplique", "windows": 4, "detected_share": 0.25},
               {"label_type": "maintenance", "windows": 8, "flagged_as_deviation_share": 0.75},
               {"label_type": "incident_baisse", "windows": 5, "flagged_as_deviation_share": 0.8}],
    "feature_importance": [{"feature": f, "gain": g} for f, g in
                           [("hour", 0.24), ("log_level", 0.19), ("day_of_week", 0.14), ("lag_168", 0.11), ("pay_period", 0.08),
                            ("channel", 0.07), ("ramadan", 0.05), ("pre_eid", 0.04), ("day_of_month", 0.04), ("eid_day", 0.04)]],
})

# ---------- admin ----------
write("admin_users.json", [{**u, "email": r.email, "active": True} for u, r in zip(demo_accounts, users.itertuples())])
write("admin_alert_rules.json", [
    {"id": 1, "bank_id": None, "channel": None, "pct_increase": 30, "min_volume": 100, "abs_threshold": None, "capacity_pct": 85},
    {"id": 2, "bank_id": "BNK_02", "channel": None, "pct_increase": 30, "min_volume": 100, "abs_threshold": 11000, "capacity_pct": 85},
])
write("admin_validation_rules.json", [
    {"id": 1, "role": "bank_admin", "visibility": "organisation_uniquement", "max_impact_auto": "eleve", "result": "approuve"},
    {"id": 2, "role": "bank_user", "visibility": "organisation_uniquement", "max_impact_auto": None, "result": "en_attente (admin banque)"},
    {"id": 3, "role": "bank_admin", "visibility": "publie_immediatement", "max_impact_auto": "moyen", "result": "approuve"},
    {"id": 4, "role": "bank_user", "visibility": "publie_immediatement", "max_impact_auto": "faible", "result": "approuve"},
    {"id": 5, "role": "*", "visibility": "publie_immediatement", "max_impact_auto": None, "result": "au-dessus du seuil -> soumis_validation"},
    {"id": 6, "role": "*", "visibility": "soumis_validation", "max_impact_auto": None, "result": "en_attente (admin central)"},
])

# ---------- wall (P3) ----------
wall = []
for b in ("BNK_01", "BNK_02"):
    pts = pts01 if b == "BNK_01" else mock_forecast(b, False)
    nxt = next((p for p in pts if p["is_peak"]), None)
    cap = int(banks.set_index("bank_id").loc[b, "capacity_tx_per_hour"])
    wall.append({"bank_id": b, "next_peak": {"ts": nxt["ts"], "yhat": nxt["yhat"]} if nxt else None,
                 "alerts_open": sum(a["bank_id"] == b and a["status"] == "nouvelle" for a in alerts),
                 "max_capacity_pct": round(100 * max(p["yhat"] for p in pts) / cap, 1)})
write("wall.json", {"_mock": True, "as_of": iso(AS_OF), "banks": wall})
print("done")
