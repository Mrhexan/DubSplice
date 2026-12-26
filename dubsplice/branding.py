"""Name, Icon und Bilder von DubSplice an einer Stelle."""
import os
import sys

from . import mac as M
from .version import VERSION

DATA_NAME = "DubSplice"            # Ordnername für Einstellungen, Verlauf und Profile
OLD_DATA = "DubSync by MoMoH"      # so hieß er bis Ende 2026, er wird beim ersten Start umbenannt

RES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "res")


def portable_dir():
    """Ordner „DubSplice-Daten“ neben dem Programm, wenn es ihn gibt: Dann bleibt alles dort, zum Beispiel auf einem USB-Stick."""
    from . import ff
    p = os.path.dirname(sys.executable) if frozen() else ff.app_dir()
    if M.MAC and frozen():                      # im App-Paket: neben DubSplice.app
        p = os.path.dirname(os.path.dirname(os.path.dirname(p)))
    d = os.path.join(p, "DubSplice-Daten")
    return d if os.path.isdir(d) else None


def data_dir():
    """Ordner für Einstellungen, Lern-Daten und Absturz-Protokoll (%APPDATA%\\DubSplice,
    auf dem Mac ~/Library/Application Support/DubSplice)."""
    own = None if os.environ.get("APPDATA") and os.name != "nt" else portable_dir()
    if own:
        return own
    base = os.environ.get("APPDATA") or (M.support_dir() if M.MAC else os.path.expanduser("~/.config"))
    new, old = os.path.join(base, DATA_NAME), os.path.join(base, OLD_DATA)
    if not os.path.exists(new) and os.path.isdir(old):
        try:
            os.rename(old, new)
        except OSError:                         # noch von einem anderen Fenster benutzt: vorerst dort weiter, beim nächsten Start wieder
            return new if os.path.isdir(new) else old
    return new


def crash_log_path():
    return os.path.join(data_dir(), "absturz.log")


_crash_file = None


def enable_crash_log():
    """Schreibt bei einem harten Absturz (auch in Systembibliotheken) den genauen Ort aller Threads in
    absturz.log. Python-Fehler, die sonst niemand sieht (z. B. in Hintergrund-Threads), landen ebenfalls dort.
    Die Datei wird bei jedem Start neu begonnen; ist sie nach einem Absturz gefüllt, legt der Fehlerbericht
    sie bei."""
    global _crash_file
    import faulthandler
    import threading
    import time
    import traceback
    try:
        os.makedirs(data_dir(), exist_ok=True)
        path = crash_log_path()
        old = path + ".vorher"
        if os.path.exists(path) and os.path.getsize(path) > 200:      # letzten Absturz aufheben
            try:
                os.replace(path, old)
            except OSError:
                pass
        _crash_file = open(path, "w", encoding="utf-8", buffering=1)
        _crash_file.write(f"DubSplice {VERSION} – gestartet {time.strftime('%Y-%m-%d %H:%M:%S')}\n"
                          f"Python {sys.version.split()[0]}, {'fertiges Programm' if packaged() else 'Quelltext'}\n\n")
        faulthandler.enable(file=_crash_file, all_threads=True)
    except Exception:          # noqa: BLE001 – Protokoll ist Hilfe, kein Muss
        return

    def write(kind, et, ev, tb):
        try:
            _crash_file.write(f"\n[{time.strftime('%H:%M:%S')}] {kind}:\n")
            _crash_file.write("".join(traceback.format_exception(et, ev, tb)))
            _crash_file.flush()
        except Exception:      # noqa: BLE001
            pass

    prev = sys.excepthook

    def hook(et, ev, tb):
        write("Unbehandelter Fehler", et, ev, tb)
        if prev:
            prev(et, ev, tb)
    sys.excepthook = hook

    def thook(a):
        write(f"Fehler im Thread {getattr(a.thread, 'name', '?')}", a.exc_type, a.exc_value, a.exc_traceback)
    threading.excepthook = thook


def crash_logs():
    """Vorhandene Absturz-Protokolle mit Inhalt (für den Fehlerbericht)."""
    out = []
    for p in (crash_log_path() + ".vorher", crash_log_path()):
        try:
            if os.path.getsize(p) > 200:
                out.append(p)
        except OSError:
            pass
    return out


def res(name):
    return os.path.join(RES, name)


def frozen():
    return bool(getattr(sys, "frozen", False))


def packaged():
    """Fertiges Programm zum Herunterladen? Auf dem Mac die App, unter Windows der Ordner mit beigelegtem Python (tools/windows_paket.py)."""
    from . import ff
    return frozen() or os.path.isfile(os.path.join(ff.app_dir(), "paket.json"))
