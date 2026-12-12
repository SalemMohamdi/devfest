"""French labels and Algiers time for assistant replies."""

from datetime import datetime, timedelta, timezone

ALGIERS = timezone(timedelta(hours=1))
CHANNEL_NAMES = {
    "ALL": "tous canaux",
    "TPE": "TPE",
    "GAB": "GAB",
    "ECOMMERCE": "E-commerce",
    "MOBILE": "Paiement mobile",
    "GUICHET": "Guichet",
}


def algiers_time(value: str) -> datetime:
    timestamp = datetime.fromisoformat(value)
    if timestamp.utcoffset() is None:
        raise ValueError("Timestamps require an explicit offset")
    return timestamp.astimezone(ALGIERS)


def time_label(timestamp: datetime) -> str:
    return timestamp.strftime("%d/%m/%Y à %H:%M")


def period_label(start: datetime, end: datetime) -> str:
    if start == end:
        return f"le {time_label(start)}"
    return f"du {time_label(start)} au {time_label(end)}"


def number_label(value: float) -> str:
    return f"{value:,.1f}".removesuffix(".0").replace(",", "\u202f").replace(".", ",")


def signed_label(value: float) -> str:
    return f"{'+' if value > 0 else ''}{number_label(value)}"


def scope_label(bank_id: str, channel: str | None = None) -> str:
    bank = "toutes les banques" if bank_id == "ALL" else bank_id
    return bank if channel is None else f"{bank} · {CHANNEL_NAMES.get(channel, channel)}"
