"""Situation du site internet d'une entreprise.

Statuts possibles :
- « site »            : un site propre à l'entreprise répond (déclaré, ou trouvé et prouvé)
- « aucun_site »      : rien de déclaré et aucun domaine probable prouvé
- « reseau_social »   : seule une page de réseau social, d'annuaire ou de plateforme est connue
- « domaine_mort »    : le domaine déclaré n'existe plus (aucune réponse DNS)
- « inaccessible »    : le domaine existe mais le site ne répond pas correctement
Pour les trois derniers, l'entreprise n'a pas de site utilisable : elle est comptée « sans site ».
"""
import re
import unicodedata
from urllib.parse import urljoin, urlparse

from concurrent.futures import ThreadPoolExecutor

from bs4 import BeautifulSoup

from .audit.collecte import Client, dns_existe, host, non_officiel

SANS_SITE = {"aucun_site", "reseau_social", "domaine_mort", "inaccessible"}
LIBELLES = {
    "site": "Site internet", "aucun_site": "Aucun site trouvé", "reseau_social": "Réseau social ou annuaire seulement",
    "domaine_mort": "Domaine déclaré inexistant", "inaccessible": "Site déclaré inaccessible",
}
STOP = {"le", "la", "les", "l", "de", "du", "des", "d", "et", "sarl", "sas", "sasu", "eurl", "sa", "sci", "snc", "chez",
        "au", "aux", "a", "the", "and", "restaurant", "salon", "garage", "boulangerie", "boutique", "institut", "ets",
        "entreprise", "societe", "cabinet", "maison", "atelier", "mr", "mme", "m"}
GENERIQUES = {"pizza", "pizzeria", "coiffure", "bar", "cafe", "snack", "boucherie", "fleurs", "optique", "auto",
              "beaute", "renovation", "plomberie", "electricite", "sushi", "kebab", "tabac", "presse", "pressing"}


def sans_accent(s):
    return unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()


def mots_nom(nom):
    return [w for w in re.findall(r"[a-z0-9]+", sans_accent(nom)) if w not in STOP and len(w) > 1]


def chiffres(s):
    return re.sub(r"\D", "", str(s or ""))


def candidats(nom, commune):
    """Noms de domaine probables (au plus 8). Aucun candidat pour un nom trop générique."""
    m = mots_nom(nom)
    if not m or (len(m) == 1 and (m[0] in GENERIQUES or len(m[0]) < 4)):
        return []
    m = m[:4]
    ville = re.sub(r"[^a-z0-9]", "", sans_accent(commune))
    bases = ["".join(m), "-".join(m)] if len(m) > 1 else [m[0]]
    out = []
    for b in bases:
        out += [f"{b}.fr", f"{b}.com"]
    if ville:
        out += [f"{''.join(m)}-{ville}.fr", f"{''.join(m)}{ville}.fr", f"{''.join(m)}06.fr", f"{''.join(m)}06.com"]
    seen = []
    for d in out:
        if d not in seen and len(d) <= 63:
            seen.append(d)
    return seen[:8]


def preuve(html, ent):
    """Le site est-il celui de l'entreprise ? Renvoie la preuve trouvée, ou None."""
    soup = BeautifulSoup(html, "lxml") if html else None
    if not soup:
        return None
    texte = soup.get_text(" ", strip=True)
    ta = sans_accent(texte)
    tc = chiffres(texte)
    siren = chiffres(ent.get("siret"))[:9]
    if len(siren) == 9 and siren in tc:
        return "numéro SIREN de l'entreprise"
    tel = chiffres(ent.get("telephone"))[-9:]
    if len(tel) == 9 and tel in tc:
        return "même téléphone"
    m = mots_nom(ent.get("nom"))
    cp = ent.get("code_postal") or ""
    ville = sans_accent(ent.get("commune"))
    if m and all(w in ta for w in m[:3]) and ((cp and cp in texte) or (ville and re.search(r"\b" + re.escape(ville) + r"\b", ta)
                                                                      and re.search(r"\b06\d{3}\b|alpes.maritimes|cote d.azur", ta))):
        return "nom et localité de l'entreprise"
    return None


def _page_mentions(c, url, html):
    soup = BeautifulSoup(html, "lxml")
    for a in soup.find_all("a", href=True):
        if re.search(r"mention|legal|légal", (a.get_text() + " " + a["href"]).lower()):
            u = urljoin(url, a["href"])
            if host(u) == host(url):
                r = c.get(u)
                return r.get("html") or ""
    return ""


def verifier_url(url):
    """Situation d'une adresse déclarée : (statut, détail)."""
    if not url:
        return "aucun_site", {}
    if not re.match(r"https?://", url):
        url = "https://" + url.strip()
    no = non_officiel(url)
    if no:
        return "reseau_social", {"url": url, "type": no}
    h = urlparse(url).hostname
    if not h:
        return "aucun_site", {"url": url}
    d = dns_existe(h)
    if d is False:
        return "domaine_mort", {"url": url}
    r = Client().get(url)
    if r.get("status") in (401, 403, 406, 429):
        return "site", {"url": r.get("final") or url, "bloque": r["status"]}
    if not r.get("status") or r["status"] >= 400 or not r.get("html"):
        return "inaccessible", {"url": url, "http": r.get("status"), "erreur": r.get("erreur")}
    no = non_officiel(r["final"])
    if no:
        return "reseau_social", {"url": r["final"], "type": no}
    return "site", {"url": r["final"]}


def chercher_site(ent):
    """Cherche un site non déclaré parmi les domaines probables ; ne retient qu'un site prouvé."""
    testes = []
    doms = candidats(ent.get("nom"), ent.get("commune"))
    # Tous les domaines probables sont résolus en même temps ; seuls ceux qui existent sont ensuite ouverts
    with ThreadPoolExecutor(max_workers=4) as pool:
        existe = dict(zip(doms, pool.map(dns_existe, doms)))
    for dom in doms:
        if existe.get(dom) is not True:
            testes.append(dom)
            continue
        c = Client()
        r = c.get(f"https://{dom}")
        testes.append(dom)
        if not r.get("html") or (r.get("status") or 500) >= 400 or non_officiel(r.get("final") or ""):
            continue
        p = preuve(r["html"], ent) or preuve(_page_mentions(c, r["final"], r["html"]), ent)
        if p:
            return {"url": r["final"], "preuve": p, "testes": testes}
    return {"testes": testes} if testes else None


def situation(ent, chercher=True):
    """Situation du site d'une entreprise : (statut, url, détail)."""
    declare = ent.get("site_declare")
    st, det = verifier_url(declare) if declare else ("aucun_site", {})
    if st == "site":
        return st, det["url"], dict(det, origine="déclaré dans les sources")
    if chercher and st in ("aucun_site", "reseau_social"):
        tr = chercher_site(ent)
        if tr and tr.get("url"):
            return "site", tr["url"], dict(origine="trouvé par recherche de domaine", preuve=tr["preuve"], testes=tr["testes"])
        if tr:
            det["domaines_testes"] = tr["testes"]
    return st, det.get("url"), det
