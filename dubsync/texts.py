"""Schrift im Bild vergleichen: Wo zeigt die anzupassende Fassung Text, den die Referenz nicht oder anders hat?

Das sind eingebrannte Untertitel fremdsprachiger Szenen und übersetzte Tafeln (Briefe, Orte, Vorspann). Beides fehlt im neuen Film unbemerkt.
Gelesen wird der Text nicht. Gesucht werden Zeilen aus hellen, dünnen, gleich hellen Strichen, die stehen bleiben und an derselben Stelle der anderen
Fassung fehlen. Es ist ein Hinweis zum Nachsehen."""
import subprocess

import numpy as np

from . import ff

W, H, B = 640, 480, 8               # so groß wird jedes Bild gelesen; Kantenlänge der Felder
THIN = 9                            # Pixel: so breit sind die Striche einer Schrift höchstens
STRONG, FULL = 38, 0.10             # so viel heller als das Umfeld ist ein Strich; so viel davon hat ein Feld mit Schrift
LONG, GAP = 8, 2                    # Felder: so lang ist eine Zeile mindestens, so groß darf eine Lücke zwischen Wörtern sein
EVEN = 26                           # so gleichmäßig hell (Standardabweichung) ist die Schrift einer Zeile


def _slide(g, n, f):
    """Gleitendes Minimum oder Maximum (f) über n Pixel in der Zeile"""
    out, k = g, 1
    while k < n:
        s = min(k, n - k)
        x = out.copy()
        x[:, :-s] = f(out[:, :-s], out[:, s:])
        out, k = x, k + s
    return np.concatenate([out[:, :1].repeat(n // 2, 1), out[:, :-(n // 2)]], 1)


def strokes(g):
    """Helle dünne Striche eines Bildes: (Anteil je Feld 0..255, ihre mittlere Helligkeit je Feld)"""
    top = g.astype(np.int16) - _slide(_slide(g, THIN, np.minimum), THIN, np.maximum).astype(np.int16)
    on = (top > STRONG) & (g > 110)
    f = lambda x: x.reshape(H // B, B, W // B, B).sum((1, 3))
    n = f(on.astype(np.int32))
    return (n * 255 / (B * B)).astype(np.uint8), (f(np.where(on, g, 0).astype(np.int32)) / np.maximum(n, 1)).astype(np.uint8)


def maps(path, info, progress=lambda f: None, hw=True, start=0.0, secs=None):
    """Je Sekunde ein Bild als Felder: uint8 (Sekunden, 2, H/B, W/B), siehe strokes. Der Ausschnitt start, secs dient zum Ausprobieren."""
    v = info["video"][0]
    cmd = [ff.FFMPEG, "-v", "error", "-nostdin", *(["-hwaccel", "auto"] if hw else []), *(["-ss", f"{start:.3f}"] if start else []), *(["-t", f"{secs:.3f}"] if secs else []), "-i", path,
           "-map", f"0:V:{v['rel']}", "-an", "-sn", "-vf", f"fps=1:start_time=0,yadif=deint=interlaced,scale={W}:{H}:flags=area,format=gray", "-f", "rawvideo", "pipe:1"]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=W * H, **ff._POPEN_KW)
    out = []
    try:
        while len(b := p.stdout.read(W * H)) == W * H:
            if ff.CANCEL.is_set():
                raise ff.Cancelled()
            out.append(np.stack(strokes(np.frombuffer(b, np.uint8).reshape(H, W))))
            if len(out) % 50 == 0:
                progress(min(1.0, len(out) / max(1.0, info["duration"])))
    finally:
        if p.poll() is None:
            ff.kill(p)
        p.wait()
    return np.stack(out) if out else np.zeros((0, 2, H // B, W // B), np.uint8)


def lines(x):
    """Textzeilen in einem Bild: [(Zeile, von, bis)] in Feldern. Die Striche sind gleich hell, und darüber oder darunter ist nichts Ähnliches."""
    m, light = x
    on = m > FULL * 255
    out = []
    for y in np.flatnonzero(on.sum(1) >= LONG * 0.6):
        k = np.flatnonzero(on[y])
        for g in np.split(k, np.flatnonzero(np.diff(k) > GAP + 1) + 1):
            a, b = int(g[0]), int(g[-1]) + 1
            if b - a < LONG or len(g) < 0.6 * (b - a) or light[y, g].std() > EVEN:
                continue
            quiet = [m[k2, a:b].mean() < 0.3 * m[y, a:b].mean() for k2 in (y - 3, y - 2, y + 2, y + 3) if 0 <= k2 < len(m)]
            if sum(quiet) >= 2:
                out.append((int(y), a, b))
    return out


def _like(a, b):
    a, b = a.astype(np.float32).ravel(), b.astype(np.float32).ravel()
    a, b = a - a.mean(), b - b.mean()
    return float(a @ b / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-6))


def _shape(x, line, n=48):
    """Muster einer Zeile, unabhängig von Lage und Breite: Striche je Abschnitt"""
    y, a, b = line
    m = x[0][max(0, y - 1):y + 2, a:b].astype(np.float32).sum(0)
    return np.interp(np.linspace(0, len(m) - 1, n), np.arange(len(m)), m)


def _same_text(x, line, others):
    """Steht dieselbe Zeile irgendwo in einem der anderen Bilder, auch anders beschnitten oder verzerrt?"""
    p, any_ = _shape(x, line), False
    for o in others:
        for l2 in lines(o):
            any_ = True
            if _like(p, _shape(o, l2)) > 0.6:
                return True, True
    return False, any_


def find(mE, mG, segs, ratio, off_e=0.0, off_g=0.0):
    """Stellen mit Schrift, die nur die anzupassende Fassung so zeigt: [dict(a, b, where="unten" | "Bild", kind="fehlt" | "anders")]"""
    hits = []
    for s in segs:
        if s["src"] != "de" or s.get("alt"):
            continue
        for t in np.arange(np.ceil(s["a"]), s["b"] - 1.0):
            i, j = int(round(t + off_e)), int(round((t + s["d"]) / ratio + off_g))
            if not (0 < i < len(mE) - 1 and 0 < j < len(mG) - 1):
                continue
            for y, a, b in lines(mG[j]):
                box = lambda m: m[0][max(0, y - 1):y + 2, a:b]
                if max(_like(box(mG[j]), box(mG[j - 1])), _like(box(mG[j]), box(mG[j + 1]))) < 0.8:             # Schrift bleibt stehen
                    continue
                if max(_like(box(mG[j]), box(mE[k])) for k in (i - 1, i, i + 1)) > 0.45:               # dasselbe an derselben Stelle
                    continue
                same, some = _same_text(mG[j], (y, a, b), (mE[i - 1], mE[i], mE[i + 1]))
                if not same:
                    hits.append((float(t), "unten" if y > 0.68 * H / B else "Bild", "anders" if some else "fehlt"))
    out = []
    for t, where, kind in sorted(set(hits)):
        if out and t - out[-1]["b"] <= 3.0:
            out[-1]["b"] = t + 1.0
            out[-1]["n"].append((where, kind))
        else:
            out.append(dict(a=t, b=t + 1.0, n=[(where, kind)]))
    for x in out:
        w, k = zip(*x.pop("n"))
        x["where"], x["kind"] = max(set(w), key=w.count), max(set(k), key=k.count)
    return [x for x in out if x["b"] - x["a"] >= 2.0]
