"""Déroulement d'un scan de zone, exécuté en arrière-plan.

Deux modes :
- « sans_site » : liste les entreprises de la zone qui n'ont pas de site utilisable ;
- « seo_faible » : audite les sites de la zone (audit SEO & GEO complet) et retient ceux dont la note SEO est
  inférieure ou égale au seuil choisi.
"""
import json
import os
import re
import threading
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone

from rapidfuzz import fuzz

from . import base, sites, sources
from .secteurs import GROUPES

_arret = {}  # scan_id -> Event
STOP = {"le", "la", "les", "l", "de", "du", "des", "d", "et", "sarl", "sas", "sasu", "eurl", "sa", "sci", "snc",
        "restaurant", "chez", "au", "aux", "a", "the", "bar", "cafe", "salon", "garage", "boulangerie", "sc"}


def norm(s):
    s = sites.sans_accent(s)
    s = re.sub(r"[^a-z0-9 ]", " ", s)
    return " ".join(w for w in s.split() if w not in STOP)


def maj(scan_id, **kw):
    if "compteurs" in kw:
        kw["compteurs"] = json.dumps(kw["compteurs"], ensure_ascii=False)
    sets = ", ".join(f"{k}=?" for k in kw)
    base.ex(f"UPDATE scans SET {sets} WHERE id=?", list(kw.values()) + [scan_id])


def lancer(params):
    """Crée le scan et le démarre dans un fil d'exécution. Renvoie son identifiant."""
    cur = base.ex("INSERT INTO scans (cree_le, mode, lat, lon, rayon_m, lieu, options, statut, etape, progression) "
                  "VALUES (?,?,?,?,?,?,?,?,?,?)",
                  (base.maintenant(), params["mode"], params["lat"], params["lon"], params["rayon_m"],
                   params.get("lieu"), json.dumps(params, ensure_ascii=False), "en_cours", "Préparation", 0))
    sid = cur.lastrowid
    _arret[sid] = threading.Event()
    threading.Thread(target=_executer, args=(sid, params), daemon=True).start()
    return sid


def arreter(sid):
    if sid in _arret:
        _arret[sid].set()


def _executer(sid, p):
    try:
        _scan(sid, p)
    except Exception as e:  # noqa: BLE001
        traceback.print_exc()
        maj(sid, statut="erreur", erreur=f"{type(e).__name__} : {e}"[:500], fini_le=base.maintenant())


def fusionner(ov, si):
    """Rapproche les lieux Overture et les établissements Sirene (moins de 120 m et nom proche)."""
    ents = []
    pris = set()
    for o in ov:
        no = norm(o["nom"])
        best, bs = None, 0
        for i, s in enumerate(si):
            if i in pris:
                continue
            if sources.distance_m(o["lat"], o["lon"], s["lat"], s["lon"]) > 120:
                continue
            noms = [norm(s["nom"]), norm(s["raison_sociale"])] + [norm(x) for x in s.get("enseignes") or []]
            sc = max(fuzz.ratio(no, n) if n and no else 0 for n in noms)
            sc = max(sc, max(fuzz.partial_ratio(no, n) if n and no and min(len(n), len(no)) >= 5 else 0 for n in noms) - 8)
            if sc > bs:
                best, bs = i, sc
        s = si[best] if best is not None and bs >= 82 else None
        if s:
            pris.add(best)
        sites_ov = [w for w in (o.get("websites") or []) if w]
        socials = [w for w in (o.get("socials") or []) if w]
        e = dict(
            id=s["siret"] if s else "O" + o["id"].replace("-", "")[:20],
            nom=o["nom"], groupe=o["groupe"], categorie=o["basic_category"], lat=o["lat"], lon=o["lon"],
            adresse=o.get("adr") or (s or {}).get("adresse"), code_postal=o.get("cp") or (s or {}).get("code_postal"),
            commune=(s or {}).get("commune") or (o.get("ville") or "").title() or None,
            telephone=(o.get("phones") or [None])[0], overture_id=o["id"],
            site_declare=sites_ov[0] if sites_ov else (socials[0] if socials else None),
            presence=", ".join(socials[:3]) or None,
            fermee=1 if o.get("operating_status") == "permanently_closed" else 0,
            chaine=1 if (o.get("marque_wd") or (s or {}).get("chaine")) else 0,
            sources=["Overture"] + (["Sirene"] if s else []),
            plateformes=sorted(d for d in (o.get("ds") or []) if d in sources.PLATEFORMES),
            confiance=round(o["confidence"], 3) if o.get("confidence") is not None else None,
        )
        if s:
            e.update(siret=s["siret"], raison_sociale=s["raison_sociale"], naf=s["naf"], date_creation=s["date_creation"],
                     effectif=sources.EFFECTIFS.get(s.get("effectif")), opposition=1 if s["opposition"] else 0)
        ents.append(e)
    for i, s in enumerate(si):
        if i in pris:
            continue
        ents.append(dict(
            id=s["siret"], nom=s["nom"], groupe=s["groupe"], lat=s["lat"], lon=s["lon"], adresse=s["adresse"],
            code_postal=s["code_postal"], commune=s["commune"], siret=s["siret"], raison_sociale=s["raison_sociale"],
            naf=s["naf"], date_creation=s["date_creation"], effectif=sources.EFFECTIFS.get(s.get("effectif")),
            opposition=1 if s["opposition"] else 0, sources=["Sirene"], fermee=0, chaine=1 if s.get("chaine") else 0,
        ))
    for e in ents:
        e["secteur_audit"] = GROUPES[e["groupe"]]["secteur_audit"]
    return ents


def _recent(iso, jours):
    try:
        return datetime.fromisoformat(iso) > datetime.now(timezone.utc) - timedelta(days=jours)
    except (TypeError, ValueError):
        return False


def _scan(sid, p):
    stop = _arret[sid]
    groupes = [g for g in p.get("groupes") or [] if g in GROUPES] or [k for k, g in GROUPES.items() if g["defaut"]]
    lat, lon, r = float(p["lat"]), float(p["lon"]), int(p["rayon_m"])
    cpt = {}
    if p.get("source") == "google":
        ents = _entreprises_google(sid, p, groupes, lat, lon, r, cpt, stop)
    else:
        ents = _entreprises_ouvertes(sid, p, groupes, lat, lon, r, cpt, stop)
    if ents is None:
        return _fin(sid, cpt, "arrete")
    return _suite(sid, p, ents, lat, lon, cpt, stop)


def _entreprises_ouvertes(sid, p, groupes, lat, lon, r, cpt, stop):
    """Entreprises de la zone d'après les sources ouvertes (Overture + Sirene)."""
    maj(sid, etape="Lecture des lieux Overture et des établissements Sirene", progression=0.03)

    def prog_sirene(k, n, page, pages):
        maj(sid, etape=f"Lieux Overture et établissements Sirene (page {page} sur {pages})", progression=0.05 + 0.15 * (k + min(page / pages, 1)) / n)
    # les deux sources sont indépendantes : elles sont lues en même temps
    with ThreadPoolExecutor(max_workers=2) as pool:
        f_ov = pool.submit(sources.overture_zone, lat, lon, r, set(groupes))
        f_si = pool.submit(sources.sirene_zone, lat, lon, r, set(groupes), progres=prog_sirene)
        rel, ov = f_ov.result()
        si, tronque = f_si.result()
    cpt["overture"] = len(ov)
    cpt["overture_publication"] = rel
    cpt["sirene"] = len(si)
    cpt["sirene_tronque"] = tronque
    if stop.is_set():
        return None

    maj(sid, etape="Rapprochement des sources", progression=0.22)
    ents = fusionner(ov, si)
    ents = [e for e in ents if not e.get("fermee")]
    cpt["entreprises"] = len(ents)
    cpt["opposition"] = sum(1 for e in ents if e.get("opposition"))
    cpt["chaines"] = sum(1 for e in ents if e.get("chaine"))
    for e in ents:
        base.enregistrer_entreprise(e)

    return ents


def rapprocher_sirene(lieux, si):
    """Associe chaque lieu Google à un établissement Sirene (moins de 120 m et nom proche)."""
    pris = set()
    for l in lieux:
        no = norm(l["nom"])
        best, bs = None, 0
        for i, s in enumerate(si):
            if i in pris or sources.distance_m(l["lat"], l["lon"], s["lat"], s["lon"]) > 120:
                continue
            noms = [norm(s["nom"]), norm(s["raison_sociale"])] + [norm(x) for x in s.get("enseignes") or []]
            sc = max(fuzz.ratio(no, n) if n and no else 0 for n in noms)
            sc = max(sc, max(fuzz.partial_ratio(no, n) if n and no and min(len(n), len(no)) >= 5 else 0 for n in noms) - 8,
                     max(fuzz.token_set_ratio(no, n) if n and no else 0 for n in noms) - 8)
            if sc > bs:
                best, bs = i, sc
        if best is not None and bs >= 80:
            pris.add(best)
            l["sirene"] = si[best]


def _entreprises_google(sid, p, groupes, lat, lon, r, cpt, stop):
    """Commerces actifs et bien notés sur Google Maps, rattachés à Sirene (SIRET, opposition à la prospection).

    Conditions de Google : seuls l'identifiant du lieu et nos propres constats sont enregistrés ;
    nom, note, avis, téléphone et adresse Google restent en mémoire."""
    from . import google
    note_min, avis_min = float(p.get("note_min") or 4), int(p.get("avis_min") or 0)
    maj(sid, etape="Recherche des commerces sur Google Maps", progression=0.03)
    with ThreadPoolExecutor(max_workers=1) as pool:
        f_si = pool.submit(sources.sirene_zone, lat, lon, r, set(groupes))

        def prog(fait, total, n):
            maj(sid, etape=f"Google Maps : recherche {fait} sur {total}, {n} commerce(s) retenu(s) pour l'instant",
                progression=0.03 + 0.15 * fait / max(total, 1))
        lieux, n_req, message = google.rechercher_zone(lat, lon, r, groupes, note_min, avis_min, progres=prog, stop=stop)
        cpt.update(google_recherches=n_req, google=len(lieux), note_min=note_min, avis_min=avis_min)
        if message:
            cpt["google_message"] = message
        if stop.is_set():
            return None
        maj(sid, etape="Établissements Sirene de la zone (SIRET, opposition à la prospection)", progression=0.19)
        try:
            si, tronque = f_si.result()
        except Exception as ex:  # noqa: BLE001
            traceback.print_exc()
            si, tronque = [], False
            cpt["sirene_erreur"] = str(ex)[:200]
    cpt["sirene"] = len(si)
    cpt["sirene_tronque"] = tronque
    rapprocher_sirene(lieux, si)
    ents = []
    for l in lieux:
        s = l.get("sirene")
        if s:
            # données Sirene (ouvertes) enregistrées ; le nom Google sert seulement à l'affichage
            rec = dict(id=s["siret"], groupe=l["groupe"], nom=s["nom"], lat=s["lat"], lon=s["lon"], adresse=s["adresse"],
                       code_postal=s["code_postal"], commune=s["commune"], siret=s["siret"], raison_sociale=s["raison_sociale"],
                       naf=s["naf"], date_creation=s["date_creation"], effectif=sources.EFFECTIFS.get(s.get("effectif")),
                       opposition=1 if s["opposition"] else 0, chaine=1 if s.get("chaine") else 0,
                       sources=["Google Maps", "Sirene"], google_place_id=l["id"])
        else:
            rec = dict(id="G" + l["id"], groupe=l["groupe"], sources=["Google Maps"], google_place_id=l["id"])
        rec["secteur_audit"] = GROUPES[l["groupe"]]["secteur_audit"]
        base.enregistrer_entreprise(rec)
        e = dict(rec)
        # pour la vérification du site : nom, téléphone, site déclaré et commune connus de Google (en mémoire)
        e.update(nom=l["nom"], telephone=l.get("telephone"), site_declare=l.get("site"),
                 lat=l["lat"], lon=l["lon"], commune=rec.get("commune") or _commune(l.get("adresse")))
        ents.append(e)
    cpt["entreprises"] = len(ents)
    cpt["rattachees_sirene"] = sum(1 for l in lieux if l.get("sirene"))
    cpt["opposition"] = sum(1 for e in ents if e.get("opposition"))
    cpt["chaines"] = sum(1 for e in ents if e.get("chaine"))
    maj(sid, compteurs=cpt)
    return ents


def _commune(adresse):
    m = re.search(r"\b\d{5}\s+([^,]+)", adresse or "")
    return m.group(1).strip() if m else None


def _suite(sid, p, ents, lat, lon, cpt, stop):
    # --- Situation du site de chaque entreprise
    chercher = bool(p.get("chercher_site", True))
    a_verifier = []
    for e in ents:
        old = base.ligne("SELECT site_statut, site_url, site_verifie_le FROM entreprises WHERE id=?", (e["id"],))
        if old and old["site_statut"] and _recent(old["site_verifie_le"], 30):
            e.update(site_statut=old["site_statut"], site_url=old["site_url"])
        else:
            a_verifier.append(e)
    fait = 0
    maj(sid, etape=f"Vérification des sites : 0 sur {len(a_verifier)}", progression=0.25)
    with ThreadPoolExecutor(max_workers=24) as pool:
        # une seule requête à la fois par site ; 24 entreprises différentes sont vérifiées en parallèle
        futs = {pool.submit(sites.situation, e, chercher and not e.get("chaine")): e for e in a_verifier}
        for f in as_completed(futs):
            e = futs[f]
            try:
                st, url, det = f.result()
            except Exception as ex:  # noqa: BLE001
                st, url, det = None, None, {"erreur": str(ex)[:200]}
            if st:
                e.update(site_statut=st, site_url=url)
                base.enregistrer_entreprise(dict(id=e["id"], site_statut=st, site_url=url, site_detail=det,
                                                 site_verifie_le=base.maintenant()))
            fait += 1
            if fait % 5 == 0 or fait == len(a_verifier):
                part = 0.6 if p["mode"] == "sans_site" else 0.3
                maj(sid, etape=f"Vérification des sites : {fait} sur {len(a_verifier)}", progression=0.25 + part * fait / max(len(a_verifier), 1))
            if stop.is_set():
                pool.shutdown(cancel_futures=True)
                break
    cpt["avec_site"] = sum(1 for e in ents if e.get("site_statut") == "site")
    cpt["sans_site"] = sum(1 for e in ents if e.get("site_statut") in sites.SANS_SITE)
    cpt["non_verifie"] = sum(1 for e in ents if not e.get("site_statut"))

    if p["mode"] == "sans_site":
        for e in ents:
            ret = e.get("site_statut") in sites.SANS_SITE and not e.get("chaine")
            motif = "enseigne ou réseau national" if e.get("chaine") else sites.LIBELLES.get(e.get("site_statut"), "non vérifié")
            base.ex("INSERT OR REPLACE INTO scan_resultats VALUES (?,?,?,?)", (sid, e["id"], 1 if ret else 0, motif))
        return _fin(sid, cpt, "arrete" if stop.is_set() else "termine")

    # --- Mode SEO faible : audit des sites
    seuil = int(p.get("seuil_seo", 50))
    maxi = int(p.get("max_audits", 25))
    avec = [e for e in ents if e.get("site_statut") == "site" and e.get("site_url") and not e.get("chaine")]
    avec.sort(key=lambda e: sources.distance_m(lat, lon, e["lat"], e["lon"]))
    if p.get("source") == "google":
        from . import google
        avec.sort(key=lambda e: -((google.de_place(e.get("google_place_id")) or {}).get("avis") or 0))
    cible = avec[:maxi]
    cpt["sites_a_auditer"] = len(avec)
    cpt["audites"] = 0
    for e in ents:
        if e not in cible:
            base.ex("INSERT OR REPLACE INTO scan_resultats VALUES (?,?,?,?)",
                    (sid, e["id"], 0, "hors limite d'audit" if e in avec else ("enseigne ou réseau national" if e.get("chaine") else sites.LIBELLES.get(e.get("site_statut"), "non vérifié"))))
    from .audit_site import auditer

    def un_audit(e):
        if stop.is_set():
            return e, None
        old = base.ligne("SELECT date, doc FROM audits WHERE entreprise_id=?", (e["id"],))
        if old and _recent(old["date"], 30) and json.loads(old["doc"]).get("url") and p.get("reutiliser", True):
            return e, json.loads(old["doc"])
        from . import google
        a = auditer(google.completer(base.entreprise(e["id"])))
        base.enregistrer_audit(e["id"], a)
        return e, a

    # Trois sites audités en même temps (chaque site reste exploré une page à la fois) ;
    # Lighthouse, lui, mesure un site à la fois pour que les vitesses ne soient pas faussées.
    fait = 0
    maj(sid, etape=f"Audit SEO & GEO : 0 sur {len(cible)}", progression=0.55)
    with ThreadPoolExecutor(max_workers=3) as pool:
        for f in as_completed([pool.submit(un_audit, e) for e in cible]):
            try:
                e, a = f.result()
            except Exception as ex:  # noqa: BLE001
                traceback.print_exc()
                continue
            fait += 1
            maj(sid, etape=f"Audit SEO & GEO : {fait} sur {len(cible)} ({e['nom']})", progression=0.55 + 0.44 * fait / max(len(cible), 1))
            if a is None:
                continue
            cpt["audites"] += 1
            sc = (a.get("scores") or {}).get("seo")
            if a.get("statut") == "audite" and sc is not None:
                ret, motif = sc <= seuil, f"SEO {sc}/100"
            else:
                ret, motif = False, a.get("libelle") or a.get("statut")
            base.ex("INSERT OR REPLACE INTO scan_resultats VALUES (?,?,?,?)", (sid, e["id"], 1 if ret else 0, motif))
            maj(sid, compteurs=cpt)
    return _fin(sid, cpt, "arrete" if stop.is_set() else "termine")


def _fin(sid, cpt, statut):
    n = base.ligne("SELECT count(*) n FROM scan_resultats WHERE scan_id=? AND retenue=1", (sid,))["n"]
    cpt["retenues"] = n
    maj(sid, statut=statut, etape="Scan terminé" if statut == "termine" else "Scan arrêté", progression=1,
        compteurs=cpt, fini_le=base.maintenant())
