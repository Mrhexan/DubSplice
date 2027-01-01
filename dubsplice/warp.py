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


THIN = 5                                    # so viele Felder zusammengefasst, solange die Stelle noch gesucht wird


def _thin(C):
    n = C.shape[1] // THIN * THIN
    return A.norm_rows(C[:, :n].reshape(C.shape[0], -1, THIN).mean(2))


def _search(x, G):
    """Beste Lage von x in G, wie analysis.ncc_search, ohne dessen Merkliste: (Feld, Güte)"""
    W = x.shape[1]
    L = G.shape[1] - W + 1
    if L < 1:
        return None
    n = A.fast_len(G.shape[1] + W)
    num = np.fft.irfft(np.fft.rfft(G, n, axis=1) * np.conj(np.fft.rfft(x, n, axis=1)), n, axis=1).sum(0)[:L]
    c = np.concatenate([[0.0], np.cumsum((G.astype(np.float64) ** 2).sum(0))])
    m = np.cumsum(np.pad(G.astype(np.float64), ((0, 0), (1, 0))), axis=1)
    den = c[W:] - c[:-W] - ((m[:, W:] - m[:, :-W]) ** 2).sum(0) / W
    q = num / (np.sqrt((x.astype(np.float64) ** 2).sum()) * np.sqrt(np.maximum(den[:L], 1e-6)) + 1e-9)
    k = int(q.argmax())
    return k, float(q[k])


def _look(CE, CG, i, mid, wide, tempi, good, small=None):
    """Ein Stück der Aufnahme ab Feld i in der Referenz suchen, um mid herum: (Zeit, Zeit der Referenz, Tempo, Güte) oder None"""
    W = int(PIECE * A.FPS)
    g = CG[:, i:i + W]
    if ff.CANCEL.is_set() or g.shape[1] < W or g.std() < 0.05:
        return None
    best = None
    if small is not None:                   # breite Suche in groben Feldern, danach genau an der gefundenen Stelle
        sE, sG = small
        g4 = sG[:, i // THIN:(i + W) // THIN]
        for r in tempi:
            x = A.norm_rows(A._resample_feat(g4, float(r)))
            if x.shape[1] > sE.shape[1]:
                continue
            at = mid / THIN - x.shape[1] / 2
            q = A.ncc_search(x, sE, int(at - wide * A.FPS / THIN), int(at + wide * A.FPS / THIN))
            if q and (best is None or q[1] > best[1]):
                best = ((q[0] + x.shape[1] / 2) * THIN, q[1], float(r))
        if best is None or best[1] < good:
            return None
        mid, wide, tempi, best = best[0], 1.0, best[2] + np.arange(-0.01, 0.0101, 0.01), None
    for fine in (False, True):
        for r in (best[2] + np.arange(-0.008, 0.0081, 0.002) if fine else tempi):
            x = A.norm_rows(A._resample_feat(g, float(r)))
            if x.shape[1] > CE.shape[1]:
                continue
            at, w = (best[1] * A.FPS, 1.0) if fine else (mid, wide)          # beim Feinabstimmen ist die Stelle schon bekannt
            at -= x.shape[1] / 2
            lo, hi = max(0, int(at - w * A.FPS)), int(at + w * A.FPS)
            near = CE[:, lo:hi + x.shape[1]]                    # nur der Ausschnitt, sonst zählt jedes Mal der ganze Film
            q = _search(x, near)
            if q and (best is None or q[1] > best[3]):
                best = ((i + W / 2) / A.FPS, (lo + q[0] + x.shape[1] / 2) / A.FPS, float(r), q[1])
        if best is None or best[3] < good:
            return None
    return best


def _run(CE, CG, todo, say=lambda f: None, broad=False):
    out, small = [], (_thin(CE), _thin(CG)) if broad else None
    with ThreadPoolExecutor(A._workers()) as ex:
        for k, x in enumerate(ex.map(lambda q: _look(CE, CG, *q, small), todo)):
            say(k / len(todo))
            if x:
                out.append(x)
    if ff.CANCEL.is_set():
        raise ff.Cancelled()
    return out


def _wide(CE, CG, pieces, reach, least=HOP):
    """Aufgaben für die breite Suche: Stücke gleichmäßig über die Aufnahme"""
    W, n = int(PIECE * A.FPS), CG.shape[1]
    return [(int(i), i * CE.shape[1] / max(1, n) + W / 2, reach, TEMPI, GOOD) for i in np.arange(0, max(1, n - W), max(least * A.FPS, n / pieces))]


def glance(CE, CG, say=lambda f: None):
    """Schwankt das Tempo? Kurzer Blick an 30 Stellen. Rückgabe: (langsamstes, schnellstes) oder None, wenn es gleichmäßig ist oder sich nicht messen lässt"""
    r = [p[2] for p in _run(CE, CG, _wide(CE, CG, 30, 600.0), say, True)]
    if len(r) < 8:
        return None
    lo, hi = (float(x) for x in np.percentile(r, (15, 85)))
    return (lo, hi) if hi - lo >= 0.015 else None


def measure(CE, CG, say=lambda f: None, reach=900.0):
    """Stützpunkte [(Zeit der Aufnahme, Zeit der Referenz, Tempo, Güte)] aus den groben Tonmerkmalen beider Fassungen.
    Erst breit an höchstens 90 Stellen gesucht, dann dazwischen eng um die Stelle, die sich aus den Nachbarn ergibt."""
    W, n = int(PIECE * A.FPS), CG.shape[1]
    todo = _wide(CE, CG, 90, reach)
    far = max(60.0, 2.2 * n / 90 / A.FPS)
    sure = chain(_run(CE, CG, todo, lambda f: say(0.6 * f), True), far)
    hop = float(np.clip(n / A.FPS / 400, HOP / 2, 12.0))
    for turn in range(2):                   # beim zweiten Mal helfen die eben gefundenen Nachbarn
        if len(sure) < 2:
            break
        t, e, r = (np.array([p[k] for p in sure]) for k in range(3))
        more = []
        for i in range(0, max(1, n - W), int(hop * A.FPS)):
            g = (i + W / 2) / A.FPS
            if np.abs(t - g).min() < 1.0:
                continue
            k = int(np.clip(np.searchsorted(t, g), 1, len(t) - 1))
            lo, hi = sorted((r[k - 1], r[k]))
            near = k if abs(t[k] - g) < abs(t[k - 1] - g) else k - 1
            mid = float(np.interp(g, t, e)) if t[0] < g < t[-1] and _joined(sure[k - 1], sure[k]) else e[near] + r[near] * (g - t[near])
            more.append((i, mid * A.FPS, 1.0 + 0.03 * abs(g - t[near]), np.arange(lo - 0.01, hi + 0.0101, 0.01), 0.24))
        if not more:
            break
        a = 0.6 + 0.2 * turn
        sure = chain(sorted(sure + _run(CE, CG, more, lambda f: say(a + 0.2 * f))), 60.0)
    return sure


def _joined(p, q):
    """Führt von p nach q ein durchgehendes Band ohne Schnitt? Dann liegt das mittlere Tempo dazwischen bei den gemessenen."""
    dt = q[0] - p[0]
    lo, hi = sorted((p[2], q[2]))
    return dt > 0 and lo - 0.006 - 0.15 / dt <= (q[1] - p[1]) / dt <= hi + 0.006 + 0.15 / dt


def chain(points, far=60.0):
    """Nur Messungen, die mit einem Nachbarn zusammenpassen: Ein Zufallstreffer passt zu keinem."""
    return [p for i, p in enumerate(points) if any(q is not p and abs(q[0] - p[0]) <= far and _joined(*sorted((p, q))) for q in points[max(0, i - 4):i + 5])]


def _steady(points, wide=4, off=0.006):
    """Läuft die Aufnahme gleichmäßig und ist nur anders geschnitten? Ein Schnitt verzieht eine einzelne Messung, schwankendes Tempo viele nebeneinander.
    Rückgabe: (langsamstes, schnellstes) der beruhigten Messungen oder None"""
    r = np.array([p[2] for p in points])
    m = np.array([np.median(r[max(0, k - wide):k + wide + 1]) for k in range(len(r))])
    return (float(np.percentile(m, 6)), float(np.percentile(m, 94))) if (np.abs(m - np.median(r)) > off).mean() < 0.06 else None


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


LONGEST = 16000         # Zeichen. Windows nimmt höchstens rund 32.000 je Befehl, darin stehen auch noch die Pfade


def _nested(terms):
    """Summe in Klammern halbiert: Hintereinander nimmt ffmpeg nur knapp hundert Summanden an, so beliebig viele."""
    if len(terms) <= 8:
        return "".join(terms)
    m = len(terms) // 2
    return f"+({_nested(terms[:m])})+({_nested(terms[m:])})"


def _formula(t, w, off):
    """Neue Bildzeit als Formel für ffmpeg: „ld(0)“ ist die Zeit seit Beginn des Tons, jeder Knick ein Summand. Lange, unruhige Aufnahmen hätten über tausend Knicke:
    Weg bleibt, was das Bild um höchstens ein paar Millisekunden verschiebt."""
    k = np.unique(np.concatenate([np.arange(0, t[-1], 5.0), [t[-1]]]))
    v = np.interp(k, t, w)
    most = 0.002                                                # s, um die das Bild höchstens neben dem Ton liegt
    while True:
        keep, todo = {0, len(k) - 1}, [(0, len(k) - 1)]
        while todo:                                             # Douglas-Peucker: den am weitesten abliegenden Punkt behalten, dann beide Hälften
            i, j = todo.pop()
            if j - i < 2:
                continue
            e = np.abs(v[i + 1:j] - np.interp(k[i + 1:j], [k[i], k[j]], [v[i], v[j]]))
            if e.max() > most:
                m = i + 1 + int(e.argmax())
                keep.add(m)
                todo += [(i, m), (m, j)]
        n = sorted(keep)
        kk, s = k[n], np.diff(v[n]) / np.diff(k[n])
        expr = f"st(0,TS*TB-{off:.4f});{s[0]:.8f}*ld(0)" + _nested([f"{b - a:+.8f}*max(0,ld(0)-{x:.2f})" for a, b, x in zip(s, s[1:], kk[1:])])
        if len(expr) <= LONGEST:
            return expr
        most *= 1.6


def straighten(ref, ref_track, dub, dub_track, out=None, say=lambda f, t="": None):
    """Aufnahme begradigen. Rückgabe: dict(out, low, high, share = Anteil mit sicherer Messung, how = „Ton“ oder „Bild“) – out ist None, wenn das Tempo gleichmäßig genug ist"""
    ie, ig = ff.probe(ref), ff.probe(dub)
    say(0.02, "Beide Tonspuren werden gelesen")
    with ThreadPoolExecutor(2) as ex:
        a, b = (ex.submit(lambda p, r, i: A.coarse_feat(A.features(ff.read_all_mono(p, r, A.AN_SR, expected_dur=i["audio"][r]["duration"]))), *x) for x in ((ref, ref_track, ie), (dub, dub_track, ig)))
        CE, CG = a.result(), b.result()
    pts = measure(CE, CG, lambda f: say(0.1 + 0.3 * f, "Tempo wird Stück für Stück gemessen"))
    dur = CG.shape[1] / A.FPS
    got = curve(pts, dur)
    steady, r = None, None
    if got is not None:
        t, w, v = got
        share = min(1.0, len(pts) * max(HOP / 2, min(12.0, dur / 400)) / dur)
        lo, hi = float(np.percentile(v, 6)), float(np.percentile(v, 94))
        line = [round(100 * float(x), 2) for x in v[::max(1, len(v) // 200)]]              # für die Kurve in der Oberfläche
        steady = _steady(pts)
        if steady and hi - lo >= EVEN:                      # viele kleine Schnitte sehen in der Kurve wie Schwankungen aus
            lo, hi = steady
        r = dict(out=None, low=lo, high=hi, share=share, line=line, dur=dur, how="Ton")
        if hi - lo >= EVEN and not steady:
            return dict(r, out=_write(ig, dub, dub_track, out, t, w, dur, say))
    # Der Ton sagt „gleichmäßig“ oder gar nichts. Wechselt es von Szene zu Szene, verrät es das Bild
    step = by_picture(ref, ie, dub, ig, lambda f: say(0.4 + 0.25 * f, "Tempo wird am Bild gemessen"))
    if step:
        mid = np.arange(2.0, dur, 5.0)
        v = step["tempi"][np.clip(np.searchsorted(step["t"], mid, "right") - 1, 0, len(step["tempi"]) - 1)]
        return dict(out=_write(ig, dub, dub_track, out, step["t"], step["w"], dur, say, step["tempi"]), low=min(step["levels"]), high=max(step["levels"]), share=step["share"],
                    line=[round(100 * float(x), 2) for x in v[::max(1, len(v) // 200)]], dur=dur, how="Bild", turns=step["knots"])
    if r is None:
        raise ValueError("Beide Fassungen haben zu wenig gemeinsame Geräusche, das Tempo lässt sich nicht verfolgen.")
    return r


def ready(dub):
    """Eine schon begradigte Fassung dieser Aufnahme, die nicht älter ist als sie selbst, sonst None"""
    p = os.path.splitext(dub)[0] + " (Tempo begradigt).mkv"
    try:
        return p if os.path.getmtime(p) >= os.path.getmtime(dub) and ff.probe(p)["audio"] else None
    except (OSError, RuntimeError, ValueError, KeyError):
        return None


def by_picture(ref, ie, dub, ig, say=lambda f: None):
    """Tempo am Bild, siehe pace.measure. None, wenn eine Datei kein Bild hat oder das Tempo überall gleich ist"""
    from . import pace as PC, video as VID
    if not ie["video"] or not ig["video"]:
        return None
    try:
        fE, fG = VID.Reading([(ref, ie), (dub, ig)]).wait(lambda f: say(0.6 * f))
        return PC.measure(fE, fG, lambda f: say(0.6 + 0.4 * f))
    except ff.Cancelled:
        raise
    except (RuntimeError, ValueError, OSError) as e:
        ff.dbg(f"[Begradigen] Bild nicht vergleichbar: {e}")
        return None


NATURAL = (1.0, 25025 / 24000, 24000 / 25025)              # Dabei stimmt die Tonhöhe: gleiches Tempo, PAL gegen Film und umgekehrt
SLACK, LOOK, BLEND = 0.012, 0.014, 0.010                   # s: so weit darf der Ton abweichen, so weit wird eine gute Nahtstelle gesucht, so lang ist die Blende


def _stretched(raw, ch, natural, t, w, total):
    """Ton in gleicher Höhe schneller oder langsamer: Blöcke aus raw (int16, schon im natürlichen Tempo), lückenlos aneinander. Wo das Tempo natürlich ist, bleibt er unberührt"""
    X = np.memmap(raw, np.int16, "r").reshape(-1, ch)
    slack, look, blend = (int(k * SR) for k in (SLACK, LOOK, BLEND))
    want = lambda n: float(np.interp(n / SR, w, t)) * natural * SR                         # Ausgabe -> Stelle in raw
    fade = np.linspace(0, 1, blend, dtype=np.float32)[:, None]
    hop, pos, at = int(0.02 * SR), 0, want(0)
    at, tail = int(at), None
    while pos < total:
        n = hop                                             # so lange weiterlaufen, wie der Ton nah genug an seiner Stelle liegt
        while pos + n < total and n < 10 * SR and abs(want(pos + n) - (at + n)) <= slack:
            n += hop
        n = min(n, total - pos)
        y = np.zeros((n, ch), np.float32)
        a, b = max(0, at), min(len(X), at + n)
        if b > a:
            y[a - at:b - at] = X[a:b] / 32768.0
        if tail is not None:
            k = min(blend, n)
            y[:k] = tail[:k] * (1 - fade[:k]) + y[:k] * fade[:k]
        yield y
        pos, at = pos + n, at + n
        if pos >= total:
            return
        # Nahtstelle: dort weiter, wo der Ton dem am ähnlichsten ist, was jetzt käme
        goal = int(want(pos + hop) - hop)
        cur = np.zeros((blend, ch), np.float32)
        a, b = max(0, at), min(len(X), at + blend)
        if b > a:
            cur[a - at:b - at] = X[a:b] / 32768.0
        if abs(goal - at) <= slack // 4:
            tail = None
            continue
        lo = goal - look
        near = np.zeros((2 * look + blend, ch), np.float32)
        a, b = max(0, lo), min(len(X), lo + len(near))
        if b > a:
            near[a - lo:b - lo] = X[a:b] / 32768.0
        m, c = near.mean(1)[::4], cur.mean(1)[::4]
        q = np.correlate(m, c, "valid")
        e = np.cumsum(np.r_[0.0, m.astype(np.float64) ** 2])
        q = q / (np.sqrt(np.maximum(e[len(c):] - e[:-len(c)], 0)) + 1e-3)
        tail, at = cur, lo + 4 * int(q.argmax())


def _write(ig, dub, dub_track, out, t, w, dur, say, tempi=None):
    """Die Aufnahme nach der Kurve t -> w neu schreiben. tempi: Tempostufen, dann bleibt die Tonhöhe, wie sie im natürlichen Tempo ist. Rückgabe: Pfad"""
    if out is None:
        base, n = os.path.splitext(dub)[0] + " (Tempo begradigt", 1
        while os.path.exists(out := f"{base}{f' {n}' if n > 1 else ''}).mkv"):
            n += 1
    st = ig["audio"][dub_track]
    ch, off = st["channels"] if st["channels"] in (1, 2, 6) else 2, st["start_time"] - ig["start_time"]
    layout = {1: "mono", 2: "stereo", 6: "5.1"}[ch]
    say(0.66, "Ton wird begradigt")
    with tempfile.TemporaryDirectory(prefix="dubsplice_") as td:
        snd = os.path.join(td, "ton.flac")
        natural = None if tempi is None else min(NATURAL, key=lambda f: np.abs(tempi - f).min())
        src = ff.PCMStream(ff.decode_cmd(dub, dub_track, SR, layout=layout), ch, SR)
        enc = ff.popen([ff.FFMPEG, "-v", "error", "-y", "-f", "f32le", "-ar", str(SR), "-ac", str(ch), "-i", "pipe:0", "-c:a", "flac", "-sample_fmt", "s16", snd] if natural is None else [ff.FFMPEG, "-v", "error", "-y", "-f", "f32le", "-ar", str(SR), "-ac", str(ch), "-i", "pipe:0", "-f", "s16le", snd + ".roh"], stdin=subprocess.PIPE, stderr=subprocess.DEVNULL, **ff._POPEN_KW)
        grid = np.arange(0, dur + 1, 0.05)
        new = np.interp(grid, t, w) + np.maximum(0, grid - t[-1]) if natural is None else grid * natural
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
                say(0.66 + (0.24 if natural is None else 0.14) * pos / total, "Ton wird begradigt")
        finally:
            src.close()
            enc.stdin.close()
        if enc.wait():
            raise RuntimeError("Der begradigte Ton ließ sich nicht schreiben.")
        if natural is not None:
            enc = ff.popen([ff.FFMPEG, "-v", "error", "-y", "-f", "f32le", "-ar", str(SR), "-ac", str(ch), "-i", "pipe:0", "-c:a", "flac", "-sample_fmt", "s16", snd], stdin=subprocess.PIPE, stderr=subprocess.DEVNULL, **ff._POPEN_KW)
            total, pos = int(float(np.interp(dur, t, w)) * SR), 0
            try:
                for y in _stretched(snd + ".roh", ch, natural, t, w, total):
                    if ff.CANCEL.is_set():
                        raise ff.Cancelled()
                    enc.stdin.write(np.clip(y, -1, 1).astype("<f4").tobytes())
                    pos += len(y)
                    say(0.8 + 0.1 * pos / total, "Ton wird begradigt")
            finally:
                enc.stdin.close()
            if enc.wait():
                raise RuntimeError("Der begradigte Ton ließ sich nicht schreiben.")
        cmd = [ff.FFMPEG, "-v", "error", "-nostdin", "-y"]
        if ig["video"]:
            expr = _formula(t, w, off)
            cmd += ["-fflags", "+genpts", "-i", dub, "-i", snd, "-map", "0:V:0", "-map", "1:a", "-c", "copy", "-bsf:v", f"setts=ts='{expr.replace(';', ';(', 1)}+{max(0.0, off):.4f})/TB'"]
            if off > 0:
                cmd[cmd.index("-i", cmd.index(dub)):cmd.index("-i", cmd.index(dub))] = ["-itsoffset", f"{off:.4f}"]
        else:
            cmd += ["-i", snd, "-map", "0:a", "-c", "copy"]
        lang = st["lang"] if st["lang"] != "und" else ""
        say(0.92, "Datei wird geschrieben")
        ff.run(cmd + (["-metadata:s:a:0", f"language={lang}"] if lang else []) + [out])
    say(1.0, "Fertig")
    return out


def told(r):
    span = f"zwischen {100 * r['low']:.1f} und {100 * r['high']:.1f} %".replace(".", ",")
    if r["out"] is None:
        return f"Das Tempo ist gleichmäßig ({span} der Referenz). Begradigen ist nicht nötig, passe den Film normal an."
    if r.get("how") == "Bild":
        return f"Das Tempo wechselte {r['turns']}-mal von Szene zu Szene, {span}, gemessen am Bild. Die begradigte Aufnahme läuft durchgehend wie die Referenz, die Stimmen behalten ihre Höhe. Jetzt lässt sie sich normal anpassen."
    return f"Das Tempo schwankte {span}. Die begradigte Aufnahme läuft durchgehend wie die Referenz und lässt sich jetzt normal anpassen." + ("" if r["share"] > 0.4 else " Der gemeinsame Ton war nur stellenweise messbar, prüfe das Ergebnis genau.")
