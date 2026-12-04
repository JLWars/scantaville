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
_places = {}  # place_id -> données Google du lieu, en mémoire seulement (jamais écrites sur le disque)
CHAMPS = ["id", "displayName", "location", "formattedAddress", "businessStatus", "primaryType", "rating",
          "userRatingCount", "websiteUri", "nationalPhoneNumber", "googleMapsUri"]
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
    d = dict(note=p.get("rating"), avis=p.get("userRatingCount"), uri=p.get("googleMapsUri"),
             nom=(p.get("displayName") or {}).get("text"), date=base.maintenant())
    loc = p.get("location") or {}
    d.update(id=p.get("id"), lat=loc.get("latitude"), lon=loc.get("longitude"), adresse=p.get("formattedAddress"),
             site=p.get("websiteUri"), telephone=p.get("nationalPhoneNumber"), statut=p.get("businessStatus"),
             type=p.get("primaryType"))
    if d["id"]:
        _places[d["id"]] = d
    return d


def de_place(pid):
    return _places.get(pid) if pid else None


def completer(e):
    """Complète une entreprise enregistrée avec les données Google gardées en mémoire (nom, position, site…)."""
    if not e:
        return e
    g = de_place(e.get("google_place_id"))
    if g:
        e = dict(e)
        e["nom_officiel"] = e.get("nom")
        e["nom"] = g.get("nom") or e.get("nom")
        for k_e, k_g in (("lat", "lat"), ("lon", "lon"), ("adresse", "adresse"), ("telephone", "telephone")):
            if e.get(k_e) is None and g.get(k_g) is not None:
                e[k_e] = g[k_g]
        e["site_declare"] = e.get("site_declare") or g.get("site")
        e["google"] = g
    return e


def rechercher_zone(lat, lon, r_m, groupes, note_min, avis_min, progres=None, stop=None):
    """Commerces Google Maps de la zone : actifs, note >= note_min, avis >= avis_min.

    Une recherche par requête de groupe, limitée au carré de la zone, 20 lieux par page, au plus 3 pages.
    Si une recherche est saturée (60 lieux), la zone est découpée en 4 une seule fois.
    Renvoie (lieux, nb_recherches, message)."""
    from .secteurs import REQUETES_GOOGLE
    k = cle()
    if not k:
        raise RuntimeError("Aucune clé Google enregistrée.")
    h = {"X-Goog-Api-Key": k, "Content-Type": "application/json",
         "X-Goog-FieldMask": ",".join("places." + c for c in CHAMPS) + ",nextPageToken"}
    taches = [(g, q, sources.bbox(lat, lon, r_m), 0) for g in groupes for q in REQUETES_GOOGLE.get(g, [])]
    lieux, n, message, faites = {}, 0, "", 0
    while taches:
        if stop is not None and stop.is_set():
            break
        g, q, (x0, y0, x1, y1), niveau = taches.pop(0)
        body = {"textQuery": q, "languageCode": "fr", "regionCode": "FR", "pageSize": 20,
                "minRating": max(0.0, min(5.0, float(note_min or 0))),
                "locationRestriction": {"rectangle": {"low": {"latitude": y0, "longitude": x0},
                                                      "high": {"latitude": y1, "longitude": x1}}}}
        recus = 0
        for page in range(3):
            if not _compter("recherche"):
                message = f"Plafond gratuit du mois atteint ({plafond()} recherches Google) : scan limité à ce qui a déjà été trouvé."
                taches = []
                break
            n += 1
            r = requests.post(URL_RECHERCHE, json=body, timeout=30, headers=h)
            if r.status_code != 200:
                try:
                    detail = r.json().get("error", {}).get("message", "")
                except ValueError:
                    detail = ""
                raise RuntimeError(f"Google a refusé la recherche (erreur {r.status_code}). {detail}".strip())
            d = r.json()
            for p in d.get("places") or []:
                recus += 1
                lieu = _resultat(p)
                if lieu.get("lat") is None or sources.distance_m(lat, lon, lieu["lat"], lieu["lon"]) > r_m:
                    continue
                if lieu.get("statut") and lieu["statut"] != "OPERATIONAL":
                    continue
                if lieu.get("note") is None or lieu["note"] < float(note_min or 0) or (lieu.get("avis") or 0) < int(avis_min or 0):
                    continue
                lieu.setdefault("groupe", g)
                lieux.setdefault(lieu["id"], dict(lieu, groupe=g))
            if not d.get("nextPageToken"):
                break
            body = dict(body, pageToken=d["nextPageToken"])
        if recus >= 60 and niveau == 0 and r_m > 300:
            mx, my = (x0 + x1) / 2, (y0 + y1) / 2
            taches += [(g, q, b, 1) for b in [(x0, y0, mx, my), (mx, y0, x1, my), (x0, my, mx, y1), (mx, my, x1, y1)]]
        faites += 1
        if progres:
            progres(faites, faites + len(taches), len(lieux))
    return list(lieux.values()), n, message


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
                         headers=dict(h, **{"X-Goog-FieldMask": ",".join(CHAMPS)}))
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
