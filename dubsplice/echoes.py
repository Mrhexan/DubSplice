"""Läuft ein Stück der neuen Spur zweimal kurz nacheinander? Springt der Ton an einem Schnitt zurück, hört man eine Silbe doppelt oder wie ein Echo.

Gesucht wird in der fertigen Spur allein: Eine Stimme wiederholt sich nie auf die Schwingung genau, eine Kopie schon. Musik im Takt tut es manchmal,
sie wiederholt sich dann aber auch im Originalton."""
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from . import control as CT, ff

SR = 8000
LAG = (0.09, 1.5)               # s: Abstand der Wiederholung. Näher beieinander hört man keinen zweiten Einsatz
WIN, HOP = 0.16, 0.04           # s
ALIKE, CLEAR = 0.6, 1.6         # so ähnlich muss das Stück sich selbst sein, und so viel deutlicher als bei jedem anderen Abstand


def whiten(x):
    """Alle Tonhöhen gleich laut: Sonst ähnelt jeder gehaltene Vokal sich selbst"""
    n, w = 512, np.hanning(513)[:-1].astype(np.float32)
    if len(x) < 2 * n:
        return np.zeros(len(x), np.float32)
    f, out = np.fft.rfftfreq(n, 1 / SR), np.zeros(len(x) + n, np.float32)
    count, kern = (len(x) - n) // 256 + 1, np.ones(9) / 9
    for i in range(0, count, 4096):
        k = np.arange(i, min(count, i + 4096))
        S = np.fft.rfft(np.stack([x[j * 256:j * 256 + n] for j in k]) * w, axis=1)
        pad = np.pad(np.abs(S), ((0, 0), (4, 4)), "edge")
        c = np.cumsum(np.concatenate([np.zeros((len(k), 1)), pad], 1), 1)
        S /= (c[:, 9:] - c[:, :-9]) * kern[0] + 1e-4
        S[:, (f < 200) | (f > 3400)] = 0
        y = np.fft.irfft(S, n, axis=1).astype(np.float32)
        for r in (0, 1):
            z = y[r::2]
            if len(z):
                a = (k[0] + r) * 256
                out[a:a + z.size] += z.reshape(-1)
    return out[:len(x)]


def _own(X, t, q):
    """Wie ähnlich ist sich dieselbe Stelle des Originals bei diesem Abstand?"""
    n, best = int(WIN * SR), 0.0
    for u in np.arange(t - 0.1, t + 0.14, 0.02):
        i = int(u * SR)
        if i < 0 or i + int((q + 0.006) * SR) + n > len(X):
            continue
        a, lo = X[i:i + n], i + int((q - 0.006) * SR)
        b = np.lib.stride_tricks.sliding_window_view(X[lo:lo + n + int(0.012 * SR)], n)
        best = max(best, float(((b @ a) / (np.sqrt((b * b).sum(1) * (a * a).sum()) + 1e-6)).max()))
    return best


def find(D, O, pD):
    """[(Beginn des ersten Mals, Abstand)] der Stellen, an denen in D gesprochen wird und ein Stück zweimal läuft. O: Original, None geht auch"""
    n, M, lo, N = int(WIN * SR), int(LAG[1] * SR), int(LAG[0] * SR), 1 << 14
    if len(D) < 4 * M or pD is None:
        return []
    X = whiten(D)
    talk = np.convolve(np.asarray(pD) > 0.5, np.ones(9), "same") > 3
    ts = np.arange(0, len(X) - M - n, int(HOP * SR))
    at = np.minimum((ts / SR * CT.HZ).astype(int), len(talk) - 1)
    ts = ts[talk[at]]
    power = np.concatenate([[0.0], np.cumsum(X.astype(np.float64) ** 2)])

    def block(I):
        if ff.CANCEL.is_set():
            raise ff.Cancelled()
        a, b = np.stack([X[i:i + n] for i in I]), np.stack([X[i:i + M + n] for i in I])
        c = np.fft.irfft(np.fft.rfft(b, N) * np.conj(np.fft.rfft(a, N)), N)[:, :M + 1]
        lev = np.stack([power[i + n:i + n + M + 1] - power[i:i + M + 1] for i in I])
        c = c / (np.sqrt((a * a).sum(1))[:, None] * np.sqrt(np.maximum(lev, 0)) + 1e-3)
        c[:, :lo] = 0
        m = c.argmax(1)
        v = c[np.arange(len(I)), m]
        out = []
        for r in np.flatnonzero(v > ALIKE):
            row = c[r].copy()
            row[max(0, m[r] - 40):m[r] + 41] = 0
            if v[r] > CLEAR * row.max():
                out.append((float(I[r] / SR), float(m[r] / SR), float(v[r])))
        return out
    with ThreadPoolExecutor(6) as ex:
        hits = [x for y in ex.map(block, [ts[i:i + 128] for i in range(0, len(ts), 128)]) for x in y]
    groups = []
    for x in hits:
        if groups and x[0] - groups[-1][-1][0] < 0.3 and abs(x[1] - groups[-1][-1][1]) < 0.002:
            groups[-1].append(x)
        else:
            groups.append([x])
    groups = [g for g in groups if len(g) >= 2]
    if not groups:
        return []
    XO = whiten(O) if O is not None else None
    out = []
    for g in groups:
        t, q, v = max(g, key=lambda x: x[2])
        if XO is None or _own(XO, t, q) < 0.5 * v:
            out.append((round(g[0][0], 2), round(q, 3)))
    return out
