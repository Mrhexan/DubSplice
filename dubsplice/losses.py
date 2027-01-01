"""Aufnahmen, in denen laufend Ton fehlt.

Manche Digitalisierungen (vor allem von VHS) verlieren beim Aufzeichnen immer wieder ein paar Ton-Pakete. Das Bild der Datei bleibt
vollständig, ihr Ton rutscht gegen dieses Bild aber mit jedem Verlust weiter weg, über einen Film um viele Sekunden. Das
Bild sagt dann nicht mehr, wo der Ton liegt. Dafür ist die Richtung bekannt: Der Versatz kann nur fallen. Mit diesem
Wissen lässt sich sein Verlauf am Ton verfolgen, auch wo nur einzelne Geräusche beider Fassungen gemeinsam sind (trace).

Eine AVI-Datei verrät die Stellen meist selbst (avi_holes). Dann wird nichts gemessen: patch setzt die Verluste als Stille wieder
ein, alles Weitere läuft wie bei jeder Datei, und fill_holes füllt am Schluss die bekannten Lücken.
"""
import functools
import os
import struct
import subprocess
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction

import numpy as np

from . import ff
from .track import SR

MIN_LOST = 1.0          # s: so viel kürzer als sein Bild muss der Ton der Datei mindestens sein
MIN_STEPS = 6           # so viele einzelne Verluste müssen sich zeigen (ein einzelner ist ein Schnitt oder ein fehlendes Ende)
MAX_LOST = 300.0        # s: darüber ist die Datei kaputt, nicht lückenhaft
DRIFT = 0.010           # s: so weit darf der Versatz innerhalb eines Stücks langsam wandern
STEP = 0.015            # s: ab hier gilt ein Sprung als Verlust
CLEAR = 10.0            # ab dieser Güte bestätigt ein Fenster den Versatz


def picture_offset(vE, vG, E_dur):
    """Versatz des Bildes, wenn beide Fassungen durchgehend gleich geschnitten sind, sonst None."""
    grid = np.arange(-120.0, 120.01, 0.2)
    hits, n = [], 0
    for t in np.linspace(0.03, 0.97, 60) * E_dur:
        tt = t + np.arange(0, 10, 0.4)
        a = vE.idx(tt)
        if (a < 0).any():
            continue
        n += 1
        A = vE.vec[a]
        b = vG.idx((tt[None] + grid[:, None]).ravel()).reshape(len(grid), -1)
        s = np.where(b >= 0, (A[None] * vG.vec[np.maximum(b, 0)]).sum(-1), 0).mean(1)
        if s.max() > 0.6:
            hits.append(grid[int(s.argmax())])
    if len(hits) < max(8, 0.4 * n):
        return None
    m = float(np.median(hits))
    return m if np.mean(np.abs(np.array(hits) - m) <= 0.45) >= 0.8 else None


@functools.lru_cache(32)
def _window(n):
    return np.hanning(n)


@functools.lru_cache(16)
def _outside(N):
    """Was außerhalb von 80 bis 3500 Hz liegt: (bis hierher, ab hier)"""
    f = np.fft.rfftfreq(N, 1 / SR)
    return int(np.searchsorted(f, 80)), int(np.searchsorted(f, 3500, side="right"))


class _Sound:
    def __init__(self, E, G):
        self.E, self.G = E, G

    def curve(self, t, win, lo, hi, power=0.8):
        """Güte je Versatz lo..hi (Raster 1/SR) für das Fenster t..t+win. Rückgabe: (Kurve, kleinster Versatz)."""
        n, m = int(win * SR), SR // 4
        i, l0 = int(round(t * SR)), int(round(lo * SR))
        k = int(round(hi * SR)) - l0
        e = _cut(self.E, i, n) * _window(n)
        g = _cut(self.G, i + l0 - m, k + 2 * m + n)
        if e.std() < 1e-5 or g.std() < 1e-5:
            return np.zeros(k, np.float32), l0 / SR
        N = 1 << int(np.ceil(np.log2(len(g) + n)))
        X = np.fft.rfft(g, N) * np.conj(np.fft.rfft(e.astype(np.float32), N))
        u, v = _outside(N)
        X[:u] = X[v:] = 0
        Y = X[u:v]
        Y /= np.abs(Y) ** power + 1e-9
        c = np.abs(np.fft.irfft(X, N)[:k + 2 * m])
        return (c[m:m + k] / (c.std() + 1e-12)).astype(np.float32), l0 / SR


def _stop():
    if ff.stopped():
        raise ff.Cancelled()


def _cut(x, i, n):
    """x[i:i+n], außerhalb mit Stille."""
    out = np.zeros(n, np.float32)
    a, b = max(i, 0), min(i + n, len(x))
    if b > a:
        out[a - i:b - i] = x[a:b]
    return out


def _path(score, lows, jump, up):
    """Bester Verlauf durch die Fenster: bleibt (±1 Raster), fällt beliebig weit (Hürde jump), steigt höchstens um up Raster.

    score(i): Güte je Versatz des Fensters i, lows[i]: Nummer des kleinsten Versatzes darin. Rückgabe: Versatznummer je Fenster."""
    back, cur, lo = [], None, 0
    for i, l1 in enumerate(lows):
        e = score(i)
        n = len(e)
        if cur is None:
            cur, lo = e.astype(np.float64), l1
            back.append(None)
            continue
        idx = np.arange(l1, l1 + n)
        full = np.full(n + 2, -1e9)              # bisherige Werte auf dem neuen Ausschnitt, je ein Raster Rand
        a, b = max(l1 - 1, lo), min(l1 + n + 1, lo + len(cur))
        if b > a:
            full[a - l1 + 1:b - l1 + 1] = cur[a - lo:b - lo]
        stay = np.stack([full[1:-1], full[2:] - 0.3, full[:-2] - 0.3])
        k = stay.argmax(0)
        val, src = stay[k, np.arange(n)], idx + np.array([0, 1, -1])[k]
        r = cur[::-1]                            # Verlust: vorher war der Versatz größer
        m = np.maximum.accumulate(r)
        at = np.maximum.accumulate(np.where(r == m, np.arange(len(r)), 0))
        q = np.clip(idx - lo, 0, len(cur))
        ok = q < len(cur)
        j = len(cur) - 1 - np.minimum(q, len(cur) - 1)
        v = np.where(ok, m[j] - jump, -1e9)
        val, src = np.where(v > val, v, val), np.where(v > val, lo + len(cur) - 1 - at[j], src)
        if up:                                   # kleiner Sprung zurück (Datei hat ein paar Millisekunden zu viel)
            p = np.concatenate([np.full(up, -1e9), cur, np.full(max(0, l1 + n - lo - len(cur)) + 1, -1e9)])
            w = np.lib.stride_tricks.sliding_window_view(p, up)
            q = np.clip(idx - lo, 0, len(w) - 1)
            z = w[q]
            h = z.argmax(1)
            v = np.where((idx >= lo) & (idx - lo < len(w)), z[np.arange(n), h] - 1.5 * jump, -1e9)
            val, src = np.where(v > val, v, val), np.where(v > val, idx - up + h, src)
        back.append((l1, src.astype(np.int32)))
        cur, lo = val + e, l1
    out = np.zeros(len(lows), int)
    out[-1] = lo + int(cur.argmax())
    for i in range(len(lows) - 1, 0, -1):
        l1, src = back[i]
        out[i - 1] = src[out[i] - l1]
    return out


def trace(E, G, d0, lost, progress=None):
    """Verlauf des Ton-Versatzes. d0: Versatz des Bildes, lost: so viel Ton fehlt der Datei ungefähr insgesamt (s).

    Rückgabe: Stücke [dict(a, b, d, sure)] lückenlos über die Referenz, oder None, wenn es keine solche Aufnahme ist."""
    say = progress or (lambda f: None)
    snd = _Sound(E, G)
    dur = len(E) / SR
    # 1. grob: lange Fenster, der ganze mögliche Bereich
    q = 32                                                 # 4 ms
    lo, hi = d0 - lost - 1.5, d0 + 1.0
    n = int((hi - lo) * SR) // q
    ts = np.arange(0, max(2, int(dur) - 8), 2)

    def one(t):
        c, _ = snd.curve(t, 8.0, lo, lo + (n + 1) * q / SR)
        return np.minimum(c[:n * q].reshape(n, q).max(1), 40).astype(np.float16)
    with ThreadPoolExecutor(8) as ex:
        C = []
        for i, c in enumerate(ex.map(one, ts)):
            C.append(c)
            if i % 100 == 0:
                _stop()
                say(0.6 * i / len(ts))
    p = _path(lambda i: np.maximum(C[i].astype(np.float32) - 6, 0), np.zeros(len(ts), int), 4.0, 0)
    del C
    rough = lo + (p + 0.5) * q / SR
    if rough[0] - rough[-1] < 0.6 * MIN_LOST:
        return None
    # 2. fein: kurze Fenster nahe am groben Verlauf. Sie sehen auch Stufen von wenigen Sekunden
    win, hop = 3.0, 0.5
    tf = np.arange(0, dur - win, hop)
    at = lambda t: rough[np.clip(np.round((t - 2.5) / 2).astype(int), 0, len(rough) - 1)]
    los, his = at(tf + 25) - 0.12, at(tf - 25) + 0.12
    lows = np.floor(los * 1000).astype(int)
    k = SR // 1000

    def fine(i):
        m = int(np.ceil(his[i] * 1000)) - lows[i]
        c, _ = snd.curve(tf[i], win, lows[i] / 1000, lows[i] / 1000 + m / 1000)
        return c[:m * k].reshape(m, k).max(1)
    with ThreadPoolExecutor(8) as ex:
        F = []
        for i, c in enumerate(ex.map(fine, range(len(tf)))):
            F.append(c)
            if i % 400 == 0:
                _stop()
                say(0.6 + 0.3 * i / len(tf))
    p = _path(lambda i: np.clip(F[i] - 6.5, 0, 18), lows, 10.0, 50)
    good = np.array([F[i][p[i] - lows[i]] for i in range(len(tf))])
    # 3. Stücke mit gleichem Versatz
    parts = [[0, 0]]
    for i in range(1, len(p)):
        if abs(p[i] - p[i - 1]) > 3 or abs(p[i] - p[parts[-1][0]]) >= DRIFT * 1000:
            parts.append([i, i])
        parts[-1][1] = i
    out = []
    for a, b in parts:
        idx = range(a, b + 1)
        sure = [i for i in idx if good[i] >= CLEAR]
        d = _exact(snd, tf, sure or list(idx), float(np.median(p[a:b + 1])) / 1000 + 0.0005, win)
        out.append(dict(a=tf[a] + win / 2, b=tf[b] + win / 2, d=d, sure=len(sure),
                        first=tf[sure[0]] if sure else tf[a], last=tf[sure[-1]] if sure else tf[b]))
    merged = [out[0]]
    for x in out[1:]:
        y = merged[-1]
        if abs(y["d"] - x["d"]) < 0.004:
            if x["sure"] > y["sure"]:
                y["d"] = x["d"]
            y.update(b=x["b"], last=x["last"], sure=y["sure"] + x["sure"])
        else:
            merged.append(x)
    out = merged
    # 4. Stellen der Verluste
    level = _loudness(G)
    with ThreadPoolExecutor(8) as ex:
        cuts = list(ex.map(lambda k: _where(snd, level, out[k], out[k + 1], win), range(len(out) - 1)))
    say(1.0)
    t = 0.0
    for k, x in enumerate(out):
        x["a"] = t
        x["b"] = t = max(cuts[k], t + 0.1) if k < len(cuts) else dur
    if out[-1]["b"] <= out[-1]["a"]:
        return None
    falls = [x["d"] - y["d"] for x, y in zip(out, out[1:])]
    total, steps = out[0]["d"] - out[-1]["d"], sum(f >= STEP for f in falls)
    share = float(np.mean(good >= CLEAR))
    ff.dbg(f"[Tonverlust] {len(out)} Stücke, {steps} Verluste, zusammen {total:.2f} s (Datei: {lost:.2f} s), "
           f"{share * 100:.0f} % der Fenster eindeutig")
    if steps < MIN_STEPS or total < MIN_LOST or abs(total - lost) > max(1.5, 0.25 * lost) or share < 0.2:
        return None
    # längste Strecken ohne eindeutige Messung (für einen Hinweis)
    clear = np.concatenate([[0.0], tf[good >= CLEAR] + win / 2, [dur]])
    gaps = [(float(a), float(b)) for a, b in zip(clear, clear[1:]) if b - a > 45]
    return dict(parts=out, total=total, steps=steps, gaps=gaps)


def _exact(snd, tf, idx, d, win):
    """Versatz eines Stücks genau bestimmen: Kurven seiner besten Fenster zusammengezählt."""
    idx = idx[::max(1, len(idx) // 24)]
    s, lo = 0, 0
    for i in idx:
        c, lo = snd.curve(tf[i], win, d - 0.006, d + 0.006)
        s = s + np.minimum(c, 40)
    k = int(np.argmax(s))
    x = 0.0
    if 0 < k < len(s) - 1:
        den = s[k - 1] - 2 * s[k] + s[k + 1]
        x = 0.5 * (s[k - 1] - s[k + 1]) / den if den else 0.0
    return float(lo + (k + np.clip(x, -0.5, 0.5)) / SR)


def _loudness(x):
    """Pegel je 10 ms."""
    n = len(x) // (SR // 100)
    return np.sqrt((x[:n * (SR // 100)].reshape(n, -1) ** 2).mean(1))


def _where(snd, level, x, y, win):
    """Zeitpunkt, an dem der Versatz von x zu y wechselt: wo kurze Fenster umschlagen, bei Gleichstand an der leisesten Stelle."""
    t0 = max(x["first"] + 0.3, min(x["last"], y["first"]))
    t1 = max(t0 + 0.5, y["first"] + win)
    ts = np.arange(t0, t1, 0.1 if t1 - t0 < 60 else 0.25)
    v = np.array([[min(float(snd.curve(t - 0.5, 1.0, d - 0.0015, d + 0.0015)[0].max()), 8.0) for d in (x["d"], y["d"])] for t in ts])
    v = np.maximum(v - 3, 0)
    c = np.concatenate([[0.0], np.cumsum(v[:, 0] - v[:, 1])])
    te = np.append(ts, t1)
    ok = np.flatnonzero(c >= c.max() - 3)
    j = np.clip(((te[ok] + x["d"]) * 100).astype(int), 0, len(level) - 1)
    return float(te[ok[int(np.argmin(level[j]))]])


def plan_from(found, plan):
    """Bereiche für die weitere Verarbeitung (Aufbau wie in pipeline._analyze) und die Liste der Verluste."""
    out, errs = [], []
    tpl = plan[0]
    for i, x in enumerate(found["parts"]):
        a, d = max(x["a"], -x["d"]), x["d"]
        if x["b"] - a < 0.05:
            continue
        q = dict(tpl, start=a, end=x["b"], d=d, d_fine=d, anchors=[], n_anchor=max(1, x["sure"]), by_sound=True, by_picture=None,
                 reorder=False, pid=len(out), bid_out=None, kind_in=None, pure_in=False, cut_in=None, cut_out=None, err=None, extra=None)
        if out:
            f = out[-1]["d_fine"] - d
            if abs(f) >= STEP:
                e = dict(type="loss" if f > 0 else "gain", at=a, end=a + max(0.0, f), ms=abs(f) * 1000, sure=x["sure"] > 0, edit=True,
                         action="mit Referenz-Ton oder Raumton gefüllt" if f > 0 else "entfernt")
                errs.append(e)
                q.update(kind_in=e["type"], err=e, pure_in=True)
            else:
                q.update(kind_in="soft", pure_in=True)
        out.append(q)
    out[0]["bid_out"] = 0
    out[-1]["bid_out"] = len(out) - 1
    return out, errs


def dropouts(E, G, segs, sr=8000, least=0.04, most=2.0):
    """Kurze Aussetzer der anzupassenden Spur: Der Ton bricht schlagartig ab und kommt ebenso zurück, während im Original etwas zu hören ist.
    Rückgabe: [(von, bis)] in der Zeit dieser Spur. Stille mit weichem Übergang gehört zur Mischung und zählt nicht."""
    h = sr // 200                                               # 5 ms
    lev = lambda x: 20 * np.log10(np.sqrt((x[:len(x) // h * h].reshape(-1, h).astype(np.float64) ** 2).mean(1)) + 1e-9)
    g, e = lev(G), lev(E)
    e_run = np.flatnonzero(np.diff(np.concatenate([[0], (g < -75).astype(np.int8), [0]])))
    out = []
    for i, j in zip(e_run[::2], e_run[1::2]):
        a, b = i * h / sr, j * h / sr
        if not least <= b - a <= most or i < 40 or j + 40 > len(g):
            continue
        # unmittelbar davor und danach (25 ms) laut: ein Abriss, kein Ausklingen
        if min(g[i - 5:i].max(), g[j:j + 5].max()) < -45:
            continue
        s = next((s for s in segs if s["src"] == "de" and s["a"] + s["d"] <= a and b <= s["b"] + s["d"]), None)
        if s is None:
            continue
        k0, k1 = int((a - s["d"]) * sr / h), int((b - s["d"]) * sr / h) + 1
        if k0 >= 0 and k1 <= len(e) and np.median(e[k0:k1]) > -50:
            out.append((float(a), float(b)))
    return out


def room_tone(segs, found):
    """Fehlende Stücke, in denen die Referenz spricht, mit ruhigem Ton der eigenen Aufnahme füllen: ein fremdes halbes Wort stört mehr
    als eine kurze Pause. voice: Sprechwahrscheinlichkeit der Referenz (control.voice), level: Pegel der anzupassenden Spur."""
    voice, level = found.get("voice"), found["level"]
    if voice is None:
        return 0
    n = 0
    for i, s in enumerate(segs):
        if s["src"] != "en" or not s.get("err") or i == 0 or segs[i - 1]["src"] != "de" or s["b"] - s["a"] > 5:
            continue
        a, b = int(s["a"] / found["hop"]), int(np.ceil(s["b"] / found["hop"]))
        if (voice[a:b] > 0.5).sum() * found["hop"] < 0.08:
            continue
        j = int((s["a"] + segs[i - 1]["d"]) * 100)
        k = int((s["b"] - s["a"]) * 100) + 8
        c = np.arange(max(0, j - 2500), min(len(level) - k, j + 2500), 5)
        if not len(c):
            continue
        t = c[int(np.argmin([np.partition(level[x:x + k], int(k * 0.9))[int(k * 0.9)] for x in c]))]
        s.update(src="de", d=(t + 4) / 100 - s["a"], gain=0.0, room=True, reorder=False)
        s["err"]["action"] = "mit ruhigem Ton derselben Aufnahme gefüllt (im Original wird hier gesprochen)"
        s.pop("glitch", None)
        n += 1
    return n


BRIDGE, BRIDGE_ALWAYS = 1.0, 0.6       # s: so kurze Einsätze sind nur ein Zucken; bis zur zweiten Länge auch mit Sprache, das ist ein halbes Wort
BRIDGE_CALM = 8.0                       # dB: so viel lauter als der ruhige Ton darf es ringsum höchstens sein, sonst klänge er wie ein Loch
BRIDGE_NEAR = 30.0                      # s: so weit im Umkreis wird ruhiger Ton gesucht


def bridge(segs, res):
    """Sehr kurze Einsätze der Referenz zwischen zwei Stücken der eigenen Aufnahme durch deren ruhigen Ton ersetzen: Ein Wechsel für eine halbe
    Sekunde fällt mehr auf als eine Pause. Der Originalton bleibt, wo ein Geräusch, Musik oder ein ganzes Wort zu hören ist. -> Anzahl"""
    from . import control as CT
    eE, eG, v = res.get("envE"), res.get("envG"), res.get("voices")
    if eE is None or eG is None or not v or v[0] is None or v[1] is None:
        return 0
    hz, n, talk = 10, 0, np.convolve(np.asarray(v[1]) > 0.5, np.ones(11), "same") > 0
    for i in range(1, len(segs) - 1):
        p, s, q = segs[i - 1:i + 2]
        long = s["b"] - s["a"]
        if s["src"] != "en" or long > BRIDGE or any(x["src"] != "de" or x.get("room") for x in (p, q)) or any(s.get(k) for k in ("check", "edited_src", "glitch", "err", "alt")):
            continue
        if long > BRIDGE_ALWAYS and (np.asarray(v[0])[int(s["a"] * CT.HZ):int(np.ceil(s["b"] * CT.HZ))] > 0.5).sum() / CT.HZ >= 0.08:
            continue
        a, b = int(s["a"] * hz), int(np.ceil(s["b"] * hz)) + 1
        around = np.concatenate([eE[max(0, a - 3 * hz):a], eE[b:b + 3 * hz]])
        if len(around) and eE[a:b].max(initial=-99.0) > np.percentile(around, 75) + BRIDGE_CALM:         # ein Geräusch, das nur hier kommt
            continue
        k, j = b - a + 2, int((s["a"] + p["d"]) * hz)
        spots = [x for x in range(max(0, j - int(BRIDGE_NEAR * hz)), min(len(eG) - k, j + int(BRIDGE_NEAR * hz)))
                 if not talk[int(x / hz * CT.HZ):int((x + k) / hz * CT.HZ) + 1].any() and eG[x:x + k].min() > -75]
        ends = np.concatenate([eG[max(0, j - 3):j], eG[max(0, int((s["b"] + q["d"]) * hz)):][:3]])
        if not spots or not len(ends):
            continue
        t = min(spots, key=lambda x: (float(eG[x:x + k].max() - eG[x:x + k].min() > 6), float(eG[x:x + k].max())))
        if ends.min() > eG[t:t + k].max() + BRIDGE_CALM:
            continue
        s.update(src="de", d=(t + 1) / hz - s["a"], gain=0.0, room=True, reorder=False)
        n += 1
    return n


# ---------------------------------------------------------------------------
# AVI: Die Datei kennt ihre Verluste selbst
# ---------------------------------------------------------------------------
# Aufnahmeprogramme schreiben für jedes verlorene Ton-Paket einen leeren Block. Player und ffmpeg überspringen ihn und schieben den
# Ton zusammen. Mit den leeren Blöcken an ihrem Platz passt der Ton wieder genau zum Bild derselben Datei.
AVI_PIECE = 1 << 20       # Bytes


def avi_holes(path, info, stream):
    """Leere Ton-Blöcke einer AVI-Datei. Rückgabe: dict(step=Dauer eines Blocks in s, runs=[(Nummer, Anzahl)], n=Blöcke gesamt) oder None."""
    if "avi" not in info.get("format_name", "") or not info["video"]:
        return None
    name = b"%02dwb" % stream["index"]
    sizes, frames = [], 0
    le, lists, kinds, pics = struct.Struct("<I").unpack_from, (b"RIFF", b"LIST"), (b"AVI ", b"AVIX", b"movi", b"rec "), (b"dc", b"db")
    try:
        with open(path, "rb", buffering=0) as f:
            size = f.seek(0, 2)
            todo, pos, base, b = [size], 0, 0, b""
            while todo:
                if pos + 8 > todo[-1]:
                    pos = todo.pop()
                    continue
                at = pos - base
                if at < 0 or at + 12 > len(b):                  # die Köpfe liegen dicht beieinander: ein großes Stück lesen und darin springen
                    _stop()
                    f.seek(pos)
                    base, at, b = pos, 0, f.read(AVI_PIECE)
                    if len(b) < 8:
                        break
                h = b[at:at + 4]
                n = le(b, at + 4)[0]
                if h in lists:
                    if b[at + 8:at + 12] in kinds:
                        todo.append(min(pos + 8 + n + (n & 1), size))
                        pos += 12
                        continue
                elif h == name:
                    sizes.append(n)
                elif h[2:] in pics and h[:2].isdigit():
                    frames += 1
                pos = min(pos + 8 + n + (n & 1), size)
    except (OSError, struct.error) as e:
        ff.dbg(f"[Tonverlust] AVI nicht lesbar: {e}")
        return None
    sizes = np.array(sizes)
    empty = sizes == 0
    if not empty.any() or empty.all():
        return None
    full = sizes[~empty]
    # Dauer eines Blocks: nur eindeutig, wenn (fast) alle gleich groß sind
    if np.mean(np.abs(full - np.median(full)) <= 0.02 * np.median(full)) < 0.99:
        return None
    try:
        r = subprocess.run([ff.FFPROBE, "-v", "error", "-select_streams", str(stream["index"]), "-read_intervals", "%+20", "-show_entries",
                            "packet=duration_time", "-of", "csv=p=0", path], capture_output=True, text=True, check=False, **ff._POPEN_KW)
        step = float(np.median([float(x.strip(",")) for x in r.stdout.split() if x.strip(",")]))
    except ValueError:
        return None
    # Manche Programme schreiben leere Blöcke nur als Platzhalter. Verluste sind es, wenn der Ton erst mit ihnen so lang ist wie das Bild
    video = frames / float(Fraction(info["video"][0]["fps"]))
    if abs(len(sizes) * step - video) > 1.0 or abs(len(sizes) * step - video) >= abs(len(full) * step - video):
        return None
    i = np.flatnonzero(empty)
    runs = [(int(q[0]), len(q)) for q in np.split(i, np.flatnonzero(np.diff(i) > 1) + 1)]
    ff.dbg(f"[Tonverlust] {os.path.basename(path)}: {len(i)} leere Ton-Blöcke zu {step * 1000:.0f} ms an {len(runs)} Stellen")
    return dict(step=step, runs=runs, n=len(sizes))


def patch(path, stream, holes, out, progress=None):
    """Tonspur mit Stille an den Stellen der leeren Blöcke schreiben (FLAC, 24 Bit): so lang und so gelegen wie das Bild der Datei."""
    sr, ch = stream["sample_rate"], stream["channels"]
    rd = ff.popen([ff.FFMPEG, "-v", "error", "-nostdin", *ff.inp(path), "-map", f"0:a:{stream['rel']}", "-vn", "-sn", "-dn",
                           "-f", "s32le", "pipe:1"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, **ff._POPEN_KW)
    wr = ff.popen([ff.FFMPEG, "-v", "error", "-nostdin", "-y", "-f", "s32le", "-ar", str(sr), "-ac", str(ch), "-i", "pipe:0",
                           "-c:a", "flac", "-sample_fmt", "s32", "-compression_level", "0", out], stdin=subprocess.PIPE, stderr=subprocess.DEVNULL, **ff._POPEN_KW)
    size = 4 * ch

    def copy(n):
        """n Werte weiterreichen (None: bis zum Ende)"""
        while n is None or n > 0:
            _stop()
            b = rd.stdout.read((1 << 18 if n is None else min(n, 1 << 18)) * size)
            if not b:
                return
            wr.stdin.write(b)
            if n is not None:
                n -= len(b) // size
    try:
        done = gone = 0
        for k, (first, n) in enumerate(holes["runs"]):
            at = int(round((first * holes["step"]) * sr)) - gone            # Ort im zusammengeschobenen Ton
            copy(at - done)
            done, m = at, int(round(n * holes["step"] * sr))
            wr.stdin.write(bytes(m * size))
            gone += m
            if progress:
                progress(first / holes["n"])
        copy(None)
        wr.stdin.close()
        ok = wr.wait() == 0 and rd.wait() == 0
    except OSError:
        ok = False
    finally:
        for p in (rd, wr):
            if p.poll() is None:
                ff.kill(p)
                p.wait()
        rd.stdout.close()
    if not ok:
        raise RuntimeError("Die Tonspur mit den fehlenden Stücken ließ sich nicht schreiben (Speicherplatz?).")


def spans(holes, ratio=1.0, join=0.1):
    """Lücken als [(von, bis)] in Sekunden der (tempokorrigierten) Spur; mit weniger als join dazwischen gelten sie als eine."""
    out = []
    for first, n in holes["runs"]:
        a, b = first * holes["step"] * ratio, (first + n) * holes["step"] * ratio
        if out and a - out[-1][1] < join:
            out[-1][1] = b
        else:
            out.append([a, b])
    return [tuple(x) for x in out]


EASE_STEP, EASE_LEAD = (0.004, 0.022), (0.03, 0.055)          # s: so viel Ton wiederholt eine Dehnstelle (ein, zwei Schwingungen der Stimme), so weit liegen sie auseinander


def _joins(G, p, need, way):
    """Stellen, an denen sich der Ton unhörbar dehnen lässt: von p aus rückwärts (way -1) oder vorwärts (+1), bis need Sekunden gewonnen sind.
    [(Zeit in G, wiederholte Dauer)] oder None am Rand der Datei. Genommen wird jeweils die Stelle, an der sich der Ton am ähnlichsten ist"""
    lo, hi, w = int(EASE_STEP[0] * SR), int(EASE_STEP[1] * SR), int(0.012 * SR)
    out, pos, need_n, done = [], int(p * SR), int(need * SR), 0
    while need_n - done >= lo:
        best = None
        for x in range(int(EASE_LEAD[0] * SR), int(EASE_LEAD[1] * SR), 8):
            c = pos + way * x
            if c - hi < 0 or c + w > len(G):
                continue
            nxt, back = G[c:c + w], np.lib.stride_tricks.sliding_window_view(G[c - min(hi, need_n - done):c - lo + w], w)       # so ginge es weiter, das käme stattdessen
            if not len(back):
                continue
            e = float((nxt * nxt).sum())
            q = (back @ nxt + 1e-6) / (np.sqrt((back * back).sum(1) * e) + 1e-6)
            k = int(q.argmax())
            r = float(q[k]) - 0.6 * min(1.0, np.sqrt(e / w) / 0.05)                          # leise Stellen vertragen mehr
            if best is None or r > best[0]:
                best = (r, c, min(hi, need_n - done) - k)
        if best is None:
            return None
        out.append((best[1] / SR, best[2] / SR))
        done, pos = done + best[2], best[1]
    return out


def conceal(G, a, b, d, lo, hi):
    """Kurzen Aussetzer a..b (Zeit der Referenz) schließen, ohne etwas hörbar zu wiederholen: Der Ton davor und danach wird unmerklich gedehnt. Den Ton
    daneben einfach noch einmal zu nehmen klingt mitten im Wort wie ein Echo. Rückgabe: [(ab, Versatz)] von der ersten Dehnstelle bis zum gewohnten
    Versatz, oder None. lo, hi: so weit reicht das Stück."""
    g = b - a
    left, right = _joins(G, a + d - 0.004, g / 2, -1), _joins(G, b + d + 0.004, g / 2, 1)
    if left is None or right is None:
        return None
    out, off = [], d
    for x, t in reversed(left):                          # vor der Lücke: der Ton läuft nach und nach später
        off -= t
        out.append((x - off - t, off))
    end = a + d - off                                    # bis hierhin reicht der Ton davor
    off = d + sum(t for _, t in right)
    out.append((max(end, b + d - off), off))
    for x, t in right:
        out.append((x - off, off - t))
        off -= t
    ok = all(v > u for (u, _), (v, _) in zip(out, out[1:])) and out[0][0] > lo + 0.03 and out[-1][0] < hi - 0.03
    return out if ok else None


def fill_holes(segs, found, bridge, G=None):
    """Bekannte Lücken der anzupassenden Spur in der Schnittliste füllen. Bis bridge Sekunden mit dem deutschen Ton ringsum (G, 8 kHz, siehe conceal),
    größere mit der Referenz. Rückgabe: (Schnittliste, Liste der Verluste)."""
    out, errs = [], []
    for s in segs:
        if s["src"] != "de" or s.get("alt"):
            out.append(s)
            continue
        d, rest = s["d"], s
        here = [(u - d, w - d) for u, w in found["spans"] if w - d > s["a"] and u - d < s["b"]]
        for a0, b0 in found["spans"]:
            a, b = max(a0 - d, rest["a"]), min(b0 - d, rest["b"])
            if b - a < 0.002:
                continue
            g = b - a
            e = dict(type="loss", at=a, end=b, ms=g * 1000, sure=True, edit=True, hole=True)
            errs.append(e)
            near = [x for x in here if x[1] <= a - 1e-6], [x for x in here if x[0] >= b + 1e-6]
            soft = conceal(G, a, b, d, max([rest["a"]] + [x[1] for x in near[0]]), min([s["b"]] + [x[0] for x in near[1]])) if G is not None and g <= bridge else None
            if soft:
                kw = {k: v for k, v in rest.items() if k not in ("moved_in", "moved_out", "xf", "key")}
                out.append(dict(rest, b=soft[0][0]))
                out += [dict(kw, a=u, b=w, d=x, xf=0.005, soft_in=True, keep_short=True, eased=True) for (u, x), (w, _) in zip(soft, soft[1:])]
                e["action"] = "überbrückt (der Ton ringsum unmerklich gedehnt)"
                rest = dict(kw, a=soft[-1][0], xf=0.005, soft_in=True, eased=True)
                continue
            if a > rest["a"] + 1e-6:
                out.append(dict(rest, b=a))
            kw = {k: v for k, v in rest.items() if k not in ("moved_in", "moved_out", "xf", "key")}
            if g <= bridge and a - g > s["a"] and b + g < s["b"]:
                m = (a + b) / 2
                out += [dict(kw, a=a, b=m, d=d + g, xf=0.004, soft_in=True, keep_short=True), dict(kw, a=m, b=b, d=d - g, xf=0.02, soft_in=True, keep_short=True)]
                e["action"] = "überbrückt (deutsche Spur kurz weitergeführt, kein Referenz-Ton)"
            else:
                out.append(dict(src="en", a=a, b=b, key=None, keep_short=True, glitch=True, err=e, xf=0.01))
                e["action"] = "mit Referenz-Ton gefüllt"
            rest = dict(kw, a=b, xf=0.01, soft_in=True)
        if rest["b"] - rest["a"] > 1e-6:
            out.append(rest)
    return out, errs
