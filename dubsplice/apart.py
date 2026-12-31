"""Wo widersprechen sich Ton und Bild? Dort laufen in einer der beiden Dateien Bild und Ton nicht zusammen.

Der Schnittplan legt den Synchronton auf den Ton der Referenz: Geräusche haben beide gemeinsam, und das stimmt fast immer auf die Millisekunde. Ist der Ton der
Referenz dort aber selbst versetzt, übernimmt die neue Spur den Fehler. Dann hilft das Bild: Es zeigt, wo der Synchronton in seiner eigenen Datei hingehört.
Welche Datei recht hat, lässt sich nicht messen, nur ansehen. Hier steht deshalb nur, wo und um wie viel, entschieden wird im Editor."""
import numpy as np

from . import ff, track as TK, video as VID

REACH, STEP = 1.0, 0.04         # s: so weit wird am Bild gesucht
APART = 0.15                    # s: ab hier fällt es auf
LEAST = 5.0                     # s: kürzere Stücke haben zu wenig Bewegung
ALIKE, BETTER = 0.45, 0.12      # so gut muss die Bewegung im Bild passen, und so viel besser als an der jetzigen Stelle
AGREE = 0.06                    # s: beide Hälften müssen dasselbe sagen
HEARD, NEAR = 5.0, 0.02         # so deutlich muss der Ton seine Lage bestätigen, und so nah


def _picture(vE, vG, a, b, d):
    """Versatz, den die Bewegung im Bild will, gegenüber d (s), oder None"""
    t = np.arange(a + 0.2, b - 0.2, 1 / VID.VFPS)
    off = np.arange(-round(REACH / STEP), round(REACH / STEP) + 1) * STEP
    m = VID._motion(vE, t)
    n, G = (m ** 2).sum(1), [VID._motion(vG, t + d + o) for o in off]
    c = np.stack([(m * g).sum(1) for g in G])
    q = np.stack([(g ** 2).sum(1) for g in G])

    def best(i, j):
        s = c[:, i:j].sum(1) / np.sqrt(n[i:j].sum() * q[:, i:j].sum(1) + 1e-9)
        k = int(s.argmax())
        return float(off[k]), float(s[k]), float(s[len(off) // 2])
    o, top, now = best(0, len(t))
    if top < ALIKE or top - now < BETTER or abs(o) > REACH - STEP / 2:
        return None
    h = len(t) // 2
    return o if all(abs(best(*x)[0] - o) <= AGREE for x in ((0, h), (h, len(t)))) else None


def _heard(sound, a, b, d):
    """Bestätigt der gemeinsame Ton die Lage d?"""
    m = TK.measure(sound[0], sound[1], [(a, b, d)], reach=0.3)[0]
    if m is None:
        return False
    c = m[1].mean(0)
    k = int(c.argmax())
    return abs(k - len(c) // 2) <= NEAR * 1000 and float((c[k] - np.median(c)) / (c.std() + 1e-9)) >= HEARD


def find(segs, vE, vG, sound, memo=None):
    """[dict(a, b, sound, picture, heard)]: Stücke, die nach dem Ton bei Versatz sound liegen, nach der Bewegung im Bild aber klar bei picture. heard: Der Ton bestätigt
    seine Lage deutlich. Sonst ist er dort nicht zu messen, und das Bild hat wahrscheinlich recht"""
    if vE is None or vG is None or sound is None:
        return []
    memo, out = {} if memo is None else memo, []
    for s in segs:
        if s["src"] != "de" or s.get("alt") or s.get("manual") or s["b"] - s["a"] < LEAST:
            continue
        key = tuple(round(s[k], 2) for k in ("a", "b", "d"))
        if key not in memo:
            o = _picture(vE, vG, s["a"], s["b"], s["d"])
            # Liegt der Ton der Fassung überall gleich weit neben ihrem Bild, ist das Bild zum Vergleichen schon verschoben. Gemeint ist hier das wirkliche
            raw = None if o is None else o - getattr(vG, "moved", 0.0)
            memo[key] = None if o is None or min(abs(o), abs(raw)) < APART - 0.001 else (round(s["d"] + raw, 3), _heard(sound, s["a"], s["b"], s["d"]))
        if memo[key] is not None:
            out.append(dict(a=round(s["a"], 3), b=round(s["b"], 3), sound=round(s["d"], 4), picture=memo[key][0], heard=memo[key][1]))
    return out


def at(places, t):
    return next((x for x in places or [] if x["a"] <= t < x["b"]), None)


def moves(places, segs, spans, to):
    """Um wie viel jedes Stück in spans rücken muss, damit es nach to (sound oder picture) liegt: [(von, bis, Sekunden später)]"""
    out = []
    for s in segs:
        if s["src"] != "de" or s.get("alt"):
            continue
        x = at(places, (s["a"] + s["b"]) / 2)
        if x is None or not any(a < s["b"] - 0.01 and b > s["a"] + 0.01 for a, b in spans):
            continue
        by = s["d"] - x[to]
        if abs(by) >= 0.002:
            out.append((round(s["a"], 3), round(s["b"], 3), round(by, 4)))
    return out


def told(places):
    if not places:
        return ""
    n, far = len(places), max(abs(x["picture"] - x["sound"]) for x in places)
    secs = sum(x["b"] - x["a"] for x in places)
    return (f"Ton und Bild widersprechen sich an {n} Stelle{'n' if n != 1 else ''}, zusammen {ff.fmt_time(secs, ms=False)}, um bis zu {far:.2f} s. In einer der beiden Dateien laufen sie dort nicht zusammen. "
            "Im Editor lässt sich wählen, wonach sich die neue Spur richtet.").replace(f"{far:.2f}", f"{far:.2f}".replace(".", ","))
