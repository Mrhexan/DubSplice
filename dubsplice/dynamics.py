"""Lautstärke im Verlauf: leise Dialoge anheben, auf Wunsch laute Stellen zurücknehmen, und Spitzen so begrenzen, dass nichts übersteuert.

Gerechnet wird eine Verstärkungskurve (dB, 100 Werte je Sekunde) für die ganze Spur, bevor sie geschrieben wird. Der Begrenzer kennt deshalb
jede Spitze im Voraus und senkt sanft davor ab, statt sie abzuschneiden. Der Ton verschiebt sich dabei nicht."""
import numpy as np

HOP = 0.01
MODES = {"speech": "leise Dialoge anheben", "night": "leise Dialoge anheben, laute Stellen zurücknehmen"}
LIFT_MAX, CUT_MAX = 9.0, 10.0           # dB
HOLD = 6                                # Werte: so weit vor und nach einer Spitze ist schon abgesenkt
LIMIT_MAX, LIMIT_SHARE = 8.0, 0.004     # so stark darf der Begrenzer eingreifen, und bei diesem Anteil der Spur


def db(x):
    return 20 * np.log10(np.maximum(np.asarray(x, np.float64), 1e-7))


def _smooth(x, k):
    """Gleitender Mittelwert mit weicher Glocke, 2k+1 Werte breit."""
    w = np.hanning(2 * k + 3)[1:-1]
    return np.convolve(np.pad(x, k, mode="edge"), w / w.sum(), "valid")


def _held(x, k):
    """Größter Wert im Umkreis von k Werten."""
    p = np.pad(x, k, mode="edge")
    return np.lib.stride_tricks.sliding_window_view(p, 2 * k + 1).max(1)


def phrases(voice, hz, n, gap=0.6, least=0.3):
    """Äußerungen als [(von, bis)] in Werten der Kurve."""
    v = np.asarray(voice)[np.minimum((np.arange(n) * HOP * hz).astype(int), len(voice) - 1)] > 0.5
    e = np.flatnonzero(np.diff(np.concatenate([[0], v.astype(np.int8), [0]])))
    out = []
    for a, b in zip(e[::2], e[1::2]):
        if out and a - out[-1][1] <= gap / HOP:
            out[-1][1] = int(b)
        else:
            out.append([int(a), int(b)])
    return [(a, b) for a, b in out if b - a >= least / HOP], v


def lift(rms, voice, hz, mode):
    """Kurve in dB aus Pegel (Effektivwert je 10 ms) und Sprechwahrscheinlichkeit. Rückgabe: (Kurve, Zahl der angehobenen Äußerungen)."""
    n = len(rms)
    g = np.zeros(n)
    say, v = phrases(voice, hz, n)
    if len(say) < 8:
        return g, 0
    p = np.square(np.asarray(rms, np.float64))
    level = np.array([10 * np.log10(p[a:b][v[a:b]].mean() + 1e-14) for a, b in say])
    size = np.array([b - a for a, b in say], float)
    order = np.argsort(level)
    normal = level[order][np.searchsorted(np.cumsum(size[order]), size.sum() / 2)]       # so laut wird üblicherweise gesprochen
    want = np.clip((normal - 2 - level) * 0.75, 0, LIFT_MAX)
    want[level < normal - 30] = 0                                       # kaum Hörbares ist eher ein Irrtum der Erkennung
    x, y, count = [0], [0.0], 0
    for (a, b), w in zip(say, want):
        count += w >= 1.5
        a, b = max(0, a - 20), min(n - 1, b + 30)
        if a - x[-1] > 300:                                             # lange Pause: dazwischen wieder normal
            x += [x[-1] + 80, a - 80]
            y += [0.0, 0.0]
        x += [max(a, x[-1] + 1), max(b, a + 1, x[-1] + 2)]
        y += [w, w]
    if n - x[-1] > 100:
        x.append(x[-1] + 80)
        y.append(0.0)
    g = np.interp(np.arange(n), x, y)
    if mode == "night":
        slow = 10 * np.log10(_smooth(p, 150) + 1e-14)
        g -= np.clip((slow - normal - 5) * 0.6, 0, CUT_MAX)
    return _smooth(g, 25), int(count)


def limit(peak, gain, top=-1.5):
    """Absenkung (dB, 0 oder größer), damit keine Spitze über top kommt. peak: höchster Wert je 10 ms, gain: Kurve in dB."""
    over = np.maximum(0.0, db(peak) + gain - top)
    # erst halten, dann glätten: Der geglättete Wert liegt nie unter dem nötigen
    return _smooth(_held(over, HOLD + 1), HOLD) if over.any() else np.zeros(len(peak))


def headroom(peak, gain, top=-1.5):
    """So viel dB geht die Spur noch lauter, wenn der Begrenzer nur seltene Spitzen abfängt."""
    x = np.sort(db(peak) + gain)
    if not len(x):
        return 0.0
    rare = x[max(0, int(len(x) * (1 - LIMIT_SHARE)) - 1)]
    return float(min(top - rare, top - x[-1] + LIMIT_MAX))


def change(rms, gain):
    """Wie sehr ändert die Kurve die Lautheit der Spur? (dB, Näherung mit Schwelle wie bei der Lautheitsmessung)"""
    p = _smooth(np.square(np.asarray(rms, np.float64)), 20)[::10]
    q = p * 10 ** (np.asarray(gain)[::10][:len(p)] / 10)

    def loud(z):
        z = z[z > 1e-7]
        z = z[z > 0.1 * z.mean()] if len(z) else z
        return 10 * np.log10(z.mean()) if len(z) else -70.0
    return float(loud(q) - loud(p))


def clean_points(points):
    """Punkte einer eigenen Lautstärkekurve prüfen: [[Sekunden, dB]], nach der Zeit"""
    out = {}
    for p in points if isinstance(points, list) else []:
        if isinstance(p, (list, tuple)) and len(p) == 2 and all(isinstance(x, (int, float)) and x == x for x in p) and p[0] >= 0:
            out[round(float(p[0]), 2)] = round(min(12.0, max(-60.0, float(p[1]))), 1)
    return [[t, db] for t, db in sorted(out.items())][:2000]


def own_gain(points, t):
    """Faktoren zu den Zeiten t. Vor dem ersten und nach dem letzten Punkt bleibt alles, wie es ist. Bei -60 dB ist Ruhe"""
    db = np.interp(t, [p[0] for p in points], [p[1] for p in points], 0.0, 0.0)
    return np.where(db <= -59.9, 0.0, 10 ** (db / 20)).astype(np.float32)


FADE = [(0.0, -60.0), (0.05, -26.0), (0.1, -20.0), (0.2, -14.0), (0.35, -9.1), (0.5, -6.0), (0.75, -2.5), (1.0, 0.0)]          # gleichmäßig lauter: Anteil der Blende -> dB


def points(res):
    """Alles, was jemand selbst an der Lautstärke gezeichnet hat, als eine Kurve: die Lautstärkekurve und die Fades an den Rändern der Stücke. own_fades: [[Rand, in oder out, Sekunden]]"""
    curve, fades = res.get("own_curve") or [], [f for f in res.get("own_fades") or [] if f[2] > 0]
    if not fades:
        return curve
    lines = [curve] if curve else []
    for t, side, n in fades:
        at = (lambda u, t=t, n=n: t + u * n) if side == "in" else (lambda u, t=t, n=n: t - u * n)
        p = sorted([at(u), db] for u, db in FADE)
        # Außerhalb der Blende gilt nichts davon: am leisen Ende ein harter Rand
        lines.append([[p[0][0] - 0.001, 0.0], *p] if side == "in" else [*p, [p[-1][0] + 0.001, 0.0]])
    ts = sorted({round(p[0], 4) for l in lines for p in l if p[0] >= 0})
    total = sum(np.interp(ts, [p[0] for p in l], [p[1] for p in l], 0.0, 0.0) for l in lines)
    return [[t, max(-60.0, round(float(db), 2))] for t, db in zip(ts, total)]


class Drawn:
    """Eigene Lautstärkekurve, auf Wunsch zusammen mit der berechneten (Curve)"""

    def __init__(self, points, sr, shift=0.0, other=None):
        self.p, self.sr, self.shift, self.other = points, sr, shift, other

    def at(self, pos, n):
        g = own_gain(self.p, np.arange(pos, pos + n) / self.sr - self.shift)
        return g if self.other is None else g * self.other.at(pos, n)


class Curve:
    """Verstärkung für beliebige Stücke der neuen Spur."""

    def __init__(self, gain_db, sr):
        self.g, self.step = np.asarray(gain_db, np.float32), sr * HOP

    def at(self, pos, n):
        """Faktoren für n Werte ab Stelle pos (in Abtastwerten der neuen Spur)."""
        t = (np.arange(pos, pos + n) + 0.5) / self.step - 0.5
        return np.power(np.float32(10.0), np.interp(t, np.arange(len(self.g)), self.g).astype(np.float32) / 20)
