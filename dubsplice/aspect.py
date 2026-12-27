"""Bildformat: Zeigt eine der beiden Fassungen das Bild gestreckt? Und das Seitenverhältnis berichtigen, ohne das Bild neu zu kodieren.

Mancher Sender kennzeichnet einen 4:3-Film als 16:9, dann ist alles in die Breite gezogen. Am Seitenverhältnis allein sieht man das nicht: Ein echtes Breitbild
ist gegenüber der Vollbild-Fassung oben und unten beschnitten. Deshalb werden dieselben Bilder beider Fassungen übereinandergelegt."""
import os
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction

import numpy as np

from . import ff

W, H = 96, 72
SHAPES = ("4:3", "16:9", "1.66:1", "1.85:1", "2.35:1", "2.39:1")
_MPEG2 = {Fraction(4, 3): "4/3", Fraction(16, 9): "16/9"}


def value(text):
    """„4:3“ oder „1.85:1“ als Bruch"""
    m = re.fullmatch(r"\s*(\d+(?:[.,]\d+)?)\s*[:/]\s*(\d+(?:[.,]\d+)?)\s*", str(text or ""))
    f = Fraction(m[1].replace(",", ".")) / Fraction(m[2].replace(",", ".")) if m and float(m[2].replace(",", ".")) else None
    if not f or not 1 <= f <= 3:
        raise ValueError("Das Bildformat muss eine Angabe wie 4:3 oder 16:9 sein.")
    return f


def args(video, shape):
    """Angaben für ffmpeg beim Kopieren: Das Verhältnis steht danach in der Datei und, wo es geht, auch im Bildstrom, denn manche Player nehmen nur den."""
    f, out = value(shape), []
    sar = f * Fraction(int(video["height"]), int(video["width"]))
    if video["codec"] == "mpeg2video" and f in _MPEG2:
        out = ["-bsf:v:0", f"mpeg2_metadata=display_aspect_ratio={_MPEG2[f]}"]
    elif video["codec"] in ("h264", "hevc"):
        s = sar.limit_denominator(255)
        out = ["-bsf:v:0", f"{video['codec']}_metadata=sample_aspect_ratio={s.numerator}/{s.denominator}"]
    return [*out, "-aspect:v:0", f"{f.numerator}:{f.denominator}"]


def fix(path, shape, out=None, progress=None):
    """Fertigen Film mit anderem Seitenverhältnis daneben schreiben, alles andere unverändert. Rückgabe: Pfad"""
    info = ff.probe(path)
    if not info["video"]:
        raise ValueError("Diese Datei hat kein Bild.")
    more = args(info["video"][0], shape)
    stem, ext = os.path.splitext(path)
    out = out or f"{stem} ({shape.replace(':', '-')}){ext}"
    if os.path.exists(out):
        raise ValueError(f"„{os.path.basename(out)}“ gibt es schon.")
    tmp = out + ".teil" + ext
    try:
        ff.run_progress([ff.FFMPEG, "-v", "error", "-nostdin", "-y", "-i", path, "-map", "0", "-c", "copy", *more, *(["-default_mode", "infer_no_subs"] if ext.lower() == ".mkv" else []), tmp], info["duration"], progress or (lambda f: None))
        os.replace(tmp, out)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    return out


def _grab(path, t):
    r = subprocess.run([ff.FFMPEG, "-v", "error", "-nostdin", "-ss", f"{max(0.0, t):.3f}", "-i", path, "-map", "0:V:0", "-frames:v", "1", "-vf", f"yadif=deint=interlaced,scale={W}:{H}:flags=area,format=gray", "-f", "rawvideo", "pipe:1"],
                       capture_output=True, check=False, **ff._POPEN_KW)
    return np.frombuffer(r.stdout, np.uint8).reshape(H, W).astype(np.float32) if len(r.stdout) == W * H else None


def _part(x, s, at, upright):
    """Ausschnitt mit dem Anteil s der Höhe (oder Breite), wieder auf die volle Größe gebracht"""
    n = H if upright else W
    pos = (np.arange(n) + 0.5) * s + at * n * (1 - s) - 0.5
    i = np.clip(np.floor(pos).astype(int), 0, n - 2)
    w = np.clip(pos - i, 0, 1).astype(np.float32)
    return x[i] * (1 - w)[:, None] + x[i + 1] * w[:, None] if upright else x[:, i] * (1 - w) + x[:, i + 1] * w


def _alike(a, b):
    a, b = a[4:-4, 5:-5] - a[4:-4, 5:-5].mean(), b[4:-4, 5:-5] - b[4:-4, 5:-5].mean()
    return float((a * b).sum() / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-6))


def overlay(a, b, upright):
    """Welcher Anteil von b zeigt dasselbe wie a? (Anteil, Ähnlichkeit). 1: dasselbe Bild, 0,75: b ist im Vergleich um ein Viertel höher"""
    best = (1.0, _alike(a, b))
    for s in np.arange(0.66, 1.0, 0.03):
        for at in (0.2, 0.35, 0.5, 0.65, 0.8):
            c = _alike(a, _part(b, s, at, upright))
            if c > best[1]:
                best = (float(s), c)
    return best


def stretched(pairs_, ar_a, ar_b):
    """pairs_: gleiche Bilder beider Fassungen in ihrer gespeicherten Form. ar_a, ar_b: angezeigte Seitenverhältnisse.
    -> dict(stretched, n, share, same) oder None, wenn es sich nicht sagen lässt"""
    if min(ar_a, ar_b) * 1.12 > max(ar_a, ar_b):
        return None
    wide, tall = (0, 1) if ar_a > ar_b else (1, 0)
    got = []
    for p in pairs_:
        if any(x is None or x.std() < 12 for x in p):
            continue
        s, c = overlay(p[wide], p[tall], True)                       # das Breitbild ist ein Ausschnitt des höheren Bildes
        s2, c2 = overlay(p[tall], p[wide], False)                    # oder dem höheren fehlen die Seiten
        s, c = (s, c) if c >= c2 else (s2, c2)
        if c > 0.8:
            got.append(s)
    if len(got) < 4:
        return None
    share = float(np.median(got))
    need = min(ar_a, ar_b) / max(ar_a, ar_b)
    if share > (1 + need) / 2 + 0.05 and np.mean(np.array(got) > (1 + need) / 2) >= 0.8:
        return dict(stretched=True, n=len(got), share=share)
    return dict(stretched=False, n=len(got), share=share)


def look(en, de, segs, ratio, off_en, off_de, n=14):
    """Zwei Fassungen anhand der fertigen Zuordnung prüfen. en, de: Ergebnis von ff.probe"""
    if not en["video"] or not de["video"]:
        return None
    ar = [v["dar"] or v["width"] / v["height"] for v in (en["video"][0], de["video"][0])]
    if min(ar) * 1.12 > max(ar):
        return None
    long = sorted((s for s in segs if s["src"] == "de" and s["b"] - s["a"] > 12), key=lambda s: s["a"])
    if not long:
        return None
    total = sum(s["b"] - s["a"] - 6 for s in long)
    ts = []
    for k in range(n):
        x = (k + 0.5) / n * total
        for s in long:
            if x < s["b"] - s["a"] - 6:
                ts.append((s["a"] + 3 + x, s["d"]))
                break
            x -= s["b"] - s["a"] - 6
    r = float(ratio)
    with ThreadPoolExecutor(4) as ex:
        a = list(ex.map(lambda q: _grab(en["path"], q[0] + off_en), ts))
        b = list(ex.map(lambda q: _grab(de["path"], (q[0] + q[1]) / r + off_de), ts))
    r = stretched(list(zip(a, b)), *ar)
    return dict(r, ar=[round(x, 2) for x in ar]) if r else None
