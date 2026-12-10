"""ONE place that turns French CSV values into the ASCII codes stored in the DB and used by the API (CLAUDE.md §6).
Used by backend/scripts/seed.py and scripts/make_mocks.py. The UI turns codes back into French in frontend/src/i18n/fr.js.
"""
import re
import unicodedata

ROLES = {"administrateur_central": "central_admin", "administrateur_banque": "bank_admin", "utilisateur_banque": "bank_user"}
STATUSES = {"confirmé": "confirme", "estimé": "estime", "proposé": "propose",
            "approuvé": "approuve", "rejeté": "rejete", "en_attente": "en_attente", "créé": "cree"}
VISIBILITY = {"publié_immédiatement": "publie_immediatement", "soumis_validation": "soumis_validation",
              "organisation_uniquement": "organisation_uniquement"}
IMPACTS = {"faible": "faible", "moyen": "moyen", "élevé": "eleve"}
LABEL_TYPES = {"pic_événement": "pic_evenement", "pic_inexpliqué": "pic_inexplique",
               "incident_baisse": "incident_baisse", "maintenance": "maintenance"}

ALL = {**ROLES, **STATUSES, **VISIBILITY, **IMPACTS, **LABEL_TYPES}

CHANNELS = ["TPE", "GAB", "ECOMMERCE", "MOBILE", "GUICHET"]
IMPACT_ORDER = {"faible": 1, "moyen": 2, "eleve": 3}

# Calendar category -> effect group used by the ML model (ARCHITECTURE.md §3.6).
# "by_title" = the group depends on the title (pre_eid / eid_day / religious_minor, pay_period / pensions): see ml/events.py
CALENDAR_EFFECT_GROUP = {
    "Ramadan": "ramadan",
    "fête religieuse": "by_title",
    "jour férié national": "public_holiday",
    "rentrée scolaire": "school_start",
    "salaires/pensions/prestations": "by_title",
    "sport": "sport",
    "soldes et campagnes commerciales": "commercial_sale",
    "activité touristique": "tourism",
    "échéance administrative ou financière": "admin_deadline",
}


def code(value):
    """French CSV value -> ASCII code. Unknown values and non-strings are returned unchanged."""
    return ALL.get(value, value) if isinstance(value, str) else value


def slug(text: str) -> str:
    """'jour férié national' -> 'jour_ferie_national' (category codes)."""
    t = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "_", t.lower()).strip("_")
