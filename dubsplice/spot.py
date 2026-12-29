"""Hier stimmt's nicht: Der Nutzer hört an einer Stelle, dass der Ton nicht passt. Gemessen wird nur die Umgebung, dafür mit allem, was es gibt.

Die Automatik verwirft, was sie nicht sicher weiß. Hier ist schon bekannt, dass etwas falsch ist, und ein Mensch entscheidet. Deshalb kommen auch schwächere
Treffer auf die Liste, geordnet danach, wie viel für sie spricht. Zu jedem gehört, von wo bis wo er gilt: Oft liegt nur ein Teil eines Stücks daneben."""
import numpy as np

from . import anchor as AN, control as CT, edits as ED, ff, remeasure as RM, track as TK

REACH, FAR = 25.0, 120.0        # s: so weit um den jetzigen Versatz wird gesucht
AROUND = 90.0                   # s: so weit reicht eine Berichtigung höchstens nach beiden Seiten
WIDE = 2 * AROUND + 10          # s: längster Bereich
MOST = 3                        # Vorschläge
SAME = 0.12                     # s: so nah beieinander ist es derselbe Vorschlag
LEAST = 2.0                     # s: kürzer wird nichts umgelegt
HALVES = ((3.0, 1.0), (6.0, 0.85), (12.0, 0.6))     # s und Gewicht: kurze Fenster finden kurze Stücke, lange sind sicherer
CLOSE, WAY = 0.3, 0.012         # Gleichstand: für den Versatz eines Stücks daneben spricht mehr, gegen jede Sekunde Entfernung etwas
ENOUGH = 0.45                   # so viel muss für einen Vorschlag sprechen
CUT = 6.0                       # so viel Gewinn darf ein vorhandener Schnitt als Grenze kosten
WANDER, SPREAD = 1200.0, 0.12   # s: so weit im Umkreis wird geprüft, ob Musik und Geräusche für sich laufen, und so stark müssen sie schwanken
APART, LITTLE = 0.6, 0.2        # s und Gewicht: Bestätigt das Bild die jetzige Lage, zählen Geräusche für kleine Verschiebungen nur so viel
RIGHT = 1.2                     # ab hier spricht so viel für die jetzige Lage, dass wir es sagen


class Near:
    """Beide Tonspuren um eine Stelle, als Klangänderung und als Sprechrhythmus"""

    def __init__(self, sound, voices, t, d, reach, E_dur, G_dur):
        self.sound, self.voices, self.d, self.reach = sound, voices, d, reach
        self.a, self.b = max(0.0, t - AROUND - 15), min(E_dur, t + AROUND + 15)
        self.u, v = max(0.0, self.a + d - reach - 1), min(G_dur, self.b + d + reach + 1)
        cut = lambda x, p, q: np.asarray(x[int(p * TK.SR):int(q * TK.SR)], np.float32)
        self.E, self.G = RM.flux(cut(sound[0], self.a, self.b)), RM.flux(cut(sound[1], self.u, v))

    def fit(self, a, b, d):
        """Übereinstimmung der Geräusche je 10 ms im Bereich a..b"""
        i = np.arange(int(round((a - self.a) * RM.HZ)), int(round((b - self.a) * RM.HZ)))
        j = i + int(round((self.a + d - self.u) * RM.HZ))
        ok, v = (i >= 0) & (i < len(self.E)) & (j >= 0) & (j < len(self.G)), np.zeros(len(i), np.float32)
        v[ok] = (self.E[i[ok]] * self.G[j[ok]]).mean(1)
        return v

    def curve(self, a, b):
        """Wie weit ragt jeder Versatz aus dem Zufall? (erster Versatz, Höhe je 10 ms) oder None"""
        i, j = max(0, int((a - self.a) * RM.HZ)), min(len(self.E), int((b - self.a) * RM.HZ))
        o = int(round((self.a - self.u) * RM.HZ))                   # Versatz 0 in B
        lo, hi = max(0, i + o + int((self.d - self.reach) * RM.HZ)), min(len(self.G), j + o + int((self.d + self.reach) * RM.HZ))
        n = hi - lo - (j - i)
        if j - i < 2 * RM.HZ or n < 2 * RM.HZ:
            return None
        f, g = self.E[i:j] - self.E[i:j].mean(0), self.G[lo:hi] - self.G[lo:hi].mean(0)
        N = 1 << int(np.ceil(np.log2(len(g) + len(f))))
        c = np.fft.irfft((np.fft.rfft(g, N, axis=0) * np.conj(np.fft.rfft(f, N, axis=0))).sum(1), N)[:n]
        c -= np.median(c)
        return (lo - i - o) / RM.HZ, c / (np.median(np.abs(c)) * 1.48 + 1e-9)

    def talk(self, a, b, d):
        """Gleicher Sprechrhythmus in a..b? -1 bis 1, None ohne genug Sprache"""
        if self.voices is None:
            return None
        pE, pG = self.voices
        i, j, k = max(0, int(a * CT.HZ)), int(b * CT.HZ), int(round(d * CT.HZ))
        w, g = pE[i:j], pG[max(0, i + k):max(0, j + k)]
        if len(w) != len(g) or len(w) < 2 * CT.HZ or w.std() < 0.15 or g.std() < 0.1:
            return None
        return float(np.corrcoef(w, g)[0, 1])


def _peaks(z, first, n, least):
    """Die n höchsten Gipfel: [(Versatz, Höhe)]"""
    z, out = z.copy(), []
    for _ in range(n):
        k = int(z.argmax())
        if z[k] < least:
            break
        out.append((first + k / RM.HZ, float(z[k])))
        z[max(0, k - 15):k + 16] = -9
    return out


def _height(curves, d):
    """Höhe des Geräuschgipfels am Versatz d, im besten der Fenster. Lange zählen weniger: Darin stecken auch die Stücke daneben"""
    top = 0.0
    for first, z, w in curves:
        k = int(round((d - first) * RM.HZ))
        if 0 <= k < len(z):
            top = max(top, w * float(z[max(0, k - 3):k + 4].max()))
    return top


def _beside(segs, t, d, reach=90.0, n=4):
    """Versätze der Stücke ringsum, die nächsten zuerst: Meist gehört eine falsche Stelle noch zum Stück davor oder schon zu dem danach"""
    out, far = [], lambda s: max(s["a"] - t, t - s["b"], 0)
    for s in sorted((s for s in segs if s["src"] == "de" and not (s.get("alt") or s.get("room"))), key=far):
        if far(s) > reach or len(out) == n:
            break
        if all(abs(s["d"] - x) > 0.04 for x in [d, *out]):
            out.append(s["d"])
    return out


def _reach_of(near, segs, t, d, E_dur, G_dur):
    """Von wo bis wo passt der Versatz d um t besser als das, was jetzt läuft? (a, b, gemessen?)"""
    lo, hi = max(near.a, t - AROUND, -d), min(near.b, t + AROUND, G_dur - d, E_dur)
    fixed = [s for s in segs if s.get("manual") or s.get("alt")]                # eigene Entscheidungen des Nutzers bleiben
    lo, hi = max([lo, *(s["b"] for s in fixed if s["b"] <= t)]), min([hi, *(s["a"] for s in fixed if s["a"] > t)])
    if hi - lo < LEAST:
        return None
    n = int(round((hi - lo) * RM.HZ))
    now = np.full(n, RM.FOREIGN, np.float32)
    here = np.full(n, np.nan)
    for s in segs:
        x, y = max(lo, s["a"]), min(hi, s["b"])
        if y > x and s["src"] == "de":
            i = int(round((x - lo) * RM.HZ))
            f = near.fit(x, y, s["d"])[:n - i]
            now[i:i + len(f)], here[i:i + len(f)] = f, s["d"]
    gain = near.fit(lo, hi, d)[:n] - now
    if near.voices is not None:                         # wo beide Fassungen eigene Geräusche haben, bleiben nur die Sprechpausen
        pE, pG = near.voices
        T = lo + np.arange(n) / RM.HZ
        at = lambda p, x: p[np.clip((np.nan_to_num(x, nan=-1) * CT.HZ).astype(int), 0, len(p) - 1)]
        e = at(pE, T) - 0.5
        old = np.where(np.isnan(here), 0.0, at(pG, T + np.nan_to_num(here)) - 0.5)
        gain = gain + 0.5 * e * (at(pG, T + d) - 0.5 - old)
    free = gain.copy()
    free[np.abs(here - d) < 0.03] = -0.02
    gain = gain - 0.02
    gain[np.abs(here - d) < 0.03] = -0.02               # liegt schon dort
    k = min(n - 1, max(0, int((t - lo) * RM.HZ)))
    left, right, l2, r2 = np.cumsum(gain[:k + 1][::-1]), np.cumsum(gain[k:]), np.cumsum(free[:k + 1][::-1]), np.cumsum(free[k:])
    i, j = k - int(left.argmax()), k + int(right.argmax())
    cuts = [int((x - lo) * RM.HZ) for x in {s["a"] for s in segs} if lo < x < hi]
    def there(edge, lost):                              # Ein vorhandener Schnitt ist die wahrscheinlichere Grenze, solange die Messung nicht klar dagegen spricht
        best = min(cuts, key=lost, default=None)
        return best if best is not None and lost(best) < CUT else edge
    p, q = i, j
    i = there(p, lambda x: float(l2[k - p] - l2[k - x]) + abs(x - p) / RM.HZ / 8 if x <= k else 1e9)
    j = there(q, lambda x: float(r2[q - k] - r2[x - k]) + abs(x - q) / RM.HZ / 8 if x >= k else 1e9)
    a, b, won = lo + i / RM.HZ, lo + j / RM.HZ, float(left.max() + right.max())
    if b - a < LEAST or won < 4:                        # Messung sagt nichts: das ganze Stück, sonst die Umgebung
        s = next((s for s in segs if s["a"] <= t < s["b"]), None)
        a, b = (max(lo, s["a"]), min(hi, s["b"])) if s else (lo, hi)
        return a, b, False
    a, b = (lo if a - lo < 0.05 else RM._border(segs, near.sound, a, d)), (hi if hi - b < 0.05 else RM._border(segs, near.sound, b, d))
    a, b = max(lo, a), min(hi, b)
    return (a, b, True) if b - a >= LEAST and a <= t <= b else (max(lo, t - 5), min(hi, t + 5), False)


def _whole(segs, sound, t):
    """Um so viel liegt die ganze Spur neben den Geräuschen: Der Schnittplan kann insgesamt verschoben sein, damit der Ton zum Bild passt. Sekunden, 0 ohne klaren Wert"""
    long = sorted((s for s in segs if s["src"] == "de" and not s.get("alt") and s["b"] - s["a"] >= 8), key=lambda s: abs((s["a"] + s["b"]) / 2 - t))[:16]
    got = []
    for s, m in zip(long, TK.measure(*sound, [(m - 4, m + 4, s["d"]) for s in long for m in [(s["a"] + s["b"]) / 2]], reach=0.15) if long else ()):
        if m is not None and (k := m[1].argmax(1)[m[1].max(1) >= TK.STRONG]).size:
            got.append((float(np.median(k)) - (m[1].shape[1] - 1) // 2) / 1000)
    mid = float(np.median(got)) if got else 0.0
    return mid if len(got) >= 4 and abs(mid) > 0.01 and np.mean(np.abs(np.array(got) - mid) < 0.02) >= 0.6 else 0.0


def _loose(segs, sound, t):
    """Wandern Musik und Geräusche innerhalb eines durchgehenden Stücks? Dann hat das Studio sie eigens angelegt, und sie sagen nichts über die Lage der Stimmen"""
    spots = [(m, s["d"]) for s in segs if s["src"] == "de" and not s.get("alt") and s["b"] - s["a"] >= 90 for m in np.arange(s["a"] + 5, s["b"] - 5, 20.0) if abs(m - t) < WANDER]
    got = []
    for m in TK.measure(*sound, [(x - 4, x + 4, d) for x, d in spots], reach=0.4) if spots else ():
        k = m[1].argmax(1)[m[1].max(1) >= TK.STRONG] if m is not None else ()
        if len(k) >= 2 and np.ptp(k) <= 30:             # die Fenster sind sich einig, sonst war es Zufall
            got.append(float(np.median(k)) / 1000)
    return len(got) >= 8 and float(np.subtract(*np.percentile(got, [85, 15]))) > SPREAD


def look(segs, t, sound, *a, **k):
    """Siehe _look. Gerechnet wird in der Zeit der Geräusche, heraus kommen Versätze, die zum Schnittplan passen"""
    loose = _loose(segs, sound, t)
    by = 0.0 if loose else _whole(segs, sound, t)
    r = _look([dict(s, d=s["d"] + by) if s["src"] == "de" else s for s in segs], t, sound, *a, loose=loose, **k)
    r["d"] = round(r["d"] - by, 3)
    for x in r["rows"]:
        x["d"] = round(x["d"] - by, 3)
    return r


def _look(segs, t, sound, voices, E_dur, G_dur, en=None, de=None, span=None, far=False, near_too=True, loose=False):
    """Was könnte an der Stelle t richtig sein? span: (a, b), wenn der Nutzer den Bereich selbst gewählt hat. en, de: anchor.Source mit Bild oder None.
    -> dict(d, now=wie viel für die jetzige Lage spricht, fits=jetzige Lage ist gut belegt, rows=[dict(a, b, d, why=[...], score, measured)])"""
    reach = FAR if far else REACH
    s = next((s for s in segs if s["a"] <= t < s["b"]), None)
    own = s if s is not None and s["src"] == "de" and not s.get("alt") else min((x for x in segs if x["src"] == "de" and not x.get("alt")), key=lambda x: max(x["a"] - t, t - x["b"], 0), default=None)
    if own is None:
        return dict(d=0.0, now=0.0, fits=False, rows=[])
    d0, runs = own["d"], s is own
    near = Near(sound, voices, t, d0, reach, E_dur, G_dur)
    wins = [(*span, 1.0)] if span else [(max(0.0, t - h), min(E_dur, t + h), w) for h, w in HALVES]
    curves = [(*c, w) for a, b, w in wins if (c := near.curve(a, b))]
    wide = span or (max(0.0, t - 8), min(E_dur, t + 8))
    found = [(d, "sound") for first, z, _ in curves for d, _ in _peaks(z, first, 5 if far else 4, 5.0)]
    if voices is not None:
        found += [(d, "speech") for w in (wide, (max(0.0, t - 4), min(E_dur, t + 4))) for d, _ in AN.rhythm(*voices, *w, d0, 4, reach)]
    look_of = {}
    if en is not None and de is not None:
        p, q = (max(span[0], t - 5), min(span[1], t + 5)) if span else (max(0.0, t - 4), min(E_dur, t + 4))
        vE, vG = en.window(p - 1, q + 1), de.window(p + d0 - reach - 1, q + d0 + reach + 1)
        if vE is not None and vG is not None:
            for d, like, points in AN.candidates(vE, vG, p, q, d0 - reach, d0 + reach, 4):
                if like >= AN.MATCH:
                    look_of[d] = min(1.0, max(0.0, points / 1.5))
                    found.append((d, "picture"))
    beside = []
    if near_too:
        beside = _beside(segs, t, d0)
        found += [(d, "near") for d in beside]
    a, b = span or (max(0.0, t - 6), min(E_dur, t + 6))
    fine = {}

    def rated(d):
        z, r, v = _height(curves, d), near.talk(*wide, d), max((x for o, x in look_of.items() if abs(o - d) < 0.2), default=0.0)
        parts = dict(sound=(LITTLE if loose else 1.0) * float(np.log2(max(z, 4.0) / 4)), speech=float(np.clip(((r or 0.0) - 0.25) / 0.45, 0, 1)), picture=v)
        return parts, 1.2 * parts["sound"] + 0.8 * parts["speech"] + 0.7 * parts["picture"]
    # Musik und Geräusche legt ein Studio manchmal neu an, dann wandern sie gegen Bild und Stimmen. Die Lage entscheiden Bild und Stimmen
    seen = runs and max((x for o, x in look_of.items() if abs(o - d0) < 0.06), default=0.0) >= 0.6
    said = near.talk(*wide, d0)

    def beds(d):
        r = near.talk(*wide, d)
        return not loose and seen and 0.04 <= abs(d - d0) < APART and not any(x >= 0.6 for o, x in look_of.items() if abs(o - d) < 0.06 and abs(o - d0) >= 0.06) and (r is None or said is None or r < said + 0.1)
    now = rated(d0)[1] + CLOSE + 0.3 * (not loose and AN.refine(sound, a, b, d0)[1]) if runs else 0.0         # gleiche Maßstäbe wie für die Vorschläge
    rows = []
    for d, _ in found:
        d, sure = (d, False) if loose else fine.setdefault(round(d, 2), AN.refine(sound, a, b, d))
        d = min((x for x in beside if abs(x - d) < 0.08), key=lambda x: abs(x - d), default=d)          # wie das Stück daneben, das schon genau liegt
        if a + d < 0 or b + d > G_dur or runs and abs(d - d0) < (0.2 if loose and d not in beside else 0.04):          # feiner lassen sich Bild und Sprechpausen allein nicht messen
            continue
        parts, score = rated(d)
        score += 0.3 * sure + CLOSE * (d in beside) - WAY * abs(d - d0)
        if beds(d):
            score -= (1 - LITTLE) * 1.2 * parts["sound"] + 0.3 * sure
            parts["sound"] = 0.0
        same = next((x for x in rows if abs(x["d"] - d) < SAME), None)
        if same is None:
            rows.append(dict(d=d, score=score, why=[k for k, x in parts.items() if x > 0.25]))
        elif score > same["score"]:
            same.update(d=d, score=score, why=[k for k, x in parts.items() if x > 0.25])
    out = []
    for x in sorted(rows, key=lambda x: -x["score"]):
        by = any(abs(x["d"] - o) < SAME for o, k in found if k == "near")
        if len(out) == MOST or x["score"] < ENOUGH and not by:
            continue
        r = (*span, True) if span else _reach_of(near, segs, t, x["d"], E_dur, G_dur)
        if r is None:
            continue
        out.append(dict(a=round(float(r[0]), 3), b=round(float(r[1]), 3), d=round(float(x["d"]), 3), why=x["why"] + ["near"] * by, score=round(float(x["score"]), 2), measured=bool(r[2])))
    ff.dbg(f"[Stelle] {ff.fmt_time(t)}: jetzt {d0:+.3f} s ({now:.2f}), " + ", ".join(f"{x['d']:+.3f} s {x['score']:.2f} {'+'.join(x['why'])} {x['a']:.1f}–{x['b']:.1f}" for x in out))
    return dict(d=d0, now=round(float(now), 2), fits=runs and now >= RIGHT and (not out or now >= out[0]["score"]), rows=out)


def applied(segs, row):
    """Schnittliste mit einem Vorschlag"""
    return ED.tidy(AN.apply(segs, row["a"], row["b"], row["d"]))


WHY = dict(sound="gleiche Geräusche", speech="gleicher Sprechrhythmus", picture="gleiches Bild", near="wie ein Stück in der Nähe")


def told(r, t):
    """Ergebnis als Text"""
    at = lambda x: ff.fmt_time(x, ms=False)
    if not r["rows"]:
        return f"{at(t)}: " + ("Nichts Besseres gefunden, die Messung spricht für die jetzige Lage." if r["fits"] else "Nichts Passendes gefunden. Vielleicht fehlt die Stelle in dieser Fassung.")
    line = lambda x: f"Ton {abs(x['d'] - r['d']):.2f} s {'früher' if x['d'] > r['d'] else 'später'}, {at(x['a'])} bis {at(x['b'])}: ".replace(".", ",") + ", ".join(WHY[k] for k in x["why"])
    return "\n".join([f"{at(t)}: " + ("Die Messung spricht eher für die jetzige Lage. Sonst möglich:" if r["fits"] else "Das könnte besser passen:"), *(f"{i}. {line(x)}" for i, x in enumerate(r["rows"], 1))])


def of_project(project, t, far=False):
    """Eine Stelle in einem fertigen Film nachmessen. Beide Quellen müssen da sein, geändert wird nichts. -> Ergebnis von look"""
    import json
    import os
    from . import tidyname as TN
    from .jobs import Job, de_pre, en_pre
    from .project import load_project
    with open(project, encoding="utf-8") as f:
        j = {k: v for k, v in json.load(f)["job"].items() if k in Job.__dataclass_fields__}
    j.update(en_path=TN.now(j["en_path"]), de_path=TN.now(j["de_path"]))
    for p in (j["en_path"], j["de_path"]):
        if not os.path.isfile(p):
            raise FileNotFoundError(TN.gone(p))
    job = Job(**j)
    res, segs = load_project(project, job, lambda m: None, [])
    ie, ig = ff.probe(job.en_path), ff.probe(job.de_path)
    ea, da = ie["audio"][job.en_track], ig["audio"][job.de_track]
    sound = ff.read_all_mono(job.en_path, ea["rel"], TK.SR, en_pre(job)), ff.read_all_mono(job.de_path, da["rel"], TK.SR, de_pre(job, res["ratio"], da))
    ends = [len(x) / TK.SR for x in sound]
    if not 0 <= t < ends[0]:
        raise ValueError(f"Diese Zeit gibt es im Film nicht, er dauert {ff.fmt_time(ends[0], ms=False)}.")
    see = [AN.Source(job.en_path, ea["start_time"] - ie["start_time"]), AN.Source(job.de_path, da["start_time"] - ig["start_time"], res["ratio"])] if ie["video"] and ig["video"] else [None, None]
    return look(segs, t, sound, [CT.voice(x) for x in sound], *ends, *see, far=far)
