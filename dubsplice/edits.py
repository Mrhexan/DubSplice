"""Schnittliste von Hand ändern, ohne Oberfläche: Quelle oder Lautstärke eines Bereichs, kurze Einfügungen zurücknehmen, ganz ohne Schnitte."""
import numpy as np

from . import ff

MIN_S = 0.04           # kürzestes Stück


def neighbour_de(segs, i):
    """Nächstes deutsches Stück (zuerst links, dann rechts)."""
    for j in list(range(i - 1, -1, -1)) + list(range(i + 1, len(segs))):
        if segs[j]["src"] == "de":
            return segs[j]
    return None


def _make_de(s, segs, i):
    nb = neighbour_de(segs, i)
    s["d"] = s.get("orig_d", nb["d"] if nb else 0.0)
    if nb is not None:
        s.setdefault("run", nb.get("run"))
        s.setdefault("pid", nb.get("pid"))
    s.setdefault("bid", None)


def has_sound(s, d, G_dur):
    """Reicht die anzupassende Fassung mit Versatz d über das ganze Stück s?"""
    return s["a"] + d >= -0.05 and (G_dur is None or s["b"] + d <= G_dur + 0.05)


def is_small(segs, i, limit=3.0, G_dur=None):
    """Kurzes Stück der Referenz, das sich zurücknehmen lässt? Gefüllte Aussetzer nicht: Dort hat die Aufnahme keinen Ton."""
    s = segs[i]
    nb = neighbour_de(segs, i)
    return bool(s["src"] == "en" and s["b"] - s["a"] < limit and not s.get("glitch") and not s.get("hole") and nb and has_sound(s, s.get("orig_d", nb["d"]), G_dur))


def roll(segs, t0, t):
    """Die Grenze bei t0 auf t legen, der Nachbar passt sich an. Stücke, über die sie hinweggeht, verschwinden. Reicht der Ton einer Seite nicht, bleibt die Grenze vorher stehen"""
    out = [dict(s) for s in segs]
    k = min(range(1, len(out)), key=lambda i: abs(out[i]["a"] - t0), default=0)
    if not k or abs(out[k]["a"] - t0) > 0.02:
        return out
    while k > 1 and t <= out[k - 1]["a"] + MIN_S:
        out.pop(k - 1)
        k -= 1
    while k < len(out) - 1 and t >= out[k]["b"] - MIN_S:
        out.pop(k)
    L, R = out[k - 1], out[k]
    t = round(max(L["a"] + MIN_S, min(R["b"] - MIN_S, t)), 3)
    L["b"] = R["a"] = t
    L["manual"] = R["manual"] = True
    for s, key in ((L, "moved_out"), (R, "moved_in"), (R, "level_jump")):
        s.pop(key, None)
    if L["src"] == R["src"] != "de" and not any(s.get(x) for s in (L, R) for x in ("alt", "glitch")) and bool(L.get("calm")) == bool(R.get("calm")):
        L["b"] = R["b"]                         # dazwischen ist alles verschwunden: ein Stück statt zwei gleicher
        out.pop(k)
    return out


def slip(segs, a, b, by, G_dur=None):
    """Den Ton der anzupassenden Fassung in a..b um by Sekunden später (negativ: früher) legen. Die Schnitte bleiben, wo sie sind. Hat die Fassung am Rand
    keinen Ton mehr, etwa vor ihrem Anfang, läuft dort die Referenz"""
    segs = _cut_at(_cut_at(segs, a), b)
    out, todo = [], set(_inside(segs, a, b))
    if not any(segs[i]["src"] == "de" and not segs[i].get("alt") for i in todo):
        raise ValueError("Hier läuft die anzupassende Fassung nicht. Es gibt nichts zu verschieben.")
    for i, s in enumerate(segs):
        if i not in todo or s["src"] != "de" or s.get("alt"):
            out.append(s)
            continue
        d = round(s["d"] - by, 4)
        lo, hi = s["a"], s["b"]
        if not has_sound(s, d, G_dur) and has_sound(s, s["d"], G_dur):
            lo, hi = max(lo, round(-d, 3)), hi if G_dur is None else min(hi, round(G_dur - d, 3))
            lo, hi = lo if lo - s["a"] > MIN_S else s["a"], hi if s["b"] - hi > MIN_S else s["b"]
        if hi - lo < 0.2:
            raise ValueError("Dort hat die anzupassende Fassung keinen Ton mehr.")
        fill = dict(src="en", d=0.0, xf=0.03, gain=0.0, manual=True, edited_src=True)
        if lo > s["a"]:
            out.append(dict(fill, a=s["a"], b=lo))
        out.append(dict({k: v for k, v in s.items() if k not in ("moved_in", "moved_out", "level_jump")}, a=lo, b=hi, d=d, orig_d=s.get("orig_d", s["d"]), manual=True))
        if hi < s["b"]:
            out.append(dict(fill, a=hi, b=s["b"]))
    return out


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


TINY = 0.006            # s: Stücke, deren Lage sich höchstens so viel unterscheidet, laufen in einem durch


def fewer_cuts(segs, most=TINY):
    """Winzige Versatzstufen weglassen: Benachbarte Stücke bekommen eine gemeinsame Lage, von der keines mehr als die Hälfte von most abweicht. Das hört
    niemand, jeder Schnitt weniger ist aber eine Überblendung weniger. Echte Schnitte, Handarbeit und Fehlerstellen bleiben. -> (Schnittliste, Anzahl)"""
    keep = ("alt", "room", "anchor", "edited_src", "manual", "glitch", "err", "check", "keep_short", "norepeat")
    out, run, n = [], [], 0

    def close():
        nonlocal n
        if run:
            d = [s["d"] for s in run]
            out.append(dict(run[0], b=run[-1]["b"], d=(max(d) + min(d)) / 2) if len(run) > 1 else run[0])
            if len(run) > 1:
                out[-1].pop("moved_out", None)
                if "moved_out" in run[-1]:
                    out[-1]["moved_out"] = run[-1]["moved_out"]
                n += len(run) - 1
            run.clear()
    for s in segs:
        p = run[-1] if run else None
        if p and s["src"] == "de" and abs(p["b"] - s["a"]) < 1e-3 and abs(p.get("gain", 0.0) - s.get("gain", 0.0)) < 0.01 and not any(s.get(k) or p.get(k) for k in keep) \
                and max(x["d"] for x in (*run, s)) - min(x["d"] for x in (*run, s)) <= most:
            run.append(s)
            continue
        close()
        if s["src"] == "de":
            run.append(s)
        else:
            out.append(s)
    close()
    return out, n


def _cut_at(segs, t):
    """Schnittliste, in der bei t eine Grenze liegt. Winzige Reste entstehen dabei nicht."""
    out = []
    for s in segs:
        if s["a"] + MIN_S < t < s["b"] - MIN_S:
            out += [dict(s, b=t), dict({k: v for k, v in s.items() if k not in ("moved_in", "level_jump")}, a=t, xf=0.03)]
        else:
            out.append(dict(s))
    return out


def changed_spans(old, new):
    """Wo unterscheiden sich zwei Schnittlisten desselben Films? [(von, bis)]"""
    kind = lambda s: (s["src"], round(s["d"], 3) if s["src"] == "de" else 0, bool(s.get("alt")), bool(s.get("calm")))
    ts, out, i, k = sorted({t for l in (old, new) for s in l for t in (s["a"], s["b"])}), [], 0, 0
    for a, b in zip(ts, ts[1:]):
        if b - a < 1e-3:
            continue
        m = (a + b) / 2
        while i < len(old) - 1 and old[i]["b"] <= m:
            i += 1
        while k < len(new) - 1 and new[k]["b"] <= m:
            k += 1
        if kind(old[i]) != kind(new[k]):
            if out and a - out[-1][1] < 0.05:
                out[-1][1] = b
            else:
                out.append([a, b])
    return [tuple(x) for x in out]


def only_there(now, old, new):
    """Eine andere Wahl an einem Prüfpunkt führte vom Plan old zu new. Übernommen wird in die gezeigte Schnittliste now nur, was sich dadurch ändert, alles andere bleibt"""
    out = [dict(s) for s in now]
    for u, w in changed_spans(old, new):
        out = _cut_at(_cut_at(out, u), w)
        keep = [s for s in out if (s["a"] + s["b"]) / 2 < u or (s["a"] + s["b"]) / 2 > w]
        put = [dict(s, a=max(s["a"], u), b=min(s["b"], w)) for s in new if min(s["b"], w) - max(s["a"], u) > 1e-3]
        out = sorted(keep + put, key=lambda s: s["a"])
        for p, n in zip(out, out[1:]):              # lückenlos, auch wenn eine Grenze um ein paar Tausendstel danebenliegt
            p["b"] = n["a"]
    return tidy(out)


def split_free(segs, splits, t):
    """Darf bei t geteilt werden? Zu dicht an einer Grenze entstünde ein Stück, das niemand mehr trifft"""
    return all(abs(t - x) >= MIN_S - 0.002 for x in [s["a"] for s in segs] + [segs[-1]["b"], *splits])


def with_splits(segs, splits):
    """Schnittliste für die Anzeige, zusätzlich geteilt bei splits. Zu hören ist davon nichts: Erst wer ein Teilstück ändert, macht daraus einen echten Schnitt"""
    out = [dict(s) for s in segs]
    for t in sorted(splits):
        out = _cut_at(out, t)
    return out


def fits(L, R):
    """Läuft in R dieselbe Aufnahme ohne Sprung weiter? Nur dann lassen sich die zwei Stücke verbinden"""
    return L["src"] == R["src"] and (L["src"] != "de" or abs(L["d"] - R["d"]) <= 0.0005) and all(bool(L.get(x)) == bool(R.get(x)) for x in ("alt", "calm"))


def join(segs, t):
    """Die Stücke links und rechts von t wieder verbinden"""
    k = min(range(1, len(segs)), key=lambda i: abs(segs[i]["a"] - t), default=0)
    if not k or abs(segs[k]["a"] - t) > 0.02:
        raise ValueError("Hier gibt es nichts zu verbinden.")
    out = [dict(s) for s in segs]
    L, R = out[k - 1], out[k]
    if not fits(L, R):
        raise ValueError("Diese zwei Stücke lassen sich nicht verbinden, sie stammen aus verschiedenen Quellen oder Stellen. Zieh stattdessen den Schnitt, bis eines davon verschwindet.")
    L["b"], L["manual"] = R["b"], True              # die Lautstärke des linken Stücks gilt weiter
    out.pop(k)
    return out


def _inside(segs, a, b):
    return [i for i, s in enumerate(segs) if s["a"] >= a - MIN_S and s["b"] <= b + MIN_S and a < (s["a"] + s["b"]) / 2 < b]


def set_range(segs, a, b, src, G_dur=None):
    """In a..b eine andere Quelle: de (die Fassung läuft wie nebenan weiter), en (Referenz), calm (Referenz ohne Stimme) oder sil (Stille)"""
    quiet, src = src == "calm", "en" if src == "calm" else src
    out = _cut_at(_cut_at(segs, a), b)
    for i in _inside(out, a, b):
        s = out[i]
        if s["src"] == src and not (quiet and s.get("alt")):
            if src == "en" and quiet != bool(s.pop("calm", None)):
                s["manual"] = True
            if quiet:
                s["calm"] = True
            continue
        s.pop("calm", None)
        if src == "de":
            _make_de(s, out, i)
            if not has_sound(s, s["d"], G_dur):
                raise ValueError("Dort hat die anzupassende Fassung keinen Ton mehr.")
        elif s["src"] == "de":
            s["orig_d"] = s["d"]
        s.update(src=src, edited_src=True, manual=True, xf=max(s.get("xf", 0.02), 0.03), gain=0.0)
        for k in ("check", "alt", "gain_manual", "moved_in", "level_jump", "_db", "_even"):
            s.pop(k, None)
        if quiet:
            s["calm"] = True
    return out


def calm_small(segs, limit):
    """Eingesetzte Stücke der Referenz unter limit Sekunden ohne Stimme: Musik und Geräusche bleiben. -> (Schnittliste, Anzahl)"""
    out, n = [dict(s) for s in segs], 0
    for s in out:
        if s["src"] == "en" and not s.get("alt") and not s.get("calm") and s["b"] - s["a"] < limit:
            s["calm"], n = True, n + 1
    return out, n


def add_gain(segs, a, b, db):
    """a..b um db lauter oder leiser"""
    out = _cut_at(_cut_at(segs, a), b)
    for i in _inside(out, a, b):
        out[i].update(gain=out[i].get("gain", 0.0) + db, _db=out[i].get("_db", 0.0) + db, gain_manual=True, manual=True)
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
