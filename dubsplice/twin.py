"""Tonquelle ohne Bild: Liegt daneben dieselbe Aufnahme mit Bild? Mit Bild ordnet DubSplice deutlich sicherer zu."""
import difflib
import os
import re
import subprocess

import numpy as np

from . import ff
from .library import VIDEO_EXT

SR, PIECE, REACH = 4000, 12.0, 3.0      # Hz, s je Probe, so weit darf der Ton in der Videodatei verschoben liegen
SAME, MOST, LOOK = 0.8, 8, 400          # ab dieser Übereinstimmung dieselbe Aufnahme, so viele Dateien prüfen, so viele Namen ansehen


def _ear(path, rel, t, secs):
    p = subprocess.run([ff.FFMPEG, "-v", "error", "-nostdin", "-ss", f"{max(0.0, t):.3f}", "-t", f"{secs:.3f}", "-i", path, "-map", f"0:a:{rel}", "-ac", "1", "-ar", str(SR), "-f", "s16le", "pipe:1"],
                       capture_output=True, check=False, timeout=40, **ff._POPEN_KW)
    return np.frombuffer(p.stdout[:len(p.stdout) // 2 * 2], "<i2").astype(np.float32)


def alike(x, y):
    """Wie gut kommt die Probe x irgendwo in y vor? 0 bis 1"""
    if len(x) < SR or len(y) < len(x) or x.std() < 20:
        return 0.0
    x = x - x.mean()
    n = 1 << int(np.ceil(np.log2(len(x) + len(y))))
    c = np.fft.irfft(np.fft.rfft(y, n) * np.conj(np.fft.rfft(x, n)), n)[:len(y) - len(x) + 1]
    s, q = np.cumsum(np.concatenate([[0.0], y.astype(np.float64)])), np.cumsum(np.concatenate([[0.0], y.astype(np.float64) ** 2]))
    m = len(x)
    power = np.maximum(q[m:] - q[:-m] - (s[m:] - s[:-m]) ** 2 / m, 1.0)
    return float(np.max(c / np.sqrt(power * float((x.astype(np.float64) ** 2).sum()))))


def candidates(path):
    """Videodateien im selben Ordner, einen darunter und einen darüber, ähnliche Namen zuerst"""
    top, out = os.path.dirname(os.path.abspath(path)), []
    plain = lambda p: re.sub(r"[^a-z0-9]+", " ", os.path.splitext(os.path.basename(p))[0].lower())
    try:
        near = [top, *(e.path for e in os.scandir(top) if e.is_dir() and not e.name.startswith((".", "_"))), os.path.dirname(top)]
    except OSError:
        return []
    for d in near[:40]:
        try:
            out += [e.path for e in os.scandir(d) if e.is_file() and os.path.splitext(e.name)[1].lower() in VIDEO_EXT and not e.name.startswith(".") and e.path != os.path.abspath(path)]
        except OSError:
            continue
        if len(out) > LOOK:
            break
    return sorted(out[:LOOK], key=lambda p: -difflib.SequenceMatcher(None, plain(p), plain(path)).ratio())


def find(path, rel=0):
    """Dieselbe Aufnahme mit Bild: dict(path, name, track) oder None. Verglichen wird der Ton selbst, Name und Länge allein könnten täuschen"""
    try:
        me = ff.probe(path)
    except (RuntimeError, OSError, ValueError):
        return None
    dur = me.get("duration") or 0
    if me["video"] or dur < 60:
        return None
    at = [dur * k for k in (0.3, 0.55)]
    mine, tried = None, 0
    for p in candidates(path):
        try:
            x = ff.probe(p)
            if not x["video"] or not x["audio"] or abs((x.get("duration") or 0) - dur) > max(5.0, 0.01 * dur):
                continue
            tried += 1
            if tried > MOST:
                return None
            mine = mine or [_ear(path, rel, t, PIECE) for t in at]
            for a in x["audio"][:4]:
                if all(alike(m, _ear(p, a["rel"], t - REACH, PIECE + 2 * REACH)) >= SAME for m, t in zip(mine, at)):
                    return dict(path=p, name=os.path.basename(p), track=a["rel"])
        except (RuntimeError, OSError, ValueError, subprocess.SubprocessError):
            continue
    return None
