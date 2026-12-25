"""Schnittliste von Hand ändern, ohne Oberfläche: Quelle oder Lautstärke eines Bereichs, kurze Einfügungen zurücknehmen, ganz ohne Schnitte."""
import numpy as np

from . import ff

MIN_S = 0.04           # kürzestes Stück


def boundaries(segs):
    return [segs[i]["a"] for i in range(1, len(segs))]


def _same(x, y):
    return (x["src"] == y["src"] and abs(x["a"] - y["a"]) < 1e-9 and abs(x["b"] - y["b"]) < 1e-9 and
            abs(x.get("d", 0.0) - y.get("d", 0.0)) < 1e-9 and abs(x.get("gain", 0.0) - y.get("gain", 0.0)) < 1e-9
            and abs(x.get("xf", 0.0) - y.get("xf", 0.0)) < 1e-9)


def diff_range(old, new):
    """Zeitbereich, in dem sich zwei Schnittlisten unterscheiden (None = gleich)."""
    n = min(len(old), len(new))
    i = 0
    while i < n and _same(old[i], new[i]):
        i += 1
    if i == len(old) == len(new):
        return None
    j = 0
    while j < n - i and _same(old[-1 - j], new[-1 - j]):
        j += 1
    ts = []
    for L in (old, new):
        mid = L[i:len(L) - j]
        if mid:
            ts += [mid[0]["a"], mid[-1]["b"]]
        if i > 0:
            ts.append(L[i - 1]["b"])
        if j > 0:
            ts.append(L[len(L) - j]["a"])
    return (min(ts), max(ts)) if ts else None


def merge_same(segs):
    """Gleiche Nachbarn zusammenfassen (gleiche Quelle und – bei Deutsch – gleicher Versatz)."""
    out = []
    for s in segs:
        if out and out[-1]["src"] == s["src"] and (s["src"] != "de" or abs(out[-1]["d"] - s["d"]) < 1e-6) \
                and not s.get("check") and not out[-1].get("check") and not s.get("split"):
            out[-1]["b"] = s["b"]
            continue
        out.append(s)
    return out


def neighbour_de(segs, i):
    """Nächstes deutsches Stück (zuerst links, dann rechts)."""
    for j in list(range(i - 1, -1, -1)) + list(range(i + 1, len(segs))):
        if segs[j]["src"] == "de":
            return segs[j]
    return None


def neighbour_d(segs, i):
    nb = neighbour_de(segs, i)
    return nb["d"] if nb else 0.0


def _make_de(s, segs, i):
    nb = neighbour_de(segs, i)
    s["d"] = s.get("orig_d", nb["d"] if nb else 0.0)
    if nb is not None:
        s.setdefault("run", nb.get("run"))
        s.setdefault("pid", nb.get("pid"))
    s.setdefault("bid", None)


def set_source(segs, i, src):
    s = dict(segs[i])
    if s["src"] == src:
        return segs
    if src == "de":
        _make_de(s, segs, i)
    if s["src"] == "de":
        s["orig_d"] = s["d"]
    s["src"] = src
    s["edited_src"] = True
    s["manual"] = True
    s.pop("check", None)
    s["xf"] = max(s.get("xf", 0.02), 0.03)
    out = list(segs)
    out[i] = s
    return merge_same(out)


def split_at(segs, t):
    for i, s in enumerate(segs):
        if s["a"] + MIN_S < t < s["b"] - MIN_S:
            l, r = dict(s, b=t), dict(s, a=t)
            r["xf"] = 0.02
            r["split"] = True               # sonst fügt merge_same beide Teile gleich wieder zusammen
            r.pop("moved_in", None)
            return segs[:i] + [l, r] + segs[i + 1:], i + 1
    return segs, None


def roll(segs, k, t):
    """Kante k (zwischen Stück k-1 und k) auf t legen; zu kurze Stücke verschwinden."""
    out = [dict(s) for s in segs]
    lo, hi = 0.0, out[-1]["b"]
    t = max(lo, min(hi, t))
    # nach links über mehrere Stücke hinweg
    while k - 1 >= 0 and t <= out[k - 1]["a"] + MIN_S and k - 1 > 0:
        out.pop(k - 1)
        k -= 1
    while k < len(out) and t >= out[k]["b"] - MIN_S and k < len(out) - 1:
        out.pop(k)
    if k <= 0 or k >= len(out):
        return out, None
    t = max(out[k - 1]["a"] + MIN_S, min(out[k]["b"] - MIN_S, t))
    out[k - 1]["b"] = out[k]["a"] = t
    out[k - 1]["manual"] = out[k]["manual"] = True
    out[k].pop("moved_in", None)
    return out, k


def has_sound(s, d, G_dur):
    """Reicht die anzupassende Fassung mit Versatz d über das ganze Stück s?"""
    return s["a"] + d >= -0.05 and (G_dur is None or s["b"] + d <= G_dur + 0.05)


def is_small(segs, i, limit=3.0, G_dur=None):
    """Kurzes Stück der Referenz, das sich zurücknehmen lässt? Gefüllte Aussetzer nicht: Dort hat die Aufnahme keinen Ton."""
    s = segs[i]
    nb = neighbour_de(segs, i)
    return bool(s["src"] == "en" and s["b"] - s["a"] < limit and not s.get("glitch") and not s.get("hole") and nb and has_sound(s, s.get("orig_d", nb["d"]), G_dur))


def small_refs_to_de(segs, limit=3.0, G_dur=None):
    """Kurze Einfügungen der Referenz zurücknehmen: Dort läuft die anzupassende Fassung weiter. -> (Schnittliste, Anzahl)"""
    out, n = [dict(s) for s in segs], 0
    for i in range(len(out)):
        s = out[i]
        if is_small(out, i, limit, G_dur):
            _make_de(s, out, i)
            s["src"] = "de"
            s["edited_src"] = s["manual"] = True
            s.pop("check", None)
            n += 1
    return tidy(out), n


def stretch_only(segs, G_dur=None):
    """Notlösung „nur gedehnt“: die ganze Spur mit EINEM Versatz durchlaufen lassen (keine Schnitte).
    Versatz = der Wert, der zeitlich am meisten vorkommt. Nur wo die anzupassende Spur gar keinen Ton hat
    (Anfang/Ende), bleibt die Referenz."""
    des = [s for s in segs if s["src"] == "de"]
    if not des:
        return segs, None
    w = {}
    for s in des:
        k = round(s["d"], 3)
        w[k] = w.get(k, 0.0) + s["b"] - s["a"]
    d = max(w, key=w.get)
    E = segs[-1]["b"]
    base = max(des, key=lambda s: s["b"] - s["a"])
    a0 = max(0.0, -d)
    b0 = E if G_dur is None else max(a0, min(E, G_dur - d))
    out = []
    if a0 > MIN_S:
        out.append(dict(src="en", a=0.0, b=a0, d=0.0, xf=0.03, manual=True, edited_src=True))
    de = dict(src="de", a=a0 if a0 > MIN_S else 0.0, b=b0 if E - b0 > MIN_S else E, d=d, xf=0.03,
              run=base.get("run"), pid=base.get("pid"), bid=base.get("bid"), gain=base.get("gain", 0.0),
              manual=True, edited_src=True)
    out.append(de)
    if E - b0 > MIN_S:
        out.append(dict(src="en", a=b0, b=E, d=0.0, xf=0.03, manual=True, edited_src=True))
    return out, d


def tidy(segs):
    """Nachbarn verbinden, die ohne Unterschied ineinander weiterlaufen. Eine Überblendung mit sich selbst wäre zu hören."""
    out = []
    for s in segs:
        p = out[-1] if out else None
        if p and p["src"] == s["src"] == "de" and abs(p["d"] - s["d"]) < 1e-6 and abs(p.get("gain", 0.0) - s.get("gain", 0.0)) < 0.01 and p.get("alt") == s.get("alt"):
            p["b"] = s["b"]
        else:
            out.append(dict(s))
    return out


def _cut_at(segs, t):
    """Schnittliste, in der bei t eine Grenze liegt. Winzige Reste entstehen dabei nicht."""
    out = []
    for s in segs:
        if s["a"] + MIN_S < t < s["b"] - MIN_S:
            out += [dict(s, b=t), dict({k: v for k, v in s.items() if k not in ("moved_in", "level_jump")}, a=t, xf=0.03)]
        else:
            out.append(dict(s))
    return out


def _inside(segs, a, b):
    return [i for i, s in enumerate(segs) if s["a"] >= a - MIN_S and s["b"] <= b + MIN_S]


def set_range(segs, a, b, src, G_dur=None):
    """In a..b eine andere Quelle: de (die Fassung läuft wie nebenan weiter), en (Referenz) oder sil (Stille)"""
    out = _cut_at(_cut_at(segs, a), b)
    for i in _inside(out, a, b):
        s = out[i]
        if s["src"] == src:
            continue
        if src == "de":
            _make_de(s, out, i)
            if not has_sound(s, s["d"], G_dur):
                raise ValueError("Dort hat die anzupassende Fassung keinen Ton mehr.")
        elif s["src"] == "de":
            s["orig_d"] = s["d"]
        s.update(src=src, edited_src=True, manual=True, xf=max(s.get("xf", 0.02), 0.03), gain=0.0)
        for k in ("check", "alt", "gain_manual", "moved_in", "level_jump"):
            s.pop(k, None)
    return out


def add_gain(segs, a, b, db):
    """a..b um db lauter oder leiser"""
    out = _cut_at(_cut_at(segs, a), b)
    for i in _inside(out, a, b):
        out[i].update(gain=out[i].get("gain", 0.0) + db, gain_manual=True, manual=True)
    return out


# ---------------------------------------------------------------------------- Betriebsart „Keine Schnitte“
def line(points, near=0.1):
    """Die Gerade durch [(Zeit, Versatz)], der die meisten Punkte auf near s folgen: (Steigung, Versatz bei 0, Abstände aller Punkte).
    Ein echter Schnitt verschiebt alles danach. Solche Punkte sollen die Gerade nicht schräg ziehen, sondern als Abweichung sichtbar bleiben."""
    t, d = (np.array(x, float) for x in zip(*points))
    k = np.unique(np.linspace(0, len(t) - 1, 60).astype(int))
    i, j = np.triu_indices(len(k), 1)
    gap = t[k][j] - t[k][i]
    far = gap > max(60.0, 0.1 * np.ptp(t))
    tries = (d[k][j] - d[k][i])[far] / gap[far]

    def best(s):
        r = np.sort(d - s * t)
        n = np.searchsorted(r, r + 2 * near, "right") - np.arange(len(r))
        q = int(np.argmax(n))
        return int(n[q]), float(np.median(r[q:q + n[q]]))
    s, (n, d0) = 0.0, best(0.0)
    for x in tries[np.abs(tries) < 2e-3]:
        m, e = best(x)
        if m > max(n, 1.05 * n if s == 0 else 0):
            s, n, d0 = float(x), m, e
    ok = np.abs(d - d0 - s * t) < near
    if s and ok.sum() > 2:                      # mit allen passenden Punkten genauer
        s, d0 = (float(x) for x in np.polyfit(t[ok], d[ok], 1))
    return s, d0, d - (d0 + s * t)


def straight(plan, E_dur, G_dur):
    """Aus einer Zuordnung mit vielen Stücken eine mit genau einem: (Plan, Resttempo, Anteil der Messpunkte, die auf 0,1 s dazu passen, Punkte daneben) oder None"""
    pts = [(p["start"] if t is None else t, x) for p in plan for t, x, q in p.get("anchors") or [] if x is not None and q > 7]
    if len(pts) < 5:
        pts = [((p["start"] + p["end"]) / 2, p.get("d_fine", p["d"])) for p in plan for _ in range(max(1, int((p["end"] - p["start"]) / 20)))]
    if not pts:
        return None
    pts.sort()
    s, d0, off = line(pts)
    d = d0 + s * E_dur / 2                      # Resttempo bleibt klein: In der Mitte stimmt der Versatz genau
    a, b = max(0.0, -d), min(E_dur, G_dur - d)
    if b - a < 1:
        return None
    one = dict(plan[0], start=a, end=b, d=d, d_fine=d, chunks=[], anchors=[], cut_in=0.5, cut_out=0.5, pure_in=False, kind_in=None, reorder=False, pid=0, bid_out=0, n_anchor=len(pts), by_picture=False)
    return [one], s, float(np.mean(np.abs(off) < 0.1)), [(t, float(o)) for (t, _), o in zip(pts, off) if abs(o) >= 0.1]
