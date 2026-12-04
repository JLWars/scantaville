"""Notes Google (étoiles et nombre d'avis) via l'API Google Places (New), plafonnées au quota gratuit.

Règles :
- la clé API reste sur cet ordinateur (table « reglages ») ;
- un compteur mensuel bloque les appels avant la limite gratuite de Google (1 000 par mois et par type
  d'appel « Enterprise ») : par défaut 900 recherches et 900 fiches ;
- conditions de Google : seul l'identifiant de lieu (place ID) peut être conservé. Les notes sont gardées
  en mémoire tant que l'application tourne, jamais sur le disque ;
- une note n'est rattachée à une entreprise que si le lieu Google est à moins de 150 m et porte un nom proche.
"""
import os
import threading
import time
from datetime import datetime

import requests
from rapidfuzz import fuzz

from . import base, sources

_BASE = os.environ.get("SCANTAVILLE_GOOGLE_BASE", "https://places.googleapis.com")  # remplacé seulement pour les tests
URL_RECHERCHE = _BASE + "/v1/places:searchText"
URL_FICHE = _BASE + "/v1/places/{}"
PLAFOND_DEFAUT = 900
_notes = {}  # entreprise_id -> {note, avis, uri, nom, date} ou {introuvable: True}
_job = {"en_cours": False, "fait": 0, "total": 0, "message": "", "trouvees": 0}
_verrou = threading.Lock()


def cle():
    return base.reglage("google_cle") or None


def plafond():
    return int(base.reglage("google_plafond") or PLAFOND_DEFAUT)


def compteur():
    c = base.reglage("google_compteur") or {}
    mois = datetime.now().strftime("%Y-%m")
    if c.get("mois") != mois:
        c = {"mois": mois, "recherche": 0, "fiche": 0}
    return c


def _compter(sorte):
    with _verrou:
        c = compteur()
        if c[sorte] >= plafond():
            return False
        c[sorte] += 1
        base.ecrire_reglage("google_compteur", c)
        return True


class PlafondAtteint(Exception):
    pass


def _norm(s):
    from .scan import norm
    return norm(s or "")


def _proche(e, p):
    loc = p.get("location") or {}
    if loc.get("latitude") is None or e.get("lat") is None:
        return False
    if sources.distance_m(e["lat"], e["lon"], loc["latitude"], loc["longitude"]) > 150:
        return False
    a, b = _norm(e.get("nom")), _norm((p.get("displayName") or {}).get("text"))
    if not a or not b:
        return False
    sc = max(fuzz.ratio(a, b), fuzz.partial_ratio(a, b) - 8 if min(len(a), len(b)) >= 4 else 0, fuzz.token_set_ratio(a, b) - 5)
    return sc >= 75


def _resultat(p):
    return dict(note=p.get("rating"), avis=p.get("userRatingCount"), uri=p.get("googleMapsUri"),
                nom=(p.get("displayName") or {}).get("text"), date=base.maintenant())


def noter(e):
    """Note Google d'une entreprise. Lève PlafondAtteint si le compteur du mois est plein."""
    k = cle()
    if not k:
        raise RuntimeError("Aucune clé Google enregistrée.")
    h = {"X-Goog-Api-Key": k, "Content-Type": "application/json"}
    pid = (base.ligne("SELECT google_place_id FROM entreprises WHERE id=?", (e["id"],)) or {}).get("google_place_id")
    if pid:
        if not _compter("fiche"):
            raise PlafondAtteint()
        r = requests.get(URL_FICHE.format(pid), timeout=20,
                         headers=dict(h, **{"X-Goog-FieldMask": "id,displayName,rating,userRatingCount,googleMapsUri"}))
        if r.status_code == 200:
            return _resultat(r.json())
        if r.status_code != 404:
            r.raise_for_status()
        # identifiant périmé : on refait une recherche
    if not _compter("recherche"):
        raise PlafondAtteint()
    q = " ".join(x for x in [e.get("nom"), e.get("adresse"), e.get("code_postal"), e.get("commune")] if x)
    body = {"textQuery": q, "languageCode": "fr", "regionCode": "FR", "pageSize": 3}
    if e.get("lat") is not None:
        body["locationBias"] = {"circle": {"center": {"latitude": e["lat"], "longitude": e["lon"]}, "radius": 150.0}}
    r = requests.post(URL_RECHERCHE, json=body, timeout=20, headers=dict(h, **{
        "X-Goog-FieldMask": "places.id,places.displayName,places.location,places.rating,places.userRatingCount,places.googleMapsUri"}))
    r.raise_for_status()
    for p in r.json().get("places") or []:
        if _proche(e, p):
            base.ex("UPDATE entreprises SET google_place_id=? WHERE id=?", (p["id"], e["id"]))
            return _resultat(p)
    return {"introuvable": True, "date": base.maintenant()}


def lancer(ids):
    if _job["en_cours"]:
        return
    ids = [i for i in ids if i not in _notes]
    _job.update(en_cours=True, fait=0, total=len(ids), trouvees=0, message="")

    def job():
        try:
            for i in ids:
                e = base.entreprise(i)
                if not e:
                    continue
                try:
                    _notes[i] = noter(e)
                    if _notes[i].get("note") is not None:
                        _job["trouvees"] += 1
                except PlafondAtteint:
                    _job["message"] = f"Plafond du mois atteint ({plafond()} appels) : arrêt pour rester gratuit."
                    break
                except requests.HTTPError as ex:
                    code = ex.response.status_code if ex.response is not None else "?"
                    detail = ""
                    try:
                        detail = ex.response.json().get("error", {}).get("message", "")
                    except Exception:  # noqa: BLE001
                        pass
                    _job["message"] = f"Google a refusé la demande (erreur {code}). {detail}".strip()
                    if code in (400, 401, 403, 429):
                        break
                except requests.RequestException:
                    _job["message"] = "Google ne répond pas : réessaie plus tard."
                    break
                _job["fait"] += 1
                time.sleep(0.1)
        finally:
            _job["en_cours"] = False
    threading.Thread(target=job, daemon=True).start()


def etat():
    c = compteur()
    return dict(cle=bool(cle()), plafond=plafond(), recherche=c["recherche"], fiche=c["fiche"], mois=c["mois"],
                en_memoire=sum(1 for n in _notes.values() if n.get("note") is not None), **_job)
