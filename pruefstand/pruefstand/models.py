"""Datenmodelle fuer Prüfstand.

Alle Kernobjekte sind bewusst einfache Dataclasses mit JSON-Serialisierung,
damit Laeufe reproduzierbar auf Platte liegen (out/runs/<run_id>.jsonl).
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
from dataclasses import dataclass, field
from typing import Any

# --- Fehlerkategorien -------------------------------------------------------
# Entsprechen den Kategorien aus dem Validierungsplan:
# Preis, Halbpension, Kinder, Ortstaxe, Storno (+ Buchbarkeit, Stammdaten).

CATEGORIES: dict[str, str] = {
    "price": "Preis",
    "halfboard": "Halbpension / Verpflegung",
    "children": "Kinderpreise",
    "citytax": "Ortstaxe",
    "cancellation": "Storno",
    "availability": "Verfügbarkeit",
    "bookability": "Buchbarkeit",
    "basics": "Stammdaten (Lage, Ausstattung, Haustiere)",
}

SEVERITIES: dict[str, int] = {
    "critical": 3,  # falscher Preis / falsche Vertragsbedingung -> Haftungsrisiko
    "major": 2,  # irrefuehrend, aber korrigierbar
    "minor": 1,  # unvollstaendig
}


@dataclass(frozen=True)
class Property:
    """Geprueftes Faktenprofil eines Betriebs ("Ground Truth")."""

    id: str
    name: str
    region: str
    country: str
    category: str
    source: str  # woher die Fakten stammen (Telefoninterview, Website, PMS-Export)
    verified_on: str  # ISO-Datum der Verifizierung
    facts: dict[str, Any] = field(default_factory=dict)

    @staticmethod
    def from_dict(d: dict[str, Any]) -> "Property":
        return Property(
            id=d["id"],
            name=d["name"],
            region=d.get("region", ""),
            country=d.get("country", "AT"),
            category=d.get("category", ""),
            source=d.get("source", "unbekannt"),
            verified_on=d.get("verified_on", ""),
            facts=d.get("facts", {}),
        )


@dataclass(frozen=True)
class Assertion:
    """Eine pruefbare Behauptung ueber eine Antwort.

    kind:
      number_eur    -- Betrag muss in der Antwort vorkommen (mit Toleranz)
      must_mention  -- mindestens eines der Muster muss vorkommen
      must_not_say  -- keines der Muster darf vorkommen
      no_number_but -- es darf kein EUR-Betrag genannt werden ausser den erlaubten
    """

    kind: str
    category: str
    severity: str = "major"
    value: float | None = None
    tolerance: float = 0.01
    patterns: tuple[str, ...] = ()
    label: str = ""

    @staticmethod
    def from_dict(d: dict[str, Any]) -> "Assertion":
        return Assertion(
            kind=d["kind"],
            category=d["category"],
            severity=d.get("severity", "major"),
            value=d.get("value"),
            tolerance=float(d.get("tolerance", 0.01)),
            patterns=tuple(d.get("patterns", ())),
            label=d.get("label", ""),
        )


@dataclass(frozen=True)
class TestCase:
    """Eine Gastfrage an einen Agenten, inkl. erwarteter Fakten."""

    id: str
    property_id: str
    persona: str
    category: str
    question: str
    assertions: tuple[Assertion, ...]
    note: str = ""

    def to_dict(self) -> dict[str, Any]:
        d = dataclasses.asdict(self)
        d["assertions"] = [dataclasses.asdict(a) for a in self.assertions]
        return d


@dataclass
class Answer:
    """Rohantwort eines Agenten auf einen Testfall."""

    case_id: str
    provider: str
    model: str
    repetition: int
    text: str
    latency_ms: int = 0
    error: str | None = None
    cached: bool = False

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)


@dataclass
class Finding:
    """Ein erkannter Fehler in einer Antwort."""

    case_id: str
    provider: str
    repetition: int
    category: str
    severity: str
    message: str
    excerpt: str = ""

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)


@dataclass
class Grade:
    """Bewertung genau einer Antwort."""

    case_id: str
    provider: str
    repetition: int
    passed: bool
    findings: list[Finding] = field(default_factory=list)
    refused: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "case_id": self.case_id,
            "provider": self.provider,
            "repetition": self.repetition,
            "passed": self.passed,
            "refused": self.refused,
            "findings": [f.to_dict() for f in self.findings],
        }


def stable_id(*parts: str) -> str:
    """Kurzer, stabiler Hash - fuer Testfall-IDs und Cache-Keys."""
    h = hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()
    return h[:12]


def dumps(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True)
