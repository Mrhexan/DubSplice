"""Läuft eine Fassung in einem ungewöhnlichen Tempo? Gesucht nur, wenn keine der bekannten Stufen (PAL, 24 und 25 Bilder/s) passt.

Eine deutsche Fassung lief 3,45 % schneller statt 4,3 %: Der Ton passte bei keiner Stufe, und beide Dateien galten als verschiedene Filme. Am Bild lässt sich das
Tempo direkt ablesen: Dieselbe Einstellung wird in beiden Dateien gesucht, und zwischen zwei solchen Treffern ohne Schnitt dazwischen ergibt sich überall
derselbe Anstieg. Schnitte streuen über alle Werte, der wahre Anstieg häuft sich."""
from fractions import Fraction

import numpy as np

from . import analysis as A, ff, video as VID

LONG, EVERY, MOST = 6.0, 9.0, 480       # s je Ausschnitt, Abstand, und so viele höchstens
ALIKE, CLEAR = 0.72, 0.06               # so ähnlich muss die Einstellung sein, und so viel besser als überall sonst
LO, HI = 0.88, 1.13                     # Zeit in der Referenz je Zeit in der Fassung
LEAST, SHARE, AHEAD = 30, 0.12, 2.5     # so viele Paare, so viel davon müssen einig sein, und so viel mehr als beim nächsten Tempo
KNOWN = 4e-4                            # so nah gilt eine bekannte Stufe


def _hits(fE, fG):
    """[(Zeit in der Referenz, Zeit in der Fassung)] eindeutiger Einstellungen"""
    x, y = VID.block_vectors(fE["frames"]), VID.block_vectors(fG["frames"])
    tE, tG = fE["times"], fG["times"]
    y5, t5 = y[::5], tG[::5]                                    # 5 Bilder je Sekunde für die grobe Suche
    m, half = int(LONG * 5), int(LONG * 5) // 2
    if len(y5) < 4 * m or len(x) < 20 * m:
        return np.zeros((0, 2))
    at = np.linspace(tE[0] + LONG, tE[-1] - LONG, min(MOST, max(2, int((tE[-1] - tE[0]) / EVERY))))
    out = []
    for t in at:
        if ff.CANCEL.is_set():
            raise ff.Cancelled()
        i = np.searchsorted(tE, t + (np.arange(m) - half) / 5).clip(0, len(x) - 1)
        q = x[i]
        if float((q[1:] * q[:-1]).sum(1).min()) > 0.97:         # steht das Bild still, sagt es nichts über die Zeit
            continue
        S = q @ y5.T
        s = np.zeros(len(y5) - m)
        for k in range(m):
            s += S[k, k:k + len(s)]
        s /= m
        j = int(s.argmax())
        far = np.ones(len(s), bool)
        far[max(0, j - 10):j + 11] = False
        if s[j] < ALIKE or s[j] - s[far].max() < CLEAR:
            continue
        # Fein: auf das Bild genau
        c = int(np.searchsorted(tG, t5[j + half]))
        w = np.arange(-(half * 5), half * 5 + 1)
        a = x[(np.searchsorted(tE, t) + w).clip(0, len(x) - 1)]
        d = np.arange(-8, 9)
        z = np.array([(a * y[(c + k + w).clip(0, len(y) - 1)]).sum(1).mean() for k in d])
        out.append((t, tG[min(len(tG) - 1, max(0, c + int(d[z.argmax()])))]))
    return np.array(out).reshape(-1, 2)


def find(fE, fG):
    """(Faktor, Anteil einiger Paare) oder None. Faktor wie bei den bekannten Stufen: Dauer in der Referenz je Dauer in der Fassung"""
    P = _hits(fE, fG)
    if len(P) < 12:
        return None
    i, j = np.triu_indices(len(P), 1)
    dt = P[j, 1] - P[i, 1]
    ok = (P[j, 0] - P[i, 0] >= 40) & (P[j, 0] - P[i, 0] <= 240) & (dt > 10)
    s = (P[j, 0] - P[i, 0])[ok] / dt[ok]
    w = dt[ok][(s > LO) & (s < HI)]
    s = s[(s > LO) & (s < HI)]
    if len(s) < LEAST:
        return None
    n = np.array([(np.abs(s - v) < 0.0006).sum() for v in s])
    top = float(s[int(n.argmax())])
    rest = n[np.abs(s - top) > 0.003]
    on = np.abs(s - top) < 0.0008
    ff.dbg(f"[Tempo] am Bild gesucht: {len(P)} Einstellungen, {on.sum()} von {len(s)} Paaren bei {top:.5f}, daneben höchstens {rest.max() if len(rest) else 0}")
    if on.sum() < LEAST or on.mean() < SHARE or len(rest) and n.max() < AHEAD * rest.max():
        return None
    want = float(np.average(s[on], weights=w[on] ** 2))
    x, y = P[:, 1], P[:, 0]
    for tight in (0.2, 0.1, 0.07):                              # genauer: weit entfernte Einstellungen desselben Stücks, ihr mittlerer Anstieg
        u = y - want * x
        far = (x[j] - x[i] > 60) & (np.abs(u[j] - u[i]) < tight)
        if far.sum() < 10:
            break
        a, w = ((y[j] - y[i]) / (x[j] - x[i]))[far], (x[j] - x[i])[far]
        o = np.argsort(a)
        c = np.cumsum(w[o])
        want = float(a[o][np.searchsorted(c, c[-1] / 2)])
    ff.dbg(f"[Tempo] am Bild gemessen: {want:.7f}")
    near = min((c for c, _ in A.TEMPO_CANDIDATES), key=lambda c: abs(float(c) / want - 1))
    if abs(float(near) / want - 1) < KNOWN:
        return near, float(on.mean())
    r = Fraction(want).limit_denominator(30)                    # auf ein Zehntausendstel genau misst das Bild. So nah ist ein einfaches Verhältnis wahrscheinlicher als ein krummes
    if abs(float(r) / want - 1) > 1.2e-4:
        r = Fraction(want).limit_denominator(5000)
    return r, float(on.mean())
