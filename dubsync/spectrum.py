"""Spektrogramm: Frequenzen über die Zeit als Bild. Schnitte, Rauschen, Brummen und fehlende Höhen sieht man darin oft schneller, als man sie hört."""
import io
import subprocess

import numpy as np

from . import ff

DEEP = 75.0             # dB von hell bis dunkel
# Farbstufen von leise nach laut
STOPS = np.array([(10, 14, 20), (28, 40, 92), (120, 38, 120), (214, 74, 70), (248, 176, 62), (255, 250, 214)], float)


def picture(x, sr, w, h, top=None):
    """x: Mono oder (n, C) -> uint8-Bild (h, w, 3). Unten tief, oben hoch; die Achse ist halb logarithmisch, damit Stimmen Platz haben."""
    x = np.asarray(x, np.float32)
    if x.ndim == 2:
        x = x.mean(1) if np.abs(x.sum(1)).mean() > 0.3 * np.abs(x).sum(1).mean() else x[:, 0]
    w, h, n = max(2, int(w)), max(2, int(h)), 1024 if sr <= 24000 else 2048
    if len(x) < n:
        return np.full((h, w, 3), STOPS[0], np.uint8)
    at = np.linspace(0, len(x) - n, w).astype(int)
    S = np.abs(np.fft.rfft(np.lib.stride_tricks.sliding_window_view(x, n)[at] * np.hanning(n).astype(np.float32), axis=1))
    top = min(top or 12000.0, sr / 2)
    f = 60 * ((top / 60 + 1) ** np.linspace(0, 1, h) - 1) * 0.6 + np.linspace(0, top, h) * 0.4         # Zeilen des Bildes, unten nach oben
    k = np.clip(f / (sr / n), 0, S.shape[1] - 1.001)
    i = k.astype(int)
    v = S[:, i] * (1 - (k - i)) + S[:, i + 1] * (k - i)
    db = 20 * np.log10(v + 1e-6)
    q = np.clip((db - (np.percentile(db, 99.7) - DEEP)) / DEEP, 0, 1)
    p = q * (len(STOPS) - 1)
    j = np.minimum(p.astype(int), len(STOPS) - 2)
    c = STOPS[j] + (STOPS[j + 1] - STOPS[j]) * (p - j)[..., None]
    return c.transpose(1, 0, 2)[::-1].astype(np.uint8)


def png(path, rel, t, length=10.0, w=900, h=220):
    """Spektrogramm einer Stelle einer Datei als PNG."""
    from PIL import Image
    r = subprocess.run([ff.FFMPEG, "-v", "error", "-nostdin", "-ss", f"{max(0.0, t):.3f}", "-t", f"{length:.2f}", "-i", path, "-map", f"0:a:{int(rel)}", "-vn", "-sn", "-dn", "-ac", "1",
                        "-ar", "44100", "-f", "f32le", "pipe:1"], capture_output=True, check=False, timeout=60, **ff._POPEN_KW)
    b = io.BytesIO()
    Image.fromarray(picture(np.frombuffer(r.stdout, np.float32), 44100, w, h, 18000)).save(b, "PNG")
    return b.getvalue()
