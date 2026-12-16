@echo off
setlocal
cd /d "%~dp0"
title Assistant ecran

rem Anaconda a besoin de ce dossier pour tkinter et ssl
set "CONDA_DLL_SEARCH_MODIFICATION_ENABLE=1"
if exist "%USERPROFILE%\anaconda3\Library\bin" set "PATH=%PATH%;%USERPROFILE%\anaconda3\Library\bin"

if exist ".venv\installe.txt" goto lancer

echo Premiere installation, quelques minutes...
echo.
set "TEST=import sys,tkinter,ssl,venv; sys.exit(sys.version_info[:2]<(3,9))"
set "PY=py -3"
%PY% -c "%TEST%" >nul 2>nul
if not errorlevel 1 goto installer
set "PY=python"
%PY% -c "%TEST%" >nul 2>nul
if not errorlevel 1 goto installer
set PY="%USERPROFILE%\anaconda3\python.exe"
%PY% -c "%TEST%" >nul 2>nul
if not errorlevel 1 goto installer
echo Python 3.9 ou plus est introuvable.
echo Installe-le depuis https://www.python.org/downloads/ puis relance ce fichier.
pause
exit /b 1

:installer
%PY% -m venv .venv
if errorlevel 1 goto echec
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements.txt
if errorlevel 1 goto echec
".venv\Scripts\python.exe" -c "import tkinter,mss,numpy,PIL,requests,pyaudiowpatch,faster_whisper,webview"
if errorlevel 1 goto echec
echo ok> ".venv\installe.txt"

where ollama >nul 2>nul
if errorlevel 1 goto sansollama
echo.
rem modele choisi selon la memoire de la carte graphique (voir carte.py)
".venv\Scripts\python.exe" carte.py
for /f "delims=" %%m in ('call ".venv\Scripts\python.exe" carte.py --modele') do set "MODELE=%%m"
echo.
echo Modele conseille pour ta carte : %MODELE% (gratuit, quelques Go).
choice /c ON /m "Le telecharger maintenant (O = oui, N = non)"
if errorlevel 2 goto lancer
ollama pull %MODELE%
goto lancer

:sansollama
echo.
echo Ollama est introuvable : installe-le depuis https://ollama.com/download
echo puis relance ce fichier.
pause
exit /b 1

:lancer
rem fenetre HTML (app_web.py) ; sans pywebview elle relance l'ancienne fenetre tkinter (app.py)
start "" ".venv\Scripts\pythonw.exe" app_web.py
exit /b 0

:echec
echo.
echo L'installation a echoue. Copie le message ci-dessus et envoie-le moi.
pause
exit /b 1
