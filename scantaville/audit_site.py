"""Audit SEO & GEO d'une entreprise : collecte réelle du site puis notation (moteur de l'audit des 50 fiches)."""
import json
import os
import shutil

from . import base
from .audit import collecte, notation

_cc = {"charge": False, "data": None}


def rangs_common_crawl():
    """Rangs de domaines Common Crawl, facultatifs (fichier cc_ranks.tsv dans le dossier de données)."""
    if not _cc["charge"]:
        chemin = os.environ.get("CC_RANKS") or os.path.join(base.DOSSIER, "cc_ranks.tsv")
        _cc["data"] = collecte.charger_cc(chemin)
        _cc["charge"] = True
    return _cc["data"]


def fiche_de(e):
    return dict(
        id=e["id"], nom=e.get("nom"), secteur=e.get("secteur_audit"), commune=e.get("commune"),
        code_postal=e.get("code_postal"), telephone=e.get("telephone"), siret=e.get("siret"),
        site={"url": e.get("site_url")} if e.get("site_url") else None,
        plateforme=e.get("presence"), adresse=e.get("adresse"),
        sources=", ".join(e.get("sources") or []) if isinstance(e.get("sources"), list) else e.get("sources"),
        sources_verifiees=["Overture", "Sirene"],
    )


def auditer(e):
    fiche = fiche_de(e)
    d = os.path.join(base.DOSSIER, "audits", e["id"])
    if os.path.isdir(d):
        shutil.rmtree(d, ignore_errors=True)
    os.makedirs(d, exist_ok=True)
    collecte.collecter(fiche, os.path.join(base.DOSSIER, "audits"), rangs_common_crawl())
    a = notation.noter(fiche, d)
    with open(os.path.join(d, "audit.json"), "w", encoding="utf-8") as f:
        json.dump(a, f, ensure_ascii=False, indent=1)
    # on ne garde que la collecte et l'audit, pas les pages copiées
    for n in os.listdir(d):
        if n.endswith(".html") or (n.startswith("r") and n.endswith(".json")) or n == "lighthouse.json":
            try:
                os.remove(os.path.join(d, n))
            except OSError:
                pass
    return a
