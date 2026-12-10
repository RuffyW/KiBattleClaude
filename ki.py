"""KI-Feedback & Förderplan.

- Mit ANTHROPIC_API_KEY (oder einem per `ant auth login` hinterlegten Profil + LERNRADAR_KI=1)
  wird die Claude-API über das offizielle Anthropic-SDK genutzt.
- An die KI gehen KEINE Namen, keine Klassen und keine IDs – nur anonyme Kennzahlen.
- Ohne Schlüssel oder bei jedem Fehler greift ein regelbasierter Fallback, damit es immer läuft.
"""
import json
import os

from grading import fmt_zahl

MODELL = os.environ.get("LERNRADAR_KI_MODELL", "claude-opus-5-5")


def ki_verfuegbar():
    if not (os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("LERNRADAR_KI") == "1"):
        return False
    try:
        import anthropic  # noqa: F401
        return True
    except ImportError:
        return False


# ----------------------------------------------------------------- Anonymisierung
def anonymes_profil(analyse):
    """Baut das Profil, das (höchstens) die Schule verlässt: ohne Namen/Klasse/IDs."""
    faecher = []
    for info in analyse["faecher"].values():
        if not info["anzahl"]:
            continue
        faecher.append({
            "fach": info["fach"]["name"],
            "prozentwerte_chronologisch": [e["prozent"] for e in info["werte"]],
            "noten_chronologisch": [e["note"] for e in info["werte"]],
            "durchschnitt_prozent": round(info["schnitt_prozent"]),
            "trend_prozentpunkte_pro_test": round(info["trend"], 1),
            "zeugnisprognose": round(info["prognose"], 1) if info["prognose"] else None,
        })
    return {
        "faecher": faecher,
        "fehltermine": len(analyse["fehltermine"]),
        "davon_unentschuldigt": len(analyse["unentschuldigt"]),
        "noch_nachzuschreiben": len(analyse["offen"]),
        "risiko_ampel": analyse["risiko"]["ampel"],
        "risiko_gruende": [g["text"] for g in analyse["risiko"]["gruende"]],
        "versetzung": analyse["versetzung"],
    }


SYSTEM = (
    "Du bist eine erfahrene Lehrkraft und Lernberaterin an einer deutschen Berufsfachschule für IT. "
    "Du erhältst anonymisierte Leistungsdaten einer Schülerin/eines Schülers. Schreibe auf Deutsch, "
    "wertschätzend, konkret und ehrlich, in der direkten Anrede (du). Nenne keine Namen. "
    "Antworte ausschließlich mit gültigem JSON im Format "
    '{"rueckmeldung": "<4-6 Sätze>", "massnahmen": [{"titel": "<kurz>", "beschreibung": "<1-2 Sätze, '
    'konkret mit Zeitraum/Häufigkeit>", "fach": "<Fach oder Allgemein>"}]} mit genau 3 Maßnahmen.'
)


def _ki_aufruf(profil):
    import anthropic

    client = anthropic.Anthropic()
    anfrage = dict(
        model=MODELL,
        max_tokens=4000,
        system=SYSTEM,
        output_config={"effort": "low"},
        messages=[{"role": "user", "content":
                   "Anonymisierte Leistungsdaten:\n" + json.dumps(profil, ensure_ascii=False, indent=1)}],
    )
    try:
        resp = client.beta.messages.create(
            betas=["server-side-fallback-2026-07-01"], fallbacks="default", **anfrage)
    except TypeError:
        # ältere SDK-Version ohne fallbacks-Parameter
        resp = client.messages.create(**anfrage)
    if resp.stop_reason == "refusal":
        raise RuntimeError("Anfrage wurde von der KI abgelehnt")
    text = "".join(b.text for b in resp.content if getattr(b, "type", "") == "text").strip()
    if text.startswith("```"):
        text = text.strip("`")
        text = text[text.find("{"):]
    start, ende = text.find("{"), text.rfind("}")
    daten = json.loads(text[start:ende + 1])
    massn = daten.get("massnahmen", [])[:3]
    if not daten.get("rueckmeldung") or len(massn) < 3:
        raise ValueError("Unvollständige KI-Antwort")
    return {"rueckmeldung": daten["rueckmeldung"].strip(), "massnahmen": massn}


# ----------------------------------------------------------------- Regelbasiert
MASSNAHMEN_KATALOG = {
    "Mathematik": ("Mathe-Lernbüro", "Zweimal pro Woche 30 Minuten im Lernbüro gezielt Aufgaben zu "
                   "den letzten Themen üben; Lösungswege mit der Fachlehrkraft abgleichen."),
    "Deutsch": ("Schreibwerkstatt", "Alle zwei Wochen einen kurzen Text (Erörterung/Bericht) schreiben "
                "und mit Checkliste zu Aufbau und Argumentation überarbeiten."),
    "Englisch": ("Vokabel- und Lese-Routine", "Täglich 10 Minuten Fachvokabeln mit einer Lernkartei-App, "
                 "einmal pro Woche einen englischen IT-Fachtext zusammenfassen."),
    "Anwendungsentwicklung": ("Coding-Tandem", "Wöchentlich eine Programmieraufgabe mit einer Lernpatin/"
                              "einem Lernpaten lösen und den Code gemeinsam erklären (Pair Programming)."),
    "IT-Systeme": ("Praxis-Labor", "Übungen zu Subnetting und Netzwerkaufbau im IT-Labor wiederholen; "
                   "pro Woche ein Arbeitsblatt mit Selbstkontrolle."),
}


def regelbasiert(analyse, du=True):
    f_mit = [i for i in analyse["faecher"].values() if i["anzahl"]]
    if not f_mit:
        return {"rueckmeldung": "Für dich liegen noch keine bewerteten Tests vor. Sobald erste Ergebnisse "
                                "eingetragen sind, erstellt Lernradar hier eine persönliche Rückmeldung.",
                "massnahmen": [{"titel": "Startgespräch", "beschreibung": "Kurzes Kennenlerngespräch zu "
                                "Zielen und Lerngewohnheiten in den ersten Wochen.", "fach": "Allgemein"}] * 3}
    staerken = analyse["staerken"]
    schwach = analyse["schwaechen"]
    fallend = sorted([i for i in f_mit if i["trend"] <= -4], key=lambda i: i["trend"])
    steigend = [i for i in f_mit if i["trend"] >= 4]
    saetze = []
    st = staerken[0]
    saetze.append(f"Deine größte Stärke liegt aktuell in {st['fach']['name']} – dort erreichst du im Schnitt "
                  f"{round(st['schnitt_prozent'])} %, das ist eine echte Basis, auf die du bauen kannst.")
    if steigend:
        saetze.append(f"Besonders erfreulich ist deine Entwicklung in {steigend[0]['fach']['name']}: "
                      "Deine Ergebnisse werden von Test zu Test besser.")
    if fallend:
        f = fallend[0]
        w = f["werte"]
        saetze.append(f"Sorgen macht uns {f['fach']['name']}: Von {w[0]['prozent']} % im ersten Test bist du "
                      f"zuletzt auf {w[-1]['prozent']} % gefallen. Das ist kein Grund zur Panik, aber ein klares "
                      "Signal, jetzt gegenzusteuern.")
    elif schwach and schwach[0]["schnitt_prozent"] < 60:
        saetze.append(f"Am meisten Unterstützung brauchst du in {schwach[0]['fach']['name']} "
                      f"(Schnitt {round(schwach[0]['schnitt_prozent'])} %).")
    if analyse["fehltermine"]:
        n = len(analyse["fehltermine"])
        saetze.append(f"Du hast {n} Test{'s' if n != 1 else ''} verpasst"
                      + (f", {len(analyse['offen'])} davon {'ist' if len(analyse['offen']) == 1 else 'sind'} "
                         "noch nicht nachgeschrieben" if analyse["offen"] else "")
                      + ". Jeder verpasste Test fehlt dir später als Lerngelegenheit.")
    if analyse["versetzung"] == "gefaehrdet":
        saetze.append("Nach aktuellem Stand ist deine Versetzung gefährdet – mit einem klaren Plan für die "
                      "nächsten Wochen lässt sich das aber noch drehen.")
    elif analyse["versetzung"] == "ausgleich":
        saetze.append("Ein Fach steht derzeit auf mangelhaft; achte darauf, die anderen Fächer stabil zu halten.")
    elif analyse.get("akut"):
        saetze.append(f"In {' und '.join(analyse['akut'])} droht aktuell eine 5 im Zeugnis. Noch ist genug Zeit, "
                      "das zu drehen – wenn wir jetzt gemeinsam einen Plan machen.")
    elif analyse["risiko"]["ampel"] != "gruen":
        saetze.append("Es gibt einige Warnsignale, aber nichts, was sich nicht mit etwas Struktur in den Griff "
                      "bekommen lässt.")
    else:
        saetze.append("Insgesamt bist du auf einem guten Weg – bleib dran und nutze deine Stärken.")

    massn = []
    ziel_faecher = [f for f in fallend] + [f for f in schwach if f not in fallend]
    for f in ziel_faecher:
        if len(massn) >= 2:
            break
        if f["schnitt_prozent"] < 72 or f["trend"] <= -4:
            t, b = MASSNAHMEN_KATALOG.get(f["fach"]["name"], ("Übungsplan", "Wöchentliche Übungen."))
            massn.append({"titel": t, "beschreibung": b, "fach": f["fach"]["name"]})
    if analyse["offen"]:
        massn.append({"titel": "Nachschreibtermine sichern",
                      "beschreibung": f"Die {len(analyse['offen'])} offenen Tests innerhalb der nächsten zwei Wochen "
                                      "nachschreiben; Termine mit den Fachlehrkräften fest vereinbaren.",
                      "fach": "Allgemein"})
    if len(massn) < 3 and (fallend or analyse["risiko"]["ampel"] != "gruen"):
        massn.append({"titel": "Lerncoaching-Gespräch",
                      "beschreibung": "Vierzehntägiges 15-Minuten-Gespräch mit der Klassenleitung: "
                                      "Ziele setzen, Lernzeiten planen, Fortschritt prüfen.",
                      "fach": "Allgemein"})
    if len(massn) < 3:
        massn.append({"titel": f"Stärke ausbauen: {st['fach']['name']}",
                      "beschreibung": "Als Lernpate andere unterstützen oder eine Zusatzaufgabe/Projekt "
                                      "übernehmen – das festigt das Wissen und stärkt das Selbstvertrauen.",
                      "fach": st["fach"]["name"]})
    if len(massn) < 3:
        massn.append({"titel": "Lerntagebuch", "beschreibung": "Nach jeder Unterrichtswoche drei Sätze notieren: "
                      "Was habe ich gelernt, was ist noch unklar, was übe ich als Nächstes?", "fach": "Allgemein"})
    return {"rueckmeldung": " ".join(saetze), "massnahmen": massn[:3]}


def erzeuge_feedback(analyse):
    """Gibt (ergebnis, quelle, hinweis) zurück."""
    if ki_verfuegbar():
        try:
            return _ki_aufruf(anonymes_profil(analyse)), "ki", f"Erstellt mit {MODELL} (anonymisiert)"
        except Exception as exc:  # noqa: BLE001 – Fallback ist gewollt
            return (regelbasiert(analyse), "regelbasiert",
                    f"KI nicht erreichbar ({type(exc).__name__}) – regelbasiert erstellt")
    return regelbasiert(analyse), "regelbasiert", "Regelbasiert erstellt (kein API-Key gesetzt)"


__all__ = ["erzeuge_feedback", "ki_verfuegbar", "anonymes_profil", "fmt_zahl"]
