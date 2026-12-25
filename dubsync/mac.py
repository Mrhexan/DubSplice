"""Alles, was nur macOS betrifft, an einer Stelle: Tasten, Texte, Meldungen, Menü, Darstellung.

Auf anderen Systemen ist MAC False und die Funktionen tun nichts bzw. geben den Text unverändert zurück."""
import os
import subprocess
import sys

MAC = sys.platform == "darwin"

FONT, MONO = "Helvetica Neue", "Menlo"
CMD = "Command" if MAC else "Control"                    # Taste für Tastenkürzel (Tk-Name)
# Rechte Maustaste: Tk zählt sie auf dem Mac als Taste 2 (ab Tk 9 wie überall als 3); Ctrl+Klick zählt auch.
RIGHT_CLICK = ("<Button-2>", "<Button-3>", "<Control-Button-1>") if MAC else ("<Button-3>",)
# Programme aus Homebrew/MacPorts: Aus dem Finder gestartete Apps haben diese Ordner nicht im PATH.
TOOL_DIRS = ("/opt/homebrew/bin", "/usr/local/bin", "/opt/local/bin") if MAC else ()

_WORDS = (("DubSplice_starten.bat", "DubSplice_starten.command"), ("ffmpeg.exe", "ffmpeg"), ("ffprobe.exe", "ffprobe"),
          ("ffmpeg\\bin", "ffmpeg/bin"), ("In die Taskleiste", "Ins Dock"), ("Strg", "Cmd"), ("Alt ", "Option "),
          ("(Alt)", "(Option)"), ("Wie Windows", "Wie macOS"))


def t(text):
    """Texte der Oberfläche an macOS anpassen (Tasten- und Dateinamen)."""
    if MAC:
        for a, b in _WORDS:
            text = text.replace(a, b)
    return text


def acc(key):
    """Tastenkürzel für Menüs: acc("X") -> „Strg+X“ bzw. ⌘X."""
    return f"Command-{key}" if MAC else f"Strg+{key}"


def pt(size):
    """Schriftgröße: macOS rechnet mit 72 statt 96 Punkten je Zoll – gleiche Zahl wäre dort zu klein."""
    return round(size * 1.3) if MAC else size


def fit(win, w, h):
    """Fenstergröße setzen, aber nicht größer als der Bildschirm (Menüleiste und Dock abgezogen)."""
    if MAC:
        w = min(w, win.winfo_screenwidth() - 20)
        h = min(h, win.winfo_screenheight() - 130)
    win.geometry(f"{w}x{h}")


def notify(title, msg):
    """Mitteilung von macOS. Die Texte gehen als Argumente hinein, nicht als Skript."""
    if not MAC:
        return False
    try:
        subprocess.Popen(["/usr/bin/osascript", "-e", "on run a", "-e",
                          "display notification (item 2 of a) with title (item 1 of a)", "-e", "end run",
                          title, msg], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except OSError:
        return False


def bounce(win):
    """Dock-Symbol hüpfen lassen."""
    try:
        win.attributes("-notify", True)
    except Exception:          # noqa: BLE001
        pass


def system_dark():
    try:
        p = subprocess.run(["/usr/bin/defaults", "read", "-g", "AppleInterfaceStyle"],
                           capture_output=True, text=True, timeout=5, check=False)
        return p.stdout.strip() == "Dark"
    except (OSError, subprocess.SubprocessError):
        return False


def title_bar(win, dark):
    try:
        win.tk.call("::tk::unsupported::MacWindowStyle", "appearance", win._w, "darkaqua" if dark else "aqua")
    except Exception:          # noqa: BLE001 – ältere Tk-Version
        pass


def install_app_menu(root, on_quit, on_about, on_reopen):
    """Cmd+Q, „Über …“ und Klick aufs Dock-Symbol. Ohne das beendet Cmd+Q das Programm sofort – ohne
    Rückfrage bei laufendem Auftrag und ohne die Einstellungen zu speichern."""
    if not MAC:
        return
    root.createcommand("::tk::mac::Quit", on_quit)
    root.createcommand("tkAboutDialog", on_about)
    root.createcommand("::tk::mac::ReopenApplication", on_reopen)


_player = None


def play_wav(path):
    global _player
    stop_wav()
    _player = subprocess.Popen(["/usr/bin/afplay", path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return True


def stop_wav():
    global _player
    p, _player = _player, None
    if p is not None and p.poll() is None:
        p.terminate()
        p.wait()


def chip():
    try:
        return subprocess.run(["/usr/sbin/sysctl", "-n", "machdep.cpu.brand_string"], capture_output=True,
                              text=True, timeout=5, check=False).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def support_dir():
    return os.path.expanduser("~/Library/Application Support")
