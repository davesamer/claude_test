"""Kommandozeile fuer Prüfstand.

  python -m pruefstand suite      -- Testsuite anzeigen / exportieren
  python -m pruefstand run        -- Benchmark laufen lassen und Bericht bauen
  python -m pruefstand grade      -- gespeicherte Antworten neu bewerten
  python -m pruefstand quote      -- Ground Truth fuer eine Anfrage ausrechnen
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .grading import grade_all
from .models import CATEGORIES, dumps
from .pricing import PricingError, Stay, quote
from .providers import build_provider
from .report import write_reports
from .runner import load_answers, new_run_id, run_suite
from .stats import aggregate
from .suite import build_suite, load_profiles

DEFAULT_CONFIG = Path("config/providers.json")


def _pct(x: float) -> str:
    return f"{x:.1f}".replace(".", ",") + " %"


def _load_cases(args) -> tuple[list, list]:
    profiles = load_profiles(args.profiles)
    cats = set(args.categories.split(",")) if args.categories else None
    if cats:
        unknown = cats - set(CATEGORIES)
        if unknown:
            raise SystemExit(f"unbekannte Kategorien: {', '.join(sorted(unknown))}\n"
                             f"bekannt: {', '.join(CATEGORIES)}")
    cases = build_suite(profiles, categories=cats, limit=args.limit)
    return profiles, cases


def cmd_suite(args) -> int:
    profiles, cases = _load_cases(args)
    if args.out:
        Path(args.out).write_text(
            "\n".join(dumps(c.to_dict()) for c in cases) + "\n", encoding="utf-8")
        print(f"{len(cases)} Testfälle -> {args.out}")
        return 0
    from collections import Counter
    print(f"{len(profiles)} Betriebe, {len(cases)} Testfälle")
    for cat, n in Counter(c.category for c in cases).most_common():
        print(f"  {CATEGORIES.get(cat, cat):42s} {n:4d}")
    if args.show:
        print()
        for c in cases[:args.show]:
            print(f"[{c.category}] {c.question}")
            for a in c.assertions:
                val = f" = {a.value}" if a.value is not None else ""
                print(f"    - {a.severity:8s} {a.label}{val}")
            print()
    return 0


def cmd_run(args) -> int:
    profiles, cases = _load_cases(args)
    cfg_path = Path(args.config)
    if not cfg_path.exists():
        raise SystemExit(f"Konfiguration fehlt: {cfg_path}")
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    providers = [build_provider(p, profiles) for p in cfg["providers"]
                 if p.get("enabled", True)]
    if not providers:
        raise SystemExit("keine aktiven Provider in der Konfiguration")

    run_id = args.run_id or new_run_id()
    out_dir = Path(args.out_dir)
    runs_dir = out_dir / "runs"
    runs_dir.mkdir(parents=True, exist_ok=True)
    raw = runs_dir / f"answers-{run_id}.jsonl"

    total = len(cases) * len(providers) * args.repetitions
    print(f"Lauf {run_id}: {len(cases)} Testfälle x {len(providers)} Plattformen "
          f"x {args.repetitions} Wiederholungen = {total} Antworten")

    def progress(done: int, n: int) -> None:
        print(f"\r  {done}/{n} Antworten", end="", file=sys.stderr, flush=True)

    answers = run_suite(cases, providers, repetitions=args.repetitions,
                        workers=args.workers, out_path=raw, progress=progress)
    print(file=sys.stderr)

    errs = sum(1 for a in answers if a.error)
    if errs:
        print(f"  {errs} technische Fehler (siehe {raw})")

    grades = grade_all(cases, answers)
    rep = aggregate(cases, grades)
    synthetic = all("SYNTHETISCH" in p.source.upper() for p in profiles)
    paths = write_reports(out_dir, run_id, rep, grades, cases, profiles, synthetic)

    print()
    p, lo, hi = rep.overall.error_rate
    print(f"Fehlerquote gesamt: {_pct(p)}  (95 %-KI {_pct(lo)} – {_pct(hi)})")
    for name, b in sorted(rep.providers.items(), key=lambda kv: kv[1].error_rate[0]):
        p, lo, hi = b.error_rate
        print(f"  {name:22s} {_pct(p):>8s}  KI {_pct(lo):>7s} – {_pct(hi):<8s} "
              f"kritisch {b.severity_counts.get('critical', 0):4d}  "
              f"keine Angabe {_pct(b.refusal_rate):>7s}  "
              f"instabil {_pct(rep.flakiness(name)):>7s}")
    print()
    for k in __import__("pruefstand.report", fromlist=["x"]).evaluate_kill_criteria(rep):
        print(f"  [{k['status']:8s}] {k['label']}: {k['verdict']}")
    print()
    print(f"Bericht:   {paths['html']}")
    print(f"Markdown:  {paths['markdown']}")
    print(f"Kennzahlen:{paths['json']}")
    print(f"Rohdaten:  {raw}")
    return 0


def cmd_grade(args) -> int:
    profiles, cases = _load_cases(args)
    answers = load_answers(Path(args.answers))
    grades = grade_all(cases, answers)
    rep = aggregate(cases, grades)
    run_id = args.run_id or Path(args.answers).stem.replace("answers-", "")
    synthetic = all("SYNTHETISCH" in p.source.upper() for p in profiles)
    paths = write_reports(Path(args.out_dir), run_id, rep, grades, cases, profiles,
                          synthetic)
    p, lo, hi = rep.overall.error_rate
    print(f"{len(answers)} Antworten neu bewertet: {_pct(p)} "
          f"(95 %-KI {_pct(lo)} – {_pct(hi)})")
    print(f"Bericht: {paths['html']}")
    return 0


def cmd_quote(args) -> int:
    profiles = {p.id: p for p in load_profiles(args.profiles)}
    prop = profiles.get(args.property)
    if prop is None:
        raise SystemExit(f"unbekannter Betrieb: {args.property}\n"
                         f"bekannt: {', '.join(profiles)}")
    ages = tuple(int(a) for a in args.children.split(",") if a.strip()) if args.children else ()
    try:
        q = quote(prop, Stay(prop.id, args.arrival, args.nights, args.adults, ages,
                             room=args.room, board=args.board, pets=args.pets))
    except PricingError as exc:
        print(f"nicht buchbar: {exc}")
        return 1
    print(f"{prop.name}")
    print(f"  {q.room_name} · {q.season} · {q.nights} Nächte · {q.guests} Personen")
    print(f"  Mindestaufenthalt: {q.min_nights} Nächte")
    print(f"  Unterkunft        {q.lodging_total_eur:10.2f} EUR")
    if q.board_surcharge_eur:
        print(f"  Verpflegung       {q.board_surcharge_eur:10.2f} EUR")
    if q.pet_fee_eur:
        print(f"  Haustier          {q.pet_fee_eur:10.2f} EUR")
    print(f"  Ortstaxe          {q.city_tax_eur:10.2f} EUR")
    print(f"  Gesamt            {q.total_eur:10.2f} EUR")
    if args.lines:
        print()
        for ln in q.lines:
            print("   ", dumps(ln))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="pruefstand",
        description="Prüfstand – Benchmark für die Korrektheit touristischer KI-Agenten")
    ap.add_argument("--profiles", default="data/profiles",
                    help="Verzeichnis mit Faktenprofilen (Standard: data/profiles)")
    ap.add_argument("--categories", help="nur diese Kategorien, kommagetrennt")
    ap.add_argument("--limit", type=int, help="höchstens so viele Testfälle")
    sub = ap.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("suite", help="Testsuite anzeigen oder exportieren")
    s.add_argument("--show", type=int, default=0, help="so viele Testfälle ausgeben")
    s.add_argument("--out", help="Testsuite als JSONL schreiben")
    s.set_defaults(func=cmd_suite)

    r = sub.add_parser("run", help="Benchmark laufen lassen")
    r.add_argument("--config", default=str(DEFAULT_CONFIG))
    r.add_argument("--repetitions", type=int, default=5)
    r.add_argument("--workers", type=int, default=4)
    r.add_argument("--out-dir", default="out")
    r.add_argument("--run-id")
    r.set_defaults(func=cmd_run)

    g = sub.add_parser("grade", help="gespeicherte Antworten neu bewerten")
    g.add_argument("answers", help="Pfad zu answers-<run>.jsonl")
    g.add_argument("--out-dir", default="out")
    g.add_argument("--run-id")
    g.set_defaults(func=cmd_grade)

    q = sub.add_parser("quote", help="Ground Truth für eine Anfrage berechnen")
    q.add_argument("property")
    q.add_argument("arrival", help="Anreisedatum ISO, z. B. 2027-02-13")
    q.add_argument("nights", type=int)
    q.add_argument("--adults", type=int, default=2)
    q.add_argument("--children", help="Alter kommagetrennt, z. B. 6,10")
    q.add_argument("--room")
    q.add_argument("--board", choices=["breakfast", "halfboard", "fullboard", "room_only"])
    q.add_argument("--pets", type=int, default=0)
    q.add_argument("--lines", action="store_true", help="Einzelpositionen zeigen")
    q.set_defaults(func=cmd_quote)

    args = ap.parse_args(argv)
    return args.func(args)
