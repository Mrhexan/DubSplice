"""Leiernden Ton glätten: Läuft ein Band ungleichmäßig, wandert der Ton gegenüber dem Original um Bruchteile einer Millisekunde hin und her.

Statt die Tonhöhe zu verfolgen, wird dieser Versatz zwanzigmal je Sekunde an gemeinsamer Musik und gemeinsamen Geräuschen gemessen und dann ausgeglichen. Wo
nur gesprochen wird, gibt es nichts zu messen: Dort bleibt der Ton, wie er ist. Der Film muss schon angepasst sein und den Originalton enthalten."""
import os
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from . import ff, translate as TR

SR = 8000
WIN, HOP = 0.24, 0.05           # s: so lang ist ein Messfenster, so oft wird gemessen
REACH = 0.012                   # s: weiter wandert ein leierndes Band gegenüber seiner Umgebung nicht
STEP = 3                        # Abtastwerte: so weit wandert der Versatz höchstens zwischen zwei Messungen (0,4 ms in 50 ms)
SLOW = 4.0                      # s: was langsamer schwankt, ist kein Leiern (dafür gibt es das Begradigen)
SURE = 0.55                     # so ähnlich müssen sich beide Spuren im Fenster sein
WORTH = 0.00012                 # s: kleinere Schwankungen hört niemand


def _band(x):
    """Nur 150 bis 3000 Hz: darunter brummt es, darüber rauscht es"""
    n = len(x)
    X = np.fft.rfft(x)
    f = np.fft.rfftfreq(n, 1 / SR)
    X[(f < 150) | (f > 3000)] = 0
    return np.fft.irfft(X, n).astype(np.float32)


def _follow(C):
    """Bester zusammenhängender Verlauf durch die Messkurven: Je Schritt wandert er höchstens ein paar Werte, sonst spränge er auf die Nachbarwelle eines Tons"""
    T, n = C.shape
    S, back = C[0].copy(), np.zeros((T, n), np.int8)
    here = np.arange(n)
    for i in range(1, T):
        best, arg = S.copy(), np.zeros(n, np.int8)
        for o in range(1, STEP + 1):
            for sign in (-1, 1):
                r = np.full(n, -np.inf, np.float32)
                if sign > 0:
                    r[o:] = S[:-o]
                else:
                    r[:-o] = S[o:]
                r -= 0.004 * o
                up = r > best
                best[up], arg[up] = r[up], -sign * o
        S, back[i] = best + C[i], arg
    p = np.empty(T, int)
    p[-1] = int(np.argmax(S))
    for i in range(T - 1, 0, -1):
        p[i - 1] = p[i] + back[i, p[i]]
    return np.clip(p, 1, n - 2)


def measure(D, O, say=lambda f: None):
    """Versatz von D gegen O: (Zeiten, Versatz in s, Güte 0 bis 1). Versatz > 0: D kommt zu spät"""
    W, R, H = int(WIN * SR), int(0.06 * SR), int(HOP * SR)
    total = max(0, (min(len(D), len(O)) - W - 2 * R) // H)
    ts = (np.arange(total) * H + R + W / 2) / SR
    off, q = np.zeros(total), np.zeros(total)
    n = 1 << int(np.ceil(np.log2(W + 2 * R + W)))
    win = np.hanning(W).astype(np.float32)
    size = 600                                      # Fenster je Rechenstück, eine halbe Minute

    def one(a):
        k = np.arange(a, min(total, a + size))
        lo, hi = k[0] * H, k[-1] * H + W + 2 * R
        d, o = _band(D[lo:hi]), _band(O[lo:hi])
        at = (k - a)[:, None] * H
        e = o[at + R + np.arange(W)] * win
        g = d[at + np.arange(W + 2 * R)]
        c = np.fft.irfft(np.fft.rfft(g, n, axis=1) * np.conj(np.fft.rfft(e, n, axis=1)), n, axis=1)[:, :2 * R + 1]
        s = np.concatenate([np.zeros((len(k), 1)), np.cumsum(g.astype(np.float64) ** 2, 1)], 1)
        c = c / (np.sqrt((e ** 2).sum(1))[:, None] * np.sqrt(np.maximum(s[:, W:W + 2 * R + 1] - s[:, :2 * R + 1], 1e-9)) * 0.62 + 1e-6)
        return k, c
    with ThreadPoolExecutor(6) as ex:
        curves = []
        for i, r in enumerate(ex.map(one, range(0, total, size))):
            if ff.CANCEL.is_set():
                raise ff.Cancelled()
            curves.append(r)
            say(i * size / max(1, total))
    C = np.concatenate([c for _, c in curves]).astype(np.float32) if curves else np.zeros((0, 2 * R + 1), np.float32)
    if not len(C):
        return ts, off, q
    p = _follow(np.clip(C, 0.0, 1.0) - 0.3)
    at = np.arange(total)
    near = np.clip(p[:, None] + np.arange(-3, 4), 1, 2 * R - 1)          # der Verlauf hinkt leicht nach: auf den Gipfel daneben
    p = near[at, np.argmax(C[at[:, None], near], 1)]
    y0, y1, y2 = C[at, p - 1], C[at, p], C[at, p + 1]
    v = y0 - 2 * y1 + y2
    off = (p + np.where(v < -1e-9, 0.5 * (y0 - y2) / np.minimum(v, -1e-9), 0.0) - R) / SR
    # Steht der Verlauf nicht auf einem Gipfel, war dort nichts zu messen
    q = np.where((y1 >= y0) & (y1 >= y2), np.minimum(1.0, y1), 0.0)
    return ts, off, q


def wobble(ts, off, q):
    """Nur die schnellen Schwankungen, geglättet, und null, wo nichts sicher zu messen war: Versatz je Zeit"""
    if len(ts) < 40:
        return np.zeros(len(ts))
    w = np.where(q >= SURE, q, 0.0)
    k = int(SLOW / HOP) | 1

    def smooth(x, n):
        h = np.hanning(n + 2)[1:-1]
        return np.convolve(x * w, h, "same") / np.maximum(np.convolve(w, h, "same"), 1e-6)
    base = smooth(off, k)
    fast = off - base
    fast = np.where(np.abs(fast) > REACH / 2, 0.0, fast)                          # Ausreißer
    fine = smooth(np.where(w > 0, fast, 0.0), 5)
    have = np.convolve(w > 0, np.ones(9) / 9, "same")
    return fine * np.clip((have - 0.35) / 0.4, 0, 1)


def strength(ts, off, q):
    """Wie stark leiert es? Schwankung des Versatzes in s, wo gemessen werden konnte, und Anteil der messbaren Zeit"""
    f = wobble(ts, off, q)
    on = q >= SURE
    return (float(np.percentile(np.abs(f[on]), 80)) if on.sum() > 100 else 0.0), float(on.mean()) if len(on) else 0.0


def steady(film, lang="de", out=None, say=lambda f, t="": None):
    """Kopie des Films, in der die Tonspur der Sprache nicht mehr leiert. Rückgabe: dict(out, before, after, share) – out ist None, wenn nichts zu tun ist"""
    info = ff.probe(film)
    code = lambda a: TR.lang_from_tag(a["lang"])
    dub = next((a for a in info["audio"] if code(a) == lang), None)
    orig = next((a for a in info["audio"] if code(a) not in (lang, None)), None)
    if dub is None or orig is None:
        raise ValueError("Der Film braucht die Tonspur dieser Sprache und den Originalton.")
    say(0.02, "Beide Tonspuren werden gelesen")
    with ThreadPoolExecutor(2) as ex:
        D, O = ex.map(lambda a: ff.read_all_mono(film, a["rel"], SR), (dub, orig))
    ts, off, q = measure(D, O, lambda f: say(0.1 + 0.4 * f, "Schwankungen werden gemessen"))
    before, share = strength(ts, off, q)
    if before < WORTH or share < 0.05:
        return dict(out=None, before=before, after=before, share=share)
    f = wobble(ts, off, q)
    out = out or os.path.splitext(film)[0] + " - ruhig.mkv"
    ch = dub["channels"] if dub["channels"] in (1, 2, 6) else 2
    layout, rate = {1: "mono", 2: "stereo", 6: "5.1"}[ch], 48000
    with tempfile.TemporaryDirectory(prefix="_ruhe_", dir=os.path.dirname(os.path.abspath(out))) as td:
        new = os.path.join(td, "neu.mka")
        keep = dub["codec"] if dub["codec"] in ("ac3", "eac3", "flac", "aac") else "flac"
        bits = ["-b:a", str(dub["bit_rate"] or {1: 192000, 2: 256000, 6: 640000}[ch])] if keep != "flac" else []
        src = ff.PCMStream(ff.decode_cmd(film, dub["rel"], rate, layout=layout), ch, rate)
        enc = subprocess.Popen([ff.FFMPEG, "-v", "error", "-y", "-f", "f32le", "-ar", str(rate), "-ac", str(ch), "-channel_layout", layout, "-i", "pipe:0", "-c:a", keep, *bits, new], stdin=subprocess.PIPE, stderr=subprocess.DEVNULL, **ff._POPEN_KW)
        buf, base, pos, side = np.zeros((0, ch), np.float32), 0, 0, 4096
        try:
            while True:
                if ff.CANCEL.is_set():
                    raise ff.Cancelled()
                while len(buf) - (pos - base) < 10 * rate + 2 * side and not src.eof:
                    buf = np.concatenate([buf, src._pull(10 * rate)])
                n = min(10 * rate, base + len(buf) - pos)
                if n <= 0:
                    break
                t = (pos + np.arange(n)) / rate
                x = (t + np.interp(t, ts, f, left=0.0, right=0.0)) * rate - base
                i = np.floor(x).astype(int)
                r = (x - i).astype(np.float32)[:, None]
                p0, p1, p2, p3 = (buf[np.clip(i + k, 0, len(buf) - 1)] for k in (-1, 0, 1, 2))                  # kubisch, damit die Höhen bleiben
                y = p1 + 0.5 * r * (p2 - p0 + r * (2 * p0 - 5 * p1 + 4 * p2 - p3 + r * (3 * (p1 - p2) + p3 - p0)))
                enc.stdin.write(np.clip(y, -1, 1).astype("<f4").tobytes())
                pos += n
                cut = max(0, pos - base - side)
                buf, base = buf[cut:], base + cut
                say(0.5 + 0.3 * min(1.0, pos / rate / max(1.0, info["duration"])), "Ton wird geglättet")
        finally:
            src.close()
            enc.stdin.close()
        if enc.wait():
            raise RuntimeError("Der geglättete Ton ließ sich nicht schreiben.")
        after = strength(*measure(ff.read_all_mono(new, 0, SR), O, lambda x: say(0.8 + 0.1 * x, "Ergebnis wird nachgemessen")))[0]
        if after > 0.8 * before:                    # hat nichts gebracht: lieber nichts anfassen
            return dict(out=None, before=before, after=after, share=share, failed=True)
        maps = [x for a in info["audio"] for x in (["-map", "1:a"] if a["rel"] == dub["rel"] else ["-map", f"0:a:{a['rel']}"])]
        tags = [f"-metadata:s:a:{dub['rel']}", f"language={dub['lang']}", f"-metadata:s:a:{dub['rel']}", f"title={dub['title']}", f"-disposition:a:{dub['rel']}", "default" if dub["default"] else "0"]
        say(0.92, "Film wird geschrieben")
        late = dub["start_time"] - info["start_time"]
        ff.run([ff.FFMPEG, "-v", "error", "-nostdin", "-y", "-i", film, *(["-itsoffset", f"{late:.6f}"] if late > 0.0005 else []), "-i", new, "-map", "0:V?", *maps, "-map", "0:s?", "-map", "0:t?", "-c", "copy", "-map_metadata", "0", "-map_chapters", "0", *tags,
                "-default_mode", "infer_no_subs", out])
    say(1.0, "Fertig")
    return dict(out=out, before=before, after=after, share=share)


def told(r):
    ms = lambda x: f"{x * 1000:.2f} ms".replace(".", ",")
    if r.get("failed"):
        return f"Die Aufnahme schwankt ({ms(r['before'])}), das Glätten hat aber nichts verbessert. Der Film bleibt, wie er ist."
    if r["out"] is None:
        return "Zu wenig gemeinsame Musik, das Leiern lässt sich nicht messen." if r["share"] < 0.05 else f"Die Aufnahme läuft ruhig (Schwankung {ms(r['before'])}), es gibt nichts zu glätten."
    return f"Das Leiern ist von {ms(r['before'])} auf {ms(r['after'])} gesunken. Messbar waren {100 * r['share']:.0f} % des Films, wo nur gesprochen wird, blieb der Ton unverändert."
