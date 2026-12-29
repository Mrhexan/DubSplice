"""Läuft das Bild in beiden Fassungen ohne einen Schnitt durch? Dann gehört der Ton als Ganzes dazu, auch wenn die Geräusche etwas anderes sagen.

Bei manchen Synchronfassungen wurde die Musik beim Mischen Szene für Szene neu angelegt. Sie ist am klarsten zu messen, liegt aber nicht dort, wo sie im
Original liegt. Wer ihr folgt, schneidet den Film in viele Stücke und schiebt dabei die Dialoge vom Bild weg. Entschieden wird nach dem Bild und den Stimmen:
Nur wenn das Bild eine einzige Gerade ergibt und die Stimmen dort deutlich besser sitzen, gilt diese Gerade."""
from fractions import Fraction

import numpy as np

from . import analysis as A, control as CT, ff, video as VID

STEP, LOOK = 60.0, 40.0         # s: alle STEP s ein Stück von LOOK s Bild
WIDE = 2.0                      # s: so weit neben dem bisherigen Versatz wird gesucht
GOOD, NEAR, SHARE = 0.8, 0.06, 0.92     # Bildgüte, s um die Gerade, und so viele Stücke müssen darauf liegen
LEAST, LESS = 40.0, 0.35        # s versetzter Dialog, ab denen sich die Frage stellt, und so viel davon darf höchstens bleiben
SNAP = 6e-6                     # so nah gilt ein bekanntes Tempo


def fit(vE, vG, segs, E_dur):
    """Gerade durch die Lage des Bildes: (Steigung, Versatz bei 0, Anteil der Stücke darauf) oder None"""
    de = [s for s in segs if s["src"] == "de" and not s.get("alt")]
    if vE is None or vG is None or not de or E_dur < 10 * STEP:
        return None
    lo, hi = min(s["a"] for s in de), max(s["b"] for s in de)
    at, n = [], 0
    for a in np.arange(lo + 10, hi - LOOK - 10, STEP):
        if ff.CANCEL.is_set():
            raise ff.Cancelled()
        ds = [s["d"] for s in de if s["a"] < a + LOOK and s["b"] > a] or [min(de, key=lambda s: abs(s["a"] - a))["d"]]
        got = [x for x in VID.align_shots(vE, vG, a, a + LOOK, min(ds) - WIDE, max(ds) + WIDE) if x[2] is not None and x[3] >= GOOD and x[1] - x[0] > 6]
        n += 1
        at += [((u + w) / 2, d, n) for u, w, d, _ in got]
    if n < 10 or len({x[2] for x in at}) < SHARE * n:
        return None
    t, d = np.array([x[0] for x in at]), np.array([x[1] for x in at])
    # Der mittlere Anstieg zwischen weit entfernten Punkten ist gegen einzelne Ausreißer unempfindlich
    i, j = np.triu_indices(len(t), 1)
    far = t[j] - t[i] > 0.3 * (t[-1] - t[0])
    s = float(np.median((d[j] - d[i])[far] / (t[j] - t[i])[far]))
    b = float(np.median(d - s * t))
    for _ in range(3):
        ok = np.abs(d - s * t - b) < NEAR
        if ok.sum() < SHARE * len(t):
            return None
        s, b = (float(x) for x in np.polyfit(t[ok], d[ok], 1))
    return s, b, float((np.abs(d - s * t - b) < NEAR).mean())


def pieces(s, b, E_dur, G_dur, step=15.0):
    """Die Gerade als Schnittliste, nur zum Messen"""
    a, end = max(0.0, -b / (1 + s)), min(E_dur, (G_dur - b) / (1 + s))
    out, x = [dict(src="en", a=0.0, b=a)] if a > 0 else [], a
    while x < end - 0.01:
        y = min(x + step, end)
        out.append(dict(src="de", a=x, b=y, d=s * (x + y) / 2 + b))
        x = y
    return out + ([dict(src="en", a=x, b=E_dur)] if x < E_dur else [])


def tempo(ratio, s):
    """Tempofaktor, mit dem die Gerade waagrecht liegt"""
    want = float(ratio) / (1 + s)
    known = min((Fraction(c) for c, _ in A.TEMPO_CANDIDATES), key=lambda c: abs(float(c) / want - 1))
    known = min((known, Fraction(1)), key=lambda c: abs(float(c) / want - 1))
    return known if abs(float(known) / want - 1) < SNAP else Fraction(want).limit_denominator(20000)


def _weight(late):
    return sum((x["b"] - x["a"]) * (1.0 if x["sure"] else 0.5) for x in late)


def find(res, segs, sound):
    """Soll statt der Schnittliste die ganze Spur an einem Stück laufen? dict(ratio, d, was, now, share, cuts) oder None"""
    v = res.get("voices")
    if not v or v[0] is None or v[1] is None or res.get("vE") is None or res.get("vG") is None:
        return None
    was = _weight(CT.dialogs(*v, segs, sound))
    if was < LEAST:                             # die Dialoge sitzen schon: Dann bleibt alles, wie es ist
        return None
    line = fit(res["vE"], res["vG"], segs, res["E_dur"])
    ff.dbg(f"[Gerade] {was:.0f} s Dialog versetzt, Bild: {line}")
    if line is None:
        return None
    s, b, share = line
    new = pieces(s, b, res["E_dur"], res["G_dur"])
    now = _weight(CT.dialogs(*v, new, sound))
    fits = [float(CT.lags(v[0], CT.joined(*v, x))[3].mean()) for x in (segs, new)]
    ff.dbg(f"[Gerade] dort {now:.0f} s versetzt, Stimmen {fits[0]:.3f} -> {fits[1]:.3f}")
    if now > LESS * was or fits[1] <= fits[0]:
        return None
    r = tempo(res["ratio"], s)
    # Versatz im neuen Tempo: gleiche Stelle der Aufnahme in der Mitte des Films
    t = res["E_dur"] / 2
    d = (t + s * t + b) / float(res["ratio"]) * float(r) - t
    return dict(ratio=r, d=float(d), was=round(was), now=round(now), share=share, cuts=sum(x["src"] == "de" for x in segs) - 1)


def plan(old, d, E_dur, G_dur):
    """Zuordnung aus einem einzigen Stück"""
    return [dict(old[0], start=max(0.0, -d), end=min(E_dur, G_dur - d), d=d, d_fine=d, chunks=[], anchors=[], cut_in=0.5, cut_out=0.5, pure_in=False, kind_in=None, reorder=False, pid=0, bid_out=0,
                 n_anchor=0, by_picture=True, by_sound=None)]


def whole(p, dur):
    """Projektdatei p: Läuft der Film nach dieser Regel an einem Stück, und hat ihn seither niemand zerschnitten?"""
    ds = [s["d"] for s in p.get("segs") or [] if s["src"] == "de"]
    return bool(p.get("steady")) and bool(ds) and max(ds) - min(ds) < 0.05 and abs(p["E_dur"] - dur) < 2
