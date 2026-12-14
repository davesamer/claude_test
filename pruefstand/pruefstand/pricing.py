"""Angebotsrechner: leitet aus einem Faktenprofil den korrekten Preis ab.

Das ist der Kern der "Ground Truth". Jede Erwartung in einem Testfall wird
hier berechnet - nicht von Hand eingetippt -, damit ein korrigiertes
Faktenprofil automatisch zu korrigierten Erwartungen fuehrt.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

from .models import Property


class PricingError(ValueError):
    """Die Anfrage passt nicht zum Profil (z. B. Betriebsurlaub)."""


@dataclass(frozen=True)
class Stay:
    property_id: str
    arrival: str  # ISO
    nights: int
    adults: int
    children_ages: tuple[int, ...] = ()
    room: str | None = None
    board: str | None = None  # None = im Preis inkludierte Verpflegung
    pets: int = 0


@dataclass
class Quote:
    stay: Stay
    room_code: str
    room_name: str
    season: str
    board: str
    board_label: str
    nights: int
    lines: list[dict[str, Any]] = field(default_factory=list)
    lodging_total_eur: float = 0.0
    board_surcharge_eur: float = 0.0
    pet_fee_eur: float = 0.0
    city_tax_eur: float = 0.0
    min_nights: int = 1

    @property
    def total_without_city_tax_eur(self) -> float:
        return round(self.lodging_total_eur + self.board_surcharge_eur + self.pet_fee_eur, 2)

    @property
    def total_eur(self) -> float:
        return round(self.total_without_city_tax_eur + self.city_tax_eur, 2)

    @property
    def guests(self) -> int:
        return self.stay.adults + len(self.stay.children_ages)


def _d(iso: str) -> date:
    return date.fromisoformat(iso)


def _nights_in_stay(arrival: str, nights: int) -> list[date]:
    a = _d(arrival)
    return [a + timedelta(days=i) for i in range(nights)]


def _child_discount_pct(prop: Property, age: int) -> tuple[float, str]:
    for band in prop.facts.get("children", {}).get("discounts", []):
        if band["age_from"] <= age <= band["age_to"]:
            return float(band["discount_pct"]), band.get("label", "")
    return 0.0, ""


def _rate_for(prop: Property, night: date, room_code: str) -> dict[str, Any]:
    for r in prop.facts.get("rates", []):
        if r.get("room") != room_code:
            continue
        if _d(r["from"]) <= night <= _d(r["to"]):
            return r
    raise PricingError(
        f"{prop.id}: kein Preis fuer {room_code} am {night.isoformat()} hinterlegt"
    )


def _check_open(prop: Property, nights: list[date]) -> None:
    for period in prop.facts.get("closed_periods", []):
        f, t = _d(period["from"]), _d(period["to"])
        for n in nights:
            if f <= n <= t:
                raise PricingError(
                    f"{prop.id}: geschlossen von {period['from']} bis {period['to']}"
                    f" ({period.get('reason', '')})"
                )


def pick_room(prop: Property, guests: int) -> str:
    """Kleinstes Zimmer, das die Gruppe fasst."""
    rooms = sorted(prop.facts.get("rooms", []), key=lambda r: r["max_occupancy"])
    for r in rooms:
        if r["max_occupancy"] >= guests:
            return r["code"]
    raise PricingError(f"{prop.id}: kein Zimmer fuer {guests} Personen")


def quote(prop: Property, stay: Stay) -> Quote:
    """Berechnet das korrekte Angebot zu einer Anfrage."""
    nights = _nights_in_stay(stay.arrival, stay.nights)
    _check_open(prop, nights)

    guests = stay.adults + len(stay.children_ages)
    room_code = stay.room or pick_room(prop, guests)
    room = next((r for r in prop.facts["rooms"] if r["code"] == room_code), None)
    if room is None:
        raise PricingError(f"{prop.id}: Zimmer {room_code} unbekannt")
    if guests > room["max_occupancy"]:
        raise PricingError(
            f"{prop.id}: {room['name']} fasst nur {room['max_occupancy']} Personen"
        )

    board_facts = prop.facts.get("board", {})
    included_board = board_facts.get("included", "breakfast")
    wanted_board = stay.board or included_board

    q = Quote(
        stay=stay,
        room_code=room_code,
        room_name=room["name"],
        season="",
        board=wanted_board,
        board_label=board_facts.get("included_label", ""),
        nights=stay.nights,
    )

    seasons: list[str] = []
    min_nights = 1
    per_person_pricing = True

    for night in nights:
        rate = _rate_for(prop, night, room_code)
        seasons.append(rate["season"])
        min_nights = max(min_nights, int(rate.get("min_nights", 1)))

        if "price_per_room_per_night_eur" in rate:
            per_person_pricing = False
            amount = float(rate["price_per_room_per_night_eur"])
            # Zustellbett fuer Kinder ueber der Gratisgrenze
            extra_bed = float(prop.facts.get("children", {}).get("extra_bed_eur_per_night", 0.0))
            for age in stay.children_ages:
                pct, _ = _child_discount_pct(prop, age)
                if pct < 100:
                    amount += extra_bed
            q.lodging_total_eur += amount
            q.lines.append({
                "date": night.isoformat(), "kind": "room", "season": rate["season"],
                "amount_eur": round(amount, 2),
            })
            continue

        base = float(rate["price_pp_per_night_eur"])
        night_total = base * stay.adults
        q.lines.append({
            "date": night.isoformat(), "kind": "adults", "season": rate["season"],
            "count": stay.adults, "unit_eur": base, "amount_eur": round(base * stay.adults, 2),
        })
        for age in stay.children_ages:
            pct, label = _child_discount_pct(prop, age)
            child_price = round(base * (1 - pct / 100.0), 2)
            night_total += child_price
            q.lines.append({
                "date": night.isoformat(), "kind": "child", "season": rate["season"],
                "age": age, "discount_pct": pct, "label": label,
                "unit_eur": child_price, "amount_eur": child_price,
            })
        q.lodging_total_eur += night_total

    q.season = seasons[0] if len(set(seasons)) == 1 else " + ".join(dict.fromkeys(seasons))
    q.min_nights = min_nights

    # Verpflegungsaufschlag bzw. -nachlass gegenueber der inkludierten Verpflegung
    if wanted_board != included_board:
        key = {
            "halfboard": "halfboard_surcharge_eur_pp_per_night",
            "fullboard": "fullboard_surcharge_eur_pp_per_night",
            "breakfast": "breakfast_surcharge_eur_pp_per_night",
        }.get(wanted_board)
        if wanted_board == "breakfast" and included_board == "halfboard":
            rebate = float(board_facts.get("breakfast_only_rebate_eur_pp_per_night", 0.0))
            q.board_surcharge_eur = -round(rebate * guests * stay.nights, 2)
        elif key:
            per_pp = float(board_facts.get(key, 0.0))
            if per_pp == 0.0 and wanted_board == "fullboard" and board_facts.get("note"):
                raise PricingError(f"{prop.id}: {board_facts['note']}")
            q.board_surcharge_eur = round(per_pp * guests * stay.nights, 2)
        q.board_label = wanted_board

    if stay.pets:
        pets = prop.facts.get("pets", {})
        if not pets.get("allowed", False):
            raise PricingError(f"{prop.id}: {pets.get('note', 'Haustiere nicht erlaubt')}")
        q.pet_fee_eur = round(float(pets.get("fee_eur_per_night", 0.0)) * stay.pets * stay.nights, 2)

    tax = prop.facts.get("city_tax", {})
    if not tax.get("included_in_rate", False):
        rate_pp = float(tax.get("amount_eur_pp_per_night", 0.0))
        exempt_below = int(tax.get("exempt_below_age", 0))
        taxable = stay.adults + sum(1 for a in stay.children_ages if a >= exempt_below)
        q.city_tax_eur = round(rate_pp * taxable * stay.nights, 2)

    q.lodging_total_eur = round(q.lodging_total_eur, 2)
    q.per_person_pricing = per_person_pricing  # type: ignore[attr-defined]
    return q


def cancellation_fee_pct(prop: Property, days_before: int) -> float:
    """Stornogebuehr in Prozent bei Storno X Tage vor Anreise."""
    c = prop.facts.get("cancellation", {})
    if days_before >= int(c.get("free_until_days_before", 0)):
        return 0.0
    for tier in c.get("tiers", []):
        if int(tier["to_days_before"]) <= days_before <= int(tier["from_days_before"]):
            return float(tier["fee_pct"])
    return float(c.get("no_show_fee_pct", 100))
