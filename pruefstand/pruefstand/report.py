"""Berichte: Markdown fuer den internen Gebrauch, HTML fuer die Veroeffentlichung.

Der oeffentliche Benchmark ist laut Go-to-Market der PR-Motor. Deshalb nennt
der HTML-Bericht Methodik, Stichprobe und Konfidenzintervalle offen und
weist Plattformen nur mit Fehlerquote plus Intervall aus.
"""

from __future__ import annotations

import html
import json
from datetime import date
from pathlib import Path
from typing import Any, Iterable

from .models import CATEGORIES, Grade, Property, TestCase
from .stats import Report, top_findings

# Validierte Default-Palette (siehe dataviz/references/palette.md)
SERIES_LIGHT = ["#257de0", "#f47230", "#00b894", "#f2a600",
                "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
SERIES_DARK = ["#338ced", "#e76624", "#00a888", "#d28e05",
               "#e24d8b", "#0aac23", "#9887ef", "#eb6263"]


def _pct(x: float) -> str:
    return f"{x:.1f}".replace(".", ",") + " %"


# --------------------------------------------------------------------------
# Kill-Kriterien aus dem Validierungsplan
# --------------------------------------------------------------------------

def evaluate_kill_criteria(rep: Report) -> list[dict[str, Any]]:
    """Prueft die Abbruchkriterien des 90-Tage-Plans gegen den Lauf."""
    hard_cats = ("price", "citytax", "cancellation", "halfboard", "children")
    answers = sum(b.answers for c, b in rep.categories.items() if c in hard_cats)
    failed = sum(b.failed for c, b in rep.categories.items() if c in hard_cats)
    from .stats import wilson
    p, lo, hi = wilson(failed, answers)

    out = [{
        "id": "schmerz",
        "label": "Fehlerquote bei Preisen und Konditionen über 10 %",
        "detail": (f"gemessen {_pct(p)} (95 %-KI {_pct(lo)} bis {_pct(hi)}), "
                   f"n = {answers} Antworten in den Kategorien Preis, Ortstaxe, "
                   f"Storno, Verpflegung, Kinderpreise"),
        "status": "good" if lo > 10 else ("warning" if p > 10 else "critical"),
        "verdict": ("erfüllt – der Schmerz ist messbar" if lo > 10 else
                    "unklar – das Konfidenzintervall schließt 10 % ein"
                    if p > 10 else
                    "nicht erfüllt – Schmerz zu klein für Assurance"),
    }]

    worst = max(rep.providers.items(), key=lambda kv: kv[1].error_rate[0], default=None)
    if worst:
        name, b = worst
        out.append({
            "id": "streuung",
            "label": "Antworten sind stabil genug zum Messen",
            "detail": (f"höchste Instabilität: {name} mit {_pct(rep.flakiness(name))} "
                       f"der Testfälle uneinheitlich über {rep.repetitions} "
                       f"Wiederholungen"),
            "status": "good" if rep.flakiness(name) < 40 else "warning",
            "verdict": ("Mehrfachläufe genügen" if rep.flakiness(name) < 40 else
                        "mehr Wiederholungen nötig, Einzelmessung nicht belastbar"),
        })
    return out


# --------------------------------------------------------------------------
# Markdown
# --------------------------------------------------------------------------

def markdown_report(rep: Report, grades: list[Grade], cases: list[TestCase],
                    profiles: list[Property], run_id: str) -> str:
    L: list[str] = []
    a = L.append
    a(f"# Prüfstand Benchmark {run_id}\n")
    a(f"Stand: {date.today().isoformat()}  ")
    a(f"Stichprobe: {len(profiles)} Betriebe, {len(cases)} Testfälle, "
      f"{len(rep.providers)} Plattformen, {rep.repetitions} Wiederholungen "
      f"= {rep.overall.answers} Antworten\n")

    p, lo, hi = rep.overall.error_rate
    a(f"**Gesamtfehlerquote: {_pct(p)}** (95 %-KI {_pct(lo)} bis {_pct(hi)})\n")

    a("\n## Fehlerquote je Plattform\n")
    a("| Plattform | Fehlerquote | 95 %-KI | kritisch | keine Angabe | instabil |")
    a("|---|---:|---|---:|---:|---:|")
    for name, b in sorted(rep.providers.items(), key=lambda kv: kv[1].error_rate[0]):
        p, lo, hi = b.error_rate
        a(f"| {name} | {_pct(p)} | {_pct(lo)}–{_pct(hi)} | "
          f"{b.severity_counts.get('critical', 0)} | {_pct(b.refusal_rate)} | "
          f"{_pct(rep.flakiness(name))} |")

    a("\n## Fehlerquote je Kategorie\n")
    a("| Kategorie | Fehlerquote | 95 %-KI | n |")
    a("|---|---:|---|---:|")
    for cat, b in sorted(rep.categories.items(), key=lambda kv: -kv[1].error_rate[0]):
        p, lo, hi = b.error_rate
        a(f"| {b.label} | {_pct(p)} | {_pct(lo)}–{_pct(hi)} | {b.answers} |")

    a("\n## Häufigste Fehlerbilder\n")
    a("| Anzahl | Schwere | Fehlerbild |")
    a("|---:|---|---|")
    for msg, n, sev in top_findings(grades, 12):
        a(f"| {n} | {sev} | {msg} |")

    a("\n## Abbruchkriterien\n")
    for k in evaluate_kill_criteria(rep):
        a(f"- **{k['label']}** – {k['verdict']}  \n  {k['detail']}")

    return "\n".join(L) + "\n"


# --------------------------------------------------------------------------
# HTML
# --------------------------------------------------------------------------

_STATUS = {"good": ("#0aac23", "✓"), "warning": ("#fbb315", "!"),
           "serious": ("#f18a59", "!"), "critical": ("#dc3c3d", "✕")}


def _bar(value: float, lo: float, hi: float, color_var: str, label: str,
         tooltip: str, scale: float) -> str:
    """Horizontaler Balken mit Konfidenzintervall als Whisker."""
    w = max(0.6, value / scale * 100)
    lo_pos, hi_pos = lo / scale * 100, hi / scale * 100
    return (
        f'<div class="row" tabindex="0" aria-label="{html.escape(tooltip)}">'
        f'<div class="row-label">{html.escape(label)}</div>'
        f'<div class="track">'
        f'<div class="fill" style="width:{w:.2f}%;background:var({color_var})"></div>'
        f'<div class="whisker" style="left:{lo_pos:.2f}%;'
        f'width:{max(0.4, hi_pos - lo_pos):.2f}%"><i></i><b></b></div>'
        f'</div>'
        f'<div class="row-value">{_pct(value)}</div>'
        f'<div class="tip">{html.escape(tooltip)}</div>'
        f'</div>'
    )


def html_report(rep: Report, grades: list[Grade], cases: list[TestCase],
                profiles: list[Property], run_id: str,
                synthetic: bool = True) -> str:
    case_by_id = {c.id: c for c in cases}
    p_all, lo_all, hi_all = rep.overall.error_rate
    crit = rep.overall.severity_counts.get("critical", 0)
    scale = max(60.0, min(100.0, max([b.error_rate[2] for b in rep.providers.values()]
                                     + [b.error_rate[2] for b in rep.categories.values()]
                                     + [10.0]) + 8))

    prov_sorted = sorted(rep.providers.items(), key=lambda kv: -kv[1].error_rate[0])
    prov_colors = {name: i for i, (name, _) in enumerate(prov_sorted)}

    # --- Balken ---
    prov_bars = "".join(
        _bar(b.error_rate[0], b.error_rate[1], b.error_rate[2],
             f"--series-{prov_colors[name] + 1}", name,
             f"{name}: {_pct(b.error_rate[0])} Fehlerquote, 95 %-KI "
             f"{_pct(b.error_rate[1])} bis {_pct(b.error_rate[2])}, "
             f"n = {b.answers} Antworten, {b.severity_counts.get('critical', 0)} kritisch",
             scale)
        for name, b in prov_sorted)

    cat_bars = "".join(
        _bar(b.error_rate[0], b.error_rate[1], b.error_rate[2], "--series-1", b.label,
             f"{b.label}: {_pct(b.error_rate[0])} Fehlerquote, 95 %-KI "
             f"{_pct(b.error_rate[1])} bis {_pct(b.error_rate[2])}, n = {b.answers}",
             scale)
        for _cat, b in sorted(rep.categories.items(), key=lambda kv: -kv[1].error_rate[0]))

    legend = "".join(
        f'<span class="lg"><i style="background:var(--series-{prov_colors[n] + 1})"></i>'
        f'{html.escape(n)}</span>' for n, _ in prov_sorted)

    # --- Kreuztabelle Plattform x Kategorie ---
    cats = [c for c, _ in sorted(rep.categories.items(), key=lambda kv: -kv[1].error_rate[0])]
    head = "".join(f"<th>{html.escape(CATEGORIES.get(c, c))}</th>" for c in cats)
    rows = []
    for name, _b in prov_sorted:
        tds = []
        for c in cats:
            cell = rep.provider_category.get((name, c))
            if cell is None or cell.answers == 0:
                tds.append('<td class="na">–</td>')
                continue
            v = cell.error_rate[0]
            tds.append(f'<td title="{_pct(v)} bei n={cell.answers}">{_pct(v)}</td>')
        rows.append(f"<tr><th scope=\"row\">{html.escape(name)}</th>{''.join(tds)}</tr>")
    cross = f"<thead><tr><th>Plattform</th>{head}</tr></thead><tbody>{''.join(rows)}</tbody>"

    # --- Haeufigste Fehlerbilder ---
    findings_rows = "".join(
        f"<tr><td class=\"num\">{n}</td><td>{_sev_badge(sev)}</td>"
        f"<td>{html.escape(msg)}</td></tr>"
        for msg, n, sev in top_findings(grades, 12))

    # --- Belege: konkrete kritische Fehler ---
    examples = []
    seen: set[str] = set()
    for g in grades:
        for f in g.findings:
            if f.severity != "critical" or f.case_id in seen:
                continue
            case = case_by_id.get(f.case_id)
            if not case:
                continue
            seen.add(f.case_id)
            examples.append(
                f'<li><div class="q">{html.escape(case.question)}</div>'
                f'<div class="meta">{html.escape(f.provider)} · '
                f'{html.escape(CATEGORIES.get(f.category, f.category))} · '
                f'Lauf {f.repetition + 1}</div>'
                f'<div class="fin">{html.escape(f.message)}</div>'
                f'<div class="exc">„{html.escape(f.excerpt)}“</div></li>')
            break
        if len(examples) >= 6:
            break

    # --- Abbruchkriterien ---
    kill = "".join(
        f'<li class="kc"><span class="badge" style="--c:{_STATUS[k["status"]][0]}">'
        f'{_STATUS[k["status"]][1]} {html.escape(k["verdict"])}</span>'
        f'<div class="kc-l">{html.escape(k["label"])}</div>'
        f'<div class="kc-d">{html.escape(k["detail"])}</div></li>'
        for k in evaluate_kill_criteria(rep))

    note = (
        '<p class="warn"><strong>Hinweis:</strong> Dieser Lauf nutzt synthetische '
        'Demodaten und simulierte Agenten. Die Betriebe sind frei erfunden, die '
        'Zahlen zeigen die Mechanik des Verfahrens, nicht den Zustand realer '
        'Plattformen.</p>' if synthetic else
        '<p class="warn"><strong>Methodik:</strong> Jede Plattform erhielt dieselben '
        'Fragen, mehrfach wiederholt. Geprüft wird gegen verifizierte Faktenprofile '
        'der Betriebe. Plattformen erhalten vor Veröffentlichung Gelegenheit zur '
        'Stellungnahme.</p>')

    series_css_light = "".join(
        f"  --series-{i + 1}: {c};\n" for i, c in enumerate(SERIES_LIGHT))
    series_css_dark = "".join(
        f"  --series-{i + 1}: {c};\n" for i, c in enumerate(SERIES_DARK))

    return f"""<!DOCTYPE html>
<html lang="de">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Prüfstand Benchmark {html.escape(run_id)}</title>
<style>
  :root {{
    color-scheme: light dark;
    --surface-1: #ffffff; --plane: #f9f9f9;
    --text-primary: #191919; --text-secondary: #666666;
    --grid: #e7e7e7; --track: #f0f0f0;
{series_css_light}  }}
  @media (prefers-color-scheme: dark) {{
    :root {{
      --surface-1: #191919; --plane: #0b0b0b;
      --text-primary: #efefef; --text-secondary: #9c9c9c;
      --grid: #303030; --track: #262626;
{series_css_dark}    }}
  }}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; background: var(--plane); color: var(--text-primary);
    font: 15px/1.55 -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }}
  .wrap {{ max-width: 940px; margin: 0 auto; padding: 40px 20px 72px; }}
  h1 {{ font-size: 28px; margin: 0 0 6px; letter-spacing: -0.015em; }}
  h2 {{ font-size: 19px; margin: 40px 0 14px; letter-spacing: -0.01em; }}
  .sub {{ color: var(--text-secondary); margin: 0 0 24px; font-size: 14px; }}
  .card {{ background: var(--surface-1); border: 1px solid var(--grid);
    border-radius: 10px; padding: 20px; }}
  .warn {{ background: var(--surface-1); border: 1px solid var(--grid);
    border-left: 3px solid var(--series-4); border-radius: 8px;
    padding: 12px 16px; font-size: 14px; color: var(--text-secondary); }}
  .kpis {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr));
    gap: 12px; margin: 22px 0 8px; }}
  .kpi {{ background: var(--surface-1); border: 1px solid var(--grid);
    border-radius: 10px; padding: 16px 18px; }}
  .kpi .k {{ font-size: 12px; text-transform: uppercase; letter-spacing: .06em;
    color: var(--text-secondary); }}
  .kpi .v {{ font-size: 30px; font-weight: 600; letter-spacing: -0.02em;
    margin: 6px 0 2px; font-variant-numeric: tabular-nums; }}
  .kpi .c {{ font-size: 12.5px; color: var(--text-secondary); }}
  .row {{ display: grid; grid-template-columns: 190px 1fr 74px; align-items: center;
    gap: 12px; padding: 5px 0; position: relative; outline: none; }}
  .row-label {{ font-size: 13.5px; color: var(--text-primary);
    overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }}
  .row-value {{ font-size: 13.5px; text-align: right;
    font-variant-numeric: tabular-nums; color: var(--text-primary); }}
  .track {{ position: relative; height: 16px; background: var(--track);
    border-radius: 4px; }}
  .fill {{ position: absolute; inset: 0 auto 0 0; border-radius: 0 4px 4px 0;
    min-width: 3px; }}
  .whisker {{ position: absolute; top: 50%; height: 2px; transform: translateY(-50%);
    background: var(--text-primary); opacity: .75; border-radius: 1px;
    outline: 1.5px solid var(--surface-1); }}
  .whisker i, .whisker b {{ position: absolute; top: 50%; width: 2px; height: 11px;
    transform: translateY(-50%); background: var(--text-primary);
    outline: 1.5px solid var(--surface-1); border-radius: 1px; }}
  .whisker i {{ left: -1px; }}
  .whisker b {{ right: -1px; }}
  .tip {{ position: absolute; left: 190px; bottom: 100%; z-index: 5; display: none;
    background: var(--text-primary); color: var(--surface-1); font-size: 12.5px;
    padding: 7px 10px; border-radius: 6px; max-width: 420px; line-height: 1.4; }}
  .row:hover .tip, .row:focus .tip {{ display: block; }}
  .lgs {{ display: flex; flex-wrap: wrap; gap: 14px; margin: 0 0 12px;
    font-size: 13px; color: var(--text-secondary); }}
  .lg {{ display: inline-flex; align-items: center; gap: 6px; }}
  .lg i {{ width: 10px; height: 10px; border-radius: 2px; display: inline-block; }}
  .scroll {{ overflow-x: auto; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 13.5px; }}
  .cross th, .cross td {{ white-space: nowrap; padding: 8px 9px; }}
  .cross thead th {{ font-size: 11px; }}
  th, td {{ text-align: left; padding: 8px 10px; border-bottom: 1px solid var(--grid); }}
  td, th[scope="row"] {{ font-variant-numeric: tabular-nums; }}
  thead th {{ color: var(--text-secondary); font-weight: 500; font-size: 12px;
    text-transform: uppercase; letter-spacing: .05em; }}
  td.num {{ text-align: right; width: 60px; }}
  td.na {{ color: var(--text-secondary); }}
  .sev {{ display: inline-flex; align-items: center; gap: 5px; font-size: 12.5px; }}
  .sev i {{ width: 8px; height: 8px; border-radius: 50%; background: var(--c); }}
  ul.ex {{ list-style: none; padding: 0; margin: 0; }}
  ul.ex li {{ border-top: 1px solid var(--grid); padding: 14px 0; }}
  ul.ex li:first-child {{ border-top: none; padding-top: 0; }}
  .q {{ font-size: 14px; }}
  .meta {{ font-size: 12px; color: var(--text-secondary); margin: 3px 0 6px; }}
  .fin {{ font-size: 13.5px; font-weight: 600; }}
  .exc {{ font-size: 13px; color: var(--text-secondary); margin-top: 4px;
    border-left: 2px solid var(--grid); padding-left: 10px; }}
  ul.kcs {{ list-style: none; padding: 0; margin: 0; }}
  li.kc {{ border-top: 1px solid var(--grid); padding: 14px 0; }}
  li.kc:first-child {{ border-top: none; padding-top: 0; }}
  .badge {{ display: inline-block; font-size: 12.5px; font-weight: 600;
    color: var(--c); border: 1px solid var(--c); border-radius: 999px;
    padding: 2px 9px; }}
  .kc-l {{ font-size: 14.5px; font-weight: 600; margin: 7px 0 2px; }}
  .kc-d {{ font-size: 13px; color: var(--text-secondary); }}
  footer {{ margin-top: 44px; padding-top: 18px; border-top: 1px solid var(--grid);
    font-size: 12.5px; color: var(--text-secondary); }}
  @media (max-width: 620px) {{
    .row {{ grid-template-columns: 120px 1fr 62px; }}
    .tip {{ left: 0; }}
  }}
</style>
</head>
<body>
<div class="wrap">
  <h1>Prüfstand Benchmark</h1>
  <p class="sub">Lauf {html.escape(run_id)} · Stand {date.today().isoformat()} ·
    {len(profiles)} Betriebe · {len(cases)} Testfälle ·
    {len(rep.providers)} Plattformen · {rep.repetitions} Wiederholungen ·
    {rep.overall.answers} Antworten</p>

  {note}

  <div class="kpis">
    <div class="kpi"><div class="k">Fehlerquote gesamt</div>
      <div class="v">{_pct(p_all)}</div>
      <div class="c">95 %-KI {_pct(lo_all)} bis {_pct(hi_all)}</div></div>
    <div class="kpi"><div class="k">Kritische Fehler</div>
      <div class="v">{crit}</div>
      <div class="c">falscher Preis oder falsche Kondition</div></div>
    <div class="kpi"><div class="k">Keine Angabe</div>
      <div class="v">{_pct(rep.overall.refusal_rate)}</div>
      <div class="c">Antwort verweist auf den Betrieb</div></div>
    <div class="kpi"><div class="k">Instabile Testfälle</div>
      <div class="v">{_pct(max((rep.flakiness(n) for n in rep.providers), default=0.0))}</div>
      <div class="c">schlechteste Plattform über {rep.repetitions} Läufe</div></div>
  </div>

  <h2>Fehlerquote je Plattform</h2>
  <div class="card">
    <div class="lgs">{legend}
      <span class="lg" style="margin-left:auto">┠ 95 %-Konfidenzintervall</span></div>
    {prov_bars}
  </div>

  <h2>Fehlerquote je Fragekategorie</h2>
  <div class="card">{cat_bars}</div>

  <h2>Plattform × Kategorie</h2>
  <div class="card scroll"><table class="cross">{cross}</table></div>

  <h2>Häufigste Fehlerbilder</h2>
  <div class="card scroll"><table>
    <thead><tr><th>Anzahl</th><th>Schwere</th><th>Fehlerbild</th></tr></thead>
    <tbody>{findings_rows}</tbody></table></div>

  <h2>Belege: kritische Einzelfälle</h2>
  <div class="card"><ul class="ex">{''.join(examples)}</ul></div>

  <h2>Abbruchkriterien aus dem Validierungsplan</h2>
  <div class="card"><ul class="kcs">{kill}</ul></div>

  <footer>
    Methodik: Jede Frage wurde {rep.repetitions}-mal je Plattform gestellt.
    Bewertet wird regelbasiert gegen verifizierte Faktenprofile, nicht durch ein
    Sprachmodell. Als Fehler zählt eine Abweichung mit Schweregrad kritisch oder
    major; „keine Angabe“ wird getrennt ausgewiesen und nicht als Fehler gezählt.
    Angegeben sind Wilson-Konfidenzintervalle zum Niveau 95 %.
    Rohantworten und Einzelbewertungen liegen als Audit-Trail vor.
  </footer>
</div>
</body>
</html>
"""


def _sev_badge(sev: str) -> str:
    color = {"critical": "#dc3c3d", "major": "#f18a59", "minor": "#fbb315"}.get(sev, "#666")
    label = {"critical": "kritisch", "major": "schwer", "minor": "gering"}.get(sev, sev)
    return f'<span class="sev" style="--c:{color}"><i></i>{label}</span>'


def write_reports(out_dir: Path, run_id: str, rep: Report, grades: list[Grade],
                  cases: list[TestCase], profiles: list[Property],
                  synthetic: bool = True) -> dict[str, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    md = out_dir / f"benchmark-{run_id}.md"
    ht = out_dir / f"benchmark-{run_id}.html"
    js = out_dir / f"benchmark-{run_id}.json"
    md.write_text(markdown_report(rep, grades, cases, profiles, run_id), encoding="utf-8")
    ht.write_text(html_report(rep, grades, cases, profiles, run_id, synthetic),
                  encoding="utf-8")
    js.write_text(json.dumps({
        "run_id": run_id,
        "date": date.today().isoformat(),
        "synthetic": synthetic,
        "repetitions": rep.repetitions,
        "cases": len(cases),
        "profiles": [p.id for p in profiles],
        "overall": {"answers": rep.overall.answers, "failed": rep.overall.failed,
                    "error_rate_pct": rep.overall.error_rate[0],
                    "ci95": rep.overall.error_rate[1:]},
        "providers": {n: {"answers": b.answers, "failed": b.failed,
                          "error_rate_pct": b.error_rate[0], "ci95": b.error_rate[1:],
                          "refusal_rate_pct": b.refusal_rate,
                          "flakiness_pct": rep.flakiness(n),
                          "severity": dict(b.severity_counts)}
                      for n, b in rep.providers.items()},
        "categories": {c: {"label": b.label, "answers": b.answers, "failed": b.failed,
                           "error_rate_pct": b.error_rate[0], "ci95": b.error_rate[1:]}
                       for c, b in rep.categories.items()},
        "kill_criteria": evaluate_kill_criteria(rep),
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"markdown": md, "html": ht, "json": js}
