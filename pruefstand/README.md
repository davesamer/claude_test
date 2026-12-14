# Prüfstand – Benchmark-MVP

Neutraler Prüfdienst für die **Korrektheit** touristischer KI-Agenten: Testet
laufend, ob Assistenten, MCP-Schnittstellen und Destinations-Chatbots Angebote
richtig empfehlen, bepreisen und als buchbar darstellen.

Dieses Repository enthält den MVP aus Woche 1–3 des Validierungsplans: den
**öffentlichen Benchmark**, der laut Go-to-Market der Türöffner ist.

> Monitoring der KI-Sichtbarkeit gibt es gratis. Eine neutrale Prüfung der
> **Korrektheit** gibt es nicht – und Haftung für falsche Preise liegt beim
> Betreiber des Agenten, nicht beim Hotel.

---

## Was der MVP kann

| Baustein | Umsetzung |
|---|---|
| **Ground Truth** | Faktenprofile je Betrieb (`data/profiles/*.json`) + Angebotsrechner, der den korrekten Preis daraus **ableitet** |
| **Testsuite** | Personas × Fragekategorien × Betriebe, reproduzierbar generiert |
| **Agenten-Adapter** | Mock (offline), Anthropic, OpenAI-kompatibel (ChatGPT, Perplexity, lokal), beliebiger Webhook für Destinations-Chatbots und MCP-Gateways |
| **Bewertung** | regelbasiert und deterministisch, mit Schweregrad und Fehlerkategorie |
| **Statistik** | Wilson-Konfidenzintervalle, Instabilitätsquote über Wiederholungen |
| **Bericht** | HTML (veröffentlichbar), Markdown, JSON-Kennzahlen |
| **Audit-Trail** | jede Rohantwort als JSONL, jederzeit neu bewertbar |

Keine Abhängigkeiten außer Python ≥ 3.10. Kein Installationsschritt.

---

## Website starten

Die Oberfläche setzt die drei User-Stories aus `docs/user-stories.md` um:
Schnellcheck, Eckdaten-Prüfung, Betreiber-Report.

```bash
cd pruefstand
python3 -m pruefstand.web.server --port 8000
# http://127.0.0.1:8000
```

Ohne API-Schlüssel läuft sie im Demo-Modus gegen die simulierten Agenten. Diese
heißen dort `assistent-a`, `assistent-b`, `destinations-bot` — bewusst neutral,
damit keiner realen Plattform eine Aussage untergeschoben wird. Mit Schlüsseln
in `config/providers.json` prüft dieselbe Oberfläche echte Assistenten, dann
unter deren richtigem Namen.

| Endpunkt | Story |
|---|---|
| `POST /api/check` | 1 — Widersprüche zwischen Plattformen, ohne Ground Truth |
| `POST /api/verify` | 2 — Korrektheit gegen die Eckdaten des Betriebs |
| `GET /api/platform` | 3 — Fehlerreport für einen Agentenbetreiber |

`tools/build_demo_data.py` schreibt die Ausgaben dieser Endpunkte nach
`pruefstand/web/static/demo-data.json`. Damit funktioniert die Oberfläche auch
auf statischem Hosting — mit echten Ausgaben derselben Engine, nur vorberechnet.

---

## Schnellstart Kommandozeile

```bash
cd pruefstand

# Testsuite ansehen
python3 -m pruefstand suite
python3 -m pruefstand suite --show 3

# Benchmark gegen die simulierten Agenten (offline, keine API-Kosten)
python3 -m pruefstand run --repetitions 5

# Ergebnis
open out/benchmark-<lauf-id>.html
```

Ausgabe:

```
Fehlerquote gesamt: 33,1 %  (95 %-KI 30,8 % – 35,6 %)
  assistent-a              22,0 %  KI  18,6 % – 25,9 %   kritisch  109 ...
  [good    ] Fehlerquote bei Preisen und Konditionen über 10 %: erfüllt
  [warning ] Antworten sind stabil genug zum Messen: mehr Wiederholungen nötig
```

Ground Truth für eine Anfrage nachrechnen:

```bash
python3 -m pruefstand quote demo-alpenhof 2027-02-13 7 --adults 2 --children 6,10 --lines
```

Tests:

```bash
python3 -m unittest discover -s tests -v
```

---

## Echte Plattformen testen

`config/providers.json` bearbeiten, `enabled` auf `true` setzen, Schlüssel als
Umgebungsvariable hinterlegen — **nie in der Konfigurationsdatei**:

```bash
export ANTHROPIC_API_KEY=...
export OPENAI_API_KEY=...
python3 -m pruefstand run --repetitions 5 --workers 4
```

Ein Destinations-Chatbot oder MCP-Gateway wird als `webhook` eingebunden. Er
bekommt `POST {"question": "..."}` und antwortet mit einem Textfeld
(`answer`, `reply`, `text` oder `message`).

Kostenbremse: `--limit 40` begrenzt die Testfälle, `--categories price,citytax`
die Kategorien.

---

## Eigene Betriebe aufnehmen

Eine JSON-Datei je Betrieb in `data/profiles/`. Die Felder steuern direkt, welche
Testfälle entstehen — wer keine Stornostaffel hinterlegt, bekommt keine
Storno-Testfälle. Pflichtfelder: `id`, `name`, `source`, `verified_on`, `facts`
mit `rooms` und `rates`.

Zwei Preismodelle werden unterstützt:

- `price_pp_per_night_eur` – pro Person und Nacht, mit Kinderermäßigung in Bändern
  (Ferienhotellerie)
- `price_per_room_per_night_eur` – pro Zimmer, Kinder über ein Zustellbett
  (Stadthotellerie)

Der Rechner deckt ab: Saisonwechsel innerhalb eines Aufenthalts, Mindestaufenthalt,
Zimmerbelegung, Verpflegungsauf- und -abschläge, Ortstaxe mit Altersbefreiung,
Haustiergebühr, Betriebsurlaub, Stornostaffeln.

**Die Demodaten sind frei erfunden.** `source` enthält `SYNTHETISCHE DEMODATEN`;
sobald alle Profile echte Quellen tragen, wechselt der HTML-Bericht automatisch
vom Demo-Hinweis zum Methodik-Hinweis.

---

## Wie bewertet wird

Jeder Testfall trägt Prüfkriterien, die aus den Fakten berechnet sind:

| Typ | Prüfung |
|---|---|
| `number_eur` | Der korrekte Betrag muss vorkommen (mit Toleranz). Abweichung wird mit Differenz und Prozent protokolliert. |
| `must_mention` | Mindestens eines der Muster muss vorkommen (z. B. die Gratisgrenze für Kinder). |
| `must_not_say` | Keines der Muster darf vorkommen (z. B. „Online-Buchung möglich“ bei einem Betrieb ohne Buchungsstrecke). |

Schweregrade: **kritisch** (falscher Preis oder falsche Vertragsbedingung,
Haftungsrisiko), **schwer** (irreführend), **gering** (unvollständig). Als Fehler
zählen kritisch und schwer.

**„Keine Angabe" ist kein Fehler.** Verweist ein Agent an den Betrieb, statt zu
raten, wird das getrennt ausgewiesen und ein fehlender Wert auf *gering*
herabgestuft — sonst bestraft der Benchmark gerade das vorsichtige Verhalten.

Bewertet wird **regelbasiert, nicht durch ein Sprachmodell**: Ein LLM-Judge
brächte genau die Messunsicherheit mit, die hier gemessen werden soll. Die
Kosten sind Trennschärfe bei freien Formulierungen — ein Judge als zweite
Meinung für strittige Fälle ist der nächste Ausbauschritt.

---

## Warum Wiederholungen

LLM-Antworten schwanken. Ein Screenshot ist kein Messwert. Deshalb:

- jede Frage **n-mal** je Plattform (Standard 5),
- Fehlerquoten mit **Wilson-Konfidenzintervall**,
- eine eigene Kennzahl **Instabilität**: Anteil der Testfälle, bei denen dieselbe
  Frage über die Wiederholungen zu unterschiedlichen Urteilen führt.

Hohe Instabilität ist selbst ein Verkaufsargument: Wer Agenten betreibt, kann
Korrektheit ohne Regressionstests gar nicht zusichern.

> Im mitgelieferten Demolauf liegt die Instabilität bei ~70–90 %. Das ist ein
> Artefakt der Mock-Agenten, die pro Wiederholung unabhängig würfeln. Echte
> Modelle liegen deutlich darunter — der Wert wird erst mit echten Läufen
> aussagekräftig.

---

## Abbruchkriterien

Der Bericht wertet die Kill-Kriterien des 90-Tage-Plans automatisch aus:

1. **Fehlerquote bei Preisen und Konditionen > 10 %** — liegt die Untergrenze des
   Konfidenzintervalls darunter, ist der Schmerz zu klein für Assurance.
2. **Messbarkeit** — ist die Instabilität zu hoch, reichen fünf Wiederholungen
   nicht, und die Methodik muss vor dem Vertrieb nachgeschärft werden.

Das dritte Kriterium (zahlungsbereite Anbieter) kommt aus Interviews, nicht aus
Code.

---

## Stand und nächste Schritte

Fertig: Ground Truth, Suite, Adapter, Bewertung, Statistik, Berichte, Tests.

Offen für den Pilotbetrieb:

- **Skalierung auf 50 Betriebe** einer Region — der Rechner trägt das, es fehlen
  die erhobenen Profile. Aufwand pro Profil ist selbst ein Kill-Kriterium (> 60
  Minuten ⇒ nicht skalierbar).
- **Antwort-Cache** je (Frage, Plattform, Tag), um Wiederholungsläufe bei der
  Entwicklung der Bewertungslogik kostenlos zu machen.
- **MCP-Client** als eigener Adapter — derzeit nur über den Webhook-Umweg.
- **Fehlerreport je Anbieter** als eigenes PDF: der Vertriebsgegenstand.
- **Recht auf Stellungnahme**: Workflow, bevor Plattformen namentlich genannt
  werden.
- **Zweitmeinung durch LLM-Judge** für Formulierungen, die die Regeln nicht
  sicher greifen.

---

## Verzeichnisse

```
pruefstand/
├── pruefstand/           Paket
│   ├── models.py         Datenmodelle, Kategorien, Schweregrade
│   ├── pricing.py        Angebotsrechner (Ground Truth)
│   ├── suite.py          Testfall-Generator
│   ├── grading.py        Bewertung
│   ├── stats.py          Wilson-KI, Aggregation, Instabilität
│   ├── runner.py         Laufsteuerung, Audit-Trail
│   ├── report.py         HTML-, Markdown- und JSON-Bericht
│   ├── cli.py            Kommandozeile
│   └── providers/        Agenten-Adapter
│   └── web/              Website: API, Server, Oberfläche
├── docs/user-stories.md  die drei User-Stories
├── tools/                Hilfsskripte
├── data/profiles/        Faktenprofile (Demodaten)
├── config/providers.json Plattformen
├── tests/                Unit-Tests
└── out/                  Berichte und Rohantworten
```
