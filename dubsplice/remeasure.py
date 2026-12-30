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


# ---------------------------------------------------------------------------- Dialoge entscheiden mit
AGREE = 0.15                    # s: so nah müssen Stimmen und Geräusche beieinander liegen
WIDE = 1.6                      # s: so weit reicht die Feinmessung
PEAK, AHEAD = 0.9, 1.25         # mittlere Übereinstimmung am neuen Versatz, und so viel klarer als an jedem anderen
WORTH, LESS, SNAP = 10.0, 4.0, 3.0      # Mindestgewinn. s: um so viel muss der versetzte Dialog weniger werden, und so nah gilt ein vorhandener Schnitt als die Grenze
EVEN = 0.03                     # s: bis hierhin gilt ein Bereich als ein Stück
ROUNDS = 3
VOTES, VOTE = 3, 4.0           # so viele einzelne Fenster müssen für sich klar übereinstimmen, sonst war der Gipfel Zufall
DULL = 0.5                      # was ein Fenster mindestens gewinnen muss, damit es zum Bereich gehört


def _late(voices, segs, sound):
    from . import control as CT
    return CT.dialogs(*voices, segs, sound)


def _weight(late):
    """Wie viel versetzter Dialog steht noch in der Liste? Sekunden, unsichere Stellen zählen halb"""
    return sum((x["b"] - x["a"]) * (1.0 if x["sure"] else 0.5) for x in late)


def take_back(before, segs, places, sound, voices, log=lambda m: None):
    """Umgelegte Stellen zurücknehmen, an denen der Dialog erst seit dem Umlegen versetzt ist. Rückgabe: (Schnittliste, übrige Stellen)"""
    if not places or voices is None or any(v is None for v in voices):
        return segs, places
    was, now = _late(voices, before, sound), _late(voices, segs, sound)
    over = lambda x, z: min(x["b"], z[1]) - max(x["a"], z[0])
    bad = [z for z in places if any(over(x, z) > 4 for x in now) and not any(over(x, z) > 4 for x in was)]
    if not bad:
        return segs, places
    rest = [z for z in places if z not in bad]
    new = apply(before, rest) if rest else before
    if _weight(_late(voices, new, sound)) >= _weight(now):
        return segs, places
    log(f"{len(bad)} Stelle(n) wieder wie vorher, dort passte der Dialog danach schlechter: " + ", ".join(ff.fmt_time(z[0], ms=False) for z in bad[:8]) + ".")
    return new, rest


def by_dialog(segs, sound, voices, E_dur, G_dur, log=lambda m: None):
    """Stellen berichtigen, an denen Sprechrhythmus und Geräusche unabhängig voneinander denselben Versatz zeigen. Jede Änderung muss den versetzten Dialog
    weniger machen, sonst bleibt alles, wie es war. Rückgabe: (Schnittliste, Stellen)"""
    if voices is None or any(v is None for v in voices):
        return segs, []
    late, done, tried = _late(voices, segs, sound), [], set()
    for _ in range(ROUNDS):
        change = False
        for x in list(late):
            key = (round(x["a"]), round(x["lag"], 1))
            if key in tried:
                continue
            tried.add(key)
            z = _place(segs, sound, x, E_dur, G_dur)
            if z is None:
                continue
            new = apply(segs, [z])
            after = _late(voices, new, sound)
            if _weight(after) > _weight(late) - LESS:
                continue
            ff.dbg(f"[Dialoge] {ff.fmt_time(z[0])}–{ff.fmt_time(z[1])}: Versatz auf {z[2]:+.3f} s berichtigt")
            segs, late, change = new, after, True
            done.append(z)
        if not change:
            break
    if done:
        log(f"Nach Dialog und Geräuschen berichtigt: {len(done)} Stelle(n) – " + ", ".join(ff.fmt_time(z[0], ms=False) for z in sorted(done)[:12]) + (" …" if len(done) > 12 else "") + ".")
    return segs, sorted(done)


def _place(segs, sound, x, E_dur, G_dur):
    """Bereich und Versatz zu einer versetzten Dialogstelle: (von, bis, Versatz, Gewinn, False) oder None. Der Sprechrhythmus sagt, wo ungefähr zu suchen ist,
    die Geräusche müssen dort klarer übereinstimmen als überall sonst im Umkreis"""
    own = [s for s in segs if s["src"] == "de" and not s.get("alt") and s["b"] > x["a"] and s["a"] < x["b"]]
    if not own or abs(x["lag"]) > WIDE - 0.2:
        return None
    d0 = max(own, key=lambda s: min(s["b"], x["b"]) - max(s["a"], x["a"]))["d"]
    a, b = max(0.0, x["a"] - REACH), min(E_dur - TK.WIN - 0.1, x["b"] + REACH)
    ts = np.arange(a, b, TK.HOP)
    if len(ts) < 6:
        return None
    C = np.clip(TK._curves(sound[0], sound[1], ts, d0, WIDE) - TK.FLOOR, 0, TK.TOP)
    mid, n = ts + TK.WIN / 2, C.shape[1]
    zero = (n - 1) // 2
    at = [next((s for s in segs if s["a"] <= t < s["b"]), None) for t in mid]
    here = np.array([s is not None and s["src"] == "de" and abs(s["d"] - d0) <= EVEN and x["a"] <= t < x["b"] for s, t in zip(at, mid)])
    if here.sum() < 4:
        return None
    total = np.convolve(C[here].mean(0), np.ones(3) / 3, "same")
    lo, hi = zero + int((x["lag"] - AGREE) * 1000), zero + int((x["lag"] + AGREE) * 1000) + 1
    k = lo + int(total[lo:hi].argmax())
    rest = total.copy()
    rest[min(lo, k - 15):max(hi, k + 16)] = 0            # dicht daneben liegen oft Nachbarstücke, die um wenige Hundertstel anders sitzen
    if total[k] < PEAK or total[k] < AHEAD * rest.max():
        return None
    near = lambda c, j: c[max(0, j - 4):j + 5].max() if 0 <= j < n else 0.0
    if sum(near(c, k) >= VOTE for c in C[here]) < VOTES:
        return None
    d = d0 + (k - zero) / 1000
    gain = np.array([-TK.TOP if s is None or s["src"] != "de" or s.get("alt") or s.get("manual") else near(c, k) - near(c, zero + int(round((s["d"] - d0) * 1000))) - DULL for s, c in zip(at, C)])
    c = np.concatenate([[0.0], np.cumsum(gain)])
    j = int((c - np.minimum.accumulate(c)).argmax())
    i = int(c[:j + 1].argmin())
    if j <= i:
        return None
    u, v = _border(segs, sound, float(mid[i] - TK.HOP / 2), d), _border(segs, sound, float(mid[j - 1] + TK.HOP / 2), d)
    if min(v, x["b"]) - max(u, x["a"]) < min(6.0, 0.5 * (x["b"] - x["a"])) or c[j] - c[i] < WORTH or u + d < 0 or v + d > G_dur or _taken(segs, u, v, d) > 0.3:
        return None
    return u, v, d, float(c[j] - c[i]), False


def _border(segs, sound, t, d):
    """Grenze einer berichtigten Stelle: ein vorhandener Schnitt in der Nähe, sonst die leiseste Stelle im Umkreis"""
    e = min((s["a"] for s in segs[1:]), key=lambda q: abs(q - t), default=None)
    if e is not None and abs(e - t) <= SNAP:
        return float(e)
    was = next((s["d"] for s in segs if s["src"] == "de" and s["a"] <= t < s["b"]), d)
    best = None
    for q in np.arange(t - 0.8, t + 0.81, 0.05):
        loud = 0.0
        for o in (d, was):
            i = int((q + o) * SR)
            g = sound[1][max(0, i - 400):max(0, i + 400)]
            loud = max(loud, float(np.abs(g).mean()) if len(g) else 0.0)
        if best is None or loud < best[0]:
            best = (loud, float(q))
    return best[1]


# ---------------------------------------------------------------------------- Andere Originalspuren als Zeugen
AGREED, PACE, FEW = 7.0, 6.0, 20         # so klar müssen beide Originalspuren gleich laufen, s zwischen zwei Messungen, und so viele braucht es
APART = 0.4                              # s: weiter auseinander sind sie nicht dieselbe Tonmischung
AGAIN = 3                                # so oft wird nachgemessen: Nach dem Umlegen zeigen sich manchmal weitere Stellen


def between(first, other):
    """Um wie viel liegt eine zweite Originalspur gegen die gewählte versetzt? -> Funktion Zeit -> s, oder None, wenn sie nicht dieselben Geräusche enthält"""
    A, B = flux(np.asarray(first, np.float32)), flux(np.asarray(other, np.float32))
    n, r, got = int(5 * HZ), int(2 * HZ), []
    T = np.arange(10, min(len(A), len(B)) / HZ - 10, PACE)
    for t in T:
        i = int(t * HZ)
        f, g = A[i - n:i + n], B[i - n - r:i + n + r]
        N = 1 << int(np.ceil(np.log2(len(g) + len(f))))
        c = np.fft.irfft((np.fft.rfft(g - g.mean(0), N, axis=0) * np.conj(np.fft.rfft(f - f.mean(0), N, axis=0))).sum(1), N)[:2 * r]
        z = (c - np.median(c)) / (np.median(np.abs(c - np.median(c))) * 1.48 + 1e-9)
        q = int(z.argmax())
        if z[q] >= AGREED and abs(q - r) / HZ <= APART:
            got.append((t, (q - r) / HZ))
    if len(got) < max(FEW, 0.25 * len(T)):
        return None
    t, d = np.array(got).T
    d = np.array([np.median(d[max(0, k - 2):k + 3]) for k in range(len(d))])          # einzelne Ausreißer glätten
    return lambda x: float(np.interp(x, t, d))


def _filled(before, new, sound):
    """Wo bisher das Original lief und die Synchronfassung an der neuen Lage stumm ist, bleibt das Original: Dort füllt es einen Aussetzer"""
    loud = lambda x, a, b: float(np.sqrt(np.mean(np.square(x[max(0, int(a * SR)):max(0, int(b * SR))], dtype=np.float64)))) if b * SR <= len(x) and b - a > 0.05 else 0.0
    for o in before:
        if o["src"] != "en" or o["b"] - o["a"] < 0.2:
            continue
        back = any(s["src"] == "de" and (lo := max(o["a"], s["a"])) < (hi := min(o["b"], s["b"])) - 0.2 and loud(sound[1], lo + s["d"], hi + s["d"]) < 1e-4 for s in new)
        if back:
            new = ED._cut_at(ED._cut_at(new, o["a"]), o["b"])
            for i in ED._inside(new, o["a"], o["b"]):
                new[i] = dict(o, a=new[i]["a"], b=new[i]["b"])
    return new


def settle(segs, sound, voices, E_dur, G_dur, others=(), log=lambda m: None):
    """So lange nachmessen, bis sich nichts mehr bewegt. others: weitere Originalspuren (8 kHz mono). Viele Filme bringen mehrere Sprachen mit, und oft hat eine davon
    dieselben Geräusche wie die Synchronfassung, während sie in der gewählten schwach sind. Rückgabe: (Schnittliste, Stellen)"""
    moved = []

    def rounds(segs, snd):
        total = []
        for _ in range(AGAIN):
            places = find(segs, snd, E_dur, G_dur)
            if not places:
                break
            new, places = take_back(segs, _filled(segs, apply(segs, places), sound), places, sound, voices)
            if not places:
                break
            segs, total = new, total + places
        return segs, total
    segs, more = rounds(segs, sound)
    moved += more
    for k, x in enumerate(others):
        shift = between(sound[0], x)
        ff.dbg(f"[Zeuge] weitere Originalspur {k + 1}: " + ("andere Geräusche" if shift is None else "dieselben Geräusche"))
        if shift is None:
            continue
        # Den Zeugen auf die Zeit der gewählten Spur bringen: Was dort schon richtig liegt, bleibt dann unberührt
        at = np.arange(0, len(sound[0]) + SR, SR // 10) / SR
        late = np.array([shift(t) for t in at])
        n = np.arange(len(sound[0]), dtype=np.float64)
        x = np.interp(n + np.interp(n / SR, at, late) * SR, np.arange(len(x)), x, left=0.0, right=0.0).astype(np.float32)
        before = segs
        segs, more = rounds(segs, (x, sound[1]))
        # Nur wenn die Stimmen der gewählten Spur danach nicht schlechter passen
        if more and voices is not None and all(v is not None for v in voices) and _weight(_late(voices, segs, sound)) > _weight(_late(voices, before, sound)) + 2:
            segs, more = before, []
        if more:
            segs, last = rounds(segs, sound)            # wo die gewählte Spur selbst deutlich ist, hat sie das letzte Wort
            more += last
            log(f"Eine weitere Originalspur half beim Nachmessen: {len(more)} Stelle(n) genauer gelegt – " + ", ".join(ff.fmt_time(z[0], ms=False) for z in sorted(more)[:12]) + (" …" if len(more) > 12 else "") + ".")
            moved += more
    return segs, moved
