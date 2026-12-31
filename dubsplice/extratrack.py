"""Weitere Tonspuren der anzupassenden Datei: Jede bekommt dieselben Schnitte wie die erste, samt allem, was von Hand geändert wurde.

Auf einer DVD laufen alle Spuren zum selben Bild, aber nicht jede läuft gleich glatt: Der deutschen fehlen vielleicht hier und da ein paar Bilder Ton, der
englischen nicht. Mit den Schnitten, die das ausgleichen, läge die englische dann daneben. Gemessen wird deshalb, wie weit die Spuren in der Datei selbst
auseinanderliegen: Musik und Geräusche haben alle gemeinsam. Nur um diesen Unterschied rückt die weitere Spur nach. Liegen sie gleich, ändert sich nichts."""
import numpy as np

from . import edits as ED, ff, track as TK

SAME = 0.004            # s: dieselbe Lage
OFF = 0.02              # s: ab hier läge die Spur mit den fremden Schnitten hörbar daneben
LEAST = 2.0             # s: so viel muss danebenliegen, sonst bleibt alles gleich
SHARE = 0.3             # so viele der Messungen müssen die Lage eindeutig bestätigen
CLOSE = 4.0             # s: so nah gehört ein Schnitt zu einem gemessenen Wechsel
QUIET = 0.03            # s: so kurz ist die leiseste Stelle, an der gewechselt wird


def _quiet(x, a, b, d):
    """Leiseste Stelle der Spur zwischen a und b"""
    n = int(QUIET * TK.SR)
    y = np.abs(x[max(0, int((a + d) * TK.SR)):max(0, int((b + d) * TK.SR))])
    if len(y) <= n:
        return (a + b) / 2
    c = np.cumsum(np.concatenate([[0.0], y]))
    return a + (int(np.argmin(c[n:] - c[:-n])) + n / 2) / TK.SR


def lines(x, first):
    """Wie viel später liegt die Spur x in der Datei als die erste? [(ab, Sekunden)], leer = nicht zu messen oder überall gleich. Beide im Tempo der Referenz, 8 kHz mono"""
    long = min(len(x), len(first)) / TK.SR
    m = TK.measure(first, x, [(0.0, long, 0.0)])[0] if long > 8 else None
    if m is None:
        return []
    good, all_ = [], TK.follow(m, 0.0, 0.0)
    if sum(p["n"] for p in all_) < SHARE * len(m[0]):          # einzelne Treffer gibt es auch in fremdem Ton
        return []
    for p in all_:
        if not p["sure"]:
            continue
        if good and abs(good[-1]["d0"] - p["d0"]) < SAME:
            q = good[-1]
            q.update(d0=(q["d0"] * q["n"] + p["d0"] * p["n"]) / (q["n"] + p["n"]), n=q["n"] + p["n"], last=p["last"])
        else:
            good.append(dict(p))
    return [(0.0 if k == 0 else _quiet(x, good[k - 1]["last"], max(p["first"], good[k - 1]["last"] + 0.1), good[k - 1]["d0"]), p["d0"]) for k, p in enumerate(good)]


def fit(segs, way):
    """Schnittliste für diese Spur. segs: die der ersten, way: aus lines. -> (Schnittliste, Sekunden, die sonst danebengelegen hätten, größter Abstand in s).
    Muss nichts nachrücken, kommt segs selbst zurück"""
    new, way = [dict(s) for s in segs], list(way)
    # Gemessen ist der Wechsel nur auf ein, zwei Sekunden genau. Liegt dort ein Schnitt der ersten Spur, gleicht er eben diese Lücke aus
    ends = [t for s in segs if s["src"] == "de" and not s.get("alt") for t in (s["a"] + s["d"], s["b"] + s["d"])]
    cut = []
    for k in range(1, len(way)):
        t0 = way[k][0]
        t = min(ends, key=lambda t: abs(t - way[k][0]), default=way[k][0])
        if abs(t - way[k][0]) <= CLOSE:
            way[k] = t, way[k][1]
        else:
            cut.append(t0)
    for t in cut:                                        # t zählt in der Datei: Wo sie im Film läuft, wird dort geteilt
        for s in segs:
            if s["src"] == "de" and not s.get("alt") and s["a"] + 0.05 < t - s["d"] < s["b"] - 0.05:
                new = ED._cut_at(new, t - s["d"])
    moved = far = 0.0
    for s in new:
        if s["src"] != "de" or s.get("alt"):
            continue
        mid = (s["a"] + s["b"]) / 2 + s["d"]
        by = next((d for t, d in reversed(way) if t <= mid), 0.0)
        if abs(by) < OFF or s["a"] + s["d"] + by < 0:
            continue
        s["d"] += by
        moved, far = moved + s["b"] - s["a"], max(far, abs(by))
    return (new, moved, far) if moved >= LEAST else (segs, 0.0, 0.0)


def joined(segs):
    """Nachbarn, die nur noch um Millisekunden verschieden liegen, laufen in einem durch"""
    out = []
    for s in segs:
        p = out[-1] if out else None
        if p and p["src"] == s["src"] == "de" and not s.get("alt") and not p.get("alt") and abs(p["d"] - s["d"]) < OFF and abs(p.get("gain", 0.0) - s.get("gain", 0.0)) < 0.01:
            p["b"] = s["b"]
        else:
            out.append(dict(s))
    return out


def told(n, name, moved, far):
    return f"Spur {n} ({name}) liegt in der Datei stellenweise anders als die erste und rückt dort nach: {ff.fmt_time(moved, ms=False)} hätten sonst bis zu {far * 1000:.0f} ms danebengelegen."
