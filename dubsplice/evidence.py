"""Belege: Wo ist nachgewiesen, dass die Synchronfassung richtig liegt, und wo bleibt nur Anhören?

Zwei voneinander unabhängige Zeugen. Geräusche und Musik, die beide Fassungen gemeinsam haben, zeigen die Lage auf Millisekunden. Wo nur gesprochen wird, hilft das
Bild: Bewegen sich beide Filme bei diesem Versatz gleich und bei keinem anderen, stimmt die Stelle. Das Bild zählt nur, wenn es dort, wo beide etwas sagen, den
Geräuschen recht gibt. An drei ganzen Filmen tat es das zu 91 bis 100 % auf eine Zehntelsekunde, an einem vierten nur zu 60 %.
Ein Beleg gilt nur für seine Umgebung. Ohne Beleg heißt nicht falsch, nur ungeprüft."""
import time

import numpy as np

from . import checks as CK, control as CT, ff

NEAR = 1.25             # s: so weit reicht ein Geräusch-Beleg nach beiden Seiten, das halbe Messfenster
PART = 10.0             # s: Länge eines Bild-Belegs
REACH = 3.0             # s: so weit wird nach einer besseren Lage im Bild gesucht
CLEAR, AHEAD = 0.5, 0.15        # so ähnlich muss die Bewegung sein, und so viel ähnlicher als bei jedem anderen Versatz
SAME = 0.15             # s
AGREE, SHARP = 0.85, 10         # so oft muss das Bild an belegten Stellen recht haben, und so viele braucht es dafür
TALK = 3.0              # s: Eine Lücke zählt erst, wenn darin so viel gesprochen wird


def _key(s):
    return round(s["a"], 2), round(s["b"], 2), round(s["d"], 3)


def pieces(segs):
    return [s for s in segs if s["src"] == "de" and not (s.get("room") or s.get("alt"))]


def sounds(segs, sound, memo, budget=None):
    """Geräusch-Belege je Stück in memo ergänzen: {Schlüssel: Zeiten}. budget: nach so vielen Sekunden aufhören"""
    began, ready = time.time(), {}
    if not budget:                                  # alle auf einmal messen geht schneller
        from . import track as TK
        todo = {_key(s): s for s in pieces(segs) if _key(s) not in memo and s["b"] - s["a"] >= 6}
        ready = dict(zip(todo, TK.measure(*sound, [(s["a"], s["b"], s["d"]) for s in todo.values()], reach=1.3))) if todo else {}
    for s in pieces(segs):
        if _key(s) not in memo:
            if ff.CANCEL.is_set():
                raise ff.Cancelled()
            off, when = CK.clear_hits(sound, s["a"], s["b"], s["d"], when=True, known=[ready[_key(s)]] if _key(s) in ready else ())
            memo[_key(s)] = [float(t) for o, t in zip(off, when) if abs(o) < 0.06]
            if budget and time.time() - began > budget:
                break


def _move(vE, vG, a, b, d):
    """Bei welchem Versatz bewegen sich beide Filme gleich? (Abweichung von d, Ähnlichkeit, Vorsprung) oder None bei stehendem Bild"""
    from . import video as V
    t = np.arange(a, b, 1.0 / V.VFPS)
    x = V._motion(vE, t)
    if len(t) < V.VFPS or float((x ** 2).sum()) < 1e-3:
        return None
    n = round(REACH * V.VFPS)
    off = np.arange(-n, n + 1) / V.VFPS
    c = np.array([float((x * (y := V._motion(vG, t + d + o))).sum()) / (float(np.linalg.norm(x) * np.linalg.norm(y)) + 1e-6) for o in off])
    i = int(c.argmax())
    return float(off[i]), float(c[i]), float(c[i] - c[np.abs(off - off[i]) > 0.3].max())


def _sure(m):
    return m is not None and m[1] > CLEAR and m[2] > AHEAD


def pictures(segs, memo, vE, vG):
    """Bild-Belege für Lücken der Geräusche: [(von, bis, Versatz)]. Leer, wenn das Bild den Geräuschen zu oft widerspricht"""
    if vE is None or vG is None:
        return []
    known = []
    for s in pieces(segs):
        known += [(t - PART / 2, t + PART / 2, s["d"]) for t in memo.get(_key(s), [])[::12] if t - PART / 2 > s["a"] and t + PART / 2 < s["b"]]
    got = [m[0] for x in known[::max(1, len(known) // 80)] if _sure(m := _move(vE, vG, *x))]
    if len(got) < SHARP:
        return []
    mid = float(np.median(got))
    if float(np.mean(np.abs(np.array(got) - mid) <= 0.1)) < AGREE:
        ff.dbg(f"[Belege] Bild und Geräusche sind sich zu selten einig ({np.mean(np.abs(np.array(got) - mid) <= 0.1):.0%} von {len(got)}), das Bild zählt nicht")
        return []
    out = []
    for s in pieces(segs):
        hits = memo.get(_key(s))
        if hits is None or s["b"] - s["a"] < 2:
            continue
        for a, b in CK.unproven([0.0] * len(hits), hits, s["a"], s["b"]):
            for u in np.arange(a, max(a + 0.1, b - PART / 2), PART):
                if ff.CANCEL.is_set():
                    raise ff.Cancelled()
                v = min(b, u + PART)
                m = _move(vE, vG, float(u), float(v), s["d"])
                if _sure(m) and abs(m[0] - mid) <= SAME:
                    out.append((round(float(u), 1), round(float(v), 1), round(float(s["d"]), 3)))
    return out


def gather(segs, memo, shown, voices):
    """Alles zusammen: dict(good=[(von, bis, "t" Ton | "p" Bild)], open=[(von, bis)], share). shown: Bild-Belege, sie gelten, solange der Versatz dort derselbe ist"""
    good, bare, total = [], [], 0.0
    for s in pieces(segs):
        hits = memo.get(_key(s))
        if hits is None:
            continue
        total += s["b"] - s["a"]
        mine = [(max(s["a"], t - NEAR), min(s["b"], t + NEAR), "t") for t in hits]
        mine += [(max(s["a"], a), min(s["b"], b), "p") for a, b, d in shown if b > s["a"] and a < s["b"] and abs(d - s["d"]) <= 0.02]
        at = s["a"]
        for a, b, k in sorted(mine):
            if a - at > CK.BLIND:
                bare.append((at, a))
            at = max(at, b)
            if good and good[-1][2] == k and a <= good[-1][1] + 0.1:
                good[-1][1] = max(good[-1][1], b)
            else:
                good.append([a, b, k])
        if s["b"] - at > CK.BLIND:
            bare.append((at, s["b"]))

    def talk(a, b):
        if not voices or voices[1] is None:
            return TALK
        s = next(s for s in segs if s["a"] <= (a + b) / 2 < s["b"])
        return float((np.asarray(voices[1])[max(0, int((a + s["d"]) * CT.HZ)):max(0, int((b + s["d"]) * CT.HZ))] > 0.5).sum()) / CT.HZ
    bare = [(a, b) for a, b in bare if talk(a, b) >= TALK]
    return dict(good=[[round(a, 1), round(b, 1), k] for a, b, k in good], open=[[round(a, 1), round(b, 1)] for a, b in bare],
                share=round(1 - sum(b - a for a, b in bare) / total, 3) if total else None)


def measure(segs, sound, voices, vE=None, vG=None, memo=None, shown=()):
    """Belege für eine Schnittliste. vE, vG: Bilder beider Fassungen, ohne sie gelten schon bekannte Bild-Belege (shown) weiter"""
    memo = {} if memo is None else memo
    sounds(segs, sound, memo)
    shown = pictures(segs, memo, vE, vG) if vE is not None and vG is not None else [tuple(x) for x in shown]
    return dict(gather(segs, memo, shown, voices), shown=shown)


def around(good, segs, t, near=12.0):
    """Sind die Stücke vor und nach dem Schnitt bei t beide selbst belegt, und das in seiner Nähe? Was im übernächsten Stück liegt, zählt nicht: Falsch waren in
    Projekten von Testern vor allem sehr kurze Stücke"""
    left = next((s for s in segs if s["a"] < t - 0.05 and abs(s["b"] - t) < 0.06), None)
    right = next((s for s in segs if abs(s["a"] - t) < 0.06), None)
    if left is None or right is None:
        return False
    inside = lambda u, v: v - u > 0.2 and any(a < v - 0.1 and b > u + 0.1 for a, b, _ in good)
    return inside(max(left["a"], t - near), t) and inside(t, min(right["b"], t + near))


def told(p):
    """Eine Zeile für Bericht und Protokoll"""
    n = sum(b - a for a, b in p["open"])
    if not p["open"]:
        return "Belegt: Überall, wo gesprochen wird, bestätigen Geräusche oder Bild in der Nähe die Lage der Synchronfassung."
    mins = f"{n / 60:.1f}".replace(".", ",")
    return f"Belegt sind {100 * p['share']:.0f} % der Synchronfassung. Zum Anhören bleiben {len(p['open'])} Stelle(n), zusammen {mins} min."


def of_project(project, say=lambda f, t="": None):
    """Belege für einen fertigen Film messen und in seiner Projektdatei merken. Beide Quellen müssen da sein"""
    import json
    import os
    from . import tidyname as TN, track as TK, video as V
    from .jobs import Job, de_pre, en_pre
    from .project import load_project
    with open(project, encoding="utf-8") as f:
        data = json.load(f)
    j = {k: v for k, v in data["job"].items() if k in Job.__dataclass_fields__}
    j.update(en_path=TN.now(j["en_path"]), de_path=TN.now(j["de_path"]))
    for p in (j["en_path"], j["de_path"]):
        if not os.path.isfile(p):
            raise FileNotFoundError(TN.gone(p))
    job = Job(**j)
    res, segs = load_project(project, job, lambda m: None, [])
    if job.shift_ms:
        raise ValueError("Bei diesem Film ist die ganze Spur von Hand verschoben, da lässt sich nichts belegen.")
    ie, ig = ff.probe(job.en_path), ff.probe(job.de_path)
    ea, da = ie["audio"][job.en_track], ig["audio"][job.de_track]
    say(0.02, "Der Ton der Referenz wird gelesen")
    one = ff.read_all_mono(job.en_path, ea["rel"], TK.SR, en_pre(job))
    say(0.15, "Der Ton der anderen Fassung wird gelesen")
    two = ff.read_all_mono(job.de_path, da["rel"], TK.SR, de_pre(job, res["ratio"], da))
    vE = vG = None
    if ie["video"] and ig["video"]:
        fe = V.fingerprints(job.en_path, ie, lambda f: say(0.3 + 0.3 * f, "Das Bild der Referenz wird gelesen"))
        fg = V.fingerprints(job.de_path, ig, lambda f: say(0.6 + 0.3 * f, "Das Bild der anderen Fassung wird gelesen"))
        vE, vG = V.VideoTrack(fe, ea["start_time"] - ie["start_time"], 1), V.VideoTrack(fg, da["start_time"] - ig["start_time"], res["ratio"])
    say(0.92, "Belege werden gesammelt")
    data["proof"] = measure(segs, (one, two), (CT.voice(one), CT.voice(two)), vE, vG)
    with open(project + ".neu", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(project + ".neu", project)
    return data["proof"]
