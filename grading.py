"""Notenlogik – exakt wie in der Excel-Vorlage, aber dynamisch.

Prozent = round(Punkte * 100 / Gesamtpunkte)  (kaufmännisch gerundet wie Excel)
Note    = beste Note über alle aktiven Schlüssel (Standard: IHK und MK45)
"""
import math

NOTEN_FARBEN = {
    1: "#059669",  # smaragd
    2: "#65a30d",  # grün
    3: "#ca8a04",  # gelb/gold
    4: "#ea580c",  # orange
    5: "#dc2626",  # rot
    6: "#7f1d1d",  # dunkelrot
}

NOTEN_TEXT = {1: "sehr gut", 2: "gut", 3: "befriedigend", 4: "ausreichend",
              5: "mangelhaft", 6: "ungenügend"}


def prozent(punkte, gesamt):
    """Excel-ROUND: halbe Prozent werden aufgerundet (nicht Banker's Rounding)."""
    if punkte is None or not gesamt:
        return None
    return int(math.floor(punkte * 100.0 / gesamt + 0.5 + 1e-9))


def note_fuer_prozent(p, grenzen):
    """grenzen = [g1, g2, g3, g4, g5] in Prozent; unterhalb g5 -> 6."""
    if p is None:
        return None
    for i, gr in enumerate(grenzen):
        if p >= gr:
            return i + 1
    return 6


def note(punkte, gesamt, schluessel_liste):
    """Es gilt die bessere Note aller übergebenen Schlüssel."""
    p = prozent(punkte, gesamt)
    if p is None:
        return None
    return min(note_fuer_prozent(p, gr) for gr in schluessel_liste)


def punkte_fuer_note(ziel_note, gesamt, schluessel_liste, schritt=0.5):
    """Minimale Punktzahl, mit der mindestens ziel_note erreicht wird."""
    if ziel_note >= 6:
        return 0.0
    besten = None
    for gr in schluessel_liste:
        g = gr[ziel_note - 1]
        # kleinste Punkte p mit round(p*100/G) >= g  <=>  p*100/G >= g-0.5
        roh = (g - 0.5) * gesamt / 100.0
        p = math.ceil(roh / schritt - 1e-9) * schritt
        # Sicherheitscheck gegen Rundungseffekte
        while prozent(p, gesamt) < g:
            p += schritt
        while p - schritt >= 0 and prozent(p - schritt, gesamt) >= g:
            p -= schritt
        besten = p if besten is None else min(besten, p)
    return max(0.0, besten)


def grenzfall(punkte, gesamt, schluessel_liste, schwelle=2.0):
    """Liefert Hinweise wie '2 Punkte bis zur 3' oder 'nur 0,5 Punkte über der 4'."""
    if punkte is None:
        return None
    n = note(punkte, gesamt, schluessel_liste)
    info = {"note": n, "bis_besser": None, "ueber_grenze": None}
    if n > 1:
        ziel = punkte_fuer_note(n - 1, gesamt, schluessel_liste)
        fehlt = round(ziel - punkte, 2)
        if 0 < fehlt <= schwelle:
            info["bis_besser"] = {"fehlt": fehlt, "note": n - 1}
    if n < 6:
        unter = punkte_fuer_note(n, gesamt, schluessel_liste)
        puffer = round(punkte - unter, 2)
        if 0 <= puffer < 1:
            info["ueber_grenze"] = {"puffer": puffer, "note": n}
    if info["bis_besser"] or info["ueber_grenze"]:
        return info
    return None


def fmt_zahl(x, nachkomma=1):
    if x is None:
        return "–"
    if float(x).is_integer():
        return str(int(x))
    return f"{x:.{nachkomma}f}".replace(".", ",")
