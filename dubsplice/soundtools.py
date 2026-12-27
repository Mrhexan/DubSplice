"""Werkzeuge für eine einzelne Tonspur, nach demselben Muster wie filetools.py: Aussetzer, Pegelsprünge, defekter Kanal, S-Laute, Nachtmodus, Echo, eigenes Störgeräusch.

Die Spur liegt beim Rechnen in einer Datei, nicht im Speicher. Keines der Werkzeuge verschiebt den Ton. Nichts wird geschrieben, wenn nichts zu tun ist."""
import gc
import os
import tempfile

import numpy as np

from . import ff, filetools as FT, soundfix as SX, translate as TR

BLOCK = 30              # s je Rechenstück


# ---------------------------------------------------------------------------- Rahmen
def _raw(path, rel, a, out, pre=(), flt=()):
    ff.run([ff.FFMPEG, "-v", "error", "-nostdin", "-y", "-i", path, "-map", f"0:a:{rel}", "-vn", "-sn", "-dn", *(["-af", ",".join([*pre, *flt])] if pre or flt else []), "-ac", str(a["channels"]), "-ar", str(a["sample_rate"]), "-f", "f32le", out])
    n = os.path.getsize(out) // (4 * a["channels"])
    if not n:
        raise FT.ToolError("Diese Tonspur ist leer.")
    return np.memmap(out, np.float32, "r+", shape=(n, a["channels"]))


def _edit(path, q, say, name, work, title="aufgefrischt", keep=True):
    """work(x, sr, say) ändert x an Ort und Stelle. Rückgabe von work: (Text, Einzelheiten, geändert?)"""
    from . import refresh as RSH
    info = ff.probe(path)
    a = FT._track(info, q.get("track"))
    with tempfile.TemporaryDirectory(prefix="_ton_", dir=os.path.dirname(os.path.abspath(path))) as td:
        say(0.02, "Tonspur wird gelesen")
        x = _raw(path, a["rel"], a, os.path.join(td, "x.raw"), tuple(ff.gap_filter(path, a["rel"])))
        fail = None
        try:
            text, lines, done = work(x, a["sample_rate"], lambda f, t="": say(0.1 + 0.6 * f, t))
        except BaseException as e:                      # die Fehlerspur hält den Ton offen: Windows könnte die Zwischendatei dann nicht löschen
            fail = e.with_traceback(None)
            fail.__context__ = None
        if fail is not None:
            del x
            gc.collect()
            raise fail
        if not done or q.get("look"):
            del x
            return dict(text=text, out=None, lines=lines)
        x.flush()
        del x
        src = ["-f", "f32le", "-ar", str(a["sample_rate"]), "-ac", str(a["channels"]), "-i", os.path.join(td, "x.raw")]
        if not info["video"]:
            out = FT._make([*src, "-c:a", "flac", "-sample_fmt", "s32"], FT.beside(path, name, ".flac"), info["duration"], lambda f, t="": say(0.7 + 0.3 * f, t), "Datei wird geschrieben")
        else:
            new = FT._make([*src, *RSH._codec(a)], os.path.join(td, "neu.mka"), info["duration"], lambda f, t="": say(0.7 + 0.15 * f, t), "Datei wird geschrieben")
            lang = TR.lang_from_tag(a["lang"])
            out = FT._with_track(path, info, new, FT.beside(path, name, ".mkv"), lang, ((a["title"] or (TR.lang_name(lang) if lang else "")) + f" ({title})").strip(), lambda f, t="": say(0.85 + 0.15 * f, t), None, a["start_time"] - info["start_time"])
    return dict(text=text, out=out, lines=lines)


def _levels(x, sr, hz=100):
    """Lautester Wert je 1/hz s über alle Kanäle"""
    n, out = sr // hz, []
    for i in range(0, len(x) // n * n, n * hz * BLOCK):
        y = np.abs(np.asarray(x[i:i + n * hz * BLOCK]))
        out.append(y[:len(y) // n * n].reshape(-1, n * x.shape[1]).max(1))
    return np.concatenate(out) if out else np.zeros(0, np.float32)


def _runs(m):
    e = np.flatnonzero(np.diff(np.concatenate([[0], np.asarray(m).astype(np.int8), [0]])))
    return list(zip(e[::2], e[1::2]))


_t = lambda s: ff.fmt_time(s, ms=False)


# ---------------------------------------------------------------------------- Aussetzer
def patch(path, q, say):
    """Kurze Löcher schließen: Der Ton davor und danach wird mit Überblendung hineingezogen, ohne ein Stück zu wiederholen"""
    def work(x, sr, say_):
        say_(0.1, "Aussetzer werden gesucht")
        n = sr // 500                           # 2 ms
        v = np.concatenate([np.abs(np.asarray(x[i:i + n * 5000]))[:len(x[i:i + n * 5000]) // n * n].reshape(-1, n * x.shape[1]).max(1) for i in range(0, len(x) // n * n, n * 5000)])
        holes = []
        for a, b in _runs(v < 2e-5):
            left, right = v[max(0, a - 50):max(0, a - 1)], v[b + 1:b + 50]
            if 3 <= b - a <= 100 and len(left) and len(right) and min(left.max(), right.max()) > 0.006 and left[-8:].max(initial=0) > 0.003:      # 6 bis 200 ms, mitten im Ton
                holes.append((a * n, b * n))
        for u, w in holes:
            g, f = w - u, min(w - u, int(0.03 * sr))
            # Auf jeder Seite wird ein Stück von dreifacher Länge der halben Lücke so gedehnt, dass es bis zur Mitte reicht
            half, src = (g + f) // 2, 3 * ((g + f) // 2)
            if u - src < 0 or w + src > len(x):
                continue
            L, R = np.array(x[u - src:u]), np.array(x[w:w + src])
            l2, r2 = _stretch(L, src + half, sr), _stretch(R, src + half, sr)
            piece = np.zeros((2 * src + g, x.shape[1]), np.float32)
            piece[:src + half] += l2 * _fade(src + half, f)[:, None]
            piece[-(src + half):] += r2 * _fade(src + half, f)[::-1][:, None]
            x[u - src:w + src] = piece
        secs = sum(w - u for u, w in holes) / sr
        return (f"{len(holes)} Aussetzer geschlossen, zusammen {secs:.1f} s.".replace(".", ",", 1) if holes else "Keine Aussetzer gefunden.", [f"{_t(u / sr)}, {(w - u) * 1000 // sr} ms" for u, w in holes[:60]], bool(holes))
    return _edit(path, q, say, "ohne Aussetzer", work)


def _fade(n, f):
    y = np.ones(n, np.float32)
    y[n - f:] = np.cos(np.linspace(0, np.pi / 2, f)) ** 2
    return y


def _stretch(x, n, sr):
    """x auf n Werte dehnen, Tonhöhe bleibt (WSOLA mit Fenstern von 12 ms). Anfang und Ende bleiben, wie sie sind"""
    w = int(0.012 * sr) // 2 * 2
    h, reach = w // 2, w // 3
    if len(x) < 3 * w:
        i = np.linspace(0, len(x) - 1, n)
        return np.stack([np.interp(i, np.arange(len(x)), x[:, c]) for c in range(x.shape[1])], 1).astype(np.float32)
    win = np.hanning(w + 1)[:w].astype(np.float32)[:, None]
    out, norm = np.zeros((n + w, x.shape[1]), np.float32), np.zeros((n + w, 1), np.float32)
    mono, last = x.mean(1), None
    for at in range(0, n, h):
        want = at * (len(x) - w) / max(1, n - w)
        k = int(min(want, len(x) - w))
        if last is not None and last + h + w <= len(x):
            lo, hi = max(0, k - reach), min(len(x) - w, k + reach)
            tpl = mono[last + h:last + h + w]
            c = [float(np.dot(mono[j:j + w], tpl)) / (float(np.linalg.norm(mono[j:j + w])) + 1e-6) for j in range(lo, hi + 1, 4)]
            k = lo + 4 * int(np.argmax(c)) if c else k
        out[at:at + w] += x[k:k + w] * win
        norm[at:at + w] += win
        last = k
    out = out[:n] / np.maximum(norm[:n], 1e-3)
    out[:h], out[n - h:] = x[:h], x[-h:]
    return out


# ---------------------------------------------------------------------------- Pegel
def even(path, q, say):
    """Dauerhafte Pegelwechsel mitten im Film ausgleichen. Kurze laute oder leise Szenen bleiben, wie sie sind"""
    def work(x, sr, say_):
        say_(0.1, "Lautstärke wird gemessen")
        v = 20 * np.log10(_levels(x, sr, 10) + 1e-6)
        W = 1200                                # zwei Minuten
        if len(v) < 3 * W:
            return "Der Film ist zu kurz, um Pegelwechsel zu erkennen.", [], False
        top = np.array([np.percentile(y, 85) if len(y := v[max(0, i - W // 2):i + W // 2][v[max(0, i - W // 2):i + W // 2] > -50]) > 60 else np.nan for i in range(0, len(v), 100)])
        ok = np.isfinite(top)
        if ok.sum() < 5:
            return "Diese Spur ist fast überall still.", [], False
        top = np.interp(np.arange(len(top)), np.flatnonzero(ok), top[ok])
        mid = float(np.median(top))
        need = mid - top
        need = np.where(np.abs(need) > 4, np.clip(need - np.sign(need) * 1.5, -10, 10), 0.0)
        for a, b in _runs(need != 0):           # weniger als 90 s: eine Szene, kein Fehler
            if b - a < 9:
                need[a:b] = 0
        if not need.any():
            return "Die Lautstärke bleibt über den ganzen Film gleichmäßig.", [], False
        k = np.ones(3) / 3
        g = np.convolve(np.pad(need, 1, mode="edge"), k, "valid")
        peak = 0.0
        for i in range(0, len(x), sr * BLOCK):
            j = min(len(x), i + sr * BLOCK)
            y = np.array(x[i:j]) * (10 ** (np.interp(np.arange(i, j) / sr / 10, np.arange(len(g)), g) / 20)).astype(np.float32)[:, None]
            m = np.abs(y).max(1)
            hot = m > 0.97                      # was dabei zu laut würde, wird weich begrenzt
            if hot.any():
                y[hot] *= ((0.9 + 0.09 * np.tanh((m[hot] - 0.9) / 0.09)) / m[hot])[:, None]
            x[i:j] = y
            peak = max(peak, float(m.max()))
            say_(0.3 + 0.7 * i / len(x), "Lautstärke wird angeglichen")
        return "Lautstärke angeglichen.", [f"{_t(a * 10)} bis {_t(b * 10)}: {need[a:b].mean():+.0f} dB" for a, b in _runs(need != 0)], True
    return _edit(path, q, say, "gleichmäßig", work)


# ---------------------------------------------------------------------------- Kanal
def channel(path, q, say):
    """Einen defekten Kanal durch den sauberen ersetzen"""
    if FT._track(ff.probe(path), q.get("track"))["channels"] != 2:
        raise FT.ToolError("Das geht nur bei einer Stereo-Spur.")

    def work(x, sr, say_):
        say_(0.1, "Beide Kanäle werden verglichen")
        bad = [0.0, 0.0]
        for i in range(0, len(x) - sr, sr * BLOCK):
            y = np.asarray(x[i:i + sr * BLOCK])
            d = np.abs(np.diff(y, 2, axis=0))
            typ = np.median(d, axis=0) + 1e-6
            quiet = np.sqrt((y ** 2).mean(0)) + 1e-7
            for c in (0, 1):
                bad[c] += float((d[:, c] > 40 * typ[c]).sum()) + (sr if quiet[c] < 0.05 * quiet[1 - c] else 0)
        side = {"left": 0, "right": 1}.get(q.get("good"))
        names = ("links", "rechts")
        lines = [f"Störungen {names[c]}: {bad[c] / (len(x) / sr / 60):.0f} je Minute" for c in (0, 1)]
        if side is None:
            if max(bad) < 4 * min(bad) + 20 * len(x) / sr / 60:
                return "Beide Kanäle sind ähnlich gut, hier ist nichts zu ersetzen.", lines, False
            side = int(bad[0] > bad[1])
        x[:, 1 - side] = x[:, side]
        return f"Der Kanal {names[1 - side]} ist jetzt eine Kopie von {names[side]}.", lines, True
    return _edit(path, q, say, "Kanal ersetzt", work)


# ---------------------------------------------------------------------------- Frequenzen
def _stft(x, sr, fn, say_, what, nfft=2048):
    """fn(Betragsspektrum (Frames, Bins), Bins in Hz) -> Verstärkung. In Blöcken mit Überlappung, ohne Verzögerung"""
    hop, win = nfft // 4, np.sqrt(np.hanning(nfft + 1)[:-1]).astype(np.float32)
    f = np.fft.rfftfreq(nfft, 1 / sr)
    B, E, tail = sr * BLOCK // hop * hop, 8 * nfft, {}
    for i in range(0, len(x), B):
        lo, hi = max(0, i - E), min(len(x), i + B + E)
        y = np.array(x[lo:hi])
        if i:                                   # links davon steht schon Bearbeitetes: das Original des Randes wurde aufgehoben
            y[:i - lo] = tail["left"]
        keep = np.array(x[min(len(x), i + B) - E if i + B - E > 0 else 0:min(len(x), i + B)])
        pad = np.pad(y, ((nfft, nfft + (-len(y)) % hop), (0, 0)))
        idx = np.arange(0, len(pad) - nfft + 1, hop)[:, None] + np.arange(nfft)[None]
        F = np.stack([np.fft.rfft(pad[idx, c] * win, axis=1) for c in range(x.shape[1])])
        G = fn(np.sqrt((np.abs(F) ** 2).mean(0)), f)
        out = np.zeros_like(pad)
        for c in range(x.shape[1]):
            z = np.fft.irfft(F[c] * G, nfft, axis=1) * win / 2
            for k, a in enumerate(idx[:, 0]):
                out[a:a + nfft, c] += z[k]
        out = out[nfft:nfft + len(y)]
        x[i:min(len(x), i + B)] = out[i - lo:i - lo + min(B, len(x) - i)]
        tail["left"] = keep[-E:]
        say_(min(1.0, (i + B) / len(x)), what)
        if ff.CANCEL.is_set():
            raise ff.Cancelled()


def deess(path, q, say):
    """Scharfe S-Laute zähmen: Nur wo die Höhen für einen Augenblick weit über den Mitten stehen, werden sie leiser"""
    limit = {"light": 0.0, "strong": -5.0}.get(q.get("level") or "light", 0.0)
    seen = [0, 0]

    def gain(S, f):
        hi, mid = (f > 4500) & (f < 11000), (f > 400) & (f < 3000)
        H, M = 10 * np.log10((S[:, hi] ** 2).sum(1) + 1e-9), 10 * np.log10((S[:, mid] ** 2).sum(1) + 1e-9)
        cut = np.clip(0.7 * (H - M - limit), 0, 12) * (H > 10 * np.log10(len(f)) - 40)
        cut = np.convolve(np.pad(cut, 1, mode="edge"), [0.25, 0.5, 0.25], "valid")
        seen[0] += int((cut > 2).sum())
        seen[1] += len(cut)
        shape = np.clip((f - 3500) / 1000, 0, 1) * np.clip((13000 - f) / 2000, 0, 1)
        return 10 ** (-cut[:, None] * shape[None] / 20)

    def work(x, sr, say_):
        _stft(x, sr, gain, say_, "S-Laute werden gezähmt")
        share = 100 * seen[0] / max(1, seen[1])
        return (f"S-Laute gezähmt, auf {share:.1f} % der Zeit.".replace(".", ",", 1), [], True) if share >= 0.05 else ("In dieser Spur zischt nichts.", [], False)
    return _edit(path, q, say, "S-Laute", work)


def template(path, q, say):
    """Ein Störgeräusch mindern, das an einer Stelle allein zu hören ist"""
    a, b = FT._time(q.get("start"), "Beginn"), FT._time(q.get("end"), "Ende")
    if not 0.3 <= b - a <= 60:
        raise FT.ToolError("Die Stelle mit dem Geräusch muss zwischen 0,3 und 60 Sekunden lang sein.")
    depth = {"light": 9.0, "strong": 20.0}.get(q.get("level") or "light", 9.0)

    def work(x, sr, say_):
        y = np.array(x[int(a * sr):int(b * sr)])
        n = 4096
        if len(y) < 2 * n:
            raise FT.ToolError("Die Stelle liegt außerhalb des Films.")
        w = np.hanning(n + 1)[:-1]
        P = np.mean([np.abs(np.fft.rfft(y[i:i + n] * np.sqrt(w)[:, None], axis=0)) ** 2 for i in range(0, len(y) - n, n // 2)], axis=0).mean(1)
        if P.max() < 1e-6:
            raise FT.ToolError("An dieser Stelle ist es still, dort gibt es kein Geräusch zu lernen.")
        P = np.convolve(np.pad(P, 1, mode="edge"), np.ones(3) / 3, "valid") * 1.5
        low = 10 ** (-depth / 20)

        def gain(S, f):
            g = np.sqrt(np.clip(1 - 1.5 * P[None] / (S ** 2 + 1e-12), 0, 1))
            g = low + (1 - low) * g
            k = np.ones(5) / 5
            g = np.stack([np.convolve(np.pad(r, 2, mode="edge"), k, "valid") for r in g])
            return (np.concatenate([g[:1], g[:-1]]) + 2 * g + np.concatenate([g[1:], g[-1:]])) / 4
        _stft(x, sr, gain, say_, "Geräusch wird gemindert", n)
        return f"Das Geräusch von {_t(a)} ist im ganzen Film um bis zu {depth:.0f} dB leiser.", [], True
    return _edit(path, q, say, "ohne Geräusch", work)


# ---------------------------------------------------------------------------- Echo
def find_echo(x, sr):
    """Läuft die Spur um einen festen Abstand noch einmal leiser mit? (Abstand in Werten, Stärke) oder None. Musik und Räume haben kein so scharfes, überall gleiches Echo"""
    n, got = 1 << 17, []
    lo, hi = int(0.012 * sr), int(0.6 * sr)
    for i in np.linspace(0, max(0, len(x) - n), 40).astype(int):
        y = np.asarray(x[i:i + n]).mean(1)
        if len(y) < n or np.sqrt((y ** 2).mean()) < 1e-3:
            continue
        S = np.abs(np.fft.rfft(y * np.hanning(n), 2 * n)) ** 2
        flat = S / (np.convolve(np.pad(S, 200, mode="edge"), np.ones(401) / 401, "valid") + 1e-9)          # nur die feine Struktur: ein Echo ist ein Kamm
        c = np.fft.irfft(flat)[:hi + 1]
        c = c / c[0]
        k = lo + int(np.argmax(c[lo:hi]))
        got.append((k, float(c[k]), float(np.std(c[lo:hi]))))
    if len(got) < 6:
        return None
    ks = np.array([k for k, *_ in got])
    best = int(np.median(ks))
    near = [(k, v, s) for k, v, s in got if abs(k - best) <= 2]
    if len(near) < 0.7 * len(got) or np.median([v / s for _, v, s in near]) < 8:
        return None
    r = float(np.median([v for _, v, _ in near]))
    return best, min(0.95, (1 - np.sqrt(max(0.0, 1 - 4 * min(r, 0.499) ** 2))) / (2 * max(r, 1e-6)))


def echo(path, q, say):
    """Ein gleichbleibendes Echo herausrechnen, wie es entsteht, wenn dieselbe Spur leicht versetzt doppelt liegt"""
    def work(x, sr, say_):
        say_(0.1, "Echo wird gesucht")
        got = find_echo(x, sr)
        if not got:
            return "Diese Spur läuft nicht mit festem Abstand doppelt.", [], False
        d, g = got
        for i in range(d, len(x), d):           # y[n] = x[n] − g·y[n−d], stückweise so lang wie der Abstand
            j = min(len(x), i + d)
            x[i:j] -= g * x[i - d:i - d + (j - i)]
            if not i // d % 2000:
                say_(0.2 + 0.8 * i / len(x), "Echo wird herausgerechnet")
        return f"Echo mit {1000 * d / sr:.0f} ms Abstand herausgerechnet, es war {-20 * np.log10(g):.0f} dB leiser als der Ton.", [], True
    return _edit(path, q, say, "ohne Echo", work)


# ---------------------------------------------------------------------------- Nachtmodus
def night(path, q, say):
    """Zusätzliche Tonspur: Stimmen verständlich, laute Stellen zurückgenommen"""
    info = ff.probe(path)
    a = FT._track(info, q.get("track"))
    if not info["video"]:
        raise FT.ToolError("Die Datei hat kein Bild.")
    mix = {6: "pan=stereo|FL=0.9*FC+0.45*FL+0.3*BL|FR=0.9*FC+0.45*FR+0.3*BR,", 8: "pan=stereo|FL=0.9*FC+0.45*FL+0.3*SL|FR=0.9*FC+0.45*FR+0.3*SR,"}.get(a["channels"], "")
    flt = ",".join([*ff.gap_filter(path, a["rel"]), mix + "highpass=f=80,acompressor=threshold=-32dB:ratio=4:attack=8:release=350:makeup=4:knee=8,equalizer=f=2600:t=q:w=1:g=2.5,loudnorm=I=-20:LRA=6:TP=-2"])
    with tempfile.TemporaryDirectory(prefix="_ton_", dir=os.path.dirname(os.path.abspath(path))) as td:
        new = FT._make(["-i", path, "-map", f"0:a:{a['rel']}", "-vn", "-af", flt, "-ar", "48000", "-c:a", "ac3", "-b:a", "224k", *(["-ac", "2"] if a["channels"] > 2 else [])], os.path.join(td, "neu.mka"), info["duration"], lambda f, t="": say(0.7 * f, t), "Nachtmodus wird gerechnet")
        lang = TR.lang_from_tag(a["lang"])
        keep = [x["rel"] for x in info["audio"]]
        out = FT.beside(path, "mit Nachtmodus", ".mkv")
        n = len(keep)
        cmd = ["-i", path, "-itsoffset", f"{a['start_time'] - info['start_time']:.6f}", "-i", new, "-map", "0:V?", "-map", "0:a", "-map", "1:a:0", "-map", "0:s?", "-map", "0:t?", "-c", "copy", *FT._subs(info), *FT.KEEP, f"-metadata:s:a:{n}", f"language={TR.iso3(lang) if lang else 'und'}", f"-metadata:s:a:{n}", "title=" + " ".join(filter(None, (TR.lang_name(lang) if lang else "", "Nachtmodus"))), f"-disposition:a:{n}", "0"]
        FT._make(cmd, out, info["duration"], lambda f, t="": say(0.7 + 0.3 * f, t), "Film wird geschrieben", 0.9 * info["duration"])
    return dict(text="Nachtmodus steht als letzte Tonspur in der Datei. Welche von selbst läuft, bleibt gleich.", out=out)


# ---------------------------------------------------------------------------- Messen
def _line(path, rel, dur):
    """Zeilenton genau messen: (Hz, Norm, Verhältnis zum Sollwert, Schwankung in Prozent) oder None"""
    P = SX._pieces(path, rel, dur)
    got = SX.whistles(P, 48000)
    if not any(abs(f / (hz * k) - 1) < 0.012 for f, *_ in got for hz, _ in SX.LINE for k in (1.0, 1 / SX.FILM, SX.FILM)):
        # Leiert das Band, wandert der Ton zu weit für die gewöhnliche Suche: hier Viertelsekunde für Viertelsekunde rund um die bekannten Werte
        F = [np.abs(np.fft.rfft(x[i:i + 12000] * np.hanning(12000))) for x in P for i in range(0, len(x) - 12000, 12000)]
        best = []
        for hz, _ in SX.LINE if len(F) >= 40 else ():
            for k in (1.0, 1 / SX.FILM, SX.FILM):
                lo, hi = int(hz * k * 0.99 / 4), int(hz * k * 1.01 / 4)
                pk = [(lo + int(s[lo:hi].argmax()), s[lo:hi].max() / (np.median(s[lo - 60:hi + 60]) + 1e-12)) for s in F]
                if np.mean([v > 8 for _, v in pk]) > 0.8:
                    at = float(np.median([p for p, _ in pk])) * 4
                    best.append((abs(at / (hz * k) - 1), at))
        got = [(min(best)[1], 0, 0)] if best else []
    for f, _, _ in got:
        for hz, norm in SX.LINE:
            for k in (1.0, 1 / SX.FILM, SX.FILM):
                if abs(f / (hz * k) - 1) < 0.012:
                    fine = []
                    for x in P:
                        for i in range(0, len(x) - 24000, 12000):
                            y = x[i:i + 24000] * np.hanning(24000)
                            S = np.abs(np.fft.rfft(y, 1 << 18))
                            b = 48000 / (1 << 18)
                            lo, hi = int(f * 0.985 / b), int(f * 1.015 / b)
                            p = lo + int(S[lo:hi].argmax())
                            if S[p] > 6 * np.median(S[lo:hi]):
                                fine.append(p * b)
                    if len(fine) < 20:
                        return None
                    m = float(np.median(fine))
                    return m, norm, m / (hz * k), 100 * float(np.percentile(np.abs(np.array(fine) / m - 1), 84)), k
    return None


def tuning(pieces, sr):
    """Wie weit liegt die Musik neben der üblichen Stimmung (a = 440 Hz)? Cent von −50 bis 50 und wie eindeutig das ist (0 bis 1), oder None"""
    H = np.zeros(100)
    for x in pieces:
        n = 1 << 15
        for i in range(0, len(x) - n, n // 2):
            S = np.abs(np.fft.rfft(x[i:i + n] * np.hanning(n)))
            f = np.fft.rfftfreq(n, 1 / sr)
            lo, hi = np.searchsorted(f, [220, 1800])
            s = S[lo:hi]
            pk = np.flatnonzero((s[1:-1] > s[:-2]) & (s[1:-1] >= s[2:]) & (s[1:-1] > 30 * np.median(s))) + 1
            for p in pk:
                a, b, c = np.log(s[p - 1:p + 2] + 1e-12)
                fr = f[lo + p] + (0.5 * (a - c) / (a - 2 * b + c) if a - 2 * b + c else 0) * (f[1] - f[0])
                H[int(round(1200 * np.log2(fr / 440))) % 100] += 1
    if H.sum() < 100:
        return None
    z = (H * np.exp(2j * np.pi * np.arange(100) / 100)).sum() / H.sum()
    c = np.angle(z) / (2 * np.pi) * 100
    return float(c), float(abs(z))


def speed(path, q, say):
    """Was verraten Zeilenton und Stimmung über Tempo und Gleichlauf dieser Spur?"""
    info = ff.probe(path)
    a = FT._track(info, q.get("track"))
    say(0.1, "Tempo und Gleichlauf werden gemessen")
    r, lines = _line(path, a["rel"], info["duration"]), []
    if r:
        f, norm, k, wow, _ = r
        lines += [f"Zeilenton bei {f:.1f} Hz, die Aufnahme lief über {norm}.".replace(".", ",", 1), f"Tempo: {(k - 1) * 100:+.2f} % neben dem Sollwert.".replace(".", ",", 1) if abs(k - 1) > 0.0004 else "Tempo: genau richtig.",
                  f"Gleichlauf: schwankt um {wow:.2f} %.".replace(".", ",", 1), "Der Ton entsteht oft erst beim Überspielen. Dann sagt er nur etwas über das Überspielen, nicht über das Band davor."]
    say(0.6, "Stimmung der Musik wird gemessen")
    t = tuning([x[::3] for x in SX._pieces(path, a["rel"], info["duration"])], 16000)
    if t and t[1] > 0.25:
        c = t[0]
        lines.append(f"Die Musik liegt {c:+.0f} Cent neben der üblichen Stimmung." + (" Das passt zu einem Film, der von 24 auf 25 Bilder beschleunigt wurde und deshalb etwas zu hoch klingt." if -42 < c < -18 else " Das passt zu einer Aufnahme, die von 25 auf 24 Bilder verlangsamt wurde und deshalb etwas zu tief klingt." if 18 < c < 42 else " Das ist normal." if abs(c) <= 12 else ""))
    if not lines:
        return dict(text="Diese Spur verrät weder einen Zeilenton noch genug Musik, um Tempo und Tonhöhe zu beurteilen.", out=None)
    fix = q.get("fix") and r and 0.0004 < abs(r[2] - 1) < 0.03
    if not fix:
        return dict(text="Gemessen an der Spur selbst, ohne Vergleich. Das sind Hinweise, kein Beweis.", out=None, lines=lines)
    if info["video"]:
        raise FT.ToolError("In einem Film würde der Ton danach nicht mehr zum Bild passen. Zieh die Tonspur zuerst heraus und berichtige die einzelne Datei.")
    out = FT._make(["-i", path, "-map", f"0:a:{a['rel']}", "-af", f"asetrate={round(a['sample_rate'] / r[2])},aresample={a['sample_rate']}", "-c:a", "flac"], FT.beside(path, "Tempo berichtigt", ".flac"), info["duration"], say, "Datei wird geschrieben")
    return dict(text="Tempo berichtigt.", out=out, lines=lines)


def wobble(mono, sr, f0):
    """Tempo Augenblick für Augenblick am Zeilenton: 50 Werte je Sekunde um 1,0. Wo der Ton zu schwach ist, bleibt es bei 1"""
    hz = 400                                    # so oft wird die Drehung gemessen: bis 1,2 % Schwankung bleibt sie eindeutig
    n = sr // hz
    m = len(mono) // n // 8 * 8
    z = np.zeros(m, np.complex128)
    for i in range(0, m, 40000):
        k = np.arange(i * n, min(m, i + 40000) * n)
        z[i:i + len(k) // n] = (mono[k] * np.exp(-2j * np.pi * f0 * k / sr)).reshape(-1, n).mean(1)
    w = np.hanning(63)
    w /= w.sum()
    turn = np.concatenate([[0], z[1:] * np.conj(z[:-1])])
    step = np.convolve(turn, w, "same")         # gemittelte Drehung von Wert zu Wert: unempfindlich gegen Rauschen
    sure = np.abs(step) / (np.convolve(np.abs(turn), w, "same") + 1e-15)
    r = np.where((sure > 0.4) & (np.abs(np.angle(step)) < 2.9), np.angle(step) / (2 * np.pi) * hz / f0, 0.0)
    r = r.reshape(-1, 8).mean(1)
    # Gegenprobe: zwei Messungen aus verschiedenen Augenblicken. Zeigen sie nicht dasselbe, ist es Rauschen, und danach zu glätten machte das Leiern erst
    half = [np.angle(np.convolve(turn[a::4], np.hanning(17), "same")) for a in (1, 3)]
    half = [h - np.convolve(np.pad(h, 500, mode="reflect"), np.ones(1001) / 1001, "valid") for h in half]
    n_ = min(map(len, half))
    same = float(np.corrcoef(half[0][:n_], half[1][:n_])[0, 1]) if n_ > 200 and min(h.std() for h in half) > 1e-9 else 0.0
    k = 500                                     # das langsame Mittel über zehn Sekunden bleibt: So wandert der Ton nie vom Bild weg
    c = np.cumsum(np.concatenate([[0.0], np.pad(r, k // 2, mode="reflect")]))
    return 1 + r - (c[k:] - c[:-k])[:len(r)] / k, same


def steady(path, q, say):
    """Leiern glätten, auch in Dialogen: Der Zeilenton alter Fernsehtechnik schwankt mit und zeigt, wie das Band lief"""
    info = ff.probe(path)
    a = FT._track(info, q.get("track"))
    if a["sample_rate"] < 44100:
        raise FT.ToolError("Diese Tonspur hat zu wenig Höhen, der Zeilenton ist darin nicht zu hören.")
    say(0.02, "Zeilenton wird gesucht")
    got = _line(path, a["rel"], info["duration"])
    if not got:
        return dict(text="In dieser Spur ist kein Zeilenton zu hören. Mit gemeinsamer Musik geht es beim Anpassen über „Leiernden Ton glätten“.", out=None)

    def work(x, sr, say_):
        say_(0.1, "Gleichlauf wird gemessen")
        r, same = wobble(np.asarray(x).mean(1), sr, got[0])
        size = 100 * float(np.percentile(np.abs(r - 1), 90))
        said = f"{size:.2f} %".replace(".", ",")
        if size >= 0.06 and same < 0.8:
            return "Der Zeilenton ist zu schwach oder kam erst nach dem Band dazu, daran lässt sich das Leiern nicht sicher messen.", [f"Übereinstimmung zweier Messungen: {100 * max(0, same):.0f} %"], False
        if size < 0.06:
            return f"Das Band lief gleichmäßig, die Schwankung liegt bei {said}.", [], False
        pos = np.concatenate([[0.0], np.cumsum(1 / r)]) / 50 * sr          # diese Stelle der Quelle gehört an jede Fünfzigstelsekunde
        pos -= np.linspace(0, pos[-1] - len(r) / 50 * sr, len(pos))
        src = np.array(x)
        for i in range(0, len(x), sr * BLOCK):
            t = np.arange(i, min(len(x), i + sr * BLOCK))
            p = np.clip(np.interp(t / sr * 50, np.arange(len(pos)), pos), 1, len(x) - 3)
            k = p.astype(int)
            f = (p - k)[:, None].astype(np.float32)
            y0, y1, y2, y3 = src[k - 1], src[k], src[k + 1], src[k + 2]
            x[i:i + len(t)] = y1 + 0.5 * f * (y2 - y0 + f * (2 * y0 - 5 * y1 + 4 * y2 - y3 + f * (3 * (y1 - y2) + y3 - y0)))
            say_(0.3 + 0.7 * i / len(x), "Leiern wird geglättet")
        return f"Leiern geglättet, das Tempo schwankte um {said}.", [], True
    return _edit(path, q, say, "ohne Leiern", work)


def room(path, q, say):
    """Tote Stille zwischen Sätzen mit dem leisen Raumton der Aufnahme füllen, damit das Rauschen nicht ständig ein- und ausgeht"""
    def work(x, sr, say_):
        say_(0.1, "Raumton wird gesucht")
        n = sr // 20
        m = len(x) // n
        lev = np.concatenate([np.sqrt((np.asarray(x[i * n:min(m, i + 2000) * n]).reshape(-1, n * x.shape[1]) ** 2).mean(1)) for i in range(0, m, 2000)])
        db = 20 * np.log10(lev + 1e-7)
        live = db[db > -85]
        if len(live) < 200:
            return "Diese Spur ist fast überall still.", [], False
        floor = float(np.percentile(live, 5))
        holes = [(u, w) for u, w in _runs(db < min(floor - 8, -75)) if 3 <= w - u <= 1200]         # 0,15 s bis eine Minute
        if floor < -78 or not holes:
            return "Der Hintergrund bleibt gleichmäßig, hier gibt es keine Löcher.", [], False
        k = 4096
        quiet = [i for i in np.flatnonzero(np.abs(db - floor) < 3) if i * n + k < len(x)][:400]
        if len(quiet) < 10:
            return "In dieser Spur gibt es keine ruhige Stelle, von der sich der Raumton lernen ließe.", [], False
        w = np.hanning(k + 1)[:-1]
        P = np.sqrt(np.mean([np.abs(np.fft.rfft(np.asarray(x[i * n:i * n + k]).mean(1) * w)) ** 2 for i in quiet], axis=0))
        rng, f = np.random.default_rng(1), n // 2
        for u, v in holes:
            a, b = u * n, v * n
            size = b - a + 2 * k
            z = np.zeros(size + k)
            for i in range(0, size, k // 2):
                z[i:i + k] += np.fft.irfft(P * np.exp(2j * np.pi * rng.random(len(P))), k) * np.sin(np.pi * (np.arange(k) + 0.5) / k)
            z = z[k:k + b - a]
            z *= 10 ** (floor / 20) / (np.sqrt((z ** 2).mean()) + 1e-12)
            e = min(f, len(z) // 2)
            z[:e] *= np.linspace(0, 1, e)
            z[len(z) - e:] *= np.linspace(1, 0, e)
            x[a:b] += z[:, None].astype(np.float32)
        return f"{len(holes)} Löcher im Hintergrund mit Raumton gefüllt, zusammen {sum(v - u for u, v in holes) / 20:.0f} s.", [f"{_t(u / 20)}, {(v - u) / 20:.1f} s".replace(".", ",") for u, v in holes[:40]], True
    return _edit(path, q, say, "mit Raumton", work)


def scan(path, q, say):
    """Ganzer Ordner: Wo lohnt sich Auffrischen?"""
    from . import tracksort as TSO
    files, rows = TSO.find(path), []
    for n, p in enumerate(files):
        say(n / max(1, len(files)), os.path.basename(p))
        if ff.CANCEL.is_set():
            raise ff.Cancelled()
        try:
            info = ff.probe(p)
            for a in info["audio"][:3]:
                P = SX._pieces(p, a["rel"], info["duration"])
                w = SX.whistles(P, 48000)
                h = SX.hum(np.concatenate([x[::24] for x in P]) if P else np.zeros(1), 2000)
                if w or h:
                    rows.append((max([d for _, d, _ in w] + [d for _, d in h]), f"{os.path.basename(p)}, Tonspur {a['rel'] + 1}: " + " und ".join(filter(None, (f"Pfeifton bei {w[0][0] / 1000:.1f} kHz".replace(".", ",") if w else "", f"Netzbrummen bei {h[0][0]:.0f} Hz" if h else "")))))
        except (RuntimeError, ValueError, KeyError):
            continue
    rows.sort(key=lambda x: -x[0])
    return dict(text=f"In {len({x[1].rsplit(', Tonspur', 1)[0] for x in rows})} von {len(files)} Filmen lohnt sich „Tonspur auffrischen“." if rows else f"In keinem der {len(files)} Filme brummt oder pfeift es.", out=None, lines=[x[1] for x in rows])


def clicks(path, q, say):
    """Knackser einzeln nennen und entfernen, was nicht behalten werden soll"""
    from .restore import CLICKS
    keep = [FT._time(t, "Behalten") for t in str(q.get("keep") or "").replace(";", ",").split(",") if t.strip()]
    info = ff.probe(path)
    a = FT._track(info, q.get("track"))
    got = []

    def work(x, sr, say_):
        say_(0.1, "Knackser werden gesucht")
        for i in range(0, len(x), sr * BLOCK):
            y = np.asarray(x[max(0, i - 2):i + sr * BLOCK]).mean(1)
            d = np.abs(np.diff(y, 2))
            if len(d) < sr // 10:
                continue
            m = sr // 100
            t = np.repeat(np.median(d[:len(d) // m * m].reshape(-1, m), axis=1), m)
            s = d[:len(t)] / (np.convolve(t, np.ones(5 * m) / (5 * m), "same") + 1e-4)
            for u, w in _runs(np.convolve(s > 25, np.ones(sr // 200), "same") > 0):
                k = u + int(s[u:w].argmax())
                if (s[max(0, k - sr // 50):k + sr // 50] > 8).sum() < sr // 700:           # ein Schlag, kein Konsonant und kein Schuss
                    got.append(((max(0, i - 2) + k) / sr, float(s[k])))
        out = [(t, s) for t, s in got if not any(abs(t - k) < 1.0 for k in keep)]
        lines = [f"{ff.fmt_time(t)}" + ("" if (t, s) in out else ", behalten") for t, s in sorted(got)[:120]]
        if not got or q.get("look") or not out:
            return (f"{len(got)} Knackser gefunden." if got else "Keine einzelnen Knackser gefunden."), lines, False
        with tempfile.TemporaryDirectory(prefix="dubsplice_") as td:
            y = _raw(path, a["rel"], a, os.path.join(td, "y.raw"), tuple(ff.gap_filter(path, a["rel"])), (CLICKS,))
            n = int(0.012 * sr)
            for t, _ in out:                    # nur rund um den Knackser das Gereinigte nehmen, weich eingeblendet
                k = int(t * sr)
                u, w = max(0, k - n), min(len(x), len(y), k + n)
                g = np.clip(np.minimum(np.arange(w - u) + 1, w - u - np.arange(w - u)) / (n / 3), 0, 1).astype(np.float32)[:, None]
                x[u:w] = np.asarray(x[u:w]) * (1 - g) + np.asarray(y[u:w]) * g
            del y
        return f"{len(out)} Knackser entfernt" + (f", {len(got) - len(out)} behalten." if len(got) > len(out) else "."), lines, True
    return _edit(path, q, say, "ohne Knackser", work)


# ---------------------------------------------------------------------------- Stimmen und Musik einzeln regeln
def _soft(y):
    """Spitzen rund statt abgeschnitten"""
    p = np.abs(y)
    return np.where(p > 0.9, np.sign(y) * (0.9 + 0.1 * np.tanh((p - 0.9) / 0.1)), y).astype(np.float32)


def remix(x, sr, voice, rest, spans=(), say=lambda f, t="": None, chunk=60.0, edge=1.0):
    """Stimmen um voice, alles andere um rest dB ändern, an Ort und Stelle. voice None: Stimmen weg. Gerechnet wird in Stücken mit etwas Umgebung, an den
    Nähten gehen sie weich ineinander über"""
    from . import stems as SM
    gv, gr = 0.0 if voice is None else 10 ** (voice / 20), 10 ** (rest / 20)
    size, e = int(chunk * sr), int(edge * sr)
    todo = [(max(0, int(a * sr)), min(len(x), int(b * sr))) for a, b in spans] or [(0, len(x))]
    total, done = sum(b - a for a, b in todo), 0
    ramp = np.linspace(0, 1, e // 2, dtype=np.float32)[:, None]
    for a, b in todo:
        before, tail = np.array(x[max(0, a - e):a]), None
        for i in range(a, b, size):
            j = min(b, i + size)
            y = np.concatenate([before, np.array(x[i:min(len(x), j + e)])])
            before_next = np.array(x[max(i, j - e):j])
            quiet = SM.calm(y, sr, lambda f, d=done, n=j - i: say((d + f * n) / total, "Stimmen werden getrennt"))
            new = _soft((y - quiet) * gv + quiet * gr)[len(before):]
            if tail is not None:
                k = min(len(ramp), len(tail), j - i)
                new[:k] = tail[:k] * (1 - ramp[:k]) + new[:k] * ramp[:k]
            elif spans:
                k = min(len(ramp), j - i)                           # am Rand des Abschnitts weich hinein
                new[:k] = y[len(before):len(before) + k] * (1 - ramp[:k]) + new[:k] * ramp[:k]
            if spans and j == b:
                k = min(len(ramp), j - i)
                old = y[len(before) + j - i - k:len(before) + j - i]
                new[j - i - k:j - i] = new[j - i - k:j - i] * (1 - ramp[:k]) + old * ramp[:k]
            tail = new[j - i:j - i + e // 2].copy()
            x[i:j] = new[:j - i]
            before, done = before_next, done + j - i


def voices(path, q, say):
    """Stimmen und alles andere getrennt lauter oder leiser"""
    from . import refresh as RSH, stems as SM
    v, r = FT._num(q.get("voice") if str(q.get("voice") or "").strip() else 0, "Stimmen", -60, 12), FT._num(q.get("rest") if str(q.get("rest") or "").strip() else 0, "Musik und Geräusche", -60, 12)
    if not v and not r:
        raise FT.ToolError("Gib an, um wie viel Dezibel Stimmen oder Musik lauter oder leiser werden sollen.")
    if not SM.have():
        SM.load(lambda d, t, *_: say(0.1 * d / max(1, t or SM.SIZE), "Modell zum Trennen wird geladen"))
    spans = RSH.spans(q.get("spans"))
    say_ = lambda f, t="": say(0.1 + 0.9 * f, t)

    def work(x, sr, say):
        remix(x, sr, None if v <= -60 else v, r, spans, say)
        return f"Stimmen {v:+g} dB, Musik und Geräusche {r:+g} dB.", [], True
    return _edit(path, q, say_, "neu gemischt", work, "neu gemischt")


F, TR_ = FT.F, FT.TRACK
LOOK = F("look", "Nur nachsehen, nichts schreiben", "flag")
SOFT = [("light", "Vorsichtig"), ("strong", "Kräftig")]
TOOLS = dict(
    patch=dict(name="Aussetzer flicken", group="Ton", text="Schließt kurze Tonlöcher bis 0,2 Sekunden. Der Ton ringsum wird unmerklich gedehnt, nichts wird wiederholt.", run=patch, go="Flicken", fields=[TR_, LOOK]),
    even=dict(name="Pegelwechsel ausgleichen", group="Ton", text="Wird der Film mittendrin auf Dauer leiser oder lauter, gleicht das es an. Einzelne laute und leise Szenen bleiben.", run=even, go="Ausgleichen", fields=[TR_, LOOK]),
    channel=dict(name="Defekten Kanal ersetzen", group="Ton", text="Knistert nur eine Seite oder fällt sie aus, nimmt DubSplice die saubere für beide. Der Ton ist danach mono.", run=channel, go="Ersetzen", fields=[TR_, F("good", "Sauberer Kanal", "choice", options=[("", "Von selbst erkennen"), ("left", "Links"), ("right", "Rechts")]), LOOK]),
    clicks=dict(name="Knackser einzeln", group="Ton", text="Nennt jeden Knackser mit seiner Zeit. Was gewollt ist, etwa ein Schuss, nimmst du aus.", run=clicks, go="Entfernen", fields=[TR_, F("keep", "Diese behalten, Zeiten mit Komma", hint="0:12:30, 0:45:10"), dict(LOOK, value=True)]),
    deess=dict(name="S-Laute zähmen", group="Ton", text="Mindert scharfes Zischen, nur in den Augenblicken, in denen es auftritt.", run=deess, go="Zähmen", fields=[TR_, F("level", "Stärke", "choice", options=SOFT)]),
    template=dict(name="Störgeräusch lernen", group="Ton", text="Gib eine Stelle an, an der nur das Störgeräusch zu hören ist, zum Beispiel ein Lüfter. DubSplice mindert genau dieses Geräusch im ganzen Film.", run=template, go="Mindern", scrub="span",
                  fields=[TR_, F("start", "Beginn der Stelle", hint="0:12:30"), F("end", "Ende der Stelle", hint="0:12:33"), F("level", "Stärke", "choice", options=SOFT)]),
    echo=dict(name="Echo entfernen", group="Ton", text="Läuft dieselbe Spur leicht versetzt doppelt, klingt das wie ein Echo. DubSplice misst den Abstand und rechnet es heraus. Gegen Hall in einem Raum hilft das nicht.", run=echo, go="Entfernen", fields=[TR_, LOOK]),
    voices=dict(name="Stimmen und Musik mischen", group="Ton", text="Dialoge lauter, Musik leiser oder umgekehrt, getrennt geregelt. Lädt beim ersten Mal ein Modell (151 MB) und rechnet auf deinem Rechner, für einen ganzen Film etwa so lange, wie er dauert.", run=voices, go="Mischen",
                fields=[TR_, F("voice", "Stimmen, in Dezibel", "number", value=4), F("rest", "Musik und Geräusche, in Dezibel", "number", value=0), F("spans", "Nur diese Abschnitte, leer für den ganzen Film", hint="0:10:00-0:12:30")]),
    night=dict(name="Nachtmodus", group="Ton", text="Eine zusätzliche Tonspur mit leiseren Knallern und gut verständlichen Stimmen. Die bisherigen Spuren bleiben.", run=night, go="Hinzufügen", fields=[TR_]),
    speed=dict(name="Tempo und Tonhöhe prüfen", group="Ton", text="Liest am Zeilenton alter Fernsehtechnik und an der Musik ab, ob eine Spur zu schnell läuft, leiert oder falsch gestimmt ist.", run=speed, go="Messen", fields=[TR_, F("fix", "Tempo einer einzelnen Tondatei berichtigen", "flag")]),
    steady=dict(name="Leiern glätten", group="Ton", text="Leiert ein altes Band auch in Dialogen? Ist der Zeilenton alter Fernsehtechnik zu hören, zeigt er genau, wie das Band lief, und DubSplice gleicht es aus. Der Ton bleibt beim Bild.", run=steady, go="Glätten", fields=[TR_, LOOK]),
    room=dict(name="Raumton auffüllen", group="Ton", text="Geht das Hintergrundrauschen zwischen den Sätzen ständig an und aus? DubSplice füllt die toten Stellen mit dem leisen Raumton der Aufnahme.", run=room, go="Auffüllen", fields=[TR_, LOOK]),
    scan=dict(name="Ordner auf Störungen hören", group="Mehrere auf einmal", text="Hört in jeden Film eines Ordners hinein und nennt, wo es brummt oder pfeift. Geschrieben wird nichts.", run=scan, go="Anhören", folder=True, fields=[]),
)
FT.TOOLS.update(TOOLS)
