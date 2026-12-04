"""Sources de données gratuites interrogées zone par zone, sans compte ni clé.

- Overture Maps Places : fichiers Parquet publics (licence CDLA Permissive 2.0 / Apache 2.0), lus à distance avec
  DuckDB en ne téléchargeant que la zone demandée.
- API Recherche d'entreprises (data.gouv.fr / DINUM) : établissements Sirene autour d'un point. Limite publique
  d'environ 7 requêtes par seconde, respectée ici.
"""
import math
import os
import time

import requests

from . import base
from .secteurs import GROUPES, groupe_naf, groupe_overture

UA = "ScanTaVille/1.0 (outil interne de prospection locale)"
API_ENTREPRISES = "https://recherche-entreprises.api.gouv.fr/near_point"


def distance_m(lat1, lon1, lat2, lon2):
    dx = (lon1 - lon2) * 111320 * math.cos(math.radians((lat1 + lat2) / 2))
    dy = (lat1 - lat2) * 110540
    return math.hypot(dx, dy)


def bbox(lat, lon, r_m):
    dlat = r_m / 110540
    dlon = r_m / (111320 * math.cos(math.radians(lat)))
    return lon - dlon, lat - dlat, lon + dlon, lat + dlat


# ---------------------------------------------------------------- Overture
def overture_release():
    """Nom de la dernière publication Overture (catalogue STAC officiel), mémorisé une semaine."""
    m = base.reglage("overture_release")
    if m and time.time() - m["t"] < 7 * 86400:
        return m["nom"]
    r = requests.get("https://stac.overturemaps.org/catalog.json", timeout=30, headers={"User-Agent": UA})
    r.raise_for_status()
    nom = None
    for l in r.json().get("links", []):
        if l.get("rel") == "child" and l.get("latest"):
            nom = l["href"].rstrip("/").split("/")[-2]
    if not nom:
        raise RuntimeError("Publication Overture introuvable dans le catalogue")
    base.ecrire_reglage("overture_release", {"nom": nom, "t": time.time()})
    return nom


_duck = None


def _duckdb():
    global _duck
    if _duck is None:
        import duckdb
        env = {k: os.environ.pop(k) for k in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN") if k in os.environ}
        c = duckdb.connect()
        c.execute("INSTALL httpfs; LOAD httpfs; SET s3_region='us-west-2';")
        # Accès anonyme au compartiment public d'Overture
        c.execute("CREATE OR REPLACE SECRET overture (TYPE s3, PROVIDER config, REGION 'us-west-2', KEY_ID '', SECRET '')")
        os.environ.update(env)
        _duck = c
    return _duck


def overture_zone(lat, lon, r_m, groupes):
    rel = overture_release()
    x0, y0, x1, y1 = bbox(lat, lon, r_m)
    src = f"read_parquet('s3://overturemaps-us-west-2/release/{rel}/theme=places/type=place/*')"
    q = f"""SELECT id, names."primary" AS nom, basic_category, taxonomy.hierarchy AS h, websites, socials, phones,
                  addresses[1].freeform AS adr, addresses[1].postcode AS cp, addresses[1].locality AS ville, brand.wikidata AS marque_wd, brand.names."primary" AS marque,
                  bbox.xmin AS lon, bbox.ymin AS lat, confidence, operating_status,
                  list_distinct(list_transform(sources, lambda x: x.dataset)) AS ds
           FROM {src}
           WHERE bbox.xmin BETWEEN ? AND ? AND bbox.ymin BETWEEN ? AND ?"""
    rows = _duckdb().execute(q, [x0, x1, y0, y1]).fetchall()
    cols = ["id", "nom", "basic_category", "h", "websites", "socials", "phones", "adr", "cp", "ville", "marque_wd", "marque", "lon", "lat",
            "confidence", "operating_status", "ds"]
    out = []
    for r in rows:
        d = dict(zip(cols, r))
        if not d["nom"] or distance_m(lat, lon, d["lat"], d["lon"]) > r_m:
            continue
        g = groupe_overture(d["basic_category"], d["h"])
        if g not in groupes:
            continue
        d["groupe"] = g
        out.append(d)
    return rel, out


# Origine des fiches Overture : plateformes où le lieu a été repéré. « Overture » seul n'est pas une plateforme.
PLATEFORMES = {
    "meta": "Facebook ou Instagram (Meta)",
    "Foursquare": "Foursquare",
    "Microsoft": "Bing Maps (Microsoft)",
    "Uberall": "Uberall (fiches gérées sur plusieurs plateformes)",
    "AllThePlaces": "Site d'un réseau d'enseignes",
    "BrightQuery": "Registre BrightQuery (données d'entreprise)",
}
EN_LIGNE = {"meta", "Foursquare", "Microsoft", "Uberall"}  # plateformes grand public, consultées par les clients


# ---------------------------------------------------------------- Sirene (API Recherche d'entreprises)
_dernier_appel = [0.0]


def _get(params, essais=int(os.environ.get("SCANTAVILLE_ESSAIS", "8"))):
    for i in range(essais):
        attente = 0.16 - (time.time() - _dernier_appel[0])
        if attente > 0:
            time.sleep(attente)
        _dernier_appel[0] = time.time()
        try:
            r = requests.get(API_ENTREPRISES, params=params, timeout=30, headers={"User-Agent": UA})
            if r.status_code == 429:
                time.sleep(2 + 2 * i)
                continue
            r.raise_for_status()
            return r.json()
        except requests.RequestException:
            if i == essais - 1:
                raise
            time.sleep(min(1.5 * (i + 1), 6))
    return {}


def sirene_zone(lat, lon, r_m, groupes, max_pages=60, progres=None):
    """Établissements actifs des groupes demandés dans le cercle. Renvoie (liste, tronque)."""
    if os.environ.get("SCANTAVILLE_TEST_SANS_SIRENE"):  # tests hors ligne uniquement
        return [], False
    naf = sorted({c for g in groupes for c in GROUPES[g]["naf"]})
    out, vus, tronque = [], set(), False
    # l'API accepte une liste de codes NAF ; on les envoie par paquets pour garder des URL courtes
    paquets = [naf[i:i + 20] for i in range(0, len(naf), 20)]
    total_pages = 0
    for k, paquet in enumerate(paquets):
        page = 1
        while True:
            d = _get(dict(lat=f"{lat:.6f}", long=f"{lon:.6f}", radius=f"{max(r_m, 100) / 1000:.3f}",
                          activite_principale=",".join(paquet), per_page=25, page=page,
                          limite_matching_etablissements=100))
            for u in d.get("results", []):
                for m in u.get("matching_etablissements") or []:
                    if m.get("etat_administratif") != "A" or not m.get("latitude") or m["siret"] in vus:
                        continue
                    g = groupe_naf(m.get("activite_principale"))
                    if g not in groupes:
                        continue
                    la, lo = float(m["latitude"]), float(m["longitude"])
                    if distance_m(lat, lon, la, lo) > r_m:
                        continue
                    vus.add(m["siret"])
                    enseignes = m.get("liste_enseignes") or []
                    out.append(dict(
                        siret=m["siret"], siren=u.get("siren"), groupe=g,
                        nom=(enseignes[0] if enseignes else None) or m.get("nom_commercial") or u.get("nom_raison_sociale") or u.get("nom_complet"),
                        raison_sociale=u.get("nom_raison_sociale") or u.get("nom_complet"),
                        naf=m.get("activite_principale"), adresse=m.get("adresse"), code_postal=m.get("code_postal"),
                        commune=(m.get("libelle_commune") or "").title(), lat=la, lon=lo,
                        date_creation=m.get("date_creation"), effectif=m.get("tranche_effectif_salarie"),
                        opposition=bool(u.get("opposition_diffusion_commerciale")),
                        chaine=u.get("categorie_entreprise") in ("GE", "ETI") or (u.get("nombre_etablissements_ouverts") or 0) >= 10,
                        enseignes=enseignes,
                    ))
            total_pages += 1
            if progres:
                progres(k, len(paquets), page, d.get("total_pages") or 1)
            if page >= (d.get("total_pages") or 1):
                break
            if total_pages >= max_pages:
                tronque = True
                break
            page += 1
        if tronque:
            break
    return out, tronque


EFFECTIFS = {"NN": None, "00": "0 salarié", "01": "1 ou 2 salariés", "02": "3 à 5 salariés", "03": "6 à 9 salariés",
             "11": "10 à 19 salariés", "12": "20 à 49 salariés", "21": "50 à 99 salariés", "22": "100 à 199 salariés",
             "31": "200 à 249 salariés", "32": "250 à 499 salariés"}
