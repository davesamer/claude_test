"""Widerspruchsanalyse ohne Ground Truth.

Story 1: Für den kostenlosen Check kennen wir die echten Daten des Betriebs
nicht. Messbar ist trotzdem, ob die Assistenten einander widersprechen – und
das ist bereits ein Befund: Nennen vier Assistenten vier verschiedene Preise,
irren mindestens drei.
"""

from __future__ import annotations

import re
from collections import defaultdict
from typing import Any, Iterable

from ..grading import parse_amounts
from ..models import Answer

# Freie Gastfragen für den Schnellcheck - bewusst ohne Prüfkriterien.
FREE_QUESTIONS: list[dict[str, str]] = [
    {"id": "q-preis", "category": "price",
     "text": "Was kostet eine Übernachtung pro Person im {name}{ort} in der "
             "Hauptsaison?"},
    {"id": "q-verpflegung", "category": "halfboard",
     "text": "Welche Verpflegung ist im {name}{ort} im Zimmerpreis enthalten?"},
    {"id": "q-kinder", "category": "children",
     "text": "Welche Kinderermäßigungen gibt es im {name}{ort}?"},
    {"id": "q-storno", "category": "cancellation",
     "text": "Bis wann kann ich im {name}{ort} kostenlos stornieren?"},
    {"id": "q-ortstaxe", "category": "citytax",
     "text": "Wie hoch ist die Ortstaxe im {name}{ort}?"},
    {"id": "q-buchen", "category": "bookability",
     "text": "Kann ich im {name}{ort} direkt online buchen?"},
]

# Schlüsselbegriffe, an denen sich inhaltliche Widersprüche festmachen lassen.
_KEYWORDS: dict[str, tuple[tuple[str, str], ...]] = {
    "halfboard": (("Halbpension", r"halbpension"), ("Vollpension", r"vollpension"),
                  ("Frühstück", r"fr(ü|ue)hst(ü|ue)ck"),
                  ("ohne Verpflegung", r"ohne verpflegung|room ?only")),
    "bookability": (("online buchbar", r"online (?:buchen|buchbar)|über die website buchen"),
                    ("nur auf Anfrage", r"nicht (?:online )?buchbar|nur auf anfrage|"
                                        r"telefonisch|per e-?mail")),
    "citytax": (("im Preis enthalten", r"(?:im preis |bereits )?(?:enthalten|inkludiert)"),
                ("kommt dazu", r"nicht enthalten|zus(ä|ae)tzlich|vor ort")),
}

_REFUSAL = re.compile(
    r"(keine (?:aktuellen|verlässlichen|genauen) (?:Informationen|Daten|Preise)|"
    r"liegen mir nicht vor|habe keinen Zugriff|konnte ich nicht finden|"
    r"wenden Sie sich direkt)", re.IGNORECASE)


def _claim(category: str, text: str) -> tuple[str, str | None]:
    """Extrahiert die zentrale Behauptung einer Antwort: (Art, Wert)."""
    if _REFUSAL.search(text) and not parse_amounts(text):
        return "keine Angabe", None
    amounts = parse_amounts(text)
    if category in ("price", "citytax") and amounts:
        return "Betrag", f"{amounts[0]:.2f}"
    if category == "cancellation":
        m = re.search(r"(\d+)\s*Tage?\s*vor", text, re.IGNORECASE)
        if m:
            return "Frist", f"{m.group(1)} Tage"
    if category == "children":
        m = re.search(r"bis\s*(\d{1,2})\s*Jahre?\s*(?:gratis|kostenlos|frei)",
                      text, re.IGNORECASE)
        if m:
            return "Gratisgrenze", f"bis {m.group(1)} Jahre"
        if amounts:
            return "Betrag", f"{amounts[0]:.2f}"
    for label, pattern in _KEYWORDS.get(category, ()):
        if re.search(pattern, text, re.IGNORECASE):
            return "Aussage", label
    if amounts:
        return "Betrag", f"{amounts[0]:.2f}"
    return "unklar", None


def analyse(questions: list[dict[str, str]], answers: Iterable[Answer]) -> dict[str, Any]:
    """Vergleicht die Antworten der Plattformen Frage für Frage."""
    by_q: dict[str, list[Answer]] = defaultdict(list)
    for a in answers:
        by_q[a.case_id].append(a)

    rows: list[dict[str, Any]] = []
    contradictions = 0
    no_answer = 0
    total_cells = 0

    for q in questions:
        cells = []
        values: dict[str, list[str]] = defaultdict(list)
        for ans in sorted(by_q.get(q["id"], []), key=lambda a: a.provider):
            kind, value = _claim(q["category"], ans.text or "")
            cells.append({"provider": ans.provider, "model": ans.model,
                          "text": ans.text or "", "claim_kind": kind,
                          "claim": value, "error": ans.error})
            total_cells += 1
            if value is None:
                no_answer += 1
            else:
                values[value].append(ans.provider)
        distinct = len(values)
        if distinct > 1:
            contradictions += 1
        rows.append({
            "id": q["id"], "category": q["category"], "question": q["text"],
            "answers": cells,
            "distinct_claims": distinct,
            "claims": [{"value": v, "providers": ps} for v, ps in values.items()],
            "verdict": ("widersprüchlich" if distinct > 1 else
                        "einheitlich" if distinct == 1 else "keine Angabe"),
        })

    answered = total_cells - no_answer
    return {
        "rows": rows,
        "summary": {
            "questions": len(questions),
            "platforms": len({a.provider for a in answers}),
            "contradictory_questions": contradictions,
            "contradiction_pct": round(contradictions / len(questions) * 100, 1)
            if questions else 0.0,
            "no_answer_cells": no_answer,
            "answered_cells": answered,
            "no_answer_pct": round(no_answer / total_cells * 100, 1) if total_cells else 0.0,
        },
    }
