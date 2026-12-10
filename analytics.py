"""Auswertungen: alle Noten werden hier zur Laufzeit berechnet – nichts davon wird gespeichert."""
import datetime as dt
import math
import statistics
from collections import defaultdict

from flask import g

from grading import fmt_zahl, grenzfall, note, prozent

HEUTE_OVERRIDE = None


def heute():
    return HEUTE_OVERRIDE or dt.date.today()


def d(s):
    return dt.date.fromisoformat(s) if s else None


def mittel(xs):
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


def steigung(ys):
    """Lineare Regression über den Index (Einheit pro Test)."""
    n = len(ys)
    if n < 2:
        return 0.0
    mx = (n - 1) / 2
    my = sum(ys) / n
    num = sum((i - mx) * (y - my) for i, y in enumerate(ys))
    den = sum((i - mx) ** 2 for i in range(n))
    return num / den if den else 0.0


def zeugnisnote(x):
    """Pädagogische Rundung: x,5 wird zugunsten der Schülerin/des Schülers abgerundet."""
    if x is None:
        return None
    return int(min(6, max(1, math.ceil(x - 0.5))))


class Daten:
    """Lädt den kompletten Datenbestand einmal pro Request und berechnet Noten dynamisch."""

    def __init__(self, db):
        self.db = db
        self.schule = dict(db.execute("SELECT * FROM schule LIMIT 1").fetchone() or {})
        self.jahrgaenge = {r["id"]: dict(r) for r in db.execute("SELECT * FROM jahrgang ORDER BY stufe")}
        self.lehrkraefte = {r["id"]: dict(r) for r in db.execute("SELECT * FROM lehrkraft ORDER BY nachname")}
        self.klassen = {}
        for r in db.execute("SELECT * FROM klasse ORDER BY name"):
            k = dict(r)
            k["jahrgang"] = self.jahrgaenge.get(k["jahrgang_id"])
            k["klassenlehrer"] = self.lehrkraefte.get(k["klassenlehrer_id"])
            self.klassen[k["id"]] = k
        self.faecher = {r["id"]: dict(r) for r in db.execute("SELECT * FROM fach ORDER BY id")}
        self.schueler = {}
        for r in db.execute("SELECT * FROM schueler ORDER BY nachname, vorname"):
            s = dict(r)
            s["klasse"] = self.klassen[s["klasse_id"]]
            self.schueler[s["id"]] = s
        self.schluessel = {r["id"]: dict(r) for r in db.execute("SELECT * FROM schluessel ORDER BY id")}
        self.standard_grenzen = [self.grenzen(s) for s in self.schluessel.values() if s["standard"]]
        if not self.standard_grenzen:
            self.standard_grenzen = [[92, 81, 67, 50, 30]]
        self.unterricht = {(r["klasse_id"], r["fach_id"]): r["lehrkraft_id"]
                           for r in db.execute("SELECT * FROM unterricht")}

        self.tests = {}
        for r in db.execute("SELECT * FROM test ORDER BY datum, id"):
            t = dict(r)
            t["klasse"] = self.klassen[t["klasse_id"]]
            t["fach"] = self.faecher[t["fach_id"]]
            t["lehrkraft"] = self.lehrkraefte.get(t["lehrkraft_id"])
            if t["schluessel_id"] and t["schluessel_id"] in self.schluessel:
                sch = self.schluessel[t["schluessel_id"]]
                t["grenzen_liste"] = [self.grenzen(sch)]
                t["schluessel_name"] = sch["name"]
                t["eigener_schluessel"] = True
            else:
                t["grenzen_liste"] = self.standard_grenzen
                t["schluessel_name"] = "IHK / MK45 (bessere Note)"
                t["eigener_schluessel"] = False
            self.tests[t["id"]] = t

        self.ergebnisse = []
        self.erg_test = defaultdict(list)
        self.erg_schueler = defaultdict(list)
        for r in db.execute("SELECT * FROM ergebnis"):
            e = dict(r)
            t = self.tests.get(e["test_id"])
            s = self.schueler.get(e["schueler_id"])
            if not t or not s:
                continue
            e["test"] = t
            e["schueler"] = s
            if e["punkte"] is not None and e["status"] in ("geschrieben", "nachgeschrieben"):
                e["prozent"] = prozent(e["punkte"], t["gesamtpunkte"])
                e["note"] = note(e["punkte"], t["gesamtpunkte"], t["grenzen_liste"])
            else:
                e["prozent"] = None
                e["note"] = None
            self.ergebnisse.append(e)
            self.erg_test[t["id"]].append(e)
            self.erg_schueler[s["id"]].append(e)
        for lst in self.erg_schueler.values():
            lst.sort(key=lambda e: (e["test"]["datum"], e["test"]["id"]))
        self._analyse_cache = {}

    @staticmethod
    def grenzen(s):
        return [s["g1"], s["g2"], s["g3"], s["g4"], s["g5"]]

    def bewertet(self, tid):
        return [e for e in self.erg_test.get(tid, []) if e["note"] is not None]

    def tests_klasse(self, kid):
        return [t for t in self.tests.values() if t["klasse_id"] == kid]

    # ------------------------------------------------------------------ Tests
    def test_statistik(self, tid):
        t = self.tests[tid]
        alle = self.erg_test.get(tid, [])
        bew = [e for e in alle if e["note"] is not None]
        vert = {n: 0 for n in range(1, 7)}
        for e in bew:
            vert[e["note"]] += 1
        noten = [e["note"] for e in bew]
        pcts = [e["prozent"] for e in bew]
        return {
            "n": len(alle),
            "bewertet": len(bew),
            "gefehlt": sum(1 for e in alle if e["status"] == "gefehlt"),
            "nachgeschrieben": sum(1 for e in alle if e["status"] == "nachgeschrieben"),
            "offen": sum(1 for e in alle if e["status"] == "geschrieben" and e["punkte"] is None),
            "verteilung": vert,
            "schnitt": mittel(noten),
            "schnitt_prozent": mittel(pcts),
            "median_prozent": statistics.median(pcts) if pcts else None,
            "quote56": (sum(1 for n in noten if n >= 5) / len(noten)) if noten else None,
            "schnitt_punkte": mittel([e["punkte"] for e in bew]),
            "test": t,
        }

    def grenzfaelle(self, tid):
        t = self.tests[tid]
        out = []
        for e in self.bewertet(tid):
            gf = grenzfall(e["punkte"], t["gesamtpunkte"], t["grenzen_liste"])
            if gf:
                out.append({"ergebnis": e, **gf})
        out.sort(key=lambda x: (x["bis_besser"] or {"fehlt": 9})["fehlt"])
        return out

    # ---------------------------------------------------------- Schüler-Analyse
    def schueler_analyse(self, sid):
        if sid in self._analyse_cache:
            return self._analyse_cache[sid]
        s = self.schueler[sid]
        ergs = self.erg_schueler.get(sid, [])
        faecher = {}
        for fid, f in self.faecher.items():
            werte = [e for e in ergs if e["test"]["fach_id"] == fid and e["note"] is not None]
            pcts = [e["prozent"] for e in werte]
            noten = [e["note"] for e in werte]
            info = {"fach": f, "werte": werte, "anzahl": len(werte),
                    "schnitt_note": mittel(noten), "schnitt_prozent": mittel(pcts),
                    "trend": steigung(pcts) if len(pcts) >= 3 else 0.0,
                    "serie": 0, "prognose": None, "zeugnis": None}
            # Serie: wie oft in Folge verschlechtert (am Ende der Reihe)
            serie = 0
            for i in range(len(pcts) - 1, 0, -1):
                if pcts[i] < pcts[i - 1] - 1:
                    serie += 1
                else:
                    break
            info["serie"] = serie
            if noten:
                gew = [1 + 0.25 * i for i in range(len(noten))]
                wm = sum(n * w for n, w in zip(noten, gew)) / sum(gew)
                if len(noten) >= 3:
                    sl = steigung(noten)
                    naechste = mittel(noten) + sl * ((len(noten) - 1) / 2 + 1)
                    prog = 0.75 * wm + 0.25 * max(1, min(6, naechste))
                else:
                    prog = wm
                info["prognose"] = max(1.0, min(6.0, prog))
                info["zeugnis"] = zeugnisnote(info["prognose"])
            faecher[fid] = info

        fehl = [e for e in ergs if e["status"] in ("gefehlt", "nachgeschrieben")]
        offen = [e for e in ergs if e["status"] == "gefehlt"]
        unent = [e for e in fehl if not e["entschuldigt"]]
        bew = [e for e in ergs if e["note"] is not None]
        n5 = [e for e in bew if e["note"] == 5]
        n6 = [e for e in bew if e["note"] == 6]

        # -------- Risiko-Score --------
        gruende = []  # (punkte, kurz, lang, kategorie)
        trend_pkte = []
        for info in faecher.values():
            if info["anzahl"] >= 3 and info["trend"] <= -4:
                p = min(20, (-info["trend"] - 2) * 2.5) + min(12, 4 * info["serie"] if info["serie"] >= 2 else 0)
                fk = info["fach"]["name"]
                w = info["werte"]
                if info["serie"] >= 2:
                    erste = w[-(info["serie"] + 1)]["prozent"]
                    kurz = f"{info['serie']} Tests in Folge schlechter ({fk})"
                    lang = (f"{fk}: {info['serie']} Tests in Folge schlechter "
                            f"({erste} % → {w[-1]['prozent']} %)")
                else:
                    kurz = f"Abwärtstrend in {fk}"
                    lang = f"{fk}: Abwärtstrend um {fmt_zahl(-info['trend'])} Prozentpunkte pro Test"
                if info["werte"][-1]["prozent"] >= 75:
                    p *= 0.5  # Niveau noch gut: Trend beobachten, aber weniger gewichten
                trend_pkte.append((p, kurz, lang, "trend"))
        trend_pkte.sort(key=lambda x: -x[0])
        for i, tp in enumerate(trend_pkte):
            gruende.append((tp[0] * (1 if i == 0 else 0.5),) + tp[1:])

        if n5 or n6:
            p = min(25, 4 * len(n5) + 8 * len(n6))
            proFach = defaultdict(int)
            for e in n5 + n6:
                proFach[e["test"]["fach"]["kuerzel"]] += 1
            detail = ", ".join(f"{v}× {k}" for k, v in sorted(proFach.items(), key=lambda x: -x[1]))
            anz = len(n5) + len(n6)
            gruende.append((p, f"{anz}× Note 5/6",
                            f"{anz}× Note 5 oder 6 im Schuljahr ({detail})", "noten"))

        if fehl:
            p = min(20, 4 * len(fehl) + 3 * len(unent) + 2 * len(offen))
            if len(fehl) >= 2 or unent:
                teile = [f"{len(fehl)} Fehltermin{'e' if len(fehl) != 1 else ''}"]
                if unent:
                    teile.append(f"{len(unent)} unentschuldigt")
                if offen:
                    teile.append(f"{len(offen)} noch nicht nachgeschrieben")
                gruende.append((p, f"{len(fehl)} Fehltermine", ", ".join(teile), "fehlzeiten"))
            else:
                gruende.append((p, "1 Fehltermin", "1 Fehltermin (entschuldigt)", "fehlzeiten"))

        kritisch = [i for i in faecher.values() if i["zeugnis"] and i["zeugnis"] >= 5]
        sechs = [i for i in kritisch if i["zeugnis"] == 6]
        kipp = [i for i in faecher.values() if i["prognose"] and 4.0 <= i["prognose"] < 4.5]
        versetzung = "ok"
        if sechs or len(kritisch) >= 2:
            versetzung = "gefaehrdet"
            namen = " und ".join(f"{i['fach']['name']} ({i['zeugnis']})" for i in kritisch)
            gruende.append((25, "Versetzung gefährdet", f"Versetzung gefährdet: Prognose {namen}", "versetzung"))
        elif len(kritisch) == 1:
            versetzung = "ausgleich"
            i = kritisch[0]
            gruende.append((14, f"{i['fach']['name']} akut gefährdet",
                            f"{i['fach']['name']} akut gefährdet (Prognose {fmt_zahl(i['prognose'])}) – "
                            "Ausgleich durch ein anderes Fach nötig", "versetzung"))
        akut = [i for i in faecher.values()
                if i["werte"] and i["werte"][-1]["note"] >= 5 and (i["serie"] >= 2 or i["trend"] <= -6)
                and i not in kritisch]
        for i in akut:
            gruende.append((12, f"{i['fach']['name']} akut gefährdet",
                            f"{i['fach']['name']} akut gefährdet: zuletzt Note {i['werte'][-1]['note']} "
                            f"({i['werte'][-1]['prozent']} %), Prognose {fmt_zahl(i['prognose'])}", "versetzung"))
        kipp = [i for i in kipp if i not in akut]
        if kipp:
            gruende.append((min(8, 4 * len(kipp)), "Fächer auf der Kippe",
                            "Auf der Kippe zur 5: " + ", ".join(
                                f"{i['fach']['name']} ({fmt_zahl(i['prognose'])})" for i in kipp), "versetzung"))

        score = int(round(min(100, sum(gg[0] for gg in gruende))))
        ampel = "rot" if score >= 50 else ("gelb" if score >= 25 else "gruen")
        gruende.sort(key=lambda x: -x[0])
        if gruende:
            # Kurzfassung: stärkster Grund + (falls vorhanden) die Versetzungs-/Fachwarnung
            zweiter = next((gg for gg in gruende[1:] if gg[3] == "versetzung"), gruende[1] if len(gruende) > 1 else None)
            kurz = ", ".join(gg[1] for gg in [gruende[0], zweiter] if gg)
        else:
            kurz = "Keine Auffälligkeiten"

        alle_noten = [e["note"] for e in bew]
        mit_daten = [i for i in faecher.values() if i["schnitt_prozent"] is not None]
        staerken = sorted(mit_daten, key=lambda i: -i["schnitt_prozent"])[:2]
        schwaechen = sorted(mit_daten, key=lambda i: i["schnitt_prozent"])[:2]
        res = {
            "schueler": s, "faecher": faecher, "ergebnisse": ergs,
            "fehltermine": fehl, "offen": offen, "unentschuldigt": unent,
            "n5": len(n5), "n6": len(n6),
            "schnitt": mittel(alle_noten),
            "schnitt_prozent": mittel([e["prozent"] for e in bew]),
            "risiko": {"score": score, "ampel": ampel, "kurz": kurz,
                       "gruende": [{"punkte": round(gg[0]), "kurz": gg[1], "text": gg[2], "kategorie": gg[3]}
                                   for gg in gruende]},
            "versetzung": versetzung, "akut": [i["fach"]["name"] for i in akut],
            "staerken": staerken, "schwaechen": schwaechen,
        }
        self._analyse_cache[sid] = res
        return res

    def alle_analysen(self):
        return [self.schueler_analyse(sid) for sid in self.schueler]

    # ---------------------------------------------------------------- Fairness
    def fairness(self, tid):
        t = self.tests[tid]
        bew = self.bewertet(tid)
        res = {"test": t, "stufe": "zu_wenig", "hinweise": [], "n": len(bew), "mittel": None,
               "z": None, "delta_individuell": None, "delta_parallel": None, "klassen_mittel": None,
               "parallel": [], "vorschlag": 0}
        if len(bew) < 5:
            return res
        m = mittel([e["prozent"] for e in bew])
        res["mittel"] = m

        andere = []
        for t2 in self.tests_klasse(t["klasse_id"]):
            if t2["id"] == tid:
                continue
            b2 = self.bewertet(t2["id"])
            if len(b2) >= 5:
                andere.append((t2, mittel([e["prozent"] for e in b2])))
        if len(andere) >= 3:
            ms = [x[1] for x in andere]
            km = mittel(ms)
            sd = statistics.pstdev(ms) or 1.0
            res["klassen_mittel"] = km
            res["z"] = (m - km) / sd

        # individueller Vergleich: dieselben Schüler in ihren anderen Tests
        deltas = []
        for e in bew:
            eigene = [x for x in self.erg_schueler[e["schueler_id"]]
                      if x["prozent"] is not None and x["test_id"] != tid]
            gleiches_fach = [x["prozent"] for x in eigene if x["test"]["fach_id"] == t["fach_id"]]
            basis = gleiches_fach if len(gleiches_fach) >= 2 else [x["prozent"] for x in eigene]
            if basis:
                deltas.append(e["prozent"] - mittel(basis))
        if deltas:
            res["delta_individuell"] = mittel(deltas)

        # Parallelklassen: gleiches Fach, gleicher Jahrgang, gleicher Titel oder ±14 Tage
        par = []
        for t2 in self.tests.values():
            if (t2["id"] != tid and t2["fach_id"] == t["fach_id"] and t2["klasse_id"] != t["klasse_id"]
                    and t2["klasse"]["jahrgang_id"] == t["klasse"]["jahrgang_id"]
                    and (t2["titel"] == t["titel"] or abs((d(t2["datum"]) - d(t["datum"])).days) <= 14)):
                b2 = self.bewertet(t2["id"])
                if len(b2) >= 5:
                    par.append({"test": t2, "mittel": mittel([e["prozent"] for e in b2])})
        res["parallel"] = par
        if par:
            res["delta_parallel"] = m - mittel([p["mittel"] for p in par])

        di = res["delta_individuell"] or 0
        z = res["z"] if res["z"] is not None else 0
        dp = res["delta_parallel"]
        if di <= -12 or (z <= -2.5 and di <= -9) or (dp is not None and dp <= -15 and di <= -9):
            stufe = "auffaellig"
        elif di <= -8 or (z <= -2 and di <= -5):
            stufe = "beobachten"
        elif di >= 10 or (z >= 2.5 and di >= 6):
            stufe = "leicht"
        else:
            stufe = "ok"
        res["stufe"] = stufe

        h = []
        if res["klassen_mittel"] is not None:
            diff = m - res["klassen_mittel"]
            h.append(f"Schnitt {round(m)} % – {fmt_zahl(abs(diff))} Prozentpunkte "
                     f"{'unter' if diff < 0 else 'über'} dem Mittel der übrigen Tests der Klasse "
                     f"({round(res['klassen_mittel'])} %, z = {fmt_zahl(res['z'], 1)}).")
        if res["delta_individuell"] is not None:
            h.append(f"Dieselben Schüler:innen erreichten im Mittel {fmt_zahl(abs(di))} Prozentpunkte "
                     f"{'weniger' if di < 0 else 'mehr'} als in ihren übrigen Tests.")
        for p in par:
            h.append(f"Parallelklasse {p['test']['klasse']['name']} ('{p['test']['titel']}', "
                     f"{d(p['test']['datum']).strftime('%d.%m.')}): Schnitt {round(p['mittel'])} %.")
        res["hinweise"] = h
        if stufe in ("auffaellig", "beobachten") and di < 0:
            res["vorschlag"] = int(round(min(20, -di * 0.6)))
        return res

    def fairness_alle(self):
        out = [self.fairness(tid) for tid in self.tests]
        return [f for f in out if f["stufe"] != "zu_wenig"]

    # ------------------------------------------------------------- Dashboard
    def heatmap(self):
        zellen = {}
        for k in self.klassen.values():
            for f in self.faecher.values():
                noten = [e["note"] for t in self.tests_klasse(k["id"]) if t["fach_id"] == f["id"]
                         for e in self.bewertet(t["id"])]
                zellen[(k["id"], f["id"])] = {"schnitt": mittel(noten), "n": len(noten)}
        return zellen

    def trend(self):
        """Durchschnittsnote je Jahrgang in 14-Tage-Abschnitten seit Schuljahresbeginn."""
        bew = [e for e in self.ergebnisse if e["note"] is not None]
        if not bew:
            return {"labels": [], "reihen": []}
        start = min(d(e["test"]["datum"]) for e in bew)
        start = start - dt.timedelta(days=start.weekday())
        def bucket(e):
            return (d(e["test"]["datum"]) - start).days // 14
        nb = max(bucket(e) for e in bew) + 1
        labels = [(start + dt.timedelta(days=14 * i)).strftime("%d.%m.") for i in range(nb)]
        reihen = []
        gruppen = [("Schule gesamt", None)] + [(j["name"].split(" (")[0], j["id"]) for j in self.jahrgaenge.values()]
        for name, jid in gruppen:
            werte = [[] for _ in range(nb)]
            for e in bew:
                if jid is None or e["test"]["klasse"]["jahrgang_id"] == jid:
                    werte[bucket(e)].append(e["note"])
            reihen.append({"name": name, "werte": [round(mittel(w), 2) if w else None for w in werte]})
        return {"labels": labels, "reihen": reihen}

    def nachschreiber(self):
        out = []
        for e in self.ergebnisse:
            if e["status"] != "gefehlt":
                continue
            termin = e["nachschreibtermin"] or e["test"]["nachholtermin"]
            td = d(termin)
            if not td:
                zustand = "ohne_termin"
            elif td < heute():
                zustand = "ueberfaellig"
            elif (td - heute()).days <= 7:
                zustand = "bald"
            else:
                zustand = "geplant"
            out.append({**e, "termin": termin, "zustand": zustand})
        reihen = {"ueberfaellig": 0, "bald": 1, "ohne_termin": 2, "geplant": 3}
        out.sort(key=lambda x: (reihen[x["zustand"]], x["termin"] or "9999"))
        return out


def daten():
    """Pro Request gecachter Datenbestand."""
    from db import get_db
    if "daten" not in g:
        g.daten = Daten(get_db())
    return g.daten
