@echo off
chcp 65001 >nul
rem DubSync im Browser benutzen. Laeuft nur auf diesem Rechner.
cd /d "%~dp0"
title DubSync im Browser
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" DubSync.pyw --browser
    if errorlevel 1 pause
    exit /b
)
if exist "DubSync.exe" (
    start "" "DubSync.exe" --browser
    exit /b 0
)
echo DubSync ist noch nicht eingerichtet. Bitte zuerst DubSync_starten.bat ausfuehren.
pause
