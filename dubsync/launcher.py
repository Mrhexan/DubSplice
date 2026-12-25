"""Programmstart: öffnet die Browser-Oberfläche."""
import subprocess
import sys


def main():
    from . import branding
    args = sys.argv[1:]
    if "--browser" not in args:             # ohne Konsole: Das Programm ist unsichtbar und muss sich selbst beenden, wenn es niemand mehr braucht
        args += ["--browser", "--idle-end"]
        if branding.M.MAC and branding.frozen():
            # Die App startet den Dienst und endet sofort. Bliebe sie offen, täte ein zweiter Doppelklick nichts.
            subprocess.Popen([sys.executable, *args], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            return None
    from .webapp import main as web
    return web(args)
