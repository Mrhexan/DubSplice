"""Strecken umlegen, in denen das Bild der Synchronfassung klar an eine andere Stelle gehört.

Die Schlusskontrolle vergleicht jedes Stück im Mittel. Passen in einem langen Stück nur die letzten zwanzig Sekunden nicht, fällt das dort nicht auf.
Hier wird Sekunde für Sekunde verglichen. Umgelegt wird nur, wenn drei Dinge zusammenkommen: Das Bild passt jetzt nicht und anderswo sehr gut, die Geräusche
halten nicht an der jetzigen Lage fest, und danach läuft kein Synchronton doppelt. Viele Filme verwenden Bilder zweimal, dort behält der Ton recht."""
import numpy as np

from . import edits as ED, ff
from .video import VFPS

STEP, WIN, REACH = 0.5, 1.0, 12.0       # s: Raster, Länge eines Vergleichs, so weit wird gesucht
WRONG, RIGHT, AHEAD = 0.6, 0.8, 0.25    # So wenig passt es jetzt höchstens, so gut anderswo mindestens, und so viel besser ist es dort
LEAST = 8.0                             # s: Kürzeres bleibt, wie es ist
HELD = 3.5                              # Ragt der Gleichlauf der Geräusche so weit aus dem Zufall, gilt der Ton
HOLDS = 0.72                            # ab hier zeigen beide Fassungen dasselbe
REST = 3.0                              # s: Kürzere Reste an der Grenze laufen im Original
TWICE = 0.6                             # s: So viel Synchronton darf an einer Grenze höchstens doppelt laufen
HZ, SR = 100, 8000


def _sims(vE, vG, ts, d):
    """Übereinstimmung je Zeitpunkt, wenn die andere Fassung um d versetzt liegt"""
    T = (ts[:, None] + np.arange(0, WIN, 2 / VFPS)[None]).ravel()
    s = np.nan_to_num(vE.sim(vG, T, T + d), nan=-1.0).reshape(len(ts), -1)
    return s.mean(1)


def _good(vE, vG, ts, d):
    """Wie _sims, das Bild darf dabei bis zu drei Bilder vom Ton abweichen"""
    return np.max([_sims(vE, vG, ts, d + o) for o in (-0.12, -0.06, 0.0, 0.06, 0.12)], axis=0)


def _bands(x):
    """Klangänderung in vier Bereichen, 100 je Sekunde"""
    X, f, out = np.fft.rfft(x), np.fft.rfftfreq(len(x), 1 / SR), []
    for lo, hi in ((60, 250), (250, 700), (700, 1800), (1800, 3800)):
        y = np.abs(np.fft.irfft(np.where((f >= lo) & (f <= hi), X, 0), len(x)))
        n = len(y) // (SR // HZ)
        out.append(np.diff(np.log(y[:n * (SR // HZ)].reshape(n, -1).mean(1) + 1e-4)))
    v = np.stack(out, 1)
    return (v - v.mean(0)) / (v.std(0) + 1e-6)


def held(sound, a, b, d):
    """Wie deutlich halten die gemeinsamen Geräusche in a..b am Versatz d fest? In Streuungen über dem Zufall, None = nicht messbar"""
    lo, hi = int((a + d - REACH) * SR), int((b + d + REACH) * SR)
    if a < 0 or lo < 0 or hi > len(sound[1]) or b * SR > len(sound[0]) or b - a < 2:
        return None
    E, G = _bands(np.asarray(sound[0][int(a * SR):int(b * SR)], np.float64)), _bands(np.asarray(sound[1][lo:hi], np.float64))
    n = 1 << int(np.ceil(np.log2(len(G) + len(E))))
    c = np.fft.irfft((np.fft.rfft(G, n, axis=0) * np.conj(np.fft.rfft(E, n, axis=0))).sum(1), n)[:len(G) - len(E)]
    z = (c - np.median(c)) / (np.median(np.abs(c - np.median(c))) * 1.48 + 1e-9)
    k = int(REACH * HZ)
    return float(z[max(0, k - 15):k + 16].max())


def _strays(vE, vG, s):
    """Strecken im Stück s, deren Bild zusammenhängend an derselben anderen Stelle passt: [(von, bis, Versatz)]"""
    ts = np.arange(s["a"], s["b"] - WIN, STEP)
    if len(ts) * STEP < LEAST / 2:
        return []
    now = _good(vE, vG, ts, s["d"])
    if np.convolve(now < WRONG, np.ones(8), "valid").max(initial=0) < 4:          # fast alle Stücke sind hier schon fertig
        return []
    off = np.arange(-REACH, REACH + 0.01, 0.08)
    off = off[np.abs(off) > 0.5]
    M = np.stack([_sims(vE, vG, ts, s["d"] + o) for o in off])
    out = []
    # Welcher eine Versatz erklärt am längsten, was jetzt nicht passt?
    for _ in range(4):
        won = np.where((M >= RIGHT) & (M - now > AHEAD), 1.0, np.where(M - now > 0.05, 0.0, -1.0))
        best = None
        for k, row in enumerate(won):
            c = np.concatenate([[0.0], np.cumsum(row)])
            low = np.minimum.accumulate(c)
            j = int((c - low).argmax())
            if best is None or c[j] - low[j] > best[0]:
                best = (float(c[j] - low[j]), int(c[:j + 1].argmin()), j, k)
        gain, i, j, k = best
        if gain * STEP < LEAST / 2 or (j - i) * STEP < LEAST / 2:
            break
        d = s["d"] + off[k]
        fine = [float(np.median(_sims(vE, vG, ts[i:j], d + o))) for o in np.arange(-0.12, 0.121, 0.02)]
        d += float(np.arange(-0.12, 0.121, 0.02)[int(np.argmax(fine))])
        out.append((float(ts[i]), float(ts[j - 1] + WIN), d))
        M[:, max(0, i - 2):j + 2] = -1.0
    return out


def _joint(ts, first, then, lo, hi, gap):
    """Wo endet die eine Lage und beginnt die andere, wenn dazwischen gap Sekunden nur in der Referenz stehen? -> (Ende, Anfang)"""
    gap = max(0.0, gap)
    w = (ts >= lo - 0.05) & (ts <= hi + 0.05)
    t, k = ts[w], int(round(gap / 0.1))
    if hi - lo <= gap or len(t) <= k + 1:
        return lo, hi
    a, b = np.concatenate([[0.0], np.cumsum(first[w])]), np.concatenate([np.cumsum(then[w][::-1])[::-1], [0.0]])
    n = len(t) - k
    q = int((a[:n + 1] + b[k:k + n + 1]).argmax())
    x = float(min(max(lo + 0.1 * q + WIN / 2, lo), hi - gap))          # ein Vergleich gilt für eine ganze Sekunde, die Grenze liegt in seiner Mitte
    return x, x + gap


def find(segs, vE, vG, sound, E_dur, G_dur):
    """Was umgelegt gehört: [dict(a, b, d, left, right, was, held)]. a..b läuft künftig bei d. left..a und b..right zeigen beide Fassungen Verschiedenes, dort läuft das Original"""
    out = []
    for n, s in enumerate(segs):
        if s["src"] != "de" or any(s.get(k) for k in ("alt", "room", "manual", "glitch", "eased")) or s["b"] - s["a"] < 4:
            continue
        for a, b, d in _strays(vE, vG, s):
            # Wie weit reicht das Bild dort wirklich? Auch in den Originalton daneben, nicht aber in andere Stücke der Synchronfassung
            before, after = segs[n - 1] if n else None, segs[n + 1] if n + 1 < len(segs) else None
            lo = before["a"] if before and before["src"] == "en" and not before.get("manual") else s["a"]
            hi = after["b"] if after and after["src"] == "en" and not after.get("manual") else s["b"]
            ts = np.arange(max(0.0, lo), hi - WIN / 2, 0.1)
            here, there = _good(vE, vG, ts, s["d"]), _good(vE, vG, ts, d)
            inside = (ts >= a) & (ts <= b - WIN)
            if inside.sum() < 5 or np.median(there[inside]) < RIGHT or np.median(here[inside]) > WRONG:
                continue
            i, j = int(np.flatnonzero(inside)[0]), int(np.flatnonzero(inside)[-1])
            fits = np.convolve(there >= HOLDS, np.ones(5) / 5, "same") >= 0.6
            stays = (ts >= s["a"]) & (ts < s["b"]) & (here > there + 0.05) & (here >= HOLDS)
            while i > 0 and fits[i - 1] and not stays[i - 1]:
                i -= 1
            while j < len(ts) - 1 and fits[j + 1] and not stays[j + 1]:
                j += 1
            x, y = float(ts[i]) + (0.0 if i == 0 else WIN / 2), float(ts[j]) + WIN / 2
            y = hi if j == len(ts) - 1 else y
            if y - x < LEAST:
                continue
            # Bis wohin passt die bisherige Lage davor, und ab wo danach wieder?
            # Einzelne ähnliche Bilder gibt es immer, es zählt nur, was drei Sekunden lang zusammenhängt
            own = (ts >= s["a"]) & (ts < s["b"])
            firm = np.convolve(own & (here >= HOLDS), np.ones(31), "full")
            L = np.flatnonzero((firm[:len(ts)] >= 25) & own & (here >= HOLDS) & (ts < x - WIN / 2))
            R = np.flatnonzero((firm[30:30 + len(ts)] >= 25) & own & (here >= HOLDS) & (ts > y))
            left = min(x, float(ts[L[-1]]) + WIN) if len(L) else (s["a"] if 0 < x - s["a"] < REST else x)
            right = max(y, float(ts[R[0]]) + 0.1) if len(R) else (s["b"] if 0 < s["b"] - y < REST else y)          # ein längerer Rest, der nirgends passt, bleibt, wie er war
            if x + d < 0 or y + d > G_dur + 0.5:
                continue
            # Zwischen beiden Lagen läuft genau so viel Original, wie der Synchronton kürzer ist. Dann geht kein Satz verloren und keiner kommt zweimal
            if len(L):
                left, x = _joint(ts, here, there, max(s["a"], left - WIN), min(x + WIN, b), s["d"] - d)
            if len(R):
                y, right = _joint(ts, there, here, max(a, y - WIN), min(right + WIN, s["b"]), d - s["d"])
            twice = max(left + s["d"] - (x + d) if len(L) else 0.0, y + d - (right + s["d"]) if len(R) else 0.0)
            # Denselben Ton benutzt manchmal schon ein anderes Stück. Zeigt es dort ein schlechter passendes Bild, weicht es dem Original
            other, drop = 0.0, []
            for q in segs:
                qa, qb = max(q["a"], x + d - q["d"]) if q["src"] == "de" else 0.0, min(q["b"], y + d - q["d"]) if q["src"] == "de" else 0.0
                if q["src"] != "de" or q is s or q.get("room") or q.get("alt") or qb - qa < 0.1:
                    continue
                tq = np.arange(qa, max(qa + 0.05, qb - WIN / 2), 0.1)
                if not q.get("manual") and np.median(_good(vE, vG, tq, q["d"])) < np.median(_good(vE, vG, tq + q["d"] - d, d)) + (0.08 if q["b"] - q["a"] < 4 else -0.08):          # ein kurzer Schnipsel weicht auch bei Gleichstand
                    drop.append((float(qa), float(qb)))
                else:
                    other += qb - qa
            z = held(sound, max(x, s["a"]), min(y, s["b"]), s["d"])
            ff.dbg(f"[Bildlage] {x:.1f}–{y:.1f} s: {s['d']:.2f} -> {d:.2f}, Bild {np.median(here[inside]):.2f} -> {np.median(there[inside]):.2f}, Geräusche {z}, doppelt {twice:.2f}/{other:.2f} s, Original {left:.1f}/{right:.1f}, weicht {drop}")
            if z is None or z >= HELD or twice > TWICE or other > TWICE or sum(v - u for u, v in drop) > 0.5 * (y - x):
                continue
            out.append(dict(a=x, b=y, d=float(d), left=left, right=right, was=s["d"], held=z, drop=drop))
    best = []
    for x in sorted(out, key=lambda x: x["a"] - x["b"]):
        if all(x["right"] <= y["left"] + 0.05 or x["left"] >= y["right"] - 0.05 for y in best):
            best.append(x)
    return sorted(best, key=lambda x: x["a"])


def apply(segs, places):
    """Neue Schnittliste mit den umgelegten Strecken"""
    out = [dict(s) for s in segs]
    for x in places:
        for t in (x["left"], x["a"], x["b"], x["right"], *(t for g in x["drop"] for t in g)):
            out = ED._cut_at(out, t)
        for a, b, src in ((x["left"], x["a"], "en"), (x["a"], x["b"], "de"), (x["b"], x["right"], "en"), *((u, v, "en") for u, v in x["drop"])):
            if b - a < 0.15:
                continue
            for i in ED._inside(out, a, b):
                s = {k: v for k, v in out[i].items() if k not in ("check", "key", "level_jump", "video_bad", "orig_d", "d", "moved_in", "moved_out")}
                out[i] = dict(s, src=src, xf=0.04, gain=0.0 if s["src"] != src else s.get("gain", 0.0), picture=True, **(dict(d=x["d"]) if src == "de" else {}))
    new = []
    for s in out:
        if new and s.get("picture") and new[-1].get("picture") and new[-1]["src"] == s["src"] and abs((new[-1].get("d") or 0) - (s.get("d") or 0)) < 0.004:
            new[-1]["b"] = s["b"]
        else:
            new.append(s)
    return new


def run(segs, res, sound, log=lambda m: None):
    """Nachsehen und umlegen. Rückgabe: (Schnittliste, Strecken)"""
    vE, vG = res.get("vE"), res.get("vG")
    if vE is None or vG is None:
        return segs, []
    places = find(segs, vE, vG, sound, res["E_dur"], res["G_dur"])
    if not places:
        return segs, []
    log(f"Am Bild berichtigt: {len(places)} Strecke(n), zusammen {sum(x['b'] - x['a'] for x in places):.0f} s, bei " + ", ".join(ff.fmt_time(x["a"], ms=False) for x in places[:12]) + ". Dort passte das Bild klar an anderer Stelle, und die Geräusche sprachen nicht dagegen.")
    return apply(segs, places), places
