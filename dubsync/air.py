"""Echte Höhen vom Original leihen.

Auf alten Bändern ist oberhalb von einigen Kilohertz nur noch Rauschen, dort hilft kein Aufhellen. Das Original hat diese Höhen, und Musik und Geräusche
sind in beiden Fassungen dieselben. Wo im Original niemand spricht und beide Spuren nachweislich dasselbe enthalten, kommen sie von dort dazu, so laut,
wie es zur Synchronspur passt. In Dialogen bleibt alles, wie es ist: Sonst zischten fremde S-Laute mit."""
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from . import control as CT, ff

SR8 = 8000
GRID = 0.25             # s: Raster der Verstärkung
WIN = 4.0               # s: so viel Ton wird je Rasterpunkt verglichen
ALIKE = 0.4             # so ähnlich muss der Verlauf der Lautstärke in den Mitten sein, damit es derselbe Ton ist (zufällig: unter 2 %)
EDGES = (400, 650, 1000, 1500, 2200, 3000)      # Hz: Bänder für diesen Vergleich, dort sind auch alte Bänder in Ordnung
SPEECH, ROOM = 0.3, 0.4 # ab dieser Sprechwahrscheinlichkeit bleibt es zu, auch so viele Sekunden davor und danach
LOWEST, HIGHEST = 6000.0, 11000.0       # Hz: Übergang nur in diesem Bereich, darunter hilft das Aufhellen und beides zusammen wäre zu viel
MORE = 2000.0           # Hz: So viel weiter muss das Original nach oben reichen, sonst lohnt es nicht
TAPS = 255


def reach(read, dur, sr=48000):
    """Bis zu welcher Frequenz enthält eine Spur mehr als ihr Rauschen? read(t, n) liefert mono-Ton. Hz oder None"""
    loud, calm = [], []
    f = np.fft.rfftfreq(2048, 1 / sr)
    for t in np.linspace(0.05, 0.93, 24) * dur:
        x = read(t, 6 * sr)
        k = len(x) // 2048
        if k < 40 or np.abs(x).max() < 1e-3:
            continue
        S = np.abs(np.fft.rfft(x[:k * 2048].reshape(k, 2048) * np.hanning(2048), axis=1)) ** 2
        o = np.argsort(S.sum(1))
        loud.append(S[o[-k // 4:]].mean(0))
        calm.append(S[o[:max(3, k // 10)]].mean(0))
    if len(loud) < 4:
        return None
    k = np.ones(9) / 9
    a, b = (10 * np.log10(np.convolve(np.median(x, 0), k, "same") + 1e-12) for x in (loud, calm))
    up = np.flatnonzero((a > b + 6) & (a > a[(f > 300) & (f < 3000)].mean() - 55) & (f < 0.45 * sr))
    return float(f[up[-1]]) if len(up) else None


def _course(x):
    """Lautstärke (log) je Band alle 10 ms. Die Wellenform selbst taugt nicht: Bänder schwanken, und die Mischungen sind verschieden."""
    n, f, w = max(0, (len(x) - 256) // 80), np.fft.rfftfreq(256, 1 / SR8), np.hanning(256)
    out = np.empty((n, len(EDGES) - 1), np.float32)
    for i in range(0, n, 50000):
        k = np.arange(i, min(n, i + 50000))
        P = np.abs(np.fft.rfft(x[k[:, None] * 80 + np.arange(256)] * w, axis=1)) ** 2
        for b, (lo, hi) in enumerate(zip(EDGES, EDGES[1:])):
            out[k, b] = np.log(P[:, (f >= lo) & (f < hi)].sum(1) + 1e-7)
    return out


def gains(E, G, segs, talk, dur):
    """Verstärkung der geliehenen Höhen je GRID Sekunden (0: keine). E, G: Original und Synchronspur (8 kHz, mono), talk: Sprechwahrscheinlichkeit im Original"""
    with ThreadPoolExecutor(2) as ex:
        e, g = ex.map(_course, (np.asarray(E, np.float32), np.asarray(G, np.float32)))
    n = int(WIN * 100)
    T = np.arange(0, dur, GRID)
    where = np.full(len(T), np.nan)
    for s in segs:
        if s["src"] == "de" and not s.get("room") and not s.get("alt"):
            where[(T >= s["a"]) & (T < s["b"])] = s["d"]
    r = int(np.ceil((ROOM + GRID / 2) * CT.HZ))
    busy = np.convolve(np.asarray(talk) > SPEECH, np.ones(2 * r + 1), "same") > 0

    def one(k):
        if np.isnan(where[k]) or busy[min(len(busy) - 1, int(T[k] * CT.HZ))]:
            return 0.0
        i = int((T[k] - WIN / 2) * 100)
        j = i + int(round(where[k] * 100))
        if i < 0 or j < 0 or i + n > len(e) or j + n > len(g):
            return 0.0
        a, b = e[i:i + n], g[j:j + n]
        x, y = a - a.mean(0), b - b.mean(0)
        if float(np.mean((x * y).sum(0) / (np.linalg.norm(x, axis=0) * np.linalg.norm(y, axis=0) + 1e-6))) < ALIKE:
            return 0.0
        m = slice(n // 2 - 50, n // 2 + 50)                                     # so laut wie die Synchronspur in den Mitten, gemessen über 1 s
        return float(np.clip(np.exp((b[m] - a[m]).mean() / 2), 0.1, 4.0))
    v = np.array([one(k) for k in range(len(T))])
    on = v > 0
    # nur zusammenhängende Stellen ab 1 s, sonst flackern die Höhen; darin die Lautstärke glätten, am Rand weich ein- und ausblenden
    out, i = np.zeros(len(v)), 0
    while i < len(v):
        if not on[i]:
            i += 1
            continue
        j = i
        while j < len(v) and on[j]:
            j += 1
        if (j - i) * GRID >= 1.0:
            x = v[i:j]
            x = np.array([np.median(x[max(0, k - 4):k + 5]) for k in range(len(x))])
            x[0] = x[-1] = 0.0
            out[i:j] = x
        i = j
    return out


class Air:
    """Geliehene Höhen zum Dazumischen"""

    def __init__(self, gain, fc, SR):
        self.gain, self.fc, self.SR, self.half = gain, fc, SR, TAPS // 2
        n = np.arange(TAPS) - self.half
        low = 2 * fc / SR * np.sinc(2 * fc / SR * n) * np.hanning(TAPS)
        h = -low / low.sum()
        h[self.half] += 1
        self.fir = h.astype(np.float32)

    @property
    def share(self):
        return float((self.gain > 0).mean())

    def take(self, stream, start, n):
        """n Werte ab Ausgabeposition start aus dem Original (stream), oder None, wenn dort nichts geliehen wird"""
        t = (start + np.arange(n)) / self.SR / GRID
        lo, hi = int(max(0, t[0])), int(min(len(self.gain), t[-1] + 2))
        if hi <= lo or not self.gain[lo:hi].any():
            return None
        g = np.interp(t, np.arange(len(self.gain)), self.gain, left=0, right=0).astype(np.float32)
        x = stream.read(start - self.half, n + 2 * self.half)
        return np.stack([np.convolve(x[:, c], self.fir, "valid") for c in range(x.shape[1])], 1).astype(np.float32) * g[:, None]


def plan(read_en, read_de, E, G, segs, talk, dur_en, dur_de, SR, log):
    """Air oder None, wenn es nichts zu leihen gibt. read_en/read_de(t, n): Ton bei 48 kHz, mono"""
    if talk is None:
        return None
    de, en = reach(read_de, dur_de), reach(read_en, dur_en)
    ff.dbg(f"[Höhen] Synchronspur bis {de} Hz, Original bis {en} Hz")
    if de is None or en is None or de > HIGHEST or en < max(de, LOWEST) + MORE:
        log("Höhen leihen: Das Original reicht nicht weiter hinauf als die Synchronspur, es bleibt alles, wie es ist.")
        return None
    a = Air(gains(E, G, segs, talk, dur_en), max(LOWEST, de), SR)
    if a.share < 0.01:
        log("Höhen leihen: Es fanden sich kaum Stellen ohne Sprache mit gleichem Ton, es bleibt alles, wie es ist.")
        return None
    log(f"Höhen oberhalb von {a.fc / 1000:.1f} kHz vom Original geliehen, an Stellen ohne Sprache: {a.share * 100:.0f} % des Films.")
    return a
