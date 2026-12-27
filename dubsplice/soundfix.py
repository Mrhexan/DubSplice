"""Gezielte Korrekturen an der Synchronspur: Netzbrummen, Knackser, schiefe Balance.

Jede wird erst gemessen und nur angewendet, wenn sich der Fehler deutlich zeigt. Alles andere bleibt unberührt: Wer nur ein Brummen hat, muss dafür nicht
die ganze Spur entrauschen. Keine der Korrekturen verschiebt den Ton."""
import subprocess
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from . import ff
from .restore import CLICKS

LOW = 2000              # Hz Abtastrate zum Messen des Brummens
BLOCK = 8.0             # s je Spektrum: Das ergibt 1/8 Hz Auflösung
STANDS = 9.0            # dB: so weit muss eine Spitze über ihrer Umgebung stehen
MOST = 12               # höchstens so viele Vielfache


def _mono(path, rel, sr, pre=(), ch=1):
    p, r = ff.cached_audio(path, rel)
    x = subprocess.run([ff.FFMPEG, "-v", "error", "-nostdin", *ff.inp(p), "-map", f"0:a:{r}", "-vn", "-sn", "-dn", *(["-af", ",".join(pre)] if pre else []), "-ac", str(ch), "-ar", str(sr), "-f", "f32le", "pipe:1"],
                       capture_output=True, check=False, **ff._POPEN_KW).stdout
    return np.frombuffer(x[:len(x) // (4 * ch) * 4 * ch], np.float32).reshape(-1, ch)


def hum(x, sr=LOW):
    """Netzbrummen in x (Mono): [(Frequenz, dB über der Umgebung)] der Vielfachen, leer ohne deutliches Brummen. Gemessen an den leisesten Stellen, dort bleibt es stehen.
    Bänder laufen nie ganz genau: Die Grundfrequenz wird auf 2 % um 50 und 60 Hz gesucht."""
    n = int(BLOCK * sr)
    m = len(x) // n
    if m < 6:
        return []
    F = np.abs(np.fft.rfft(x[:m * n].reshape(m, n) * np.hanning(n), axis=1)) ** 2
    df = 1 / BLOCK
    e = F[:, int(20 / df):].sum(1)
    live = e > 1e-9 * n
    if live.sum() < 6:
        return []
    F, e = F[live], e[live]
    q = 10 * np.log10(np.median(F[e <= np.percentile(e, 30)], axis=0) + 1e-14)
    top = min(MOST, int((sr / 2 - 40) // 60))

    def stands(f):
        """(Lage der Spitze, wie weit sie heraussteht)"""
        k, w = f / df, max(2, int(round(0.012 * f / df)))
        i = int(round(k))
        near = q[i - w:i + w + 1]
        around = np.concatenate([q[max(1, i - w - 60):i - w - 8], q[i + w + 8:i + w + 60]])
        return (i - w + int(near.argmax())) * df, float(near.max() - np.median(around))
    calm = 10 * np.log10(F[e <= np.percentile(e, 30)] + 1e-14)

    def steady(f):
        """Brummen ist immer da, ein tiefer Ton der Musik nur manchmal: In mindestens vier von fünf leisen Stücken muss die Spitze stehen"""
        i = int(round(f / df))
        near = np.concatenate([calm[:, max(1, i - 50):i - 8], calm[:, i + 8:i + 50]], 1)
        return float((calm[:, i - 1:i + 2].max(1) - np.median(near, 1) > 6).mean()) >= 0.8
    best = []
    for base in (50, 60):
        got = [(k, *stands(k * base)) for k in range(1, top + 1)]
        hit = [(k, f, d) for k, f, d in got if d >= STANDS]
        if len(hit) < 3:
            continue
        f0 = float(np.median([f / k for k, f, _ in hit]))
        hit = [(k, f, d) for k, f, d in hit if abs(f - k * f0) < 0.2 + 0.0015 * f]      # nur, was wirklich auf demselben Grundton liegt: Musik trifft ihn nicht so genau
        hit = [(k, f, d) for k, f, d in hit if steady(f)]
        low, hit = sum(k <= 3 for k, _, _ in hit), [(f, d) for _, f, d in hit]
        if len(hit) >= 3 and low >= 2 and sum(d for _, d in hit) > sum(d for _, d in best):
            best = hit
    return best


WHISTLE = 800, 19000     # Hz: darunter ist es Brummen, darüber hört es niemand
FAINT = -84.0            # dB: leiser hört ihn niemand
PIECES, LONG = 24, 15.0  # so viele Ausschnitte, quer über den Film, von so vielen Sekunden


def whistles(pieces, sr):
    """Dauernde Pfeiftöne: [(Frequenz, dB über der Umgebung, Schwankung in Hz)]. Musik und Stimmen halten keinen Ton über den ganzen Film: Er muss in neun von
    zehn Sekunden als schmale Spitze stehen, laut wie leise."""
    rows = [x[:len(x) // sr * sr].reshape(-1, sr) for x in pieces if len(x) >= sr]
    if not rows or sum(map(len, rows)) < 60:
        return []
    F = np.concatenate([np.abs(np.fft.rfft(r * np.hanning(sr), axis=1)).astype(np.float32) ** 2 for r in rows])
    F = F[F.sum(1) > 1e-7 * sr]                 # digitale Stille zählt nicht
    if len(F) < 60:
        return []
    q, hi = 10 * np.log10(F + 1e-12), min(WHISTLE[1], sr // 2 - 200)
    out = []
    m = np.median(q, axis=0)
    for i in range(WHISTLE[0], hi):
        if m[i] < m[i - 6:i + 7].max() or m[i] - np.median(np.concatenate([m[i - 60:i - 12], m[i + 13:i + 61]])) < 12:
            continue
        w = int(max(4, 0.002 * i))              # Bänder laufen nicht genau, der Ton wandert mit
        near = q[:, i - w:i + w + 1]
        around = np.median(np.concatenate([q[:, i - 60:i - w - 6], q[:, i + w + 7:i + 61]], 1), 1)
        stands = near.max(1) - around
        s = float(near.argmax(1).std())         # wandert die Spitze stark, sind es Reste der Tonkomprimierung und kein Ton
        if (stands > 9).mean() >= 0.9 and s <= 8 and m[i] - 20 * np.log10(sr / 4) > FAINT:
            out.append((float(i), float(np.median(stands)), s))
    return sorted(out, key=lambda x: -x[1])[:4]


LINE = ((15625.0, "PAL"), (15734.3, "NTSC"))          # Hz: so schnell zeichnet ein Röhrenfernseher seine Zeilen, das pfeift und gerät ins Mikrofon oder aufs Band
FILM = 25 * 1001 / 24000


def origin(f):
    """Woher ein Pfeifton stammt, als Satz. Lief der Ton seither schneller oder langsamer, verrät er auch das. None, wenn er zu keiner Fernsehnorm passt"""
    for hz, norm in LINE:
        for k, how in ((1.0, ""), (1 / FILM, ", seither verlangsamt von 25 auf 23,976 Bilder"), (FILM, ", seither beschleunigt von 23,976 auf 25 Bilder")):
            if abs(f - hz * k) <= 30 and all(abs(f - hz * k) <= abs(f - h * k) for h, _ in LINE):
                return f"Das ist der Zeilenton alter Fernsehtechnik: Die Aufnahme lief über {norm}{how}."
    return None


def _pieces(path, rel, dur, pre=(), sr=48000):
    p, r = ff.cached_audio(path, rel)

    def one(t):
        x = subprocess.run([ff.FFMPEG, "-v", "error", "-nostdin", "-ss", f"{t:.2f}", "-t", f"{LONG:.1f}", "-i", p, "-map", f"0:a:{r}", "-vn", "-sn", "-dn", *(["-af", ",".join(pre)] if pre else []), "-ac", "1", "-ar", str(sr), "-f", "f32le", "pipe:1"],
                           capture_output=True, check=False, **ff._POPEN_KW).stdout
        return np.frombuffer(x[:len(x) // 4 * 4], np.float32)
    with ThreadPoolExecutor(4) as ex:
        return list(ex.map(one, [dur * (k + 0.5) / PIECES for k in range(PIECES)] if dur > PIECES * LONG else np.arange(0, max(1, dur - 1), LONG)))


def balance(x, sr=8000):
    """Um wie viel dB ist links lauter als rechts? Gemessen, wo beide Seiten dasselbe spielen (Dialog in der Mitte). None, wenn es keine klare Schieflage gibt"""
    n = sr
    m = len(x) // n
    if x.ndim != 2 or x.shape[1] != 2 or m < 60:
        return None
    L, R = (x[:m * n, k].reshape(m, n).astype(np.float64) for k in (0, 1))
    a, b = np.sqrt((L ** 2).mean(1)), np.sqrt((R ** 2).mean(1))
    ok = (a > 2e-3) & (b > 2e-3)
    c = (L * R).mean(1) / (a * b + 1e-12)
    ok &= c > 0.85
    if ok.sum() < 40:
        return None
    d = 20 * np.log10(a[ok] / b[ok])
    mid, (lo, hi) = float(np.median(d)), np.percentile(d, [25, 75])
    return mid if 0.8 <= abs(mid) <= 12 and hi - lo < 1.5 else None


def plan(path, rel, info, want, pre=()):
    """want: Menge aus hum, clicks, balance. Rückgabe: (ffmpeg-Filter, Sätze für das Protokoll)"""
    out, told = [], []
    if "clicks" in want:
        out.append(CLICKS)
        told.append("Knackser entfernt")
    if "hum" in want:
        got = hum(_mono(path, rel, LOW, pre)[:, 0])
        if got:
            out += [f"bandreject=f={f:.3f}:width_type=h:w={max(1.6, 0.014 * f):.2f}" for f, _ in got]
            told.append(f"Netzbrummen bei {got[0][0]:.1f} Hz und {len(got) - 1} Vielfachen entfernt".replace(".", ","))
        else:
            told.append("kein Netzbrummen gefunden")
    if "whistle" in want:
        got = whistles(_pieces(path, rel, info.get("duration") or 0.0), 48000)
        if got:
            out += [f"bandreject=f={f:.1f}:width_type=h:w={max(12.0, 0.003 * f, 5 * s):.1f}" for f, _, s in got]
            told.append("Pfeifton bei " + " und ".join(f"{f / 1000:.2f} kHz".replace(".", ",") for f, *_ in got) + " entfernt")
        else:
            told.append("kein dauernder Pfeifton gefunden")
    if "balance" in want:
        d = balance(_mono(path, rel, 8000, pre, 2)) if info["channels"] == 2 else None
        if d is not None:
            l, r = 10 ** (-d / 40), 10 ** (d / 40)
            out.append(f"pan=stereo|c0={l:.4f}*c0|c1={r:.4f}*c1")
            told.append(f"Balance um {abs(d):.1f} dB nach {'rechts' if d > 0 else 'links'} gerückt".replace(".", ","))
        else:
            told.append("Balance ist in Ordnung")
    return out, told


def apply(path, rel, info, filters, out, pre=(), progress=None):
    """Ganze Spur mit den Filtern als FLAC schreiben, gleiche Länge und Lage"""
    p, r = ff.cached_audio(path, rel)
    ff.run_progress([ff.FFMPEG, "-v", "error", "-nostdin", "-y", *ff.inp(p), "-map", f"0:a:{r}", "-vn", "-sn", "-dn", "-af", ",".join([*pre, *filters]), "-ar", str(info["sample_rate"]), "-c:a", "flac", "-sample_fmt", "s32", "-compression_level", "3", out],
                    info.get("duration") or 1.0, progress or (lambda f: None))
