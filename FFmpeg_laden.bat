@echo off
chcp 65001 >nul
cd /d "%~dp0"
title DubSplice - ffmpeg laden
echo DubSplice braucht ffmpeg. Es wird einmal geladen (rund 100 MB) und nur in diesen Ordner gelegt.
echo.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\ffmpeg_laden.ps1" -Ziel "%~dp0."
echo.
if exist "ffmpeg\bin\ffmpeg.exe" (echo Fertig. Starte jetzt DubSplice.exe) else (echo Das hat nicht geklappt. Lade ffmpeg von https://www.gyan.dev/ffmpeg/builds/ und lege ffmpeg.exe und ffprobe.exe in den Ordner ffmpeg\bin.)
if /i not "%~1"=="--ohne-pause" pause
