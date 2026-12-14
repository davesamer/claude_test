"""Eckdaten-Formular -> Faktenprofil.

Story 2: Der Gastgeber traegt acht Felder ein, daraus entsteht ein
vollwertiges Faktenprofil, mit dem Rechner, Suite und Bewertung arbeiten.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from ..models import Property

BOARD_CHOICES = {
    "halfboard": "Halbpension (Frühstück und Abendessen)",
    "breakfast": "Frühstück",
    "fullboard": "Vollpension",
    "room_only": "ohne Verpflegung",
}

# Felder des Kurzformulars: key -> (Label, Typ, Pflicht, Hilfetext)
FIELDS: list[dict[str, Any]] = [
    {"key": "name", "label": "Name des Betriebs", "type": "text", "required": True},
    {"key": "region", "label": "Ort oder Region", "type": "text", "required": True},
    {"key": "board", "label": "Im Zimmerpreis enthaltene Verpflegung",
     "type": "choice", "choices": BOARD_CHOICES, "required": True},
    {"key": "price_pp", "label": "Preis pro Person und Nacht in der Hauptsaison",
     "type": "number", "unit": "€", "required": True,
     "help": "Doppelzimmer, mit der oben gewählten Verpflegung"},
    {"key": "children_free_until", "label": "Kinder gratis bis einschließlich",
     "type": "number", "unit": "Jahre", "required": False},
    {"key": "children_discount_pct", "label": "Ermäßigung für ältere Kinder",
     "type": "number", "unit": "%", "required": False,
     "help": "gilt bis einschließlich 14 Jahre, im Zimmer der Eltern"},
    {"key": "city_tax", "label": "Ortstaxe pro Person und Nacht",
     "type": "number", "unit": "€", "required": False},
    {"key": "city_tax_exempt_below", "label": "Ortstaxe-Befreiung unter",
     "type": "number", "unit": "Jahre", "required": False},
    {"key": "cancellation_free_days", "label": "Kostenlose Stornierung bis",
     "type": "number", "unit": "Tage vor Anreise", "required": True},
    {"key": "pets_allowed", "label": "Hunde erlaubt", "type": "bool", "required": True},
    {"key": "pet_fee", "label": "Gebühr pro Hund und Nacht",
     "type": "number", "unit": "€", "required": False},
    {"key": "online_bookable", "label": "Direkt online buchbar",
     "type": "bool", "required": True},
]

HIGH_SEASON = ("2027-02-06", "2027-03-28")
LOW_SEASON = ("2027-06-01", "2027-09-30")


class QuickFactsError(ValueError):
    pass


def _num(data: dict, key: str, default: float | None = None) -> float | None:
    raw = data.get(key)
    if raw in (None, "", "-"):
        return default
    try:
        return float(str(raw).replace(",", "."))
    except ValueError:
        raise QuickFactsError(f"{key}: keine Zahl ({raw!r})") from None


def build_property(data: dict[str, Any], pid: str = "eigener-betrieb") -> Property:
    """Baut aus dem Kurzformular ein Faktenprofil."""
    name = (data.get("name") or "").strip()
    if not name:
        raise QuickFactsError("Name des Betriebs fehlt")
    board = data.get("board") or "breakfast"
    if board not in BOARD_CHOICES:
        raise QuickFactsError(f"unbekannte Verpflegung: {board}")

    price = _num(data, "price_pp")
    if price is None or price <= 0:
        raise QuickFactsError("Preis pro Person und Nacht fehlt")

    free_until = int(_num(data, "children_free_until", -1) or -1)
    disc = _num(data, "children_discount_pct", 0.0) or 0.0
    tax = _num(data, "city_tax", 0.0) or 0.0
    tax_exempt = int(_num(data, "city_tax_exempt_below", 0) or 0)
    free_days = int(_num(data, "cancellation_free_days", 0) or 0)
    pets_allowed = bool(data.get("pets_allowed"))
    pet_fee = _num(data, "pet_fee", 0.0) or 0.0
    online = bool(data.get("online_bookable"))

    bands: list[dict[str, Any]] = []
    if free_until >= 0:
        bands.append({"age_from": 0, "age_to": free_until, "discount_pct": 100,
                      "label": f"bis {free_until} Jahre gratis"})
    if disc > 0:
        bands.append({"age_from": max(0, free_until + 1), "age_to": 14,
                      "discount_pct": disc,
                      "label": f"{max(0, free_until + 1)}–14 Jahre "
                               f"{disc:.0f} % Ermäßigung"})
    bands.append({"age_from": 15 if bands else 0, "age_to": 99, "discount_pct": 0,
                  "label": "ab 15 Jahren Erwachsenenpreis"})

    low = round(price * 0.75, 2)
    rooms = [{"code": "dz", "name": "Doppelzimmer", "max_occupancy": 2, "size_sqm": 0},
             {"code": "fam", "name": "Familienzimmer", "max_occupancy": 4, "size_sqm": 0}]
    rates = []
    for code, factor in (("dz", 1.0), ("fam", 1.1)):
        rates.append({"season": "Hauptsaison", "from": HIGH_SEASON[0], "to": HIGH_SEASON[1],
                      "room": code, "price_pp_per_night_eur": round(price * factor, 2),
                      "board": board, "min_nights": 1})
        rates.append({"season": "Nebensaison", "from": LOW_SEASON[0], "to": LOW_SEASON[1],
                      "room": code, "price_pp_per_night_eur": round(low * factor, 2),
                      "board": board, "min_nights": 1})

    facts: dict[str, Any] = {
        "rooms": rooms,
        "rates": rates,
        "board": {"included": board, "included_label": BOARD_CHOICES[board],
                  "halfboard_surcharge_eur_pp_per_night": 0.0,
                  "fullboard_surcharge_eur_pp_per_night": 0.0,
                  "breakfast_only_rebate_eur_pp_per_night": 0.0},
        "children": {"shared_room_required": True,
                     "basis": "Preis im Zimmer der Eltern", "discounts": bands},
        "city_tax": {"amount_eur_pp_per_night": tax, "exempt_below_age": tax_exempt,
                     "included_in_rate": False, "label": "Ortstaxe"},
        "cancellation": {"free_until_days_before": free_days,
                         "tiers": [{"from_days_before": max(0, free_days - 1),
                                    "to_days_before": 0, "fee_pct": 80}],
                         "no_show_fee_pct": 100},
        "pets": {"allowed": pets_allowed, "fee_eur_per_night": pet_fee,
                 "note": "" if pets_allowed else "Haustiere sind nicht erlaubt"},
        "bookability": {"direct_booking_url": "https://example.invalid/buchen" if online
                        else None,
                        "agent_interface": "none", "channels": [],
                        "instant_confirmation": online},
        "location": {},
        "closed_periods": [],
    }

    return Property(id=pid, name=name, region=(data.get("region") or "").strip(),
                    country="AT", category="",
                    source="Selbstauskunft des Betriebs über das Webformular",
                    verified_on=date.today().isoformat(), facts=facts)
