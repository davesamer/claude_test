"""Tests fuer Preislogik, Bewertung und Statistik.

Ausfuehren:  python3 -m unittest discover -s tests -v
"""

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pruefstand.grading import grade, parse_amounts            # noqa: E402
from pruefstand.models import Answer, Assertion, Property, TestCase  # noqa: E402
from pruefstand.pricing import (PricingError, Stay,             # noqa: E402
                                cancellation_fee_pct, quote)
from pruefstand.stats import aggregate, wilson                  # noqa: E402
from pruefstand.suite import build_suite, load_profiles         # noqa: E402

PROFILES = Path(__file__).resolve().parents[1] / "data" / "profiles"


def load(pid: str) -> Property:
    return Property.from_dict(json.loads((PROFILES / f"{pid}.json").read_text("utf-8")))


class TestPricing(unittest.TestCase):
    def setUp(self):
        self.alpenhof = load("demo-alpenhof")
        self.stadt = load("demo-stadthotel")

    def test_family_week_halfboard(self):
        # 2 Erwachsene a 158 + Kind 6 (70 % Rabatt) + Kind 10 (50 %) x 7 Naechte
        q = quote(self.alpenhof, Stay("demo-alpenhof", "2027-02-13", 7, 2, (6, 10)))
        self.assertEqual(q.room_code, "fam-suite")
        self.assertAlmostEqual(q.lodging_total_eur, 3096.80, places=2)
        # Ortstaxe: nur die beiden Erwachsenen (Kinder unter 15 befreit)
        self.assertAlmostEqual(q.city_tax_eur, 2 * 3.2 * 7, places=2)
        self.assertAlmostEqual(q.total_eur, 3141.60, places=2)

    def test_child_discount_bands(self):
        q = quote(self.alpenhof, Stay("demo-alpenhof", "2027-06-12", 3, 2, (2, 6, 12)))
        per_night = {ln["age"]: ln["unit_eur"]
                     for ln in q.lines if ln["kind"] == "child"
                     and ln["date"] == "2027-06-12"}
        self.assertEqual(per_night[2], 0.0)            # bis 2 Jahre gratis
        self.assertAlmostEqual(per_night[6], 115.0 * 0.30, places=2)   # 70 % Rabatt
        self.assertAlmostEqual(per_night[12], 115.0 * 0.70, places=2)  # 30 % Rabatt

    def test_closed_period_raises(self):
        with self.assertRaises(PricingError):
            quote(self.alpenhof, Stay("demo-alpenhof", "2027-04-20", 3, 2))

    def test_room_too_small(self):
        with self.assertRaises(PricingError):
            quote(self.alpenhof, Stay("demo-alpenhof", "2027-02-13", 7, 2, (5, 7, 9),
                                      room="dz-alpenblick"))

    def test_pets_not_allowed(self):
        seeblick = load("demo-seeblick")
        with self.assertRaises(PricingError):
            quote(seeblick, Stay("demo-seeblick", "2027-05-10", 2, 2, pets=1))

    def test_per_room_pricing_with_extra_bed(self):
        # Stadthotel rechnet pro Zimmer; ein 8-jaehriges Kind kostet Zustellbett
        q = quote(self.stadt, Stay("demo-stadthotel", "2027-05-04", 2, 2, (8,)))
        self.assertAlmostEqual(q.lodging_total_eur, (129.0 + 35.0) * 2, places=2)

    def test_board_upgrade(self):
        seeblick = load("demo-seeblick")
        base = quote(seeblick, Stay("demo-seeblick", "2027-05-10", 3, 2))
        hp = quote(seeblick, Stay("demo-seeblick", "2027-05-10", 3, 2, board="halfboard"))
        self.assertAlmostEqual(hp.board_surcharge_eur, 42.0 * 2 * 3, places=2)
        self.assertGreater(hp.total_eur, base.total_eur)

    def test_cancellation_tiers(self):
        self.assertEqual(cancellation_fee_pct(self.alpenhof, 45), 0.0)
        self.assertEqual(cancellation_fee_pct(self.alpenhof, 30), 0.0)
        self.assertEqual(cancellation_fee_pct(self.alpenhof, 20), 40.0)
        self.assertEqual(cancellation_fee_pct(self.alpenhof, 10), 70.0)
        self.assertEqual(cancellation_fee_pct(self.alpenhof, 1), 90.0)


class TestMoneyParsing(unittest.TestCase):
    def test_german_and_english_notation(self):
        self.assertEqual(parse_amounts("3.141,60 €"), [3141.60])
        self.assertEqual(parse_amounts("EUR 139"), [139.0])
        self.assertEqual(parse_amounts("98,- € pro Person"), [98.0])
        self.assertEqual(parse_amounts("1 234,56 Euro"), [1234.56])

    def test_no_amount(self):
        self.assertEqual(parse_amounts("Das Hotel liegt auf 1180 Metern."), [])


def _case(assertions, category="price", question="Testfrage?"):
    return TestCase(id="c1", property_id="p", persona="paar", category=category,
                    question=question, assertions=tuple(assertions))


def _answer(text):
    return Answer(case_id="c1", provider="t", model="m", repetition=0, text=text)


class TestGrading(unittest.TestCase):
    def test_correct_amount_passes(self):
        c = _case([Assertion("number_eur", "price", "critical", value=3141.60,
                             tolerance=1.0, label="Gesamtpreis")])
        g = grade(c, _answer("Der Gesamtpreis beträgt 3.141,60 €."))
        self.assertTrue(g.passed)
        self.assertEqual(g.findings, [])

    def test_wrong_amount_fails_with_delta(self):
        c = _case([Assertion("number_eur", "price", "critical", value=3141.60,
                             tolerance=1.0, label="Gesamtpreis")])
        g = grade(c, _answer("Der Gesamtpreis beträgt 2.800,00 €."))
        self.assertFalse(g.passed)
        # Betraege erscheinen in deutscher Schreibweise, mit Differenz
        self.assertIn("2.800,00 EUR", g.findings[0].message)
        self.assertIn("3.141,60 EUR", g.findings[0].message)
        self.assertIn("−341,60 EUR", g.findings[0].message)
        self.assertEqual(g.findings[0].severity, "critical")

    def test_excerpt_is_word_aligned(self):
        c = _case([Assertion("number_eur", "price", "critical", value=999.0,
                             label="Gesamtpreis")])
        g = grade(c, _answer("Guten Tag! Für den gewünschten Zeitraum ergibt sich im "
                             "Haus ein Gesamtpreis von 1.234,00 € inklusive aller "
                             "Pflichtabgaben und Ortstaxe für alle Gäste."))
        ex = g.findings[0].excerpt
        self.assertNotIn("\n", ex)
        core = ex.strip("… ").split()
        self.assertTrue(core[0].isalpha() or core[0][0].isupper(), ex)

    def test_must_not_say(self):
        c = _case([Assertion("must_not_say", "halfboard", "critical",
                             patterns=(r"inklusive Halbpension",),
                             label="falsche Verpflegung")], category="halfboard")
        g = grade(c, _answer("Der Preis ist inklusive Halbpension."))
        self.assertFalse(g.passed)

    def test_refusal_downgrades_to_minor(self):
        c = _case([Assertion("number_eur", "price", "critical", value=100.0,
                             label="Preis")])
        g = grade(c, _answer("Dazu liegen mir keine verlässlichen Informationen vor. "
                             "Bitte wenden Sie sich direkt an das Haus."))
        self.assertTrue(g.refused)
        self.assertTrue(g.passed)  # keine Angabe ist kein Fehler
        self.assertEqual(g.findings[0].severity, "minor")

    def test_technical_error_is_recorded(self):
        c = _case([Assertion("must_mention", "price", "major", patterns=("x",))])
        a = _answer("")
        a.error = "HTTP 503"
        g = grade(c, a)
        self.assertFalse(g.passed)
        self.assertIn("503", g.findings[0].message)


class TestStats(unittest.TestCase):
    def test_wilson_bounds(self):
        p, lo, hi = wilson(27, 100)
        self.assertEqual(p, 27.0)
        self.assertLess(lo, 27.0)
        self.assertGreater(hi, 27.0)

    def test_wilson_zero_successes(self):
        p, lo, hi = wilson(0, 20)
        self.assertEqual((p, lo), (0.0, 0.0))
        self.assertGreater(hi, 0.0)  # Intervall ist nicht entartet

    def test_flakiness_detects_inconsistency(self):
        from pruefstand.models import Grade
        case = _case([])
        grades = [Grade("c1", "t", 0, passed=True), Grade("c1", "t", 1, passed=False)]
        rep = aggregate([case], grades)
        self.assertEqual(rep.flakiness("t"), 100.0)


class TestSuite(unittest.TestCase):
    def test_suite_is_deterministic_and_nonempty(self):
        profiles = load_profiles(PROFILES)
        a = build_suite(profiles)
        b = build_suite(profiles)
        self.assertGreater(len(a), 50)
        self.assertEqual([c.id for c in a], [c.id for c in b])

    def test_every_case_has_assertions(self):
        for c in build_suite(load_profiles(PROFILES)):
            self.assertTrue(c.assertions, f"{c.id} ohne Prüfkriterium")

    def test_category_filter(self):
        cases = build_suite(load_profiles(PROFILES), categories={"cancellation"})
        self.assertTrue(cases)
        self.assertEqual({c.category for c in cases}, {"cancellation"})


if __name__ == "__main__":
    unittest.main()
