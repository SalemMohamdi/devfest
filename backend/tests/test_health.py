from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.timeutil import parse_iso, to_iso

client = TestClient(app)


def test_health_ok():
    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["database"] == "ok"
    assert body["as_of"].endswith("+01:00")


def test_timeutil_fixed_offset():
    # UTC input is converted to Algiers (+01:00), naive input is taken as Algiers time
    assert to_iso("2026-11-05T09:00:00+00:00") == "2026-11-05T10:00:00+01:00"
    assert to_iso("2026-11-05T10:00:00") == "2026-11-05T10:00:00+01:00"
    # no daylight saving: summer and winter have the same offset
    assert parse_iso("2026-07-01T12:00:00").utcoffset() == parse_iso("2026-01-01T12:00:00").utcoffset()
