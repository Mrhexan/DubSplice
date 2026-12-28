"""Eigene Tonstücke aus dem Editor: gedehnt, wiederholt, kopiert oder als zweite Ebene dazugemischt.

Ein Stück liegt im Film von a bis b und nimmt seinen Ton aus einer der beiden Fassungen, dort von x bis y (Sekunden auf der Zeitachse des Schnittplans, bei der
anzupassenden Fassung also nach dem Tempo). how sagt, wie es die Zeit füllt: once (einmal), loop (wiederholt) oder stretch (gedehnt, Tonhöhe bleibt). under: Es
kommt dazu, sonst ersetzt es, was dort läuft. Vorschau und fertiger Film mischen mit derselben Klasse, damit beide gleich klingen."""
import subprocess

import numpy as np

from . import ff

HOW = ("once", "loop", "stretch")
SHORT, LONGEST, TOTAL = 0.05, 120.0, 400.0       # s: kürzestes und längstes Stück der Quelle, alle zusammen
MOST = 1800.0                                    # s: so lang darf ein wiederholtes Stück werden
SLOW, FAST = 0.5, 2.0                            # so weit lässt sich dehnen und stauchen
EDGE, SEAM = 0.01, 0.05                          # s: Übergang am Rand, Überblendung zwischen zwei Durchläufen


def clean(xs, dur=None):
    """Nur Stücke, mit denen sich rechnen lässt, nach der Zeit"""
    out = []
    for c in xs if isinstance(xs, list) else []:
        if not isinstance(c, dict) or c.get("src") not in ("de", "en") or c.get("how") not in HOW:
            continue
        v = [c.get(k) for k in ("a", "b", "x", "y")]
        if not all(isinstance(t, (int, float)) and not isinstance(t, bool) and 0 <= t < 1e6 for t in v):
            continue
        a, b, x, y = map(float, v)
        b = min(b, dur) if dur else b
        if b - a < SHORT or b - a > MOST or not SHORT <= y - x <= LONGEST or c["how"] == "stretch" and not SLOW - 1e-6 <= (b - a) / (y - x) <= FAST + 1e-6:
            continue
        num = lambda k, lo, hi: min(hi, max(lo, float(c[k]))) if isinstance(c.get(k), (int, float)) and not isinstance(c.get(k), bool) and c[k] == c[k] else 0.0
        out.append(dict(id=int(num("id", 0, 1e9)), a=round(a, 3), b=round(b, 3), src=c["src"], x=round(x, 3), y=round(y, 3), how=c["how"], db=round(num("db", -40, 24), 1),
                        under=bool(c.get("under")), fi=round(num("fi", 0, b - a), 2), fo=round(num("fo", 0, b - a), 2)))
    out.sort(key=lambda c: (c["a"], c["id"]))
    return out


def hidden(segs, clips):
    """Schnittliste für die Schlusskontrolle: Wo eigene Stücke liegen, gibt es nichts zu vergleichen, dort steht Stille"""
    from .edits import _cut_at
    for c in clips:
        segs = _cut_at(_cut_at(segs, c["a"]), c["b"])
    inside = lambda s: any(s["a"] < c["b"] - 1e-3 and s["b"] > c["a"] + 1e-3 for c in clips)
    return [dict(s, src="sil", d=0.0) if inside(s) else s for s in segs]


def repeat(x, n, seam):
    """x so oft hintereinander, bis n Werte voll sind, mit weichen Nähten"""
    if len(x) >= n:
        return x[:n].copy()
    k = min(seam, len(x) // 3)
    out, step = np.zeros((n, x.shape[1]), np.float32), len(x) - k
    up = np.sin(np.pi / 2 * (np.arange(k) + 0.5) / max(1, k)).astype(np.float32)[:, None]
    pos = 0
    while pos < n:
        y = x.copy()
        if k:
            if pos:
                y[:k] *= up
            y[-k:] *= up[::-1]
        m = min(len(y), n - pos)
        out[pos:pos + m] += y[:m]
        pos += step
    return out


def stretched(x, n, sr):
    """x auf n Werte dehnen oder stauchen. Die Tonhöhe bleibt"""
    if abs(len(x) - n) <= 1:
        return _fit(x, n)
    r = len(x) / n                                             # Tempo: über 1 schneller
    p = subprocess.run([ff.FFMPEG, "-v", "error", "-nostdin", "-f", "f32le", "-ar", str(sr), "-ac", str(x.shape[1]), "-i", "pipe:0", "-af", f"atempo={r:.9f}", "-f", "f32le", "pipe:1"],
                       input=np.ascontiguousarray(x, np.float32).tobytes(), capture_output=True, check=False, timeout=120, **ff._POPEN_KW)
    size = 4 * x.shape[1]
    y = np.frombuffer(p.stdout[:len(p.stdout) // size * size], np.float32).reshape(-1, x.shape[1])
    if len(y) < n * 0.9:
        raise RuntimeError("Das Dehnen eines Stücks hat nicht geklappt.")
    return _fit(y, n)


def _fit(x, n):
    return x[:n].copy() if len(x) >= n else np.concatenate([x, np.zeros((n - len(x), x.shape[1]), np.float32)])


class Layer:
    """Mischt eigene Stücke in die fertige neue Spur. read(src, Beginn in Werten, Anzahl) liefert den Ton der Quellen in sr"""

    def __init__(self, clips, sr, read, shift=0.0):
        self.clips = sorted(clips, key=lambda c: c["under"])             # erst, was ersetzt, dann was dazukommt: So deckt das eine das andere nicht zu
        self.sr, self.read, self.shift, self.got = sr, read, shift, {}

    def load(self):
        """Alles auf einmal holen, der Quelle entlang. So muss niemand in einem langen Film zurückspulen"""
        for c in sorted(self.clips, key=lambda c: (c["src"], c["x"])):
            self._pcm(c)
        return self

    def _pcm(self, c):
        key = c["src"], c["x"], c["y"], c["how"], round(c["b"] - c["a"], 3)
        if key not in self.got:
            n = int(round((c["b"] - c["a"]) * self.sr))
            x = np.asarray(self.read(c["src"], int(round(c["x"] * self.sr)), int(round((c["y"] - c["x"]) * self.sr))), np.float32)
            self.got[key] = repeat(x, n, int(SEAM * self.sr)) if c["how"] == "loop" else stretched(x, n, self.sr) if c["how"] == "stretch" else _fit(x, n)
        return self.got[key]

    def mix(self, blk, pos, factor=1.0, curve=None):
        """blk beginnt bei Wert pos des Films. factor: was sonst für die ganze Spur gilt, curve(pos, n): die Lautstärkekurve"""
        n, out = len(blk), None
        for c in self.clips:
            p0 = int(round((c["a"] + self.shift) * self.sr))
            pcm = self._pcm(c) if p0 < pos + n and p0 + int((c["b"] - c["a"]) * self.sr) + 1 > pos else None
            if pcm is None:
                continue
            i, j = max(0, p0 - pos), min(n, p0 + len(pcm) - pos)
            if j <= i:
                continue
            if out is None:
                out = blk.copy()
            k = np.arange(i, j) + pos - p0
            e = max(1, int(EDGE * self.sr))
            gate = np.minimum(1.0, np.minimum(k + 1, len(pcm) - k) / e)
            w = gate.copy()
            if c["fi"] > EDGE:
                w *= np.minimum(1.0, k / (c["fi"] * self.sr))
            if c["fo"] > EDGE:
                w *= np.minimum(1.0, (len(pcm) - k) / (c["fo"] * self.sr))
            w = w * 10 ** (c["db"] / 20) * factor
            if curve is not None:
                w = w * curve(pos + i, j - i)
            if not c["under"]:
                out[i:j] *= (1 - gate)[:, None].astype(np.float32)
            out[i:j] += pcm[k] * w[:, None].astype(np.float32)
        return blk if out is None else out


def quiet_place(x, sr, a, b, near, secs=(6.0, 4.0, 2.5, 1.5)):
    """Ruhigstes Stück ohne Sprünge zwischen a und b (s), möglichst nah an near: (von, bis) oder None. x: Ton der Quelle, mono"""
    hop = int(0.05 * sr)
    i0 = max(0, int(a * sr))
    y = np.asarray(x[i0:max(i0, int(b * sr))], np.float32)
    e = 10 * np.log10((y[:len(y) // hop * hop].reshape(-1, hop) ** 2).mean(1) + 1e-10) if len(y) >= hop else np.zeros(0)
    found = []
    for s in secs:
        n = int(s / 0.05)
        if len(e) < n:
            continue
        w = np.lib.stride_tricks.sliding_window_view(e, n)
        top, mean = w.max(1), w.mean(1)
        cost = np.where((mean > -75) & (top - mean < 9), top + np.abs(i0 / sr + np.arange(len(w)) * 0.05 + s / 2 - near) / 20, np.inf)       # digitale Stille ist kein Grundrauschen, ein Knacken soll nicht mit
        k = int(cost.argmin())
        if np.isfinite(cost[k]) and (top[k] < -40 or top[k] < np.median(e) - 6):
            found.append((float(cost[k]), s, i0 / sr + k * 0.05))
    if not found:
        return None
    best = min(c for c, *_ in found)
    _, s, t = next(x for x in found if x[0] <= best + 3)        # das längste, das fast so ruhig ist: Kurze Schleifen hört man eher
    return round(float(t), 3), round(float(t + s), 3)
