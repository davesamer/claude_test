"""Erzeugt demo-data.json fuer den Betrieb ohne Server.

Die Datei enthaelt echte Ausgaben derselben Pruef-Engine - nur vorberechnet,
damit die Oberflaeche auch auf statischem Hosting vollstaendig funktioniert.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from pruefstand.web import api  # noqa: E402
from pruefstand.web.quickfacts import FIELDS  # noqa: E402

EXAMPLE_FACTS = {
    "name": "Hotel Alpenhof", "region": "Tirol", "board": "halfboard",
    "price_pp": 139, "children_free_until": 2, "children_discount_pct": 50,
    "city_tax": 3.2, "city_tax_exempt_below": 15, "cancellation_free_days": 30,
    "pets_allowed": True, "pet_fee": 25, "online_bookable": True,
}


def main() -> int:
    engine = api.Engine(ROOT / "data" / "profiles", ROOT / "config" / "providers.json")
    out = {
        "meta": {
            "simulated": engine.simulated,
            "platforms": engine.platform_names,
            "fields": FIELDS,
            "examples": [{"id": p.id, "name": p.name, "region": p.region}
                         for p in engine.profiles],
        },
        "checks": {},
        "platforms": {},
    }

    for prop in engine.profiles:
        print(f"  Schnellcheck {prop.id} …")
        out["checks"][prop.id] = api.check(engine, prop.name, prop.region)

    print("  Eckdaten-Prüfung …")
    out["verify"] = api.verify(engine, EXAMPLE_FACTS, repetitions=3)

    for name in engine.platform_names:
        print(f"  Plattformreport {name} …")
        out["platforms"][name] = api.platform_report(engine, name, repetitions=3,
                                                     limit=48)

    target = ROOT / "pruefstand" / "web" / "static" / "demo-data.json"
    target.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")),
                      encoding="utf-8")
    kb = target.stat().st_size / 1024
    print(f"{target} ({kb:.0f} KB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
