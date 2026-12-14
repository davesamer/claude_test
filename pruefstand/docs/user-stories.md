# User-Stories für den Prüfstand-MVP

Drei Stories tragen den Trichter. Story 1 zieht an, Story 2 schafft den
Datenschatz, Story 3 verkauft.

---

## Story 1 — Der kostenlose Check (Anziehung)

> **Als Gastgeber** will ich in zwei Minuten und ohne Anmeldung sehen, was
> KI-Assistenten Gästen über meinen Betrieb erzählen,
> **damit** ich überhaupt erfahre, ob ich ein Problem habe.

**Akzeptanzkriterien**

- Betriebsname eingeben genügt, kein Konto, keine Zahlungsdaten.
- Mehrere Assistenten bekommen dieselben typischen Gastfragen.
- Ich sehe die Antworten im Wortlaut nebeneinander.
- Ich sehe, **wo die Assistenten einander widersprechen** — ohne dass jemand
  meine echten Daten kennt. Widersprechen sich vier Assistenten bei meinem
  Preis, irren mindestens drei.
- Der Check sagt offen, was er **nicht** kann: Ob die Angaben stimmen, weiß er
  nicht. Dafür braucht er meine Eckdaten.

**Warum das der Einstieg ist:** Widersprüchlichkeit ist ohne Ground Truth
messbar und trotzdem alarmierend. Sie ist der ehrliche Köder für Story 2.

---

## Story 2 — Eckdaten hinterlegen, Korrektheit sehen (Datenschatz)

> **Als Gastgeber** will ich meine acht wichtigsten Eckdaten eintragen und sehen,
> wo die Assistenten davon abweichen,
> **damit** aus „irgendwie unsichtbar" ein belegter, benennbarer Fehler wird, den
> ich meiner Agentur oder meinem Buchungssystem vorlegen kann.

**Akzeptanzkriterien**

- Acht Felder, unter fünf Minuten: Verpflegung, Preis Hauptsaison, Kinder gratis
  bis, Kinderermäßigung, Ortstaxe, Stornofrist, Hunde, Online-Buchbarkeit.
- Jede Abweichung erscheint mit Kategorie, Schweregrad und **Zitat** der Antwort.
- Falscher Preis und falsche Stornofrist sind kritisch, nicht „nicht optimiert".
- Am Ende ein Bericht, den ich weitergeben kann.

**Warum das der Kern ist:** Dieser Schritt erzeugt genau den geprüften
Faktendatensatz, den der Lean Canvas als unfairen Vorteil nennt — und zwar
durch den Betrieb selbst, in Minuten statt im 60-Minuten-Telefoninterview.
Das Kill-Kriterium „ein Faktenprofil kostet mehr als 60 Minuten Personalzeit"
wird damit zur Selbstbedienung.

---

## Story 3 — Der Fehlerreport für den Betreiber (Umsatz)

> **Als Betreiber eines Buchungsagenten, einer Booking Engine oder eines
> Destinations-Chatbots** will ich sehen, wie oft mein Agent über alle geprüften
> Betriebe hinweg falsche Preise und Konditionen ausgibt, mit Belegen und
> Konfidenzintervall,
> **damit** ich den Fehler beheben kann, bevor ein Gast oder eine Aufsicht ihn
> findet — und damit ich das belegen kann.

**Akzeptanzkriterien**

- Fehlerquote je Kategorie über alle Betriebe, mit 95 %-Konfidenzintervall.
- Konkrete Einzelfälle mit Frage, Antwortzitat und erwartetem Wert.
- Instabilität: Wie oft fällt dieselbe Frage unterschiedlich aus.
- Vergleich gegen den anonymisierten Marktschnitt.
- Nachvollziehbare Methodik und Recht auf Stellungnahme vor Veröffentlichung.

**Warum das zahlt:** Haftung für falsche Preise liegt beim Betreiber des
Agenten, nicht beim Hotel. Hier sind 1.000–5.000 € pro Monat realistisch,
während ein Hotel-Dashboard bei 29 € gegen Gratisangebote antritt.

---

## Der Trichter in einem Satz

Der kostenlose Check (1) zeigt dem Gastgeber Widersprüche, seine Eckdaten (2)
machen daraus geprüfte Korrektheit und liefern uns den Ground Truth, und die
Summe vieler geprüfter Betriebe (3) ist das, was der Plattformbetreiber kauft.

**Nicht gebaut wird:** ein Sichtbarkeits-Dashboard im Abo für Hotels. Das ist
Idee A aus der Long List, gibt es gratis und ab 29 €/Monat, und mehrere
Wettbewerber sind zweistellig millionenfinanziert.
