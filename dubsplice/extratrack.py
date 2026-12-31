"""Weitere Tonspuren der anzupassenden Datei: Jede bekommt den Versatz, den sie selbst braucht.

Auf einer DVD laufen alle Spuren zum selben Bild, aber nicht jede läuft gleich glatt: Der deutschen fehlen vielleicht hier und da ein paar Bilder Ton, der
englischen nicht. Mit den Schnitten der deutschen läge die englische dann daneben. Gemessen wird deshalb jede Spur für sich, an der Referenz oder an der
fertigen neuen Spur: Musik und Geräusche haben alle gemeinsam. Passt sie schon, bleibt der Schnittplan, wie er ist."""
import numpy as np

from . import edits as ED, ff, track as TK

NEAR = 0.5              # s: Stücke, deren Lage sich höchstens so viel unterscheidet, werden zusammen gemessen
SAME = 0.004            # s: dieselbe Lage
OFF = 0.02              # s: ab hier läge die Spur mit den fremden Schnitten hörbar daneben
LEAST = 2.0             # s: so viel muss danebenliegen, sonst bleibt alles
SHARE = 0.3             # so viele der Messungen müssen die Lage eindeutig bestätigen
QUIET = 0.03            # s: so kurz ist die leiseste Stelle, an der gewechselt wird


def _groups(segs):
    """Stücke der anzupassenden Fassung, die ohne Unterbrechung und fast gleich liegen: [[Nummern]]"""
    out = []
    for i, s in enumerate(segs):
        if s["src"] != "de" or s.get("alt"):
            continue
        if out and out[-1][-1] == i - 1 and abs(s["d"] - segs[out[-1][0]]["d"]) <= NEAR:
            out[-1].append(i)
        else:
            out.append([i])
    return out


def _quiet(x, a, b, d):
    """Leiseste Stelle der Spur zwischen a und b"""
    n = int(QUIET * TK.SR)
    y = np.abs(x[max(0, int((a + d) * TK.SR)):max(0, int((b + d) * TK.SR))])
    if len(y) <= n:
        return (a + b) / 2
    c = np.cumsum(np.concatenate([[0.0], y]))
    return a + (int(np.argmin(c[n:] - c[:-n])) + n / 2) / TK.SR


def _lines(a, b, d, x, others):
    """Wie liegt die Spur zwischen a und b wirklich? [(ab, Versatz)], leer = nicht zu messen"""
    ms = [m for m in (TK.measure(o, x, [(a, b, d)])[0] for o in others) if m is not None]
    if not ms:
        return []
    best = max(ms, key=lambda m: float(np.minimum(m[1].max(1), TK.CLEAR).mean()))       # was klarer passt, entscheidet
    good, all_ = [], TK.follow(best, 0.0, d)
    if sum(p["n"] for p in all_) < SHARE * len(best[0]):          # einzelne Treffer gibt es auch in fremdem Ton
        return []
    for p in all_:
        if not p["sure"]:
            continue
        if good and abs(good[-1]["d0"] - p["d0"]) < SAME:
            q = good[-1]
            q.update(d0=(q["d0"] * q["n"] + p["d0"] * p["n"]) / (q["n"] + p["n"]), n=q["n"] + p["n"], last=p["last"])
        else:
            good.append(dict(p))
    return [(a if k == 0 else _quiet(x, good[k - 1]["last"], max(p["first"], good[k - 1]["last"] + 0.1), good[k - 1]["d0"]), p["d0"]) for k, p in enumerate(good)]


def fit(segs, x, others):
    """Schnittliste für diese Spur. x: ihr Ton im Tempo der Referenz, others: Ton, der schon zum Bild passt, alles 8 kHz mono.
    -> (Schnittliste, Sekunden, die sonst danebengelegen hätten, größter Abstand in s). Passt sie schon, kommt segs selbst zurück"""
    new, moved, far = [], 0.0, 0.0
    groups = {g[0]: g for g in _groups(segs)}
    i = 0
    while i < len(segs):
        g = groups.get(i)
        if g is None:
            new.append(dict(segs[i]))
            i += 1
            continue
        i = g[-1] + 1
        part = [dict(segs[k]) for k in g]
        a, b = part[0]["a"], part[-1]["b"]
        lines = _lines(a, b, float(np.median([s["d"] for s in part])), x, others) if b - a >= 8 else []
        for k, (t, _) in enumerate(lines[1:], 1):
            part = ED._cut_at(part, min(max(t, a + 0.05), b - 0.05))
        for s in part:
            mid = (s["a"] + s["b"]) / 2
            d = next((d for t, d in reversed(lines) if t <= mid), None)
            if d is None or abs(d - s["d"]) < OFF or s["a"] + d < 0:
                continue
            moved, far = moved + s["b"] - s["a"], max(far, abs(d - s["d"]))
            s["d"] = d
        new += part
    if moved < LEAST:
        return segs, 0.0, 0.0
    return new, moved, far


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
    return f"Spur {n} ({name}) hat andere kleine Sprünge als die erste und wurde einzeln ausgerichtet: {ff.fmt_time(moved, ms=False)} hätten sonst bis zu {far * 1000:.0f} ms danebengelegen."
