"""HARD CONSTRAINT (CLAUDE.md §7.1): never "surcharge", "saturation", "overload", "crash" or anything claiming an
infrastructure will fail. Title is always "Pic de volume attendu". Capacity only as an explicit ratio.
Needs no database.
"""
import ast
import re
from pathlib import Path

from backend.app.models import AlertRule, Bank, Event
from backend.app.services import alerts

ROOT = Path(__file__).resolve().parents[2]
FORBIDDEN = re.compile(r"surcharg|saturat|overload|crash|panne|défaillan|defaillan|effondr|collapse", re.I)


def _all_kinds_of_alerts() -> list[dict]:
    """Every alert shape: each channel, bank total, capacity ratio, linked events, 1h/24h/168h."""
    bank = Bank(bank_id="BNK_01", capacity_tx_per_hour=12000)
    rules = [AlertRule(bank_id=None, channel=None, pct_increase=30.0, min_volume=100.0, abs_threshold=None,
                       capacity_pct=85.0)]
    event = Event(event_id="DEC_0099", title="Billetterie test", status="approuve", channels="ECOMMERCE,GAB",
                  start="2026-11-01T00:00:00+01:00", end="2026-11-08T00:00:00+01:00")
    points = []
    for ch in ["TPE", "GAB", "ECOMMERCE", "MOBILE", "GUICHET"]:
        for lead in range(1, 169):
            spike = lead in (1, 20, 21, 100)
            points.append({"channel": ch, "lead": lead, "ts": f"2026-11-01T{lead % 24:02d}:00:00+01:00",
                           "yhat": 2500.0 if spike else 1000.0, "normal": 1000.0})
    return alerts.build_alerts(points, bank, rules, [event])


def test_generated_alerts_wording():
    made = _all_kinds_of_alerts()
    assert {a["channel"] for a in made} == {"TPE", "GAB", "ECOMMERCE", "MOBILE", "GUICHET", None}
    assert {a["horizon"] for a in made} == {"1h", "24h", "168h"}
    assert any(a["capacity_pct"] is not None for a in made)
    for a in made:
        assert a["title"] == "Pic de volume attendu"
        for text in (a["title"], a["reason"], a["suggested_action"]):
            assert not FORBIDDEN.search(text), text
        assert a["suggested_action"].startswith(("Vérifier", "Prévenir", "Prévoir"))  # a suggestion, not an act
        if a["capacity_pct"] is not None:
            assert "de la capacité nominale" in a["reason"]  # explicit ratio only


def test_no_forbidden_words_in_alert_code_strings():
    """String literals of the alert engine (comments/docstrings excluded)."""
    tree = ast.parse((ROOT / "backend/app/services/alerts.py").read_text(encoding="utf-8"))
    docstrings = {id(n.body[0].value) for n in ast.walk(tree)
                  if isinstance(n, (ast.Module, ast.FunctionDef)) and n.body
                  and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant)}
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstrings:
            assert not FORBIDDEN.search(node.value), node.value


def test_no_forbidden_words_in_ui_labels():
    fr = ROOT / "frontend/src/i18n/fr.js"
    if not fr.exists():
        return
    for line in fr.read_text(encoding="utf-8").splitlines():
        if not line.strip().startswith("//"):
            assert not FORBIDDEN.search(line), line
