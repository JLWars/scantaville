#!/bin/bash
# Lanceur macOS de Scan ta ville : double-clic, ou dans le Terminal : bash "Demarrer Scan ta ville.command"
cd "$(dirname "$0")" || exit 1
printf '\033]0;Scan ta ville\007'

pause_fin() { echo; read -r -p "Appuie sur Entrée pour fermer cette fenêtre." _; }

if [ ! -x ".venv/bin/python" ] || [ ! -f ".venv/installe.ok" ]; then
  # Python 3.10 ou plus récent (celui fourni par Apple, 3.9, est trop ancien)
  PY=""
  for c in python3.13 python3.12 python3.11 python3.10 python3 \
           /opt/homebrew/bin/python3 /usr/local/bin/python3 \
           /Library/Frameworks/Python.framework/Versions/3.*/bin/python3; do
    p=$(command -v "$c" 2>/dev/null) || continue
    if "$p" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' 2>/dev/null; then PY="$p"; break; fi
  done
  if [ -z "$PY" ]; then
    echo "============================================================"
    echo " Python 3.10 ou plus récent est introuvable sur ce Mac."
    echo " 1. Télécharge Python pour macOS : https://www.python.org/downloads/"
    echo " 2. Installe-le (double-clic sur le .pkg, puis Continuer)."
    echo " 3. Relance ce fichier."
    echo "============================================================"
    pause_fin; exit 1
  fi
  echo "Python trouvé : $PY ($("$PY" --version))"
  if [ ! -x ".venv/bin/python" ]; then
    echo "Première installation : création de l'environnement, quelques minutes..."
    "$PY" -m venv .venv || { echo "Impossible de créer l'environnement Python dans ce dossier. Déplace le dossier ScanTaVille dans Documents puis relance."; pause_fin; exit 1; }
  fi
  .venv/bin/python -m pip install --upgrade pip >/dev/null 2>&1
  .venv/bin/python -m pip install -r requirements.txt || { echo "L'installation des modules a échoué. Vérifie la connexion Internet puis relance."; pause_fin; exit 1; }
  echo "Installation du navigateur d'analyse Chromium, environ 150 Mo..."
  .venv/bin/python -m playwright install chromium
  echo ok > .venv/installe.ok
fi

.venv/bin/python -m scantaville
echo
echo "Scan ta ville est arrêté."
pause_fin
