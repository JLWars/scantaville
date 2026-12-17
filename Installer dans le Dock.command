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
mkdir -p "$HOME/Applications" "$HOME/ScanTaVille"

# Petite application AppleScript (outil fourni par macOS) : macOS la reconnaît comme une vraie app,
# demande proprement l'accès au dossier Documents, et elle se ferme dès que la page est ouverte.
# Elle appelle mac/lancer.sh du dossier : les mises à jour s'appliquent sans refaire l'icône.
LANCEUR="$RACINE/mac/lancer.sh"
SCRIPT_AS="$(mktemp -t scantaville).applescript"
LANCEUR_AS=${LANCEUR//\\/\\\\}; LANCEUR_AS=${LANCEUR_AS//\"/\\\"}
cat >"$SCRIPT_AS" <<EOF
set lanceur to "$LANCEUR_AS"
try
	do shell script "test -f " & quoted form of lanceur
on error
	display alert "Scan ta ville" message "Le dossier ScanTaVille a ete deplace ou supprime. Double-clique sur Installer dans le Dock.command dans son nouvel emplacement." as warning
	return
end try
try
	do shell script "/bin/bash " & quoted form of lanceur & " </dev/null >>\$HOME/ScanTaVille/lancement.txt 2>&1"
end try
EOF
osacompile -o "$APP" "$SCRIPT_AS" || { echo "Impossible de créer l'application."; pause_fin; exit 1; }
rm -f "$SCRIPT_AS"
defaults write "$APP/Contents/Info" CFBundleIdentifier fr.siteo.scantaville
defaults write "$APP/Contents/Info" CFBundleName "Scan ta ville"
plutil -convert xml1 "$APP/Contents/Info.plist" 2>/dev/null

# Icône : conversion du PNG en .icns avec les outils fournis par macOS
TMP="$(mktemp -d)"
ICONSET="$TMP/icone.iconset"
mkdir -p "$ICONSET"
for t in 16 32 128 256 512; do
  sips -z $t $t "$RACINE/mac/icone.png" --out "$ICONSET/icon_${t}x${t}.png" >/dev/null 2>&1
  t2=$((t * 2))
  sips -z $t2 $t2 "$RACINE/mac/icone.png" --out "$ICONSET/icon_${t}x${t}@2x.png" >/dev/null 2>&1
done
iconutil -c icns "$ICONSET" -o "$APP/Contents/Resources/applet.icns" 2>/dev/null || echo "(Icône par défaut : conversion impossible.)"
# Les versions récentes de macOS prennent l'icône dans Assets.car : on le retire pour garder la nôtre
rm -f "$APP/Contents/Resources/Assets.car"
/usr/libexec/PlistBuddy -c "Delete :CFBundleIconName" "$APP/Contents/Info.plist" 2>/dev/null
/usr/libexec/PlistBuddy -c "Set :CFBundleIconFile applet" "$APP/Contents/Info.plist" 2>/dev/null || /usr/libexec/PlistBuddy -c "Add :CFBundleIconFile string applet" "$APP/Contents/Info.plist" 2>/dev/null
rm -rf "$TMP"
# Signature locale (obligatoire après avoir changé l'icône, sinon macOS refuse d'ouvrir l'app sans rien dire)
codesign --force --deep -s - "$APP" >/dev/null 2>&1
xattr -dr com.apple.quarantine "$APP" 2>/dev/null
# Icône posée aussi comme « icône personnalisée » (comme un copier-coller dans Lire les informations) :
# c'est elle que le Dock affiche, même quand macOS ignore l'icône interne de l'app.
ICONE_PNG="$RACINE/mac/icone.png" APP_CHEMIN="$APP" osascript -l JavaScript -e '
ObjC.import("AppKit");
const env = $.NSProcessInfo.processInfo.environment;
const img = $.NSImage.alloc.initWithContentsOfFile(env.objectForKey("ICONE_PNG"));
$.NSWorkspace.sharedWorkspace.setIconForFileOptions(img, env.objectForKey("APP_CHEMIN"), 0);' >/dev/null 2>&1 || echo "(Icône personnalisée impossible à poser.)"
touch "$APP"
/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister -f "$APP" >/dev/null 2>&1

URL_APP="file://${APP// /%20}/"
# Ajout au Dock. Une ancienne entrée est retirée puis remise, sinon le Dock garde l'ancienne image.
touch "$APP"
DOCK_PLIST="$(mktemp -t dock).plist"
if defaults export com.apple.dock "$DOCK_PLIST" 2>/dev/null; then
  PB=/usr/libexec/PlistBuddy; i=0; retire=0
  while u=$($PB -c "Print :persistent-apps:$i:tile-data:file-data:_CFURLString" "$DOCK_PLIST" 2>/dev/null) || $PB -c "Print :persistent-apps:$i" "$DOCK_PLIST" >/dev/null 2>&1; do
    if [[ "$u" == *"Scan%20ta%20ville.app"* ]] && $PB -c "Delete :persistent-apps:$i" "$DOCK_PLIST"; then retire=1; else i=$((i + 1)); fi
  done
  [ "$retire" = 1 ] && defaults import com.apple.dock "$DOCK_PLIST"
fi
rm -f "$DOCK_PLIST"
if defaults read com.apple.dock persistent-apps 2>/dev/null | grep -q "Scan%20ta%20ville.app"; then
  echo "L'icône est déjà dans le Dock."
else
  defaults write com.apple.dock persistent-apps -array-add "<dict><key>tile-data</key><dict><key>file-data</key><dict><key>_CFURLString</key><string>$URL_APP</string><key>_CFURLStringType</key><integer>15</integer></dict></dict></dict>"
  echo "Icône ajoutée au Dock."
fi
killall Dock

echo
echo "============================================================"
echo " C'est prêt. Clique sur l'icône Scan ta ville du Dock :"
echo " l'application se met à jour toute seule puis s'ouvre"
echo " dans le navigateur, sans fenêtre de Terminal."
echo " Elle est aussi dans le Launchpad et dans Spotlight."
echo " Au premier clic, si macOS demande l'accès au dossier"
echo " Documents, clique sur « Autoriser »."
echo "============================================================"
pause_fin
