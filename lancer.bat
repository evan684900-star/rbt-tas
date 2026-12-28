@echo off
cd /d "%~dp0"
title RBT-TAS
if exist ".venv\pret.txt" goto lancer

set PY=
for %%V in (3.13 3.12 3.14 3.11) do (
  if not defined PY py -%%V -c "" >nul 2>&1 && set PY=py -%%V
)
if not defined PY (
  echo Python est introuvable. Installe Python 3.13 depuis https://www.python.org/downloads/
  echo puis relance ce fichier.
  pause
  exit /b 1
)
echo Premiere installation : quelques minutes, le temps d'un gouter...
%PY% -m venv .venv || goto erreur
".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto erreur
echo ok> ".venv\pret.txt"

:lancer
".venv\Scripts\python.exe" main.py
if errorlevel 1 goto erreur
exit /b 0

:erreur
echo.
echo Oups, quelque chose a coince. Copie le message ci-dessus et envoie-le a Claude.
pause
exit /b 1
