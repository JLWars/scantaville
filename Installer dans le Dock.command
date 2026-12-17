#!/bin/bash
# Crée l'application « Scan ta ville » (dans Applications de ton dossier personnel) et l'ajoute au Dock.
# À refaire seulement si tu déplaces le dossier ScanTaVille.
cd "$(dirname "$0")" || exit 1
RACINE="$(pwd)"
APP="$HOME/Applications/Scan ta ville.app"

pause_fin() { echo; read -r -p "Appuie sur Entrée pour fermer cette fenêtre." _; }

echo "Création de l'application Scan ta ville…"
# Les fichiers téléchargés portent une marque « venant d'Internet » qui fait bloquer le lanceur par macOS.
xattr -dr com.apple.quarantine "$RACINE" 2>/dev/null
chmod +x "$RACINE/mac/lancer.sh" "$RACINE/Demarrer Scan ta ville.command" 2>/dev/null

rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources" || { echo "Impossible de créer $APP"; pause_fin; exit 1; }

# Le programme de l'icône appelle mac/lancer.sh du dossier : les mises à jour s'appliquent sans refaire l'icône.
cat >"$APP/Contents/MacOS/ScanTaVille" <<EOF
#!/bin/bash
LANCEUR="$RACINE/mac/lancer.sh"
if [ ! -f "\$LANCEUR" ]; then
  /usr/bin/osascript -e 'display alert "Scan ta ville" message "Le dossier ScanTaVille a été déplacé ou supprimé. Double-clique sur « Installer dans le Dock.command » dans son nouvel emplacement." as warning'
  exit 1
fi
exec /bin/bash "\$LANCEUR"
EOF
chmod +x "$APP/Contents/MacOS/ScanTaVille"

cat >"$APP/Contents/Info.plist" <<'EOF'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleName</key><string>Scan ta ville</string>
  <key>CFBundleDisplayName</key><string>Scan ta ville</string>
  <key>CFBundleIdentifier</key><string>fr.siteo.scantaville</string>
  <key>CFBundleExecutable</key><string>ScanTaVille</string>
  <key>CFBundleIconFile</key><string>icone</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>1.0</string>
  <key>CFBundleVersion</key><string>1</string>
  <key>LSMinimumSystemVersion</key><string>10.13</string>
  <key>NSHighResolutionCapable</key><true/>
</dict>
</plist>
EOF

# Icône : conversion du PNG en .icns avec les outils fournis par macOS
TMP="$(mktemp -d)"
ICONSET="$TMP/icone.iconset"
mkdir -p "$ICONSET"
for t in 16 32 128 256 512; do
  sips -z $t $t "$RACINE/mac/icone.png" --out "$ICONSET/icon_${t}x${t}.png" >/dev/null 2>&1
  t2=$((t * 2))
  sips -z $t2 $t2 "$RACINE/mac/icone.png" --out "$ICONSET/icon_${t}x${t}@2x.png" >/dev/null 2>&1
done
iconutil -c icns "$ICONSET" -o "$APP/Contents/Resources/icone.icns" 2>/dev/null || echo "(Icône par défaut : conversion impossible.)"
rm -rf "$TMP"
touch "$APP"
/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister -f "$APP" >/dev/null 2>&1

# Ajout au Dock (une seule fois)
URL_APP="file://${APP// /%20}/"
if defaults read com.apple.dock persistent-apps 2>/dev/null | grep -q "Scan%20ta%20ville.app"; then
  echo "L'icône est déjà dans le Dock."
else
  defaults write com.apple.dock persistent-apps -array-add "<dict><key>tile-data</key><dict><key>file-data</key><dict><key>_CFURLString</key><string>$URL_APP</string><key>_CFURLStringType</key><integer>15</integer></dict></dict></dict>"
  killall Dock
  echo "Icône ajoutée au Dock."
fi

echo
echo "============================================================"
echo " C'est prêt. Clique sur l'icône Scan ta ville du Dock :"
echo " l'application se met à jour toute seule puis s'ouvre"
echo " dans le navigateur, sans fenêtre de Terminal."
echo " Elle est aussi dans le Launchpad et dans Spotlight."
echo "============================================================"
pause_fin
