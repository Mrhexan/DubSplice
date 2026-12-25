@echo off
chcp 65001 >nul
rem DubSplice im Browser benutzen. Laeuft nur auf diesem Rechner.
cd /d "%~dp0"
title DubSplice im Browser
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" DubSplice.pyw --browser
    if errorlevel 1 pause
    exit /b
)
if exist "DubSplice.exe" (
    start "" "DubSplice.exe" --browser
    exit /b 0
)
echo DubSplice ist noch nicht eingerichtet. Bitte zuerst DubSplice_starten.bat ausfuehren.
pause
