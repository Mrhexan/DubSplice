@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
title DubSplice - Einrichtung
set "PYVER=3.12.10"
set "PYURL=https://www.python.org/ftp/python/%PYVER%/python-%PYVER%-amd64.exe"
set "VPY=.venv\Scripts\python.exe"

rem ---- Aus einer älteren DubSplice-Version übernehmen (spart erneute Downloads) ----
for %%N in (ffmpeg modelle) do (
    if not exist "%%N" (
        for /d %%D in ("..\DubSplice*") do (
            if not exist "%%N" if exist "%%~fD\%%N" if /i not "%%~fD\"=="%~dp0" (
                echo Uebernehme Ordner %%N aus %%~nxD ...
                xcopy /E /I /Y /Q "%%~fD\%%N" "%%N" >nul
            )
        )
    )
)

rem ---- Python-Umgebung --------------------------------------------------------
rem Eine vorhandene Umgebung mit nicht passender Python-Version (z. B. 3.14) wird neu angelegt.
if exist "%VPY%" (
    "%VPY%" -c "import sys; sys.exit(0 if (3,11) <= sys.version_info[:2] <= (3,13) else 1)" >nul 2>nul
    if errorlevel 1 (
        echo Die vorhandene Python-Umgebung nutzt eine nicht passende Python-Version.
        echo Sie wird mit einer passenden Python-Version neu eingerichtet ...
        rmdir /s /q ".venv"
    )
)
if exist "%VPY%" goto venv_ok

call :python_suchen
if not defined PY call :python_laden
if not defined PY goto nopy
echo Verwende Python: %PY%
echo Einmalige Einrichtung, bitte warten ...
%PY% -m venv .venv || goto err
"%VPY%" -m pip install --upgrade pip >nul
"%VPY%" -m pip install -r requirements.txt || goto err

:venv_ok
"%VPY%" -c "import numpy, PIL, truststore, winrt.windows.media.ocr" >nul 2>nul || (
    echo Fehlende Pakete werden nachinstalliert ...
    "%VPY%" -m pip install -r requirements.txt || goto err
)

rem ---- Spracherkennung (Whisper) + Übersetzung ---------------------------------
"%VPY%" -c "import faster_whisper, sentencepiece" >nul 2>nul && goto sprache_ok
if exist ".venv\sprache_fehlgeschlagen.txt" goto sprache_ok
echo.
echo Spracherkennung wird installiert (einmalig, ca. 200 MB) ...
"%VPY%" -m pip install -r requirements-sprache.txt
if errorlevel 1 (
    echo Hinweis: Spracherkennung konnte nicht installiert werden. DubSplice laeuft trotzdem,
    echo nur ohne Untertitel-Erstellung und mit einfacher Pausenerkennung.
    echo fehlgeschlagen> ".venv\sprache_fehlgeschlagen.txt"
    pause
)
:sprache_ok

rem ---- ffmpeg ------------------------------------------------------------------
if exist "ffmpeg\bin\ffmpeg.exe" goto ffmpeg_ok
where ffmpeg >nul 2>nul && where ffprobe >nul 2>nul && goto ffmpeg_ok
echo.
echo ffmpeg wird heruntergeladen (ca. 100 MB, nur beim ersten Mal):
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\ffmpeg_laden.ps1" -Ziel "%~dp0."
if not exist "ffmpeg\bin\ffmpeg.exe" (
    echo Zweiter Versuch ohne Fortschrittsanzeige ...
    powershell -NoProfile -ExecutionPolicy Bypass -Command ^
      "$ErrorActionPreference='Stop'; $ProgressPreference='SilentlyContinue';" ^
      "Invoke-WebRequest 'https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip' -OutFile 'ffmpeg_dl.zip';" ^
      "Expand-Archive 'ffmpeg_dl.zip' -DestinationPath 'ffmpeg_tmp' -Force;" ^
      "$d = Get-ChildItem 'ffmpeg_tmp' -Directory | Select-Object -First 1;" ^
      "New-Item -ItemType Directory -Force 'ffmpeg\bin' | Out-Null;" ^
      "Copy-Item (Join-Path $d.FullName 'bin\*') 'ffmpeg\bin' -Force;" ^
      "Remove-Item 'ffmpeg_dl.zip','ffmpeg_tmp' -Recurse -Force"
)
if not exist "ffmpeg\bin\ffmpeg.exe" (
    echo.
    echo ffmpeg konnte nicht automatisch geladen werden.
    echo Bitte ffmpeg von https://www.gyan.dev/ffmpeg/builds/ laden und
    echo ffmpeg.exe + ffprobe.exe in den Ordner "%~dp0ffmpeg\bin" kopieren.
    pause
    exit /b 1
)
:ffmpeg_ok

:run
start "" ".venv\Scripts\pythonw.exe" "%~dp0DubSplice.pyw"
exit /b 0


rem ============================================================================
rem  Unterprogramme
rem ============================================================================

:python_suchen
rem bevorzugt die eigene Kopie im DubSplice-Ordner, dann installiertes 3.12 / 3.11 / 3.13
set "PY="
if exist "%~dp0python\python.exe" (
    "%~dp0python\python.exe" -c "import ssl" >nul 2>nul && set PY="%~dp0python\python.exe"
)
if defined PY exit /b 0
for %%V in (3.12 3.11 3.13) do (
    if not defined PY (py -%%V -c "import ssl" >nul 2>nul && set "PY=py -%%V")
)
if defined PY exit /b 0
where python >nul 2>nul || exit /b 0
python -c "import sys; sys.exit(0 if (3,11) <= sys.version_info[:2] <= (3,13) else 1)" >nul 2>nul && set "PY=python"
exit /b 0

:python_laden
echo.
echo Es wurde kein passendes Python (3.11 - 3.13) gefunden.
echo Python %PYVER% wird jetzt heruntergeladen (ca. 26 MB, nur beim ersten Mal)
echo und nur in den DubSplice-Ordner installiert (keine Aenderung am System-Python):
if not exist "python_setup.exe" (
    powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\laden.ps1" -Url "%PYURL%" -Datei "%~dp0python_setup.exe"
)
if not exist "python_setup.exe" (
    echo Python konnte nicht heruntergeladen werden.
    exit /b 1
)
echo Python wird installiert, bitte warten ...
start "" /wait "%~dp0python_setup.exe" /quiet InstallAllUsers=0 TargetDir="%~dp0python" Include_launcher=0 InstallLauncherAllUsers=0 PrependPath=0 Shortcuts=0 AssociateFiles=0 Include_test=0 Include_doc=0 Include_dev=0 Include_tcltk=0 Include_pip=1
if not exist "%~dp0python\python.exe" (
    echo Die Python-Installation ist fehlgeschlagen.
    exit /b 1
)
set PY="%~dp0python\python.exe"
echo Python %PYVER% ist eingerichtet.
exit /b 0

:nopy
echo.
echo Python konnte weder gefunden noch automatisch eingerichtet werden.
echo Bitte Python 3.12 von https://www.python.org/downloads/ installieren
echo (beim Installieren "Add python.exe to PATH" anhaken)
echo und dieses Skript danach erneut starten.
pause
exit /b 1

:err
echo.
echo Bei der Einrichtung ist ein Fehler aufgetreten (siehe oben).
pause
exit /b 1
