"""Statistik: Fehlerquoten mit Konfidenzintervall und Antwort-Streuung.

Ein Einzelscreenshot ist kein Messwert. Darum: mehrere Wiederholungen je
Testfall, Wilson-Konfidenzintervall statt nackter Prozentzahl, und eine
eigene Kennzahl fuer Instabilitaet (gleiche Frage, unterschiedliches Urteil).
"""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Iterable

from .models import CATEGORIES, Grade, TestCase


def wilson(successes: int, n: int, z: float = 1.96) -> tuple[float, float, float]:
    """Punktschaetzer und Wilson-Intervall (Anteil in Prozent)."""
    if n == 0:
        return 0.0, 0.0, 0.0
    p = successes / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    margin = (z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))) / denom
    return (round(p * 100, 1), round(max(0.0, centre - margin) * 100, 1),
            round(min(1.0, centre + margin) * 100, 1))


@dataclass
class Bucket:
    label: str
    answers: int = 0
    failed: int = 0
    refused: int = 0
    severity_counts: dict[str, int] = field(default_factory=lambda: defaultdict(int))

    @property
    def error_rate(self) -> tuple[float, float, float]:
        return wilson(self.failed, self.answers)

    @property
    def refusal_rate(self) -> float:
        return round(self.refused / self.answers * 100, 1) if self.answers else 0.0


def _unstable(grades_for_case: list[Grade]) -> bool:
    """Gleiche Frage, unterschiedliches Ergebnis ueber die Wiederholungen."""
    verdicts = {g.passed for g in grades_for_case}
    return len(verdicts) > 1


@dataclass
class Report:
    providers: dict[str, Bucket] = field(default_factory=dict)
    categories: dict[str, Bucket] = field(default_factory=dict)
    provider_category: dict[tuple[str, str], Bucket] = field(default_factory=dict)
    overall: Bucket = field(default_factory=lambda: Bucket("gesamt"))
    unstable_cases: dict[str, int] = field(default_factory=lambda: defaultdict(int))
    cases_per_provider: dict[str, int] = field(default_factory=lambda: defaultdict(int))
    repetitions: int = 1

    def flakiness(self, provider: str) -> float:
        total = self.cases_per_provider.get(provider, 0)
        if not total:
            return 0.0
        return round(self.unstable_cases.get(provider, 0) / total * 100, 1)


def aggregate(cases: Iterable[TestCase], grades: Iterable[Grade]) -> Report:
    cases = list(cases)
    grades = list(grades)
    case_by_id = {c.id: c for c in cases}
    rep = Report()
    rep.repetitions = max((g.repetition for g in grades), default=0) + 1

    per_case: dict[tuple[str, str], list[Grade]] = defaultdict(list)

    for g in grades:
        case = case_by_id.get(g.case_id)
        if case is None:
            continue
        cat = case.category
        per_case[(g.provider, g.case_id)].append(g)

        for bucket in (
            rep.providers.setdefault(g.provider, Bucket(g.provider)),
            rep.categories.setdefault(cat, Bucket(CATEGORIES.get(cat, cat))),
            rep.provider_category.setdefault(
                (g.provider, cat), Bucket(f"{g.provider}/{cat}")),
            rep.overall,
        ):
            bucket.answers += 1
            if not g.passed:
                bucket.failed += 1
            if g.refused:
                bucket.refused += 1
            for f in g.findings:
                bucket.severity_counts[f.severity] += 1

    for (provider, _case_id), gs in per_case.items():
        rep.cases_per_provider[provider] += 1
        if _unstable(gs):
            rep.unstable_cases[provider] += 1

    return rep


def top_findings(grades: Iterable[Grade], limit: int = 15) -> list[tuple[str, int, str]]:
    """Haeufigste Fehlerbilder: (Nachricht ohne Zahlen, Anzahl, Schweregrad)."""
    import re
    counter: dict[tuple[str, str], int] = defaultdict(int)
    for g in grades:
        for f in g.findings:
            key = re.sub(r"\d[\d.,]*", "N", f.message.split(":")[0])
            counter[(key, f.severity)] += 1
    ranked = sorted(counter.items(), key=lambda kv: -kv[1])[:limit]
    return [(k[0], n, k[1]) for k, n in ranked]
