# Lernradar – das Frühwarnsystem für Noten

Lernradar macht aus einer Notenliste ein Frühwarnsystem. Lehrkräfte sehen nicht nur Noten, sondern **wer Hilfe braucht, bevor es zu spät ist**, und **ob ein Test fair war**.

Vorlage war die Excel-Notenliste einer IT-Berufsfachschule. Lernradar übernimmt ihre Logik exakt und behebt ihre Schwächen: Es unterscheidet „gefehlt“ von „0 Punkte“ und zeigt Entwicklungen über mehrere Tests, Klassen und Fächer.

---

## Start

```bash
pip install flask            # einmalig (optional zusätzlich: pip install anthropic)
python app.py
```

Dann **http://127.0.0.1:5000** öffnen.

Beim ersten Start legt Lernradar automatisch die Demo-Datenbank `lernradar.db` an: 1 Schule, 3 Jahrgänge, 6 Klassen, 120 Schüler:innen, 5 Fächer, 121 Tests und rund 2 400 Ergebnisse. Darin stecken absichtlich auffällige Verläufe: Abwärtstrends, unfaire Ausreißer-Tests und Fehlzeiten.

| Befehl | Wirkung |
|---|---|
| `python seed.py` | Demo-Daten neu erzeugen (setzt alle Änderungen zurück) |
| `PORT=8080 python app.py` | anderer Port |
| `HOST=0.0.0.0 python app.py` | im Schulnetz erreichbar, z. B. für den Beamer |
| `ANTHROPIC_API_KEY=… python app.py` | KI-Feedback über die Claude-API |

Voraussetzungen: Python 3.10 oder neuer und Flask. Tailwind, Chart.js, Lucide-Icons und die Schrift Inter kommen per CDN, der Browser braucht also Internet.

---

## Notenlogik (wie in der Excel-Vorlage)

* **Prozent** = RUNDEN(Punkte × 100 / Gesamtpunkte), kaufmännisch gerundet wie in Excel
* **IHK-Schlüssel**: 1 ≥ 92 · 2 ≥ 81 · 3 ≥ 67 · 4 ≥ 50 · 5 ≥ 30 · sonst 6
* **MK45-Schlüssel**: 1 ≥ 91 · 2 ≥ 77 · 3 ≥ 63 · 4 ≥ 46 · 5 ≥ 24 · sonst 6
* Es gilt **die bessere Note**.
* **Noten werden nie gespeichert.** Gespeichert sind nur Punkte und Status (`geschrieben`, `gefehlt`, `nachgeschrieben`). Ändert man einen Schlüssel oder die Gesamtpunkte eines Tests, ändern sich alle Noten, Prognosen und Risiko-Scores sofort überall.

---

## Die 8 Features

| # | Feature | Wo | Was es kann |
|---|---|---|---|
| 1 | **Schul-Dashboard** | `/` | KPIs (Schnitt, Risikoschüler, offene Nachschreiber, auffällige Tests), Heatmap Klasse × Fach, Trend über das Schuljahr je Jahrgang, Notenverteilung, Top-Risiken |
| 2 | **Frühwarn-Radar** | `/radar` | Risiko-Score 0–100 pro Schüler:in aus Notentrend, Anzahl 5/6, Fehlterminen und Versetzungsprognose. Ampel mit Begründung in Klartext, z. B. *„3 Tests in Folge schlechter (Mathematik), Mathematik akut gefährdet“* |
| 3 | **Test-Cockpit** | `/tests` | Tests anlegen, Punkte per Tastatur eintragen (Enter/↓ nächste Zeile, ↑ vorige, **F** = gefehlt, **N** = nachgeschrieben), Noten live, Verteilungsdiagramm, Grenzfälle wie *„0,5 P. bis zur 2“*, Autospeichern mit Validierung |
| 4 | **Fairness-Check** | `/fairness` | Findet Tests, die statistisch aus der Reihe fallen. Verglichen wird mit den eigenen Leistungen derselben Schüler:innen, mit den übrigen Tests der Klasse (z-Wert) und mit Parallelklassen. **Schlüssel-Simulator** mit Schiebereglern zeigt die Verteilung live und speichert auf Wunsch einen Testschlüssel |
| 5 | **Schülerprofil** | `/schueler/<id>` | Notenverlauf je Fach (Liniendiagramm mit 4/5-Grenze), Radarchart Stärken/Schwächen gegen den Klassenschnitt, Zeugnisnoten-Prognose, alle Ergebnisse |
| 6 | **KI-Feedback & Förderplan** | im Schülerprofil | Persönliche Rückmeldung und 3 konkrete Fördermaßnahmen. Mit API-Key über Claude, sonst über einen regelbasierten Fallback, der immer funktioniert |
| 7 | **Nachschreib-Manager** | `/nachschreiben` | Alle Fehlenden mit Termin (inline änderbar), Status (überfällig, bald, ohne Termin, geplant), Entschuldigung, Erinnerungstext (kopieren oder `mailto:`) und Direktsprung zur Punkteeingabe |
| 8 | **Export** | `/export` | Notenspiegel pro Test, Klassen-Notenspiegel und Elterngespräch-Bogen als druckfertige A4-Seiten. PDF über „Drucken → Als PDF speichern“ |

Dazu kommen: Klassenübersichten (`/klassen`), die Verwaltung der Notenschlüssel (`/schluessel`), eine Schnellsuche (Taste **/**), ein Dark Mode und eine responsive Ansicht fürs Smartphone.

### Wie der Risiko-Score entsteht

| Baustein | Punkte |
|---|---|
| Notentrend: Regression der Prozentwerte je Fach, Zuschlag bei mehreren Verschlechterungen in Folge | bis 32 |
| Noten 5/6: 4 je 5, 8 je 6 | bis 25 |
| Fehltermine: 4 je Termin, +3 wenn unentschuldigt, +2 wenn noch offen | bis 20 |
| Versetzung: Prognose mit zwei Fächern ≥ 5 oder einer 6 → gefährdet; eine 5 → Ausgleich nötig; letzte Note 5 bei fallendem Trend → „akut gefährdet“ | bis 33 |

Ampel: **rot ab 50**, **gelb ab 25**.

Die **Zeugnisprognose** setzt sich zusammen aus 75 % zeitlich gewichtetem Notenschnitt (neuere Tests zählen mehr) und 25 % Trendfortschreibung. Ein Wert von x,5 wird zugunsten der Schülerin oder des Schülers gerundet.

### Wie der Fairness-Check entscheidet

* **Hauptkriterium**: Jede:r Schüler:in wird mit dem eigenen Schnitt in den übrigen Tests desselben Fachs verglichen. Das rechnet die Leistungsstärke der Klasse heraus.
* **Einstufung**:
  * **Auffällig schwer** ab −12 Prozentpunkten (oder ab −9 bei z ≤ −2,5)
  * **Beobachten** ab −8
  * **Auffällig leicht** ab +10
* **Vorschlag**: Bei auffälligen Tests schlägt Lernradar vor, alle Grenzen um etwa 60 % der Abweichung zu senken.

---

## Datenschutz

* **Pseudonym-Modus** (Schalter oben rechts): Alle Schülernamen werden zu stabilen Kürzeln wie `SuS-417`, auch in Suche, Exporten und Erinnerungstexten. Lehrkräfte erscheinen nur mit ihrem Kürzel. So lässt sich die App auf dem Beamer zeigen.
* **Keine Daten verlassen den Server** – mit einer Ausnahme: dem optionalen KI-Aufruf. Auch dabei gehen **keine Namen, Klassen oder IDs** mit, sondern nur anonyme Kennzahlen (Prozentwerte je Fach, Trend, Anzahl der Fehltermine). Welche Daten das sind, steht in `ki.py → anonymes_profil()`.
* Lernradar verschickt selbst keine E-Mails. Erinnerungen sind Textvorlagen.

### KI aktivieren (optional)

```bash
pip install anthropic
export ANTHROPIC_API_KEY=sk-ant-...      # oder: ant auth login  und  LERNRADAR_KI=1
python app.py
```

* Standardmodell ist `claude-opus-5-5`; ein anderes lässt sich über `LERNRADAR_KI_MODELL` setzen.
* Bei einer Ablehnung durch die KI springt serverseitig automatisch ein Ersatzmodell ein (Refusal-Fallback).
* Ohne Key oder bei einem Fehler (Netzwerk, Kontingent, ungültiger Key) liefert Lernradar sofort den regelbasierten Förderplan und weist darauf hin.

---

## 3-Minuten-Demo-Route

**Ziel:** einen gefährdeten Schüler entdecken, einen unfairen Test erkennen und einen Förderplan erstellen.

1. **Dashboard** (`/`), 30 s
   * KPI „Hohes Risiko“ zeigt 16 Schüler:innen.
   * In der Heatmap fällt **IT10b × Mathematik** orange auf (Ø 3,6).
   * Unter „Auffällige Tests“ steht ganz oben *Gleichungssysteme (IT10b)*.
2. **Gefährdeten Schüler entdecken**, 45 s
   * „Risikoschüler ansehen“ führt zum **Frühwarn-Radar**.
   * Ganz oben steht **Jonas Becker (IT11a)** mit Score 100 und der Begründung *„3 Tests in Folge schlechter (Mathematik), Mathematik akut gefährdet“*.
   * Klick auf Jonas öffnet das **Schülerprofil**:
     * Im Liniendiagramm sinkt Mathe von 79 % auf 39 % und fällt unter die 4/5-Grenze; AE fällt ebenfalls.
     * Die Zeugnisprognose zeigt in beiden Fächern eine Tendenz zur 5.
     * Dazu kommen 2 unentschuldigte Fehltermine.
3. **Förderplan erstellen**, 30 s
   * Im Profil auf „Förderplan → Erstellen“ klicken. Es erscheinen eine persönliche Rückmeldung und 3 Maßnahmen (Mathe-Lernbüro, Coding-Tandem, Nachschreibtermine sichern).
   * „Elterngespräch-Bogen“ öffnet den druckfertigen Bogen, als PDF speicherbar.
4. **Unfairen Test erkennen**, 60 s
   * **Fairness-Check** öffnen: *Gleichungssysteme, IT10b* ist als **auffällig schwer** markiert.
   * In der Detailansicht ist der Test im Balkendiagramm der einzige rote Balken.
   * Der Befund lautet:
     * Ø 45 % statt 68 %, z = −9,3
     * dieselben Schüler:innen erreichten 22 Prozentpunkte weniger als in ihren übrigen Tests
     * die **Parallelklasse IT10a schrieb denselben Test mit 72 %**
   * Im **Schlüssel-Simulator** auf „Vorschlag (−13 %)“ klicken. Die Zahl der Noten 5/6 sinkt live von 11 auf 2, und die Chips zeigen jede geänderte Note (z. B. *Lea Hoffmann 4 → 3*).
   * „Als Schlüssel für diesen Test speichern“ klicken. Profile, Radar und Dashboard rechnen sofort neu.
5. **Bonus**, 15 s
   * **Pseudonym** oben rechts einschalten: Alle Namen werden zu Kürzeln, die Seite ist beamer-tauglich.
   * Im **Test-Cockpit** den Test *Trigonometrie (IT11a)* öffnen. Punkte per Tastatur eintippen (`41` Enter, `24,5` Enter, `F` für gefehlt), Noten, Verteilung und Grenzfälle erscheinen live.

Mit `python seed.py` ist alles wieder im Ausgangszustand.

---

## Technik & Struktur

Flask, SQLite und Jinja auf dem Server; Tailwind und Chart.js per CDN.

```
lernradar/
├── app.py            # Flask-App: alle Routen + JSON-APIs, Start mit `python app.py`
├── db.py             # SQLite-Schema & Verbindung
├── grading.py        # Prozent, Noten (bessere aus IHK/MK45), Grenzfälle
├── analytics.py      # Laufzeit-Auswertung: Risiko-Score, Prognose, Fairness, Heatmap, Trend
├── ki.py             # KI-Feedback (Claude, anonymisiert) + regelbasierter Fallback
├── seed.py           # Demo-Schule mit realistischen, teils auffälligen Verläufen
├── templates/        # Jinja-Seiten (+ export/ für Druckansichten)
├── static/           # app.css (Notenfarben, Komponenten), app.js (Toasts, API, Notenlogik im Browser)
└── requirements.txt
```

**Datenmodell:** Schule > Jahrgang > Klasse > Schüler. Dazu Lehrkraft, Fach, Unterricht (Klasse × Fach → Lehrkraft), Schlüssel, Test (Datum, Gesamtpunkte, Schlüssel, Nachholtermin), Ergebnis (Punkte, Status, entschuldigt, Bemerkung, individueller Nachschreibtermin, erinnert am) und Feedback.

Die Notenlogik gibt es doppelt, als Python in `grading.py` und als JavaScript in `static/app.js`; beide rechnen identisch. Der Browser braucht sie für die Live-Anzeige, der Server rechnet aber jede gespeicherte Note selbst nach.

**JSON-APIs:**

| Methode und Pfad | Zweck |
|---|---|
| `POST /api/tests/<id>/ergebnis` | Punkte, Status oder Bemerkung speichern |
| `POST /api/tests/<id>/schluessel` | Testschlüssel speichern oder zurücksetzen |
| `POST /api/schueler/<id>/feedback` | Förderplan erzeugen |
| `POST /api/ergebnis/<id>/termin` | Nachschreibtermin setzen |
| `POST /api/ergebnis/<id>/erinnern` | Erinnerung erzeugen |
| `GET /api/suche?q=` | Schnellsuche |

> Hinweis: Lernradar ist ein Demo- und Pilotsystem ohne Benutzeranmeldung. Für den Echtbetrieb im Schulnetz gehören eine Anmeldung, HTTPS und ein Rollenmodell dazu.
