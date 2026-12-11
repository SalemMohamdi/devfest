"""Checks on the seeded database (run `python -m backend.scripts.seed` first; skipped if the DB is empty)."""
import pytest
from sqlalchemy import func, inspect, select

from backend.app.db import SessionLocal, engine
from backend.app.models import AuditLog, Bank, Event, TransactionHourly, User
from backend.app.security import verify_password
from backend.app.config import settings

if "transactions_hourly" not in inspect(engine).get_table_names():
    pytest.skip("database not seeded", allow_module_level=True)


@pytest.fixture(scope="module")
def db():
    with SessionLocal() as s:
        yield s


def count(db, model, *where):
    return db.scalar(select(func.count()).select_from(model).where(*where))


def test_counts(db):
    assert count(db, Bank) == 5
    assert count(db, User) == 16
    assert count(db, TransactionHourly) == 392_352  # 392,548 - 196 duplicates
    # seeded events only: other tests create CAL_0107+ / DEC_0051+
    assert count(db, Event, Event.event_id.between("CAL_0001", "CAL_0106")) == 106
    assert count(db, Event, Event.event_id.between("DEC_0001", "DEC_0050")) == 50
    # seeded rows only: other tests append rows (forecast runs...) after AUD_00249
    assert count(db, AuditLog, AuditLog.audit_id <= "AUD_00249") == 249
    assert db.get(AuditLog, "AUD_00249") is not None


def test_feed_gaps_are_null_not_zero(db):
    assert count(db, TransactionHourly, TransactionHourly.tx_count.is_(None)) == 1353


def test_codes_are_ascii(db):
    for col in (Event.status, Event.visibility, Event.impact, User.role):
        values = db.scalars(select(col).distinct()).all()
        assert all(v.isascii() for v in values), values
    assert set(db.scalars(select(User.role).distinct())) == {"central_admin", "bank_admin", "bank_user"}


def test_no_volume_before_channel_launch(db):
    for bank_id, channel in [("BNK_02", "MOBILE"), ("BNK_05", "ECOMMERCE")]:
        bank = db.get(Bank, bank_id)
        first = db.scalar(select(func.min(TransactionHourly.ts)).where(
            TransactionHourly.bank_id == bank_id, TransactionHourly.channel == channel))
        assert first >= bank.launch(channel)


def test_timestamps_fixed_offset(db):
    sample = db.scalars(select(TransactionHourly.ts).limit(1000)).all() + db.scalars(select(Event.start)).all()
    assert all(ts.endswith("+01:00") and len(ts) == 25 for ts in sample)


def test_demo_password_works(db):
    user = db.get(User, "USR_B01_U01")
    assert verify_password(settings.demo_password, user.password_hash)
    assert not verify_password("wrong", user.password_hash)
