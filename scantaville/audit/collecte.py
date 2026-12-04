"""Scan ta ville - Audit SEO & GEO, étape 1 : collecte des observations d'un site.

Ne calcule aucune note : enregistre seulement ce qui a été observé (pages, en-têtes, robots.txt,
sitemap, rendu JavaScript, Lighthouse) dans <sortie>/<id>/collecte.json. La notation (notation.py)
relit ce fichier, ce qui rend chaque note reproductible sans refaire d'appel réseau.

Règles de politesse : User-Agent identifié, robots.txt respecté pour notre robot, 1 requête à la fois
par site, au plus 10 pages HTML par site.

Usage : python collecte.py <fiches.json> <dossier_sortie> [id ...]
"""
import json
import os
import re
import socket
import subprocess
import sys
import time
import unicodedata
from datetime import datetime, timezone
from urllib import robotparser
from urllib.parse import urljoin, urlparse, urldefrag

import requests
from bs4 import BeautifulSoup

UA = "Mozilla/5.0 (compatible; ScanTaVille-Audit/1.0; analyse SEO ponctuelle de commerces locaux)"
ICI = os.path.dirname(os.path.abspath(__file__))
MAX_PAGES = 10
TIMEOUT = 25
PROXY = os.environ.get("HTTPS_PROXY")  # environnement cloud : seul HTTPS sort

# Domaines qui ne sont pas un site officiel d'entreprise (réseau social, annuaire, plateforme, réseau de franchise)
NON_OFFICIELS = {
    "facebook.com": "réseau social", "instagram.com": "réseau social", "linktr.ee": "page de liens",
    "tiktok.com": "réseau social", "linkedin.com": "réseau social", "twitter.com": "réseau social", "x.com": "réseau social",
    "pagesjaunes.fr": "annuaire", "restaurants-de-france.fr": "annuaire", "tripadvisor.fr": "annuaire",
    "tripadvisor.com": "annuaire", "thefork.fr": "plateforme de réservation", "lafourchette.com": "plateforme de réservation",
    "planity.com": "plateforme de réservation", "treatwell.fr": "plateforme de réservation", "doctolib.fr": "plateforme",
    "ubereats.com": "plateforme de livraison", "deliveroo.fr": "plateforme de livraison", "google.com": "fiche Google",
    "business.site": "site Google Business (fermé en 2024)", "g.page": "fiche Google", "yelp.fr": "annuaire",
    "dekra-norisko.fr": "page d'un réseau national (franchise)", "autobacs.fr": "page d'un réseau national",
    "speedy.fr": "page d'un réseau national", "midas.fr": "page d'un réseau national", "norauto.fr": "page d'un réseau national",
    "solocal.com": "annuaire", "mappy.com": "annuaire", "justacote.com": "annuaire", "societe.com": "annuaire",
}

PAGES_CLES = [  # mots repérés dans le lien ou l'adresse pour choisir les pages importantes à explorer
    ("contact", r"contact|nous[- ]trouver|acces|accès|plan"),
    ("mentions", r"mentions|legal|légal|cgv|confidentialit"),
    ("services", r"service|prestation|soin|activit|savoir|metier|métier|travaux|expertise|offre"),
    ("carte", r"carte|menu|plats|boissons|formule"),
    ("tarifs", r"tarif|prix|devis"),
    ("apropos", r"propos|qui[- ]sommes|histoire|equipe|équipe|presentation|présentation|about"),
    ("realisations", r"realisation|réalisation|galerie|portfolio|chantier|photos"),
    ("reservation", r"reserv|réserv|rendez|rdv|booking"),
    ("produits", r"produit|boutique|shop|collection|catalogue"),
    ("faq", r"faq|questions"),
]


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def host(u):
    h = (urlparse(u).hostname or "").lower()
    return h[4:] if h.startswith("www.") else h


def non_officiel(u):
    h = host(u)
    for d, t in NON_OFFICIELS.items():
        if h == d or h.endswith("." + d):
            return f"{t} ({d})"
    return None


_dns_session = requests.Session()
_dns_session.mount("https://", requests.adapters.HTTPAdapter(pool_connections=4, pool_maxsize=64))
_dns_cache = {}


def dns_existe(h):
    """Résolution DNS par DNS-over-HTTPS (le cloud ne fait pas de DNS direct). True / False / None.

    Connexion réutilisée et réponses mémorisées pendant la session : un même domaine n'est résolu qu'une fois."""
    h = (h or "").lower().rstrip(".")
    if h in _dns_cache:
        return _dns_cache[h]
    try:
        r = _dns_session.get("https://cloudflare-dns.com/dns-query", params={"name": h, "type": "A"},
                             headers={"accept": "application/dns-json"}, timeout=10)
        d = r.json()
        res = False if d.get("Status") == 3 else (bool(d.get("Answer")) or None)
    except Exception:  # noqa: BLE001
        try:
            socket.gethostbyname(h)
            res = True
        except Exception:  # noqa: BLE001
            res = None
    if res is not None:
        _dns_cache[h] = res
    return res


class Client:
    def __init__(self):
        self.s = requests.Session()
        self.s.headers.update({"User-Agent": UA, "Accept-Language": "fr-FR,fr;q=0.9"})
        self.n = 0

    def get(self, url, head=False, maxbytes=3_000_000):
        if PROXY and url.startswith("http://"):
            url = "https://" + url[7:]
        time.sleep(0.4 if self.n else 0)
        self.n += 1
        t0 = time.time()
        try:
            if head:
                r = self.s.head(url, allow_redirects=True, timeout=TIMEOUT)
                if r.status_code >= 400:  # certains serveurs répondent mal à HEAD : on confirme en GET
                    r = self.s.get(url, allow_redirects=True, timeout=TIMEOUT, stream=True)
                    r.close()
                return dict(url=url, status=r.status_code, final=r.url)
            r = self.s.get(url, allow_redirects=True, timeout=TIMEOUT, stream=True)
            body = r.raw.read(maxbytes, decode_content=True)
            dt = round(time.time() - t0, 2)
            ct = r.headers.get("content-type", "")
            enc = r.encoding if r.encoding and r.encoding.lower() != "iso-8859-1" else None
            if not enc:
                m = re.search(rb'charset=["\']?([\w-]+)', body[:3000])
                enc = m.group(1).decode() if m else "utf-8"
            try:
                text = body.decode(enc, errors="replace")
            except LookupError:
                text = body.decode("utf-8", errors="replace")
            return dict(url=url, status=r.status_code, final=r.url, temps_s=dt, octets=len(body),
                        content_type=ct, redirections=[h.status_code for h in r.history],
                        chaine=[h.url for h in r.history],
                        x_robots=r.headers.get("x-robots-tag"), last_modified=r.headers.get("last-modified"),
                        html=text if ("html" in ct or "xml" in ct or "text" in ct or not ct) else "")
        except requests.exceptions.SSLError as e:
            return dict(url=url, status=None, erreur="certificat", detail=str(e)[:200])
        except requests.exceptions.ConnectionError as e:
            return dict(url=url, status=None, erreur="connexion", detail=str(e)[:200])
        except requests.exceptions.Timeout:
            return dict(url=url, status=None, erreur="delai", detail=f"aucune réponse en {TIMEOUT} s")
        except Exception as e:  # noqa: BLE001
            return dict(url=url, status=None, erreur=type(e).__name__, detail=str(e)[:200])


def liens(base, html):
    soup = BeautifulSoup(html, "lxml")
    out = []
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if href.startswith(("mailto:", "tel:", "javascript:", "#", "data:")):
            continue
        u = urldefrag(urljoin(base, href))[0]
        out.append((u, a.get_text(" ", strip=True)[:80]))
    return out


def choisir_pages(base, html, robots):
    """Accueil + pages clés repérées dans les liens internes, puis d'autres pages du menu."""
    h0 = host(base)
    vus, choisies = set(), []
    internes = [(u, t) for u, t in liens(base, html) if host(u) == h0 and urlparse(u).scheme in ("http", "https")]
    internes = [(u, t) for u, t in internes
                if not re.search(r"\.(pdf|jpe?g|png|gif|webp|svg|zip|docx?|xlsx?|mp4|mp3)(\?|$)", u, re.I)
                and not re.search(r"wp-login|/feed/?$|/cart|/panier|/checkout|/compte|\?add-to-cart", u, re.I)]
    norm = lambda u: u.rstrip("/").split("?")[0]  # noqa: E731
    vus.add(norm(base))
    for role, rx in PAGES_CLES:
        for u, t in internes:
            if norm(u) in vus:
                continue
            if re.search(rx, (t + " " + urlparse(u).path).lower()):
                choisies.append((u, role))
                vus.add(norm(u))
                break
    for u, t in internes:
        if len(choisies) >= MAX_PAGES - 1:
            break
        if norm(u) not in vus:
            choisies.append((u, "autre"))
            vus.add(norm(u))
    if robots is not None:
        choisies = [(u, r) for u, r in choisies if robots_ok(robots, "ScanTaVille-Audit", u)]
    return choisies[: MAX_PAGES - 1], len({norm(u) for u, _ in internes})


def robots_ok(rp, agent, url):
    try:
        return rp.can_fetch(agent, url)
    except Exception:  # noqa: BLE001
        return True


AGENTS = ["Googlebot", "Bingbot", "OAI-SearchBot", "PerplexityBot", "Claude-SearchBot", "GPTBot", "ClaudeBot",
          "Google-Extended", "ScanTaVille-Audit"]


def lire_robots(c, base):
    u = urljoin(base, "/robots.txt")
    r = c.get(u)
    res = dict(url=u, status=r.get("status"), erreur=r.get("erreur"))
    if r.get("status") == 200 and r.get("html") and "<html" not in r["html"][:500].lower():
        rp = robotparser.RobotFileParser()
        rp.parse(r["html"].splitlines())
        res["texte"] = r["html"][:5000]
        res["sitemaps"] = re.findall(r"(?im)^\s*sitemap:\s*(\S+)", r["html"])
        res["autorise"] = {a: robots_ok(rp, a, base) for a in AGENTS}
        return res, rp
    res["autorise"] = None  # absent (404) : tout est autorisé ; erreur serveur : traité à part
    return res, None


def lire_sitemap(c, base, declares):
    cand = list(dict.fromkeys(declares + [urljoin(base, p) for p in ("/sitemap.xml", "/sitemap_index.xml", "/wp-sitemap.xml")]))
    for u in cand[:5]:
        r = c.get(u)
        x = r.get("html") or ""
        if r.get("status") == 200 and ("<urlset" in x or "<sitemapindex" in x):
            locs = re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", x)
            lastmods = re.findall(r"<lastmod>\s*([^<\s]+)\s*</lastmod>", x)
            n_urls = len(locs)
            if "<sitemapindex" in x and locs:  # ouvrir le premier sous-sitemap de pages pour compter
                sub = next((l for l in locs if "page" in l), locs[0])
                rs = c.get(sub)
                sx = rs.get("html") or ""
                lastmods += re.findall(r"<lastmod>\s*([^<\s]+)\s*</lastmod>", sx)
                n_urls = sum(1 for _ in re.finditer(r"<loc>", sx))
            return dict(url=u, trouve=True, index="<sitemapindex" in x, nb_urls=n_urls,
                        dernier_lastmod=max(lastmods) if lastmods else None)
    return dict(trouve=False, testes=cand[:5])


def rendre(jobs):
    """Rendu JavaScript avec Chromium (Playwright pour Python), comme le fait Googlebot.
    Si Playwright ou Chromium manque, les pages sont analysées sans rendu (indiqué dans l'audit)."""
    if not jobs:
        return
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return
    try:
        with sync_playwright() as pw:
            opts = {"proxy": {"server": PROXY}} if PROXY else {}
            if os.environ.get("SCANTAVILLE_CHROMIUM"):
                opts["executable_path"] = os.environ["SCANTAVILLE_CHROMIUM"]
            browser = pw.chromium.launch(**opts)
            ctx = browser.new_context(user_agent=UA, viewport={"width": 1366, "height": 900})
            for j in jobs:
                page = ctx.new_page()
                res = {"url": j["url"]}
                try:
                    r = page.goto(j["url"], wait_until="load", timeout=45000)
                    page.wait_for_timeout(2500)
                    res.update(status=r.status if r else None, final=page.url, html=page.content(),
                               text=page.evaluate("() => document.body ? document.body.innerText : ''"))
                except Exception as e:  # noqa: BLE001
                    res["error"] = str(e)[:200]
                with open(j["out"], "w", encoding="utf-8") as f:
                    json.dump(res, f)
                page.close()
            browser.close()
    except Exception as e:  # noqa: BLE001
        print("rendu impossible", e, flush=True)


_verrou_lh = __import__('threading').Lock()


def lighthouse(url, out):
    with _verrou_lh:
        return _lighthouse(url, out)


def _lighthouse(url, out):
    import shutil
    if not shutil.which("lighthouse"):
        return dict(erreur="lighthouse_absent")
    flags = "--headless=new --no-sandbox"
    if PROXY:
        flags += f" --proxy-server={PROXY}"
    cmd = ["lighthouse", url, "--output=json", f"--output-path={out}", "--quiet", "--max-wait-for-load=45000",
           "--only-categories=performance,accessibility,best-practices,seo", "--form-factor=mobile", "--locale=fr",
           f"--chrome-flags={flags}"]
    if os.environ.get("CHROME_PATH"):
        cmd.append(f"--chrome-path={os.environ['CHROME_PATH']}")
    try:
        subprocess.run(cmd, timeout=180, capture_output=True, shell=os.name == "nt")
        d = json.load(open(out, encoding="utf-8"))
    except Exception as e:  # noqa: BLE001
        return dict(erreur=type(e).__name__)
    au = d.get("audits", {})
    num = lambda k: au.get(k, {}).get("numericValue")  # noqa: E731
    sc = lambda k: au.get(k, {}).get("score")  # noqa: E731
    keep = ["uses-optimized-images", "modern-image-formats", "uses-responsive-images", "offscreen-images",
            "render-blocking-resources", "unused-javascript", "server-response-time", "font-size", "tap-targets",
            "viewport", "image-alt", "document-title", "meta-description", "link-text", "crawlable-anchors",
            "is-crawlable", "http-status-code", "robots-txt", "hreflang", "canonical", "errors-in-console",
            "is-on-https", "redirects-http", "uses-text-compression", "image-size-responsive"]
    return dict(
        version=d.get("lighthouseVersion"), date=d.get("fetchTime"), url_finale=d.get("finalDisplayedUrl"),
        erreur=(d.get("runtimeError") or {}).get("code"),
        categories={k: (round(v["score"] * 100) if v.get("score") is not None else None) for k, v in d.get("categories", {}).items()},
        lcp_s=round(num("largest-contentful-paint") / 1000, 2) if num("largest-contentful-paint") else None,
        fcp_s=round(num("first-contentful-paint") / 1000, 2) if num("first-contentful-paint") else None,
        tbt_ms=round(num("total-blocking-time")) if num("total-blocking-time") is not None else None,
        cls=round(num("cumulative-layout-shift"), 3) if num("cumulative-layout-shift") is not None else None,
        si_s=round(num("speed-index") / 1000, 2) if num("speed-index") else None,
        poids_ko=round(num("total-byte-weight") / 1024) if num("total-byte-weight") else None,
        audits={k: dict(score=sc(k), valeur=au.get(k, {}).get("displayValue")) for k in keep if k in au},
        gain_images_ko=round(sum((au.get(k, {}).get("details") or {}).get("overallSavingsBytes", 0) or 0
                                 for k in ("uses-optimized-images", "modern-image-formats", "uses-responsive-images")) / 1024),
    )


def collecter(fiche, sortie, cc_ranks):
    fid = fiche["id"]
    d = os.path.join(sortie, fid)
    os.makedirs(d, exist_ok=True)
    site = fiche.get("site") or {}
    url = site.get("url")
    obs = dict(id=fid, date=now(), url_declaree=url, user_agent=UA)
    if not url:
        obs["situation"] = "aucun_site"
        json.dump(obs, open(os.path.join(d, "collecte.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        return obs
    no = non_officiel(url)
    h = host(url)
    obs["dns"] = dns_existe(urlparse(url).hostname)
    if obs["dns"] is False:
        obs["situation"] = "domaine_inexistant"
        json.dump(obs, open(os.path.join(d, "collecte.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        return obs
    c = Client()
    acc = c.get(url)
    obs["accueil_http"] = {k: v for k, v in acc.items() if k != "html"}
    if not acc.get("status") or acc["status"] >= 400 or not acc.get("html"):
        obs["situation"] = "inaccessible"
        json.dump(obs, open(os.path.join(d, "collecte.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        return obs
    final = acc["final"]
    no = no or non_officiel(final)
    if no:
        obs["situation"] = "non_officiel"
        obs["non_officiel"] = no
        obs["url_finale"] = final
        json.dump(obs, open(os.path.join(d, "collecte.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        return obs
    obs["situation"] = "site"
    obs["url_finale"] = final
    robots, rp = lire_robots(c, final)
    obs["robots"] = robots
    obs["sitemap"] = lire_sitemap(c, final, robots.get("sitemaps") or [])
    # Rendu JavaScript de l'accueil d'abord : certains menus n'existent qu'après exécution du JavaScript
    rendre([dict(url=final, out=os.path.join(d, "r0.json"))])
    try:
        rendu0 = json.load(open(os.path.join(d, "r0.json"), encoding="utf-8")).get("html") or ""
    except Exception:  # noqa: BLE001
        rendu0 = ""
    pages, n_internes = choisir_pages(final, acc["html"] + rendu0, rp)
    obs["nb_liens_internes_accueil"] = n_internes
    open(os.path.join(d, "p0.html"), "w", encoding="utf-8").write(acc["html"])
    obs["pages"] = [dict(n=0, role="accueil", url=final, http={k: v for k, v in acc.items() if k != "html"})]
    for i, (u, role) in enumerate(pages, 1):
        r = c.get(u)
        if r.get("html"):
            open(os.path.join(d, f"p{i}.html"), "w", encoding="utf-8").write(r["html"])
        obs["pages"].append(dict(n=i, role=role, url=u, http={k: v for k, v in r.items() if k != "html"}))
    # Pages de l'en-tête/pied testées pour les liens cassés (HEAD), au plus 25
    tested = []
    for u, _ in liens(final, acc["html"] + rendu0):
        if host(u) == host(final) and u not in tested and len(tested) < 25:
            tested.append(u)
    obs["liens_testes"] = [c.get(u, head=True) for u in tested]
    # Rendu JavaScript de toutes les pages explorées
    rendre([dict(url=p["url"], out=os.path.join(d, f"r{p['n']}.json")) for p in obs["pages"]
            if p["n"] > 0 and (p["http"].get("status") or 0) < 400])
    # Lighthouse mobile sur l'accueil
    obs["lighthouse"] = lighthouse(final, os.path.join(d, "lighthouse.json"))
    # Graphe de liens Common Crawl (rang du domaine)
    dom = ".".join(host(final).split(".")[-2:])
    obs["common_crawl"] = cc_ranks.get(".".join(reversed(dom.split("."))), {"present": False}) if cc_ranks is not None else None
    obs["fin"] = now()
    json.dump(obs, open(os.path.join(d, "collecte.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return obs


def charger_cc(path):
    if not path or not os.path.exists(path):
        return None
    out = {}
    with open(path, encoding="utf-8") as f:
        head = f.readline()
        for line in f:
            p = line.rstrip("\n").split("\t")
            if len(p) >= 6:
                out[p[4]] = dict(present=True, rang_centralite=int(p[0]), centralite=float(p[1]),
                                 rang_pagerank=int(p[2]), pagerank=float(p[3]), nb_hotes=int(p[5]))
    return out


if __name__ == "__main__":
    fiches = json.load(open(sys.argv[1], encoding="utf-8"))
    sortie = sys.argv[2]
    ids = set(sys.argv[3:])
    cc = charger_cc(os.environ.get("CC_RANKS"))
    for f in fiches:
        if ids and f["id"] not in ids:
            continue
        t0 = time.time()
        o = collecter(f, sortie, cc)
        print(f["id"], f["nom"], o["situation"], f"{time.time() - t0:.0f} s", flush=True)
