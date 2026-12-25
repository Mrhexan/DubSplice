"""Programmstart: die Browser-Oberfläche, mit --window das frühere Programmfenster (es bekommt keine neuen Funktionen mehr)."""
import os
import subprocess
import sys


def main():
    from . import branding
    args = sys.argv[1:]
    if "--window" in args:
        return window()
    if "--browser" not in args:             # ohne Konsole: Das Programm ist unsichtbar und muss sich selbst beenden, wenn es niemand mehr braucht
        args += ["--browser", "--idle-end"]
        if branding.M.MAC and branding.frozen():
            # Die App startet den Dienst und endet sofort. Bliebe sie offen, täte ein zweiter Doppelklick nichts.
            subprocess.Popen([sys.executable, *args], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            return None
    from .webapp import main as web
    return web(args)


def window():
    """Das frühere Programmfenster: erst das Ladefenster (leichte Module), dann das Hauptfenster"""
    from . import branding
    branding.enable_crash_log()          # zuerst: harte Abstürze landen in absturz.log
    branding.windows_app_id()
    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:      # noqa: BLE001
            pass
    from . import splash

    def make_app():
        from .gui import App
        app = App()
        app.withdraw()                  # erst zeigen, wenn das Ladefenster fertig ist
        return app
    if branding.M.MAC:
        # Kein Ladefenster: Cmd+Q und das Dock-Symbol hängen auf dem Mac am ersten Tk-Fenster des Programms.
        # Das wäre das Ladefenster, und das ist danach geschlossen.
        app = make_app()
    else:
        app = splash.start(make_app)
    app.deiconify()
    app.update_idletasks()
    branding.set_native_icon(app)       # Windows-Icon, sobald das Fenster wirklich da ist
    app.lift()
    try:
        app.focus_force()
    except Exception:                   # noqa: BLE001
        pass
    app.mainloop()
