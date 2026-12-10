"""Lernradar – Frühwarnsystem für Noten.  Start:  python app.py"""
import datetime as dt
import json
import os
import secrets

from markupsafe import Markup
from flask import (Flask, abort, flash, jsonify, redirect, render_template, request, session,
                   url_for)

import db as dbmod
from analytics import daten, heute, mittel
from grading import NOTEN_FARBEN, NOTEN_TEXT, fmt_zahl, grenzfall, note, prozent
from ki import erzeuge_feedback, ki_verfuegbar

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("LERNRADAR_SECRET") or secrets.token_hex(16)
app.teardown_appcontext(dbmod.close_db)

STATUS_TEXT = {"geschrieben": "geschrieben", "gefehlt": "gefehlt", "nachgeschrieben": "nachgeschrieben"}
AMPEL_TEXT = {"rot": "Hohes Risiko", "gelb": "Beobachten", "gruen": "Unauffällig"}
FAIR_TEXT = {"auffaellig": "Auffällig schwer", "beobachten": "Beobachten", "leicht": "Auffällig leicht",
             "ok": "Unauffällig", "zu_wenig": "Zu wenige Daten"}


# ------------------------------------------------------------------ Helfer
def pseudo():
    return bool(session.get("pseudo"))


def sname(s, kurz=False):
    """Schülername – im Pseudonym-Modus ein stabiles Kürzel."""
    if not s:
        return "–"
    if pseudo():
        return f"SuS-{(s['id'] * 37) % 997:03d}"
    if kurz:
        return f"{s['vorname']} {s['nachname'][0]}."
    return f"{s['vorname']} {s['nachname']}"


def initialen(s):
    if pseudo():
        return "#"
    return (s["vorname"][0] + s["nachname"][0]).upper()


def lname(lk):
    if not lk:
        return "–"
    return lk["kuerzel"] if pseudo() else f"{lk['vorname'][0]}. {lk['nachname']}"


def datum_de(s, fmt="%d.%m.%Y"):
    if not s:
        return "–"
    try:
        return dt.date.fromisoformat(str(s)[:10]).strftime(fmt)
    except ValueError:
        return s


def parse_punkte(raw):
    if raw is None:
        return None
    raw = str(raw).strip().replace(",", ".")
    if raw == "":
        return None
    return float(raw)


def parse_datum(raw, pflicht=False):
    raw = (raw or "").strip()
    if not raw:
        if pflicht:
            raise ValueError("Datum fehlt")
        return None
    return dt.date.fromisoformat(raw).isoformat()


@app.context_processor
def kontext():
    try:
        D = daten()
    except Exception:  # noqa: BLE001 – Fehlerseiten sollen auch ohne Datenbestand rendern
        return {"pseudo": pseudo(), "sname": sname, "lname": lname, "initialen": initialen, "fmt": fmt_zahl,
                "datum": datum_de, "NOTEN_FARBEN": NOTEN_FARBEN, "NOTEN_TEXT": NOTEN_TEXT, "AMPEL_TEXT": AMPEL_TEXT,
                "FAIR_TEXT": FAIR_TEXT, "STATUS_TEXT": STATUS_TEXT, "schule": {}, "alle_klassen": [],
                "alle_faecher": [], "ki_aktiv": False, "heute": heute(), "round": round, "nav_offen": 0}
    return {
        "pseudo": pseudo(), "sname": sname, "lname": lname, "initialen": initialen,
        "fmt": fmt_zahl, "datum": datum_de, "NOTEN_FARBEN": NOTEN_FARBEN, "NOTEN_TEXT": NOTEN_TEXT,
        "AMPEL_TEXT": AMPEL_TEXT, "FAIR_TEXT": FAIR_TEXT, "STATUS_TEXT": STATUS_TEXT,
        "schule": D.schule, "alle_klassen": list(D.klassen.values()), "alle_faecher": list(D.faecher.values()),
        "ki_aktiv": ki_verfuegbar(), "heute": heute(), "round": round,
        "nav_offen": sum(1 for e in D.ergebnisse if e["status"] == "gefehlt"),
    }


@app.template_filter("note_text")
def note_text(n):
    return fmt_zahl(n, 1) if n is not None else "–"


@app.template_filter("tojs")
def tojs(x):
    """JSON für <script>-Blöcke (sicher gegen </script>-Injektion)."""
    return Markup(json.dumps(x, ensure_ascii=False).replace("</", "<\\/").replace("<!--", "<\\!--"))


# ------------------------------------------------------------------ Dashboard
@app.route("/")
def dashboard():
    D = daten()
    analysen = D.alle_analysen()
    bew = [e for e in D.ergebnisse if e["note"] is not None]
    rot = [a for a in analysen if a["risiko"]["ampel"] == "rot"]
    gelb = [a for a in analysen if a["risiko"]["ampel"] == "gelb"]
    nach = D.nachschreiber()
    fair = D.fairness_alle()
    auff = [f for f in fair if f["stufe"] in ("auffaellig", "beobachten")]
    auff.sort(key=lambda f: f["delta_individuell"] or 0)
    heat = D.heatmap()
    heat_json = {f"{k}-{f}": v["schnitt"] for (k, f), v in heat.items()}
    vert = {n: 0 for n in range(1, 7)}
    for e in bew:
        vert[e["note"]] += 1
    offen_tests = [t for t in D.tests.values()
                   if D.test_statistik(t["id"])["offen"] > 0]
    kpi = {
        "schnitt": mittel([e["note"] for e in bew]),
        "schnitt_prozent": mittel([e["prozent"] for e in bew]),
        "rot": len(rot), "gelb": len(gelb), "schueler": len(D.schueler),
        "offen": len(nach), "ueberfaellig": sum(1 for n in nach if n["zustand"] == "ueberfaellig"),
        "tests": len(D.tests), "auffaellig": sum(1 for f in fair if f["stufe"] == "auffaellig"),
        "ergebnisse": len(bew),
    }
    top = sorted(analysen, key=lambda a: -a["risiko"]["score"])[:6]
    klassen_schnitt = {k["id"]: mittel([e["note"] for t in D.tests_klasse(k["id"]) for e in D.bewertet(t["id"])])
                       for k in D.klassen.values()}
    trend = D.trend()
    befund = _dashboard_befunde(D, kpi, heat, trend, vert)
    return render_template("dashboard.html", zahlen=kpi, klassen_schnitt=klassen_schnitt, heat=heat, heat_json=heat_json,
                           trend=trend, befund=befund,
                           verteilung=vert, top=top, auffaellig=auff[:5], offen_tests=offen_tests,
                           klassen=list(D.klassen.values()), faecher=list(D.faecher.values()))


def _dz(x, n=1):
    return (f"{x:.{n}f}").replace(".", ",")


def _dashboard_befunde(D, kpi, heat, trend, vert):
    """Diagrammtitel, die die Erkenntnis aussprechen – nicht den Diagrammtyp."""
    schnitt = kpi["schnitt"] or 0
    # Heatmap: Zellen, die deutlich schlechter als der Schulschnitt sind
    ausreisser = sorted(((v["schnitt"], k, f) for (k, f), v in heat.items()
                         if v["schnitt"] and v["schnitt"] - schnitt >= 0.4), reverse=True)[:2]
    if ausreisser:
        teile = [f"{D.faecher[f]['name']} in {D.klassen[k]['name']}" for _, k, f in ausreisser]
        heat_titel = f"{' und '.join(teile)} fallen deutlich ab"
    else:
        heat_titel = f"Alle Klassen und Fächer liegen nah am Schulschnitt von {_dz(schnitt)}"
    # Trend: erster vs. letzter Abschnitt der Schulreihe
    reihe = [w for w in (trend["reihen"][0]["werte"] if trend["reihen"] else []) if w is not None]
    if len(reihe) >= 2:
        diff = reihe[-1] - reihe[0]
        if abs(diff) < 0.1:
            trend_titel = f"Schulschnitt seit Schuljahresbeginn stabil bei {_dz(reihe[-1])}"
        else:
            richtung = "verschlechtert" if diff > 0 else "verbessert"
            trend_titel = f"Schulschnitt hat sich {richtung}: {_dz(reihe[0])} → {_dz(reihe[-1])}"
    else:
        trend_titel = "Noch zu wenige Tests für einen Trend"
    summe = sum(vert.values()) or 1
    mitte = round(100 * (vert[3] + vert[4]) / summe)
    schwach = round(100 * (vert[5] + vert[6]) / summe)
    vert_titel = f"{mitte} % der Ergebnisse sind 3 oder 4, {schwach} % mangelhaft oder schlechter"
    return {"heat": heat_titel, "trend": trend_titel, "verteilung": vert_titel}


# ------------------------------------------------------------------ Radar
@app.route("/radar")
def radar():
    D = daten()
    kid = request.args.get("klasse", type=int)
    ampel = request.args.get("ampel", "")
    q = (request.args.get("q") or "").strip().lower()
    analysen = D.alle_analysen()
    zaehler = {"rot": 0, "gelb": 0, "gruen": 0}
    for a in analysen:
        if not kid or a["schueler"]["klasse_id"] == kid:
            zaehler[a["risiko"]["ampel"]] += 1
    liste = []
    for a in analysen:
        s = a["schueler"]
        if kid and s["klasse_id"] != kid:
            continue
        if ampel and a["risiko"]["ampel"] != ampel:
            continue
        if q and q not in sname(s).lower() and q not in s["klasse"]["name"].lower():
            continue
        liste.append(a)
    liste.sort(key=lambda a: -a["risiko"]["score"])
    return render_template("radar.html", liste=liste, kid=kid, ampel=ampel, q=q, zaehler=zaehler)


# ------------------------------------------------------------------ Schülerprofil
def _feedback_laden(sid):
    r = dbmod.get_db().execute("SELECT * FROM feedback WHERE schueler_id=? ORDER BY id DESC LIMIT 1",
                               (sid,)).fetchone()
    if not r:
        return None
    f = dict(r)
    f["massnahmen"] = json.loads(f["massnahmen"])
    return f


@app.route("/schueler/<int:sid>")
def schueler(sid):
    D = daten()
    if sid not in D.schueler:
        abort(404)
    a = D.schueler_analyse(sid)
    faecher = [i for i in a["faecher"].values()]
    linien = []
    for i in faecher:
        linien.append({"fach": i["fach"]["name"], "kuerzel": i["fach"]["kuerzel"],
                       "punkte": [{"x": e["test"]["datum"], "y": e["prozent"], "note": e["note"],
                                   "titel": e["test"]["titel"]} for e in i["werte"]]})
    radar_daten = {
        "labels": [i["fach"]["name"] for i in faecher],
        "schueler": [round(i["schnitt_prozent"]) if i["schnitt_prozent"] is not None else 0 for i in faecher],
        "klasse": [],
    }
    # Klassenschnitt pro Fach zum Vergleich
    for i in faecher:
        ps = [e["prozent"] for t in D.tests_klasse(a["schueler"]["klasse_id"]) if t["fach_id"] == i["fach"]["id"]
              for e in D.bewertet(t["id"])]
        radar_daten["klasse"].append(round(mittel(ps)) if ps else 0)
    klassen_schueler = [s for s in D.schueler.values() if s["klasse_id"] == a["schueler"]["klasse_id"]]
    # Fächer, die im Verlauf farbig hervorgehoben werden (alle anderen bleiben grau)
    for l, i in zip(linien, faecher):
        l["faellt"] = i["anzahl"] >= 3 and (i["trend"] <= -4 or i["serie"] >= 2)
    vergleich_faecher = [{"fach": i["fach"]["name"], "kuerzel": i["fach"]["kuerzel"],
                          "wert": radar_daten["schueler"][k], "klasse": radar_daten["klasse"][k]}
                         for k, i in enumerate(faecher) if i["schnitt_prozent"] is not None]
    return render_template("schueler.html", a=a, s=a["schueler"], linien=linien, radar=radar_daten,
                           feedback=_feedback_laden(sid), klassen_schueler=klassen_schueler,
                           vergleich_faecher=vergleich_faecher,
                           befund=_profil_befunde(faecher, vergleich_faecher))


def _profil_befunde(faecher, vergleich):
    """Titel der Profil-Grafiken: jeweils die wichtigste Aussage statt des Diagrammtyps."""
    b = {}
    # Verlauf: stärkster Abfall (längste Serie, dann steilster Trend)
    fallend = sorted([i for i in faecher if i["anzahl"] >= 3 and (i["trend"] <= -4 or i["serie"] >= 2)],
                     key=lambda i: (-i["serie"], i["trend"]))
    if fallend:
        i = fallend[0]
        w = i["werte"]
        n = max(i["serie"], 1)
        teil = f"{i['fach']['name']} fällt seit {n} Test{'s' if n != 1 else ''} ({w[-(n + 1)]['prozent']} % → {w[-1]['prozent']} %)"
        rest = [x["fach"]["name"] for x in fallend[1:3]]
        b["verlauf"] = teil + (f"; auch {_aufzaehlung(rest)} {'sinkt' if len(rest) == 1 else 'sinken'}" if rest else "")
    elif faecher:
        b["verlauf"] = "Kein Fach fällt ab – die Leistungen sind stabil"
    else:
        b["verlauf"] = "Noch keine Ergebnisse"
    # Vergleich mit der Klasse
    unter = [v for v in vergleich if v["wert"] - v["klasse"] <= -8]
    ueber = [v for v in vergleich if v["wert"] - v["klasse"] >= 8]
    if unter:
        b["vergleich"] = "Deutlich unter Klassenschnitt in " + _aufzaehlung([v["fach"] for v in unter])
    elif ueber:
        b["vergleich"] = "Über Klassenschnitt in " + _aufzaehlung([v["fach"] for v in ueber])
    else:
        b["vergleich"] = "In allen Fächern nah am Klassenschnitt"
    # Zeugnisprognose
    mit = [i for i in faecher if i["zeugnis"]]
    krit = [i["fach"]["name"] for i in mit if i["zeugnis"] >= 5]
    knapp = [i["fach"]["name"] for i in mit if i["zeugnis"] == 4]
    if krit:
        b["prognose"] = "Voraussichtlich mangelhaft in " + _aufzaehlung(krit)
    elif knapp:
        b["prognose"] = "Alles mindestens ausreichend – knapp in " + _aufzaehlung(knapp)
    elif mit:
        b["prognose"] = "Alle Fächer voraussichtlich befriedigend oder besser"
    else:
        b["prognose"] = "Noch keine Prognose möglich"
    return b


def _aufzaehlung(namen):
    return namen[0] if len(namen) == 1 else ", ".join(namen[:-1]) + " und " + namen[-1]


@app.route("/api/schueler/<int:sid>/feedback", methods=["POST"])
def api_feedback(sid):
    D = daten()
    if sid not in D.schueler:
        return jsonify({"fehler": "Schüler:in nicht gefunden"}), 404
    a = D.schueler_analyse(sid)
    erg, quelle, hinweis = erzeuge_feedback(a)
    con = dbmod.get_db()
    con.execute("INSERT INTO feedback(schueler_id, rueckmeldung, massnahmen, quelle) VALUES (?,?,?,?)",
                (sid, erg["rueckmeldung"], json.dumps(erg["massnahmen"], ensure_ascii=False), quelle))
    con.commit()
    return jsonify({"ok": True, "quelle": quelle, "hinweis": hinweis, **erg})


# ------------------------------------------------------------------ Klassen
@app.route("/klassen")
def klassen():
    D = daten()
    karten = []
    for k in D.klassen.values():
        sids = [s["id"] for s in D.schueler.values() if s["klasse_id"] == k["id"]]
        an = [D.schueler_analyse(s) for s in sids]
        karten.append({"klasse": k, "n": len(sids),
                       "schnitt": mittel([x["schnitt"] for x in an]),
                       "rot": sum(1 for x in an if x["risiko"]["ampel"] == "rot"),
                       "gelb": sum(1 for x in an if x["risiko"]["ampel"] == "gelb"),
                       "tests": len(D.tests_klasse(k["id"]))})
    return render_template("klassen.html", karten=karten)


@app.route("/klassen/<int:kid>")
def klasse(kid):
    D = daten()
    k = D.klassen.get(kid) or abort(404)
    an = [D.schueler_analyse(s["id"]) for s in D.schueler.values() if s["klasse_id"] == kid]
    tests = sorted(D.tests_klasse(kid), key=lambda t: t["datum"], reverse=True)
    stats = {t["id"]: D.test_statistik(t["id"]) for t in tests}
    return render_template("klasse.html", k=k, analysen=an, tests=tests, stats=stats)


# ------------------------------------------------------------------ Tests / Cockpit
@app.route("/tests", methods=["GET", "POST"])
def tests():
    D = daten()
    if request.method == "POST":
        f = request.form
        try:
            kid, fid = int(f["klasse_id"]), int(f["fach_id"])
            titel = f.get("titel", "").strip()
            if not titel:
                raise ValueError("Bitte einen Titel angeben.")
            gesamt = parse_punkte(f.get("gesamtpunkte"))
            if not gesamt or gesamt <= 0:
                raise ValueError("Gesamtpunkte müssen größer als 0 sein.")
            datum_s = parse_datum(f.get("datum"), pflicht=True)
            nach = parse_datum(f.get("nachholtermin"))
            if kid not in D.klassen or fid not in D.faecher:
                raise ValueError("Unbekannte Klasse oder unbekanntes Fach.")
        except (ValueError, KeyError) as exc:
            flash(f"Test konnte nicht angelegt werden: {exc}", "fehler")
            return redirect(url_for("tests"))
        con = dbmod.get_db()
        cur = con.execute(
            "INSERT INTO test(klasse_id, fach_id, lehrkraft_id, titel, datum, gesamtpunkte, nachholtermin)"
            " VALUES (?,?,?,?,?,?,?)", (kid, fid, D.unterricht.get((kid, fid)), titel, datum_s, gesamt, nach))
        tid = cur.lastrowid
        for s in D.schueler.values():
            if s["klasse_id"] == kid:
                con.execute("INSERT INTO ergebnis(test_id, schueler_id) VALUES (?,?)", (tid, s["id"]))
        con.commit()
        flash("Test angelegt – Punkte können jetzt per Tastatur eingetragen werden.", "ok")
        return redirect(url_for("cockpit", tid=tid))
    kid = request.args.get("klasse", type=int)
    fid = request.args.get("fach", type=int)
    liste = [t for t in D.tests.values() if (not kid or t["klasse_id"] == kid) and (not fid or t["fach_id"] == fid)]
    liste.sort(key=lambda t: (t["datum"], t["id"]), reverse=True)
    stats = {t["id"]: D.test_statistik(t["id"]) for t in liste}
    fair = {t["id"]: D.fairness(t["id"])["stufe"] for t in liste}
    return render_template("tests.html", liste=liste, stats=stats, fair=fair, kid=kid, fid=fid,
                           heute_iso=heute().isoformat())


def _zeile(e, t):
    return {
        "id": e["id"], "schueler_id": e["schueler_id"], "name": sname(e["schueler"]),
        "punkte": e["punkte"], "status": e["status"], "bemerkung": e["bemerkung"] or "",
        "entschuldigt": e["entschuldigt"], "prozent": e["prozent"], "note": e["note"],
        "profil": url_for("schueler", sid=e["schueler_id"]),
    }


@app.route("/tests/<int:tid>")
def cockpit(tid):
    D = daten()
    t = D.tests.get(tid) or abort(404)
    zeilen = sorted(D.erg_test.get(tid, []), key=lambda e: (e["schueler"]["nachname"], e["schueler"]["vorname"]))
    if pseudo():
        zeilen.sort(key=lambda e: sname(e["schueler"]))
    fehlende = [s for s in D.schueler.values() if s["klasse_id"] == t["klasse_id"]
                and s["id"] not in {e["schueler_id"] for e in zeilen}]
    if fehlende:  # neue Schüler nachträglich ergänzen
        con = dbmod.get_db()
        for s in fehlende:
            con.execute("INSERT OR IGNORE INTO ergebnis(test_id, schueler_id) VALUES (?,?)", (tid, s["id"]))
        con.commit()
        return redirect(url_for("cockpit", tid=tid))
    return render_template("cockpit.html", t=t, zeilen=[_zeile(e, t) for e in zeilen],
                           stat=D.test_statistik(tid), fair=D.fairness(tid),
                           fokus=request.args.get("fokus", type=int))


@app.route("/api/tests/<int:tid>/ergebnis", methods=["POST"])
def api_ergebnis(tid):
    D = daten()
    t = D.tests.get(tid)
    if not t:
        return jsonify({"fehler": "Test nicht gefunden"}), 404
    data = request.get_json(silent=True) or {}
    try:
        sid = int(data.get("schueler_id"))
    except (TypeError, ValueError):
        return jsonify({"fehler": "Ungültige Schüler-ID"}), 400
    row = dbmod.get_db().execute("SELECT * FROM ergebnis WHERE test_id=? AND schueler_id=?", (tid, sid)).fetchone()
    if not row:
        return jsonify({"fehler": "Kein Ergebnis-Eintrag für diese:n Schüler:in"}), 404
    status = data.get("status", row["status"])
    if status not in STATUS_TEXT:
        return jsonify({"fehler": "Ungültiger Status"}), 400
    try:
        punkte = parse_punkte(data["punkte"]) if "punkte" in data else row["punkte"]
    except ValueError:
        return jsonify({"fehler": "Bitte eine Zahl eingeben (z. B. 12,5)."}), 400
    if punkte is not None:
        if punkte < 0 or punkte > t["gesamtpunkte"]:
            return jsonify({"fehler": f"Punkte müssen zwischen 0 und {fmt_zahl(t['gesamtpunkte'])} liegen."}), 400
        if abs(punkte * 2 - round(punkte * 2)) > 1e-9:
            return jsonify({"fehler": "Bitte nur ganze oder halbe Punkte eintragen."}), 400
    if status == "gefehlt":
        punkte = None
    bemerkung = data.get("bemerkung", row["bemerkung"])
    entsch = int(bool(data.get("entschuldigt", row["entschuldigt"])))
    con = dbmod.get_db()
    con.execute("UPDATE ergebnis SET punkte=?, status=?, bemerkung=?, entschuldigt=? WHERE id=?",
                (punkte, status, (bemerkung or "").strip() or None, entsch, row["id"]))
    con.commit()
    p = prozent(punkte, t["gesamtpunkte"]) if status != "gefehlt" else None
    n = note(punkte, t["gesamtpunkte"], t["grenzen_liste"]) if p is not None else None
    return jsonify({"ok": True, "punkte": punkte, "status": status, "prozent": p, "note": n,
                    "grenzfall": grenzfall(punkte, t["gesamtpunkte"], t["grenzen_liste"]) if n else None})


@app.route("/tests/<int:tid>/bearbeiten", methods=["POST"])
def test_bearbeiten(tid):
    D = daten()
    t = D.tests.get(tid) or abort(404)
    f = request.form
    try:
        titel = f.get("titel", "").strip() or t["titel"]
        gesamt = parse_punkte(f.get("gesamtpunkte"))
        if not gesamt or gesamt <= 0:
            raise ValueError("Gesamtpunkte müssen größer als 0 sein.")
        maxp = max([e["punkte"] or 0 for e in D.erg_test.get(tid, [])] + [0])
        if gesamt < maxp:
            raise ValueError(f"Es gibt bereits Ergebnisse mit {fmt_zahl(maxp)} Punkten.")
        datum_s = parse_datum(f.get("datum"), pflicht=True)
        nach = parse_datum(f.get("nachholtermin"))
    except ValueError as exc:
        flash(f"Änderung nicht gespeichert: {exc}", "fehler")
        return redirect(url_for("cockpit", tid=tid))
    con = dbmod.get_db()
    con.execute("UPDATE test SET titel=?, gesamtpunkte=?, datum=?, nachholtermin=? WHERE id=?",
                (titel, gesamt, datum_s, nach, tid))
    con.commit()
    flash("Testdaten gespeichert – alle Noten wurden neu berechnet.", "ok")
    return redirect(url_for("cockpit", tid=tid))


@app.route("/tests/<int:tid>/loeschen", methods=["POST"])
def test_loeschen(tid):
    D = daten()
    t = D.tests.get(tid) or abort(404)
    con = dbmod.get_db()
    con.execute("DELETE FROM test WHERE id=?", (tid,))
    con.commit()
    flash(f"Test „{t['titel']}“ wurde gelöscht.", "ok")
    return redirect(url_for("tests"))


# ------------------------------------------------------------------ Fairness
@app.route("/fairness")
def fairness():
    D = daten()
    alle = D.fairness_alle()
    reihen = {"auffaellig": 0, "beobachten": 1, "leicht": 2, "ok": 3}
    alle.sort(key=lambda f: (reihen[f["stufe"]], f["delta_individuell"] or 0))
    filt = request.args.get("stufe", "")
    zaehler = {k: sum(1 for f in alle if f["stufe"] == k) for k in reihen}
    if filt:
        alle = [f for f in alle if f["stufe"] == filt]
    elif not request.args.get("alle"):
        alle = [f for f in alle if f["stufe"] != "ok"] or alle
    return render_template("fairness.html", liste=alle, zaehler=zaehler, filt=filt,
                           zeigt_alle=bool(request.args.get("alle")))


@app.route("/fairness/<int:tid>")
def fairness_detail(tid):
    D = daten()
    t = D.tests.get(tid) or abort(404)
    fr = D.fairness(tid)
    bew = D.bewertet(tid)
    werte = [{"p": e["prozent"], "name": sname(e["schueler"]), "punkte": e["punkte"]} for e in bew]
    # Vergleich: Mittelwerte aller Tests der Klasse (für Balkendiagramm)
    vergleich = []
    for t2 in sorted(D.tests_klasse(t["klasse_id"]), key=lambda x: x["datum"]):
        b2 = D.bewertet(t2["id"])
        if len(b2) >= 5:
            vergleich.append({"label": f"{t2['fach']['kuerzel']} · {datum_de(t2['datum'], '%d.%m.')}",
                              "titel": t2["titel"], "wert": round(mittel([e["prozent"] for e in b2])),
                              "aktuell": t2["id"] == tid})
    for v, t2 in zip(vergleich, [x for x in sorted(D.tests_klasse(t["klasse_id"]), key=lambda x: x["datum"])
                                 if len(D.bewertet(x["id"])) >= 5]):
        v["gleiches_fach"] = t2["fach_id"] == t["fach_id"]
    standard = D.standard_grenzen
    # Titel des Vergleichsdiagramms: Abstand dieses Tests zu den übrigen
    if fr.get("klassen_mittel") is not None and fr.get("mittel") is not None:
        d = round(fr["mittel"] - fr["klassen_mittel"])
        vtitel = (f"Ø {round(fr['mittel'])} % – {abs(d)} Prozentpunkte {'unter' if d < 0 else 'über'} den übrigen Tests"
                  if abs(d) >= 3 else f"Ø {round(fr['mittel'])} % – im Rahmen der übrigen Tests der Klasse")
    else:
        vtitel = f"Alle Tests der {t['klasse']['name']} im Vergleich"
    return render_template("fairness_detail.html", t=t, fr=fr, werte=werte, vergleich=vergleich, vtitel=vtitel,
                           stat=D.test_statistik(tid), standard=standard,
                           aktuelle=t["grenzen_liste"])


@app.route("/api/tests/<int:tid>/schluessel", methods=["POST"])
def api_schluessel(tid):
    D = daten()
    t = D.tests.get(tid)
    if not t:
        return jsonify({"fehler": "Test nicht gefunden"}), 404
    data = request.get_json(silent=True) or {}
    con = dbmod.get_db()
    if data.get("reset"):
        con.execute("UPDATE test SET schluessel_id=NULL WHERE id=?", (tid,))
        if t["eigener_schluessel"]:
            con.execute("DELETE FROM schluessel WHERE id=? AND standard=0 AND id NOT IN "
                        "(SELECT schluessel_id FROM test WHERE schluessel_id IS NOT NULL)", (t["schluessel_id"],))
        con.commit()
        return jsonify({"ok": True, "meldung": "Standardschlüssel (IHK/MK45, bessere Note) wiederhergestellt."})
    try:
        gr = [int(x) for x in data.get("grenzen", [])]
    except (TypeError, ValueError):
        return jsonify({"fehler": "Ungültige Grenzwerte"}), 400
    if len(gr) != 5 or any(x < 0 or x > 100 for x in gr) or any(gr[i] <= gr[i + 1] for i in range(4)):
        return jsonify({"fehler": "Grenzen müssen von Note 1 bis 5 streng fallen und zwischen 0 und 100 % liegen."}), 400
    name = f"Angepasst: {t['klasse']['name']} {t['fach']['kuerzel']} – {t['titel']}"
    if t["eigener_schluessel"]:
        con.execute("UPDATE schluessel SET g1=?,g2=?,g3=?,g4=?,g5=?, name=? WHERE id=?", (*gr, name, t["schluessel_id"]))
    else:
        cur = con.execute("INSERT INTO schluessel(name, g1,g2,g3,g4,g5, standard) VALUES (?,?,?,?,?,?,0)", (name, *gr))
        con.execute("UPDATE test SET schluessel_id=? WHERE id=?", (cur.lastrowid, tid))
    con.commit()
    return jsonify({"ok": True, "meldung": "Angepasster Schlüssel gespeichert – Noten wurden überall neu berechnet."})


# ------------------------------------------------------------------ Nachschreiben
@app.route("/nachschreiben")
def nachschreiben():
    D = daten()
    kid = request.args.get("klasse", type=int)
    zustand = request.args.get("zustand", "")
    alle = D.nachschreiber()
    zaehler = {z: sum(1 for x in alle if x["zustand"] == z and (not kid or x["test"]["klasse_id"] == kid))
               for z in ("ueberfaellig", "bald", "ohne_termin", "geplant")}
    liste = [x for x in alle if (not kid or x["test"]["klasse_id"] == kid) and (not zustand or x["zustand"] == zustand)]
    erledigt = sorted([e for e in D.ergebnisse if e["status"] == "nachgeschrieben"
                       and (not kid or e["test"]["klasse_id"] == kid)],
                      key=lambda e: e["test"]["datum"], reverse=True)[:15]
    return render_template("nachschreiben.html", liste=liste, zaehler=zaehler, kid=kid, zustand=zustand,
                           erledigt=erledigt)


@app.route("/api/ergebnis/<int:eid>/termin", methods=["POST"])
def api_termin(eid):
    data = request.get_json(silent=True) or {}
    try:
        termin = parse_datum(data.get("datum"))
    except ValueError:
        return jsonify({"fehler": "Ungültiges Datum"}), 400
    con = dbmod.get_db()
    if not con.execute("SELECT 1 FROM ergebnis WHERE id=?", (eid,)).fetchone():
        return jsonify({"fehler": "Eintrag nicht gefunden"}), 404
    con.execute("UPDATE ergebnis SET nachschreibtermin=? WHERE id=?", (termin, eid))
    con.commit()
    return jsonify({"ok": True, "datum": termin, "datum_de": datum_de(termin)})


@app.route("/api/ergebnis/<int:eid>/erinnern", methods=["POST"])
def api_erinnern(eid):
    D = daten()
    e = next((x for x in D.nachschreiber() if x["id"] == eid), None)
    if not e:
        return jsonify({"fehler": "Kein offener Nachschreibtermin"}), 404
    con = dbmod.get_db()
    con.execute("UPDATE ergebnis SET erinnert_am=? WHERE id=?", (heute().isoformat(), eid))
    con.commit()
    t = e["test"]
    anrede = "Hallo" if pseudo() else f"Hallo {e['schueler']['vorname']}"
    text = (f"{anrede},\n\ndu hast den Test „{t['titel']}“ in {t['fach']['name']} vom {datum_de(t['datum'])} "
            f"verpasst. Dein Nachschreibtermin ist am {datum_de(e['termin'])}"
            f"{'' if e['termin'] else ' (bitte Termin vereinbaren)'}. "
            "Bitte bring alle benötigten Materialien mit"
            f"{'' if e['entschuldigt'] else ' und reiche eine Entschuldigung nach'}.\n\n"
            f"Viele Grüße\n{lname(t['lehrkraft'])}")
    return jsonify({"ok": True, "text": text, "erinnert_am": datum_de(heute().isoformat()),
                    "betreff": f"Nachschreibtermin {t['fach']['name']}: {t['titel']}"})


# ------------------------------------------------------------------ Schlüssel-Verwaltung
@app.route("/schluessel")
def schluessel_seite():
    D = daten()
    nutzung = {}
    for t in D.tests.values():
        if t["schluessel_id"]:
            nutzung.setdefault(t["schluessel_id"], []).append(t)
    return render_template("schluessel.html", schluessel=list(D.schluessel.values()), nutzung=nutzung)


@app.route("/schluessel/<int:kid>", methods=["POST"])
def schluessel_speichern(kid):
    con = dbmod.get_db()
    row = con.execute("SELECT * FROM schluessel WHERE id=?", (kid,)).fetchone() or abort(404)
    if request.form.get("aktion") == "loeschen":
        if row["standard"]:
            flash("Standardschlüssel können nicht gelöscht werden.", "fehler")
        else:
            con.execute("UPDATE test SET schluessel_id=NULL WHERE schluessel_id=?", (kid,))
            con.execute("DELETE FROM schluessel WHERE id=?", (kid,))
            con.commit()
            flash("Schlüssel gelöscht – betroffene Tests nutzen wieder den Standard.", "ok")
        return redirect(url_for("schluessel_seite"))
    try:
        gr = [int(request.form[f"g{i}"]) for i in range(1, 6)]
        if any(x < 0 or x > 100 for x in gr) or any(gr[i] <= gr[i + 1] for i in range(4)):
            raise ValueError
    except (KeyError, ValueError):
        flash("Ungültige Grenzen: Werte müssen von Note 1 bis 5 streng fallen (0–100 %).", "fehler")
        return redirect(url_for("schluessel_seite"))
    con.execute("UPDATE schluessel SET g1=?,g2=?,g3=?,g4=?,g5=? WHERE id=?", (*gr, kid))
    con.commit()
    flash(f"{row['name']} gespeichert – alle Noten der Schule sind sofort neu berechnet.", "ok")
    return redirect(url_for("schluessel_seite"))


# ------------------------------------------------------------------ Export
@app.route("/export")
def export():
    D = daten()
    tests_sorted = sorted(D.tests.values(), key=lambda t: t["datum"], reverse=True)
    return render_template("export.html", tests=tests_sorted, schueler_liste=list(D.schueler.values()))


@app.route("/export/notenspiegel/<int:tid>")
def export_notenspiegel(tid):
    D = daten()
    t = D.tests.get(tid) or abort(404)
    zeilen = sorted(D.erg_test.get(tid, []), key=lambda e: sname(e["schueler"]))
    return render_template("export/notenspiegel.html", t=t, stat=D.test_statistik(tid), zeilen=zeilen)


@app.route("/export/klasse/<int:kid>")
def export_klasse(kid):
    D = daten()
    k = D.klassen.get(kid) or abort(404)
    an = sorted([D.schueler_analyse(s["id"]) for s in D.schueler.values() if s["klasse_id"] == kid],
                key=lambda a: sname(a["schueler"]))
    return render_template("export/klasse.html", k=k, analysen=an, faecher=list(D.faecher.values()))


@app.route("/export/elterngespraech/<int:sid>")
def export_eltern(sid):
    D = daten()
    if sid not in D.schueler:
        abort(404)
    a = D.schueler_analyse(sid)
    fb = _feedback_laden(sid)
    if not fb:
        from ki import regelbasiert
        fb = {**regelbasiert(a), "quelle": "regelbasiert", "erstellt_am": None}
    return render_template("export/elterngespraech.html", a=a, s=a["schueler"], fb=fb)


# ------------------------------------------------------------------ Sonstiges
@app.route("/pseudonym", methods=["POST"])
def pseudonym():
    session["pseudo"] = not pseudo()
    flash("Pseudonym-Modus aktiv – Namen werden als Kürzel angezeigt." if session["pseudo"]
          else "Pseudonym-Modus aus – Klarnamen sichtbar.", "ok")
    ziel = request.form.get("weiter") or request.referrer or url_for("dashboard")
    if not ziel.startswith("/") and not ziel.startswith(request.host_url):
        ziel = url_for("dashboard")
    return redirect(ziel)


@app.route("/api/suche")
def api_suche():
    D = daten()
    q = (request.args.get("q") or "").strip().lower()
    if len(q) < 2:
        return jsonify([])
    treffer = []
    for s in D.schueler.values():
        if q in sname(s).lower():
            a = D.schueler_analyse(s["id"])
            treffer.append({"name": sname(s), "klasse": s["klasse"]["name"], "ampel": a["risiko"]["ampel"],
                            "url": url_for("schueler", sid=s["id"])})
        if len(treffer) >= 8:
            break
    return jsonify(treffer)


@app.errorhandler(404)
def nicht_gefunden(_e):
    if request.path.startswith("/api/"):
        return jsonify({"fehler": "Nicht gefunden"}), 404
    return render_template("fehler.html", code=404, titel="Seite nicht gefunden",
                           text="Diese Seite gibt es nicht (mehr). Vielleicht wurde der Eintrag gelöscht."), 404


@app.errorhandler(500)
def serverfehler(_e):
    if request.path.startswith("/api/"):
        return jsonify({"fehler": "Interner Fehler – bitte erneut versuchen."}), 500
    return render_template("fehler.html", code=500, titel="Da ist etwas schiefgelaufen",
                           text="Ein unerwarteter Fehler ist aufgetreten. Bitte lade die Seite neu."), 500


def vorbereiten():
    if not dbmod.db_exists():
        print("Keine Datenbank gefunden – erzeuge Demo-Daten …")
        import seed
        seed.seed()


if __name__ == "__main__":
    vorbereiten()
    port = int(os.environ.get("PORT", 5000))
    print(f"\n  Lernradar läuft auf  http://127.0.0.1:{port}\n")
    app.run(host=os.environ.get("HOST", "127.0.0.1"), port=port, debug=os.environ.get("FLASK_DEBUG") == "1")
