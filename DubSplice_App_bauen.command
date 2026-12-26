#!/bin/bash
# Baut eine eigenständige DubSplice.app (Ergebnis: dist/DubSplice.app). ffmpeg kommt weiterhin von Homebrew.
cd "$(dirname "$0")" || exit 1
./DubSplice_starten.command $([ -n "$CI" ] && echo --nur-pakete || echo --nur-einrichten) || exit 1
VPY=.venv/bin/python
"$VPY" -m pip install -q pyinstaller || exit 1
mkdir -p build && printf '{"system": "mac", "arch": "%s", "commit": "%s", "time": %s}\n' "$(uname -m)" "$(git rev-parse HEAD)" "$(git log -1 --format=%ct)" > build/paket.json
# shellcheck disable=SC2046
"$VPY" -m PyInstaller --noconfirm --windowed --exclude-module tkinter --name DubSplice --osx-bundle-identifier io.github.mrhexan.dubsplice \
    --icon "$PWD/dubsplice/res/icon_256.png" --add-data "$PWD/dubsplice/res:dubsplice/res" --add-data "$PWD/dubsplice/web:dubsplice/web" \
    --add-data "$PWD/build/paket.json:dubsplice/res" --add-data "$PWD/LIESMICH.txt:." --add-data "$PWD/DRITTANBIETER.txt:." --add-data "$PWD/LICENSE:." \
    --distpath dist --workpath build --specpath build $("$VPY" tools/exe_pakete.py) DubSplice.pyw || exit 1
echo
echo "Fertig: $PWD/dist/DubSplice.app"
echo "Die App kann in den Ordner „Programme“ gezogen werden."
