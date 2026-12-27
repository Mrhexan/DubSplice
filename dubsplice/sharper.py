"""Welche der beiden Fassungen hat das bessere Bild?

Auflösung und Bitrate sagen es nicht: Ein hochgerechnetes Videoband hat viele Bildpunkte und wenig Zeichnung. Deshalb wird in beiden Dateien dasselbe Bild gesucht und in gleicher
Größe verglichen. Genannt wird, was sich messen lässt, einen Sieger gibt es nicht: Nachgeschärfte Kanten sehen für jedes Maß wie Schärfe aus. Entscheiden kann das nur, wer die Bilder
nebeneinander sieht."""
import io
import subprocess
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from . import ff

SMALL, TALL = (64, 48), 540
SPOTS = (0.12, 0.22, 0.32, 0.42, 0.52, 0.62, 0.72, 0.82)
AROUND = 75.0           # s: so weit darf dieselbe Szene in der anderen Fassung daneben liegen
SAME = 0.88             # so ähnlich müssen zwei Bilder sein, damit sie als dasselbe gelten
LEAST = 3
BETTER = 1.18           # ab hier ist der Unterschied zu sehen


def _run(args, size):
    r = subprocess.run([ff.FFMPEG, "-v", "error", "-nostdin", *args, "-f", "rawvideo", "pipe:1"], capture_output=True, check=False, **ff._POPEN_KW)
    n = len(r.stdout) // size
    return np.frombuffer(r.stdout[:n * size], np.uint8)


def _tiny(path, t, secs, fps):
    w, h = SMALL
    x = _run(["-ss", f"{max(0.0, t):.3f}", "-t", f"{secs:.3f}", "-i", path, "-map", "0:V:0", "-an", "-sn", "-dn", "-vf", f"fps={fps},crop=iw*.86:ih*.86,scale={w}:{h}:flags=area,format=gray"], w * h)
    x = x.reshape(-1, w * h).astype(np.float32)
    x = x - x.mean(1, keepdims=True)
    return x, x / (np.linalg.norm(x, axis=1, keepdims=True) + 1e-3)


def _large(path, t, width):
    x = _run(["-ss", f"{max(0.0, t):.3f}", "-i", path, "-map", "0:V:0", "-frames:v", "1", "-vf", f"yadif=deint=interlaced,scale={width}:{TALL}:flags=bicubic,format=gray"], width * TALL)
    return x.reshape(TALL, width).astype(np.float32) if len(x) else None


def tempo(a, b):
    """Um welchen Faktor läuft b schneller? Aus Bildrate und Länge geschätzt"""
    r = a["duration"] / max(1.0, b["duration"])
    return min((1.0, 25 / 23.976, 23.976 / 25), key=lambda k: abs(k - r))


def pairs(a, b, spots=SPOTS):
    """Dasselbe Bild in beiden Dateien (Ergebnisse von ff.probe): [(Zeit in a, Zeit in b)]"""
    k = tempo(a, b)

    def one(f):
        t = f * a["duration"]
        raw, x = _tiny(a["path"], t, 0.2, 25)
        if not len(x) or raw[0].std() < 14:
            return None
        lo = max(0.0, t / k - AROUND)
        _, y = _tiny(b["path"], lo, 2 * AROUND, 4)
        if len(y) < 20:
            return None
        u = lo + float((y @ x[0]).argmax()) / 4
        lo = max(0.0, u - 0.4)
        _, y = _tiny(b["path"], lo, 0.8, 25)
        if not len(y):
            return None
        s = y @ x[0]
        return (t, lo + float(s.argmax()) / 25) if s.max() > SAME else None
    with ThreadPoolExecutor(4) as ex:
        return [p for p in ex.map(one, spots) if p]


def _fine(x):
    """(feine Zeichnung ohne Rauschen, Breite der Kanten) eines Bildes"""
    x = x[36:-36, 40:-40]
    s = (x[:-2] + 2 * x[1:-1] + x[2:]) / 4
    # Zeichnung zwischen 3 und 8 Bildpunkten Breite: feiner ist meist Rauschen, gröber hat jedes Bild
    run = lambda n: np.apply_along_axis(lambda r: np.convolve(r, np.ones(n) / n, "same"), 1, s)
    d = (run(3) - run(9))[:, 10:-10]
    n = d.shape[0] // 18 * 18, d.shape[1] // 20 * 20
    e = (d[:n[0], :n[1]].reshape(n[0] // 18, 18, n[1] // 20, 20) ** 2).mean((1, 3))
    return float(np.sqrt(max(1e-3, np.percentile(e, 85) - np.percentile(e, 15))) / (x.std() + 1e-3))


def _dark(x):
    """Anteil zugelaufener Schatten: So dunkel, dass dort nichts mehr zu unterscheiden ist (%)"""
    return float(100 * (x[36:-36, 40:-40] <= 20).mean())


def compare(a, b, at=None, names=("die Referenz", "die anzupassende Fassung"), progress=None):
    """Gemessene Unterschiede an denselben Bildern, ohne Sieger: Härtere Kanten können echte Schärfe sein oder nachträglich geschärft.
    -> dict(pairs=[(Zeit in a, Zeit in b)], notes=[Satz], sharp, dark) a, b: Ergebnisse von ff.probe"""
    P = progress or (lambda f, t="": None)
    if not a["video"] or not b["video"]:
        return dict(pairs=[], notes=["Eine der beiden Dateien hat kein Bild."], sharp=None, dark=None)
    P(0.05, "Dieselben Bilder werden gesucht")
    at = pairs(a, b) if at is None else at
    if len(at) < LEAST:
        return dict(pairs=at, notes=["Es fanden sich zu wenige gleiche Bilder. Sind das zwei Fassungen desselben Films?"], sharp=None, dark=None)
    P(0.7, "Die Bilder werden verglichen")
    v = [i["video"][0] for i in (a, b)]
    w = [int(round(TALL * min(2.4, max(1.2, x["dar"] or x["width"] / x["height"])) / 2)) * 2 for x in v]

    def one(p):
        x, y = _large(a["path"], p[0], w[0]), _large(b["path"], p[1], w[1])
        return None if x is None or y is None or min(x.std(), y.std()) < 15 else (_fine(y) / max(1e-4, _fine(x)), _dark(x), _dark(y))
    with ThreadPoolExecutor(4) as ex:
        r = [x for x in ex.map(one, at) if x]
    notes, sharp, dark = [], None, None
    if len(r) >= LEAST:
        q = np.array([x[0] for x in r])
        sharp, dark = float(np.median(q)), (float(np.median([x[1] for x in r])), float(np.median([x[2] for x in r])))
        if max(np.mean(q > 1.05), np.mean(q < 0.95)) >= 0.7 and (sharp >= BETTER or sharp <= 1 / BETTER):
            notes.append(f"Kräftigere Kanten hat {names[sharp > 1]}. Das kann echte Schärfe sein oder nachträglich geschärft.")
        if abs(dark[0] - dark[1]) > 4:
            notes.append(f"In dunklen Stellen zeigt {names[dark[0] > dark[1]]} mehr, bei der anderen laufen sie zu.")
    rate = [((x.get("bit_rate") or 0) or i["size"] * 8 / max(1.0, i["duration"])) for x, i in zip(v, (a, b))]
    if v[0]["codec"] == v[1]["codec"] and max(rate) > 2 * min(rate) > 0:
        notes.append(f"Weniger stark komprimiert ist {names[rate[1] > rate[0]]}, etwa {max(rate) / min(rate):.0f}-mal so viele Daten je Sekunde.")
    if not notes:
        notes.append("Messbar unterscheiden sie sich kaum.")
    return dict(pairs=at, notes=notes, sharp=sharp, dark=dark)


def picture(path, t, width=640):
    """Ein Bild als JPEG in richtigem Seitenverhältnis, zum Nebeneinanderstellen"""
    r = subprocess.run([ff.FFMPEG, "-v", "error", "-nostdin", "-ss", f"{max(0.0, t):.3f}", "-i", path, "-map", "0:V:0", "-frames:v", "1", "-vf", f"yadif=deint=interlaced,scale='trunc(iw*sar/2)*2':ih,scale={width}:-2:flags=lanczos,setsar=1", "-q:v", "2", "-f", "image2pipe", "-c:v", "mjpeg", "pipe:1"],
                       capture_output=True, check=False, **ff._POPEN_KW)
    return io.BytesIO(r.stdout).getvalue()
