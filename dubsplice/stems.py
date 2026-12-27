"""Original ohne Stimme: Sprache aus einer Filmtonspur nehmen, Musik und Geräusche bleiben.

Wo die Synchronfassung nichts hat, läuft sonst der Originalton, und plötzlich spricht jemand eine andere Sprache. Bei Rufen, Gemurmel und kurzen Lücken
stört das mehr als eine fehlende Stimme. Gerechnet wird auf diesem Rechner mit Bandit v2, einem Modell, das an Filmton gelernt hat, in Dialog, Musik und
Effekte zu trennen. Es liefert Masken für das Spektrum. Behalten wird das Original minus Dialog, nicht die Summe der beiden anderen: So bleibt unverändert,
wo niemand spricht."""
import hashlib
import os
import subprocess
import threading

import numpy as np

from . import ff

URL = "https://github.com/marcomorosi06/FFmpegGUI/releases/download/bandit-onnx-1/bandit-v2-multi.onnx"
SHA = "1601a8dc45ddea3b0d3d16378c9e0d42ba7e2b6cef3bd832d5f8e93808a65fd4"
SIZE = 150610260
SR, N, HOP = 48000, 2048, 512
BLOCK, EDGE = 8.0, 1.0          # s: So lang ist ein Stück, und so viel Umgebung bekommt es auf beiden Seiten mit
WIN = np.hanning(N + 1)[:-1].astype(np.float32)
UNIT = float(np.sqrt((WIN ** 2).sum()))
_lock, _run = threading.Lock(), []


def path():
    return os.path.join(ff.data_root(), "modelle", "stimmen", "bandit-v2-multi.onnx")


def have():
    return os.path.isfile(path()) and os.path.getsize(path()) == SIZE


def load(progress=None):
    """Modell einmal laden und an seiner Prüfsumme erkennen"""
    from .download import fetch
    if have():
        return path()
    new = path() + ".neu"
    fetch(URL, new, "Modell zum Trennen der Stimmen", progress)
    h = hashlib.sha256()
    with open(new, "rb") as f:
        while b := f.read(1 << 20):
            h.update(b)
    if h.hexdigest() != SHA:
        os.remove(new)
        raise RuntimeError("Das geladene Modell ist nicht das erwartete. Es wurde wieder gelöscht, bitte versuche es später noch einmal.")
    os.replace(new, path())
    return path()


def _session():
    with _lock:
        if not _run:
            if not have():
                raise RuntimeError("Für das Original ohne Stimme fehlt das Modell. Es wird in der Kontrolle oder mit --calm-inserts geladen.")
            import onnxruntime as ort
            o = ort.SessionOptions()
            o.intra_op_num_threads, o.log_severity_level = max(1, min(6, (os.cpu_count() or 2) // 2)), 3
            _run.append(ort.InferenceSession(path(), o, providers=["CPUExecutionProvider"]))
        return _run[0]


def _spectrum(x):
    y = np.pad(x, N // 2, mode="reflect")
    return np.fft.rfft(np.lib.stride_tricks.sliding_window_view(y, N)[::HOP] * WIN, axis=1).T / UNIT


def _sound(X, n):
    f = np.fft.irfft(X.T * UNIT, n=N, axis=1) * WIN
    out, w = np.zeros(N + HOP * (len(f) - 1)), np.zeros(N + HOP * (len(f) - 1))
    for i, r in enumerate(f):
        out[i * HOP:i * HOP + N] += r
        w[i * HOP:i * HOP + N] += WIN ** 2
    out = (out / np.maximum(w, 1e-8))[N // 2:N // 2 + n]
    return np.concatenate([out, np.zeros(n - len(out))]) if len(out) < n else out


def _mask(X):
    """Anteil der Sprache im Spektrum, komplex"""
    m = _session().run(None, {"spectrogram": np.stack([X.real, X.imag], -1)[None].astype(np.float32)})[0][0, 0]
    return m[..., 0] + 1j * m[..., 1]


def _piece(x):
    """Ein Stück (Werte, Kanäle) ohne Stimme. In Stereo steht die Stimme fast immer in der Mitte: Eine Maske aus der Summe gilt für beide Seiten, sonst wandert
    der Rest hin und her. Bei Mehrkanal hat jeder Kanal seine eigene."""
    n, C = x.shape
    if n < N or float(np.abs(x).max(initial=0)) < 1e-4:
        return x
    one = _mask(_spectrum(x.mean(1))) if C <= 2 else None
    out = np.empty_like(x)
    for c in range(C):
        if float(np.abs(x[:, c]).max()) < 1e-4:
            out[:, c] = x[:, c]
            continue
        X = _spectrum(x[:, c])
        out[:, c] = x[:, c] - _sound(X * (_mask(X) if one is None else one), n)
    return out


def _rate(x, a, b):
    """Andere Abtastrate, über ffmpeg"""
    p = subprocess.run([ff.FFMPEG, "-v", "error", "-f", "f32le", "-ar", str(a), "-ac", str(x.shape[1]), "-i", "pipe:0", "-ar", str(b), "-f", "f32le", "pipe:1"], input=x.astype("<f4").tobytes(), capture_output=True, check=True, **ff._POPEN_KW)
    return np.frombuffer(p.stdout, np.float32).reshape(-1, x.shape[1])


def calm(x, sr=SR, progress=None):
    """Ton (Werte, Kanäle) ohne Stimme, gleich lang"""
    n = len(x)
    if sr != SR:
        y = _rate(calm(_rate(x, sr, SR), SR, progress), SR, sr)[:n]
        return np.concatenate([y, np.zeros((n - len(y), x.shape[1]), np.float32)]) if len(y) < n else y
    out, size, edge = np.empty_like(x), int(BLOCK * SR), int(EDGE * SR)
    fade = np.linspace(0, 1, edge // 2, dtype=np.float32)[:, None]
    last = None
    for a in range(0, n, size):
        if ff.CANCEL.is_set():
            raise ff.Cancelled()
        i, j = max(0, a - edge), min(n, a + size + edge)
        y = _piece(x[i:j])
        out[a:a + size] = y[a - i:a - i + size]
        if last is not None:                        # an der Naht weich vom einen Stück ins nächste
            k = min(len(fade), len(last), n - a)
            out[a:a + k] = last[:k] * (1 - fade[:k]) + out[a:a + k] * fade[:k]
        last = y[a - i + size:a - i + size + edge // 2]
        if progress:
            progress(min(1.0, (a + size) / n))
    return out


class Calm:
    """Ein Stück der Referenz ohne Stimme, lesbar wie ein Strom. Gelesen wird einmal vorwärts, mit etwas Umgebung"""

    def __init__(self, stream, start, n, sr, spare=0):
        self.a = start - spare - int(EDGE * sr)
        end, part = self.a + n + 2 * spare + 2 * int(EDGE * sr), 4 * sr                     # in Stücken, so viel fasst der Lesepuffer
        self.x = calm(np.concatenate([np.array(stream.read(i, min(part, end - i)), np.float32) for i in range(self.a, end, part)]), sr)

    def read(self, start, n):
        i = start - self.a
        y = self.x[max(0, i):max(0, i + n)]
        return y.copy() if len(y) == n else np.concatenate([np.zeros((max(0, -i), self.x.shape[1]), np.float32), y, np.zeros((max(0, n - len(y) - max(0, -i)), self.x.shape[1]), np.float32)])
