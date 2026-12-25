"""Name, Icon und Bilder von DubSplice an einer Stelle."""
import os
import sys

from . import mac as M
from .version import VERSION

APP = "DubSplice"                    # Name überall im Programm
APP_FULL = "DubSplice"             # im Fenster „Über DubSplice“, dort steht auch, worauf es aufbaut
DATA_NAME = "DubSync by MoMoH"     # Ordnername für Einstellungen – der alte Name bleibt, sonst wären Verlauf und Profile weg
APP_ID = "MrHexan.DubSplice"           # Windows: eigenes Taskleisten-Symbol statt des Python-Symbols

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
    """Ordner für Einstellungen, Lern-Daten und Absturz-Protokoll (%APPDATA%\\DubSync by MoMoH,
    auf dem Mac ~/Library/Application Support/DubSync by MoMoH)."""
    own = None if os.environ.get("APPDATA") and os.name != "nt" else portable_dir()
    if own:
        return own
    base = os.environ.get("APPDATA") or (M.support_dir() if M.MAC else os.path.expanduser("~/.config"))
    return os.path.join(base, DATA_NAME)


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
                          f"Python {sys.version.split()[0]}, {'EXE' if frozen() else 'Python-Fassung'}\n\n")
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


def title(extra=""):
    return f"{APP} {VERSION}" + (f" – {extra}" if extra else "")


def windows_app_id():
    """Damit Windows das DubSplice-Icon in der Taskleiste zeigt (auch beim Start über pythonw)."""
    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
        except Exception:      # noqa: BLE001
            pass


def _log(msg):
    try:
        from . import ff
        ff.dbg(f"[Icon] {msg}")
    except Exception:          # noqa: BLE001
        pass


_native_handles = []           # Windows-Icon-Handles am Leben halten


def set_icon(win):
    """Fenster- und Taskleisten-Icon setzen – auf drei Wegen, damit es sicher klappt:
    1. Tk mit einer ICO-Datei nur aus Bitmaps (default=True: gilt auch für alle späteren Unterfenster)
    2. Tk mit PNG-Bildern (die Bilder hängen am Fenster selbst)
    3. Windows direkt (WM_SETICON) – liest jede ICO-Datei, unabhängig von Tk"""
    if os.name == "nt":
        try:
            win.iconbitmap(default=res("icon_tk.ico"))
        except Exception as e:         # noqa: BLE001
            _log(f"iconbitmap: {e}")
    try:
        import tkinter as tk
        imgs = [tk.PhotoImage(master=win, file=res(f)) for f in
                ("icon_256.png", "icon_48.png", "icon_32.png", "icon_16.png") if os.path.exists(res(f))]
        if imgs:
            win._dubsync_icons = imgs          # am Fenster festhalten (nicht global zwischenspeichern)
            win.iconphoto(True, *imgs)
    except Exception as e:             # noqa: BLE001
        _log(f"iconphoto: {e}")
    if os.name == "nt":
        for ms in (50, 600):           # nach dem Erscheinen des Fensters (und zur Sicherheit noch einmal)
            try:
                win.after(ms, lambda w=win: set_native_icon(w))
            except Exception:          # noqa: BLE001
                pass


def set_native_icon(win):
    """Icon direkt über Windows setzen (Titelleiste: klein, Taskleiste/Alt+Tab: groß)."""
    if os.name != "nt":
        return
    try:
        import ctypes
        from ctypes import wintypes
        u = ctypes.windll.user32
        u.LoadImageW.restype = wintypes.HANDLE
        u.LoadImageW.argtypes = [wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT, ctypes.c_int, ctypes.c_int,
                                 wintypes.UINT]
        u.SendMessageW.restype = ctypes.c_ssize_t
        u.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, ctypes.c_size_t, ctypes.c_ssize_t]
        u.GetParent.restype = wintypes.HWND
        u.GetParent.argtypes = [wintypes.HWND]
        try:
            hwnd = int(win.wm_frame(), 16)
        except Exception:              # noqa: BLE001
            hwnd = 0
        if not hwnd:
            hwnd = u.GetParent(win.winfo_id()) or win.winfo_id()
        path = res("icon.ico")
        small = u.LoadImageW(None, path, 1, u.GetSystemMetrics(49), u.GetSystemMetrics(50), 0x10)   # SM_CXSMICON
        big = u.LoadImageW(None, path, 1, max(48, u.GetSystemMetrics(11)), max(48, u.GetSystemMetrics(12)), 0x10)
        if not small and not big:
            _log(f"LoadImageW fehlgeschlagen ({ctypes.GetLastError()}) für {path}")
            return
        _native_handles.extend(h for h in (small, big) if h)
        if small:
            u.SendMessageW(hwnd, 0x80, 0, small)      # WM_SETICON, ICON_SMALL
        if big:
            u.SendMessageW(hwnd, 0x80, 1, big)        # WM_SETICON, ICON_BIG
    except Exception as e:             # noqa: BLE001
        _log(f"WM_SETICON: {e}")


def flash_taskbar(win, times=5):
    """Taskleisten-Knopf orange blinken lassen (Windows), z. B. wenn ein Auftrag fertig ist."""
    if M.MAC:
        M.bounce(win)
        return
    if os.name != "nt":
        return
    try:
        import ctypes
        from ctypes import wintypes

        class FLASHWINFO(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.UINT), ("hwnd", wintypes.HWND), ("dwFlags", wintypes.DWORD),
                        ("uCount", wintypes.UINT), ("dwTimeout", wintypes.DWORD)]
        hwnd = ctypes.windll.user32.GetParent(win.winfo_id()) or win.winfo_id()
        fi = FLASHWINFO(ctypes.sizeof(FLASHWINFO), hwnd, 0x3 | 0xC, times, 0)   # ALL | TIMERNOFG
        ctypes.windll.user32.FlashWindowEx(ctypes.byref(fi))
    except Exception:          # noqa: BLE001
        pass


def frozen():
    return bool(getattr(sys, "frozen", False))
