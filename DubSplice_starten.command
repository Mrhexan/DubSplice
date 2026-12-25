#!/bin/bash
# DubSplice auf dem Mac einrichten und starten (Doppelklick im Finder).
# Mit "--nur-einrichten" wird nur eingerichtet, mit "--window" öffnet sich das frühere Programmfenster.
cd "$(dirname "$0")" || exit 1
VPY=".venv/bin/python"
export PATH="$PATH:/opt/homebrew/bin:/usr/local/bin"

ende() { echo; echo "$1"; [ -t 0 ] && read -r -p "Weiter mit der Eingabetaste ... " _; exit 1; }
frage() { [ -t 0 ] || return 1; read -r -p "$1 [j/N] " a; [[ "$a" == [jJ]* ]]; }
passt() { "$1" -c 'import sys, tkinter; sys.exit(not ((3,11) <= sys.version_info[:2] <= (3,13) and tkinter.TkVersion >= 8.6))' >/dev/null 2>&1; }
python_suchen() {
    PY=""
    local v d
    for v in 3.12 3.13 3.11; do
        for d in "/Library/Frameworks/Python.framework/Versions/$v/bin" /opt/homebrew/bin /usr/local/bin; do
            if [ -x "$d/python$v" ] && passt "$d/python$v"; then PY="$d/python$v"; return 0; fi
        done
    done
    return 1
}

# ---- Python-Umgebung ----
if [ -e .venv ] && ! passt "$VPY"; then
    echo "Die Python-Umgebung (.venv) passt nicht mehr und wird neu angelegt ..."
    rm -rf .venv
fi
if [ ! -e .venv ]; then
    if ! python_suchen && command -v brew >/dev/null; then
        echo "Kein passendes Python (3.11 bis 3.13 mit Tk) gefunden."
        frage "Python 3.12 jetzt mit Homebrew installieren?" && brew install python@3.12 python-tk@3.12
        python_suchen
    fi
    [ -n "$PY" ] || ende "Bitte Python 3.12 von https://www.python.org/downloads/macos/ installieren und erneut starten."
    echo "Verwende Python: $PY"
    echo "Einmalige Einrichtung, bitte warten ..."
    "$PY" -m venv .venv || ende "Die Python-Umgebung konnte nicht angelegt werden."
fi
if ! "$VPY" -c "import numpy, sounddevice, PIL" >/dev/null 2>&1; then
    "$VPY" -m pip install -r requirements.txt || ende "Die Pakete konnten nicht installiert werden."
fi

# ---- Spracherkennung und Übersetzung (optional) ----
if [ ! -e .venv/sprache_fehlgeschlagen.txt ] && ! "$VPY" -c "import faster_whisper, sentencepiece" >/dev/null 2>&1; then
    echo "Spracherkennung wird installiert (einmalig) ..."
    if ! "$VPY" -m pip install -r requirements-sprache.txt; then
        echo "Hinweis: Das hat nicht geklappt. DubSplice läuft trotzdem, nur ohne Untertitel-Erstellung"
        echo "und mit einfacher Pausenerkennung."
        echo fehlgeschlagen > .venv/sprache_fehlgeschlagen.txt
    fi
fi

# ---- ffmpeg ----
ffmpeg_da() { { [ -x ffmpeg/bin/ffmpeg ] && [ -x ffmpeg/bin/ffprobe ]; } || { command -v ffmpeg && command -v ffprobe; } >/dev/null; }
if ! ffmpeg_da; then
    echo "ffmpeg fehlt noch."
    command -v brew >/dev/null && frage "ffmpeg jetzt mit Homebrew installieren?" && brew install ffmpeg
    ffmpeg_da || ende "Bitte ffmpeg installieren (mit Homebrew von https://brew.sh: brew install ffmpeg) und erneut starten."
fi

[ "$1" = "--nur-einrichten" ] && exit 0
nohup "$VPY" DubSplice.pyw "$@" >/dev/null 2>&1 &
echo "DubSplice öffnet sich im Browser. Dieses Fenster kann geschlossen werden."
