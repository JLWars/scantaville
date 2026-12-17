#!/bin/bash
# Lancé par l'icône « Scan ta ville » du Dock (créée par « Installer dans le Dock.command »).
# 1. Si l'application tourne déjà : installe la mise à jour s'il y en a une, puis ouvre le navigateur.
# 2. Sinon : installe la mise à jour s'il y en a une, démarre le serveur en arrière-plan, ouvre le navigateur.
# Aucune fenêtre de Terminal, sauf pour la toute première installation.
RACINE="$(cd "$(dirname "$0")/.." && pwd)"
cd "$RACINE" || exit 1
PORT="${SCANTAVILLE_PORT:-8765}"
URL="http://127.0.0.1:$PORT/"
DONNEES="${SCANTAVILLE_DONNEES:-$HOME/ScanTaVille}"
mkdir -p "$DONNEES"
JOURNAL="$DONNEES/journal.txt"
PY="$RACINE/.venv/bin/python"

info() { /usr/bin/osascript -e "display notification \"$1\" with title \"Scan ta ville\"" >/dev/null 2>&1; }
alerte() { /usr/bin/osascript -e "display alert \"Scan ta ville\" message \"$1\" as warning" >/dev/null 2>&1; }
repond() { /usr/bin/curl -fsS --max-time 2 "$URL$1" 2>/dev/null; }

# Première installation (modules, navigateur d'analyse) : elle se fait dans le Terminal pour voir l'avancement.
if [ ! -x "$PY" ] || [ ! -f "$RACINE/.venv/installe.ok" ]; then
  info "Première installation : une fenêtre Terminal s'ouvre, environ 5 minutes."
  /usr/bin/open -a Terminal "$RACINE/Demarrer Scan ta ville.command"
  exit 0
fi

if repond api/version >/dev/null; then
  # Déjà lancée : mise à jour par le serveur lui-même (refusée s'il y a un scan en cours).
  if repond api/maj | grep -q '"dispo":true'; then
    avant=$(repond api/version | sed -n 's/.*"version":"\([^"]*\)".*/\1/p')
    if /usr/bin/curl -fsS --max-time 5 -X POST "${URL}api/maj" >/dev/null 2>&1; then
      info "Installation de la nouvelle version…"
      for _ in $(seq 1 120); do
        sleep 1
        v=$(repond api/version | sed -n 's/.*"version":"\([^"]*\)".*/\1/p')
        [ -n "$v" ] && [ "$v" != "$avant" ] && break
      done
    fi
  fi
  /usr/bin/open "$URL"
  exit 0
fi

# Pas encore lancée : mise à jour d'abord (silencieuse, ignorée sans Internet).
{ echo; echo "=== Lancement depuis le Dock, $(date '+%d/%m/%Y %H:%M') ==="; } >>"$JOURNAL"
"$PY" -m scantaville.mise_a_jour --auto >>"$JOURNAL" 2>&1 || info "Mise à jour impossible, la version actuelle démarre."

SCANTAVILLE_SANS_NAVIGATEUR=1 /usr/bin/nohup "$PY" -m scantaville >>"$JOURNAL" 2>&1 &
disown

for _ in $(seq 1 60); do
  if repond api/version >/dev/null; then
    /usr/bin/open "$URL"
    exit 0
  fi
  sleep 0.5
done

alerte "L'application n'a pas démarré. Le détail est dans le fichier journal.txt du dossier ScanTaVille de ton dossier personnel. Tu peux aussi double-cliquer sur « Demarrer Scan ta ville.command » pour voir l'erreur."
/usr/bin/open -R "$JOURNAL"
exit 1
