"""Calendar and declarations reconstructed at the time information was available."""
import pandas as pd
import pytest

from ml.config import RAW
from ml.events import EventHistory, build_event_matrix, declared_event_mask, map_effect_group, normalize_events

ORIGIN = pd.Timestamp("2026-05-01T06:00:00+01:00")


def at(hours):
    return ORIGIN + pd.Timedelta(hours=hours)


def event(event_id="CAL_TEST", **changes):
    return {
        "event_id": event_id, "source": "calendar", "bank_id": None, "title": "Paie mensuelle",
        "category": "salaires_pensions_prestations", "start": at(24), "end": at(26),
        "scope": "national", "channels": "TPE", "confidence": 1, "impact": "moyen",
        "status": "confirme", "visibility": "public", "created_at": at(-24), **changes,
    }


def revision(event_id, step, hours, action, field, old, new, source="calendar"):
    return {"audit_id": f"AUD_{step:05d}", "entity_type": f"{source}_event", "entity_id": event_id,
            "action": action, "action_timestamp": at(hours), "field_changed": field, "old_value": old,
            "new_value": new, "actor_user_id": "USR_ADM_00"}


def targets(*points):
    return pd.DataFrame(points, columns=["bank_id", "channel", "ts"])


def banks():
    return pd.DataFrame([{"bank_id": "BNK_01", "weight_Centre": .4}, {"bank_id": "BNK_02", "weight_Centre": .6}])


def test_calendar_scope_status_overlap_channel_and_interval_boundaries():
    all_banks = event()
    estimate = event("CAL_REG", scope="Centre (Alger)", status="estimé", confidence=.5, impact="élevé")
    proposal = event("CAL_PROPOSE", status="proposé", confidence=.7)
    unsupported = event("CAL_LITTORAL", scope="Littoral (Alger, Oran)")
    future = event("CAL_FUTURE", created_at=at(1))
    events = pd.DataFrame([all_banks, estimate, proposal, unsupported, future])
    grid = targets(("BNK_01", "TPE", at(0)), ("BNK_01", "TPE", at(24)), ("BNK_02", "TPE", at(24)),
                   ("BNK_01", "GAB", at(24)), ("BNK_01", "TPE", at(26)), ("BNK_01", "TPE", at(27)))
    official = build_event_matrix(events, banks(), grid, at(0))
    assert official.event_pay_period.tolist() == pytest.approx([0, 1.2, 1.3, 0, 1.2, 0])
    assert official.event_count.tolist() == [0, 2, 2, 0, 2, 0]
    assert official.event_uncertainty.iloc[1] == pytest.approx(.5)
    assert official.event_max_impact.iloc[1] == 3
    assert official.event_before_24h.iloc[0] == 1
    assert official.event_hours_before_next.iloc[0] == 24
    assert official.event_hours_until_end.iloc[4] == 0
    assert official.event_hours_since_end.iloc[5] == 1
    alternative = build_event_matrix(events, banks(), grid, at(0), scenario=True)
    assert alternative.event_pay_period.iloc[1] == pytest.approx(1.9)
    assert official.event_pay_period.iloc[1] == pytest.approx(1.2)


@pytest.mark.parametrize(("category", "title", "group"), [
    ("fête religieuse", "Pré-Aïd Fitr", "pre_eid"),
    ("fete_religieuse", "Aïd El-Fitr", "eid_day"),
    ("fete_religieuse", "Mawlid", "religious_minor"),
    ("salaires/pensions/prestations", "Versement des pensions", "pensions"),
    ("salaires_pensions_prestations", "Paie exceptionnelle", "pay_period"),
])
def test_title_sensitive_effect_groups(category, title, group):
    assert map_effect_group(category, title) == group


def test_workspace_category_requires_a_configured_effect_group():
    assert map_effect_group("catégorie de test", effect_group="sport") == "sport"
    assert map_effect_group("catégorie de test") is None


def test_declaration_replay_uses_the_known_date_impact_and_status():
    latest = event("DEC_TEST", source="declared", bank_id="BNK_01", category="billetterie en ligne",
                   status="approuve", start=at(31), end=at(40), impact="eleve", validated_at=at(4),
                   visibility="organisation_uniquement")
    audit = pd.DataFrame([
        revision("DEC_TEST", 1, -24, "CREATE", "validation_status", None, "créé", "declared"),
        revision("DEC_TEST", 2, 1, "UPDATE_DATES", "start_datetime", at(30), at(31), "declared"),
        revision("DEC_TEST", 3, 2, "UPDATE_IMPACT", "declared_impact", "faible", "élevé", "declared"),
        revision("DEC_TEST", 4, 3, "APPROVE", "validation_status", "créé", "approuvé", "declared"),
    ]).iloc[::-1]
    history = EventHistory(pd.DataFrame([latest]), audit)
    assert history.snapshot(at(-25)).empty
    before = history.snapshot(at(0)).iloc[0]
    assert before.status == "cree" and before.start == at(30) and before.impact == "faible"
    assert history.snapshot(at(2)).iloc[0].impact == "eleve"
    assert history.snapshot(at(3)).iloc[0].status == "cree"
    valid = history.snapshot(at(4)).iloc[0]
    assert valid.status == "approuve" and valid.validated_at == at(4)
    assert valid.validated_by == "USR_ADM_00"
    grid = targets(("BNK_01", "TPE", at(30)), ("BNK_01", "TPE", at(31)),
                   ("BNK_02", "TPE", at(31)), ("BNK_01", "MOBILE", at(31)))
    assert declared_event_mask(history, grid, at(0)).tolist() == [False] * 4
    assert declared_event_mask(history, grid, at(4)).tolist() == [False, True, False, False]
    assert build_event_matrix(history, banks(), grid, at(4)).event_count.eq(0).all()


def test_pending_declaration_is_scenario_only_and_rejected_is_never_active():
    pending = event("DEC_PENDING", source="declared", bank_id="BNK_01", status="en_attente",
                    visibility="soumis_validation", channels="TPE")
    rejected = event("DEC_REJ", source="declared", bank_id="BNK_02", status="rejete",
                     visibility="soumis_validation", channels="TPE", validated_at=at(-1))
    grid = targets(("BNK_01", "TPE", at(24)), ("BNK_02", "TPE", at(24)))
    events = pd.DataFrame([pending, rejected])
    assert not declared_event_mask(events, grid, at(0)).any()
    assert declared_event_mask(events, grid, at(0), scenario=True).tolist() == [True, False]


def test_lunar_confirmation_is_point_in_time_and_does_not_borrow_future_confidence():
    final = event("CAL_LUNAR", title="Ramadan", category="Ramadan", status="confirme", confidence=.9)
    frames = pd.DataFrame([final])
    audit = pd.DataFrame([
        revision("CAL_LUNAR", 1, -24, "CREATE", "validation_status", None, "estimé"),
        revision("CAL_LUNAR", 2, 1, "CONFIRM_LUNAR", "validation_status", "estimé", "confirmé"),
    ])
    catalog = EventHistory(frames, audit)
    early = catalog.snapshot(at(0)).iloc[0]
    assert early.status == "estime" and pd.isna(early.confidence)
    assert catalog.snapshot(at(1)).iloc[0].status == "confirme"
    grid = targets(("BNK_01", "TPE", at(24)), ("BNK_02", "TPE", at(24)))
    origins = pd.Series([at(0), at(1)], index=grid.index)
    exposed = build_event_matrix(catalog, banks(), grid, origins)
    assert exposed.event_ramadan.tolist() == [0, 1]
    assert catalog.issues[0]["reason"] == "historical_estimate_confidence_unrecorded"


def test_a_future_audit_change_cannot_change_a_past_feature():
    first = event()
    base_audit = pd.DataFrame([revision("CAL_TEST", 1, -24, "CREATE", "status", None, "confirme")])
    future_audit = pd.concat([base_audit, pd.DataFrame([
        revision("CAL_TEST", 2, 3, "UPDATE_DATES", "start", at(24), at(25)),
        revision("CAL_TEST", 3, 3, "UPDATE_IMPACT", "impact", "moyen", "eleve"),
    ])], ignore_index=True)
    later = {**first, "start": at(25), "impact": "eleve", "updated_at": at(3)}
    grid = targets(("BNK_01", "TPE", at(24)), ("BNK_01", "TPE", at(25)))
    old = build_event_matrix(pd.DataFrame([first]), banks(), grid, at(0), audit=base_audit)
    reconstructed = build_event_matrix(pd.DataFrame([later]), banks(), grid, at(0), audit=future_audit)
    pd.testing.assert_frame_equal(old, reconstructed)
    corrected = build_event_matrix(pd.DataFrame([later]), banks(), grid, at(3), audit=future_audit)
    assert corrected.event_pay_period.tolist() == [0, 1]
    assert corrected.event_max_impact.tolist() == [0, 3]


def test_unaudited_future_sql_snapshot_is_withheld_in_replay():
    latest = event(updated_at=at(2))
    catalog = EventHistory(pd.DataFrame([latest]))
    assert catalog.snapshot(at(0)).empty
    assert len(catalog.snapshot(at(2))) == 1


def test_inconsistent_future_value_does_not_retroactively_erase_known_status():
    audit = pd.DataFrame([
        revision("CAL_TEST", 1, -24, "CREATE", "status", None, "confirme"),
        revision("CAL_TEST", 2, 3, "UPDATE", "status", "confirme", "propose"),
    ])
    catalog = EventHistory(pd.DataFrame([event()]), audit)
    assert catalog.snapshot(at(0)).iloc[0].status == "confirme"
    assert pd.isna(catalog.snapshot(at(3)).iloc[0].status)
    assert catalog.issues[0]["reason"] == "final_value_conflicts_with_audit"


def test_student_pack_reconstructs_expected_event_counts_and_dates():
    def read(name):
        return pd.read_csv(RAW / f"{name}.csv")

    events = normalize_events(read("calendar_events"), read("declared_events"))
    catalog = EventHistory(events, read("event_audit_log"))
    demo = catalog.snapshot(pd.Timestamp("2026-10-31T23:00:00+01:00"))
    early = catalog.snapshot(pd.Timestamp("2025-02-01T10:20:00+01:00")).set_index("event_id")
    assert len(events) == 156 and len(demo) == 151
    assert len(catalog.versions) == 249
    assert len(catalog.issues) == 16
    assert "DEC_0026" not in demo.event_id.values
    assert early.at["DEC_0001", "start"] == pd.Timestamp("2025-02-10T06:00:00+01:00")
    assert early.at["DEC_0001", "impact"] == "moyen"
