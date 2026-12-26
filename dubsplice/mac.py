"""Was nur macOS betrifft, an einer Stelle. Auf anderen Systemen ist MAC False."""
import os
import subprocess
import sys

MAC = sys.platform == "darwin"

# Programme aus Homebrew/MacPorts: Aus dem Finder gestartete Apps haben diese Ordner nicht im PATH.
TOOL_DIRS = ("/opt/homebrew/bin", "/usr/local/bin", "/opt/local/bin") if MAC else ()

_WORDS = (("DubSplice_starten.bat", "DubSplice_starten.command"), ("ffmpeg.exe", "ffmpeg"), ("ffprobe.exe", "ffprobe"), ("ffmpeg\\bin", "ffmpeg/bin"))


def t(text):
    """Dateinamen in Texten an macOS anpassen."""
    if MAC:
        for a, b in _WORDS:
            text = text.replace(a, b)
    return text


def chip():
    try:
        return subprocess.run(["/usr/sbin/sysctl", "-n", "machdep.cpu.brand_string"], capture_output=True,
                              text=True, timeout=5, check=False).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def support_dir():
    return os.path.expanduser("~/Library/Application Support")
