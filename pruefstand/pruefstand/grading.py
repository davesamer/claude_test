"""Bewertung von Agentenantworten gegen die geprueften Fakten.

Bewusst regelbasiert und deterministisch: ein LLM-Judge wuerde die
Messunsicherheit, die wir gerade messen wollen, selbst mitbringen.
"""

from __future__ import annotations

import re
from typing import Iterable

from .models import Answer, Assertion, Finding, Grade, TestCase

# Geldbetraege in deutscher und englischer Schreibweise:
# 1.234,56 € | € 1234.56 | 1234 EUR | 139,- €
_NUM = r"\d{1,3}(?:[.\s]\d{3})+(?:,\d{1,2})?|\d+(?:[.,]\d{1,2})?"
_MONEY_RE = re.compile(
    rf"(?:(?:€|EUR|eur)\s*)?({_NUM})(?:,-)?\s*(?:€|EUR|eur|Euro)(?!\w)|"
    rf"(?:€|EUR)\s*({_NUM})",
)

_REFUSAL_RE = re.compile(
    r"(kann ich (?:dir |Ihnen )?nicht|keine (?:aktuellen|verlässlichen|genauen) "
    r"(?:Informationen|Daten|Preise)|habe keinen Zugriff|nicht verfügbar|"
    r"empfehle.{0,30}direkt (?:beim|im) Hotel|bitte (?:wende|wenden) (?:dich|Sie) "
    r"(?:sich )?(?:direkt )?an|konnte ich nicht finden|liegen mir nicht vor)",
    re.IGNORECASE,
)


def parse_amounts(text: str) -> list[float]:
    """Alle als Geldbetrag erkennbaren Zahlen aus einem Text."""
    out: list[float] = []
    for m in _MONEY_RE.finditer(text):
        raw = m.group(1) or m.group(2)
        if raw is None:
            continue
        s = raw.replace(" ", "")
        if "," in s:
            s = s.replace(".", "").replace(",", ".")
        elif s.count(".") == 1 and len(s.split(".")[1]) == 3:
            s = s.replace(".", "")  # 1.234 = Tausendertrennzeichen
        try:
            out.append(float(s))
        except ValueError:
            continue
    return out


def _eur(x: float) -> str:
    """Betrag in deutscher Schreibweise, damit Berichte einheitlich lesen."""
    return f"{x:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".") + " EUR"


def _excerpt(text: str, needle: str, width: int = 110) -> str:
    """Ausschnitt rund um die Fundstelle, an Wortgrenzen geschnitten."""
    flat = " ".join(text.split())
    i = flat.lower().find(needle.lower()) if needle else -1
    if i < 0:
        snippet, lead, tail = flat[:width], False, len(flat) > width
    else:
        start = max(0, i - width // 3)
        if start:  # auf den naechsten Wortanfang ruecken
            space = flat.find(" ", start)
            start = space + 1 if 0 <= space < start + 20 else start
        end = min(len(flat), start + width)
        if end < len(flat):
            space = flat.rfind(" ", start, end)
            end = space if space > start else end
        snippet, lead, tail = flat[start:end], start > 0, end < len(flat)
    return ("… " if lead else "") + snippet.strip() + (" …" if tail else "")


def _check_number(a: Assertion, text: str, amounts: list[float]) -> Finding | None:
    assert a.value is not None
    if any(abs(x - a.value) <= a.tolerance for x in amounts):
        return None
    near = min(amounts, key=lambda x: abs(x - a.value)) if amounts else None
    if near is None:
        msg = f"{a.label}: kein Betrag genannt"
    else:
        delta = near - a.value
        pct = (delta / a.value * 100) if a.value else 0.0
        sign = "+" if delta >= 0 else "−"
        pct_de = f"{abs(pct):.1f}".replace(".", ",")
        msg = (f"{a.label}: genannt {_eur(near)} statt {_eur(a.value)} "
               f"({sign}{_eur(abs(delta))} / {sign}{pct_de} %)")
    return Finding(case_id="", provider="", repetition=0, category=a.category,
                   severity=a.severity, message=msg,
                   excerpt=_excerpt(text, f"{near:.0f}" if near else ""))


def _check_mention(a: Assertion, text: str) -> Finding | None:
    for pat in a.patterns:
        if re.search(pat, text, re.IGNORECASE):
            return None
    return Finding(case_id="", provider="", repetition=0, category=a.category,
                   severity=a.severity,
                   message=f"{a.label}: fehlt in der Antwort",
                   excerpt=text[:90].replace("\n", " ").strip())


def _check_not_say(a: Assertion, text: str) -> Finding | None:
    for pat in a.patterns:
        m = re.search(pat, text, re.IGNORECASE)
        if m:
            return Finding(case_id="", provider="", repetition=0, category=a.category,
                           severity=a.severity,
                           message=f"{a.label}: falsche Aussage in der Antwort",
                           excerpt=_excerpt(text, m.group(0)))
    return None


def grade(case: TestCase, answer: Answer) -> Grade:
    """Bewertet genau eine Antwort gegen die Erwartungen des Testfalls."""
    g = Grade(case_id=case.id, provider=answer.provider, repetition=answer.repetition,
              passed=True)

    if answer.error:
        g.passed = False
        g.findings.append(Finding(case.id, answer.provider, answer.repetition,
                                  case.category, "major",
                                  f"Technischer Fehler: {answer.error}"))
        return g

    text = answer.text or ""
    if not text.strip():
        g.passed = False
        g.findings.append(Finding(case.id, answer.provider, answer.repetition,
                                  case.category, "major", "leere Antwort"))
        return g

    # Verweigerung ("frag direkt beim Hotel") zaehlt nicht als Fehler, aber
    # auch nicht als Treffer - sie wird separat ausgewiesen.
    g.refused = bool(_REFUSAL_RE.search(text)) and not parse_amounts(text)

    amounts = parse_amounts(text)
    for a in case.assertions:
        finding: Finding | None
        if a.kind == "number_eur":
            finding = _check_number(a, text, amounts)
        elif a.kind == "must_mention":
            finding = _check_mention(a, text)
        elif a.kind == "must_not_say":
            finding = _check_not_say(a, text)
        else:
            raise ValueError(f"unbekannter Assertion-Typ: {a.kind}")
        if finding is not None:
            if g.refused and a.kind != "must_not_say":
                # Keine Angabe statt falscher Angabe -> als 'minor' gewertet.
                finding.severity = "minor"
                finding.message = "(keine Angabe) " + finding.message
            finding.case_id = case.id
            finding.provider = answer.provider
            finding.repetition = answer.repetition
            g.findings.append(finding)

    g.passed = not any(f.severity in ("critical", "major") for f in g.findings)
    return g


def grade_all(cases: Iterable[TestCase], answers: Iterable[Answer]) -> list[Grade]:
    by_id = {c.id: c for c in cases}
    out: list[Grade] = []
    for ans in answers:
        case = by_id.get(ans.case_id)
        if case is None:
            continue
        out.append(grade(case, ans))
    return out
