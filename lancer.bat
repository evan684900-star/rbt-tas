@echo off
cd /d "%~dp0"
title RBT-TAS
rem Tout le bloc est lu d'un coup : la mise a jour peut remplacer ce fichier sans le casser.
rem Pas de chemin complet dedans : un dossier "rbt-tas (1)" fermerait la parenthese.
if not defined RBT_MAJ if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" robot\maj.py
  if errorlevel 10 (
    set RBT_MAJ=1
    start "RBT-TAS" cmd /c lancer.bat
    exit /b 0
  )
)
fc /b requirements.txt ".venv\pret.txt" >nul 2>&1 && goto lancer
if exist ".venv\Scripts\python.exe" goto installer

set PY=
for %%V in (3.13 3.12 3.14 3.11) do (
  if not defined PY py -%%V -c "" >nul 2>&1 && set PY=py -%%V
)
if not defined PY (
  echo Il me faut Python 3.13, meme si tu as deja une version plus recente : https://www.python.org/downloads/
  echo puis relance ce fichier.
  pause
  exit /b 1
)
echo Premiere installation : quelques minutes, le temps d'un gouter...
%PY% -m venv .venv || goto erreur

:installer
echo J'installe ce qu'il me faut...
".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto erreur
copy /y requirements.txt ".venv\pret.txt" >nul

:lancer
".venv\Scripts\python.exe" main.py
if errorlevel 1 goto erreur
exit /b 0

:erreur
echo.
echo Oups, quelque chose a coince. Copie le message ci-dessus et envoie-le a Claude.
pause
exit /b 1
