"""Hängt der Rechner am Strom? Unbekannt zählt als ja: Dann wird gerechnet wie immer."""
import glob
import os
import subprocess
import sys
import time

from . import ff


_LAST = [0.0, False]     # gefragt wird höchstens alle fünf Sekunden


def on_battery():
    if time.monotonic() - _LAST[0] > 5 or not _LAST[0]:
        _LAST[:] = time.monotonic(), _ask()
    return _LAST[1]


def _ask():
    try:
        if sys.platform == "darwin":
            r = subprocess.run(["/usr/bin/pmset", "-g", "batt"], capture_output=True, text=True, timeout=5, check=False)
            return "'Battery Power'" in r.stdout
        if os.name == "nt":
            import ctypes

            class Status(ctypes.Structure):
                _fields_ = [("line", ctypes.c_ubyte), ("flag", ctypes.c_ubyte), ("percent", ctypes.c_ubyte), ("saver", ctypes.c_ubyte), ("left", ctypes.c_ulong), ("full", ctypes.c_ulong)]
            s = Status()
            return bool(ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(s))) and s.line == 0
        lines = []
        for p in glob.glob("/sys/class/power_supply/*/online"):
            with open(p, encoding="ascii") as f:
                lines.append(f.read().strip())
        return bool(lines) and "1" not in lines
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        ff.dbg(f"[Strom] {type(e).__name__}: {e}")
        return False
