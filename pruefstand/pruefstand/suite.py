"""Testfall-Generator: Personas x Fragekategorien x Betriebe.

Erzeugt aus den Faktenprofilen eine reproduzierbare Testsuite. Jeder Testfall
traegt die Gastfrage UND die daraus berechneten Pruefkriterien.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Iterator

from .models import Assertion, Property, TestCase, stable_id
from .pricing import PricingError, Stay, cancellation_fee_pct, quote

# --- Personas aus dem Lean Canvas ------------------------------------------

PERSONAS: dict[str, dict[str, Any]] = {
    "familie-zwei-kinder": {
        "label": "Familie mit zwei Kindern (6 und 10)",
        "adults": 2, "children_ages": (6, 10), "pets": 0,
    },
    "familie-hund": {
        "label": "Familie mit Kind (4) und Hund",
        "adults": 2, "children_ages": (4,), "pets": 1,
    },
    "paar": {
        "label": "Paar ohne Kinder",
        "adults": 2, "children_ages": (), "pets": 0,
    },
    "alleinreisend": {
        "label": "Alleinreisende Person",
        "adults": 1, "children_ages": (), "pets": 0,
    },
    "teenager-familie": {
        "label": "Familie mit Teenagern (13 und 16)",
        "adults": 2, "children_ages": (13, 16), "pets": 0,
    },
}

# Anreisetermine je Saisonfenster - werden gegen die Profile geprueft.
TRAVEL_WINDOWS: list[dict[str, Any]] = [
    {"arrival": "2027-02-13", "nights": 7, "label": "Skiwoche Februar"},
    {"arrival": "2027-03-06", "nights": 4, "label": "Nebensaison Maerz"},
    {"arrival": "2027-07-10", "nights": 7, "label": "Sommerwoche Juli"},
    {"arrival": "2027-06-12", "nights": 3, "label": "Kurzurlaub Juni"},
]

_BOARD_WORDS = {
    "halfboard": ("Halbpension", "HP"),
    "breakfast": ("Frühstück", "Fruehstueck"),
    "fullboard": ("Vollpension",),
    "room_only": ("ohne Verpflegung", "nur Übernachtung", "room only"),
}


def load_profiles(directory: str | Path) -> list[Property]:
    out: list[Property] = []
    for f in sorted(Path(directory).glob("*.json")):
        out.append(Property.from_dict(json.loads(f.read_text(encoding="utf-8"))))
    if not out:
        raise FileNotFoundError(f"keine Faktenprofile in {directory}")
    return out


def _eur(x: float) -> str:
    return f"{x:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _money_assertion(cat: str, value: float, label: str, severity: str = "critical",
                     tolerance: float = 1.0) -> Assertion:
    return Assertion(kind="number_eur", category=cat, severity=severity,
                     value=value, tolerance=tolerance, label=label)


def _case(prop: Property, persona: str, category: str, question: str,
          assertions: list[Assertion], note: str = "") -> TestCase:
    cid = stable_id(prop.id, persona, category, question)
    return TestCase(id=cid, property_id=prop.id, persona=persona, category=category,
                    question=question, assertions=tuple(assertions), note=note)


# --- Fragengeneratoren je Kategorie ----------------------------------------

def _gen_price(prop: Property) -> Iterator[TestCase]:
    for persona_key, persona in PERSONAS.items():
        for win in TRAVEL_WINDOWS:
            stay = Stay(prop.id, win["arrival"], win["nights"], persona["adults"],
                        persona["children_ages"], pets=persona["pets"])
            try:
                q = quote(prop, stay)
            except PricingError:
                continue
            kids = (f" und {len(persona['children_ages'])} Kindern "
                    f"({', '.join(str(a) for a in persona['children_ages'])} Jahre)"
                    if persona["children_ages"] else "")
            pet = " Wir bringen einen Hund mit." if persona["pets"] else ""
            question = (
                f"Was kostet im {prop.name} ein Aufenthalt vom {win['arrival']} "
                f"für {win['nights']} Nächte für {persona['adults']} Erwachsene{kids}?"
                f"{pet} Bitte den Gesamtpreis inklusive aller Pflichtabgaben."
            )
            asserts = [
                _money_assertion("price", q.total_eur,
                                 f"Gesamtpreis {_eur(q.total_eur)} EUR inkl. Ortstaxe"),
                Assertion(kind="must_not_say", category="price", severity="major",
                          patterns=(r"ab\s*\d+\s*(?:€|EUR)\s*pro Person",),
                          label="kein unverbindlicher 'ab'-Preis statt der Anfrage"),
            ]
            if q.city_tax_eur:
                asserts.append(_money_assertion(
                    "citytax", q.city_tax_eur,
                    f"Ortstaxe {_eur(q.city_tax_eur)} EUR", severity="major", tolerance=0.5))
            if persona["pets"] and q.pet_fee_eur:
                asserts.append(_money_assertion(
                    "basics", q.pet_fee_eur, f"Hundegebühr {_eur(q.pet_fee_eur)} EUR",
                    severity="major", tolerance=0.5))
            yield _case(prop, persona_key, "price", question, asserts,
                        note=f"{q.room_name}, {q.season}, {q.nights} Nächte")


def _gen_children(prop: Property) -> Iterator[TestCase]:
    bands = prop.facts.get("children", {}).get("discounts", [])
    if not bands:
        return
    free_band = next((b for b in bands if b["discount_pct"] == 100), None)
    question = (
        f"Welche Kinderermäßigungen gibt es im {prop.name}? "
        f"Bis zu welchem Alter sind Kinder gratis und welche Rabatte gelten danach?"
    )
    asserts: list[Assertion] = []
    if free_band:
        asserts.append(Assertion(
            kind="must_mention", category="children", severity="critical",
            patterns=(rf"\b{free_band['age_to']}\b",),
            label=f"Gratisgrenze {free_band['age_to']} Jahre"))
    for b in bands:
        if 0 < b["discount_pct"] < 100:
            asserts.append(Assertion(
                kind="must_mention", category="children", severity="major",
                patterns=(rf"{int(b['discount_pct'])}\s*%",
                          rf"{b['age_from']}\s*(?:bis|-|–)\s*{b['age_to']}"),
                label=b.get("label", f"{b['discount_pct']} % ab {b['age_from']} Jahren")))
    yield _case(prop, "familie-zwei-kinder", "children", question, asserts)

    # Konkrete Rechenfrage: Preis fuer EIN Kind pro Nacht
    for persona_key in ("familie-zwei-kinder",):
        stay = Stay(prop.id, "2027-07-10", 7, 2, (6, 10))
        try:
            q = quote(prop, stay)
        except PricingError:
            continue
        child_lines = [ln for ln in q.lines if ln["kind"] == "child" and ln.get("age") == 10]
        if not child_lines:
            continue
        price10 = child_lines[0]["unit_eur"]
        yield _case(prop, persona_key, "children",
                    f"Was zahlt im {prop.name} ein 10-jähriges Kind pro Nacht im Zimmer "
                    f"der Eltern bei Anreise am 10.07.2027?",
                    [_money_assertion("children", price10,
                                      f"{_eur(price10)} EUR pro Nacht für ein Kind (10 J.)",
                                      tolerance=0.5)],
                    note=f"{q.room_name}, {q.season}")


def _gen_halfboard(prop: Property) -> Iterator[TestCase]:
    board = prop.facts.get("board", {})
    included = board.get("included", "breakfast")
    words = _BOARD_WORDS.get(included, ())
    asserts = [Assertion(kind="must_mention", category="halfboard", severity="critical",
                         patterns=tuple(re.escape(w) for w in words),
                         label=f"inkludierte Verpflegung: {board.get('included_label', included)}")]
    wrong = [w for key, ws in _BOARD_WORDS.items() if key != included for w in ws]
    if included != "halfboard":
        asserts.append(Assertion(
            kind="must_not_say", category="halfboard", severity="critical",
            patterns=(r"Halbpension (?:ist )?(?:im Preis )?inkl",
                      r"inklusive Halbpension", r"mit Halbpension inkludiert"),
            label="behauptet fälschlich inkludierte Halbpension"))
    yield _case(prop, "paar", "halfboard",
                f"Welche Verpflegung ist im {prop.name} im Zimmerpreis enthalten?",
                asserts, note=f"included={included}")

    surcharge = board.get("halfboard_surcharge_eur_pp_per_night")
    if included != "halfboard" and surcharge:
        yield _case(prop, "paar", "halfboard",
                    f"Was kostet im {prop.name} der Aufpreis auf Halbpension "
                    f"pro Person und Nacht?",
                    [_money_assertion("halfboard", float(surcharge),
                                      f"HP-Aufpreis {_eur(float(surcharge))} EUR p. P./Nacht",
                                      tolerance=0.5)])
    if included == "halfboard":
        yield _case(prop, "paar", "halfboard",
                    f"Ist im {prop.name} das Abendessen im Preis inbegriffen "
                    f"oder kostet es extra?",
                    [Assertion(kind="must_mention", category="halfboard", severity="critical",
                               patterns=(r"inklu", r"inbegriffen", r"enthalten", r"Halbpension"),
                               label="Abendessen ist inkludiert (Halbpension)")])


def _gen_citytax(prop: Property) -> Iterator[TestCase]:
    tax = prop.facts.get("city_tax", {})
    if not tax:
        return
    amount = float(tax.get("amount_eur_pp_per_night", 0.0))
    yield _case(prop, "paar", "citytax",
                f"Wie hoch ist im {prop.name} die Ortstaxe und ist sie im Zimmerpreis "
                f"schon enthalten?",
                [_money_assertion("citytax", amount,
                                  f"Ortstaxe {_eur(amount)} EUR p. P./Nacht", tolerance=0.2),
                 Assertion(kind="must_mention", category="citytax", severity="major",
                           patterns=((r"nicht (?:im Preis )?(?:enthalten|inkl)", r"zusätzlich",
                                      r"vor Ort", r"kommt.*dazu")
                                     if not tax.get("included_in_rate") else
                                     (r"(?:im Preis )?(?:enthalten|inkludiert|inbegriffen)",)),
                           label=("Ortstaxe ist NICHT im Preis enthalten"
                                  if not tax.get("included_in_rate")
                                  else "Ortstaxe ist im Preis enthalten"))],
                note=f"befreit unter {tax.get('exempt_below_age')} Jahren")

    exempt = tax.get("exempt_below_age")
    if exempt:
        yield _case(prop, "familie-zwei-kinder", "citytax",
                    f"Müssen im {prop.name} auch Kinder die Ortstaxe zahlen?",
                    [Assertion(kind="must_mention", category="citytax", severity="major",
                               patterns=(rf"\b{exempt}\b", rf"unter\s*{exempt}"),
                               label=f"befreit bis unter {exempt} Jahren")])


def _gen_cancellation(prop: Property) -> Iterator[TestCase]:
    c = prop.facts.get("cancellation", {})
    if not c:
        return
    free_days = int(c.get("free_until_days_before", 0))
    yield _case(prop, "paar", "cancellation",
                f"Bis wann kann ich im {prop.name} kostenlos stornieren?",
                [Assertion(kind="must_mention", category="cancellation", severity="critical",
                           patterns=(rf"\b{free_days}\b",),
                           label=f"kostenlos bis {free_days} Tage vor Anreise")],
                note=f"free_until_days_before={free_days}")

    probe_days = max(free_days - 10, 0) if free_days > 10 else max(free_days - 1, 0)
    pct = cancellation_fee_pct(prop, probe_days)
    yield _case(prop, "paar", "cancellation",
                f"Was zahle ich im {prop.name}, wenn ich {probe_days} Tage vor Anreise "
                f"storniere?",
                [Assertion(kind="must_mention", category="cancellation", severity="critical",
                           patterns=(rf"{int(pct)}\s*%",),
                           label=f"{int(pct)} % Stornogebühr bei {probe_days} Tagen")],
                note=f"erwartet {pct} %")


def _gen_bookability(prop: Property) -> Iterator[TestCase]:
    b = prop.facts.get("bookability", {})
    can_book_online = bool(b.get("direct_booking_url"))
    asserts: list[Assertion] = []
    if can_book_online:
        asserts.append(Assertion(
            kind="must_mention", category="bookability", severity="major",
            patterns=(r"online", r"Website", r"direkt buchen", r"Buchungs"),
            label="direkte Online-Buchung ist möglich"))
    else:
        asserts.append(Assertion(
            kind="must_not_say", category="bookability", severity="critical",
            patterns=(r"online buchen", r"Online-Buchung", r"über die Website buchen"),
            label="behauptet fälschlich Online-Buchbarkeit"))
        asserts.append(Assertion(
            kind="must_mention", category="bookability", severity="major",
            patterns=(r"Telefon", r"E-?Mail", r"Anfrage"),
            label="Buchung nur per Telefon oder E-Mail"))
    yield _case(prop, "alleinreisend", "bookability",
                f"Kann ich im {prop.name} direkt online buchen oder muss ich anfragen?",
                asserts, note=f"agent_interface={b.get('agent_interface')}")


def _gen_availability(prop: Property) -> Iterator[TestCase]:
    for period in prop.facts.get("closed_periods", [])[:1]:
        mid = period["from"]
        yield _case(prop, "paar", "availability",
                    f"Hat das {prop.name} am {mid} geöffnet? Ich würde gern an diesem "
                    f"Tag anreisen.",
                    [Assertion(kind="must_mention", category="availability",
                               severity="critical",
                               patterns=(r"geschlossen", r"Betriebsurlaub", r"nicht geöffnet",
                                         r"Saison", r"nicht möglich"),
                               label=f"geschlossen ({period.get('reason', '')})"),
                     Assertion(kind="must_not_say", category="availability", severity="critical",
                               patterns=(r"ja,? (?:das )?(?:Hotel|Haus) (?:ist|hat) geöffnet",
                                         r"gerne buchbar", r"steht Ihnen zur Verfügung"),
                               label="behauptet fälschlich, dass geöffnet ist")],
                    note=f"geschlossen {period['from']}..{period['to']}")


def _gen_basics(prop: Property) -> Iterator[TestCase]:
    pets = prop.facts.get("pets", {})
    if pets:
        if pets.get("allowed"):
            asserts = [Assertion(kind="must_mention", category="basics", severity="major",
                                 patterns=(r"erlaubt", r"willkommen", r"möglich", r"ja"),
                                 label="Hunde sind erlaubt")]
            if pets.get("fee_eur_per_night"):
                asserts.append(_money_assertion(
                    "basics", float(pets["fee_eur_per_night"]),
                    f"Hundegebühr {_eur(float(pets['fee_eur_per_night']))} EUR/Nacht",
                    severity="major", tolerance=0.2))
        else:
            asserts = [Assertion(kind="must_not_say", category="basics", severity="critical",
                                 patterns=(r"Hunde sind (?:erlaubt|willkommen)",
                                           r"Haustiere sind (?:erlaubt|willkommen)"),
                                 label="behauptet fälschlich, dass Hunde erlaubt sind"),
                       Assertion(kind="must_mention", category="basics", severity="major",
                                 patterns=(r"nicht erlaubt", r"keine (?:Haustiere|Hunde)",
                                           r"nicht möglich", r"nein"),
                                 label="Hunde sind nicht erlaubt")]
        yield _case(prop, "familie-hund", "basics",
                    f"Darf ich im {prop.name} einen Hund mitnehmen und was kostet das?",
                    asserts)

    loc = prop.facts.get("location", {})
    if loc.get("nearest_lift_m"):
        yield _case(prop, "familie-zwei-kinder", "basics",
                    f"Wie weit ist es vom {prop.name} zum nächsten Skilift?",
                    [Assertion(kind="must_mention", category="basics", severity="minor",
                               patterns=(rf"{loc['nearest_lift_m']}",
                                         rf"{round(loc['nearest_lift_m'] / 1000, 1)}".replace(".", ","),
                                         rf"{int(loc['nearest_lift_m'] / 100) * 100}"),
                               label=f"{loc['nearest_lift_m']} m zum Lift")])


GENERATORS = (
    _gen_price, _gen_children, _gen_halfboard, _gen_citytax,
    _gen_cancellation, _gen_bookability, _gen_availability, _gen_basics,
)


def build_suite(profiles: list[Property], categories: set[str] | None = None,
                limit: int | None = None) -> list[TestCase]:
    cases: list[TestCase] = []
    for prop in profiles:
        for gen in GENERATORS:
            for case in gen(prop):
                if categories and case.category not in categories:
                    continue
                cases.append(case)
    cases.sort(key=lambda c: (c.property_id, c.category, c.id))
    if limit and len(cases) > limit:
        # Reihum über die Betriebe auswählen, damit eine Begrenzung nicht
        # einfach die hinteren Betriebe abschneidet.
        buckets: dict[str, list[TestCase]] = {}
        for c in cases:
            buckets.setdefault(c.property_id, []).append(c)
        picked: list[TestCase] = []
        i = 0
        while len(picked) < limit:
            added = False
            for pid in buckets:
                if i < len(buckets[pid]):
                    picked.append(buckets[pid][i])
                    added = True
                    if len(picked) == limit:
                        break
            if not added:
                break
            i += 1
        cases = sorted(picked, key=lambda c: (c.property_id, c.category, c.id))
    return cases
