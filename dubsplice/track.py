"""Versatz am Ton verfolgen, auch wenn er wandert.

Mitschnitte mit leicht falscher Bildrate (30 statt 29,97 Bilder/s) haben Ton, der gegenüber der Referenz gleichmäßig um
rund 1 ms je Sekunde davonläuft und alle ein, zwei Minuten zurückspringt. Einzelne Messpunkte finden darin keinen
gemeinsamen Wert. Hier werden viele schwache Messungen zusammen ausgewertet: Gesucht ist die Linie (gleichbleibende
Steigung, seltene Sprünge), die über die Zeit am besten zu allen Messungen passt (Viterbi).
"""
from concurrent.futures import ThreadPoolExecutor

import numpy as np

SR = 8000               # reicht: ausgewertet wird bis 3,8 kHz
WIN, HOP = 2.5, 1.25    # Messfenster und Abstand (s)
REACH = 0.6             # Suchbereich um den bekannten Versatz (s)
FLOOR = 1.5             # so viel Güte hat jeder Versatz auch zufällig
TOP = 8.0               # ein einzelnes Fenster zählt höchstens so viel
JUMP = 14.0             # Hürde für einen Sprung
STRONG = 6.0            # ab dieser Güte bestätigt ein Fenster die Linie eindeutig
CLEAR = 11.0            # ab hier genügen zwei Fenster: Zwischen zwei Schnitten bleiben oft nur zwei, drei Sekunden
SLOPES = np.concatenate([[0.0], np.arange(-1200, 1201, 100) * 1e-6])    # Steigungen, die probiert werden


def _curves(E, G, ts, d, reach=REACH):
    """Güte je Fenster und Versatz (Raster 1 ms): float32[Fenster, Versatz]."""
    with ThreadPoolExecutor(8) as ex:
        return np.stack(list(ex.map(_curve(E, G, d, reach), ts)))


def _curve(E, G, d, reach):
    """Funktion t -> Güte je Versatz für ein Fenster"""
    n_off = int(round(2 * reach * 1000)) + 1
    L, M = int(WIN * SR), int(reach * SR)
    N = 1 << int(np.ceil(np.log2(2 * L + 2 * M)))
    f = np.fft.rfftfreq(N, 1 / SR)
    band = (f >= 80) & (f <= 3800)
    k = SR // 20
    ramp = 0.5 - 0.5 * np.cos(np.pi * np.arange(k) / k)

    def spec(x):
        x = x - x.mean()
        x[:k] *= ramp
        x[-k:] *= ramp[::-1]
        return np.fft.rfft(x, N)

    def one(t):
        i, j = int(round(t * SR)), int(round((t + d) * SR)) - M
        if i < 0 or j < 0 or i + L > len(E) or j + L + 2 * M > len(G):
            return np.zeros(n_off, np.float32)
        e, g = E[i:i + L].astype(np.float64), G[j:j + L + 2 * M].astype(np.float64)
        if e.std() < 1e-4 or g.std() < 1e-4:
            return np.zeros(n_off, np.float32)
        X = spec(g) * np.conj(spec(e))
        cc = np.fft.irfft(np.where(band, X / (np.abs(X) + 1e-12), 0), N)[:2 * M + 1]
        cc = cc - np.median(cc)
        cc = cc / (1.4826 * np.median(np.abs(cc)) + 1e-12)
        p = SR // 1000                       # bester Wert je Millisekunde
        c = np.concatenate([np.full(p // 2, -9.0), cc, np.full(p, -9.0)])
        return c[:n_off * p].reshape(n_off, p).max(1).astype(np.float32)
    return one


def _shear(C, ts, slope):
    """Kurven so verschieben, dass eine Linie mit dieser Steigung waagrecht liegt."""
    if not slope:
        return C
    sh = np.round((ts - ts[0]) * slope * 1000).astype(int)
    n = C.shape[1]
    # Der Suchbereich ist begrenzt, die Linie wandert hinaus und springt zurück: im Kreis verschieben
    return np.stack([np.roll(c, -s % n) for c, s in zip(C, sh)])


def _path(C):
    """Beste Folge von Versätzen: (Summe, Index je Fenster). Bleiben ist frei, ±1 ms kostet wenig, Springen viel."""
    n = C.shape[1]
    S, back = C[0].copy(), np.zeros(C.shape, np.int32)
    here = np.arange(n)
    for i in range(1, len(C)):
        best, arg = S, here
        for o in (-1, 1):
            r = np.roll(S, o) - 0.4
            up = r > best
            best, arg = np.where(up, r, best), np.where(up, (here - o) % n, arg)
        m = int(np.argmax(S))
        up = S[m] - JUMP > best
        back[i] = np.where(up, m, arg)
        S = np.where(up, S[m] - JUMP, best) + C[i]
    p = np.empty(len(C), int)
    p[-1] = int(np.argmax(S))
    for i in range(len(C) - 1, 0, -1):
        p[i - 1] = back[i, p[i]]
    return float(S.max()), p


def _sums(C, ts, slopes):
    """_path(_shear(C, ts, s))[0] für alle Steigungen auf einmal: dieselben Rechenschritte, nur nebeneinander statt nacheinander"""
    n = C.shape[1]
    here = np.arange(n)
    sh = np.round((ts - ts[0])[:, None] * slopes[None, :] * 1000).astype(int)            # (Fenster, Steigung)
    S = np.stack([C[0][(here + s) % n] for s in sh[0]])
    for i in range(1, len(C)):
        best = S.copy()
        for o in (-1, 1):
            np.maximum(best, np.roll(S, o, 1) - 0.4, out=best)
        S = np.maximum(best, S.max(1, keepdims=True) - JUMP) + C[i][(here + sh[i][:, None]) % n]
    return S.max(1)


def measure(E, G, ranges, reach=REACH):
    """Messkurven je Bereich. ranges: [(von, bis, bekannter Versatz)]"""
    plan = [np.arange(a + 0.1, b - WIN - 0.1, HOP) for a, b, _ in ranges]
    with ThreadPoolExecutor(8) as ex:                       # alle Bereiche in einem Zug: Bei vielen kurzen stünden die Kerne sonst zwischendurch still
        jobs = [ex.map(_curve(E, G, d, reach), ts) if len(ts) >= 3 else None for ts, (_, _, d) in zip(plan, ranges)]
        return [None if j is None else (ts, np.stack(list(j))) for ts, j in zip(plan, jobs)]


def find_slope(meas):
    """Steigung des Versatzes (s je s), die insgesamt am besten passt; 0, wenn der Ton nicht wandert."""
    long = sorted((m for m in meas if m is not None), key=lambda m: -len(m[0]))[:12]
    if not long:
        return 0.0
    prep = [(ts, np.clip(C - FLOOR, 0, TOP)) for ts, C in long]

    with ThreadPoolExecutor(8) as ex:
        def total(slopes):
            got = list(ex.map(lambda q: _sums(q[1], q[0], slopes), prep))
            return [sum(float(g[k]) for g in got) for k in range(len(slopes))]
        val = total(SLOPES)
        i = int(np.argmax(val))
        if SLOPES[i] == 0 or val[i] < 1.05 * val[0] + JUMP:
            return 0.0
        fine = SLOPES[i] + np.arange(-80, 81, 20) * 1e-6
        v = total(fine)
    return float(fine[int(np.argmax(v))])


def points(meas, ds, least=8.0):
    """Einzelne deutliche Messungen: [(Bereich, Zeit, Versatz)]"""
    out = []
    for k, (m, d) in enumerate(zip(meas, ds)):
        if m is None:
            continue
        ts, C = m
        c = C.argmax(1)
        z = C[np.arange(len(ts)), c]
        out += [(k, float(t + WIN / 2), float(d - (C.shape[1] - 1) / 2000 + o / 1000)) for t, o, q in zip(ts, c, z) if q >= least]
    return out


def follow(meas, slope, d):
    """Linienstücke eines Bereichs: [dict(a, b, t0, d0, slope, n, sure)] – Versatz bei t: d0 + slope·(t − t0).
    n = Zahl der Fenster, die das Stück eindeutig bestätigen; sure = genug davon und nicht nur an einer Stelle, oder zwei besonders klare."""
    ts, C = meas
    n = C.shape[1]
    Z = _shear(np.clip(C - FLOOR, 0, TOP), ts, slope)
    _, p = _path(Z)
    sh = np.round((ts - ts[0]) * slope * 1000).astype(int)
    col = (p + sh) % n                                  # zurück auf das Raster der Messung
    off = d - (n - 1) / 2000 + col / 1000
    z = C[np.arange(len(ts)), col]
    # Sprung: Wechsel um mehr als 2 ms gegenüber der Linie (auch wenn sie am Rand des Suchbereichs umläuft)
    dev = np.abs(np.diff(off) - slope * np.diff(ts))
    cut = np.concatenate([[0], np.flatnonzero(dev > 0.0025) + 1, [len(ts)]])
    out = []
    for i, j in zip(cut, cut[1:]):
        t, o, q = ts[i:j] + WIN / 2, off[i:j], z[i:j]
        hit = q >= STRONG
        w = np.where(hit, 1.0, 1e-3)
        d0 = float(np.sum(w * (o - slope * (t - t[0]))) / np.sum(w))
        span = float(t[hit][-1] - t[hit][0]) if hit.any() else 0.0
        out.append(dict(a=float(ts[i]), b=float(ts[j - 1] + HOP), t0=float(t[0]), d0=d0, slope=slope, n=int(hit.sum()),
                        sure=bool(hit.sum() >= 3 and span >= 4.0 or hit.sum() >= 2 and np.median(q[hit]) >= CLEAR), first=float(t[hit][0]) if hit.any() else None,
                        last=float(t[hit][-1]) if hit.any() else None))
    return out


def at(piece, t):
    return piece["d0"] + piece["slope"] * (t - piece["t0"])
