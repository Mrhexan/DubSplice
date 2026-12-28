"""Ankerpunkte: einen Satz oder eine Szene von Hand der richtigen Stelle der anzupassenden Fassung zuordnen.

Für stark umgeschnittene Szenen, an denen die Automatik scheitert. DubSplice hilft dabei: Es findet den Satz um die gewählte
Stelle und schlägt vor, wo er in der anderen Fassung liegen könnte – nach dem Bild und nach dem Sprechrhythmus. Beides ist
nötig: Auf manchen Bändern liegen einzelne Sätze anders als das Bild. Eine kurze Vorschau zeigt das Bild der Referenz mit dem
vorgeschlagenen Ton. Gelesen wird nur ein kurzes Stück, deshalb geht das auch mit einem geladenen Projekt."""
import os
import subprocess
import tempfile
import wave

import numpy as np

from . import control as CT, ff, meaning as MN, track as TK, video as V

REACH = 15.0            # s: so weit um den jetzigen Versatz wird gesucht
FAR = 120.0             # s: „Weiter weg suchen“
LONGEST = 60.0          # s: längste Stelle, die sich auf einmal zuordnen lässt
MATCH = 0.80            # ab dieser Bildähnlichkeit ist es wahrscheinlich dieselbe Einstellung


class Source:
    """Bild einer Datei auf der Zeitachse ihrer (tempo-korrigierten) Tonspur."""

    def __init__(self, path, audio_off, ratio=1.0):
        self.path, self.off, self.ratio = path, float(audio_off), float(ratio)
        info = ff.probe(path)
        self.v = info["video"][0]
        self.crop = V.detect_crop(path, self.v["rel"], self.v.get("duration") or info["duration"])

    def file_time(self, t):
        return t / self.ratio + self.off

    def window(self, a, b):
        """Fingerabdrücke von a bis b als VideoTrack, None ohne Bilder."""
        fa, fb = max(0.0, self.file_time(a)), self.file_time(b)
        if fb - fa < 0.5:
            return None
        flt = [f"fps={V.VFPS}"]
        if self.crop and self.crop[0] > 16 and self.crop[1] > 16:
            flt.append("crop=%d:%d:%d:%d" % self.crop)
        flt += [f"scale={V.W}:{V.H}:flags=area", "format=gray"]
        p = subprocess.run([ff.FFMPEG, "-v", "error", "-nostdin", "-ss", f"{fa:.3f}", "-t", f"{fb - fa:.3f}", "-i", self.path, "-map",
                            f"0:V:{self.v['rel']}", "-vf", ",".join(flt), "-f", "rawvideo", "pipe:1"], capture_output=True, check=False, **ff._POPEN_KW)
        n = len(p.stdout) // (V.W * V.H)
        if n < 5:
            return None
        fr = np.frombuffer(p.stdout[:n * V.W * V.H], np.uint8).reshape(n, V.H, V.W)
        return V.VideoTrack(dict(times=fa + np.arange(n) / V.VFPS, frames=fr), self.off, self.ratio)


def candidates(vE, vG, a, b, lo, hi, n=4):
    """Versätze, bei denen das Bild von a..b am besten passt: [(Versatz, Bildähnlichkeit, Punkte)], beste zuerst."""
    step = 1.0 / V.VFPS
    t = np.arange(a + step, b - step, step)
    off = np.arange(lo, hi + step / 2, step)
    if len(t) < 4 or not len(off):
        return []
    tg = np.arange(len(t) + len(off) - 1) * step + t[0] + lo
    iE, iG = vE.idx(t), vG.idx(tg)
    XE, XG = vE.vec[np.maximum(iE, 0)] * (iE >= 0)[:, None], vG.vec[np.maximum(iG, 0)] * (iG >= 0)[:, None]
    ME, MG = V._motion(vE, t), V._motion(vG, tg)
    look, dot = XE @ XG.T, ME @ MG.T
    nE, nG = (ME ** 2).sum(1), (MG ** 2).sum(1)
    base = float(nE.mean()) + 2e-3
    rows = np.arange(len(t))
    out = []
    for m in range(len(off)):
        L = look[rows, rows + m]
        move = float((dot[rows, rows + m] / (0.5 * (nE + nG[rows + m]) + base)).mean())
        out.append((float(np.median(L)), float(np.clip((L - 0.70) / 0.25, -1, 1).mean()) + 1.5 * move))
    look_, pts = np.array(out).T
    best = []
    order = np.argsort(-pts)
    for m in order:
        if all(abs(off[m] - x[0]) > 0.6 for x in best):
            best.append((float(off[m]), float(look_[m]), float(pts[m])))
            if len(best) >= n:
                break
    return best


def refine(sound, a, b, d):
    """Versatz am Ton fein legen: (Versatz, sicher?). Ohne eindeutigen Ton bleibt der Wert vom Bild."""
    if sound is None or b - a < 0.8:
        return d, False
    a2, b2 = (a, b) if b - a >= 6 else ((a + b) / 2 - 3, (a + b) / 2 + 3)      # kurze Einstellung: etwas Umgebung mitnehmen
    m = TK.measure(*sound, [(max(0.0, a2), b2, d)], reach=0.6)[0]
    if m is None:
        return d, False
    ts, z = m
    k, top = z.argmax(1), z.max(1)
    inside = (ts + TK.WIN > a + 0.6) & (ts < b - 0.6)
    k = k[(top >= TK.STRONG) & inside]
    if len(k) < 2:
        return d, False
    c = max(k, key=lambda v: int((np.abs(k - v) <= 4).sum()))
    near = k[np.abs(k - c) <= 4]
    return (d + (float(np.median(near)) - (z.shape[1] - 1) // 2) / 1000, True) if len(near) >= 2 and len(near) >= 0.6 * len(k) else (d, False)


def sentence(pE, t, dur):
    """Der Satz (Sprechpausen unter 0,45 s gehören dazu) bei t oder der nächste innerhalb von 4 s, mit etwas Rand."""
    HZ = CT.HZ
    on = np.flatnonzero(pE > 0.5) / HZ
    on = on[(on > t - 20) & (on < t + 20)]
    if not len(on):
        return max(0.0, t - 1.5), min(dur, t + 1.5)
    k = int(np.argmin(np.abs(on - t)))
    if abs(on[k] - t) > 4:
        return max(0.0, t - 1.5), min(dur, t + 1.5)
    i = j = k
    while i > 0 and on[i] - on[i - 1] < 0.45:
        i -= 1
    while j < len(on) - 1 and on[j + 1] - on[j] < 0.45:
        j += 1
    return max(0.0, float(on[i]) - 0.2), min(dur, float(on[j]) + 1 / HZ + 0.25)


def rhythm(pE, pG, a, b, d, n=4, reach=REACH):
    """Versätze um d, bei denen in der anderen Fassung im selben Rhythmus gesprochen wird: [(Versatz, Güte)]"""
    HZ, side = CT.HZ, 0.6
    i = max(0, int((a - side) * HZ))
    w = pE[i:int((b + side) * HZ)]
    if len(w) < 10 or w.std() < 0.1:
        return []
    e = (w - w.mean()) / (np.linalg.norm(w - w.mean()) + 1e-6)
    out = []
    for k in range(int((d - reach) * HZ), int((d + reach) * HZ) + 1):
        g = pG[max(0, i + k):max(0, i + k + len(w))]
        if i + k >= 0 and len(g) == len(w):
            g = g - g.mean()
            out.append((float(e @ g) / (float(np.linalg.norm(g)) + 1e-6), k / HZ))
    best = []
    for c, o in sorted(out, reverse=True):
        if c < 0.35 or len(best) == n:
            break
        if all(abs(o - x[0]) > 0.5 for x in best):
            best.append((o, c))
    return best


def beside(segs, t, d, reach=90.0, n=3):
    """Versätze der Stücke um t, die nächsten zuerst: Oft gehört ein Satz noch zur Szene davor oder schon zu der danach"""
    out = []
    for s in sorted((s for s in segs if s["src"] == "de" and not (s.get("alt") or s.get("room"))), key=lambda s: max(s["a"] - t, t - s["b"], 0)):
        if max(s["a"] - t, t - s["b"], 0) > reach or len(out) == n:
            break
        if all(abs(s["d"] - x) > 0.25 for x in [d, *out]):
            out.append(s["d"])
    return out


def suggest(en, de, voices, sound, a, b, d, G_dur, langs=None, near=(), reach=REACH, cues=None):
    """Vorschläge für a..b: [dict(d, why, score)]. en, de: Source oder None; d: jetziger Versatz. langs: (Sprache der Referenz, der anderen
    Fassung), dann wird auch verglichen, was gesagt wird. cues: englische Untertitel der Referenz, falls es welche gibt"""
    out = [dict(d=d, why="now", score=None)]

    def add(x, why, score):
        if a + x >= 0 and b + x <= G_dur and all(abs(x - o["d"]) > 0.08 for o in out):
            out.append(dict(d=round(x, 3), why=why, score=round(score, 2)))
    if voices is not None:
        for o, c in rhythm(*voices, a, b, d, 6 if reach > REACH else 4, reach):
            add(o, "speech", c)
    if en is not None and de is not None:
        vE, vG = en.window(a - 1, b + 1), de.window(a + d - reach - 1, b + d + reach + 1)
        if vE is not None and vG is not None:
            for o, look, _ in candidates(vE, vG, a, b, d - reach, d + reach, 4):
                if look >= MATCH:
                    o, _sure = refine(sound, a, b, o)
                    add(o, "picture", look)
    if langs and sound is not None:
        try:
            for o, points, n in MN.find(*sound, TK.SR, a, b, d, *langs, reach=min(reach, 40.0), voices=voices, hz=CT.HZ, cues=cues)[:3 if cues else 2]:
                if n >= 2:
                    same = next((x for x in out if x["why"] != "now" and abs(x["d"] - o) < 0.25), None)
                    if same:                                    # zwei unabhängige Hinweise auf dieselbe Stelle
                        same["also"] = "meaning"
                    else:
                        add(o, "meaning", min(1.0, points / 5))
        except ff.Cancelled:
            raise
        except Exception as e:      # noqa: BLE001 – die anderen Vorschläge gelten auch ohne
            ff.dbg(f"[Bedeutung] {e}")
    for o in near:
        add(o, "near", 0.0)
    return out


def _with(segs, a, b, d):
    """Schnittliste, in der a..b aus der anderen Fassung mit Versatz d kommt (None: wie sie ist)"""
    if d is None:
        return segs
    left = [dict(s, b=min(s["b"], a)) for s in segs if s["a"] < a - 1e-6]
    right = [dict(s, a=max(s["a"], b)) for s in segs if s["b"] > b + 1e-6]
    return [*left, dict(src="de", a=a, b=b, d=d, xf=0.02), *right]


def clip(en, sound, segs, a, b, d, side=1.5, fine=None):
    """Vorschau (MP4): Bild der Referenz um a..b, darin der Ton der anderen Fassung mit Versatz d (None: alles wie jetzt), davor und danach die
    jetzige Schnittliste. fine(Schnittliste, von, bis, Datei) schreibt den Ton in voller Güte, sonst ist er mono mit 8 kHz."""
    E, G = sound
    SR = TK.SR
    t0, t1 = max(0.0, a - side), b + side
    x = np.zeros(int((t1 - t0) * SR), np.float32)

    def put(src, u, v, off):
        i, j = int(round((u - t0) * SR)), int(round((v - t0) * SR))
        i, j = max(0, i), min(len(x), j)
        k = int(round((t0 + off) * SR)) + i
        w = src[max(0, k):max(0, k + j - i)]
        if j > i and len(w):
            s0 = i + max(0, -k)
            x[s0:s0 + len(w)] = w[:max(0, len(x) - s0)]
    for s in segs:
        if s["b"] > t0 and s["a"] < t1 and s["src"] != "sil":
            put(G if s["src"] == "de" else E, max(t0, s["a"]), min(t1, s["b"]), s["d"] if s["src"] == "de" else 0.0)
    if d is not None:
        put(G, a, b, d)
    x = x / max(0.05, float(np.abs(x).max())) * 0.9
    with tempfile.TemporaryDirectory(prefix="dubsplice_") as td:
        wav, out = os.path.join(td, "t.wav"), os.path.join(td, "v.mp4")
        if not (fine and fine(_with(segs, a, b, d), t0, t1, wav)):
            with wave.open(wav, "wb") as f:
                f.setnchannels(1)
                f.setsampwidth(2)
                f.setframerate(SR)
                f.writeframes((x * 32767).astype("<i2").tobytes())
        ff.run([ff.FFMPEG, "-v", "error", "-nostdin", "-y", "-ss", f"{max(0.0, en.file_time(t0)):.3f}", "-t", f"{t1 - t0:.3f}", "-i", en.path, "-i", wav,
                "-map", f"0:V:{en.v['rel']}", "-map", "1:a", "-vf", "yadif=deint=interlaced,scale=640:-2,format=yuv420p", "-c:v", "libx264", "-preset",
                "veryfast", "-crf", "23", "-c:a", "aac", "-ar", "48000", "-b:a", "192k", "-movflags", "+faststart", "-shortest", out])
        with open(out, "rb") as f:
            return f.read()


def sentences(voices, segs, hz=CT.HZ):
    """Jeder Satz des Originals und was die neue Spur dort tut: [dict(a, b, d, gap, state)]. gap: um so viel setzt die neue Stimme zu früh (−) oder zu spät (+)
    ein. state: good | early | late | missing | orig | hand"""
    from . import takes as TA
    pE, pG = voices
    out, onset = [], [a for a, _ in TA.groups(pG, hz)]
    onset = np.array(onset)
    for a, b in TA.groups(pE, hz):
        m = (a + b) / 2
        s = next((s for s in segs if s["a"] <= m < s["b"]), None)
        if s is None:
            continue
        near = s if s["src"] == "de" else min((x for x in segs if x["src"] == "de"), key=lambda x: max(x["a"] - m, m - x["b"], 0), default=None)
        if near is None:
            continue
        d, gap, state = near["d"], None, "orig"
        if s["src"] == "de":
            i, j = int((a + d - 0.3) * hz), int((b + d + 0.3) * hz)
            talk = float((pG[max(0, i):max(0, j)] > 0.5).mean()) if j > 0 else 0.0
            if len(onset):
                k = int(np.abs(onset - (a + d)).argmin())
                gap = float(onset[k] - (a + d))
            state = "missing" if talk < 0.12 else "good" if gap is None or abs(gap) < 0.45 or abs(gap) > 2.5 else "early" if gap < 0 else "late"
            if s.get("anchor"):
                state = "hand"
        out.append(dict(a=round(float(a), 2), b=round(float(b), 2), d=float(d), gap=None if gap is None or state not in ("early", "late") else round(gap, 2), state=state))
    return out


def spoken(sound, a, b, lang, model="small"):
    """Was wird in diesem Stück gesagt? sound: Mono mit TK.SR"""
    from . import speech as SP
    if not SP.whisper_available():
        return ""
    x = sound[max(0, int((a - 0.2) * TK.SR)):max(0, int((b + 0.3) * TK.SR))]
    words = SP.transcribe_words(SP.get_model(model, lambda m: None), SP.resample_to_16k(np.asarray(x, np.float32), TK.SR), lang)
    return "".join(w for _, _, w, _ in words).strip()


def apply(segs, a, b, d):
    """a..b der Schnittliste durch die anzupassende Fassung mit Versatz d ersetzen, mit d = None durch den Ton der Referenz."""
    out = []
    new = dict(src="en", a=a, b=b, key=None) if d is None else dict(src="de", a=a, b=b, d=d)
    for s in segs:
        if s["b"] <= a or s["a"] >= b:
            out.append(dict(s))
            continue
        if a - s["a"] >= 0.05:
            out.append(dict(s, b=a))
        if s["a"] <= a < s["b"]:
            out.append(dict(new, gain=0.0, xf=0.03, manual=True, edited_src=True, anchor=True))
        if s["b"] - b >= 0.05:
            out.append(dict({k: v for k, v in s.items() if k not in ("moved_in", "level_jump")}, a=b, xf=0.03))
    out.sort(key=lambda s: s["a"])
    for x, y in zip(out, out[1:]):              # winzige Reste sind weggefallen: Nachbarn schließen lückenlos an
        if x.get("anchor"):
            y["a"] = x["b"]
        else:
            x["b"] = y["a"]
    return out
