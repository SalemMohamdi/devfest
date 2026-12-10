import pandas as pd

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
