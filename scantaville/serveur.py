"""Serveur local de Scan ta ville (accessible seulement depuis cet ordinateur : http://127.0.0.1:8765)."""
import csv
import io
import json
import os
import threading
import time

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import base, google, mise_a_jour, scan, sites, sources
from .secteurs import GROUPES

ICI = os.path.dirname(os.path.abspath(__file__))
app = FastAPI(title="Scan ta ville", docs_url=None, redoc_url=None)
app.mount("/static", StaticFiles(directory=os.path.join(ICI, "static")), name="static")


@app.get("/")
def accueil():
    # Numéro de version ajouté aux liens : après une mise à jour, le navigateur recharge les nouveaux fichiers
    v = mise_a_jour.version_locale()
    html = open(os.path.join(ICI, "static", "index.html"), encoding="utf-8").read()
    for f in ("app.js", "style.css", "leaflet/leaflet.js", "leaflet/leaflet.css"):
        html = html.replace(f'/static/{f}"', f'/static/{f}?v={v}"')
    return Response(html, media_type="text/html; charset=utf-8", headers={"Cache-Control": "no-cache"})


@app.get("/api/config")
def config():
    import shutil
    try:
        import playwright  # noqa: F401
        pw = True
    except ImportError:
        pw = False
    return dict(
        groupes=[dict(cle=k, nom=g["nom"], defaut=g["defaut"]) for k, g in GROUPES.items()],
        lighthouse=bool(shutil.which("lighthouse")), rendu_js=pw,
        common_crawl=os.path.exists(os.environ.get("CC_RANKS") or os.path.join(base.DOSSIER, "cc_ranks.tsv")),
        dossier=base.DOSSIER, plateformes=sources.PLATEFORMES, en_ligne=sorted(sources.EN_LIGNE),
    )


class ScanDemande(BaseModel):
    mode: str = Field(pattern="^(sans_site|seo_faible)$")
    lat: float = Field(ge=41, le=51.5)
    lon: float = Field(ge=-5.5, le=10)
    rayon_m: int = Field(ge=100, le=3000)
    lieu: str | None = None
    groupes: list[str] = []
    chercher_site: bool = True
    seuil_seo: int = Field(default=50, ge=0, le=100)
    max_audits: int = Field(default=25, ge=1, le=200)
    source: str = Field(default="ouvertes", pattern="^(ouvertes|google)$")
    note_min: float = Field(default=4.0, ge=0, le=5)
    avis_min: int = Field(default=20, ge=0, le=100000)


@app.post("/api/scans")
def nouveau_scan(d: ScanDemande):
    if d.source == "google" and not google.cle():
        raise HTTPException(400, "Enregistre d'abord ta clé Google (bloc « Clé Google » du formulaire).")
    if base.ligne("SELECT id FROM scans WHERE statut='en_cours'"):
        raise HTTPException(409, "Un scan est déjà en cours. Attends la fin ou arrête-le.")
    return {"id": scan.lancer(d.model_dump())}


def _scan(s):
    s = dict(s)
    s["compteurs"] = json.loads(s["compteurs"]) if s.get("compteurs") else {}
    s["options"] = json.loads(s["options"]) if s.get("options") else {}
    return s


@app.get("/api/scans")
def liste_scans():
    return [_scan(s) for s in base.lignes("SELECT * FROM scans ORDER BY id DESC LIMIT 50")]


@app.get("/api/scans/{sid}")
def etat_scan(sid: int):
    s = base.ligne("SELECT * FROM scans WHERE id=?", (sid,))
    if not s:
        raise HTTPException(404)
    return _scan(s)


@app.post("/api/scans/{sid}/arreter")
def arreter_scan(sid: int):
    scan.arreter(sid)
    return {"ok": True}


@app.delete("/api/scans/{sid}")
def supprimer_scan(sid: int):
    base.ex("DELETE FROM scan_resultats WHERE scan_id=?", (sid,))
    base.ex("DELETE FROM scans WHERE id=? AND statut!='en_cours'", (sid,))
    return {"ok": True}


RES_SQL = """SELECT e.id, e.nom, e.groupe, e.categorie, e.lat, e.lon, e.adresse, e.code_postal, e.commune, e.telephone,
  e.siret, e.raison_sociale, e.site_statut, e.site_url, e.presence, e.opposition, e.chaine, e.sources, e.date_creation, e.effectif,
  e.plateformes, e.confiance, e.naf, e.google_place_id,
  r.retenue, r.motif, a.seo, a.geo, a.global_, a.statut AS audit_statut, v.doc AS verif
  FROM scan_resultats r JOIN entreprises e ON e.id = r.entreprise_id
  LEFT JOIN audits a ON a.entreprise_id = e.id LEFT JOIN verifs v ON v.entreprise_id = e.id
  WHERE r.scan_id = ?"""


def _res(r):
    r = dict(r)
    r["verif"] = json.loads(r["verif"]) if r.get("verif") else {}
    try:
        r["sources"] = json.loads(r["sources"]) if r.get("sources") else []
    except ValueError:
        r["sources"] = [r["sources"]]
    try:
        r["plateformes"] = json.loads(r["plateformes"]) if r.get("plateformes") else []
    except ValueError:
        r["plateformes"] = []
    r["groupe_nom"] = GROUPES.get(r.get("groupe"), {}).get("nom")
    r["site_libelle"] = sites.LIBELLES.get(r.get("site_statut"), "Non vérifié")
    r["nom_officiel"] = r.get("nom")
    # données enregistrées (sources ouvertes), seules exportées en CSV ; les données Google restent à l'écran
    r["off"] = {k: r.get(k) for k in ("adresse", "code_postal", "commune", "telephone")}
    g = google.de_place(r.get("google_place_id"))
    if g:
        r = google.completer(r)
        r["google"] = g
    else:
        r["google"] = google._notes.get(r["id"])
    if not r.get("nom"):
        r["nom"] = "Fiche Google à recharger"
        r["a_recharger"] = True
    return r


@app.get("/api/scans/{sid}/resultats")
def resultats(sid: int):
    return [_res(r) for r in base.lignes(RES_SQL, (sid,))]


@app.get("/api/scans/{sid}/export.csv")
def export(sid: int, tout: int = 0, opposition: int = 0):
    rows = [_res(r) for r in base.lignes(RES_SQL, (sid,))]
    rows = [r for r in rows if (tout or r["retenue"]) and (opposition or not r["opposition"])]
    f = io.StringIO()
    w = csv.writer(f, delimiter=";")
    w.writerow(["Nom", "Activité", "Adresse", "Code postal", "Commune", "Téléphone", "SIRET", "Raison sociale",
                "Situation du site", "Site", "Note SEO", "Note GEO", "Note globale", "Motif", "Statut de vérification",
                "Remarque"])
    for r in rows:
        v = r["verif"]
        w.writerow([r["nom"], r["groupe_nom"], r["adresse"], r["code_postal"], r["commune"], r["telephone"], r["siret"],
                    r["raison_sociale"], r["site_libelle"], r["site_url"], r["seo"], r["geo"], r["global_"], r["motif"],
                    " / ".join(x for x in [v.get("existence"), v.get("site"), "amélioration SEO" if v.get("amelioration_seo") else None] if x),
                    v.get("note")])
    return Response("﻿" + f.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="scan-{sid}.csv"'})


@app.get("/api/entreprises/{eid}")
def fiche(eid: str):
    e = base.entreprise(eid)
    if not e:
        raise HTTPException(404)
    e["groupe_nom"] = GROUPES.get(e.get("groupe"), {}).get("nom")
    e["site_libelle"] = sites.LIBELLES.get(e.get("site_statut"), "Non vérifié")
    if google.de_place(e.get("google_place_id")):
        e = google.completer(e)
    else:
        e["google"] = google._notes.get(eid)
    if not e.get("nom"):
        e["nom"] = "Fiche Google à recharger"
    return e


@app.get("/api/base")
def toute_la_base():
    """Toutes les entreprises déjà connues, pour l'affichage « toute ma base » sur la carte."""
    rows = base.lignes("""SELECT e.id, e.nom, e.groupe, e.lat, e.lon, e.site_statut, e.opposition, a.seo, a.global_, v.doc AS verif
                          FROM entreprises e LEFT JOIN audits a ON a.entreprise_id=e.id LEFT JOIN verifs v ON v.entreprise_id=e.id
                          WHERE e.lat IS NOT NULL""")
    for r in rows:
        r["verif"] = json.loads(r["verif"]) if r.get("verif") else {}
    return rows


class Verif(BaseModel):
    existence: str | None = None
    site: str | None = None
    amelioration_seo: bool | None = None
    url_trouvee: str | None = None
    note: str | None = None
    note_google: float | None = Field(default=None, ge=1, le=5)
    nb_avis: int | None = Field(default=None, ge=0, le=1000000)


@app.put("/api/entreprises/{eid}/verif")
def verifier(eid: str, v: Verif):
    old = base.ligne("SELECT doc FROM verifs WHERE entreprise_id=?", (eid,))
    doc = json.loads(old["doc"]) if old else {}
    doc.update(v.model_dump(exclude_unset=True))
    doc["maj"] = base.maintenant()
    base.ex("INSERT OR REPLACE INTO verifs VALUES (?,?,?)", (eid, json.dumps(doc, ensure_ascii=False), doc["maj"]))
    return doc


_audits_en_cours = set()


@app.post("/api/entreprises/{eid}/audit")
def relancer_audit(eid: str):
    e = base.entreprise(eid)
    if not e or not e.get("site_url"):
        raise HTTPException(400, "Pas de site à auditer pour cette entreprise.")
    if eid in _audits_en_cours:
        return {"en_cours": True}
    _audits_en_cours.add(eid)

    def job():
        from .audit_site import auditer
        try:
            base.enregistrer_audit(eid, auditer(e))
        finally:
            _audits_en_cours.discard(eid)
    threading.Thread(target=job, daemon=True).start()
    return {"en_cours": True}


@app.get("/api/entreprises/{eid}/audit")
def etat_audit(eid: str):
    a = base.ligne("SELECT doc FROM audits WHERE entreprise_id=?", (eid,))
    return {"en_cours": eid in _audits_en_cours, "audit": json.loads(a["doc"]) if a else None}


class GoogleReglages(BaseModel):
    cle: str | None = Field(default=None, max_length=200)
    plafond: int | None = Field(default=None, ge=0, le=1000)


@app.get("/api/google")
def google_etat():
    return google.etat()


@app.put("/api/google")
def google_reglages(g: GoogleReglages):
    if g.cle is not None:
        base.ecrire_reglage("google_cle", g.cle.strip() or None)
    if g.plafond is not None:
        base.ecrire_reglage("google_plafond", g.plafond)
    return google.etat()


class GoogleDemande(BaseModel):
    ids: list[str] = Field(max_length=1000)


@app.post("/api/google/notes")
def google_notes(d: GoogleDemande):
    if not google.cle():
        raise HTTPException(400, "Enregistre d'abord ta clé Google.")
    google.lancer(d.ids)
    return google.etat()


@app.get("/api/maj")
def maj_etat():
    return mise_a_jour.verifier()


@app.post("/api/maj")
def maj_lancer():
    if base.ligne("SELECT 1 FROM scans WHERE statut='en_cours'"):
        raise HTTPException(409, "Un scan est en cours. Attends la fin du scan ou arrête-le, puis relance la mise à jour.")
    mise_a_jour.lancer()
    return JSONResponse({"ok": True})


@app.get("/api/version")
def version():
    return {"version": mise_a_jour.version_locale(), **{k: mise_a_jour._etat[k] for k in ("en_cours", "erreur", "etape")}}


@app.post("/api/arreter")
def arreter_app():
    """Bouton « Arrêter l'application » : ferme le serveur proprement après la réponse."""
    def stop():
        time.sleep(0.5)
        os._exit(0)
    threading.Thread(target=stop, daemon=True).start()
    return JSONResponse({"ok": True})
