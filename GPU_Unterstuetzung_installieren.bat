@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
title DubSplice - GPU-Unterstuetzung
rem Installiert die NVIDIA-CUDA-Bibliotheken (cuBLAS + cuDNN, ca. 1 GB) in die DubSplice-Umgebung,
rem damit die Spracherkennung auf der Grafikkarte laufen kann.
rem Voraussetzung: NVIDIA-Grafikkarte mit aktuellem Treiber (AMD/Intel werden nicht unterstuetzt).
if not exist ".venv\Scripts\python.exe" (
    echo Bitte zuerst DubSplice_starten.bat einmal ausfuehren.
    pause
    exit /b 1
)
where nvidia-smi >nul 2>nul && nvidia-smi -L
echo.
echo CUDA-Bibliotheken werden installiert (ca. 1 GB) ...
".venv\Scripts\python.exe" -m pip install nvidia-cublas-cu12 "nvidia-cudnn-cu12>=9,<10" || goto err
rem Für die EXE-Version: CUDA-DLLs zusätzlich in "dist\DubSplice\cuda" kopieren
if exist "dist\DubSplice" (
    if not exist "dist\DubSplice\cuda" mkdir "dist\DubSplice\cuda"
    for /d %%D in (".venv\Lib\site-packages\nvidia\*") do (
        if exist "%%D\bin" copy /Y "%%D\bin\*.dll" "dist\DubSplice\cuda\" >nul
    )
    echo CUDA-Bibliotheken auch fuer die EXE-Version bereitgestellt.
)
echo.
".venv\Scripts\python.exe" -c "import sys; sys.path.insert(0, '.'); from dubsync import speech; print(speech.gpu_info()[1])"
echo.
echo Fertig. In DubSplice unter "Sprache & Untertitel" bei "Rechnen auf" die NVIDIA-Grafikkarte waehlen.
echo (Bei AMD/Intel ist diese Installation nicht noetig - dort "Vulkan" waehlen.)
pause
exit /b 0
:err
echo Installation fehlgeschlagen.
pause
exit /b 1
