"""Raumklang für die Synchronfassung: aus dem Original in 5.1 und der angepassten Stereo-Spur eine neue 5.1-Spur bauen, ohne KI.

Beide Mischungen beruhen auf derselben Musik und denselben Geräuschen. Die vier äußeren Kanäle des Originals enthalten davon fast alles und kaum Stimmen. Je
Frequenz und Zeitstück wird gemessen, wie sie in der Stereo-Spur stecken, und dieser Anteil abgezogen. Übrig bleibt, was in den Center gehört: die Stimmen der
Synchronfassung und die Geräusche aus der Mitte. Front, Surround und Bass kommen unverändert vom Original."""
import gc
import json
import os
import subprocess
import tempfile

import numpy as np

from . import ff, projectfile as PF, translate as TR

SR, N, HOP = 48000, 4096, 1024
KEEP = 0.93             # Gedächtnis der Messung je Schritt (21 ms): rund eine Drittelsekunde. Länger folgt der Musik zu träge, kürzer greift die Stimme an
BLOCK = 512             # Schritte je Rechenstück


class _Center:
    """Rechnet Stück für Stück den Center aus. X: L, R, Ls, Rs (Zeit, 4); G: Mitte der Stereo-Spur (Zeit)"""

    def __init__(self):
        self.win = np.sqrt(np.hanning(N + 1)[:-1]).astype(np.float32)
        self.XX = np.zeros((N // 2 + 1, 4, 4), np.complex64)
        self.XG = np.zeros((N // 2 + 1, 4), np.complex64)
        self.tail = np.zeros(N, np.float32)
        self.gain = 1.0
        self.gains = []

    def run(self, X, G):
        """X[(BLOCK - 1) * HOP + N, 4], G gleich lang -> BLOCK * HOP Werte Center (um N − HOP verzögert abgeschlossen)"""
        n = (len(G) - N) // HOP + 1
        at = np.arange(n)[:, None] * HOP + np.arange(N)
        FX = np.fft.rfft(X[at] * self.win[None, :, None], axis=1).astype(np.complex64)            # [Schritt, Frequenz, 4]
        FG = np.fft.rfft(G[at] * self.win, axis=1).astype(np.complex64)
        out = np.zeros((n - 1) * HOP + N, np.float32)
        step = 16
        for i in range(0, n, step):
            x, g = FX[i:i + step], FG[i:i + step]
            k = KEEP ** len(x)
            # Stimmen stören die Messung nicht, weil sie mit den äußeren Kanälen nichts gemeinsam haben. Laute Stellen zählen dennoch weniger
            w = 1.0 / (np.abs(g) ** 2 + 1e-3 * (np.abs(x) ** 2).sum(2) + 1e-6)
            self.XX = k * self.XX + np.einsum("tfi,tfj,tf->fij", np.conj(x), x, w)
            self.XG = k * self.XG + np.einsum("tfi,tf,tf->fi", np.conj(x), g, w)
            tr = np.einsum("fii->f", self.XX).real
            A = self.XX + (0.01 * tr + 1e-6)[:, None, None] * np.eye(4, dtype=np.complex64)
            H = np.linalg.solve(A, self.XG[..., None])[..., 0]
            mag = np.abs(H)
            H *= np.minimum(1.0, 1.5 / (mag + 1e-9))                                              # mehr als das Anderthalbfache kann nicht darin stecken
            rest = g - np.einsum("tfi,fi->tf", x, H)
            rest *= np.minimum(1.0, np.abs(g) / (np.abs(rest) + 1e-9))                            # nie lauter machen als die Vorlage
            band = slice(8, 200)
            self.gains.append(float(np.median(mag[band, 0] + mag[band, 1])))
            y = np.fft.irfft(rest, N, axis=1).astype(np.float32) * self.win / 2.0
            for j, f in enumerate(y):
                a = (i + j) * HOP
                out[a:a + N] += f
        out[:N - HOP] += self.tail[:N - HOP]
        done = n * HOP
        self.tail = np.concatenate([out[done:], np.zeros(N, np.float32)])[:N]
        return out[:done]


def center(X, G, say=lambda f: None):
    """Ganzer Film im Speicher (für Proben): Center und gemessener Pegel der Vorlage"""
    c, out, need = _Center(), [], (BLOCK - 1) * HOP + N
    total = len(G)
    X, G = np.pad(X, ((N, need), (0, 0))), np.pad(G, (N, need))
    for a in range(0, total + N, BLOCK * HOP):
        out.append(c.run(X[a:a + need], G[a:a + need]))
        say(min(1.0, a / total))
    return np.concatenate(out)[N:N + total], float(np.median(c.gains))


def _pcm(path, rel, layout, out):
    cmd = ff.decode_cmd(path, rel, SR, layout=layout)
    ff.run(cmd[:cmd.index("-f")] + ["-f", "f32le", "-y", out])
    return np.memmap(out, np.float32, "r").reshape(-1, 6 if layout == "5.1" else 2)


def _tracks(info, lang):
    """(Stereo-Spur der Sprache, 5.1-Spur einer anderen Sprache)"""
    code = lambda a: TR.lang_from_tag(a["lang"])
    dub = next((a["rel"] for a in info["audio"] if code(a) == lang and a["channels"] <= 2), None)
    full = next((a["rel"] for a in info["audio"] if a["channels"] >= 6 and code(a) != lang), None)
    if dub is None:
        raise ValueError(f"Der Film hat keine Stereo-Spur in {TR.lang_name(lang)}.")
    if full is None:
        raise ValueError("Der Film hat keine 5.1-Spur im Original. Ohne sie gibt es keinen Raumklang, den man übernehmen könnte.")
    return dub, full


def _original(film, dur):
    """Wo läuft in der Synchronspur der Originalton? [(von, bis)] aus der Projektdatei, wenn es eine gibt. Dort bleibt auch der Center des Originals."""
    try:
        with open(PF.beside(film[:-4]), encoding="utf-8") as f:
            segs = json.load(f)["segs"]
    except (OSError, ValueError, KeyError):
        return []
    return [(s["a"], min(dur, s["b"])) for s in segs if s["src"] == "en" and s["b"] - s["a"] > 0.05]


def build(film, lang="de", out=None, say=lambda f, t="": None, voices=0.0):
    """voices: Stimmen um so viele dB lauter als im Original, die Musik bleibt. Neue 5.1-Spur bauen und als erste Tonspur in eine Kopie des Films schreiben, das Bild bleibt unverändert.
    Rückgabe: dict(out, less = so viel leiser ist im Center, was von den äußeren Kanälen darin steckte, in dB, quiet = Anteil des Films, in dem außen fast nichts läuft)"""
    info = ff.probe(film)
    dub, full = _tracks(info, lang)
    out = out or os.path.splitext(film)[0] + " - 5.1.mkv"
    tmp = tempfile.mkdtemp(prefix="_raum_", dir=os.path.dirname(os.path.abspath(out)))
    E = D = None
    try:
        say(0.02, "Tonspuren werden gelesen")
        E = _pcm(film, full, "5.1", os.path.join(tmp, "o.pcm"))
        say(0.1, "Tonspuren werden gelesen")
        D = _pcm(film, dub, "stereo", os.path.join(tmp, "d.pcm"))
        total, need = len(E), (BLOCK - 1) * HOP + N

        def cut(m, a, n):
            x = np.zeros((n, m.shape[1]), np.float32)
            lo, hi = max(0, a), min(len(m), a + n)
            if hi > lo:
                x[lo - a:hi - a] = m[lo:hi]
            return x
        raw = np.memmap(os.path.join(tmp, "c.pcm"), np.float32, "w+", shape=(total + (BLOCK + 8) * HOP + N,))
        c, pos, stat = _Center(), -N, []
        while pos < total:
            if ff.CANCEL.is_set():
                raise ff.Cancelled()
            X, G = cut(E, pos, need)[:, [0, 1, 4, 5]], cut(D, pos, need).mean(1)
            y = c.run(X, G)
            a = max(0, -pos)
            raw[pos + a:pos + len(y)] = y[a:]
            w = SR // 10
            k = BLOCK * HOP // w
            lev = lambda v: 10 * np.log10((v[:k * w].reshape(k, w) ** 2).mean(1) + 1e-12)
            stat.append(np.stack([lev(X[:, :2].mean(1)), lev(cut(E, pos, need)[:, 2]), lev(G), lev(y[:k * w]) if len(y) >= k * w else lev(np.pad(y, (0, k * w - len(y))))]))
            pos += BLOCK * HOP
            say(0.15 + 0.6 * min(1.0, pos / total), "Musik und Geräusche werden aus der Synchronspur herausgerechnet")
        outer, mid, was, now = np.concatenate(stat, 1)
        talk = (mid > -45) & (now > -50)
        gain = float(np.clip(10 ** (np.median(mid[talk] - now[talk]) / 20), 0.5, 4.0)) if talk.sum() > 100 else 1.4      # Stimmen so laut wie im Center des Originals
        gain *= 10 ** (voices / 20)
        only = (outer > -50) & (mid < outer - 6)                                                     # nur Musik und Geräusche: hier zeigt sich, wie gut es ging
        less = float(np.median(was[only] - now[only])) if only.sum() > 50 else None
        orig = np.zeros(total // 480 + 2, np.float32)
        for a, b in _original(film, total / SR):
            orig[int(a * 100):int(b * 100)] = 1
        orig = np.convolve(orig, np.ones(3) / 3, "same")
        new = os.path.join(tmp, "neu.mka")
        enc = subprocess.Popen([ff.FFMPEG, "-v", "error", "-y", "-f", "f32le", "-ar", str(SR), "-ac", "6", "-channel_layout", "5.1", "-i", "pipe:0", "-c:a", "ac3", "-b:a", "640k", new], stdin=subprocess.PIPE, stderr=subprocess.DEVNULL,
                               **ff._POPEN_KW)
        for a in range(0, total, 20 * SR):
            if ff.CANCEL.is_set():
                ff.kill(enc)
                raise ff.Cancelled()
            y = np.array(E[a:a + 20 * SR])
            mix = np.interp(np.arange(a, a + len(y)) / 480, np.arange(len(orig)), orig).astype(np.float32)
            y[:, 2] = mix * y[:, 2] + (1 - mix) * np.clip(raw[a:a + len(y)] * gain, -1, 1)
            enc.stdin.write(y.astype("<f4").tobytes())
            say(0.75 + 0.15 * a / total, "5.1-Spur wird geschrieben")
        enc.stdin.close()
        if enc.wait():
            raise RuntimeError("Die 5.1-Spur ließ sich nicht schreiben.")
        name = TR.lang_name(lang)
        cmd = [ff.FFMPEG, "-v", "error", "-nostdin", "-y", "-i", film, "-i", new, "-map", "0:V?", "-map", "1:a", "-map", "0:a", "-map", "0:s?", "-map", "0:t?", "-c", "copy", "-map_chapters", "0", "-metadata:s:a:0", f"language={TR.iso3(lang)}",
               "-metadata:s:a:0", f"title={name} 5.1 (aus Stereo und Original)", "-disposition:a:0", "default"]
        for k in range(len(info["audio"])):
            cmd += [f"-disposition:a:{k + 1}", "0"]
        say(0.92, "Film wird geschrieben")
        ff.run(cmd + ["-default_mode", "infer_no_subs", out])
    finally:
        E = D = raw = None
        gc.collect()
        ff.remove_tree(tmp)
    say(1.0, "Fertig")
    return dict(out=out, less=less, quiet=float((outer < -55).mean()))


def told(r):
    t = "Neue Tonspur in 5.1: vorne, hinten und Bass vom Original, die Stimmen in der Mitte. "
    if r["quiet"] > 0.7:
        return t + "In diesem Film läuft außen fast nichts, der Unterschied wird klein sein."
    if r["less"] is None:
        return t + "Wie sauber die Musik aus der Mitte verschwunden ist, ließ sich nicht messen. Bitte hineinhören."
    return t + (f"Musik und Geräusche sind in der Mitte um {r['less']:.0f} dB leiser geworden. " + ("Das klingt sauber." if r["less"] >= 8 else "Das ist wenig: Beide Mischungen sind verschieden, bitte hineinhören."))
