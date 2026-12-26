"""Nachmessen, wenn die Schnittliste steht: Liegt der deutsche Ton überall dort, wo die gemeinsamen Geräusche ihn haben wollen?

Verglichen wird, wie sich der Klang in zwanzig Frequenzbändern alle 10 ms ändert. Das ist gröber als die Feinmessung am Tonsignal selbst, erkennt aber auch
Stellen, an denen Sprache, Kanäle oder Lautstärke stark abweichen. Was sehr eindeutig an einer anderen Stelle liegt, wird umgelegt, auch wenn dort bisher
der Originalton lief."""
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from . import edits as ED, ff
from . import track as TK

SR = TK.SR

HZ = SR // 80                   # Raster: 100 je Sekunde bei 8 kHz
WIN, HOP, HALF = 256, 80, 6.0   # Abtastwerte und s: so weit reicht ein Fenster nach beiden Seiten
REACH = 25.0                    # s: so weit wird gesucht
STEP = 4.0
SURE, CLEAR = 8.0, 1.6          # so weit muss der Gipfel aus dem Zufall ragen, und so viel höher als der nächste sein
OFF = 0.08                      # s: ab hier gilt es als daneben
SAME = 0.12                     # s: so nah beieinander gehören Messungen zusammen
FOREIGN = 0.10                  # Originalton zählt wie eine schwache Übereinstimmung
GAIN, LEAST = 25.0, 2.0         # Summe über die Bilder und s: weniger lohnt den Schnitt nicht
BETTER = 0.1                    # so viel klarer muss das Tonsignal selbst am neuen Versatz sein
FAR, ALONE = 0.5, 100.0         # s: bei so großen Sprüngen genügt Gleichstand. Gewinn, ab dem es ohne Gegenprobe geht (zu kurz für die Feinmessung)
SHORT = 3.0                     # s: solche Reste Originalton zwischen zwei Stücken laufen durch


def flux(x):
    """Klangänderung je 10 ms und Band, jedes Band gleich gewichtet"""
    if len(x) < WIN + HOP:
        return np.zeros((0, 20), np.float32)
    ed = np.unique(np.geomspace(3, WIN // 2, 21).astype(int))
    w, n = np.hanning(WIN).astype(np.float32), (len(x) - WIN) // HOP + 1
    out = np.empty((n, len(ed) - 1), np.float32)
    fr = np.lib.stride_tricks.sliding_window_view(x, WIN)[::HOP]
    for i in range(0, n, 20000):
        s = np.log(np.abs(np.fft.rfft(fr[i:i + 20000] * w, axis=1)) + 1e-3)
        for k in range(len(ed) - 1):
            out[i:i + 20000, k] = s[:, ed[k]:ed[k + 1]].mean(1)
    f = np.maximum(0, np.diff(out, axis=0, prepend=out[:1]))
    return (f - f.mean(0)) / (f.std(0) + 1e-6)


def _peak(A, B, t, d):
    """Bester Versatz des Fensters um t in der Nähe von d: (Versatz, Höhe, zweitbeste Höhe) oder None"""
    i, j, o, r = int((t - HALF) * HZ), int((t + HALF) * HZ), int(d * HZ), int(REACH * HZ)
    lo, hi = max(0, i + o - r), min(len(B), j + o + r)
    n = hi - lo - (j - i)
    if i < 0 or j > len(A) or n < 2 * HZ:
        return None
    f, g = A[i:j] - A[i:j].mean(0), B[lo:hi] - B[lo:hi].mean(0)
    N = 1 << int(np.ceil(np.log2(len(g) + len(f))))
    c = np.fft.irfft((np.fft.rfft(g, N, axis=0) * np.conj(np.fft.rfft(f, N, axis=0))).sum(1), N)[:n]
    mid = np.median(c)
    z = (c - mid) / (np.median(np.abs(c - mid)) * 1.48 + 1e-9)
    q = int(z.argmax())
    top = float(z[q])
    z[max(0, q - 25):q + 25] = 0
    return (lo + q - i) / HZ, top, float(z.max())


def _fit(A, B, a, b, d):
    """Übereinstimmung je 10 ms im Bereich a..b"""
    i = np.arange(int(a * HZ), int(b * HZ))
    j = i + int(round(d * HZ))
    ok = (j >= 0) & (j < len(B)) & (i < len(A))
    v = np.zeros(len(i), np.float32)
    v[ok] = (A[i[ok]] * B[j[ok]]).mean(1)
    return v


def _now(A, B, segs, a, b):
    v = np.full(int(b * HZ) - int(a * HZ), FOREIGN, np.float32)
    for s in segs:
        if s["src"] == "de" and s["b"] > a and s["a"] < b:
            x, y = max(a, s["a"]), min(b, s["b"])
            f = _fit(A, B, x, y, s["d"])
            i = int(x * HZ) - int(a * HZ)
            v[i:i + len(f)] = f[:len(v) - i]
    return v


def _taken(segs, a, b, d):
    """Anteil des Stücks a..b, dessen deutscher Ton an einer anderen Stelle des Films schon läuft"""
    n = sum(max(0.0, min(b + d, s["b"] + s["d"]) - max(a + d, s["a"] + s["d"])) for s in segs if s["src"] == "de" and (s["b"] <= a - REACH or s["a"] >= b + REACH))
    return n / max(0.1, b - a)


def _confirmed(sound, segs, a, b, d, win):
    """Gegenprobe mit der Feinmessung am Tonsignal: Ist die Übereinstimmung am neuen Versatz wirklich klarer als am bisherigen?"""
    def clear(x, y, o):
        m = TK.measure(sound[0], sound[1], [(x, y, o)], reach=0.05)[0]
        return None if m is None else float(np.mean(m[1].max(1)))
    n = new = old = far = 0.0
    for s in segs:
        x, y = max(a, s["a"]), min(b, s["b"])
        if s["src"] != "de" or y - x < 3 or abs(s["d"] - d) < 0.03:
            continue
        p, q = clear(x, y, d), clear(x, y, s["d"])
        if p is None or q is None:
            continue
        n, new, old, far = n + y - x, new + p * (y - x), old + q * (y - x), max(far, abs(s["d"] - d))
    if not n:
        return win >= ALONE
    return (new - old) / n >= (-BETTER if far >= FAR else BETTER)


def find(segs, sound, E_dur, G_dur):
    """Was umgelegt gehört: [(von, bis, Versatz, Gewinn, war dort Originalton?)]. sound: beide Tonspuren, 8 kHz mono, im selben Tempo"""
    A, B = flux(np.asarray(sound[0], np.float32)), flux(np.asarray(sound[1], np.float32))
    de = [s for s in segs if s["src"] == "de" and not s.get("alt")]
    if not de or not len(A) or not len(B):
        return []
    near = lambda t: min(de, key=lambda s: max(s["a"] - t, t - s["b"], 0))["d"]
    at = lambda t: next((s for s in segs if s["a"] <= t < s["b"]), None)
    T = [t for t in np.arange(HALF + 2, E_dur - HALF, STEP) if (s := at(t)) and s["src"] in ("de", "en") and not s.get("manual") and not s.get("alt")]
    with ThreadPoolExecutor(min(6, max(1, ff.cores() // 2))) as ex:
        got = list(ex.map(lambda t: _peak(A, B, t, near(t)), T))
    groups, n_sure = [], 0
    for t, r in zip(T, got):
        if r is None or r[1] < SURE or r[1] < CLEAR * r[2]:
            continue
        n_sure += 1
        s = at(t)
        if s["src"] == "de" and abs(r[0] - s["d"]) <= OFF:
            continue
        g = next((g for g in groups if abs(g["d"] - r[0]) < SAME and t - g["b"] <= 3 * STEP + 1), None)
        if g is None:
            groups.append(g := dict(a=t, b=t, d=r[0], all=[], en=0))
        g["b"] = t
        g["all"].append(r[0])
        g["d"] = float(np.median(g["all"]))
        g["en"] += s["src"] == "en"
    out = []
    for g in groups:
        if len(g["all"]) < 2 and not g["en"]:
            continue
        a, b = max(0.0, g["a"] - REACH), min(E_dur, g["b"] + REACH)
        gain = _fit(A, B, a, b, g["d"]) - _now(A, B, segs, a, b) - 0.02
        c = np.concatenate([[0.0], np.cumsum(gain, dtype=np.float64)])
        j = int((c - np.minimum.accumulate(c)).argmax())
        i = int(c[:j + 1].argmin())
        x, y, win = a + i / HZ, a + j / HZ, float(c[j] - c[i])
        if y - x < LEAST or win < GAIN or x + g["d"] < 0 or y + g["d"] > G_dur or _taken(segs, x, y, g["d"]) > 0.3:
            continue
        if any(s.get("manual") and s["b"] > x and s["a"] < y for s in segs):
            continue
        if not g["en"] and not _confirmed(sound, segs, x, y, g["d"], win):
            continue
        out.append((x, y, g["d"], win, bool(g["en"])))
    best = []
    for z in sorted(out, key=lambda z: -z[3]):
        if all(z[1] <= q[0] + 0.05 or z[0] >= q[1] - 0.05 for q in best):
            best.append(z)
    ff.dbg(f"[Nachmessung] {len(T)} Fenster, {n_sure} eindeutig, {len(best)} Stelle(n) werden umgelegt")
    return sorted(best)


def score(plans, sound):
    """Wie gut passen Schnittlisten zu den gemeinsamen Geräuschen? Eine Zahl je Liste, größer ist besser. Vergleichbar nur innerhalb desselben Films"""
    A, B = flux(np.asarray(sound[0], np.float32)), flux(np.asarray(sound[1], np.float32))
    return [float(_now(A, B, segs, 0.0, len(A) / HZ).mean()) if len(A) else 0.0 for segs in plans]


def apply(segs, places):
    """Neue Schnittliste mit den umgelegten Stellen"""
    out = [dict(s) for s in segs]
    for a, b, d, *_ in places:
        out = ED._cut_at(ED._cut_at(out, a), b)
        for i in ED._inside(out, a, b):
            s = out[i]
            s.update(src="de", d=d, xf=0.04, gain=0.0 if s["src"] != "de" else s.get("gain", 0.0), remeasured=True)
            for k in ("check", "key", "alt", "level_jump", "video_bad", "orig_d"):
                s.pop(k, None)
    edge = lambda t: any(abs(t - x) < 0.1 for a, b, *_ in places for x in (a, b))
    new = []
    for i, s in enumerate(out):
        if s["src"] == "en" and not s.get("manual") and s["b"] - s["a"] < SHORT and 0 < i < len(out) - 1 and out[i - 1]["src"] == out[i + 1]["src"] == "de" and (edge(s["a"]) or edge(s["b"])):
            s = {k: v for k, v in dict(s, src="de", d=out[i - 1]["d"], xf=0.04, gain=0.0, remeasured=True).items() if k not in ("check", "key")}
        if new and new[-1]["src"] == s["src"] == "de" and abs(new[-1]["d"] - s["d"]) < 0.004 and new[-1].get("remeasured") and s.get("remeasured"):
            new[-1]["b"] = s["b"]
        elif s["b"] - s["a"] > 0.02 or not new:
            new.append(s)
        else:
            new[-1]["b"] = s["b"]
    for p, q in zip(new, new[1:]):
        q["a"] = p["b"]
    return new


def run(segs, sound, E_dur, G_dur, log=lambda m: None):
    """Nachmessen und umlegen. Rückgabe: (Schnittliste, Stellen)"""
    places = find(segs, sound, E_dur, G_dur)
    if not places:
        return segs, []
    back = sum(z[4] for z in places)
    log(f"Nachgemessen an gemeinsamen Geräuschen: {len(places)} Stelle(n) genauer gelegt" + (f", an {back} davon läuft jetzt die Synchronfassung statt des Originaltons" if back else "") + " – "
        + ", ".join(ff.fmt_time(z[0], ms=False) for z in places[:12]) + (" …" if len(places) > 12 else "") + ".")
    return apply(segs, places), places
