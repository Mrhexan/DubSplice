"""Bild nach dem Schnitt der Synchronfassung: Ihr Ton läuft unverändert und ohne Lücke durch, das Bild kommt aus der Referenz, wo sie dieselbe Aufnahme zeigt,
und sonst aus der Synchronfassung selbst.

Lohnt sich, wenn beide Fassungen verschiedene Szenen auswählen und deshalb viel Originalton übrig bliebe. Grundlage ist die Projektdatei eines fertigen Films.

Gerechnet wird in Bildern: Beide Fassungen liegen so nebeneinander, dass ein Filmbild der einen einem Filmbild der anderen entspricht (PAL-Aufnahmen laufen schneller,
zeigen aber dieselben Bilder). Verglichen wird, was wo heller ist als anderes, und die Kanten: Kontrast und Farbe einer Aufnahme spielen dann keine Rolle."""
import os
import re
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction

import numpy as np

from . import ff, longcut as LC, projectfile as PF, translate as TR

W, H = 96, 72                   # so klein werden die Bilder gelesen
N = (20, 15)                    # Messpunkte je Bild
LIKE = 0.45                     # ab hier zeigt ein einzelnes Bild dasselbe
SURE, MOVED = (0.64, 0.5), 0.3  # Einstellung: gleich ab dem ersten Wert, ab dem zweiten nur, wenn sich auch dasselbe bewegt
FINE = (44, 33)                 # Messpunkte für die Bewegung
REACH = 20                      # Bilder: so weit wird der Versatz an der Bewegung nachgestellt
FLASH = 12                      # Bilder: kürzere Stücke der Referenz mitten im Bild der anderen Fassung wären nur ein Aufblitzen
HOLD = 6                        # Bilder: so kurze Lücken überbrückt das letzte Bild
LEAST = 0.3                     # Anteil des Films, unter dem sich der Umbau nicht lohnt
WORK = min(6, max(2, (os.cpu_count() or 4) - 2))
_LAST = {}                      # letzter Plan, damit nach der Rückfrage nicht alles noch einmal gelesen wird


# ---------------------------------------------------------------------------- Bilder lesen und vergleichen
def _read(path, flt, fps, to, dur, say):
    """Ganzen Film klein und grau in die Datei to schreiben, gleichmäßig fps Bilder je Sekunde. Rückgabe: uint8[n, H, W] (von der Platte)"""
    p = subprocess.Popen([ff.FFMPEG, "-v", "error", "-nostdin", *ff.inp(path), "-map", "0:V:0", "-an", "-sn", "-dn", "-vf", f"{flt}fps={fps}:start_time=0,scale={W}:{H}:flags=area,format=gray", "-f", "rawvideo", "pipe:1"],
                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, **ff._POPEN_KW)
    n = 0
    with open(to, "wb") as f:
        while b := p.stdout.read(W * H * 500):
            if ff.CANCEL.is_set():
                ff.kill(p)
                raise ff.Cancelled()
            f.write(b)
            n += len(b)
            say(min(1.0, n / (W * H) / max(1.0, dur * float(fps))))
    p.wait()
    n //= W * H
    if n < 50:
        raise ValueError("Das Bild ließ sich nicht lesen.")
    return np.memmap(to, np.uint8, "r", shape=(n, H, W))


def _points(I, box, n=N):
    """Helligkeit an n Punkten im Ausschnitt box = (x0, y0, Breite, Höhe; 0..1): float32[Bilder, n]"""
    x = np.clip((box[0] + box[2] * (np.arange(n[0]) + 0.5) / n[0]) * W - 0.5, 0, W - 1.001)
    y = np.clip((box[1] + box[3] * (np.arange(n[1]) + 0.5) / n[1]) * H - 0.5, 0, H - 1.001)
    i, j = x.astype(int), y.astype(int)
    fx, fy = (x - i).astype(np.float32), (y - j)[:, None].astype(np.float32)
    A = np.asarray(I)
    g = lambda a, b: A[:, (j + a)[:, None], i + b].astype(np.float32)
    return ((g(0, 0) * (1 - fx) + g(0, 1) * fx) * (1 - fy) + (g(1, 0) * (1 - fx) + g(1, 1) * fx) * fy).reshape(len(A), -1)


def _unit(v):
    return v / (np.linalg.norm(v, axis=1, keepdims=True) + 1e-6)


def _sign(I, box):
    """Merkmale je Bild, Länge 1: Reihenfolge der Helligkeiten (40 %) und Kanten (60 %)"""
    v = _points(I, box)
    r = np.argsort(np.argsort(v, axis=1), axis=1).astype(np.float32)
    a = v.reshape(-1, N[1], N[0])
    e = np.concatenate([(a[:, :, 1:] - a[:, :, :-1]).reshape(len(a), -1), (a[:, 1:] - a[:, :-1]).reshape(len(a), -1)], 1)
    return np.concatenate([_unit(r - r.mean(1, keepdims=True)) * 0.632, _unit(e) * 0.775], 1)


def _whole(fn, I, box):
    with ThreadPoolExecutor(WORK) as ex:
        return np.concatenate(list(ex.map(lambda i: fn(I[i:i + 2000], box), range(0, len(I), 2000))))


def shots(v, gap=6):
    """Erste Bilder der Einstellungen. v: mittelwertfreie Bilder der Länge 1"""
    d, k = 1 - (v[1:] * v[:-1]).sum(1), 12
    keep = []
    for i in np.flatnonzero(d > 0.10):
        if d[i] > 5 * np.median(d[max(0, i - k):i + k + 1]) + 0.04:
            if keep and i + 1 - keep[-1] <= gap:
                if d[i] > d[keep[-1] - 1]:
                    keep[-1] = i + 1
            else:
                keep.append(i + 1)
    n = len(v)
    return [int(x) for x in keep if v[max(0, x - 3)] @ v[min(n - 1, x + 3)] < 0.85]


def _shown(G):
    """Sichtbarer Bereich ohne schwarze Balken: (x0, y0, Breite, Höhe; 0..1). Einzelne helle Punkte im Rand, etwa Reste des Videotexts, zählen nicht."""
    F = np.asarray(G[::max(1, len(G) // 400)]).astype(np.float32)
    F = F[F.reshape(len(F), -1).mean(1) > 30]
    if len(F) < 10:
        return 0.0, 0.0, 1.0, 1.0

    def span(v):
        ok = np.flatnonzero(v > v.min() + 0.35 * (np.median(v) - v.min())) if np.median(v) - v.min() > 12 else np.arange(len(v))
        return ok[0] / len(v), (ok[-1] + 1) / len(v)
    (x0, x1), (y0, y1) = (span(np.percentile(F.mean(k), 60, axis=0)) for k in (1, 2))
    return x0, y0, x1 - x0, y1 - y0


class Match:
    """Findet zu Einstellungen der Synchronfassung (Bilder a..b) die Stelle der Referenz. Ein Versatz o heißt: Bild q der einen ist Bild q + o der anderen."""

    def __init__(self, E, G, box):
        self.E, self.G, self.box = E, G, box
        self.e = _whole(_sign, E, (0.06, 0.06, 0.88, 0.88))
        self.M, self.N = len(E), len(G)

    def g(self, q, dx=0.0, dy=0.0, s=1.0):
        x, y, w, h = self.box
        return _sign(self.G[q], (x + w * (0.5 + dx - 0.44 * s), y + h * (0.5 + dy - 0.44 * s), w * 0.88 * s, h * 0.88 * s))

    def search(self, a, b):
        """Den ganzen Film absuchen: (Güte, Versatz)"""
        m = min(2, (b - a) // 4)
        k = np.unique(np.linspace(a + m, b - 1 - m, min(8, max(2, (b - a) // 5))).astype(int))
        best, hi = (-1.0, 0), self.M - (b - a)
        if hi < 1:
            return best
        for dx in (-0.045, 0.0, 0.045):
            S = self.e @ self.g(k, dx).T
            s = np.median([S[q - a:q - a + hi, i] for i, q in enumerate(k)], 0)
            p = int(s.argmax())
            best = max(best, (float(s[p]), p - a))
        return best

    def verify(self, a, b, o):
        """Ausschnitt dieser Einstellung suchen (Kopien sind oft anders beschnitten), dann den Versatz auf das Bild genau. Rückgabe: (Ähnlichkeit je Bild, Versatz)"""
        at = lambda q: self.e[np.clip(q, 0, self.M - 1)]
        k = np.unique(np.linspace(a, b - 1, min(9, b - a)).astype(int))
        ek, best = at(k + o), (-1.0,)
        for s in (0.94, 1.0, 1.06):
            for dx in (-0.06, -0.03, 0.0, 0.03, 0.06):
                for dy in (-0.05, 0.0, 0.05):
                    best = max(best, (float(np.median((ek * self.g(k, dx, dy, s)).sum(1))), dx, dy, s))
        q = np.arange(a, b)
        g, got = self.g(q, *best[1:]), None
        for d in range(-6, 7):
            x = at(q + o + d)
            v = float(np.median((x * g).sum(1))) + 0.4 * _moving(x, g, 3)
            if got is None or (v, -abs(d)) > got[0]:
                got = (v, -abs(d)), o + d, x
        v = (got[2] * g).sum(1)
        v[(q + got[1] < 0) | (q + got[1] >= self.M)] = -1
        return v, got[1], _moving(got[2], g, 5)

    def exact(self, x):
        """Versatz eines Stücks [a, b, Versatz, Ähnlichkeit, Bewegung] an der Bewegung nachstellen. In ruhigen Einstellungen sehen viele Bilder fast gleich aus,
        aber ein Kopf dreht sich nur einmal so: Das legt den Versatz auf das Bild genau fest."""
        a, b, o, s, mv = x
        if o is None or b - a < 20:
            return x
        inner = (0.06, 0.06, 0.88, 0.88)
        k = np.unique(np.linspace(a, b - 1, 9).astype(int))
        e, (l, t, w, h), best = _edges(_points(self.E[np.clip(k + o, 0, self.M - 1)], inner, FINE)), self.box, (-1.0,)
        near = (1.0, 0.0, 0.0)                 # erst grob, dann um den besten Ausschnitt herum fein
        for grid in ((-0.06, 0.0, 0.06), (-0.03, 0.0, 0.03), (-0.015, 0.0, 0.015)):
            z0, x0, y0 = near
            for z in grid:
                for dx in grid:
                    for dy in grid:
                        u = z0 + z, x0 + dx, y0 + dy
                        c = (l + w * (0.5 + u[1] - 0.44 * u[0]), t + h * (0.5 + u[2] - 0.44 * u[0]), w * 0.88 * u[0], h * 0.88 * u[0])
                        v = float(np.median((e * _edges(_points(self.G[k], c, FINE))).sum(1)))
                        if v > best[0]:
                            best, near = (v, c), u
        q = np.arange(a, min(b, self.N) - 4)
        q = q[::max(1, len(q) // 120)] if len(q) < 1500 else np.concatenate([q[i:i + 40] for i in np.linspace(0, len(q) - 40, 4).astype(int)])
        g = _change(self.G, best[1], q)
        for _ in range(3):
            at = q[None] + o + np.arange(-REACH, REACH + 1)[:, None]
            at = np.clip(at, 0, self.M - 5)
            all_, back = np.unique(at, return_inverse=True)         # die 41 Versätze brauchen großteils dieselben Bilder
            c, back = _change(self.E, inner, all_), back.reshape(at.shape)
            r = [float((c[z] * g).sum() / (np.linalg.norm(c[z]) * np.linalg.norm(g) + 1)) for z in back]
            i = int(np.argmax(r))
            clear = r[i] > 0.15 and r[i] - max(r[:max(0, i - 2)] + r[i + 3:]) > 0.04
            if not clear:
                return [a, b, o, s, max(mv, r[REACH])]
            o += i - REACH
            if 0 < i < 2 * REACH:
                break
        if a + o < 0 or b + o > self.M:
            return x
        return [a, b, o, s, max(mv, r[i])]

    def solve(self, a, b, hints=(), deep=0):
        """Bilder a..b zerlegen: [[a, b, Versatz oder None, Ähnlichkeit, Bewegung]]"""
        n, got = b - a, None
        if ff.CANCEL.is_set():
            raise ff.Cancelled()
        for o in (*hints, None):
            if o is None:
                if n < 10:
                    break
                s, o = self.search(a, b)
                if s < 0.35:
                    break
            v, o, mv = self.verify(a, b, int(o))
            ok = v > LIKE
            if ok.mean() > 0.3 and (got is None or ok.sum() > 1.1 * got[1].sum()):
                got = v, ok, o, mv
            if got and got[1].mean() > 0.97:
                break
        if got is None:
            return [[a, b, None, 0.0, 0.0]]
        v, ok, o, mv = got
        w = min(5, n)
        near = np.convolve(np.pad(ok.astype(float), w // 2, mode="edge"), np.ones(w) / w, "valid")[:n] > 0.5
        ends, out = [0, *(np.flatnonzero(np.diff(near.astype(int))) + 1).tolist(), n], []
        for x, y in zip(ends, ends[1:]):
            if near[x]:
                out.append([a + x, a + y, o, float(np.median(v[x:y])), mv])
            elif y - x <= 3 and out:
                out[-1][1] = a + y
            elif deep < 3 and y - x < n:
                out += self.solve(a + x, a + y, (), deep + 1)
            else:
                out.append([a + x, a + y, None, 0.0, 0.0])
        return out


def _edges(v):
    a = v.reshape(-1, FINE[1], FINE[0])
    return _unit(np.concatenate([(a[:, :, 1:] - a[:, :, :-1]).reshape(len(a), -1), (a[:, 1:] - a[:, :-1]).reshape(len(a), -1)], 1))


def _change(I, box, q, k=4):
    """Was sich von Bild q zu q + k ändert. Helligkeit im Ganzen zählt nicht, einzelne grelle Punkte höchstens 40"""
    d = _points(I[q + k], box, FINE) - _points(I[q], box, FINE)
    return np.clip(d - d.mean(1, keepdims=True), -40, 40)


def _moving(x, y, k):
    """Bewegt sich in beiden dasselbe? (−1..1)  Gleiche Kulisse mit anderer Handlung fällt hier durch."""
    if len(x) < k + 5:
        return 0.0
    a, b = x[k:] - x[:-k], y[k:] - y[:-k]
    return float((a * b).sum() / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-3))


# ---------------------------------------------------------------------------- Plan
def decide(P, keep=()):
    """Aus den Stücken [[a, b, Versatz, Ähnlichkeit, Bewegung]] den Ablauf machen: [[a, b, Versatz oder None, stehende Bilder am Ende]]. keep: hier bleibt das eigene Bild (Bilder)"""
    ok = [x[2] is not None and (x[3] >= SURE[0] or x[3] >= SURE[1] and x[4] >= MOVED) for x in P]
    for _ in range(3):                                      # Knappes gilt, wenn es nahtlos an Sicheres anschließt
        for i, x in enumerate(P):
            ok[i] = ok[i] or x[2] is not None and x[3] >= SURE[1] and any(ok[j] and abs(P[j][2] - x[2]) <= 3 for j in range(max(0, i - 3), min(len(P), i + 4)))
    line = []

    def add(a, b, o):
        if b > a:
            if line and line[-1][2] == o:
                line[-1][1] = b
            else:
                line.append([a, b, o])
    for x, y in zip(P, ok):
        a = x[0]
        for u, v in sorted(keep):
            u, v = max(a, u), min(x[1], v)
            if v > u:
                add(a, u, x[2] if y else None)
                add(u, v, None)
                a = v
        add(a, x[1], x[2] if y else None)
    for _ in range(3):
        old, line = line, []
        for i, (a, b, o) in enumerate(old):
            l, r = old[i - 1][2] if i else None, old[i + 1][2] if i + 1 < len(old) else None
            if o is not None and b - a < FLASH and l is None and r is None and len(old) > 1:
                o = None
            elif o is None and b - a <= 10 and l is not None and l == r:
                o = l
            add(a, b, o)
    out = []
    for a, b, o in line:
        if o is None and b - a <= HOLD and out and out[-1][2] is not None and not any(u < b and v > a for u, v in keep):
            out[-1][1], out[-1][3] = b, out[-1][3] + b - a
        else:
            out.append([a, b, o, 0])
    ends = {t for z in keep for t in z}                     # behaltene Stellen bleiben eigene Stücke: Sie zeigen ihr ganzes Bild
    for t in sorted(ends):
        k = next((i for i, x in enumerate(out) if x[2] is None and x[0] < t < x[1]), None)
        if k is not None:
            a, b, _, h = out[k]
            out[k:k + 1] = [[a, t, None, 0], [t, b, None, h]]
    return out


def plan(project, keep=(), say=lambda f, t="": None):
    """Wie sähe der Umbau aus? keep: [(von, bis)] in Sekunden der Synchronfassung, dort bleibt ihr eigenes Bild (Vorspann mit übersetzten Titeln).
    Rückgabe: dict(share = Anteil mit dem Bild der Referenz, own = Sekunden mit eigenem Bild, dur, line, …)"""
    key = (os.path.abspath(project), os.path.getmtime(project))
    if key in _LAST:
        return _arrange(_LAST[key], keep)
    p = LC.load(project)
    look = LC.looks(p)
    r = Fraction(*p["data"]["ratio"])
    fps = look["fps"] * r                                   # so viele Bilder je Sekunde hat die Synchronfassung, wenn jedes Filmbild einmal zählt
    dur = p["ig"]["duration"]
    say(0.01, "Ausschnitt wird verglichen")
    got = LC.pairs(p, [dict(at=t, shift=0.0) for t in np.linspace(0.04, 0.96, 14) * p["data"]["E_dur"]])
    box, like = LC.framing(got) if len(got) >= 8 else ((0.0, 0.0, 1.0, 1.0), 0.0)
    if like < 0.5:
        raise ValueError("Die Bilder beider Fassungen lassen sich nicht aufeinander legen.")
    with tempfile.TemporaryDirectory(prefix="_schnitt_", dir=os.path.dirname(os.path.abspath(project)), ignore_cleanup_errors=True) as td:
        part = [0.0, 0.0]

        def both(k):
            def f(x):
                part[k] = x
                say(0.03 + 0.55 * min(part), "Beide Fassungen werden Bild für Bild gelesen")
            return f
        with ThreadPoolExecutor(2) as ex:
            e = ex.submit(_read, p["ref"], look["ref"], look["fps"], os.path.join(td, "e"), p["ie"]["duration"], both(0))
            g = ex.submit(_read, p["adj"], look["adj"], fps, os.path.join(td, "g"), dur, both(1))
            E, G = e.result(), g.result()
        say(0.6, "Dieselben Aufnahmen werden gesucht")
        m = Match(E, G, box)
        x, y, w, h = box
        c = [0, *shots(_whole(lambda I, b: (lambda v: _unit(v - v.mean(1, keepdims=True)))(_points(I, b)), G, (x + 0.05 * w, y + 0.05 * h, 0.9 * w, 0.9 * h))), len(G)]
        segs, f_ref = [s for s in p["data"]["segs"] if s["src"] == "de"], float(look["fps"])

        def hint(a, b):
            """Was der Ton schon weiß: Versatz in Bildern"""
            t = ((a + b) / 2 / float(fps) - p["og"]) * float(r)
            return next(([int(round((t - s["d"] + p["oe"]) * f_ref - (a + b) / 2))] for s in segs if s["a"] <= t - s["d"] < s["b"]), [])
        spans, P = list(zip(c, c[1:])), []
        with ThreadPoolExecutor(WORK) as ex:
            for i, z in enumerate(ex.map(lambda s: m.solve(*s, hint(*s)), spans)):
                P += z
                if i % 20 == 0:
                    say(0.6 + 0.3 * i / len(spans), "Dieselben Aufnahmen werden gesucht")

            def again(i):
                """Unsicheres noch einmal mit dem Versatz der Nachbarn versuchen"""
                a, b, o, s, mv = P[i]
                if s >= SURE[0] or b - a < 3:
                    return P[i]
                best = P[i]
                for q in {P[j][2] for j in range(max(0, i - 3), min(len(P), i + 4)) if P[j][2] is not None and P[j][3] >= SURE[0]}:
                    v, q, mv = m.verify(a, b, q)
                    if np.median(v) > best[3] + 0.02:
                        best = [a, b, q, float(np.median(v)), mv]
                return best
            P = list(ex.map(again, range(len(P))))
            joined = []                                     # zusammenhängende Stücke geben gemeinsam ein klareres Bild der Bewegung
            for z in P:
                if joined and joined[-1][2] == z[2] and z[2] is not None and joined[-1][1] == z[0] and min(joined[-1][3], z[3]) >= SURE[0]:
                    l = joined[-1]
                    l[3:] = [(l[3] * (l[1] - l[0]) + z[3] * (z[1] - z[0])) / (z[1] - l[0]), max(l[4], z[4])]
                    l[1] = z[1]
                else:
                    joined.append(list(z))
            P = []
            for i, z in enumerate(ex.map(m.exact, joined)):
                P.append(z)
                if i % 20 == 0:
                    say(0.9 + 0.05 * i / len(joined), "Bewegungen werden verglichen")
        del m
        n, shown = len(G), _shown(G)
        del E, G
    _LAST.clear()
    _LAST[key] = dict(p=p, look=look, fps=fps, box=box, shown=shown, n=n, dur=n / float(fps), raw=P)
    say(0.95, "Plan steht")
    return _arrange(_LAST[key], keep)


def _arrange(x, keep):
    fps, n = float(x["fps"]), x["n"]
    keep = [(int(round(a * fps)), int(round(b * fps))) for a, b in keep]
    line = decide(x["raw"], keep)
    own = sum(b - a for a, b, o, _ in line if o is None)
    return dict(x, keep=keep, line=line, share=1 - own / n, own=own / fps, pieces=len(line))


# ---------------------------------------------------------------------------- Schreiben
def _colours(x):
    """Farben je Stück mit eigenem Bild: gelernt an Bildern ringsum, die beide Fassungen zeigen"""
    line, p, f_ref, fps = x["line"], x["p"], float(x["look"]["fps"]), float(x["fps"])
    both = [q for a, b, o, h in line if o is not None and b - a - h > 20 for q in np.linspace(a + 4, b - h - 5, 1 + min(3, (b - a) // 200)).astype(int) for o in [o]]
    off = {int(q): o for a, b, o, h in line if o is not None for q in both if a <= q < b}
    own = [k for k, z in enumerate(line) if z[2] is None]
    if not off or not own:
        return {}
    near = {k: sorted(off, key=lambda q: abs(q - (line[k][0] + line[k][1]) / 2))[:6] for k in own}
    need = sorted({q for z in near.values() for q in z})

    def pic(q):
        return LC._frame(p["ref"], (q + off[q] + 0.1) / f_ref, *LC.SMALL), LC._frame(p["adj"], (q + 0.1) / fps, *LC.SMALL)
    with ThreadPoolExecutor(8) as ex:
        pics = dict(zip(need, ex.map(pic, need)))
    got = [(i, *pics[q]) for i, k in enumerate(own) for q in near[k] if pics[q][0] is not None and pics[q][1] is not None]
    return dict(zip(own, LC.colours(got, x["box"], len(own))))


def _picture(x, out, say):
    p, look, fps, line = x["p"], x["look"], x["fps"], x["line"]
    v = p["ie"]["video"][0]
    w, h = v["width"] // 2 * 2, v["height"] // 2 * 2
    sar = ff.run([ff.FFPROBE, "-v", "error", "-select_streams", "V:0", "-show_entries", "stream=sample_aspect_ratio", "-of", "csv=p=0", p["ref"]], check=False).stdout.strip().strip(",").replace(":", "/")
    sar = sar if re.fullmatch(r"[1-9]\d*/[1-9]\d*", sar) else "1/1"
    x0, y0, bw, bh = x["box"]
    x1, y1, x0, y0 = min(1.0, x0 + bw), min(1.0, y0 + bh), max(0.0, x0), max(0.0, y0)
    crop = f"hqdn3d=2:1.5:3:3,crop=iw*{x1 - x0:.5f}:ih*{y1 - y0:.5f}:iw*{x0:.5f}:ih*{y0:.5f}:exact=1,"
    size, cols = w * h * 3 // 2, _colours(x)
    whole = ""
    if x["keep"]:                                           # behaltene Stellen ohne Beschnitt, sonst fehlen Titel am Rand. Nur schwarze Balken fallen weg
        cx, cy, cw, ch = x["shown"]
        big = min(1.0, bw / cw, bh / ch)
        fw, fh = (min(o, int(round(o * c / b * big / 2)) * 2) for o, c, b in ((w, cw, bw), (h, ch, bh)))
        whole = f"hqdn3d=2:1.5:3:3,crop=iw*{cw:.5f}:ih*{ch:.5f}:iw*{cx:.5f}:ih*{cy:.5f}:exact=1,scale={fw}:{fh}:flags=lanczos,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,"

    def start(s):
        a, b, o, hold = s
        path, rate, flt, more = (p["adj"], fps, look["adj"], crop) if o is None else (p["ref"], look["fps"], look["ref"], "")
        t0, n = (a + (o or 0)) / float(rate), b - a - hold
        if o is None and any(u <= a and b <= v for u, v in x["keep"]):
            more = whole
        lead, half = min(t0, 0.5), 0.4 / float(rate)
        vf = f"{flt}trim=start={max(0.0, lead - half):.4f},setpts=PTS-{max(0.0, lead):.6f}/TB,fps=fps={rate}:start_time=0:round=near,{more}scale={w}:{h}:flags=lanczos,format=yuv420p"
        return subprocess.Popen([ff.FFMPEG, "-v", "error", "-nostdin", "-ss", f"{t0 - lead:.4f}", "-t", f"{n / float(rate) + lead + 1:.3f}", "-i", path, "-map", "0:V:0", "-an", "-sn", "-vf", vf, "-frames:v", str(n),
                                 "-fps_mode", "passthrough", "-f", "rawvideo", "pipe:1"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=size, **ff._POPEN_KW)
    enc = subprocess.Popen([ff.FFMPEG, "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "yuv420p", "-s", f"{w}x{h}", "-r", str(fps), "-i", "pipe:0", "-vf", f"setsar={sar}", "-c:v", "libx264", "-preset", "medium",
                            "-crf", str(LC.CRF), "-pix_fmt", "yuv420p", out], stdin=subprocess.PIPE, stderr=subprocess.PIPE, **ff._POPEN_KW)
    ahead, done = [], 0
    try:
        for k, s in enumerate(line):
            while len(ahead) < 4 and k + len(ahead) < len(line):
                ahead.append(start(line[k + len(ahead)]))
            q, n, want, last = ahead[0], 0, s[1] - s[0], None
            while n < want and len(b := q.stdout.read(size)) == size:
                last = LC._paint(b, w, h, cols[k]) if k in cols else b
                enc.stdin.write(last)
                n += 1
                if n % 48 == 0:
                    if ff.CANCEL.is_set():
                        raise ff.Cancelled()
                    say((done + n) / x["n"])
            ahead.pop(0)
            q.stdout.close()
            q.wait()
            if last is None or n < 0.9 * (want - s[3]) - 3:
                raise RuntimeError(f"Ein Stück Bild ließ sich nicht lesen ({ff.fmt_time(s[0] / float(fps), ms=False)}).")
            for _ in range(want - n):                       # stehendes Bild, damit der Ton an seinem Platz bleibt
                enc.stdin.write(last)
            done += want
        enc.stdin.close()
        err = enc.stderr.read().decode("utf-8", "replace")
        if enc.wait():
            raise RuntimeError("Das Bild ließ sich nicht schreiben: " + ff.anon(err)[-300:])
    finally:
        for q in ahead + [enc]:
            if q.poll() is None:
                ff.kill(q)
                q.wait()


def build(project, out=None, keep=(), say=lambda f, t="": None):
    """Fassung schreiben. Rückgabe: wie plan, dazu out"""
    x = plan(project, keep, lambda f, t="": say(0.4 * f, t))
    if x["share"] < LEAST:
        raise ValueError(f"Nur {x['share'] * 100:.0f} % der Synchronfassung gibt es auch im Bild der Referenz. Dafür lohnt sich der Umbau nicht.")
    p = x["p"]
    out = out or PF.stem(project) + " - Schnitt der Synchronfassung.mkv"
    a = p["ig"]["audio"][p["job"]["de_track"]]
    lang = p["job"].get("adj_lang") or "de"
    with tempfile.TemporaryDirectory(prefix="_schnitt_", dir=os.path.dirname(os.path.abspath(out)), ignore_cleanup_errors=True) as td:
        vid, new = os.path.join(td, "bild.mkv"), os.path.join(td, "neu.mkv")
        _picture(x, vid, lambda f: say(0.4 + 0.55 * f, "Bild wird geschnitten und kodiert"))
        say(0.96, "Datei wird geschrieben")
        ff.run([ff.FFMPEG, "-v", "error", "-nostdin", "-y", "-i", vid, *ff.inp(p["adj"]), "-map", "0:v", "-map", f"1:a:{p['job']['de_track']}", "-map_metadata", "-1", "-map_chapters", "1", "-c:v", "copy",
                "-c:a", "flac" if a["codec"].startswith("pcm_") else "copy", "-metadata:s:a:0", "language=" + (TR.BY_CODE[lang][2] if lang in TR.BY_CODE and len(TR.BY_CODE[lang]) > 2 and isinstance(TR.BY_CODE[lang][2], str) else lang),
                "-metadata:s:a:0", "title=" + TR.lang_name(lang), "-disposition:a:0", "default", new])
        os.replace(new, out)
    say(1.0, "Fertig")
    return dict(x, out=out)


def _twice(x):
    """Gleiche Kulisse und Haltung, aber andere Bewegung über weite Strecken: Der Film wurde für jede Sprache eigens gedreht"""
    near = sum(b - a for a, b, o, s, mv in x["raw"] if o is not None and LIKE <= s < 0.8 and mv < 0.15)
    return x["share"] < 0.7 and near > 0.22 * x["n"]


def spans(texts):
    """„0:00-1:52“ -> [(0.0, 112.0)]"""
    out = []
    for x in texts:
        try:
            a, b = (sum(float(v.replace(",", ".")) * 60 ** k for k, v in enumerate(reversed(t.strip().split(":")))) for t in str(x).split("-"))
        except ValueError:
            a = b = 0.0
        if b <= a:
            raise ValueError("Zeiten bitte wie 0:00-1:52 angeben.")
        out.append((a, b))
    return tuple(out)


def told(x):
    """Das Ergebnis in einem Satz"""
    dur, own, pct = ff.fmt_time(x["dur"], ms=False), ff.fmt_time(x["own"], ms=False), round(x["share"] * 100)
    if "out" in x:
        return f"Der Synchronton läuft durch, {dur} lang. {pct} % des Bildes kommen aus der Referenz, {own} zeigen das Bild der Synchronfassung."
    if _twice(x):
        return f"Nur {pct} % der Synchronfassung gibt es auch im Bild der Referenz. Viele Szenen sehen ähnlich aus, sind aber anders gedreht: Der Film entstand wohl in zwei Sprachfassungen."
    return f"So liefe der Synchronton durch, {dur} lang. {pct} % des Bildes kämen aus der Referenz, {own} zeigten das Bild der Synchronfassung."
