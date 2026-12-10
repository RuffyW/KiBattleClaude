"""Seed-Skript: erzeugt eine realistische Demo-Schule.

Aufruf:  python seed.py          (legt lernradar.db neu an)
"""
import datetime as dt
import os
import random

import db as dbmod

HEUTE = dt.date(2026, 12, 10)
RNG = random.Random(20261210)

VORNAMEN = [
    "Lukas", "Leon", "Finn", "Elias", "Noah", "Paul", "Ben", "Luis", "Felix", "Jonas",
    "Maximilian", "Henry", "Emil", "Theo", "Anton", "Jakob", "Moritz", "David", "Niklas", "Tim",
    "Mia", "Emma", "Hannah", "Sofia", "Lina", "Lea", "Marie", "Emilia", "Anna", "Clara",
    "Lena", "Laura", "Johanna", "Sarah", "Amelie", "Leonie", "Nele", "Ida", "Paula", "Zoe",
    "Can", "Deniz", "Elif", "Yusuf", "Aylin", "Mehmet", "Ali", "Selin", "Mila", "Jana",
    "Ole", "Malte", "Mats", "Fynn", "Julian", "Kerem", "Milan", "Luca", "Tom", "Nico",
]
NACHNAMEN = [
    "Müller", "Schmidt", "Schneider", "Fischer", "Weber", "Meyer", "Wagner", "Becker",
    "Schulz", "Hoffmann", "Schäfer", "Koch", "Bauer", "Richter", "Klein", "Wolf",
    "Schröder", "Neumann", "Schwarz", "Zimmermann", "Braun", "Krüger", "Hofmann", "Hartmann",
    "Lange", "Schmitt", "Werner", "Krause", "Meier", "Lehmann", "Schmid", "Schulze",
    "Maier", "Köhler", "Herrmann", "König", "Walter", "Mayer", "Huber", "Kaiser",
    "Fuchs", "Peters", "Lang", "Scholz", "Möller", "Weiß", "Jung", "Hahn", "Yilmaz",
    "Kaya", "Demir", "Şahin", "Nowak", "Kowalski", "Popescu", "Ivanova", "Rossi",
]

FAECHER = [
    # name, kuerzel, hauptfach
    ("Mathematik", "M", 1),
    ("Deutsch", "D", 1),
    ("Englisch", "E", 1),
    ("Anwendungsentwicklung", "AE", 1),
    ("IT-Systeme", "ITS", 0),
]

TESTTITEL = {
    "M": ["Lineare Funktionen", "Quadratische Funktionen", "Gleichungssysteme", "Exponentialfunktionen"],
    "D": ["Erörterung", "Sachtextanalyse", "Geschäftsbrief & E-Mail", "Protokoll und Bericht"],
    "E": ["Business Vocabulary", "Reading Comprehension", "Technical Documentation", "Customer Support Emails"],
    "AE": ["Kontrollstrukturen", "Arrays & Schleifen", "Objektorientierung", "SQL-Grundlagen"],
    "ITS": ["Zahlensysteme", "Netzwerkgrundlagen", "Subnetting", "Hardware & Schnittstellen"],
}

LEHRKRAEFTE = [
    ("Sabine", "Krämer", "KRÄ"), ("Thomas", "Albrecht", "ALB"), ("Miriam", "Engel", "ENG"),
    ("Daniel", "Vogt", "VOG"), ("Katrin", "Brandt", "BRA"), ("Stefan", "Lorenz", "LOR"),
    ("Ayşe", "Öztürk", "ÖZT"), ("Michael", "Seidel", "SEI"), ("Julia", "Winter", "WIN"),
    ("Frank", "Busch", "BUS"),
]

# Testwochen (Tage nach Schuljahresbeginn) für Test 1-4, pro Fach leicht versetzt
TEST_OFFSETS = [12, 37, 62, 86]
SCHULSTART = dt.date(2026, 9, 1)

# Auffällige Tests: (Klasse, Fachkürzel, Testindex) -> Schwierigkeitsverschiebung in %-Punkten
AUSREISSER = {
    ("IT10b", "M", 2): -25,    # unfair schwer – Parallelklasse schrieb denselben Test normal
    ("IT12a", "AE", 1): -19,   # deutlich zu schwer
    ("IT11b", "E", 3): +15,    # auffällig leicht
}


def runde_halb(x):
    return round(x * 2) / 2


def clamp(x, lo, hi):
    return max(lo, min(hi, x))


def seed(path=None):
    path = path or dbmod.DB_PATH
    for datei in (path, path + "-wal", path + "-shm"):
        if os.path.exists(datei):
            os.remove(datei)
    con = dbmod.connect(path)
    dbmod.init_schema(con)
    cur = con.cursor()

    cur.execute("INSERT INTO schule(name, ort, schuljahr) VALUES (?,?,?)",
                ("Berufsfachschule für Informationstechnik", "Lindenau", "2026/27"))
    schule_id = cur.lastrowid

    # Notenschlüssel (Standard: bessere Note aus IHK und MK45)
    cur.execute("INSERT INTO schluessel(name, code, g1,g2,g3,g4,g5, standard) VALUES (?,?,?,?,?,?,?,1)",
                ("IHK-Schlüssel", "IHK", 92, 81, 67, 50, 30))
    cur.execute("INSERT INTO schluessel(name, code, g1,g2,g3,g4,g5, standard) VALUES (?,?,?,?,?,?,?,1)",
                ("MK45-Schlüssel", "MK45", 91, 77, 63, 46, 24))

    lk_ids = []
    for vn, nn, kz in LEHRKRAEFTE:
        cur.execute("INSERT INTO lehrkraft(vorname, nachname, kuerzel, email) VALUES (?,?,?,?)",
                    (vn, nn, kz, f"{kz.lower()}@bfs-it-lindenau.example"))
        lk_ids.append(cur.lastrowid)

    fach_ids = {}
    for name, kz, hf in FAECHER:
        cur.execute("INSERT INTO fach(name, kuerzel, hauptfach) VALUES (?,?,?)", (name, kz, hf))
        fach_ids[kz] = cur.lastrowid

    # Fachlehrkräfte (pro Fach zwei Lehrkräfte, abwechselnd über die Klassen)
    fach_lk = {
        "M": [lk_ids[0], lk_ids[5]], "D": [lk_ids[1], lk_ids[6]], "E": [lk_ids[2], lk_ids[7]],
        "AE": [lk_ids[3], lk_ids[8]], "ITS": [lk_ids[4], lk_ids[9]],
    }

    jahrgaenge = [(10, "Jahrgang 10 (Unterstufe)"), (11, "Jahrgang 11 (Mittelstufe)"),
                  (12, "Jahrgang 12 (Oberstufe)")]
    klassen = []
    for stufe, jname in jahrgaenge:
        cur.execute("INSERT INTO jahrgang(schule_id, name, stufe) VALUES (?,?,?)", (schule_id, jname, stufe))
        jid = cur.lastrowid
        for buchst in "ab":
            kname = f"IT{stufe}{buchst}"
            kl_lk = lk_ids[(len(klassen) * 3) % len(lk_ids)]
            cur.execute("INSERT INTO klasse(jahrgang_id, name, klassenlehrer_id) VALUES (?,?,?)",
                        (jid, kname, kl_lk))
            klassen.append({"id": cur.lastrowid, "name": kname, "stufe": stufe, "idx": len(klassen)})

    for k in klassen:
        for kz, fid in fach_ids.items():
            cur.execute("INSERT INTO unterricht VALUES (?,?,?)",
                        (k["id"], fid, fach_lk[kz][k["idx"] % 2]))

    # ---------- Schüler ----------
    genutzt = set()
    profile = {}  # schueler_id -> Leistungsprofil
    for k in klassen:
        anzahl = 20
        for _ in range(anzahl):
            while True:
                vn, nn = RNG.choice(VORNAMEN), RNG.choice(NACHNAMEN)
                if (vn, nn) not in genutzt:
                    genutzt.add((vn, nn))
                    break
            cur.execute("INSERT INTO schueler(klasse_id, vorname, nachname) VALUES (?,?,?)",
                        (k["id"], vn, nn))
            sid = cur.lastrowid
            basis = clamp(RNG.gauss(68, 11), 38, 93)
            offs = {kz: RNG.gauss(0, 7) for kz in fach_ids}
            trend = {kz: RNG.gauss(0, 1.2) for kz in fach_ids}
            fehlquote = 0.035
            r = RNG.random()
            if r < 0.12:  # Abwärtstrend in 1–2 Fächern
                for kz in RNG.sample(list(fach_ids), RNG.choice([1, 2])):
                    trend[kz] = RNG.uniform(-11, -6)
            elif r < 0.20:  # Aufwärtstrend
                trend[RNG.choice(list(fach_ids))] = RNG.uniform(4, 8)
            if RNG.random() < 0.07:
                fehlquote = RNG.uniform(0.18, 0.28)  # häufige Fehlzeiten
            profile[sid] = {"basis": basis, "offs": offs, "trend": trend, "fehlquote": fehlquote,
                            "klasse": k["name"], "fix": {}, "fehlt_fix": set(), "unentsch": False}

    # ---------- Demo-Hauptfiguren mit festen Verläufen ----------
    def mache_demo(klasse_name, vn, nn, basis, fix=None, fehlt=None, unentsch=False, fehlquote=0.0):
        k = next(x for x in klassen if x["name"] == klasse_name)
        sid = cur.execute("SELECT id FROM schueler WHERE klasse_id=? ORDER BY id LIMIT 1",
                          (k["id"],)).fetchone()[0]
        cur.execute("UPDATE schueler SET vorname=?, nachname=? WHERE id=?", (vn, nn, sid))
        p = profile[sid]
        p.update({"basis": basis, "fix": fix or {}, "fehlt_fix": set(fehlt or []),
                  "unentsch": unentsch, "fehlquote": fehlquote})
        p["offs"] = {kz: 0 for kz in fach_ids}
        p["trend"] = {kz: 0 for kz in fach_ids}
        return sid

    # Jonas Becker: früher solide, jetzt in Mathe und AE im Sturzflug + Fehltermine
    mache_demo("IT11a", "Jonas", "Becker", 70,
               fix={"M": [79, 66, 54, 38], "AE": [74, 63, 55, 42], "ITS": [71, 68, 60, 57]},
               fehlt=[("D", 3), ("E", 2)], unentsch=True)
    # Lea Hoffmann: sehr gute Schülerin, vom unfairen Mathetest in IT10b betroffen
    mache_demo("IT10b", "Lea", "Hoffmann", 88)
    # Emre Kaya: stabil, aber chronisch fehlend
    mache_demo("IT12b", "Emre", "Kaya", 63, fehlt=[("M", 1), ("AE", 2), ("ITS", 3), ("D", 3)],
               unentsch=True)

    # ---------- Tests & Ergebnisse ----------
    schueler_je_klasse = {}
    for k in klassen:
        schueler_je_klasse[k["id"]] = [r[0] for r in cur.execute(
            "SELECT id FROM schueler WHERE klasse_id=? ORDER BY nachname, vorname", (k["id"],))]

    for k in klassen:
        for fi, (fname, kz, _hf) in enumerate(FAECHER):
            lk = fach_lk[kz][k["idx"] % 2]
            for ti, titel in enumerate(TESTTITEL[kz]):
                datum = SCHULSTART + dt.timedelta(days=TEST_OFFSETS[ti] + fi * 2 + (k["idx"] % 2))
                while datum.weekday() >= 5:
                    datum += dt.timedelta(days=1)
                gesamt = RNG.choice([30, 40, 50, 60, 60, 80])
                nachhol = datum + dt.timedelta(days=RNG.choice([14, 17, 21]))
                while nachhol.weekday() >= 5:
                    nachhol += dt.timedelta(days=1)
                cur.execute(
                    "INSERT INTO test(klasse_id, fach_id, lehrkraft_id, titel, datum, gesamtpunkte, nachholtermin)"
                    " VALUES (?,?,?,?,?,?,?)",
                    (k["id"], fach_ids[kz], lk, titel, datum.isoformat(), gesamt, nachhol.isoformat()))
                tid = cur.lastrowid
                schwierig = AUSREISSER.get((k["name"], kz, ti), RNG.gauss(0, 3))
                for sid in schueler_je_klasse[k["id"]]:
                    p = profile[sid]
                    if kz in p["fix"]:
                        pct = p["fix"][kz][ti] + RNG.gauss(0, 1)
                        if (k["name"], kz, ti) in AUSREISSER:
                            pct += schwierig * 0.5
                    else:
                        pct = (p["basis"] + p["offs"][kz] + p["trend"][kz] * (ti - 1.5)
                               + schwierig + RNG.gauss(0, 6))
                    pct = clamp(pct, 3, 100)
                    punkte = clamp(runde_halb(pct / 100 * gesamt), 0, gesamt)

                    fehlt = (kz, ti) in p["fehlt_fix"] or RNG.random() < p["fehlquote"]
                    status, bem, ent, nachtermin, erinnert = "geschrieben", None, 1, None, None
                    if fehlt:
                        ent = 0 if (p["unentsch"] and RNG.random() < 0.7) else (1 if RNG.random() < 0.85 else 0)
                        alter = (HEUTE - datum).days
                        if alter > 30 and RNG.random() < 0.8 and (kz, ti) not in p["fehlt_fix"]:
                            status = "nachgeschrieben"
                            punkte = clamp(runde_halb((pct - 3) / 100 * gesamt), 0, gesamt)
                            bem = "Nachgeschrieben" + ("" if ent else " (unentschuldigt gefehlt)")
                        else:
                            status = "gefehlt"
                            punkte = None
                            bem = "Attest liegt vor" if ent else "Kein Attest eingereicht"
                            if RNG.random() < 0.25:
                                eigen = HEUTE + dt.timedelta(days=RNG.choice([3, 6, 8, 13]))
                                while eigen.weekday() >= 5:
                                    eigen += dt.timedelta(days=1)
                                nachtermin = eigen.isoformat()
                            if RNG.random() < 0.3:
                                erinnert = (HEUTE - dt.timedelta(days=RNG.choice([2, 5, 9]))).isoformat()
                    elif RNG.random() < 0.03:
                        bem = RNG.choice(["Taschenrechner vergessen", "Abgabe 5 Min. zu spät",
                                          "Sehr saubere Darstellung", "Spickzettel – Teil 2 nicht gewertet"])
                    cur.execute(
                        "INSERT INTO ergebnis(test_id, schueler_id, punkte, status, entschuldigt, bemerkung,"
                        " nachschreibtermin, erinnert_am) VALUES (?,?,?,?,?,?,?,?)",
                        (tid, sid, punkte, status, ent, bem, nachtermin, erinnert))

    # Frischer, noch nicht korrigierter Test für die Live-Eingabe im Test-Cockpit
    k = next(x for x in klassen if x["name"] == "IT11a")
    cur.execute(
        "INSERT INTO test(klasse_id, fach_id, lehrkraft_id, titel, datum, gesamtpunkte, nachholtermin)"
        " VALUES (?,?,?,?,?,?,?)",
        (k["id"], fach_ids["M"], fach_lk["M"][k["idx"] % 2], "Trigonometrie",
         (HEUTE - dt.timedelta(days=1)).isoformat(), 50, (HEUTE + dt.timedelta(days=14)).isoformat()))
    tid = cur.lastrowid
    for sid in schueler_je_klasse[k["id"]]:
        cur.execute("INSERT INTO ergebnis(test_id, schueler_id, punkte, status) VALUES (?,?,NULL,'geschrieben')",
                    (tid, sid))

    con.commit()
    n_s = con.execute("SELECT COUNT(*) FROM schueler").fetchone()[0]
    n_t = con.execute("SELECT COUNT(*) FROM test").fetchone()[0]
    n_e = con.execute("SELECT COUNT(*) FROM ergebnis").fetchone()[0]
    con.close()
    print(f"Seed fertig: {len(klassen)} Klassen, {n_s} Schüler, {n_t} Tests, {n_e} Ergebnisse -> {path}")


if __name__ == "__main__":
    seed()
