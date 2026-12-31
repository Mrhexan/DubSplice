"""Wo widersprechen sich Ton und Bild? Dort laufen in einer der beiden Dateien Bild und Ton nicht zusammen.

Der Schnittplan legt den Synchronton auf den Ton der Referenz: Geräusche haben beide gemeinsam, und das stimmt fast immer auf die Millisekunde. Ist der Ton der
Referenz dort aber selbst versetzt, übernimmt die neue Spur den Fehler. Dann hilft das Bild: Es zeigt, wo der Synchronton in seiner eigenen Datei hingehört.
Welche Datei recht hat, lässt sich nicht messen, nur ansehen. Hier steht deshalb nur, wo und um wie viel, entschieden wird im Editor."""
from concurrent.futures import ThreadPoolExecutor
import subprocess
from types import SimpleNamespace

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


def strikes(sound, a, b, d, most=5):
    """Deutliche Geräusche zwischen a und b, die in beiden Spuren zugleich einsetzen, das stärkste zuerst: [Zeit in der Referenz]. d: Versatz nach dem Ton"""
    def rise(x, t):
        y = np.abs(x[max(0, int(t * TK.SR)):max(0, int((t + b - a) * TK.SR))])
        m = len(y) // 80                                        # je 10 ms
        c = np.concatenate([[0.0], np.cumsum(np.log(y[:m * 80].reshape(m, 80).mean(1) + 1e-4))]) if m else np.zeros(1)
        out, i = np.full(m, -9.0), np.arange(6, max(6, m - 6))
        out[i] = (c[i + 3] - c[i]) / 3 - (c[i] - c[i - 6]) / 6
        return out
    x, y = rise(sound[0], a), rise(sound[1], a + d)
    z = np.minimum(x[:min(len(x), len(y))], y[:min(len(x), len(y))])
    out = []
    for i in np.argsort(-z):
        t = a + i / 100
        if z[i] < 0.8 or len(out) >= most:
            break
        if a + 0.7 < t < b - 0.7 and all(abs(t - o) > 1.5 for o in out):
            out.append(round(float(t), 2))
    return out


WIN, PLACES = 24.0, 14          # s je Stichprobe, und so viele höchstens


def _strip(path, v, starts):
    """Bild der Stichproben, klein wie in video.fingerprints: dict(times, frames, crop)"""
    crop = VID.detect_crop(path, v["rel"], v.get("duration") or max(starts) + WIN)
    flt = f"fps={VID.VFPS}:start_time=0," + (f"crop={crop[0]}:{crop[1]}:{crop[2]}:{crop[3]}," if crop and crop[0] > 16 and crop[1] > 16 else "") + f"scale={VID.W}:{VID.H}:flags=area,format=gray"

    def read(t):
        p = subprocess.run([ff.FFMPEG, "-v", "error", "-nostdin", "-skip_loop_filter", "all", "-ss", f"{t:.3f}", "-i", path, "-t", f"{WIN:.2f}", "-map", f"0:V:{v['rel']}", "-an", "-sn", "-dn", "-vf", flt, "-f", "rawvideo", "pipe:1"],
                           stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, check=False, **ff._POPEN_KW)
        return np.frombuffer(p.stdout, np.uint8)[:len(p.stdout) // (VID.W * VID.H) * VID.W * VID.H].reshape(-1, VID.H, VID.W)
    with ThreadPoolExecutor(4) as ex:
        got = list(ex.map(read, starts))
    return dict(times=np.concatenate([t + np.arange(len(x)) / VID.VFPS for t, x in zip(starts, got)]), frames=np.concatenate(got), crop=crop)


def glance(ie, en_track, ig, de_track, r, places, sound):
    """Stichprobe vor dem Auftrag. places: [(Zeit in der Referenz, Versatz)] aus dem Tonvergleich, sound: beide Tonspuren im Tempo der Referenz.
    -> (Stellen mit Widerspruch, geprüfte Stellen, größter Abstand in s)"""
    from . import refine as RF
    oe = ie["audio"][en_track]["start_time"] - ie["start_time"]
    og = ig["audio"][de_track]["start_time"] - ig["start_time"]
    secs, use = [len(x) / TK.SR for x in sound], []
    for t, d in sorted(places):
        a = t - WIN / 2
        if a > 1 and a + d > 1 and a + WIN < secs[0] - 1 and a + d + WIN < secs[1] - 1 and (not use or a > use[-1][0] + WIN + 2):
            use.append((a, d))
    use = [use[i] for i in np.unique(np.linspace(0, len(use) - 1, PLACES).astype(int))] if use else []
    segs = []
    for a, d in use:                                            # der Tonvergleich ist nur auf Hundertstel genau
        m = TK.measure(sound[0], sound[1], [(a + 1.5, a + WIN - 1.5, d)], reach=0.3)[0]
        c = m[1].mean(0) if m is not None else np.zeros(601)
        segs.append(dict(src="de", a=a + 1.5, b=a + WIN - 1.5, d=d + (int(c.argmax()) - 300) / 1000))
    if len(segs) < 4:
        return 0, 0, 0.0
    fE = _strip(ie["path"], ie["video"][0], [a + oe for a, _ in use])
    fG = _strip(ig["path"], ig["video"][0], sorted((a + d) / r + og for a, d in use))
    vE, vG = VID.VideoTrack(fE, oe, 1), VID.VideoTrack(fG, og, r)
    plain, gone = vG.vec, [0.0] * len(segs)
    for _ in range(2):                                          # anderer Bildausschnitt: beim zweiten Mal an den Bildern gelernt, die wirklich zusammengehören
        vG.vec = plain
        if not RF._learn_framing(SimpleNamespace(_vfp=(fE, fG)), dict(vE=vE, vG=vG, plan=[dict(start=s["a"], end=s["b"], d_fine=s["d"] + o) for s, o in zip(segs, gone)]), lambda m: None, step=0.12):
            break
        gone = [_picture(vE, vG, s["a"], s["b"], s["d"]) or 0.0 for s in segs]
    use = [k for k, s in enumerate(segs) if _heard(sound, s["a"], s["b"], s["d"])]
    off = [_picture(vE, vG, segs[k]["a"], segs[k]["b"], segs[k]["d"]) or 0.0 for k in use]
    base = float(np.median(off)) if off else 0.0                # überall gleich weit daneben: Das gleicht die Analyse aus
    bad = [abs(o) for o in off if min(abs(o), abs(o - base)) >= APART - 0.001]
    return len(bad), len(use), float(max(bad, default=0.0))


def told(places):
    if not places:
        return ""
    n, far = len(places), max(abs(x["picture"] - x["sound"]) for x in places)
    secs = sum(x["b"] - x["a"] for x in places)
    return (f"Ton und Bild widersprechen sich an {n} Stelle{'n' if n != 1 else ''}, zusammen {ff.fmt_time(secs, ms=False)}, um bis zu {far:.2f} s. In einer der beiden Dateien laufen sie dort nicht zusammen. "
            "Im Editor lässt sich wählen, wonach sich die neue Spur richtet.").replace(f"{far:.2f}", f"{far:.2f}".replace(".", ","))
