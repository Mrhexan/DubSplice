"""Liegt der Ton einer Quelle neben ihrem eigenen Bild?

Zwei Scheiben desselben Films können verschieden synchron sein. Wie weit, zeigt der Vergleich: Der Versatz gemeinsamer Geräusche und der Versatz
der Bilder müssten gleich sein. Welche der beiden falsch liegt, zeigt jede für sich: An vielen Kameraschnitten wechselt auch der Klang."""
import numpy as np

from . import video as VID
from .track import SR

APART = 0.12            # s: ab hier fällt es auf
CLEAR = 3.5             # so weit muss der Klangwechsel an den Schnitten aus dem Zufall ragen
FINE = 0.09             # s: so nah am Schnitt gilt eine Quelle als richtig
WIN, HOP = 256, 80      # Abtastwerte bei 8 kHz: 32 ms Fenster alle 10 ms


def difference(plan, vE, vG):
    """Um wie viel später als ihr Bild der Ton der zweiten Quelle kommt, gemessen an der ersten (s), oder None.
    Es zählen nur Stücke, deren Versatz am Ton gemessen ist und deren Bewegung im Bild klar passt."""
    got = []
    for p in plan:
        if (p.get("n_anchor") or 0) < 3 or p["end"] - p["start"] < 4:
            continue
        for a, b, d, c in VID.track_offset(vE, vG, p["start"], p["end"], p["d_fine"]):
            if c >= 0.4 and b - a >= 2:
                got.append((p["d_fine"] - d + vG.moved, b - a))
    if len(got) < 8 or sum(w for _, w in got) < 60:
        return None
    x, w = np.array(sorted(got)).T
    q = lambda f: float(x[min(len(x) - 1, np.searchsorted(np.cumsum(w), f * w.sum()))])
    return q(0.5) if q(0.75) - q(0.25) < 0.25 else None


def _change(x):
    """Wie stark sich der Klang alle 10 ms ändert: Mittel über 0,15 s davor gegen danach, in Frequenzbändern"""
    n = (len(x) - WIN) // HOP
    ed = np.unique(np.geomspace(2, WIN // 2, 25).astype(int))
    out = np.empty((n, len(ed) - 1), np.float32)
    w = np.hanning(WIN).astype(np.float32)
    for i in range(0, n, 20000):
        k = np.arange(i, min(n, i + 20000))
        c = np.cumsum(np.pad(np.abs(np.fft.rfft(x[k[:, None] * HOP + np.arange(WIN)] * w, axis=1)) ** 2, ((0, 0), (1, 0))), axis=1)
        out[k] = np.log(c[:, ed[1:]] - c[:, ed[:-1]] + 1e-6)
    s = np.cumsum(np.vstack([np.zeros((1, out.shape[1])), out.astype(np.float64)]), axis=0)
    d, i = np.zeros(n), np.arange(15, n - 15)
    d[i] = np.abs(s[i + 15] - 2 * s[i] + s[i - 15]).mean(1) / 15
    return d


def own(x, cuts, reach=0.6):
    """(Klang wechselt so viele Sekunden nach dem Bildschnitt, wie deutlich) für eine Quelle. x: Ton 8 kHz, cuts: Schnitte in dessen Zeit"""
    if len(x) < 60 * SR:
        return 0.0, 0.0
    d = _change(np.asarray(x, np.float32))
    k = np.round(np.asarray(cuts) * SR / HOP - WIN / HOP / 2).astype(int)
    far = 150
    k = k[(k > far) & (k < len(d) - far)]
    if len(k) < 100:
        return 0.0, 0.0
    lag = np.arange(-far, far + 1)
    c = np.convolve(np.minimum(d[k[:, None] + lag], np.percentile(d, 97)).mean(0), np.ones(5) / 5, "same")[3:-3]
    lag = lag[3:-3] * HOP / SR
    z = (c - np.median(c)) / (1.4826 * np.median(np.abs(c - np.median(c))) + 1e-12)
    near = np.where(np.abs(lag) <= reach, z, -9)
    i = int(near.argmax())
    return float(lag[i]), float(z[i]) if z[i] >= z.max() - 1e-9 else 0.0


def check(res, sound):
    """dict(apart=Unterschied in s, wrong=0 Referenz, 1 anzupassende, None unklar) oder None, wenn beide gleich synchron sind"""
    vE, vG = res.get("vE"), res.get("vG")
    if vE is None or vG is None or sound is None:
        return None
    d = difference(res["plan"], vE, vG)
    if d is None or abs(d) < APART:
        return None
    (a, za), (b, zb) = own(sound[0], vE.cuts), own(sound[1], np.asarray(vG.cuts) - vG.moved)
    wrong = None
    if min(za, zb) >= CLEAR and (b - a) * d > 0 and abs(b - a) > 0.5 * abs(d):          # beide klar, und sie erklären den Unterschied
        wrong = 1 if abs(a) <= FINE < abs(b) else 0 if abs(b) <= FINE < abs(a) else None
    return dict(apart=d, wrong=wrong, own=[a, b], sure=[za, zb])
