import pandas as pd

from ml.config import DECLARED_PHASE_HOURS
from ml.uplift import declared_factors


def test_declared_factor_uses_approval_scope_and_impact_fallback():
    as_of = pd.Timestamp("2026-08-01T09:00:00+01:00")
    target = as_of + pd.Timedelta(hours=2)
    points = pd.DataFrame({"ts": [target] * 3, "bank_id": ["BNK_01", "BNK_02", "BNK_01"],
                           "channel": ["TPE", "TPE", "MOBILE"]})
    rule = {"factor": 1.5, "q25": 1.2, "q75": 1.8, "n_events": 3}
    table = {"trained_through": (as_of - pd.Timedelta(days=1)).isoformat(),
             "by_type": {}, "by_impact": {"moyen": rule}}
    event = {"event_id": "DEC_TEST", "source": "declared", "bank_id": "BNK_01",
             "category": "new_type", "channels": "TPE", "impact": "moyen", "status": "approuve",
             "start": target, "end": target, "created_at": as_of - pd.Timedelta(days=1),
             "updated_at": as_of, "validated_at": as_of}
    result = declared_factors(points, pd.DataFrame([event]), as_of, table)
    assert result.factor.tolist() == [1.5, 1, 1]
    assert result.loc[0, ["q25", "q75", "event_id"]].tolist() == [1.2, 1.8, "DEC_TEST"]
    later = {**event, "validated_at": as_of + pd.Timedelta(hours=1)}
    assert declared_factors(points, pd.DataFrame([later]), as_of, table).factor.eq(1).all()
    pending = {**event, "status": "en_attente", "validated_at": None}
    assert declared_factors(points, pd.DataFrame([pending]), as_of, table).factor.eq(1).all()
    assert declared_factors(points, pd.DataFrame([pending]), as_of, table, scenario=True).factor.iloc[0] == 1.5
    assert declared_factors(points, pd.DataFrame([event]), as_of - pd.Timedelta(days=2), table).factor.eq(1).all()


def test_declared_phase_factors_follow_bounds_scope_and_approval():
    as_of = pd.Timestamp("2026-10-31T23:00:00+01:00")
    width = DECLARED_PHASE_HOURS

    def at(lead):
        return as_of + pd.Timedelta(hours=lead)

    start, end = width + 2, width + 4
    points = pd.DataFrame([
        ("BNK_01", "TPE", at(lead).isoformat())
        for lead in (start - width - 1, start - width, start - 1, start, start + 1, end, end + 1, end + width, end + width + 1)
    ] + [
        ("BNK_02", "TPE", at(start - 1).isoformat()),
        ("BNK_01", "MOBILE", at(end + 1).isoformat()),
    ], columns=["bank_id", "channel", "ts"])
    event = {
        "event_id": "DEC_PHASE", "source": "declared", "bank_id": "BNK_01", "category": "campaign",
        "channels": "TPE", "status": "approuve", "impact": "moyen", "start": at(start), "end": at(end),
        "created_at": at(-1), "updated_at": as_of, "validated_at": as_of,
    }

    def estimate(factor):
        return {"factor": factor, "q25": factor, "q75": factor, "n_events": 4}

    table = {
        "trained_through": as_of.isoformat(), "by_type": {"campaign": estimate(1.5)}, "by_impact": {},
        "by_phase": {"campaign": {"before": estimate(1.2), "after": estimate(.8)}},
    }
    expected = [1, 1.2, 1.2, 1.5, 1.5, 1.5, .8, .8, 1, 1, 1]
    assert declared_factors(points, pd.DataFrame([event]), as_of, table).factor.tolist() == expected
    pending = pd.DataFrame([{**event, "status": "en_attente", "validated_at": None}])
    assert declared_factors(points, pending, as_of, table).factor.eq(1).all()
    assert declared_factors(points, pending, as_of, table, scenario=True).factor.tolist() == expected
