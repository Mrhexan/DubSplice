"""Laufen Bild und Ton der anzupassenden Fassung auseinander, und zwar ab irgendwo um Sekunden?

Das gibt es bei schlecht zusammengefügten oder umgewandelten Dateien. Wer sie abspielt, hört ab der Mitte den falschen Satz zum Bild. Für das Anpassen zählt der Ton:
Wo er mit der Referenz übereinstimmt, liegt er richtig. Der Bildvergleich dagegen führte genau dorthin, wo der Ton nicht hingehört. Deshalb wird das Bild einer
solchen Datei vor dem Vergleich an ihren eigenen Ton gerückt."""
import numpy as np

from . import video as VID

REACH = 60.0            # s: so weit wird gesucht
APART = 0.6             # s: kleinere Unterschiede gleicht avsync aus
SURE, CLEAR = 0.75, 0.04
LEAST = 5               # so viele Messpunkte hintereinander müssen dasselbe sagen
LONG = 60.0             # s: und so lange muss es dauern


def _points(at, vE, vG):
    """[(Zeit in der Referenz, Versatz des Tons, um wie viel später das passende Bild in der Datei steht)]"""
    F = VID.VFPS
    n, out = int(4 * F), []
    step = float(np.median(np.diff(vG.t[:200])))
    for t, d in at:
        i = int(np.searchsorted(vE.t, t - 2))
        a = vE.vec[i:i + n:5]
        if i + n >= len(vE.vec) or (1 - (a[1:] * a[:-1]).sum(1)).mean() < 0.01:          # Standbild oder Schwarz sagt nichts
            continue
        k0 = (vE.t[i] + d - vG.t[0]) / step
        lo, hi = max(0, int(k0 - REACH / step)), min(len(vG.vec) - n - 5, int(k0 + REACH / step))
        if hi - lo < 100:
            continue
        s = np.zeros(hi - lo)
        for q in range(len(a)):
            j = int(round((vE.t[i + 5 * q] - vE.t[i]) / step))
            s += vG.vec[lo + j:hi + j] @ a[q]
        s /= len(a)
        m = int(s.argmax())
        away = np.r_[s[:max(0, m - 25)], s[m + 26:]]
        if s[m] > SURE and s[m] - away.max() > CLEAR:
            out.append((t, d, (lo + m - k0) * step))
    return out


def steps(points):
    """Aus einzelnen Messungen werden Abschnitte mit festem Abstand: [(erste Zeit im Ton der Datei, letzte, Abstand in s)] oder [] wenn alles zusammenpasst"""
    runs = []
    for t, d, x in sorted(points):
        if runs and abs(np.median(runs[-1][2]) - x) < 0.25:
            runs[-1][1] = t + d
            runs[-1][2].append(x)
        else:
            runs.append([t + d, t + d, [x]])
    keep = []
    for a, b, xs in runs:                       # einzelne Ausreißer fallen weg, was danach wieder zusammengehört, wird eines
        if len(xs) < LEAST:
            continue
        x = float(np.median(xs))
        if keep and abs(keep[-1][2] - x) < 0.25:
            keep[-1][1] = b
        else:
            keep.append([a, b, x])
    if not any(abs(x) >= APART and b - a >= LONG for a, b, x in keep):
        return []
    return [tuple(k) for k in keep]


def _between(u1, u2, x1, x2, at, vE, vG):
    """Wo genau zwischen zwei Abschnitten wechselt der Abstand? Dort, wo die Bilder vorher zum einen und danach zum anderen passen"""
    d = min(at, key=lambda p: abs(p[0] + p[1] - (u1 + u2) / 2))[1]
    u = np.arange(u1, u2, 0.2)
    if len(u) < 3:
        return (u1 + u2) / 2
    s1, s2 = (np.nan_to_num(vE.sim(vG, u - d, u + x)) for x in (x1, x2))
    c = np.r_[0, np.cumsum(s1 - s2)]
    return float(u1 + 0.2 * int(c.argmax()))


def straighten(fp, at, vE, vG):
    """fp: Fingerabdrücke der Datei, at: [(Zeit, Versatz)] nur am Ton gemessen, vE, vG: Bildspuren auf ihren Tonachsen.
    -> (berichtigte Fingerabdrücke, [(von, bis, Abstand)] in der Zeit der Tonspur) oder (fp, [])"""
    if len(at) < 2 * LEAST:
        return fp, []
    s = steps(_points(at, vE, vG))
    if not s:
        return fp, []
    s = [(a, b, x if abs(x) >= 0.3 else 0.0) for a, b, x in s]           # heile Abschnitte bleiben, wie sie sind. Kleine Unterschiede gleicht avsync aus
    edges = [_between(p[1], q[0], p[2], q[2], at, vE, vG) for p, q in zip(s, s[1:])]
    lag = np.array([x for *_, x in s])[np.searchsorted(edges, vG.t, side="right")] if edges else np.full(len(vG.t), s[0][2])
    k = np.clip(np.round((vG.t + lag - vG.t[0]) / float(np.median(np.diff(vG.t[:200])))).astype(int), 0, len(vG.t) - 1)
    parts = list(zip([0.0, *edges], [*edges, float(vG.t[-1])], [x for *_, x in s]))
    return dict(fp, frames=fp["frames"][k]), parts


def told(parts, name):
    far = [p for p in parts if abs(p[2]) >= APART]
    return f"In der Fassung {name} laufen Bild und Ton auseinander, um bis zu {max(abs(p[2]) for p in far):.1f} s. Maßgeblich ist der Ton, das Bild wird für den Vergleich zurechtgerückt.".replace(".", ",", 1) if far else ""
