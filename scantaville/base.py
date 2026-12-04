"""Base locale SQLite : entreprises, scans, audits, vérifications manuelles.

Les documents riches (audit, vérification, données brutes) sont stockés en JSON ; les champs utiles aux filtres
et à la carte sont des colonnes.
"""
import json
import os
import sqlite3
import threading
from datetime import datetime, timezone

DOSSIER = os.environ.get("SCANTAVILLE_DONNEES") or os.path.join(os.path.expanduser("~"), "ScanTaVille")
CHEMIN = os.path.join(DOSSIER, "scantaville.db")
_verrou = threading.RLock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS entreprises (
  id TEXT PRIMARY KEY,
  nom TEXT, groupe TEXT, secteur_audit TEXT, categorie TEXT,
  lat REAL, lon REAL, adresse TEXT, code_postal TEXT, commune TEXT,
  telephone TEXT, siret TEXT, raison_sociale TEXT, naf TEXT, date_creation TEXT, effectif TEXT,
  overture_id TEXT, sources TEXT,
  site_declare TEXT, presence TEXT,
  site_statut TEXT, site_url TEXT, site_detail TEXT, site_verifie_le TEXT,
  opposition INTEGER DEFAULT 0, fermee INTEGER DEFAULT 0, chaine INTEGER DEFAULT 0,
  maj TEXT
);
CREATE INDEX IF NOT EXISTS ent_pos ON entreprises(lat, lon);
CREATE TABLE IF NOT EXISTS scans (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  cree_le TEXT, mode TEXT, lat REAL, lon REAL, rayon_m INTEGER, lieu TEXT, options TEXT,
  statut TEXT, etape TEXT, progression REAL, compteurs TEXT, erreur TEXT, fini_le TEXT
);
CREATE TABLE IF NOT EXISTS scan_resultats (
  scan_id INTEGER, entreprise_id TEXT, retenue INTEGER, motif TEXT,
  PRIMARY KEY (scan_id, entreprise_id)
);
CREATE TABLE IF NOT EXISTS audits (entreprise_id TEXT PRIMARY KEY, date TEXT, seo INTEGER, geo INTEGER, global_ INTEGER, statut TEXT, doc TEXT);
CREATE TABLE IF NOT EXISTS verifs (entreprise_id TEXT PRIMARY KEY, doc TEXT, maj TEXT);
CREATE TABLE IF NOT EXISTS reglages (cle TEXT PRIMARY KEY, valeur TEXT);
"""


def maintenant():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connexion():
    os.makedirs(DOSSIER, exist_ok=True)
    c = sqlite3.connect(CHEMIN, check_same_thread=False, timeout=30)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA journal_mode=WAL")
    return c


_c = None


def db():
    global _c
    if _c is None:
        _c = connexion()
        _c.executescript(SCHEMA)
        cols = {r[1] for r in _c.execute("PRAGMA table_info(entreprises)")}
        for col, typ in (("chaine", "INTEGER DEFAULT 0"), ("plateformes", "TEXT"), ("confiance", "REAL"), ("google_place_id", "TEXT")):
            if col not in cols:
                _c.execute(f"ALTER TABLE entreprises ADD COLUMN {col} {typ}")
        _c.commit()
    return _c


def ex(sql, params=()):
    with _verrou:
        cur = db().execute(sql, params)
        db().commit()
        return cur


def lignes(sql, params=()):
    with _verrou:
        return [dict(r) for r in db().execute(sql, params).fetchall()]


def ligne(sql, params=()):
    r = lignes(sql, params)
    return r[0] if r else None


COLS_ENT = ["nom", "groupe", "secteur_audit", "categorie", "lat", "lon", "adresse", "code_postal", "commune",
            "telephone", "siret", "raison_sociale", "naf", "date_creation", "effectif", "overture_id", "sources",
            "site_declare", "presence", "site_statut", "site_url", "site_detail", "site_verifie_le", "opposition",
            "fermee", "chaine", "plateformes", "confiance", "google_place_id"]


def enregistrer_entreprise(e):
    """Insère ou met à jour une entreprise. Les champs absents (None) n'écrasent pas une valeur connue."""
    e = dict(e)
    for k in ("sources", "site_detail", "plateformes"):
        if isinstance(e.get(k), (dict, list)):
            e[k] = json.dumps(e[k], ensure_ascii=False)
    cols = [k for k in COLS_ENT if k in e]
    with _verrou:
        old = db().execute("SELECT id FROM entreprises WHERE id=?", (e["id"],)).fetchone()
        if old:
            sets = ", ".join(f"{k}=coalesce(?, {k})" for k in cols)
            db().execute(f"UPDATE entreprises SET {sets}, maj=? WHERE id=?", [e.get(k) for k in cols] + [maintenant(), e["id"]])
        else:
            db().execute(f"INSERT INTO entreprises (id, {', '.join(cols)}, maj) VALUES (?, {', '.join('?' * len(cols))}, ?)",
                         [e["id"]] + [e.get(k) for k in cols] + [maintenant()])
        db().commit()


def entreprise(eid):
    e = ligne("SELECT * FROM entreprises WHERE id=?", (eid,))
    if not e:
        return None
    for k in ("sources", "site_detail", "plateformes"):
        try:
            e[k] = json.loads(e[k]) if e.get(k) else None
        except ValueError:
            pass
    a = ligne("SELECT doc FROM audits WHERE entreprise_id=?", (eid,))
    e["audit"] = json.loads(a["doc"]) if a else None
    v = ligne("SELECT doc FROM verifs WHERE entreprise_id=?", (eid,))
    e["verif"] = json.loads(v["doc"]) if v else {}
    return e


def enregistrer_audit(eid, doc):
    s = doc.get("scores") or {}
    ex("INSERT OR REPLACE INTO audits VALUES (?,?,?,?,?,?,?)",
       (eid, doc.get("date_audit") or maintenant(), s.get("seo"), s.get("geo"), s.get("global_"), doc.get("statut"),
        json.dumps(doc, ensure_ascii=False)))


def reglage(cle, defaut=None):
    r = ligne("SELECT valeur FROM reglages WHERE cle=?", (cle,))
    return json.loads(r["valeur"]) if r else defaut


def ecrire_reglage(cle, valeur):
    ex("INSERT OR REPLACE INTO reglages VALUES (?,?)", (cle, json.dumps(valeur, ensure_ascii=False)))
