"""Scan ta ville - Audit SEO & GEO, étape 2 : notation à partir des observations collectées.

Aucun appel réseau : relit <dossier>/<id>/collecte.json et les pages enregistrées, applique la grille
(méthodologie v1.0) et écrit <dossier>/<id>/audit.json. Relancer ce script donne toujours la même note
pour les mêmes observations.

Principe : chaque critère vaut des points fixes. Il est soit évalué (0 à 1 de ses points, avec le constat
observé), soit « non évalué » (None) quand l'observation est impossible. La note d'une catégorie est
ramenée à ses critères évalués ; la couverture indique la part des points réellement évalués.

Usage : python notation.py <fiches.json> <dossier> [id ...]
"""
import json
import os
import re
import sys
import unicodedata
from datetime import datetime, timezone
from urllib.parse import urlparse

from bs4 import BeautifulSoup

VERSION = "1.0"
ANNEE = datetime.now(timezone.utc).year

# --------------------------------------------------------------------------- outils texte

def sans_accent(s):
    return unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()


def mots(s):
    return re.findall(r"[a-zA-Zà-ÿÀ-ß0-9][a-zA-Zà-ÿÀ-ß0-9'’-]*", s or "")


def chiffres(s):
    return re.sub(r"\D", "", s or "")


def host(u):
    h = (urlparse(u or "").hostname or "").lower()
    return h[4:] if h.startswith("www.") else h


STOP_NOM = {"le", "la", "les", "l", "de", "du", "des", "d", "et", "sarl", "sas", "sasu", "eurl", "sa", "chez", "au",
            "aux", "a", "the", "and", "&", "06"}

# --------------------------------------------------------------------------- adaptation au secteur
SECTEURS = {
    "Restauration": dict(
        vocab=r"restaurant|cuisine|cr[eê]pe|pizz|sushi|bar\b|brasserie|caf[eé]|traiteur|glac|plat|menu|bistro|snack|burger|gastronom|tapas|food",
        attendus=[("carte ou menu", r"\bcarte\b|\bmenu|nos plats|formules?\b|entr[ée]es|desserts"),
                  ("horaires", None), ("réservation ou commande", r"r[ée]serv|booking|thefork|commander|click|à emporter|livraison")],
        pratique=["horaires", "prix", "reservation"], horaires_requis=True),
    "Bâtiment": dict(
        vocab=r"r[ée]nov|travaux|ma[cç]onn|plomb|[ée]lectri|serrur|chauffag|climatis|peintur|couvreur|toiture|menuis|b[aâ]timent|artisan|ramonage|carrel|isolation|fa[cç]ade|d[ée]pannage|chantier|construction|terrassement|sanitaire|ferronn|m[ée]tallerie|protection",
        attendus=[("prestations détaillées", r"prestation|nos services|nos m[ée]tiers|savoir-faire|r[ée]novation|installation|d[ée]pannage|travaux de"),
                  ("zone d'intervention", None), ("réalisations ou photos de chantiers", r"r[ée]alisation|chantier|avant.{0,5}apr[eè]s|galerie|portfolio|projets"),
                  ("demande de devis", r"devis")],
        pratique=["zone", "devis", "contact"], horaires_requis=False),
    "Coiffure et beauté": dict(
        vocab=r"coiff|esth[ée]ti|institut|beaut|soin|[ée]pilation|laser|ongle|manucur|massage|spa\b|barbier|maquill|cils|sourcils|visage|onglerie",
        attendus=[("liste des prestations", r"prestation|nos soins|soins? du|coupe|coloration|[ée]pilation|massage|manucure|forfait"),
                  ("tarifs", r"tarif|prix|€"), ("prise de rendez-vous", r"rendez-vous|rdv|r[ée]serv|planity|booking|prendre rendez")],
        pratique=["horaires", "prix", "reservation"], horaires_requis=True),
    "Garages": dict(
        vocab=r"garage|m[ée]cani|carrosser|entretien|r[ée]paration|pneu|vidange|contr[oô]le technique|automobile|v[ée]hicule|voiture|moto|diagnostic|freinage|embrayage|occasion",
        attendus=[("services proposés", r"entretien|r[ée]paration|vidange|pneu|carrosserie|diagnostic|freinage|contr[oô]le|nos services"),
                  ("tarifs ou devis", r"tarif|prix|€|devis"), ("prise de rendez-vous ou contact", r"rendez-vous|rdv|r[ée]serv|contact")],
        pratique=["horaires", "prix", "contact"], horaires_requis=True),
    "Commerces de proximité": dict(
        vocab=r"boutique|magasin|[ée]picerie|chaussure|shoes|v[êe]tement|mode|bijou|cosm[ée]ti|\bbio\b|organic|produits?|fromag|cave|vins?\b|fleur|librair|optique|lunette|d[ée]co|cadeau|gourmet|miel|manuka|concept|pr[êe]t-[àa]-porter|accessoire|sac|jouet|enfant|b[ée]b[ée]|v[ée]lo|tabac|presse",
        attendus=[("présentation des produits ou de l'offre", r"produit|collection|nos marques|boutique|catalogue|rayon|gamme|nouveaut"),
                  ("horaires", None), ("accès ou adresse du magasin", r"\b\d{1,4}\s*,?\s*(rue|avenue|boulevard|bd|place|chemin|route|quai|cours|promenade)\b|nous trouver|itin[ée]raire|plan d.acc[eè]s|acc[eè]s au magasin")],
        pratique=["horaires", "prix", "contact"], horaires_requis=True),
}
SECTEUR_DEFAUT = dict(vocab=r"service|entreprise|activit", attendus=[("présentation de l'offre", r"service|prestation|produit|offre")],
                      pratique=["horaires", "contact"], horaires_requis=True)

TYPES_LOCAUX = {"LocalBusiness", "Restaurant", "FoodEstablishment", "CafeOrCoffeeShop", "BarOrPub", "Bakery", "FastFoodRestaurant",
                "IceCreamShop", "Winery", "HomeAndConstructionBusiness", "Plumber", "Electrician", "Locksmith", "RoofingContractor",
                "GeneralContractor", "HousePainter", "HVACBusiness", "MovingCompany", "ProfessionalService", "BeautySalon",
                "HairSalon", "DaySpa", "HealthAndBeautyBusiness", "NailSalon", "TattooParlor", "AutoRepair", "AutomotiveBusiness",
                "AutoDealer", "AutoBodyShop", "AutoPartsStore", "AutoWash", "MotorcycleRepair", "TireShop", "Store", "ShoeStore",
                "ClothingStore", "GroceryStore", "JewelryStore", "HealthStore", "FurnitureStore", "GardenStore", "Florist",
                "BookStore", "ConvenienceStore", "OutletStore", "SportingGoodsStore", "ToyStore", "LiquorStore", "Optician",
                "MedicalBusiness", "LodgingBusiness", "Hotel", "EntertainmentBusiness", "SportsActivityLocation", "FinancialService",
                "RealEstateAgent", "LegalService", "EmergencyService"}

COMMUNES_06 = ["nice", "cannes", "antibes", "juan-les-pins", "vallauris", "golfe-juan", "mougins", "le cannet", "mandelieu",
               "cagnes", "saint-laurent-du-var", "villeneuve-loubet", "sophia", "grasse", "biot", "valbonne", "menton",
               "monaco", "beausoleil", "villefranche", "saint-jean-cap-ferrat", "eze", "la trinite", "carros", "vence",
               "saint-paul", "la colle", "roquefort", "mouans", "le rouret", "theoule", "cap d'ail", "drap", "contes",
               "levens", "saint-martin-du-var", "frejus", "saint-raphael", "alpes-maritimes", "cote d'azur"]

# --------------------------------------------------------------------------- extraction d'une page

def lire_json(p):
    try:
        return json.load(open(p, encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return None


def texte_visible(soup):
    s = BeautifulSoup(str(soup), "lxml")
    for t in s(["script", "style", "noscript", "template", "svg"]):
        t.decompose()
    return re.sub(r"\s+", " ", s.get_text(" ", strip=True))


def jsonld(soup):
    blocs, erreurs = [], 0
    for sc in soup.find_all("script", attrs={"type": re.compile("ld\\+json", re.I)}):
        try:
            d = json.loads(sc.string or sc.get_text() or "")
        except Exception:  # noqa: BLE001
            erreurs += 1
            continue
        pile = d if isinstance(d, list) else [d]
        while pile:
            x = pile.pop()
            if isinstance(x, dict):
                if "@graph" in x and isinstance(x["@graph"], list):
                    pile += x["@graph"]
                    continue
                blocs.append(x)
    return blocs, erreurs


def types_de(b):
    t = b.get("@type")
    return [t] if isinstance(t, str) else [x for x in (t or []) if isinstance(x, str)]


def extraire(html, rendu, url, http):
    """Observations sur une page : on lit le DOM rendu (comme Googlebot) et on garde le HTML brut pour comparer."""
    dom = (rendu or {}).get("html") or html or ""
    soup = BeautifulSoup(dom, "lxml")
    brut = BeautifulSoup(html or "", "lxml")
    txt = (rendu or {}).get("text") or texte_visible(soup)
    txt = re.sub(r"\s+", " ", txt)
    t_brut = texte_visible(brut) if html else ""
    title = (soup.title.get_text(" ", strip=True) if soup.title else "") or ""
    md = soup.find("meta", attrs={"name": re.compile("^description$", re.I)})
    mr = " ".join((m.get("content") or "") for m in soup.find_all("meta", attrs={"name": re.compile("^(robots|googlebot|bingbot)$", re.I)})).lower()
    canon = soup.find("link", rel=lambda v: v and "canonical" in (v if isinstance(v, list) else [v]))
    hs = [(int(h.name[1]), h.get_text(" ", strip=True)) for h in soup.find_all(re.compile("^h[1-6]$"))]
    imgs = [i for i in soup.find_all("img") if not re.search(r"(pixel|spacer|tracking|1x1)", i.get("src") or "", re.I)
            and (i.get("width") not in ("1", "0"))]
    alt_ok = sum(1 for i in imgs if (i.get("alt") or "").strip())
    alt_absent = sum(1 for i in imgs if i.get("alt") is None)
    hrefs = [(a.get("href") or "").strip() for a in soup.find_all("a")]
    tels = [h for h in hrefs if h.lower().startswith("tel:")]
    mails = [h for h in hrefs if h.lower().startswith("mailto:")]
    iframes = [f.get("src") or f.get("data-src") or "" for f in soup.find_all("iframe")]
    blocs, err_ld = jsonld(soup)
    micro = [x.get("itemtype") for x in soup.find_all(attrs={"itemtype": True})]
    html_tag = soup.find("html")
    corps = soup.find("body")
    li_contenu = 0
    tables = len(soup.find_all("table"))
    for li in soup.find_all("li"):
        if not li.find_parent(["nav", "header", "footer"]) and len(li.get_text(" ", strip=True)) > 15:
            li_contenu += 1
    return dict(
        url=url, status=(http or {}).get("status"), title=title, description=(md.get("content") or "").strip() if md else None,
        meta_robots=mr, x_robots=((http or {}).get("x_robots") or "").lower(), canonical=canon.get("href") if canon else None,
        h=hs, nb_mots=len([w for w in mots(txt) if re.search(r"[a-zA-Zà-ÿ]", w)]),
        nb_mots_brut=len([w for w in mots(t_brut) if re.search(r"[a-zA-Zà-ÿ]", w)]), texte=txt,
        nb_img=len(imgs), alt_ok=alt_ok, alt_absent=alt_absent, tels=tels, mails=mails, hrefs=hrefs, iframes=iframes,
        jsonld=blocs, jsonld_erreurs=err_ld, microdonnees=micro, lang=(html_tag.get("lang") if html_tag else None),
        viewport=bool(soup.find("meta", attrs={"name": re.compile("^viewport$", re.I)})), li=li_contenu, tables=tables,
        formulaire=bool(soup.find("form")), flash=bool(re.search(r"\.swf\b|shockwave", dom, re.I)),
        meta_modif=[m.get("content") for m in soup.find_all("meta", attrs={"property": re.compile("modified_time|updated_time")})],
        texte_corps_vide=not (corps and corps.get_text(strip=True)),
    )

# --------------------------------------------------------------------------- critères

def casse(x):
    """Lien réellement cassé : 404, 410, erreur serveur ou pas de réponse. 401/403/406/429 = accès refusé au robot, pas un lien cassé."""
    st = x.get("status")
    return st is None or st in (404, 410) or st >= 500


class Grille:
    def __init__(self):
        self.c = []

    def add(self, cid, axe, cat, pts, titre, score, constat, prio=None, impact=None, probleme=None):
        """score : 0..1 ou None (non évalué). prio : priorité si le critère échoue complètement."""
        if score is not None:
            score = max(0.0, min(1.0, float(score)))
        self.c.append(dict(id=cid, axe=axe, cat=cat, pts=pts, titre=titre, score=score, constat=constat,
                           prio=prio, impact=impact, probleme=probleme))


CATS = {
    "seo": [("tech", "Technique et indexation", 20), ("onpage", "Optimisation on-page et structure", 20),
            ("contenu", "Qualité et pertinence du contenu", 20), ("local", "Référencement local", 20),
            ("perf", "Performances et expérience mobile", 10), ("autorite", "Autorité et crédibilité", 10)],
    "geo": [("acces", "Accessibilité pour les systèmes automatisés", 15), ("identite", "Clarté de l'identité et des informations", 20),
            ("semantique", "Qualité sémantique et réponses aux questions", 20), ("donnees", "Données structurées", 15),
            ("externe", "Autorité et présence externe", 20), ("fraicheur", "Actualisation et fiabilité", 10)],
}

NON_EVALUES_TOUJOURS = [
    "Fiche Google Business Profile (complétude, avis, note) : aucune source gratuite et autorisée ne permet de la lire.",
    "Backlinks détaillés (nombre, qualité, ancres) : outils payants ; seul le graphe de liens public Common Crawl est utilisé.",
    "Positions réelles dans Google et pages réellement indexées : nécessite la Search Console du propriétaire.",
    "Présence effective dans les réponses de ChatGPT, Perplexity ou Gemini : non mesurée (réponses variables, pas d'accès gratuit fiable). La note GEO mesure une préparation, pas une présence.",
    "Données de terrain Core Web Vitals (CrUX) : Lighthouse fournit des mesures de laboratoire sur un seul passage.",
]


def noter(fiche, d):
    obs = lire_json(os.path.join(d, "collecte.json"))
    base = dict(id=fiche["id"], methode=VERSION, date_audit=(obs or {}).get("date"))
    if not obs:
        return dict(base, statut="non_audite", libelle="Pas encore audité")
    sit = obs["situation"]
    if sit == "aucun_site":
        plat = fiche.get("plateforme")
        return dict(base, statut="aucun_site", libelle="Aucun site internet",
                    raison="Aucun site n'est déclaré dans OpenStreetMap, Overture ou Sirene, et la recherche automatique de domaine n'a rien trouvé." if fiche.get("recherche") else "Aucun site n'est déclaré dans les sources ouvertes.",
                    presence=(f"Seule présence en ligne connue : {plat}" if plat else None))
    if sit == "domaine_inexistant":
        return dict(base, statut="impossible", libelle="Audit impossible", url=obs["url_declaree"],
                    raison=f"Le nom de domaine déclaré ({host(obs['url_declaree'])}) n'existe plus : aucune réponse DNS le {obs['date'][:10]}. L'entreprise n'a donc pas de site à cette adresse ; un autre site peut exister ailleurs.")
    if sit == "inaccessible":
        a = obs.get("accueil_http") or {}
        motif = {"certificat": "certificat de sécurité invalide", "connexion": "connexion refusée ou impossible",
                 "delai": "aucune réponse dans le délai"}.get(a.get("erreur"), a.get("erreur") or "")
        if a.get("status"):
            motif = f"le serveur répond par une erreur HTTP {a['status']}"
        return dict(base, statut="impossible", libelle="Audit impossible", url=obs["url_declaree"],
                    raison=f"Site inaccessible le {obs['date'][:10]} : {motif}. Un site inaccessible n'est pas forcément un site disparu ; à revérifier.")
    if sit == "non_officiel":
        return dict(base, statut="non_officiel", libelle="Aucun site officiel", url=obs.get("url_finale"),
                    raison=f"Le lien déclaré mène vers une page de type « {obs['non_officiel']} », pas vers un site propre à l'entreprise. Cette page n'est pas notée comme un site officiel.")
    return noter_site(fiche, d, obs, base)


def noter_site(fiche, d, obs, base):
    sect = SECTEURS.get(fiche.get("secteur"), SECTEUR_DEFAUT)
    pages = []
    for p in obs["pages"]:
        raw = None
        fp = os.path.join(d, f"p{p['n']}.html")
        if os.path.exists(fp):
            raw = open(fp, encoding="utf-8").read()
        rendu = lire_json(os.path.join(d, f"r{p['n']}.json"))
        if (p["http"].get("status") or 0) >= 400 or (raw is None and not (rendu or {}).get("html")):
            pages.append(dict(role=p["role"], url=p["url"], status=p["http"].get("status"), ko=True))
            continue
        e = extraire(raw, rendu, p["url"], p["http"])
        e["role"] = p["role"]
        pages.append(e)
    ok = [p for p in pages if not p.get("ko")]
    acc = ok[0]
    tout = " ".join(p["texte"] for p in ok)
    tout_a = sans_accent(tout)
    acc_a = sans_accent(acc["texte"])
    lh = obs.get("lighthouse") or {}
    lh_ok = lh and not lh.get("erreur") and (lh.get("categories") or {}).get("performance") is not None
    rob = obs.get("robots") or {}
    sm = obs.get("sitemap") or {}
    g = Grille()
    tous_jsonld = [b for p in ok for b in p["jsonld"]]
    types = sorted({t for b in tous_jsonld for t in types_de(b)})
    nom_mots = [w for w in mots(sans_accent(fiche.get("nom"))) if w not in STOP_NOM and len(w) > 1]
    tel_fiche = chiffres(fiche.get("telephone"))[-9:] if fiche.get("telephone") else None
    tels_site = {chiffres(t)[-9:] for p in ok for t in p["tels"] if len(chiffres(t)) >= 9}
    tels_site |= {chiffres(m)[-9:] for m in re.findall(r"(?:\+33\s?|0)[1-9](?:[\s.\-]?\d{2}){4}", tout)}
    ville = sans_accent(fiche.get("commune"))
    cp = fiche.get("code_postal")
    rx_vocab = re.compile(sect["vocab"], re.I)
    RUE = r"\b\d{1,4}\s*(bis|ter)?\s*,?\s*(rue|avenue|av\.|boulevard|bd|place|chemin|route|quai|all[ée]e|impasse|cours|promenade|esplanade|traverse|corniche)\b"

    # ---- Étape 1 : le site est-il bien celui de l'entreprise ?
    parking = re.search(r"domain(?: name)? is for sale|this domain (?:may be|is) for sale|buy this domain|make an offer|domaine (?:est )?(?:a|à) vendre|nom de domaine est en vente|sedoparking|hugedomains|afternic|dan\.com|saw\.com|domain parking|parked free|ce domaine a été réservé|site en cours de cr[ée]ation chez|page par d[ée]faut", sans_accent(tout) + " " + tout.lower())
    if parking:
        return dict(base, statut="non_officiel", libelle="Aucun site officiel", url=obs.get("url_finale"),
                    raison=f"L'adresse déclarée affiche une page de parking ou de vente de nom de domaine (« {parking.group(0)} ») le {obs['date'][:10]} : ce n'est pas le site de l'entreprise.")
    siren = chiffres(fiche.get("siret"))[:9]
    tout_chiffres = chiffres(tout)
    preuves = []
    if tel_fiche and tel_fiche in tels_site:
        preuves.append("même téléphone que la fiche")
    if siren and len(siren) == 9 and siren in tout_chiffres:
        preuves.append("numéro SIREN de l'entreprise")
    nom_ok = bool(nom_mots) and all(w in tout_a for w in nom_mots[:3])
    # la ville seule ne suffit pas (« nice » est aussi un mot anglais) : code postal ou repère local exigé
    lieu_ok = (bool(cp) and cp in tout) or (bool(ville) and re.search(r"\b" + re.escape(ville) + r"\b", tout_a)
                                             and re.search(r"\b06\d{3}\b|alpes.maritimes|cote d.azur|" + RUE, tout_a))
    metier_ok = bool(rx_vocab.search(tout))
    if nom_ok and lieu_ok and (metier_ok or preuves):
        preuves.append("nom, ville et métier de l'entreprise")
    if not preuves:
        manque = "nom" if not nom_ok else ("ville ou code postal" if not lieu_ok else "métier du secteur " + str(fiche.get("secteur")))
        return dict(base, statut="non_confirme", libelle="Site non confirmé", url=obs.get("url_finale"),
                    raison=f"Le site {host(obs.get('url_finale'))} répond, mais ne montre ni le téléphone, ni le SIREN, ni à la fois le nom, la ville et le métier de l'entreprise (élément manquant : {manque}). Rien ne prouve que c'est son site officiel : il n'est pas noté pour ne pas attribuer la note d'un autre site.")

    base["appartenance"] = "Site confirmé comme celui de l'entreprise : " + ", ".join(preuves) + "."
    # =============================== SEO : technique et indexation (20)
    a = obs["accueil_http"]
    nred = len(a.get("redirections") or [])
    g.add("T1", "seo", "tech", 3, "L'accueil répond correctement (HTTP 200, peu de redirections)",
          1 if nred <= 2 else 0.5, f"HTTP {a.get('status')}, {nred} redirection(s), réponse en {a.get('temps_s')} s.",
          "moyen", "Une chaîne de redirections ralentit l'exploration et dilue les signaux.", "Chaîne de redirections trop longue sur l'accueil")
    https_ok = obs["url_finale"].startswith("https://")
    g.add("T2", "seo", "tech", 3, "Site servi en HTTPS avec un certificat valide", 1 if https_ok else 0,
          "Accueil servi en HTTPS, certificat accepté." if https_ok else "L'accueil n'est pas servi en HTTPS.",
          "élevé", "Google privilégie HTTPS et les navigateurs affichent « Non sécurisé », ce qui fait fuir les visiteurs.", "Site non sécurisé (pas de HTTPS)")
    noidx = [p for p in ok if ("noindex" in p["meta_robots"] or "noindex" in p["x_robots"])
             and not (p["role"] == "mentions" or re.search(r"mention|legal|confidential|privacy|cgv|cgu|cookie", p["url"], re.I))]
    g.add("T3", "seo", "tech", 4, "Pages importantes indexables (pas de « noindex »)", 0 if any(p["role"] == "accueil" for p in noidx) else (1 - len(noidx) / len(ok)),
          ("Directive noindex trouvée sur : " + ", ".join(p["url"] for p in noidx)) if noidx else f"Aucune directive noindex sur les pages importantes ({len(ok)} pages explorées ; un noindex sur les mentions légales ou la confidentialité est normal).",
          "élevé", "Une page en noindex est exclue des résultats de Google et des moteurs IA qui s'appuient sur leur index.", "Pages exclues de l'indexation (noindex)")
    if rob.get("autorise"):
        bloque = [b for b in ("Googlebot", "Bingbot") if not rob["autorise"].get(b)]
        g.add("T4", "seo", "tech", 3, "robots.txt n'empêche pas Google et Bing d'explorer le site", 0 if bloque else 1,
              ("robots.txt bloque : " + ", ".join(bloque)) if bloque else "robots.txt présent, il autorise Googlebot et Bingbot.",
              "élevé", "Un site bloqué dans robots.txt n'est presque pas exploré : ses pages ne peuvent pas bien se positionner.", "robots.txt bloque les moteurs de recherche")
    elif rob.get("status") and rob["status"] >= 500:
        g.add("T4", "seo", "tech", 3, "robots.txt n'empêche pas Google et Bing d'explorer le site", 0, f"robots.txt répond par une erreur {rob['status']}.",
              "élevé", "Google suspend l'exploration d'un site dont le robots.txt renvoie une erreur serveur.", "robots.txt en erreur serveur")
    else:
        g.add("T4", "seo", "tech", 3, "robots.txt n'empêche pas Google et Bing d'explorer le site", 1,
              f"Pas de robots.txt (réponse {rob.get('status')}) : tout est autorisé par défaut.")
    g.add("T5", "seo", "tech", 2, "Plan de site XML disponible", 1 if sm.get("trouve") else 0,
          f"Sitemap trouvé ({sm.get('url')}, {sm.get('nb_urls')} adresses)." if sm.get("trouve") else "Aucun sitemap XML déclaré ni aux emplacements standards.",
          "faible", "Le sitemap aide Google et Bing à découvrir toutes les pages ; son absence pèse surtout sur les sites de plusieurs pages.", "Pas de plan de site XML (sitemap)")
    c0 = acc.get("canonical")
    if c0 is None:
        g.add("T6", "seo", "tech", 2, "Balise canonical cohérente", 0.5, "Pas de balise canonical sur l'accueil (Google choisit seul l'URL de référence).",
              "faible", "Sans canonical, les variantes d'une même page (avec ou sans www, paramètres) peuvent être traitées comme des doublons.", "Pas de balise canonical")
    else:
        bon = host(c0) == host(obs["url_finale"]) or not urlparse(c0).netloc
        g.add("T6", "seo", "tech", 2, "Balise canonical cohérente", 1 if bon else 0, f"Canonical de l'accueil : {c0}.",
              "moyen", "Une canonical vers un autre domaine demande à Google d'indexer une autre adresse que celle du site.", "Balise canonical pointant hors du site")
    lt = obs.get("liens_testes") or []
    if lt:
        casses = [x for x in lt if casse(x)]
        g.add("T7", "seo", "tech", 2, "Liens internes valides", 1 - min(1, len(casses) / max(1, len(lt)) * 3),
              f"{len(lt)} liens internes testés depuis l'accueil, {len(casses)} en erreur" + (" : " + ", ".join(f"{x['url']} ({x.get('status') or x.get('erreur')})" for x in casses[:4]) if casses else "."),
              "moyen", "Les liens cassés gaspillent l'exploration et donnent une impression de site abandonné.", "Liens internes cassés")
    else:
        g.add("T7", "seo", "tech", 2, "Liens internes valides", None, "Aucun lien interne à tester depuis l'accueil.")
    urls = [p["url"] for p in ok[1:]]
    if urls:
        moches = [u for u in urls if re.search(r"[?&](p|page_id|id)=|index\.php|[A-Z]|_", urlparse(u).path + ("?" + urlparse(u).query if urlparse(u).query else "")) or len(u) > 115]
        g.add("T8", "seo", "tech", 1, "Adresses de pages lisibles", 1 - len(moches) / len(urls),
              f"{len(urls) - len(moches)} adresse(s) lisible(s) sur {len(urls)}" + (" ; à revoir : " + ", ".join(moches[:3]) if moches else "."),
              "faible", "Des adresses claires (ex. /plomberie-nice) aident les moteurs et rassurent l'internaute.", "Adresses de pages peu lisibles")
    else:
        g.add("T8", "seo", "tech", 1, "Adresses de pages lisibles", None, "Site d'une seule page : pas d'autres adresses à juger.")

    # =============================== SEO : on-page (20)
    t = acc["title"]
    g.add("O1", "seo", "onpage", 2, "Balise title présente sur l'accueil", 1 if t else 0, f"Title : « {t} »" if t else "Aucune balise title.",
          "élevé", "Le title est le titre cliquable dans Google : sans lui, Google en invente un et le clic est moins probable.", "Balise title absente")
    if t:
        generique = re.fullmatch(r"\s*(accueil|home|bienvenue|welcome|page d'accueil|untitled|sans titre)?\s*[-|–]?\s*", sans_accent(t).replace(sans_accent(fiche.get("nom")), ""))
        utile = bool(rx_vocab.search(t)) or any(v in sans_accent(t) for v in COMMUNES_06)
        long_ok = 15 <= len(t) <= 70
        sc = (0.5 if utile else 0) + (0.25 if long_ok else 0) + (0.25 if not generique else 0)
        g.add("O2", "seo", "onpage", 3, "Title descriptif (activité ou ville, longueur adaptée)", sc,
              f"{len(t)} caractères ; activité ou ville {'présente' if utile else 'absente'}{' ; title générique' if generique else ''}.",
              "moyen", "Un title qui dit le métier et la ville (ex. « Plombier à Nice ») correspond aux recherches réelles des clients.", "Title peu descriptif (métier ou ville absents, ou longueur inadaptée)")
    else:
        g.add("O2", "seo", "onpage", 3, "Title descriptif (activité ou ville, longueur adaptée)", 0, "Aucune balise title.", "élevé", "Voir title absent.", None)
    titres = [p["title"] for p in ok if p["title"]]
    if len(ok) > 1:
        dup = len(titres) - len(set(titres)) + (len(ok) - len(titres))
        g.add("O3", "seo", "onpage", 2, "Titles différents d'une page à l'autre", 1 - dup / len(ok),
              f"{len(set(titres))} titles distincts pour {len(ok)} pages explorées.", "moyen",
              "Des titles identiques empêchent Google de distinguer les pages et de les proposer pour des recherches différentes.", "Titles identiques ou manquants sur plusieurs pages")
    else:
        g.add("O3", "seo", "onpage", 2, "Titles différents d'une page à l'autre", None, "Une seule page explorée.")
    desc = acc["description"]
    autres_desc = [p["description"] for p in ok[1:]]
    sc = 0
    if desc:
        sc += 0.6 if 50 <= len(desc) <= 170 else 0.4
    if autres_desc:
        sc += 0.4 * (sum(1 for x in autres_desc if x) / len(autres_desc))
    elif desc:
        sc += 0.4
    g.add("O4", "seo", "onpage", 3, "Meta description présente et de bonne longueur", sc,
          (f"Description de l'accueil : {len(desc)} caractères." if desc else "Pas de meta description sur l'accueil.")
          + (f" {sum(1 for x in autres_desc if x)}/{len(autres_desc)} autres pages en ont une." if autres_desc else ""),
          "moyen", "La meta description sert souvent d'extrait sous le lien dans Google : elle influence le clic, pas le classement.", "Meta description manquante ou mal dimensionnée")
    h1 = [x for n, x in acc["h"] if n == 1 and x.strip()]
    if not h1:
        g.add("O5", "seo", "onpage", 3, "Un titre H1 clair sur l'accueil", 0, "Aucun H1 sur l'accueil.", "moyen",
              "Le H1 annonce le sujet de la page aux moteurs et aux visiteurs ; sans lui, la page est moins claire.", "Pas de titre H1 sur l'accueil")
    else:
        pert = bool(rx_vocab.search(" ".join(h1))) or any(w in sans_accent(" ".join(h1)) for w in nom_mots) or any(v in sans_accent(" ".join(h1)) for v in COMMUNES_06)
        sc = (0.6 if pert else 0.3) + (0.4 if len(h1) == 1 else 0.2)
        g.add("O5", "seo", "onpage", 3, "Un titre H1 clair sur l'accueil", sc,
              f"{len(h1)} H1 : « {' | '.join(x[:60] for x in h1[:3])} »" + ("" if pert else " (ne nomme ni l'activité, ni l'entreprise, ni la ville)."),
              "moyen", "Plusieurs H1 ne sont pas pénalisés en soi, mais un H1 unique qui nomme le métier clarifie le sujet de la page.",
              "H1 multiples ou peu pertinents" if pert else "H1 peu pertinent (ne nomme pas l'activité)")
    niveaux = [n for n, x in acc["h"] if x.strip()]
    h2 = niveaux.count(2)
    saut = any(b - a_ > 1 for a_, b in zip(niveaux, niveaux[1:]) if b > a_)
    g.add("O6", "seo", "onpage", 2, "Hiérarchie de titres (H2, H3) structurée", (0.6 if h2 >= 2 else (0.3 if h2 == 1 else 0)) + (0.4 if not saut else 0.1),
          f"{h2} H2, {niveaux.count(3)} H3 sur l'accueil{' ; niveaux sautés (ex. H1 puis H4)' if saut else ''}.",
          "faible", "Des intertitres hiérarchisés découpent le contenu en sujets clairs pour les moteurs et les lecteurs.", "Structure de titres H2/H3 faible ou désordonnée")
    nimg = sum(p["nb_img"] for p in ok)
    if nimg:
        r = sum(p["alt_ok"] for p in ok) / nimg
        g.add("O7", "seo", "onpage", 2, "Images décrites par un attribut alt", 1 if r >= 0.8 else (0.5 if r >= 0.5 else 0),
              f"{sum(p['alt_ok'] for p in ok)}/{nimg} images avec un texte alternatif ({round(r * 100)} %).",
              "faible" if r >= 0.5 else "moyen", "Le texte alternatif permet à Google Images et aux lecteurs d'écran de comprendre les photos.", "Images sans texte alternatif (alt)")
    else:
        g.add("O7", "seo", "onpage", 2, "Images décrites par un attribut alt", None, "Aucune image de contenu détectée.")
    nint = obs.get("nb_liens_internes_accueil") or 0
    lt_score = (lh.get("audits") or {}).get("link-text", {}).get("score") if lh_ok else None
    sc = (1 if nint >= 3 else (0.5 if nint >= 1 else 0.25)) * (0.75 if lt_score == 0 else 1)
    g.add("O8", "seo", "onpage", 2, "Maillage interne depuis l'accueil", sc,
          f"{nint} page(s) interne(s) liée(s) depuis l'accueil" + (" ; textes de liens génériques (« en savoir plus »…) relevés par Lighthouse." if lt_score == 0 else "."),
          "moyen", "Les liens internes font circuler l'exploration et indiquent les pages importantes ; un site d'une page n'offre qu'une porte d'entrée.", "Maillage interne faible")
    g.add("O9", "seo", "onpage", 1, "Langue de la page déclarée", 1 if acc["lang"] else 0, f"lang=« {acc['lang']} »" if acc["lang"] else "Attribut lang absent.",
          "faible", "La langue déclarée aide les moteurs à proposer la page aux bons internautes.", "Langue de la page non déclarée")

    # =============================== SEO : contenu (20)
    nm = acc["nb_mots"]
    g.add("C1", "seo", "contenu", 4, "Volume de texte de l'accueil", 1 if nm >= 300 else (0.5 if nm >= 150 else 0),
          f"{nm} mots visibles sur l'accueil (seuils internes : 150 et 300 mots).", "élevé" if nm < 150 else "moyen",
          "Avec très peu de texte, les moteurs ont peu d'éléments pour associer la page aux recherches des clients.", "Contenu trop pauvre sur l'accueil")
    debut = " ".join([acc["title"], " ".join(x for _, x in acc["h"][:3]), " ".join(acc["texte"].split()[:150])])
    act = bool(rx_vocab.search(debut))
    g.add("C2", "seo", "contenu", 4, "Activité clairement nommée en haut de page", 1 if act else (0.4 if rx_vocab.search(acc["texte"]) else 0),
          "Le métier est nommé dans le title, les premiers titres ou les 150 premiers mots." if act else "Le métier n'apparaît pas clairement en haut de l'accueil.",
          "élevé", "Si la page ne dit pas clairement ce que fait l'entreprise, elle ne peut pas sortir sur les recherches de ce métier.", "Activité peu explicite en haut de page")
    trouves, manquants = [], []
    roles = {p["role"] for p in ok}
    for lib, rx in sect["attendus"]:
        if lib == "horaires":
            hit = bool(re.search(r"(lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche|lun\.|7j/7|7 jours)", tout_a) and re.search(r"\d{1,2}\s*(h|:)\s*\d{0,2}", tout_a))
        elif lib == "zone d'intervention":
            hit = sum(1 for v in COMMUNES_06 if v in tout_a) >= 2 or bool(re.search(r"zone d.intervention|intervenons|alentours|secteur", tout_a))
        else:
            hit = bool(re.search(rx, tout_a, re.I)) or any(r in roles for r in ("services", "carte", "tarifs", "produits", "reservation", "realisations") if re.search(rx, r))
        (trouves if hit else manquants).append(lib)
    g.add("C3", "seo", "contenu", 5, f"Contenus attendus pour le secteur ({fiche.get('secteur')})", len(trouves) / len(sect["attendus"]),
          f"Présents : {', '.join(trouves) or 'aucun'}." + (f" Absents : {', '.join(manquants)}." if manquants else ""),
          "élevé" if len(trouves) == 0 else "moyen",
          "Ces contenus correspondent aux recherches typiques des clients de ce secteur ; sans eux, le site ne répond pas à leurs questions.",
          "Contenus clés du secteur absents : " + ", ".join(manquants) if manquants else None)
    nb_pages = max(sm.get("nb_urls") or 0, len(ok), nint + 1)
    g.add("C4", "seo", "contenu", 3, "Profondeur du site (pages dédiées)", 1 if nb_pages >= 5 else (0.5 if nb_pages >= 2 else 0.25),
          f"Environ {nb_pages} page(s) repérée(s) (sitemap et liens)." + (" Site d'une seule page." if nb_pages <= 1 else ""),
          "moyen", "Une page par service ou thème permet de se positionner sur plusieurs recherches ; un site d'une page n'en vise qu'une poignée.", "Absence de pages dédiées aux services")
    def shingles(t):
        w = sans_accent(t).split()
        return {" ".join(w[i:i + 4]) for i in range(max(0, len(w) - 3))}
    sh = [shingles(p["texte"]) for p in ok if p["nb_mots"] > 50]
    if len(sh) > 2:  # retirer le gabarit commun (menu, pied de page) présent sur la majorité des pages
        from collections import Counter
        cnt = Counter(x for s_ in sh for x in s_)
        commun = {x for x, n in cnt.items() if n >= max(2, 0.6 * len(sh))}
        sh = [s_ - commun for s_ in sh]
    textes = [s_ for s_ in sh if len(s_) >= 30]
    dups = 0
    for i in range(len(textes)):
        for j in range(i + 1, len(textes)):
            if len(textes[i] & textes[j]) / max(1, len(textes[i] | textes[j])) > 0.8:
                dups += 1
    g.add("C5", "seo", "contenu", 2, "Pas de pages au contenu dupliqué", 1 if dups == 0 else 0.3, f"{dups} paire(s) de pages quasi identiques parmi les pages explorées." if len(textes) > 1 else "Pas assez de pages pour comparer.",
          "moyen", "Des pages presque identiques se concurrencent entre elles et diluent la pertinence.", "Pages au contenu quasi identique") if len(textes) > 1 else \
        g.add("C5", "seo", "contenu", 2, "Pas de pages au contenu dupliqué", None, "Pas assez de pages pour comparer.")
    ph = re.search(r"lorem ipsum|just another wordpress|hello world|bonjour tout le monde|site en construction|under construction|coming soon|page d.exemple|sample page|en cours de construction", tout_a)
    g.add("C6", "seo", "contenu", 2, "Pas de contenu provisoire ou de remplissage", 0 if ph else 1,
          f"Texte de remplissage trouvé : « {ph.group(0)} »." if ph else "Aucun texte de remplissage ou d'attente détecté.",
          "élevé", "Un texte provisoire signale un site inachevé, peu fiable pour les moteurs comme pour les clients.", "Contenu provisoire ou de remplissage en ligne")

    # =============================== SEO : local (20)
    adr = fiche.get("adresse") or ""
    adr_mots = [w for w in mots(sans_accent(adr)) if len(w) > 3 and w not in {"rue", "avenue", "boulevard", "chemin", "route", "place", "allee", "impasse", "quai", "bis"}]
    adr_vue = bool(adr_mots) and all(w in tout_a for w in adr_mots[:2])
    cp_vu = bool(cp) and cp in tout
    tel_vu = bool(tels_site)
    nom_vu = bool(nom_mots) and all(w in tout_a for w in nom_mots[:3])
    adr_site = adr_vue or cp_vu or bool(re.search(r"\b0[0-9]\d{3}\b\s+[a-z]", tout_a) and (ville in tout_a)) or bool(re.search(RUE, tout_a))
    nap = [("nom", nom_vu), ("adresse", adr_site), ("téléphone", tel_vu)]
    g.add("L1", "seo", "local", 5, "Nom, adresse et téléphone visibles sur le site", sum(1 for _, v in nap if v) / 3,
          "Présents : " + (", ".join(k for k, v in nap if v) or "aucun") + ". " + ("Absents : " + ", ".join(k for k, v in nap if not v) + "." if not all(v for _, v in nap) else ""),
          "élevé", "Le nom, l'adresse et le téléphone sont la base du référencement local et de la confiance des clients.", "Coordonnées incomplètes (nom, adresse ou téléphone)")
    comp = []
    if tel_fiche:
        comp.append(("téléphone", tel_fiche in tels_site))
    if fiche.get("commune"):
        comp.append(("ville", ville in tout_a))
    if cp:
        comp.append(("code postal", cp_vu))
    if comp:
        g.add("L2", "seo", "local", 4, "Coordonnées cohérentes avec les sources publiques", sum(1 for _, v in comp if v) / len(comp),
              "Comparaison avec la fiche (OSM, Overture, Sirene) : " + ", ".join(f"{k} {'identique' if v else 'différent ou absent du site'}" for k, v in comp) + ".",
              "moyen", "Des coordonnées qui diffèrent d'une source à l'autre brouillent Google et les IA sur l'identité de l'entreprise.", "Coordonnées incohérentes avec les annuaires publics")
    else:
        g.add("L2", "seo", "local", 4, "Coordonnées cohérentes avec les sources publiques", None, "La fiche ne contient pas de coordonnées à comparer.")
    loc_titre = ville and (ville in sans_accent(acc["title"]) or ville in sans_accent(" ".join(h1)))
    loc_autre = any(v in sans_accent(acc["title"] + " " + " ".join(h1)) for v in COMMUNES_06)
    g.add("L3", "seo", "local", 3, "Ville ou zone ciblée dans le title ou le H1", 1 if (loc_titre or loc_autre) else (0.4 if ville in acc_a else 0),
          "La ville ou la zone apparaît dans le title ou le H1." if (loc_titre or loc_autre) else ("La ville est citée dans le texte mais pas dans le title ni le H1." if ville in acc_a else "La ville n'apparaît pas sur l'accueil."),
          "moyen", "Les clients cherchent « métier + ville » ; placer la ville dans le title et le H1 est le signal local le plus direct de la page.", "Ville absente du title et du H1")
    horaires = bool(re.search(r"(lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche|lun\.|7j/7|7 jours)", tout_a) and re.search(r"\d{1,2}\s*(h|:)\s*\d{0,2}", tout_a)) \
        or any("openingHours" in json.dumps(b) for b in tous_jsonld)
    if sect["horaires_requis"]:
        g.add("L4", "seo", "local", 3, "Horaires d'ouverture affichés", 1 if horaires else 0, "Horaires trouvés sur le site." if horaires else "Aucun horaire d'ouverture repéré.",
              "moyen", "Les horaires sont l'une des premières informations cherchées pour un commerce ; absents, le client appelle un concurrent.", "Horaires d'ouverture absents")
    else:
        zone = sum(1 for v in COMMUNES_06 if v in tout_a) >= 2 or bool(re.search(r"zone d.intervention|intervenons|alentours", tout_a))
        g.add("L4", "seo", "local", 3, "Zone d'intervention indiquée (artisan)", 1 if zone else 0,
              "Zone d'intervention ou plusieurs communes citées." if zone else "Aucune zone d'intervention indiquée.",
              "moyen", "Un artisan qui se déplace doit dire où il intervient pour sortir sur « métier + commune » autour de chez lui.", "Zone d'intervention non précisée")
    g.add("L5", "seo", "local", 2, "Numéro cliquable pour appeler (mobile)", 1 if any(p["tels"] for p in ok) else 0,
          "Lien tel: présent." if any(p["tels"] for p in ok) else "Aucun lien d'appel direct (tel:).",
          "faible", "Sur mobile, un numéro cliquable transforme la recherche locale en appel immédiat.", "Pas de bouton d'appel sur mobile")
    carte = any(re.search(r"google\.[a-z.]+/maps|maps\.google|goo\.gl/maps|maps\.app\.goo\.gl|g\.page|openstreetmap|waze\.com|maps\.apple", " ".join(p["iframes"] + p["hrefs"]), re.I) for p in ok)
    g.add("L6", "seo", "local", 2, "Carte, itinéraire ou lien vers la fiche Google", 1 if carte else 0,
          "Carte intégrée ou lien d'itinéraire présent." if carte else "Ni carte, ni lien vers Google Maps ou un itinéraire.",
          "faible", "Relier le site à la fiche Google et à l'itinéraire aide le client et renforce le lien entre le site et la fiche locale.", "Pas de carte ni de lien vers la fiche Google")
    loc_ld = [b for b in tous_jsonld if set(types_de(b)) & TYPES_LOCAUX]
    g.add("L7", "seo", "local", 1, "Données structurées d'établissement local avec adresse", 1 if any(b.get("address") for b in loc_ld) else 0,
          "Balisage LocalBusiness avec adresse." if any(b.get("address") for b in loc_ld) else "Pas de balisage LocalBusiness avec adresse.",
          "faible", "Google recommande ce balisage pour décrire l'établissement (adresse, horaires) ; c'est un complément, pas un levier majeur.", None)

    # =============================== SEO : performances et mobile (10)
    if lh_ok:
        perf = lh["categories"]["performance"]
        g.add("P1", "seo", "perf", 4, "Performance mobile (Lighthouse)", min(1, perf / 90),
              f"Score performance Lighthouse mobile : {perf}/100 (mesure de laboratoire, un passage).",
              "élevé" if perf < 30 else "moyen", "Un site lent sur mobile fait partir les visiteurs ; Google tient compte de l'expérience de page, après la pertinence.", "Site lent sur mobile")
        lcp = lh.get("lcp_s")
        g.add("P2", "seo", "perf", 2, "Affichage du contenu principal (LCP) en moins de 2,5 s", 1 if lcp and lcp <= 2.5 else (0.5 if lcp and lcp <= 4 else 0),
              f"LCP mesuré : {lcp} s (cible web.dev : 2,5 s ; mauvais au-delà de 4 s).",
              "moyen", "Le LCP est l'un des trois Core Web Vitals utilisés par Google pour évaluer l'expérience de page.", "Contenu principal long à s'afficher (LCP)")
        cls = lh.get("cls")
        g.add("P3", "seo", "perf", 1, "Stabilité visuelle (CLS) inférieure à 0,1", 1 if cls is not None and cls <= 0.1 else (0.5 if cls is not None and cls <= 0.25 else 0),
              f"CLS mesuré : {cls} (cible 0,1).", "faible", "Une page qui bouge pendant le chargement provoque des clics ratés (Core Web Vital CLS).", "Page instable au chargement (CLS)")
        poids = lh.get("poids_ko")
        g.add("P5", "seo", "perf", 1, "Poids de la page raisonnable", 1 if poids and poids <= 3000 else (0.5 if poids and poids <= 5000 else 0),
              f"Poids total de l'accueil : {poids} Kio" + (f" ; environ {lh.get('gain_images_ko')} Kio gagnables sur les images." if lh.get("gain_images_ko") else "."),
              "moyen", "Une page lourde se charge lentement sur les réseaux mobiles.", "Page trop lourde (images à optimiser)" if (lh.get("gain_images_ko") or 0) > 200 else "Page trop lourde")
    else:
        for cid, pts, tit in [("P1", 4, "Performance mobile (Lighthouse)"), ("P2", 2, "Affichage du contenu principal (LCP) en moins de 2,5 s"),
                              ("P3", 1, "Stabilité visuelle (CLS) inférieure à 0,1"), ("P5", 1, "Poids de la page raisonnable")]:
            g.add(cid, "seo", "perf", pts, tit, None, f"Lighthouse n'a pas pu mesurer la page ({lh.get('erreur') or 'erreur'}).")
    mob = acc["viewport"]
    fs = (lh.get("audits") or {}).get("font-size", {}).get("score") if lh_ok else None
    g.add("P4", "seo", "perf", 2, "Page adaptée au mobile", (1 if mob else 0) * (0.75 if fs == 0 else 1),
          ("Balise viewport présente" if mob else "Pas de balise viewport : la page n'est pas adaptée aux écrans mobiles") + (" ; texte trop petit sur mobile (Lighthouse)." if fs == 0 else "."),
          "élevé", "Google indexe la version mobile des sites ; une page non adaptée au mobile est pénalisée et difficile à lire.", "Site mal adapté au mobile")

    # =============================== SEO : autorité et crédibilité (10)
    cc = obs.get("common_crawl")
    if cc is None:
        g.add("A1", "seo", "autorite", 4, "Liens entrants (graphe public Common Crawl)", None, "Graphe de liens non disponible lors de cet audit.")
    else:
        rang = cc.get("rang_centralite")
        sc = 0 if not cc.get("present") else (1 if rang <= 10_000_000 else 0.75 if rang <= 30_000_000 else 0.5 if rang <= 60_000_000 else 0.25)
        g.add("A1", "seo", "autorite", 4, "Liens entrants (graphe public Common Crawl)", sc,
              (f"Domaine classé au rang {rang:,} (centralité harmonique) dans le graphe de liens Common Crawl de septembre à novembre 2026.".replace(",", " ") if cc.get("present")
               else "Domaine absent du graphe de liens Common Crawl de septembre à novembre 2026 : aucun lien entrant repéré dans cet échantillon du web."),
              "moyen", "Les liens venant d'autres sites (annuaires locaux, partenaires, presse) sont un signal d'autorité important pour Google.", "Très peu de liens entrants depuis d'autres sites")
    ment = any(p["role"] == "mentions" for p in ok) or any(re.search(r"mentions.l.gales", sans_accent(" ".join(p["hrefs"]) + " " + p["texte"])) for p in ok)
    siret_vu = bool(re.search(r"(siret|siren|rcs|r\.c\.s)[^0-9]{0,25}\d{3}\s?\d{3}\s?\d{3}", tout_a))
    g.add("A2", "seo", "autorite", 2, "Mentions légales identifiant l'entreprise", (0.5 if ment else 0) + (0.5 if siret_vu else 0),
          f"Mentions légales {'trouvées' if ment else 'introuvables'} ; numéro SIREN/SIRET ou RCS {'affiché' if siret_vu else 'non affiché'}.",
          "moyen", "Les mentions légales sont obligatoires (loi LCEN) et rassurent sur l'existence réelle de l'entreprise.", "Mentions légales absentes ou incomplètes (pas de SIRET)")
    srcs = [s.strip() for s in (fiche.get("sources") or "").split(",") if s.strip()]
    verif = fiche.get("sources_verifiees") or ["OpenStreetMap", "Overture", "Sirene"]
    g.add("A3", "seo", "autorite", 2, "Entreprise présente dans les bases publiques", len([x for x in srcs if x in verif]) / len(verif),
          f"Présente dans : {', '.join(srcs) or 'aucune'} (sur {', '.join(verif)}).",
          "faible", "Être référencé de façon cohérente dans les bases publiques renforce la notoriété locale de l'entreprise.",
          "Absente de " + ", ".join(x for x in verif if x not in srcs))
    sociaux = sorted({re.search(r"(facebook|instagram|linkedin|tiktok|youtube|pinterest|twitter|x\.com|tripadvisor|planity|thefork|treatwell|houzz)", h, re.I).group(1).lower()
                      for p in ok for h in p["hrefs"] if re.search(r"(facebook|instagram|linkedin|tiktok|youtube|pinterest|twitter|x\.com|tripadvisor|planity|thefork|treatwell|houzz)\.", h, re.I)
                      and not re.search(r"sharer|share\?|intent/tweet", h, re.I)})
    g.add("A4", "seo", "autorite", 2, "Liens vers les profils externes de l'entreprise", 1 if len(sociaux) >= 2 else (0.5 if sociaux else 0),
          f"Profils liés : {', '.join(sociaux) or 'aucun'}.", "faible",
          "Relier le site aux profils sociaux et plateformes confirme que toutes ces pages parlent de la même entreprise.", "Pas de liens vers les réseaux sociaux ou plateformes")

    # =============================== GEO : accessibilité (15)
    if rob.get("autorise"):
        ia = ["Googlebot", "Bingbot", "OAI-SearchBot", "PerplexityBot", "Claude-SearchBot"]
        bloq = [b for b in ia if not rob["autorise"].get(b)]
        g.add("G1", "geo", "acces", 5, "Robots de recherche (Google, Bing, ChatGPT, Perplexity, Claude) autorisés", 1 - len(bloq) / len(ia),
              ("Bloqués dans robots.txt : " + ", ".join(bloq)) if bloq else "robots.txt autorise les cinq robots de recherche testés.",
              "élevé", "Un robot de recherche bloqué ne peut pas lire le site : l'IA correspondante ne peut ni le comprendre ni le citer.", "Robots de recherche IA bloqués dans robots.txt")
    else:
        g.add("G1", "geo", "acces", 5, "Robots de recherche (Google, Bing, ChatGPT, Perplexity, Claude) autorisés",
              0 if (rob.get("status") or 0) >= 500 else 1, "Pas de robots.txt : tous les robots sont autorisés." if (rob.get("status") or 0) < 500 else "robots.txt en erreur serveur.",
              "élevé", "Un robots.txt en erreur peut bloquer les robots.", "robots.txt en erreur")
    rb, rr = acc["nb_mots_brut"], acc["nb_mots"]
    ratio = rb / rr if rr else 0
    g.add("G2", "geo", "acces", 5, "Contenu lisible sans exécuter JavaScript", 1 if ratio >= 0.7 else (0.5 if ratio >= 0.4 else 0),
          f"{rb} mots dans le HTML brut contre {rr} après rendu JavaScript ({round(min(ratio, 1) * 100)} %).",
          "élevé" if ratio < 0.4 else "moyen", "Selon une étude Vercel et MERJ (2024), les robots de ChatGPT et de Claude n'exécutent pas JavaScript : un contenu injecté en JavaScript leur reste invisible.",
          "Contenu invisible sans JavaScript pour les robots IA")
    restr = [x for x in ("nosnippet", "noarchive", "nocache", "max-snippet:0") if any(x in (p["meta_robots"] + " " + p["x_robots"]) for p in ok)]
    g.add("G3", "geo", "acces", 2, "Aucune directive qui limite la reprise du contenu", 0 if restr else 1,
          ("Directives trouvées : " + ", ".join(restr)) if restr else "Aucune directive nosnippet, noarchive ou nocache.",
          "moyen", "Bing indique que noarchive et nocache limitent l'usage du contenu dans Copilot ; nosnippet empêche Google de citer un extrait.", "Directives qui limitent la citation du contenu")
    srt = (lh.get("audits") or {}).get("server-response-time", {}) if lh_ok else {}
    if srt.get("score") is not None:
        g.add("G4", "geo", "acces", 3, "Serveur rapide à répondre", 1 if srt["score"] >= 0.9 else 0.5 if srt["score"] >= 0.5 else 0,
              f"Temps de réponse du serveur (Lighthouse) : {srt.get('valeur')}.", "moyen",
              "Un serveur lent ralentit tous les robots ; les systèmes qui lisent la page à la volée peuvent abandonner.", "Serveur lent à répondre")
    else:
        g.add("G4", "geo", "acces", 3, "Serveur rapide à répondre", None, "Temps de réponse serveur non mesuré.")

    # =============================== GEO : identité (20)
    nom_haut = bool(nom_mots) and all(w in sans_accent(acc["title"] + " " + " ".join(x for _, x in acc["h"]) + " " + " ".join(acc["texte"].split()[:200])) for w in nom_mots[:3])
    g.add("I1", "geo", "identite", 3, "Nom de l'entreprise affiché clairement", 1 if nom_haut else (0.5 if nom_vu else 0),
          "Le nom figure dans le title, les titres ou le haut de page." if nom_haut else ("Le nom n'apparaît que plus bas dans le site." if nom_vu else f"Le nom « {fiche.get('nom')} » n'est pas retrouvé sur le site."),
          "moyen", "Une IA doit pouvoir relier le site au nom de l'entreprise pour la citer quand on la recherche.", "Nom de l'entreprise peu visible")
    g.add("I2", "geo", "identite", 4, "Activité décrite dès le début du contenu", 1 if act else (0.4 if rx_vocab.search(acc["texte"]) else 0),
          "L'activité est décrite en haut de l'accueil." if act else "L'activité n'est pas énoncée clairement en haut de l'accueil.",
          "élevé", "Bing recommande d'énoncer directement les faits essentiels en haut de page ; une IA résume d'abord ce qu'elle lit en premier.", "Activité non énoncée clairement pour les IA")
    mail = any(p["mails"] for p in ok) or bool(re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", tout)) or any(p["formulaire"] for p in ok)
    coord = [("adresse", adr_site), ("téléphone", tel_vu), ("e-mail ou formulaire", mail)]
    g.add("I3", "geo", "identite", 4, "Coordonnées complètes", sum(1 for _, v in coord if v) / 3,
          "Présents : " + (", ".join(k for k, v in coord if v) or "aucun") + ".", "moyen",
          "Des coordonnées complètes et explicites permettent aux IA de donner une réponse exacte sur l'entreprise.", "Coordonnées incomplètes pour les IA")
    apropos = "apropos" in roles or bool(re.search(r"qui sommes.nous|a propos|notre histoire|notre equipe|nous connaitre|presentation|depuis (19|20)\d{2}|fonde|cree en", tout_a))
    g.add("I4", "geo", "identite", 3, "Présentation de l'entreprise (histoire, équipe, savoir-faire)", 1 if apropos else 0,
          "Une présentation de l'entreprise est présente." if apropos else "Aucune présentation de l'entreprise (qui, depuis quand, savoir-faire).",
          "moyen", "L'expérience et l'identité de l'auteur sont des signaux de fiabilité (E-E-A-T) mis en avant par Google, y compris pour ses réponses IA.", "Pas de présentation de l'entreprise")
    g.add("I5", "geo", "identite", 3, "Entité juridique identifiable (mentions légales, SIRET)", (0.5 if ment else 0) + (0.5 if siret_vu else 0),
          f"Mentions légales {'présentes' if ment else 'absentes'}, identifiant {'affiché' if siret_vu else 'non affiché'}.", "faible",
          "Un identifiant officiel permet de rapprocher sans ambiguïté le site de l'entreprise enregistrée.", None)
    zone_ok = any(v in tout_a for v in COMMUNES_06) or bool(ville and ville in tout_a)
    g.add("I6", "geo", "identite", 3, "Zone géographique servie explicite", 1 if zone_ok else 0,
          "La ville ou la zone servie est écrite sur le site." if zone_ok else "Aucune ville ni zone géographique écrite sur le site.",
          "élevé", "Pour une question locale, une IA ne recommande que des entreprises dont elle sait où elles opèrent.", "Zone géographique non indiquée")

    # =============================== GEO : sémantique et réponses (20)
    hs_desc = [x for p in ok for n, x in p["h"] if n in (2, 3) and len(x.split()) >= 2]
    g.add("S1", "geo", "semantique", 4, "Intertitres explicites qui découpent les sujets", 1 if len(hs_desc) >= 4 else (0.5 if len(hs_desc) >= 2 else 0),
          f"{len(hs_desc)} intertitres H2/H3 explicites sur les pages explorées.", "moyen",
          "Des sections titrées permettent aux moteurs et aux IA d'extraire le bon passage pour répondre à une question.", "Contenu peu structuré en sections")
    g.add("S2", "geo", "semantique", 5, "Offre décrite en texte (services, carte, produits)", len(trouves) / len(sect["attendus"]),
          f"Éléments d'offre écrits en texte : {', '.join(trouves) or 'aucun'}.", "élevé" if not trouves else "moyen",
          "Une IA ne peut citer une offre que si elle est écrite en texte, pas seulement dans une image ou un PDF.", "Offre non décrite en texte")
    prix = bool(re.search(r"\d+[.,]?\d*\s?(€|euros?)\b|€\s?\d", tout))
    rep = {"horaires": horaires, "prix": prix, "reservation": bool(re.search(r"r[ée]serv|rendez-vous|rdv|commander|booking", tout_a)),
           "zone": zone_ok, "devis": "devis" in tout_a, "contact": tel_vu or mail}
    lib = {"horaires": "horaires", "prix": "prix ou tarifs", "reservation": "réservation ou rendez-vous", "zone": "zone d'intervention", "devis": "devis", "contact": "contact"}
    pr = sect["pratique"]
    g.add("S3", "geo", "semantique", 5, "Réponses aux questions pratiques des clients", sum(1 for k in pr if rep[k]) / len(pr),
          "Réponses trouvées : " + (", ".join(lib[k] for k in pr if rep[k]) or "aucune") + (". Manquent : " + ", ".join(lib[k] for k in pr if not rep[k]) + "." if not all(rep[k] for k in pr) else "."),
          "moyen", "Les questions posées aux IA sont pratiques (prix, horaires, comment réserver) ; un site qui y répond en clair a plus de chances d'être repris.",
          "Questions pratiques sans réponse : " + ", ".join(lib[k] for k in pr if not rep[k]) if not all(rep[k] for k in pr) else None)
    faq = bool(re.search(r"\bfaq\b|questions frequentes|questions/reponses", tout_a)) or sum(1 for p in ok for n, x in p["h"] if x.strip().endswith("?")) >= 3 \
        or any("FAQPage" in types_de(b) for b in tous_jsonld)
    g.add("S4", "geo", "semantique", 3, "Questions-réponses explicites (FAQ)", 1 if faq else 0,
          "Une section de questions-réponses est présente." if faq else "Aucune section de questions-réponses.",
          "faible", "Pratique émergente non officielle : des questions-réponses claires facilitent la reprise par les moteurs IA autres que Google.", "Pas de questions-réponses (FAQ)")
    lis = sum(p["li"] for p in ok) + sum(p["tables"] for p in ok) * 5
    g.add("S5", "geo", "semantique", 3, "Informations organisées en listes ou tableaux", 1 if lis >= 6 else (0.5 if lis >= 2 else 0),
          f"{sum(p['li'] for p in ok)} éléments de liste et {sum(p['tables'] for p in ok)} tableau(x) dans le contenu.",
          "faible", "Les listes et tableaux (services, tarifs, horaires) sont plus faciles à extraire qu'un long paragraphe.", "Informations peu structurées (ni listes ni tableaux)")

    # =============================== GEO : données structurées (15)
    n_err = sum(p["jsonld_erreurs"] for p in ok)
    micro = [m for p in ok for m in p["microdonnees"] if m]
    g.add("D1", "geo", "donnees", 4, "Données structurées présentes et lisibles", 1 if tous_jsonld and not n_err else (0.5 if tous_jsonld or micro else 0),
          (f"JSON-LD trouvé, types : {', '.join(types) or 'non typé'}" if tous_jsonld else ("Microdonnées seulement." if micro else "Aucune donnée structurée.")) + (f" {n_err} bloc(s) JSON-LD illisible(s)." if n_err else ""),
          "moyen", "Les données structurées décrivent l'entreprise dans un format standard (Schema.org) ; Google les dit utiles mais non obligatoires pour ses réponses IA.", "Aucune donnée structurée Schema.org")
    if loc_ld:
        tsc = 1
    elif any(t in ("Organization", "Corporation", "Person") for t in types):
        tsc = 0.5
    else:
        tsc = 0
    g.add("D2", "geo", "donnees", 4, "Type Schema.org adapté à un établissement local", tsc,
          (f"Type local : {', '.join(sorted({t for b in loc_ld for t in types_de(b)}))}." if loc_ld else ("Seulement un type générique (Organization)." if tsc else "Aucun type LocalBusiness ou équivalent.")),
          "moyen", "Le type LocalBusiness (ou Restaurant, HairSalon, AutoRepair…) indique sans ambiguïté qu'il s'agit d'un établissement physique.", "Pas de balisage d'établissement local (LocalBusiness)")
    cible = loc_ld or [b for b in tous_jsonld if set(types_de(b)) & {"Organization", "Corporation"}]
    props = ["name", "address", "telephone", "openingHoursSpecification|openingHours", "url", "geo", "image"]
    if cible:
        b = max(cible, key=lambda x: len(x))
        have = [p for p in props if any(k in b and b[k] for k in p.split("|"))]
        g.add("D3", "geo", "donnees", 4, "Propriétés clés renseignées (nom, adresse, téléphone, horaires…)", len(have) / len(props),
              f"{len(have)}/{len(props)} propriétés : " + ", ".join(p.split("|")[0] for p in have) + ".", "faible",
              "Plus le balisage est complet (adresse, téléphone, horaires, coordonnées GPS), plus l'information est réutilisable sans erreur.", "Données structurées incomplètes")
        s_tel = chiffres(json.dumps(b.get("telephone", "")))[-9:]
        s_adr = sans_accent(json.dumps(b.get("address", ""), ensure_ascii=False))
        chk = []
        if s_tel and (tel_fiche or tels_site):
            chk.append(s_tel in (tels_site | ({tel_fiche} if tel_fiche else set())))
        if s_adr and len(s_adr) > 4 and ville:
            chk.append(ville in s_adr or (cp and cp in s_adr))
        if chk:
            g.add("D4", "geo", "donnees", 3, "Données structurées cohérentes avec le site et les sources", sum(chk) / len(chk),
                  f"{sum(chk)}/{len(chk)} information(s) du balisage identiques au site ou aux sources.", "moyen",
                  "Un balisage qui contredit la page ou les annuaires sème le doute sur la bonne information.", "Données structurées incohérentes")
        else:
            g.add("D4", "geo", "donnees", 3, "Données structurées cohérentes avec le site et les sources", None, "Pas de téléphone ni d'adresse dans le balisage à comparer.")
    else:
        g.add("D3", "geo", "donnees", 4, "Propriétés clés renseignées (nom, adresse, téléphone, horaires…)", 0, "Aucun balisage d'entreprise à analyser.",
              "faible", "Voir absence de données structurées.", None)
        g.add("D4", "geo", "donnees", 3, "Données structurées cohérentes avec le site et les sources", None, "Pas de balisage à comparer.")

    # =============================== GEO : autorité et présence externe (20)
    g.add("E1", "geo", "externe", 5, f"Présence dans les bases publiques ({', '.join(verif)})", len([x for x in srcs if x in verif]) / len(verif),
          f"Présente dans : {', '.join(srcs) or 'aucune'}.", "moyen",
          "Les moteurs IA croisent plusieurs sources ; une entreprise absente des bases ouvertes est moins souvent reconnue.",
          "Absente de " + ", ".join(x for x in verif if x not in srcs))
    if comp:
        cons = comp + [("nom", nom_vu)]
        g.add("E2", "geo", "externe", 5, "Informations cohérentes entre le site et les sources externes", sum(1 for _, v in cons if v) / len(cons),
              ", ".join(f"{k} {'cohérent' if v else 'incohérent ou absent'}" for k, v in cons) + ".", "élevé",
              "Les IA cherchent un consensus entre sources ; des informations contradictoires réduisent la confiance et les chances d'être recommandé.", "Informations incohérentes entre le site et les annuaires")
    else:
        g.add("E2", "geo", "externe", 5, "Informations cohérentes entre le site et les sources externes", None, "Pas d'informations de référence à comparer.")
    same = any(b.get("sameAs") for b in tous_jsonld)
    g.add("E3", "geo", "externe", 4, "Profils externes reliés (réseaux, plateformes, sameAs)", min(1, (len(sociaux) * 0.4) + (0.2 if same else 0)),
          f"Profils liés : {', '.join(sociaux) or 'aucun'}{' ; propriété sameAs présente' if same else ''}.", "faible",
          "Relier explicitement le site à ses autres présences aide les systèmes à reconnaître une seule et même entité.", "Profils externes non reliés au site")
    if cc is None:
        g.add("E4", "geo", "externe", 6, "Notoriété mesurée par les liens d'autres sites", None, "Graphe de liens non disponible.")
    else:
        rang = cc.get("rang_centralite")
        sc = 0 if not cc.get("present") else (1 if rang <= 10_000_000 else 0.75 if rang <= 30_000_000 else 0.5 if rang <= 60_000_000 else 0.25)
        g.add("E4", "geo", "externe", 6, "Notoriété mesurée par les liens d'autres sites", sc,
              (f"Domaine classé au rang {rang:,} (centralité harmonique) dans le graphe de liens Common Crawl de septembre à novembre 2026 ; plus le rang est petit, plus le site reçoit de liens d'autres sites bien reliés.".replace(",", " ") if cc.get("present")
               else "Domaine absent du graphe de liens Common Crawl de septembre à novembre 2026 : aucun lien entrant repéré dans cet échantillon du web."),
              "moyen", "Les mentions et liens sur d'autres sites (presse locale, annuaires, partenaires) sont ce que les IA utilisent pour juger de la notoriété.", "Très peu citée par d'autres sites")

    # =============================== GEO : actualisation et fiabilité (10)
    annees = [int(y) for y in re.findall(r"(?:©|&copy;|copyright)\s*(?:\d{4}\s*[-–]\s*)?((?:19|20)\d{2})", tout, re.I)]
    signaux = []
    if annees:
        signaux.append(("année de copyright", max(annees)))
    if sm.get("dernier_lastmod"):
        signaux.append(("dernière modification du sitemap", int(sm["dernier_lastmod"][:4])))
    for p in ok:
        for m in p["meta_modif"]:
            if m and re.match(r"\d{4}", m):
                signaux.append(("date de modification de page", int(m[:4])))
    for b in tous_jsonld:
        if isinstance(b.get("dateModified"), str) and re.match(r"\d{4}", b["dateModified"]):
            signaux.append(("dateModified Schema.org", int(b["dateModified"][:4])))
    if signaux:
        recent = max(y for _, y in signaux)
        g.add("F1", "geo", "fraicheur", 6, "Signes de mise à jour récente", 1 if recent >= ANNEE - 1 else (0.5 if recent >= ANNEE - 2 else 0),
              "Signal le plus récent : " + ", ".join(f"{k} {y}" for k, y in sorted(signaux, key=lambda x: -x[1])[:2]) + ".",
              "moyen", "Les moteurs et les IA privilégient une information à jour ; un site figé depuis des années laisse craindre des infos périmées (horaires, prix).", f"Site non mis à jour depuis {recent}")
    else:
        g.add("F1", "geo", "fraicheur", 6, "Signes de mise à jour récente", None, "Aucune date de mise à jour observable (ni copyright, ni sitemap, ni métadonnées).")
    obsol = []
    if any(p["flash"] for p in ok):
        obsol.append("technologie Flash")
    if ph:
        obsol.append("texte provisoire")
    if lt and [x for x in lt if casse(x)]:
        obsol.append("liens cassés")
    if annees and max(annees) < ANNEE - 3:
        obsol.append(f"copyright {max(annees)}")
    g.add("F2", "geo", "fraicheur", 4, "Pas d'éléments périmés ou cassés", 1 - min(1, len(obsol) / 2),
          ("Éléments périmés : " + ", ".join(obsol) + ".") if obsol else "Aucun élément périmé détecté (liens, technologies, dates).",
          "moyen", "Des liens cassés ou des dates anciennes font douter de l'exactitude des informations du site.", "Éléments périmés ou cassés")

    return assembler(base, obs, g, lh if lh_ok else None, pages, ok, types)


def assembler(base, obs, g, lh, pages, ok, types):
    res = {}
    cats_out = []
    for axe in ("seo", "geo"):
        tot_pts = tot_eval = 0
        cat_scores = []
        for cid, nom, pts in CATS[axe]:
            cr = [c for c in g.c if c["axe"] == axe and c["cat"] == cid]
            assert sum(c["pts"] for c in cr) == pts, (axe, cid, sum(c["pts"] for c in cr))
            ev = [c for c in cr if c["score"] is not None]
            ev_pts = sum(c["pts"] for c in ev)
            gagne = sum(c["pts"] * c["score"] for c in ev)
            note = (gagne / ev_pts * pts) if ev_pts else None
            cats_out.append(dict(axe=axe, id=cid, nom=nom, points=pts, note=round(note, 1) if note is not None else None,
                                 couverture=round(ev_pts / pts * 100)))
            if note is not None:
                cat_scores.append((note, pts))
            tot_pts += pts
            tot_eval += ev_pts
        res[axe] = round(sum(n for n, _ in cat_scores) / sum(p for _, p in cat_scores) * 100) if cat_scores else None
        res["couv_" + axe] = round(tot_eval / tot_pts * 100)
    couv = round(0.7 * res["couv_seo"] + 0.3 * res["couv_geo"])
    if couv < 50 or res["seo"] is None or res["geo"] is None:
        return dict(base, statut="impossible", libelle="Audit impossible", url=obs.get("url_finale"),
                    raison=f"Le site ne s'est laissé analyser qu'à {couv} % : trop peu d'éléments pour une note fiable.")
    # Défaut bloquant : un accueil en noindex ou interdit aux robots de Google/Bing ne peut pas apparaître dans
    # leurs résultats ni dans les réponses IA qui s'appuient sur leurs index. La note est alors plafonnée.
    bloquant = [c for c in g.c if c["id"] in ("T3", "T4") and c["score"] == 0]
    plafond = None
    if bloquant:
        plafond = "Défaut bloquant : " + " ; ".join(c["constat"] for c in bloquant) + " Notes plafonnées à 25 (SEO) et 40 (GEO) tant qu'il n'est pas corrigé."
        res["seo"] = min(res["seo"], 25)
        res["geo"] = min(res["geo"], 40)
    glob = round(0.7 * res["seo"] + 0.3 * res["geo"])
    niveau = "élevée" if couv >= 85 else ("moyenne" if couv >= 60 else "faible")
    prob = []
    ordre = {"élevé": 0, "moyen": 1, "faible": 2}
    baisse = {"élevé": "moyen", "moyen": "faible", "faible": "faible"}
    for c in g.c:
        if c["score"] is None or c["score"] >= 1 or not c["probleme"] or not c["prio"]:
            continue
        perte = c["pts"] * (1 - c["score"])
        if perte < 0.5:
            continue
        prio = c["prio"] if c["score"] < 0.5 else baisse[c["prio"]]
        prob.append(dict(axe=c["axe"], critere=c["id"], priorite=prio, titre=c["probleme"], impact=c["impact"], constat=c["constat"],
                         points_perdus=round(perte, 1)))
    # un même constat compté en SEO et en GEO n'est affiché qu'une fois (priorité la plus haute, points cumulés)
    jumeaux = {"E4": "A1", "E1": "A3", "E3": "A4", "I3": "L1", "I2": "C2", "I5": "A2", "S2": "C3", "E2": "L2", "D2": "L7", "G1": "T4"}
    vus = {}
    for p in sorted(prob, key=lambda p: (ordre[p["priorite"]], -p["points_perdus"])):
        k = jumeaux.get(p["critere"], p["critere"])
        if k in vus:
            vus[k]["axe"] = "seo+geo" if vus[k]["axe"] != p["axe"] else vus[k]["axe"]
            vus[k]["points_perdus"] = round(vus[k]["points_perdus"] + p["points_perdus"], 1)
            continue
        vus[k] = p
    prob = sorted(vus.values(), key=lambda p: (ordre[p["priorite"]], -p["points_perdus"]))
    forts = [c["titre"] for c in g.c if c["score"] == 1 and c["pts"] >= 3][:6]
    non_eval = [f"{c['titre']} : {c['constat']}" for c in g.c if c["score"] is None]
    verdict = "Bon" if glob >= 80 else "Correct" if glob >= 60 else "À améliorer" if glob >= 40 else "Faible"
    return dict(
        base, statut="audite", libelle=verdict + (" (note provisoire)" if couv < 85 else ""), url=obs.get("url_finale"),
        scores=dict(global_=glob, seo=res["seo"], geo=res["geo"]), provisoire=couv < 85, plafond=plafond,
        couverture=dict(globale=couv, seo=res["couv_seo"], geo=res["couv_geo"], niveau=niveau,
                        pages_analysees=len(ok), pages_en_erreur=len(pages) - len(ok), lighthouse=bool(lh)),
        categories=cats_out, problemes=prob, points_forts=forts, non_evalues=non_eval + NON_EVALUES_TOUJOURS,
        lighthouse=(dict(performance=lh["categories"].get("performance"), seo=lh["categories"].get("seo"),
                         accessibilite=lh["categories"].get("accessibility"), bonnes_pratiques=lh["categories"].get("best-practices"),
                         lcp_s=lh.get("lcp_s"), cls=lh.get("cls"), tbt_ms=lh.get("tbt_ms"), poids_ko=lh.get("poids_ko"),
                         version=lh.get("version")) if lh else None),
        donnees_structurees=types,
        criteres=[dict(id=c["id"], axe=c["axe"], cat=c["cat"], titre=c["titre"], points=c["pts"],
                       obtenus=(round(c["pts"] * c["score"], 2) if c["score"] is not None else None), constat=c["constat"]) for c in g.c],
        pages=[dict(role=p["role"], url=p["url"], status=p.get("status")) for p in pages],
    )


if __name__ == "__main__":
    fiches = json.load(open(sys.argv[1], encoding="utf-8"))
    dossier = sys.argv[2]
    ids = set(sys.argv[3:])
    for f in fiches:
        if ids and f["id"] not in ids:
            continue
        d = os.path.join(dossier, f["id"])
        if not os.path.isdir(d):
            continue
        a = noter(f, d)
        json.dump(a, open(os.path.join(d, "audit.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        s = a.get("scores") or {}
        print(f"{f['id']:>16} {f['nom'][:28]:28} {a['statut']:12} G{s.get('global_')} S{s.get('seo')} G{s.get('geo')} couv {(a.get('couverture') or {}).get('globale')} pb {len(a.get('problemes') or [])}")
