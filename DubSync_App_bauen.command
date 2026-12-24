#!/bin/bash
# Baut eine eigenständige DubSync.app (Ergebnis: dist/DubSync.app). ffmpeg kommt weiterhin von Homebrew.
cd "$(dirname "$0")" || exit 1
./DubSync_starten.command --nur-einrichten || exit 1
VPY=.venv/bin/python
"$VPY" -m pip install -q pyinstaller || exit 1
# shellcheck disable=SC2046
"$VPY" -m PyInstaller --noconfirm --windowed --name DubSync --osx-bundle-identifier de.momoh.dubsync \
    --icon "$PWD/dubsync/res/icon_256.png" --add-data "$PWD/dubsync/res:dubsync/res" --add-data "$PWD/dubsync/web:dubsync/web" \
    --add-data "$PWD/LIESMICH.txt:." --add-data "$PWD/DRITTANBIETER.txt:." --add-data "$PWD/LICENSE:." \
    --distpath dist --workpath build --specpath build $("$VPY" tools/exe_pakete.py) DubSync.pyw || exit 1
echo
echo "Fertig: $PWD/dist/DubSync.app"
echo "Die App kann in den Ordner „Programme“ gezogen werden."
