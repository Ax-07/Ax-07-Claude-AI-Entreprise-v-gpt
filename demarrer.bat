@echo off
chcp 65001 >nul
cd /d "%~dp0"
title AI Enterprise Studio
rem Avec --auto (démarrage avec Windows), le navigateur ne s'ouvre pas : une notification préviendra si besoin.
rem Code 75 : arret volontaire pour la sauvegarde native du jour, executee moteur arrete avant la relance.
set OPTIONS=
if "%1"=="--auto" set OPTIONS=--sans-navigateur
set AI_STUDIO_LANCEUR=1
echo Demarrage du moteur AI Enterprise Studio et du tableau de bord (Ctrl+C pour arreter)...
python -m ai_studio run --tableau %OPTIONS%
:boucle
if %ERRORLEVEL% EQU 75 goto maintenance
echo Le moteur s'est arrete. Redemarrage dans 30 secondes (fermer la fenetre pour annuler)...
timeout /t 30
python -m ai_studio run --tableau --sans-navigateur
goto boucle
:maintenance
echo Sauvegarde native du jour (moteur arrete)...
python -m ai_studio maintenance-native
python -m ai_studio run --tableau --sans-navigateur
goto boucle
