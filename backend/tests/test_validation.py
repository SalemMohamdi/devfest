"""The validation rules table (ARCHITECTURE.md §5.3), tested directly on services/validation.decide."""
import pytest
from sqlalchemy import inspect

from backend.app.db import SessionLocal, engine
from backend.app.services.validation import decide

if "validation_rules" not in inspect(engine).get_table_names():
    pytest.skip("database not seeded", allow_module_level=True)


@pytest.mark.parametrize("role,visibility,impact,status,final_visibility,validator", [
    # publie_immediatement: bank user up to faible, bank admin up to moyen, otherwise forced to validation
    ("bank_user", "publie_immediatement", "faible", "approuve", "publie_immediatement", None),
    ("bank_user", "publie_immediatement", "moyen", "en_attente", "soumis_validation", "central_admin"),
    ("bank_user", "publie_immediatement", "eleve", "en_attente", "soumis_validation", "central_admin"),
    ("bank_admin", "publie_immediatement", "moyen", "approuve", "publie_immediatement", None),
    ("bank_admin", "publie_immediatement", "eleve", "en_attente", "soumis_validation", "central_admin"),
    # soumis_validation: always a central admin check
    ("bank_user", "soumis_validation", "faible", "en_attente", "soumis_validation", "central_admin"),
    ("bank_admin", "soumis_validation", "eleve", "en_attente", "soumis_validation", "central_admin"),
    # organisation_uniquement: bank admin approves at once, bank user waits for own bank admin
    ("bank_admin", "organisation_uniquement", "eleve", "approuve", "organisation_uniquement", None),
    ("bank_user", "organisation_uniquement", "faible", "en_attente", "organisation_uniquement", "bank_admin"),
])
def test_rules_table(role, visibility, impact, status, final_visibility, validator):
    with SessionLocal() as db:
        d = decide(db, role, visibility, impact)
    assert (d.status, d.visibility, d.validator_role) == (status, final_visibility, validator)
    assert d.rule_applied  # always explained to the user
