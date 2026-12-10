"""Datenbankzugriff und Schema für Lernradar (SQLite)."""
import os
import sqlite3

from flask import g

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("LERNRADAR_DB", os.path.join(BASE_DIR, "lernradar.db"))

SCHEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS schule (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    ort TEXT,
    schuljahr TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS jahrgang (
    id INTEGER PRIMARY KEY,
    schule_id INTEGER NOT NULL REFERENCES schule(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    stufe INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS lehrkraft (
    id INTEGER PRIMARY KEY,
    vorname TEXT NOT NULL,
    nachname TEXT NOT NULL,
    kuerzel TEXT NOT NULL UNIQUE,
    email TEXT
);

CREATE TABLE IF NOT EXISTS klasse (
    id INTEGER PRIMARY KEY,
    jahrgang_id INTEGER NOT NULL REFERENCES jahrgang(id) ON DELETE CASCADE,
    name TEXT NOT NULL UNIQUE,
    klassenlehrer_id INTEGER REFERENCES lehrkraft(id)
);

CREATE TABLE IF NOT EXISTS schueler (
    id INTEGER PRIMARY KEY,
    klasse_id INTEGER NOT NULL REFERENCES klasse(id) ON DELETE CASCADE,
    vorname TEXT NOT NULL,
    nachname TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS fach (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    kuerzel TEXT NOT NULL UNIQUE,
    hauptfach INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS unterricht (
    klasse_id INTEGER NOT NULL REFERENCES klasse(id) ON DELETE CASCADE,
    fach_id INTEGER NOT NULL REFERENCES fach(id) ON DELETE CASCADE,
    lehrkraft_id INTEGER NOT NULL REFERENCES lehrkraft(id),
    PRIMARY KEY (klasse_id, fach_id)
);

-- Notenschlüssel: Mindestprozent für die Noten 1 bis 5 (darunter Note 6)
CREATE TABLE IF NOT EXISTS schluessel (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    code TEXT UNIQUE,              -- 'IHK', 'MK45' für die Standardschlüssel
    g1 INTEGER NOT NULL, g2 INTEGER NOT NULL, g3 INTEGER NOT NULL,
    g4 INTEGER NOT NULL, g5 INTEGER NOT NULL,
    standard INTEGER NOT NULL DEFAULT 0,   -- 1 = Teil der Standardbewertung (bessere Note gilt)
    erstellt_am TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS test (
    id INTEGER PRIMARY KEY,
    klasse_id INTEGER NOT NULL REFERENCES klasse(id) ON DELETE CASCADE,
    fach_id INTEGER NOT NULL REFERENCES fach(id),
    lehrkraft_id INTEGER REFERENCES lehrkraft(id),
    titel TEXT NOT NULL,
    datum TEXT NOT NULL,
    gesamtpunkte REAL NOT NULL,
    schluessel_id INTEGER REFERENCES schluessel(id) ON DELETE SET NULL, -- NULL = Standard (IHK/MK45, bessere Note)
    nachholtermin TEXT
);

-- Ergebnisse: Noten werden NIE gespeichert, nur Punkte und Status.
CREATE TABLE IF NOT EXISTS ergebnis (
    id INTEGER PRIMARY KEY,
    test_id INTEGER NOT NULL REFERENCES test(id) ON DELETE CASCADE,
    schueler_id INTEGER NOT NULL REFERENCES schueler(id) ON DELETE CASCADE,
    punkte REAL,
    status TEXT NOT NULL DEFAULT 'geschrieben'
        CHECK (status IN ('geschrieben', 'gefehlt', 'nachgeschrieben')),
    entschuldigt INTEGER NOT NULL DEFAULT 1,
    bemerkung TEXT,
    nachschreibtermin TEXT,
    erinnert_am TEXT,
    UNIQUE (test_id, schueler_id)
);

CREATE TABLE IF NOT EXISTS feedback (
    id INTEGER PRIMARY KEY,
    schueler_id INTEGER NOT NULL REFERENCES schueler(id) ON DELETE CASCADE,
    rueckmeldung TEXT NOT NULL,
    massnahmen TEXT NOT NULL,      -- JSON-Liste
    quelle TEXT NOT NULL,          -- 'ki' oder 'regelbasiert'
    erstellt_am TEXT DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_ergebnis_test ON ergebnis(test_id);
CREATE INDEX IF NOT EXISTS idx_ergebnis_schueler ON ergebnis(schueler_id);
CREATE INDEX IF NOT EXISTS idx_test_klasse ON test(klasse_id);
"""


def connect(path=None):
    con = sqlite3.connect(path or DB_PATH, timeout=15)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    con.execute("PRAGMA journal_mode = WAL")  # parallele Lese-/Schreibzugriffe mehrerer Lehrkräfte
    return con


def get_db():
    if "db" not in g:
        g.db = connect()
    return g.db


def close_db(_exc=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_schema(con):
    con.executescript(SCHEMA)
    con.commit()


def db_exists():
    if not os.path.exists(DB_PATH):
        return False
    try:
        con = connect()
        n = con.execute("SELECT COUNT(*) FROM schule").fetchone()[0]
        con.close()
        return n > 0
    except sqlite3.Error:
        return False
