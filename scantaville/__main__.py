"""Lancement : python -m scantaville  (ouvre le navigateur sur http://127.0.0.1:8765)."""
import json
import os
import threading
import webbrowser

import uvicorn

from . import base

PORT = int(os.environ.get("SCANTAVILLE_PORT", "8765"))


def importer_base_initiale():
    """Reprend une seule fois les 50 fiches de la phase 0, leurs vérifications et leurs audits."""
    if base.reglage("import_phase0"):
        return
    chemin = os.path.join(os.path.dirname(__file__), "donnees", "phase0.json")
    if not os.path.exists(chemin):
        return
    d = json.load(open(chemin, encoding="utf-8"))
    for f in d["fiches"]:
        base.enregistrer_entreprise(f)
    for eid, v in d.get("verifs", {}).items():
        base.ex("INSERT OR IGNORE INTO verifs VALUES (?,?,?)", (eid, json.dumps(v, ensure_ascii=False), v.get("maj")))
    for eid, a in d.get("audits", {}).items():
        if not base.ligne("SELECT 1 FROM audits WHERE entreprise_id=?", (eid,)):
            base.enregistrer_audit(eid, a)
    base.ecrire_reglage("import_phase0", {"le": base.maintenant(), "fiches": len(d["fiches"])})
    print(f"Base initiale importée : {len(d['fiches'])} fiches de la phase 0.")


def main():
    base.db()
    base.ex("UPDATE scans SET statut='interrompu', etape='Interrompu (application fermée)' WHERE statut='en_cours'")
    importer_base_initiale()
    url = f"http://127.0.0.1:{PORT}/"
    print(f"Scan ta ville est lancé : {url}")
    print("Pour l'arrêter : bouton « Arrêter » dans l'application, ou fermer cette fenêtre.")
    print(f"Données enregistrées dans : {base.DOSSIER}")
    if not os.environ.get("SCANTAVILLE_SANS_NAVIGATEUR"):
        threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    uvicorn.run("scantaville.serveur:app", host="127.0.0.1", port=PORT, log_level="warning")


if __name__ == "__main__":
    main()
