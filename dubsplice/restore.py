"""Alten Ton auffrischen: Rauschen, Brummen und Knackser mindern, ohne den Ton zu verschieben.

Das Grundrauschen (auch Brummen – es steht darin als schmale Spitze) wird laufend aus den leisesten Momenten jedes
Frequenzbereichs gelernt und nur so weit abgesenkt, wie es die Stufe erlaubt. Nichts wird ganz entfernt: Ein Rest bleibt,
sonst klingt es unnatürlich und Pausen fallen in ein Loch. Die Rechnung ist symmetrisch und hat keine Verzögerung.
"""
import os
import subprocess
import wave
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from . import ff

LEVELS = {"light": (9.0, 1.6), "strong": (16.0, 2.2)}       # größte Absenkung in dB, wie entschieden abgezogen wird
GROUND = -63.0                         # dB: leiser wird eine Stelle durch das Entrauschen nicht
CLICKS = "adeclick=w=55:o=75:t=4"      # nur deutliche Knackser; verzögert nicht
CLIPS = "adeclip=w=55:o=75:t=10:m=s"        # übersteuerte Spitzen; verzögert nicht
BLOCK, SIDE = 60.0, 20.0               # Rechenstück und Umgebung zum Lernen des Rauschens (s)


def _smooth(x, k, axis):
    """Gleitender Mittelwert über 2k+1 Werte."""
    pad = [(0, 0)] * x.ndim
    pad[axis] = (k + 1, k)
    c = np.cumsum(np.pad(x, pad, mode="edge"), axis=axis, dtype=np.float64)
    n, L = 2 * k + 1, x.shape[axis]
    hi, lo = [slice(None)] * x.ndim, [slice(None)] * x.ndim
    hi[axis], lo[axis] = slice(n, n + L), slice(0, L)
    return ((c[tuple(hi)] - c[tuple(lo)]) / n).astype(np.float32)


def denoise(x, sr, level):
    """x: (n, C) float32 -> entrauschte Fassung gleicher Länge und Lage."""
    depth, over = LEVELS[level]
    nfft = 4096 if sr >= 32000 else 2048
    hop = nfft // 4
    win = np.hanning(nfft + 1)[:-1].astype(np.float32)
    n, C = x.shape
    m = (n + nfft) // hop + 2
    pad = np.zeros((m * hop + nfft, C), np.float32)
    pad[nfft // 2:nfft // 2 + n] = x
    idx = np.arange(m)[:, None] * hop + np.arange(nfft)[None, :]
    F = np.stack([np.fft.rfft(pad[idx, c] * win, axis=1).astype(np.complex64) for c in range(C)])
    P = (np.abs(F) ** 2).mean(0)                    # alle Kanäle gleich behandeln, sonst wandert das Klangbild
    S = _smooth(P, 3, 0)
    live = S.mean(1) > 1e-7 * nfft                  # digitale Stille lehrt nichts über das Rauschen
    if live.sum() < 40:
        return x.copy()
    noise = np.percentile(S[live], 12, axis=0) * 1.35
    keep = 10 ** (-depth / 20)
    g = np.sqrt(np.clip(1 - over * noise[None, :] / (S + 1e-20), 0, 1))
    g = keep + (1 - keep) * g
    g = _smooth(_smooth(g, 2, 1), 1, 0)             # glätten gegen „zwitschernde“ Reste
    # Leise Stellen dürfen nicht in ein Loch fallen: Was vorher zu hören war, bleibt als leiser Grund stehen
    unit = 2.0 / (nfft * float((win ** 2).sum()))
    was, now = P.sum(1) * unit, (P * g ** 2).sum(1) * unit
    goal = np.minimum(was, 10 ** (GROUND / 10))
    lift = np.sqrt(np.maximum(1.0, goal / np.maximum(now, 1e-20)))
    if lift.max() > 1.0:
        lift = _smooth(np.maximum(lift, np.maximum(np.roll(lift, 1), np.roll(lift, -1)))[:, None], 2, 0)
        g = np.minimum(np.maximum(g, np.minimum(1.0, g * lift)), 1.0)
    out = np.zeros_like(pad)
    norm = 1.5                                      # Summe der quadrierten Fenster bei Schritt nfft/4
    for c in range(C):
        y = np.fft.irfft(F[c] * g, nfft, axis=1).astype(np.float32) * win / norm
        for k in range(4):                          # überlappend addieren, je Lage ohne Überschneidung
            part = y[k::4].reshape(-1)
            out[k * hop:k * hop + len(part), c] += part
    return out[nfft // 2:nfft // 2 + n]


def _decode(path, rel, sr, ch, pre=(), start=None, length=None):
    cut = (["-ss", f"{start:.3f}"] if start else []) + (["-t", f"{length:.3f}"] if length else [])
    p, r = ff.cached_audio(path, rel)
    return [ff.FFMPEG, "-v", "error", "-nostdin", *cut, *(["-i", p] if cut else ff.inp(p)), "-map", f"0:a:{r}", "-vn", "-sn", "-dn", "-af",
            ",".join([*pre, CLICKS]), "-ar", str(sr), "-ac", str(ch), "-f", "f32le", "pipe:1"]


def declip(path, rel, info, out, pre=(), progress=None):
    """Abgeschnittene Spitzen aus ihrer Umgebung rekonstruieren. Das Ergebnis darf über 0 dB gehen und wird deshalb mit Kommazahlen gespeichert.
    Rückgabe: Sekunden, die bearbeitet wurden."""
    sr, ch = info["sample_rate"], info["channels"]
    p, r = ff.cached_audio(path, rel)
    src = ff.PCMStream([ff.FFMPEG, "-v", "error", "-nostdin", *ff.inp(p), "-map", f"0:a:{r}", "-vn", "-sn", "-dn", *(["-af", ",".join(pre)] if pre else []),
                        "-ar", str(sr), "-ac", str(ch), "-f", "f32le", "pipe:1"], ch, sr)
    w = subprocess.Popen([ff.FFMPEG, "-v", "error", "-y", "-f", "f32le", "-ar", str(sr), "-ac", str(ch), "-i", "pipe:0", "-c:a", "pcm_f32le", out],
                         stdin=subprocess.PIPE, stderr=subprocess.DEVNULL, **ff._POPEN_KW)
    B, S = 10 * sr, sr                          # Stücke von 10 s mit einer Sekunde Umgebung
    fix = [ff.FFMPEG, "-v", "error", "-f", "f32le", "-ar", str(sr), "-ac", str(ch), "-i", "pipe:0", "-af", "aformat=sample_fmts=fltp," + CLIPS, "-f", "f32le", "pipe:1"]

    def work(x, a, n):
        """x: Stück mit Umgebung, davon zählen n Werte ab a. Der Filter ist langsam, deshalb nur, wo wirklich etwas abgeschnitten ist."""
        hot = (np.abs(x) >= 0.985).any(1)
        if ff.CANCEL.is_set() or not (hot[2:] & hot[1:-1] & hot[:-2]).any():
            return x[a:a + n], 0
        y = np.frombuffer(subprocess.run(fix, input=x.tobytes(), capture_output=True, check=False, **ff._POPEN_KW).stdout, np.float32).reshape(-1, ch)
        return (y[a:a + n], 1) if len(y) == len(x) else (x[a:a + n], 0)
    buf, base, pos, end, hits = np.zeros((0, ch), np.float32), 0, 0, None, 0
    try:
        with ThreadPoolExecutor(min(8, ff.cores())) as ex:
            while end is None or pos < end:
                while end is None and base + len(buf) < pos + 24 * B + S:
                    x = src._pull(30 * sr)
                    buf = np.concatenate([buf, x])
                    if src.eof:
                        end = base + len(buf)
                if ff.CANCEL.is_set():
                    raise ff.Cancelled()
                jobs = []
                for a in range(pos, min(pos + 24 * B, end if end is not None else pos + 24 * B), B):
                    lo, n = max(0, a - S), min(B, (end if end is not None else a + B) - a)
                    jobs.append(ex.submit(work, buf[lo - base:a + n + S - base], a - lo, n))
                for j in jobs:
                    y, k = j.result()
                    hits += k
                    w.stdin.write(np.ascontiguousarray(y).tobytes())
                pos += 24 * B
                drop = max(0, pos - S - base)
                buf, base = buf[drop:], base + drop
                if progress:
                    progress(min(1.0, pos / sr / max(1.0, info.get("duration") or 1.0)))
        w.stdin.close()
        if w.wait():
            raise RuntimeError("Die entzerrte Tonspur konnte nicht geschrieben werden.")
    finally:
        src.close()
        if w.poll() is None:
            ff.kill(w)
            w.wait()
    return hits * 10.0


def clean(path, rel, info, out, level, pre=(), progress=None):
    """Ganze Tonspur aufgefrischt als FLAC schreiben (gleiche Abtastrate, Kanäle und Länge wie dekodiert)."""
    sr, ch = info["sample_rate"], info["channels"]
    total = max(1.0, info.get("duration") or 0.0)
    src = ff.PCMStream(_decode(path, rel, sr, ch, pre), ch, sr)
    w = subprocess.Popen([ff.FFMPEG, "-v", "error", "-y", "-f", "f32le", "-ar", str(sr), "-ac", str(ch), "-i", "pipe:0", "-c:a",
                          "flac", "-sample_fmt", "s32", "-compression_level", "3", out],
                         stdin=subprocess.PIPE, stderr=subprocess.DEVNULL, **ff._POPEN_KW)
    B, S = int(BLOCK * sr), int(SIDE * sr)
    buf, base, todo, end = np.zeros((0, ch), np.float32), 0, 0, None

    n_par = min(6, max(1, ff.cores() // 2))
    fade = sr // 10
    tail = None
    try:
        with ThreadPoolExecutor(n_par) as ex:
            while end is None or todo < end:
                need = todo + n_par * B + S + fade
                while end is None and base + len(buf) < need:
                    x = src._pull(sr * 30)
                    if len(x):
                        buf = np.concatenate([buf, x])
                    if src.eof:
                        end = base + len(buf)
                if ff.CANCEL.is_set():
                    raise ff.Cancelled()
                starts = [a for a in range(todo, todo + n_par * B, B) if end is None or a < end]

                def ext(a):
                    lo, hi = max(0, a - S), a + B + S
                    y = denoise(buf[lo - base:hi - base], sr, level)
                    return y[a - lo:a - lo + B + fade]
                for y in ex.map(ext, starts):       # Nachbarstücke lernen etwas anderes: 0,1 s überblenden
                    last = len(y) <= B
                    if tail is not None and len(tail):
                        k = min(len(tail), len(y))
                        r = ((np.arange(k) + 0.5) / k).astype(np.float32)[:, None]
                        y[:k] = y[:k] * r + tail[:k] * (1 - r)
                    tail = None if last else y[B:].copy()
                    w.stdin.write(np.clip(y[:B], -1, 1).tobytes())
                todo += n_par * B
                drop = max(0, todo - S - base)
                buf, base = buf[drop:], base + drop
                if progress:
                    progress(min(1.0, todo / sr / total))
        w.stdin.close()
        if w.wait() or not end:
            raise RuntimeError("Die aufgefrischte Tonspur konnte nicht geschrieben werden.")
    finally:
        src.close()
        if w.poll() is None:
            ff.kill(w)
            w.wait()
    return end


def sample(path, rel, info, level, t, folder, length=12.0):
    """Hörprobe um t: schreibt vorher.wav und nachher.wav."""
    sr, ch = info["sample_rate"], min(2, info["channels"])
    a = max(0.0, t - 45.0)
    r = subprocess.run(_decode(path, rel, sr, ch, (), a, 90.0), capture_output=True, check=False, **ff._POPEN_KW)
    y = np.frombuffer(r.stdout, np.float32).reshape(-1, ch)
    if len(y) < sr * 3:
        raise RuntimeError("An dieser Stelle gibt es keinen Ton.")
    r0 = subprocess.run([x if x != CLICKS else "anull" for x in _decode(path, rel, sr, ch, (), a, 90.0)], capture_output=True,
                        check=False, **ff._POPEN_KW)
    x = np.frombuffer(r0.stdout, np.float32).reshape(-1, ch)
    y = denoise(y, sr, level)
    i = min(int((t - a) * sr), max(0, len(y) - int(length * sr)))
    peak = max(0.05, float(np.abs(x[i:i + int(length * sr)]).max()))
    out = []
    for name, z in (("vorher", x), ("nachher", y)):
        p = os.path.join(folder, name + ".wav")
        z = np.clip(z[i:i + int(length * sr)] * min(4.0, 0.9 / peak), -1, 1)     # beide gleich verstärkt
        with wave.open(p, "wb") as f:
            f.setnchannels(ch)
            f.setsampwidth(2)
            f.setframerate(sr)
            f.writeframes((z * 32767).astype("<i2").tobytes())
        out.append(p)
    return out
