"""Aufnahmen begradigen, deren Tempo unterwegs schwankt: mal mit 25, mal mit 27 Bildern überspielt, oder von einem Band, das zu schnell und zu langsam lief.

DubSplice rechnet sonst mit einem festen Tempo je Film. Hier wird das Tempo Stück für Stück am gemeinsamen Ton gemessen und die Aufnahme so umgeschrieben,
dass sie durchgehend im Tempo der Referenz läuft: der Ton stufenlos neu abgetastet, das Bild nur mit neuen Zeitstempeln, ohne Neukodieren. Danach
lässt sie sich anpassen wie jede andere."""
import os
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from . import analysis as A, ff

SR = 48000
TEMPI = np.arange(0.90, 1.1201, 0.01)      # so weit wird gesucht
PIECE, HOP = 20.0, 10.0                     # s der Aufnahme, die auf einmal verglichen werden
GOOD = 0.33
EVEN = 0.006                                # weniger Schwankung lohnt nicht


def measure(CE, CG, say=lambda f: None, reach=1200.0):
    """Stützpunkte [(Zeit der Aufnahme, Zeit der Referenz, Tempo, Güte)] aus den groben Tonmerkmalen beider Fassungen.
    Erst breit gesucht, dann in den Lücken eng um die Stelle, die sich aus den Nachbarn ergibt."""
    W, n = int(PIECE * A.FPS), CG.shape[1]

    def look(i, mid, wide, tempi, good):
        g = CG[:, i:i + W]
        if ff.CANCEL.is_set() or g.shape[1] < W or g.std() < 0.05:
            return None
        best = None
        for fine in (False, True):
            for r in (best[2] + np.arange(-0.008, 0.0081, 0.002) if fine else tempi):
                x = A.norm_rows(A._resample_feat(g, float(r)))
                if x.shape[1] > CE.shape[1]:
                    continue
                at = mid - x.shape[1] / 2
                q = A.ncc_search(x, CE, int(at - wide * A.FPS), int(at + wide * A.FPS))
                if q and (best is None or q[1] > best[3]):
                    best = ((i + W / 2) / A.FPS, (q[0] + x.shape[1] / 2) / A.FPS, float(r), q[1])
            if best is None or best[3] < good:
                return None
        return best

    def run(todo, a, b):
        out = []
        for k, x in enumerate(ex.map(lambda q: look(*q), todo)):
            say(a + (b - a) * k / len(todo))
            if x:
                out.append(x)
        if ff.CANCEL.is_set():
            raise ff.Cancelled()
        return out
    with ThreadPoolExecutor(A._workers()) as ex:
        starts = range(0, max(1, n - W), int(HOP * A.FPS))
        sure = chain(run([(i, i * CE.shape[1] / max(1, n) + W / 2, reach, TEMPI, GOOD) for i in starts], 0.0, 0.8))
        more = []
        if len(sure) > 1:
            t, e, r = (np.array([p[k] for p in sure]) for k in range(3))
            for i in range(0, max(1, n - W), int(HOP / 2 * A.FPS)):
                g = (i + W / 2) / A.FPS
                if np.abs(t - g).min() < 1.0:
                    continue
                k = int(np.clip(np.searchsorted(t, g), 1, len(t) - 1))
                lo, hi = sorted((r[k - 1], r[k]))
                near = k if abs(t[k] - g) < abs(t[k - 1] - g) else k - 1
                if t[0] < g < t[-1] and _joined(sure[k - 1], sure[k]):
                    mid = float(np.interp(g, t, e))
                else:
                    mid = e[near] + r[near] * (g - t[near])
                more.append((i, mid * A.FPS, 1.0 + 0.03 * abs(g - t[near]), np.arange(lo - 0.01, hi + 0.0101, 0.01), 0.24))
        return chain(sorted(sure + (run(more, 0.8, 1.0) if more else [])))


def _joined(p, q):
    """Führt von p nach q ein durchgehendes Band ohne Schnitt? Dann liegt das mittlere Tempo dazwischen bei den gemessenen."""
    dt = q[0] - p[0]
    lo, hi = sorted((p[2], q[2]))
    return dt > 0 and lo - 0.006 - 0.15 / dt <= (q[1] - p[1]) / dt <= hi + 0.006 + 0.15 / dt


def chain(points):
    """Nur Messungen, die mit einem Nachbarn zusammenpassen: Ein Zufallstreffer passt zu keinem."""
    return [p for i, p in enumerate(points) if any(q is not p and abs(q[0] - p[0]) <= 60 and _joined(*sorted((p, q))) for q in points[max(0, i - 4):i + 5])]


def curve(points, dur):
    """Wohin gehört welche Zeit der Aufnahme? (Zeiten, neue Zeiten, Tempi über je 30 s)"""
    if len(points) < 6:
        return None
    t, e, r = (np.array([p[k] for p in points]) for k in range(3))
    v = np.array([np.median(r[max(0, k - 1):k + 2]) for k in range(len(r))])
    T, V = np.concatenate([[0.0], t, [dur]]), np.concatenate([[v[0]], v, [v[-1]]])
    # Aufsummierte Tempi laufen mit der Zeit davon, die gemessenen Stellen halten sie fest. Wo ein Schnitt dazwischenliegt, zählt nur das Tempo
    step = np.diff(e - _sum(T, V, t))
    step[[not _joined(p, q) for p, q in zip(points, points[1:])]] = 0.0
    x = np.unique(np.concatenate([np.arange(0, dur, 1.0), t, [dur]]))
    y = np.maximum.accumulate(_sum(T, V, x) + np.interp(x, t, np.concatenate([[0.0], np.cumsum(step)])))
    mid = np.arange(15.0, max(16.0, dur - 15.0), 5.0)               # das Tempo über je 30 s: Einzelmessungen streuen stärker
    return x, y, (np.interp(mid + 15, x, y) - np.interp(mid - 15, x, y)) / 30


def _sum(t, v, x):
    """Zeit der Aufnahme -> neue Zeit: das Tempo aufsummiert (zwischen den Stützpunkten linear)"""
    x = np.asarray(x, float)
    at = np.concatenate([[0.0], np.cumsum((v[1:] + v[:-1]) / 2 * np.diff(t))])
    k = np.clip(np.searchsorted(t, x, "right") - 1, 0, len(t) - 2)
    d = x - t[k]
    s = (v[k + 1] - v[k]) / np.maximum(t[k + 1] - t[k], 1e-9)
    return at[k] + v[k] * d + s * d * d / 2


def straighten(ref, ref_track, dub, dub_track, out=None, say=lambda f, t="": None):
    """Aufnahme begradigen. Rückgabe: dict(out, low, high, share = Anteil mit sicherer Messung) – out ist None, wenn das Tempo gleichmäßig genug ist"""
    ie, ig = ff.probe(ref), ff.probe(dub)
    say(0.02, "Beide Tonspuren werden gelesen")
    with ThreadPoolExecutor(2) as ex:
        a, b = (ex.submit(lambda p, r, i: A.coarse_feat(A.features(ff.read_all_mono(p, r, A.AN_SR, expected_dur=i["audio"][r]["duration"]))), *x) for x in ((ref, ref_track, ie), (dub, dub_track, ig)))
        CE, CG = a.result(), b.result()
    pts = measure(CE, CG, lambda f: say(0.1 + 0.55 * f, "Tempo wird Stück für Stück gemessen"))
    dur = CG.shape[1] / A.FPS
    got = curve(pts, dur)
    if got is None:
        raise ValueError("Beide Fassungen haben zu wenig gemeinsame Geräusche, das Tempo lässt sich nicht verfolgen.")
    t, w, v = got
    share = min(1.0, len(pts) * HOP / 2 / dur)
    lo, hi = float(np.percentile(v, 6)), float(np.percentile(v, 94))
    if hi - lo < EVEN:
        return dict(out=None, low=lo, high=hi, share=share)
    if out is None:
        base, n = os.path.splitext(dub)[0] + " (Tempo begradigt", 1
        while os.path.exists(out := f"{base}{f' {n}' if n > 1 else ''}).mkv"):
            n += 1
    st = ig["audio"][dub_track]
    ch, off = st["channels"] if st["channels"] in (1, 2, 6) else 2, st["start_time"] - ig["start_time"]
    layout = {1: "mono", 2: "stereo", 6: "5.1"}[ch]
    say(0.66, "Ton wird begradigt")
    with tempfile.TemporaryDirectory(prefix="dubsync_") as td:
        snd = os.path.join(td, "ton.flac")
        src = ff.PCMStream(ff.decode_cmd(dub, dub_track, SR, layout=layout), ch, SR)
        enc = subprocess.Popen([ff.FFMPEG, "-v", "error", "-y", "-f", "f32le", "-ar", str(SR), "-ac", str(ch), "-i", "pipe:0", "-c:a", "flac", "-sample_fmt", "s16", snd], stdin=subprocess.PIPE, stderr=subprocess.DEVNULL, **ff._POPEN_KW)
        grid = np.arange(0, dur + 1, 0.05)
        new = np.interp(grid, t, w) + np.maximum(0, grid - t[-1])
        total, pos, buf, base = int(new[-1] * SR), 0, np.zeros((0, ch), np.float32), 0
        try:
            while pos < total:
                if ff.CANCEL.is_set():
                    raise ff.Cancelled()
                n = min(total - pos, 10 * SR)
                x = np.interp((pos + np.arange(n)) / SR, new, grid) * SR                    # wo in der Aufnahme liegt dieser Wert?
                need = int(x[-1]) + 4
                while base + len(buf) < need and not src.eof:
                    buf = np.concatenate([buf, src._pull(max(SR, need - base - len(buf)))])
                i = np.floor(x).astype(int)
                f = (x - i).astype(np.float32)[:, None]
                pick = lambda k: buf[np.clip(i + k - base, 0, max(0, len(buf) - 1))] if len(buf) else np.zeros((n, ch), np.float32)
                p0, p1, p2, p3 = pick(-1), pick(0), pick(1), pick(2)                         # kubisch: die Höhen bleiben erhalten
                y = p1 + 0.5 * f * (p2 - p0 + f * (2 * p0 - 5 * p1 + 4 * p2 - p3 + f * (3 * (p1 - p2) + p3 - p0)))
                y[x > base + len(buf) - 1] = 0
                enc.stdin.write(np.clip(y, -1, 1).astype("<f4").tobytes())
                pos += n
                cut = max(0, int(x[-1]) - 8 - base)
                buf, base = buf[cut:], base + cut
                say(0.66 + 0.24 * pos / total, "Ton wird begradigt")
        finally:
            src.close()
            enc.stdin.close()
        if enc.wait():
            raise RuntimeError("Der begradigte Ton ließ sich nicht schreiben.")
        cmd = [ff.FFMPEG, "-v", "error", "-nostdin", "-y"]
        if ig["video"]:
            k = np.unique(np.concatenate([np.arange(0, t[-1], 5.0), [t[-1]]]))                   # alle 5 s ein Knick genügt dem Bild
            s = np.diff(np.interp(k, t, w)) / np.diff(k)
            # neue Zeit als Summe von Knicken, ab dem Beginn des Tons gerechnet
            z = f"(TS*TB-{off:.4f})"
            expr = f"{s[0]:.7f}*{z}" + "".join(f"+{b - a:.7f}*max(0,{z}-{x:.3f})" for a, b, x in zip(s, s[1:], k[1:]) if abs(b - a) > 1e-6)
            cmd += ["-fflags", "+genpts", "-i", dub, "-i", snd, "-map", "0:V:0", "-map", "1:a", "-c", "copy", "-bsf:v", f"setts=ts='({expr}+{max(0.0, off):.4f})/TB'"]
            if off > 0:
                cmd[cmd.index("-i", cmd.index(dub)):cmd.index("-i", cmd.index(dub))] = ["-itsoffset", f"{off:.4f}"]
        else:
            cmd += ["-i", snd, "-map", "0:a", "-c", "copy"]
        lang = st["lang"] if st["lang"] != "und" else ""
        say(0.92, "Datei wird geschrieben")
        ff.run(cmd + (["-metadata:s:a:0", f"language={lang}"] if lang else []) + [out])
    say(1.0, "Fertig")
    return dict(out=out, low=lo, high=hi, share=share)


def told(r):
    span = f"zwischen {100 * r['low']:.1f} und {100 * r['high']:.1f} %".replace(".", ",")
    if r["out"] is None:
        return f"Das Tempo ist gleichmäßig ({span} der Referenz). Begradigen ist nicht nötig, passe den Film normal an."
    return f"Das Tempo schwankte {span}. Die begradigte Aufnahme läuft durchgehend wie die Referenz und lässt sich jetzt normal anpassen." + ("" if r["share"] > 0.4 else " Der gemeinsame Ton war nur stellenweise messbar, prüfe das Ergebnis genau.")
