"""Who decides the status of a declared event, who may edit it, who may validate it (CLAUDE.md §7.6, ARCHITECTURE.md §5.3).

Rules come from the `validation_rules` table (editable by the central admin), one row per (role, visibility):
- impact <= max_impact_auto  -> `approuve` at once
- otherwise                  -> `en_attente`, validated by `validator_role`
- `publie_immediatement` above the allowed impact is FORCED to `soumis_validation` (-> en_attente, central admin)
So a high-impact declared event never reaches the shared calendar without a human check.
"""
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.codes import IMPACT_ORDER
from backend.app.models import Event, User, ValidationRule

CENTRAL, BANK_ADMIN, BANK_USER = "central_admin", "bank_admin", "bank_user"
IMPACT_FR = {"faible": "faible", "moyen": "moyen", "eleve": "élevé"}


@dataclass
class Decision:
    status: str  # approuve | en_attente
    visibility: str  # may differ from the requested one (forced to soumis_validation)
    validator_role: str | None  # who must validate when en_attente
    rule_applied: str  # French sentence shown to the user after submitting


def _rule(db: Session, role: str, visibility: str) -> ValidationRule | None:
    return db.scalar(select(ValidationRule).where(ValidationRule.role == role, ValidationRule.visibility == visibility))


def _auto(rule: ValidationRule | None, impact: str) -> bool:
    return bool(rule and rule.max_impact_auto and IMPACT_ORDER[impact] <= IMPACT_ORDER[rule.max_impact_auto])


def decide(db: Session, role: str, visibility: str, impact: str) -> Decision:
    """Status of a NEW declared event, from the rules table. Never trusts a status sent by the client."""
    imp = IMPACT_FR[impact]

    if visibility == "publie_immediatement":
        if _auto(_rule(db, role, visibility), impact):
            return Decision("approuve", visibility, None, f"Impact {imp} : publié immédiatement")
        return Decision(
            "en_attente", "soumis_validation", CENTRAL,
            f"Impact {imp} : publication immédiate non autorisée, "
            "l'événement est soumis à la validation de l'administration centrale",
        )

    if visibility == "organisation_uniquement":
        rule = _rule(db, role, visibility)
        if _auto(rule, impact):
            return Decision("approuve", visibility, None,
                            "Diffusion interne à la banque : approuvé par l'administrateur de la banque")
        return Decision("en_attente", visibility, rule.validator_role if rule else BANK_ADMIN,
                        "Diffusion interne à la banque : en attente de validation par l'administrateur de la banque")

    # soumis_validation (or anything without a rule): always a human check by the central admin
    rule = _rule(db, role, "soumis_validation")
    return Decision("en_attente", "soumis_validation", rule.validator_role if rule else CENTRAL,
                    f"Impact {imp} : soumis à la validation de l'administration centrale")


def can_edit(user: User, event: Event) -> bool:
    """Central admin: any event. Bank admin: own bank's pending declared events.
    Bank user: own pending declared events. (Caller must already have checked can_see_event.)"""
    if user.role == CENTRAL:
        return True
    if event.source != "declared" or event.bank_id != user.bank_id or event.status != "en_attente":
        return False
    return user.role == BANK_ADMIN or event.created_by == user.user_id


def can_validate(user: User, event: Event) -> bool:
    """Pending declared events only. `organisation_uniquement` -> own bank admin (or central admin);
    everything else -> central admin only."""
    if event.source != "declared" or event.status != "en_attente":
        return False
    if user.role == CENTRAL:
        return True
    return (event.visibility == "organisation_uniquement" and user.role == BANK_ADMIN
            and user.bank_id == event.bank_id)
