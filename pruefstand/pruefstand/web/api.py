"""Anwendungslogik hinter der Website - reine Funktionen, die Dicts liefern.

Drei Endpunkte, drei User-Stories:
  check()     Story 1: kostenloser Widerspruchs-Check
  verify()    Story 2: Korrektheit gegen die eigenen Eckdaten
  platform()  Story 3: Fehlerreport für den Betreiber eines Agenten
"""

from __future__ import annotations

import json
import re
from collections import defaultdict
from pathlib import Path
from typing import Any

from ..grading import grade_all
from ..models import CATEGORIES, Property, TestCase
from ..providers import build_provider
from ..providers.base import Provider
from ..runner import run_suite
from ..stats import aggregate
from ..suite import build_suite, load_profiles
from .consistency import FREE_QUESTIONS, analyse
from .quickfacts import FIELDS, QuickFactsError, build_property


class ApiError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


class Engine:
    """Haelt Profile und Provider; kapselt, ob echt oder simuliert gemessen wird."""

    def __init__(self, profiles_dir: Path, config_path: Path):
        self.profiles = load_profiles(profiles_dir)
        cfg = json.loads(Path(config_path).read_text(encoding="utf-8"))
        self._cfgs = [p for p in cfg["providers"] if p.get("enabled", True)]
        if not self._cfgs:
            raise ApiError("keine aktiven Plattformen konfiguriert", 500)
        self.simulated = all(p.get("kind") == "mock" for p in self._cfgs)

    def providers(self, extra: list[Property] | None = None) -> list[Provider]:
        known = self.profiles + list(extra or [])
        return [build_provider(c, known) for c in self._cfgs]

    @property
    def platform_names(self) -> list[str]:
        return [c.get("name", c.get("kind", "?")) for c in self._cfgs]

    def profile(self, pid: str) -> Property | None:
        return next((p for p in self.profiles if p.id == pid), None)


def _meta(engine: Engine) -> dict[str, Any]:
    return {
        "simulated": engine.simulated,
        "platforms": engine.platform_names,
        "notice": (
            "Demo-Modus: Die geprüften Plattformen sind simulierte Agenten, keine "
            "realen Produkte. Die Betriebe sind frei erfunden. Mit hinterlegten "
            "API-Schlüsseln prüft dieselbe Oberfläche echte Assistenten."
            if engine.simulated else
            "Die Antworten stammen aus echten Abfragen der genannten Plattformen."
        ),
    }


# --------------------------------------------------------------------------
# Story 1: kostenloser Check
# --------------------------------------------------------------------------

def check(engine: Engine, name: str, region: str = "",
          repetitions: int = 1) -> dict[str, Any]:
    name = (name or "").strip()
    if not name:
        raise ApiError("Bitte den Namen des Betriebs angeben.")

    prop = _match_profile(engine, name)
    if prop is None and engine.simulated:
        raise ApiError(
            "Im Demo-Modus sind nur die hinterlegten Beispielbetriebe prüfbar. "
            "Für einen Live-Check beliebiger Betriebe müssen API-Schlüssel "
            "konfiguriert sein.", 422)

    ort = f" in {region.strip()}" if region.strip() else ""
    label = prop.name if prop else name
    questions = [{**q, "text": q["text"].format(name=label, ort=ort)}
                 for q in FREE_QUESTIONS]
    cases = [TestCase(id=q["id"], property_id=prop.id if prop else "adhoc",
                      persona="gast", category=q["category"], question=q["text"],
                      assertions=()) for q in questions]

    answers = run_suite(cases, engine.providers(), repetitions=repetitions, workers=6)
    result = analyse(questions, answers)
    result["business"] = {"name": label, "region": region.strip(),
                          "known_profile": prop.id if prop else None}
    result["meta"] = _meta(engine)
    result["limits"] = {
        "headline": "Was dieser Check nicht kann",
        "text": ("Ob die genannten Angaben stimmen, weiß dieser Check nicht – er "
                 "kennt Ihre echten Daten nicht. Er zeigt nur, wo die Plattformen "
                 "einander widersprechen. Widersprechen sich vier Assistenten bei "
                 "Ihrem Preis, irren mindestens drei. Welcher, sagt Ihnen erst der "
                 "Abgleich mit Ihren Eckdaten."),
    }
    return result


def _balanced(cases: list[TestCase], limit: int) -> list[TestCase]:
    """Waehlt reihum ueber die Kategorien aus, damit nicht eine alles verdraengt.

    Ohne das bestuenden drei Viertel des Berichts aus Preisfragen, weil der
    Generator die meisten Faelle dort bildet.
    """
    if limit <= 0 or len(cases) <= limit:
        return cases
    buckets: dict[str, list[TestCase]] = defaultdict(list)
    for c in cases:
        buckets[c.category].append(c)
    # Obergrenze je Kategorie, sonst fuellen die vielen Preisfaelle alle
    # Restplaetze und der Bericht zeigt nur noch Preise.
    cap = max(2, round(limit / len(buckets)) + 2)
    picked: list[TestCase] = []
    for i in range(cap):
        for cat in sorted(buckets):
            if i < len(buckets[cat]) and len(picked) < limit:
                picked.append(buckets[cat][i])
    return picked


def _dedupe(findings: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Ein Fehlerbild je Plattform und Kategorie, Zahlen herausnormalisiert."""
    seen: set[tuple[str, str, str]] = set()
    out: list[dict[str, Any]] = []
    for f in findings:
        shape = re.sub(r"\d[\d.,]*", "N", f["message"])
        key = (f["provider"], f["category"], shape)
        if key in seen:
            continue
        seen.add(key)
        out.append(f)
    return out


def _match_profile(engine: Engine, name: str) -> Property | None:
    needle = name.lower().strip()
    for p in engine.profiles:
        if needle == p.id or needle in p.name.lower():
            return p
    tokens = [t for t in needle.split() if len(t) > 3]
    for p in engine.profiles:
        hay = f"{p.name} {p.region}".lower()
        if tokens and all(t in hay for t in tokens):
            return p
    return None


# --------------------------------------------------------------------------
# Story 2: Korrektheit gegen die eigenen Eckdaten
# --------------------------------------------------------------------------

def verify(engine: Engine, facts: dict[str, Any], repetitions: int = 3) -> dict[str, Any]:
    try:
        prop = build_property(facts)
    except QuickFactsError as exc:
        raise ApiError(str(exc)) from None

    all_cases = build_suite([prop])
    if not all_cases:
        raise ApiError("Aus diesen Eckdaten lassen sich keine Testfälle bilden.")
    cases = _balanced(all_cases, int(facts.get("max_cases") or 28))

    answers = run_suite(cases, engine.providers(extra=[prop]),
                        repetitions=repetitions, workers=6)
    grades = grade_all(cases, answers)
    rep = aggregate(cases, grades)
    case_by_id = {c.id: c for c in cases}
    ans_by_key = {(a.case_id, a.provider, a.repetition): a for a in answers}

    findings: list[dict[str, Any]] = []
    for g in grades:
        case = case_by_id.get(g.case_id)
        if case is None:
            continue
        for f in g.findings:
            if f.severity == "minor":
                continue
            ans = ans_by_key.get((g.case_id, g.provider, g.repetition))
            findings.append({
                "provider": f.provider, "category": f.category,
                "category_label": CATEGORIES.get(f.category, f.category),
                "severity": f.severity, "message": f.message,
                "question": case.question, "expected": case.note,
                "answer": (ans.text if ans else ""), "excerpt": f.excerpt,
                "repetition": f.repetition + 1,
            })
    order = {"critical": 0, "major": 1}
    findings.sort(key=lambda f: (order.get(f["severity"], 9), f["category"]))

    unique = _dedupe(findings)

    per_cat = {
        cat: {"label": b.label, "error_rate_pct": b.error_rate[0],
              "ci95": list(b.error_rate[1:]), "answers": b.answers, "failed": b.failed}
        for cat, b in rep.categories.items()
    }
    per_platform = {
        name: {"error_rate_pct": b.error_rate[0], "ci95": list(b.error_rate[1:]),
               "critical": b.severity_counts.get("critical", 0),
               "refusal_pct": b.refusal_rate, "answers": b.answers}
        for name, b in rep.providers.items()
    }

    p, lo, hi = rep.overall.error_rate
    return {
        "business": {"name": prop.name, "region": prop.region},
        "summary": {
            "cases": len(cases), "answers": rep.overall.answers,
            "repetitions": repetitions,
            "error_rate_pct": p, "ci95": [lo, hi],
            "critical": rep.overall.severity_counts.get("critical", 0),
            "refusal_pct": rep.overall.refusal_rate,
        },
        "by_category": per_cat,
        "by_platform": per_platform,
        "findings": unique[:12],
        "findings_total": len(findings),
        "meta": _meta(engine),
    }


# --------------------------------------------------------------------------
# Story 3: Fehlerreport für den Plattformbetreiber
# --------------------------------------------------------------------------

def platform_report(engine: Engine, platform: str, repetitions: int = 3,
                    limit: int | None = 60) -> dict[str, Any]:
    if platform not in engine.platform_names:
        raise ApiError(f"unbekannte Plattform: {platform}", 404)

    cases = build_suite(engine.profiles, limit=limit)
    answers = run_suite(cases, engine.providers(), repetitions=repetitions, workers=8)
    grades = grade_all(cases, answers)
    rep = aggregate(cases, grades)
    case_by_id = {c.id: c for c in cases}
    ans_by_key = {(a.case_id, a.provider, a.repetition): a for a in answers}

    own = rep.providers.get(platform)
    if own is None:
        raise ApiError(f"keine Daten für {platform}", 404)

    others = [b for n, b in rep.providers.items() if n != platform]
    market = (round(sum(b.failed for b in others) / max(1, sum(b.answers for b in others))
                    * 100, 1) if others else 0.0)

    cats = []
    for cat, b in sorted(rep.categories.items(), key=lambda kv: -kv[1].error_rate[0]):
        cell = rep.provider_category.get((platform, cat))
        if not cell or not cell.answers:
            continue
        other_cells = [c for (n, cc), c in rep.provider_category.items()
                       if cc == cat and n != platform]
        other_rate = (round(sum(c.failed for c in other_cells) /
                            max(1, sum(c.answers for c in other_cells)) * 100, 1)
                      if other_cells else 0.0)
        cats.append({"category": cat, "label": b.label,
                     "error_rate_pct": cell.error_rate[0],
                     "ci95": list(cell.error_rate[1:]),
                     "answers": cell.answers, "failed": cell.failed,
                     "market_pct": other_rate})

    per_property: dict[str, dict[str, int]] = defaultdict(lambda: {"answers": 0, "failed": 0})
    incidents: list[dict[str, Any]] = []
    for g in grades:
        if g.provider != platform:
            continue
        case = case_by_id.get(g.case_id)
        if case is None:
            continue
        bucket = per_property[case.property_id]
        bucket["answers"] += 1
        if not g.passed:
            bucket["failed"] += 1
        for f in g.findings:
            if f.severity != "critical":
                continue
            ans = ans_by_key.get((g.case_id, g.provider, g.repetition))
            incidents.append({
                "property": case.property_id, "category": f.category,
                "category_label": CATEGORIES.get(f.category, f.category),
                "question": case.question, "expected": case.note,
                "message": f.message, "answer": (ans.text if ans else ""),
                "repetition": f.repetition + 1,
            })

    # Derselbe Fehler in mehreren Wiederholungen ist EIN Vorfall, der mehrfach
    # auftrat - sonst fuellt eine einzige kaputte Frage den ganzen Report.
    merged: dict[tuple[str, str, str], dict[str, Any]] = {}
    for inc in incidents:
        key = (inc["property"], inc["category"],
               re.sub(r"\d[\d.,]*", "N", inc["message"]))
        if key in merged:
            merged[key]["occurrences"] += 1
            continue
        inc["occurrences"] = 1
        merged[key] = inc
    incidents = sorted(merged.values(), key=lambda i: -i["occurrences"])

    props = [{"id": pid,
              "name": next((p.name for p in engine.profiles if p.id == pid), pid),
              "error_rate_pct": round(v["failed"] / v["answers"] * 100, 1)
              if v["answers"] else 0.0,
              "answers": v["answers"]}
             for pid, v in per_property.items()]
    props.sort(key=lambda d: -d["error_rate_pct"])

    p, lo, hi = own.error_rate
    return {
        "platform": platform,
        "summary": {
            "error_rate_pct": p, "ci95": [lo, hi], "market_pct": market,
            "critical": own.severity_counts.get("critical", 0),
            "refusal_pct": own.refusal_rate,
            "flakiness_pct": rep.flakiness(platform),
            "answers": own.answers, "cases": len(cases), "repetitions": repetitions,
            "properties": len(props),
        },
        "by_category": cats,
        "by_property": props,
        "incidents": incidents[:20],
        "peers": [{"name": n, "error_rate_pct": b.error_rate[0]}
                  for n, b in sorted(rep.providers.items(),
                                     key=lambda kv: kv[1].error_rate[0])],
        "meta": _meta(engine),
    }


def form_schema() -> dict[str, Any]:
    return {"fields": FIELDS}
