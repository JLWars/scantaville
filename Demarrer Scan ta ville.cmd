@echo off
setlocal EnableExtensions EnableDelayedExpansion
chcp 65001 >nul
title Scan ta ville
cd /d "%~dp0"

rem ---- 1. Environnement deja installe : on l'utilise directement
if exist ".venv\Scripts\python.exe" if exist ".venv\installe.ok" goto lancer

rem ---- 2. Recherche de Python 3.10 ou plus recent
set "PY="
call :essayer py -3
if not defined PY call :essayer python
if not defined PY call :essayer python3
if not defined PY for /d %%D in ("%LOCALAPPDATA%\Programs\Python\Python3*") do if not defined PY call :essayer "%%~fD\python.exe"
if not defined PY for /d %%D in ("%LOCALAPPDATA%\Python\pythoncore-3*") do if not defined PY call :essayer "%%~fD\python.exe"
if not defined PY for /d %%D in ("%ProgramFiles%\Python3*") do if not defined PY call :essayer "%%~fD\python.exe"
if not defined PY for /d %%D in ("C:\Python3*") do if not defined PY call :essayer "%%~fD\python.exe"
if not defined PY goto sanspython
echo Python trouve : !PY!

rem ---- 3. Installation (premiere fois seulement)
if not exist ".venv\Scripts\python.exe" (
  echo Premiere installation : creation de l'environnement, quelques minutes...
  !PY! -m venv .venv
)
if not exist ".venv\Scripts\python.exe" goto echecvenv
".venv\Scripts\python.exe" -m pip install --upgrade pip >nul 2>nul
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto echecpip
echo Installation du navigateur d'analyse Chromium, environ 150 Mo...
".venv\Scripts\python.exe" -m playwright install chromium
echo ok> ".venv\installe.ok"

:lancer
".venv\Scripts\python.exe" -m scantaville
echo.
echo Scan ta ville est arrete. Tu peux fermer cette fenetre.
pause
exit /b 0

rem ---- Teste une commande Python : la retient si c'est Python 3.10 ou plus
:essayer
%* -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul
if not errorlevel 1 set "PY=%*"
exit /b 0

:sanspython
echo.
echo ============================================================
echo  Python 3.10 ou plus recent est introuvable sur ce PC.
echo.
echo  1. Telecharge Python : https://www.python.org/downloads/
echo  2. Lance l'installateur et COCHE en bas de la premiere
echo     fenetre : "Add python.exe to PATH".
echo     Si Python est deja installe, relance l'installateur,
echo     choisis "Modify", puis coche "Add Python to environment
echo     variables" a l'ecran suivant.
echo  3. Relance ce fichier : clic droit, puis "Ouvrir".
echo ============================================================
pause
exit /b 1

:echecvenv
echo.
echo Impossible de creer l'environnement Python dans ce dossier.
echo Deplace le dossier ScanTaVille dans Documents puis relance.
pause
exit /b 1

:echecpip
echo.
echo L'installation des modules a echoue. Verifie la connexion Internet puis relance.
echo En cas de nouvel echec, envoie une capture de cette fenetre.
pause
exit /b 1
