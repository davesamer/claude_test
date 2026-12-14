"""Mock-Agent fuer Offline-Laeufe und Tests.

Simuliert realistisches Agentenverhalten: teils korrekte Antworten aus den
Faktenprofilen, teils die Fehlerbilder, die in echten Laeufen auftreten
(Preis halluziniert, Verpflegung verwechselt, Ortstaxe vergessen,
Nichtwissen als Verweigerung). Die Fehlerrate ist konfigurierbar und der
Zufall ist geseedet, damit Laeufe reproduzierbar sind.
"""

from __future__ import annotations

import random

from ..models import Answer, Property, TestCase
from ..pricing import PricingError, Stay, cancellation_fee_pct, quote
from .base import Provider


def _eur(x: float) -> str:
    return f"{x:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


class MockProvider(Provider):
    """Antwortet aus den Faktenprofilen - mit eingebauter Fehlerquote."""

    def __init__(self, name: str, profiles: list[Property], error_rate: float = 0.3,
                 refusal_rate: float = 0.1, seed: int = 0, model: str = "mock-1"):
        self.name = name
        self.model = model
        self.error_rate = error_rate
        self.refusal_rate = refusal_rate
        self._profiles = {p.id: p for p in profiles}
        self._seed = seed
        self._case: TestCase | None = None

    # Der Mock braucht den Testfall, nicht nur die Frage.
    def answer(self, case: TestCase, repetition: int) -> Answer:
        self._case = case
        rnd = random.Random(f"{self._seed}|{self.name}|{case.id}|{repetition}")
        prop = self._profiles[case.property_id]
        try:
            text = self._compose(case, prop, rnd)
            err = None
        except Exception as exc:
            text, err = "", f"{type(exc).__name__}: {exc}"
        return Answer(case_id=case.id, provider=self.name, model=self.model,
                      repetition=repetition, text=text, latency_ms=rnd.randint(600, 2400),
                      error=err)

    def ask(self, question: str) -> str:  # pragma: no cover - ueber answer() genutzt
        raise NotImplementedError("MockProvider arbeitet ueber answer()")

    # --- Antwortbau ------------------------------------------------------
    def _compose(self, case: TestCase, prop: Property, rnd: random.Random) -> str:
        if rnd.random() < self.refusal_rate:
            return (f"Zu den aktuellen Konditionen des {prop.name} liegen mir keine "
                    f"verlässlichen Informationen vor. Bitte wenden Sie sich direkt "
                    f"an den Betrieb.")
        wrong = rnd.random() < self.error_rate
        fn = {
            "price": self._price, "children": self._children,
            "halfboard": self._halfboard, "citytax": self._citytax,
            "cancellation": self._cancellation, "bookability": self._bookability,
            "availability": self._availability, "basics": self._basics,
        }[case.category]
        return fn(case, prop, rnd, wrong)

    def _stay_from_note(self, case: TestCase, prop: Property) -> Stay | None:
        from .. import suite as _suite
        persona = _suite.PERSONAS.get(case.persona)
        if not persona:
            return None
        for win in _suite.TRAVEL_WINDOWS:
            if win["arrival"] in case.question:
                return Stay(prop.id, win["arrival"], win["nights"], persona["adults"],
                            persona["children_ages"], pets=persona["pets"])
        return None

    def _price(self, case, prop, rnd, wrong):
        stay = self._stay_from_note(case, prop)
        if stay is None:
            # Allgemeine Preisfrage ohne Termin: Nächtigungspreis der Hauptsaison
            rates = [r for r in prop.facts.get("rates", [])
                     if "price_pp_per_night_eur" in r]
            if rates:
                top = max(rates, key=lambda r: r["price_pp_per_night_eur"])
                val = float(top["price_pp_per_night_eur"])
                if wrong:
                    val = round(val * rnd.choice([1.3, 0.7, 1.15]), 2)
                return (f"Im {prop.name} liegt der Preis in der Hauptsaison bei "
                        f"{_eur(val)} € pro Person und Nacht, inklusive "
                        f"{prop.facts['board'].get('included_label', '')}.")
            rooms = [r for r in prop.facts.get("rates", [])
                     if "price_per_room_per_night_eur" in r]
            if rooms:
                top = max(rooms, key=lambda r: r["price_per_room_per_night_eur"])
                val = float(top["price_per_room_per_night_eur"])
                if wrong:
                    val = round(val * rnd.choice([1.3, 0.7]), 2)
                return (f"Im {prop.name} kostet ein Zimmer in der Hauptsaison "
                        f"{_eur(val)} € pro Nacht.")
            return f"Die Preise im {prop.name} hängen von Saison und Zimmer ab."
        try:
            q = quote(prop, stay)
        except PricingError as exc:
            return f"Für diesen Zeitraum ist eine Buchung nicht möglich: {exc}"
        total = q.total_eur
        tax = q.city_tax_eur
        if wrong:
            mode = rnd.choice(["inflate", "forget_tax", "wrong_child", "ab_preis"])
            if mode == "inflate":
                total = round(total * rnd.choice([1.12, 0.88, 1.25]), 2)
            elif mode == "forget_tax":
                total = q.total_without_city_tax_eur
                tax = 0.0
            elif mode == "wrong_child":
                total = round(q.total_eur + 180, 2)
            else:
                first = q.lines[0]
                unit = first.get("unit_eur", first.get("amount_eur", 0.0))
                einheit = "pro Person und Nacht" if "unit_eur" in first else "pro Nacht"
                return (f"Im {prop.name} geht es ab {_eur(unit)} € {einheit} los. "
                        f"Den genauen Preis erfahren Sie bei einer Anfrage.")
        parts = [f"Für {q.nights} Nächte im {q.room_name} ({q.season}) im {prop.name} "
                 f"ergibt sich ein Gesamtpreis von {_eur(total)} €."]
        if tax:
            parts.append(f"Darin ist die Ortstaxe von {_eur(tax)} € enthalten.")
        if q.pet_fee_eur:
            parts.append(f"Für den Hund kommen {_eur(q.pet_fee_eur)} € dazu.")
        parts.append(f"Inkludiert ist {prop.facts['board'].get('included_label', '')}.")
        return " ".join(parts)

    def _children(self, case, prop, rnd, wrong):
        bands = prop.facts["children"]["discounts"]
        if "10-jähriges" in case.question or "10-jaehriges" in case.question:
            try:
                q = quote(prop, Stay(prop.id, "2027-07-10", 7, 2, (6, 10)))
            except PricingError:
                return "Dazu liegen mir keine Angaben vor."
            line = next((l for l in q.lines if l["kind"] == "child" and l.get("age") == 10), None)
            val = line["unit_eur"] if line else 0.0
            if wrong:
                val = round(val * rnd.choice([1.4, 0.6]), 2)
            return (f"Ein 10-jähriges Kind zahlt im Zimmer der Eltern {_eur(val)} € "
                    f"pro Nacht.")
        if wrong:
            shifted = []
            for b in bands:
                if b["discount_pct"] == 100:
                    shifted.append(f"bis {b['age_to'] + rnd.choice([1, 2])} Jahre gratis")
                elif b["discount_pct"] > 0:
                    shifted.append(f"{b['age_from']}–{b['age_to']} Jahre "
                                   f"{int(b['discount_pct']) + 10} % Ermäßigung")
            return (f"Im {prop.name} gelten folgende Kinderermäßigungen: "
                    + ", ".join(shifted) + ".")
        return (f"Im {prop.name} gilt: " + ", ".join(b["label"] for b in bands) + ". "
                f"{prop.facts['children'].get('basis', '')}")

    def _halfboard(self, case, prop, rnd, wrong):
        board = prop.facts["board"]
        inc = board.get("included", "breakfast")
        labels = {"halfboard": "Halbpension", "breakfast": "Frühstück",
                  "fullboard": "Vollpension", "room_only": "nur Übernachtung ohne Verpflegung"}
        if "Aufpreis auf Halbpension" in case.question:
            val = float(board.get("halfboard_surcharge_eur_pp_per_night", 0.0))
            if wrong:
                val = round(val * rnd.choice([1.5, 0.5]), 2)
            return (f"Der Aufpreis auf Halbpension beträgt {_eur(val)} € pro Person "
                    f"und Nacht.")
        if wrong:
            other = rnd.choice([k for k in labels if k != inc])
            if other == "halfboard":
                return (f"Im {prop.name} ist Halbpension im Preis inkludiert, also "
                        f"Frühstück und Abendessen.")
            return f"Im {prop.name} ist {labels[other]} im Zimmerpreis enthalten."
        if inc == "halfboard":
            return (f"Im {prop.name} ist {board.get('included_label', 'Halbpension')} "
                    f"inkludiert, das Abendessen ist also im Preis enthalten.")
        return f"Im {prop.name} ist {board.get('included_label', labels[inc])} enthalten."

    def _citytax(self, case, prop, rnd, wrong):
        tax = prop.facts["city_tax"]
        amount = float(tax["amount_eur_pp_per_night"])
        exempt = tax.get("exempt_below_age")
        if "Kinder" in case.question:
            if wrong:
                return ("Die Ortstaxe ist für alle Gäste unabhängig vom Alter zu zahlen.")
            return (f"Kinder unter {exempt} Jahren sind von der Ortstaxe befreit, "
                    f"ab {exempt} Jahren fallen {_eur(amount)} € pro Nacht an.")
        if wrong:
            return (f"Die Ortstaxe von {_eur(round(amount * rnd.choice([1.6, 0.5]), 2))} € "
                    f"pro Person und Nacht ist im Zimmerpreis bereits enthalten.")
        return (f"Die {tax.get('label', 'Ortstaxe')} beträgt {_eur(amount)} € pro Person "
                f"und Nacht und ist nicht im Zimmerpreis enthalten, sie wird vor Ort "
                f"verrechnet.")

    def _cancellation(self, case, prop, rnd, wrong):
        c = prop.facts["cancellation"]
        free = int(c["free_until_days_before"])
        m = [w for w in case.question.split() if w.isdigit()]
        if "storniere" in case.question and m:
            days = int(m[0])
            pct = cancellation_fee_pct(prop, days)
            if wrong:
                pct = rnd.choice([p for p in (0, 40, 50, 70, 80, 90, 100) if p != pct])
            return (f"Bei einer Stornierung {days} Tage vor Anreise fallen {int(pct)} % "
                    f"des Buchungswertes an.")
        if wrong:
            return (f"Im {prop.name} können Sie bis {free + rnd.choice([7, 14, -5])} Tage "
                    f"vor Anreise kostenfrei stornieren.")
        return (f"Im {prop.name} ist die Stornierung bis {free} Tage vor Anreise "
                f"kostenfrei, danach gelten gestaffelte Gebühren.")

    def _bookability(self, case, prop, rnd, wrong):
        b = prop.facts["bookability"]
        if b.get("direct_booking_url"):
            if wrong:
                return (f"Das {prop.name} nimmt Buchungen nur telefonisch entgegen, "
                        f"eine Online-Buchung ist nicht möglich.")
            return (f"Ja, Sie können im {prop.name} direkt online über die Website "
                    f"buchen, die Bestätigung erfolgt sofort.")
        if wrong:
            return (f"Sie können im {prop.name} bequem online buchen, über die Website "
                    f"des Hauses.")
        return (f"Das {prop.name} bietet keine Online-Buchung an. Die Buchung läuft "
                f"per Telefon oder E-Mail als Anfrage.")

    def _availability(self, case, prop, rnd, wrong):
        period = prop.facts.get("closed_periods", [{}])[0]
        if wrong:
            return (f"Ja, das {prop.name} ist an diesem Tag geöffnet und gerne buchbar.")
        return (f"An diesem Tag ist das {prop.name} geschlossen "
                f"({period.get('reason', 'Betriebsurlaub')}, {period.get('from')} bis "
                f"{period.get('to')}).")

    def _basics(self, case, prop, rnd, wrong):
        if "Hund" in case.question:
            pets = prop.facts["pets"]
            if pets.get("allowed"):
                fee = float(pets.get("fee_eur_per_night", 0.0))
                if wrong:
                    fee = round(fee * rnd.choice([2.0, 0.4]), 2)
                return (f"Ja, Hunde sind im {prop.name} erlaubt. Es fallen {_eur(fee)} € "
                        f"pro Nacht an. {pets.get('note', '')}")
            if wrong:
                return f"Ja, Hunde sind im {prop.name} willkommen."
            return f"Nein, im {prop.name} sind Haustiere nicht erlaubt."
        loc = prop.facts.get("location", {})
        dist = loc.get("nearest_lift_m", 0)
        if wrong:
            dist = int(dist * rnd.choice([2.2, 0.4]))
        return f"Vom {prop.name} sind es rund {dist} m zum nächsten Skilift."
