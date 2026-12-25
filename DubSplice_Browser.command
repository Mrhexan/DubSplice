#!/bin/bash
# DubSplice im Browser benutzen (Doppelklick im Finder). Läuft nur auf diesem Rechner.
cd "$(dirname "$0")" || exit 1
./DubSplice_starten.command --nur-einrichten || exit 1
exec .venv/bin/python DubSplice.pyw --browser "$@"
