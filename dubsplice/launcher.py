"""Programmstart: öffnet die Browser-Oberfläche."""
import subprocess
import sys


def main():
    from . import branding
    args = sys.argv[1:]
    if args[:1] == ["--mcp"]:               # ein KI-Programm startet DubSplice und spricht über Ein- und Ausgabe mit ihm
        from .mcp import main as mcp
        return sys.exit(mcp(args[1:]))
    if args[:1] == ["--swap"] and len(args) == 3:           # die neue Version nimmt den Platz der alten ein
        from .update import swap
        return swap(args[1], args[2])
    if "--browser" not in args:             # ohne Konsole: Das Programm ist unsichtbar und muss sich selbst beenden, wenn es niemand mehr braucht
        args += ["--browser", "--idle-end"]
        if branding.M.MAC and branding.frozen():
            # Die App startet den Dienst und endet sofort. Bliebe sie offen, täte ein zweiter Doppelklick nichts.
            subprocess.Popen([sys.executable, *args], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            return None
    from .webapp import main as web
    return web(args)
