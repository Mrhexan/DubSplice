"""Woher stammt eine Aufnahme? Vermutung nach dem Bild, wenn der Dateiname nichts sagt.

Ein Videorekorder schaltet am unteren Bildrand zwischen seinen Köpfen um: Die letzten Zeilen sind dort verschoben und passen nicht zum Bild
darüber. Außerdem fehlt ihm fast alle Schärfe in der Waagrechten. Ein Sender blendet sein Zeichen in eine Ecke. Eine DVD ist MPEG-2 in
Fernsehauflösung und dabei scharf. Die Grenzen sind an 48 Dateien gemessen. Im Zweifel gibt es keine Vermutung."""
from concurrent.futures import ThreadPoolExecutor
import subprocess

import numpy as np

from . import ff

SHOTS = 40
SOFT = -27.5                    # dB: so viel weniger Feines als Grobes hat nur ein Videoband (Netz und DVD: bis -25)
SWITCH, SWITCH_LOW = 0.2, 0.58  # so viel schlechter als weiter oben passen die letzten Zeilen, und so schlecht überhaupt
LOGO = 8                        # Zehntausendstel des Bildes: stehende Kanten in einer Ecke
SHARP = -22.0                   # dB: weicher als das ist auch eine DVD verdächtig, nur ein Band zu enthalten


def _shots(path, info):
    v, d = info["video"][0], info["duration"]
    w, h = int(v["width"]), int(v["height"])

    def one(k):
        r = subprocess.run([ff.FFMPEG, "-v", "error", "-nostdin", "-ss", f"{d * (0.06 + 0.88 * k / (SHOTS - 1)):.2f}", *ff.inp(path), "-map", "0:V:0", "-frames:v", "1",
                            "-vf", f"scale={w}:{h},format=gray", "-f", "rawvideo", "pipe:1"], capture_output=True, check=False, **ff._POPEN_KW).stdout
        return np.frombuffer(r, np.uint8).reshape(h, w).astype(np.float32) if len(r) == w * h else None
    with ThreadPoolExecutor(min(4, ff.cores())) as ex:
        return [x for x in ex.map(one, range(SHOTS)) if x is not None and x.std() > 12]


def measure(shots):
    """dict(fine, bottom, above, logo) aus den Einzelbildern, ohne schwarze Ränder. None, wenn zu wenig zu sehen ist"""
    if len(shots) < 10:
        return None
    x = np.stack(shots)
    top = x.max(0) > 40
    rows, cols = np.flatnonzero(top.mean(1) > 0.3), np.flatnonzero(top.mean(0) > 0.3)
    if len(rows) < 100 or len(cols) < 100:
        return None
    a = x[:, rows[0]:rows[-1] + 1, cols[0]:cols[-1] + 1]
    h, w = a.shape[1:]
    b = a[:, h // 5:-(h // 5)]
    p = (np.abs(np.fft.rfft((b - b.mean(2, keepdims=True)) * np.hanning(w), axis=2)) ** 2).mean((0, 1))
    f = np.arange(len(p)) / w
    level = lambda lo, hi: 10 * np.log10(p[(f > lo) & (f < hi)].mean() + 1e-9)

    def like(u, v):
        u, v = u - u.mean(), v - v.mean()
        return float((u * v).sum() / np.sqrt((u * u).sum() * (v * v).sum() + 1e-6))
    n = max(2, h // 60)
    pair = lambda i: float(np.median([like(g[-n * i:h - n * (i - 1)].mean(0), g[-n * (i + 3):-n * (i + 2)].mean(0)) for g in a]))
    still = np.percentile(np.abs(np.diff(a, axis=2)), 25, axis=0)
    y, z = h // 5, w // 4
    corners = [still[ys, zs][3:-3, 3:-3] for ys in (slice(0, y), slice(-y, None)) for zs in (slice(0, z), slice(-z, None))]
    return dict(fine=level(0.15, 0.25) - level(0.02, 0.05), bottom=pair(1), above=pair(8), logo=max(float((c > 9).sum()) for c in corners) * 1e4 / (h * w))


def judge(m, video):
    """(Quelle, Begründung). Quelle: VHS, TV, DVD oder leer"""
    if not m:
        return "", "Es war zu wenig vom Bild zu sehen."
    small = int(video["height"]) <= 576
    if m["logo"] >= LOGO:
        return ("TV" if small else "HDTV"), "In einer Ecke steht den ganzen Film über ein Senderzeichen."
    if small and m["bottom"] < SWITCH_LOW and m["above"] - m["bottom"] > SWITCH:
        return "VHS", "Die untersten Bildzeilen sind verschoben, wie beim Umschalten der Köpfe eines Videorekorders."
    if small and m["fine"] < SOFT:
        return "VHS", "Dem Bild fehlt die Schärfe in der Waagrechten, wie bei einem Videoband."
    if video.get("codec") == "mpeg2video" and small and int(video["width"]) in (704, 720) and m["fine"] > SHARP:
        return "DVD", "MPEG-2 in Fernsehauflösung, scharf und ohne Spuren eines Videobands."
    return "", "Das Bild verrät die Quelle nicht."


def guess(path):
    info = ff.probe(path)
    if not info["video"]:
        return "", "Diese Datei hat kein Bild."
    return judge(measure(_shots(path, info)), info["video"][0])
