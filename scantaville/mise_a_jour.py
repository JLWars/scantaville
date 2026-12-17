"""Mise à jour en un clic depuis le dépôt GitHub public du projet.

Seuls les fichiers du programme sont remplacés. Les données (base, audits, réglages) sont dans ~/ScanTaVille,
hors du dossier du programme : elles ne sont jamais touchées. L'environnement Python (.venv) est gardé.
"""
import io
import os
import shutil
import subprocess
import sys
import threading
import time
import zipfile

import requests

DEPOT = os.environ.get("SCANTAVILLE_DEPOT", "JLWars/scantaville")
BRANCHE = os.environ.get("SCANTAVILLE_BRANCHE", "main")
ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(ICI)  # dossier ScanTaVille du programme (celui du lanceur)
ESSAI = os.environ.get("SCANTAVILLE_MAJ_ESSAI")  # tests : dossier web local servant VERSION et paquet.zip
UA = {"User-Agent": "ScanTaVille-mise-a-jour"}
GARDER = {".venv", ".git", ".ancienne-version", "__pycache__"}

_etat = {"en_cours": False, "erreur": None, "etape": None}


def version_locale():
    try:
        return open(os.path.join(ICI, "VERSION"), encoding="utf-8").read().strip()
    except OSError:
        return "0"


def verifier():
    loc = version_locale()
    try:
        url = f"{ESSAI}/VERSION" if ESSAI else f"https://raw.githubusercontent.com/{DEPOT}/{BRANCHE}/scantaville/VERSION"
        r = requests.get(url,
                         params={"t": int(time.time())}, headers=UA, timeout=10)
        r.raise_for_status()
        dist = r.text.strip()
    except Exception:
        return dict(_etat, locale=loc, distante=None, dispo=False, erreur_verif="Impossible de joindre le serveur des mises à jour.")
    return dict(_etat, locale=loc, distante=dist, dispo=dist > loc)


def _installer(zip_octets):
    z = zipfile.ZipFile(io.BytesIO(zip_octets))
    noms = [n for n in z.namelist() if not n.endswith("/")]
    prefixe = noms[0].split("/")[0] + "/"
    if not any(n == prefixe + "scantaville/__main__.py" for n in noms):
        raise RuntimeError("Le paquet téléchargé est incomplet.")
    ancien_req = open(os.path.join(RACINE, "requirements.txt"), "rb").read() if os.path.exists(os.path.join(RACINE, "requirements.txt")) else b""

    # Copie de secours de la version actuelle (une seule, la précédente)
    secours = os.path.join(RACINE, ".ancienne-version")
    shutil.rmtree(secours, ignore_errors=True)
    shutil.copytree(ICI, os.path.join(secours, "scantaville"), ignore=shutil.ignore_patterns("__pycache__"))

    for n in noms:
        rel = n[len(prefixe):]
        if not rel or rel.split("/")[0] in GARDER or rel.startswith("."):
            continue
        cible = os.path.join(RACINE, *rel.split("/"))
        os.makedirs(os.path.dirname(cible), exist_ok=True)
        tmp = cible + ".maj"
        with z.open(n) as src, open(tmp, "wb") as dst:
            shutil.copyfileobj(src, dst)
        # Remplacement atomique : le lanceur en cours d'exécution n'est pas perturbé
        os.replace(tmp, cible)
        if rel.endswith((".command", ".sh")) or (z.getinfo(n).external_attr >> 16) & 0o111:
            os.chmod(cible, 0o755)

    nouveau_req = open(os.path.join(RACINE, "requirements.txt"), "rb").read()
    if nouveau_req != ancien_req:
        _etat["etape"] = "Installation des nouveaux modules…"
        subprocess.run([sys.executable, "-m", "pip", "install", "-r", os.path.join(RACINE, "requirements.txt")], check=True)


def _relancer():
    time.sleep(0.8)
    env = dict(os.environ, SCANTAVILLE_SANS_NAVIGATEUR="1")
    os.chdir(RACINE)
    if os.name == "nt":
        subprocess.Popen([sys.executable, "-m", "scantaville"], env=env)
        os._exit(0)
    os.execve(sys.executable, [sys.executable, "-m", "scantaville"], env)


def _travail():
    try:
        _etat["etape"] = "Téléchargement de la nouvelle version…"
        url = f"{ESSAI}/paquet.zip" if ESSAI else f"https://codeload.github.com/{DEPOT}/zip/refs/heads/{BRANCHE}"
        r = requests.get(url, headers=UA, timeout=120)
        r.raise_for_status()
        _etat["etape"] = "Installation…"
        _installer(r.content)
        _etat["etape"] = "Redémarrage…"
        _relancer()
    except Exception as e:  # la version actuelle reste en place si le téléchargement échoue
        _etat.update(en_cours=False, erreur=f"La mise à jour a échoué : {e}", etape=None)


def lancer():
    if _etat["en_cours"]:
        return
    _etat.update(en_cours=True, erreur=None, etape="Préparation…")
    threading.Thread(target=_travail, daemon=True).start()


def auto():
    """Mise à jour sans fenêtre, au lancement depuis le Dock : installe la nouvelle version si elle existe.

    Ne relance rien : le lanceur démarre ensuite l'application normalement. Sans Internet, ne fait rien.
    Code de sortie : 0 rien à faire ou mise à jour faite, 1 échec (la version actuelle reste en place).
    """
    v = verifier()
    if not v.get("dispo"):
        print(f"Version {v['locale']} : à jour." if v.get("distante") else "Mise à jour non vérifiée (pas de connexion).")
        return 0
    print(f"Mise à jour {v['locale']} -> {v['distante']}…", flush=True)
    try:
        url = f"{ESSAI}/paquet.zip" if ESSAI else f"https://codeload.github.com/{DEPOT}/zip/refs/heads/{BRANCHE}"
        r = requests.get(url, headers=UA, timeout=120)
        r.raise_for_status()
        _installer(r.content)
    except Exception as e:
        print(f"La mise à jour a échoué, la version actuelle est gardée : {e}")
        return 1
    print(f"Version {version_locale()} installée.")
    return 0


if __name__ == "__main__" and "--auto" in sys.argv:
    sys.exit(auto())
