"""Bildabgleich: kleine Bild-Fingerabdrücke und Kameraschnitte.

- Bilder werden auf 16×9 Graustufen-Blöcke verkleinert (Auflösung, Kompression und leichte Farbunterschiede
  spielen dann kaum eine Rolle). Schwarze Balken werden vorher erkannt und abgeschnitten.
- Ecken (Senderlogos) werden ausgeblendet.
- Abgetastet wird über die Zeitstempel mit 25 Bildern/s – dadurch passen 23,976 / 25 / 29,97 fps,
  NTSC-Pulldown (doppelte Bilder) und variable Bildraten zusammen. Halbbilder (interlaced) werden
  beim Verkleinern zusammengemittelt.
"""
import collections
import re
import subprocess
import threading
import time

import numpy as np

from . import cache as CA, ff, small as SMA

VFPS = 25           # Abtastrate der Fingerabdrücke
BW, BH = 16, 9      # Blockraster für die Vergleiche
W, H = BW, BH       # ffmpeg verkleinert direkt auf das Blockraster (Mittelwert je Block, spart Speicher)


def _block_mask():
    m = np.ones((BH, BW), bool)
    for ys in (slice(0, 2), slice(BH - 2, BH)):      # Ecken (Logos, Einblendungen)
        for xs in (slice(0, 4), slice(BW - 4, BW)):
            m[ys, xs] = False
    return m


MASK = _block_mask()


def detect_crop(path, v_rel, duration):
    """Schwarze Balken erkennen (cropdetect an mehreren Stellen, häufigster Wert)."""
    found = []
    pts = [duration * f for f in (0.15, 0.3, 0.45, 0.6, 0.75)] if duration and duration > 60 else [0]
    for t in pts:
        p = ff.run([ff.FFMPEG, "-hide_banner", "-nostdin", "-ss", f"{t:.2f}", "-i", path, "-map", f"0:V:{v_rel}",
                    "-t", "4", "-vf", "cropdetect=limit=24:round=4:reset=0", "-f", "null", "-"], check=False)
        m = re.findall(r"crop=(\d+):(\d+):(\d+):(\d+)", p.stderr)
        if m:
            found.append(m[-1])
    if not found:
        return None
    c = collections.Counter(found).most_common(1)[0][0]
    w, h, x, y = (int(v) for v in c)
    ff.dbg(f"[Bild] Balken-Erkennung: crop={w}:{h}:{x}:{y} (aus {len(found)} Stellen)")
    return w, h, x, y


_FASTER = {}            # (Codec, Größe) -> Grafikkarte schneller?


def hw_pays(path, v, dur):
    """Ist das Dekodieren mit der Grafikkarte hier schneller? Beide Wege lesen zur Probe dasselbe kurze Stück. Auf Macs kostet das Zurückholen der
    Bilder oft mehr, als das Dekodieren spart."""
    key = (v.get("codec"), v.get("width"), v.get("height"))
    if key not in _FASTER:
        took = []
        for extra in ([], ["-hwaccel", "auto"]):
            t0 = time.perf_counter()
            r = subprocess.run([ff.FFMPEG, "-v", "error", "-nostdin", *extra, "-skip_loop_filter", "all", "-ss", f"{(dur or 0) * 0.4:.2f}", "-t", "12", "-i", path, "-map", f"0:V:{v['rel']}",
                                "-an", "-sn", "-dn", "-vf", f"fps={VFPS},scale={W}:{H}:flags=area,format=gray", "-f", "rawvideo", "pipe:1"], capture_output=True, check=False, **ff._POPEN_KW)
            took.append(time.perf_counter() - t0 if len(r.stdout) >= W * H * 50 else 1e9)
        _FASTER[key] = took[1] < 0.9 * took[0]
        ff.dbg(f"[Bild] Probe {key[0]} {key[1]}x{key[2]}: Prozessor {took[0]:.2f} s, Grafikkarte {took[1]:.2f} s")
    return _FASTER[key]


def fingerprints(path, info, progress=None, hw=True, quit=None):
    """Liest das erste Video der Datei. Rückgabe dict(times=Sekunden (Dateizeit ab 0), frames=uint8[N,H,W])."""
    v = info["video"][0]
    given = SMA.prints(path, info)
    if given is not None and given["frames"].shape[1:] == (H, W):
        if progress:
            progress(1.0)
        return given
    old = CA.get(path, f"bild{v['rel']}")
    if old is not None and {"times", "frames", "crop"} <= set(old) and old["frames"].shape[1:] == (H, W):
        if progress:
            progress(1.0)
        return dict(times=old["times"], frames=old["frames"], crop=tuple(int(x) for x in old["crop"]) or None, faulty=int(old.get("faulty", 0)))
    hw = hw and hw_pays(path, v, v.get("duration") or info["duration"])
    dur = v.get("duration") or info["duration"]
    crop = detect_crop(path, v["rel"], dur)
    flt = [f"fps={VFPS}"]
    if crop and crop[0] > 16 and crop[1] > 16:
        flt.append(f"crop={crop[0]}:{crop[1]}:{crop[2]}:{crop[3]}")
    flt += [f"scale={W}:{H}:flags=area", "format=gray"]
    # -skip_loop_filter: Glättungsstufe des Dekoders auslassen (schneller; für die winzigen Fingerabdrücke egal)
    cmd = [ff.FFMPEG, "-v", "error", "-nostdin"] + (["-hwaccel", "auto"] if hw else []) + \
          ["-skip_loop_filter", "all", *ff.inp(path), "-map", f"0:V:{v['rel']}", "-an", "-sn", "-dn", "-vf", ",".join(flt),
           "-f", "rawvideo", "pipe:1"]
    ff.dbg(f"[Bild] {ff.cmd_str(cmd)}")
    p = ff.popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **ff._POPEN_KW)
    err = []
    threading.Thread(target=lambda: err.extend(l.decode("utf-8", "replace") for l in p.stderr), daemon=True).start()
    fs = W * H
    chunks, n = [], 0
    expect = int((dur or 0) * VFPS) or None
    while True:
        if ff.CANCEL.is_set() or quit is not None and quit.is_set():
            ff.kill(p)
            raise ff.Cancelled()
        b = p.stdout.read(fs * 500)
        if not b:
            break
        k = len(b) // fs
        chunks.append(np.frombuffer(b[:k * fs], np.uint8).reshape(k, H, W))
        n += k
        if progress and expect:
            progress(min(1.0, n / expect))
    p.wait()
    if n == 0:
        if hw:   # ohne Hardware-Dekodierung erneut versuchen
            ff.dbg("[Bild] Hardware-Dekodierung lieferte nichts – erneut per Prozessor")
            return fingerprints(path, info, progress, hw=False, quit=quit)
        raise RuntimeError("Video konnte nicht gelesen werden:\n" + "".join(err)[-800:])
    frames = np.concatenate(chunks)
    # Zeit des ersten Bildes relativ zum Dateianfang
    t0 = max(0.0, (v.get("start_time") or info["start_time"]) - info["start_time"])
    times = t0 + np.arange(n) / VFPS
    ff.dbg(f"[Bild] {n} Bilder ({n / VFPS:.1f} s) aus {path.split('/')[-1].split(chr(92))[-1]}, "
           f"erstes Bild bei {t0:.3f} s")
    if n / VFPS > 600:                          # kurze Stücke (Testclip) lohnen nicht
        CA.put(path, f"bild{v['rel']}", times=times, frames=frames, crop=np.array(crop or (), int), faulty=np.array(len(err)))
    return dict(times=times, frames=frames, crop=crop, faulty=len(err))


class Reading:
    """Die Bilder beider Filme lesen, während anderes läuft. wait() liefert sie, stop() bricht ab, wenn sie niemand mehr braucht"""

    def __init__(self, files, hw=True):
        self.got, self.share, self.quit = {}, [0.0] * len(files), threading.Event()

        def read(i, path, info):
            def tell(x):
                self.share[i] = x
            try:
                self.got[i] = fingerprints(path, info, tell, hw, self.quit)
            except BaseException as e:          # noqa: BLE001 – wait() wirft ihn weiter
                self.got[i] = e
        self.threads = [threading.Thread(target=read, args=(i, *f), daemon=True) for i, f in enumerate(files)]
        for t in self.threads:
            t.start()

    def wait(self, tell=lambda f: None):
        for t in self.threads:
            while t.is_alive():
                t.join(0.2)
                tell(min(self.share))
        for i in range(len(self.threads)):
            if isinstance(self.got[i], BaseException):
                raise self.got[i]
        return [self.got[i] for i in range(len(self.threads))]

    def stop(self):
        self.quit.set()


def block_vectors(frames):
    """Je Bild: Mittelwerte der Blöcke (ohne Ecken), mittelwertfrei und normiert -> float32[N, D]."""
    n = len(frames)
    b = frames.reshape(n, BH, H // BH, BW, W // BW).mean((2, 4)).astype(np.float32)
    v = b[:, MASK]
    v = v - v.mean(1, keepdims=True)
    v /= np.linalg.norm(v, axis=1, keepdims=True) + 1e-3
    return v


def region_series(frames, vec=None):
    """8 Regionen (4×2, ohne Ecken) + Bildwechsel-Stärke: Zeitreihen für den groben Abgleich."""
    n = len(frames)
    b = frames.reshape(n, BH, H // BH, BW, W // BW).mean((2, 4)).astype(np.float32)
    out = []
    for ry in (slice(0, 5), slice(4, BH)):
        for rx in (slice(0, 4), slice(4, 8), slice(8, 12), slice(12, 16)):
            m = MASK[ry, rx]
            out.append(b[:, ry, rx][:, m].mean(1))
    if vec is None:
        vec = block_vectors(frames)
    diff = np.concatenate([[0.0], 1 - (vec[1:] * vec[:-1]).sum(1)]).astype(np.float32)
    out.append(diff * 100)
    return np.stack(out)          # (9, N)


def shot_cuts(vec, times):
    """Kameraschnitte: Zeitpunkte (Dateizeit), an denen sich das Bild sprunghaft ändert."""
    if len(vec) < 3:
        return np.zeros(0)
    d = 1 - (vec[1:] * vec[:-1]).sum(1)
    k = 25
    pad = np.pad(d, (k, k), mode="edge")
    loc = np.convolve(pad, np.ones(2 * k) / (2 * k), mode="valid")[:len(d)]
    is_cut = (d > 0.25) & (d > 4 * loc + 0.05)
    idx = np.flatnonzero(is_cut)
    # Zeit des Schnitts = Beginn des ersten neuen Bildes
    return times[idx + 1]


MIRROR = (0.90, 0.12)   # so gut muss eine Einstellung gespiegelt passen, und so viel besser als ungespiegelt
SURE = 0.93             # so gut passt eine Einstellung nur an ihrem eigenen Platz
DRIFT = 120.0           # s: so weit darf ihr Platz von dem der Nachbarn abweichen


def mirrored(fE, fG, longest=4.0):
    """Einstellungen der anzupassenden Datei, die dort spiegelverkehrt sind: [(von, bis)] als Bildnummern.

    Jede Einstellung wird mit bis zu zehn Bildern im ganzen anderen Film gesucht, normal und gespiegelt. Gespiegelt gilt sie nur, wenn das deutlich
    besser passt und die Stelle dort liegt, wo auch ihre Nachbarn liegen. Ohne gespiegelte Einstellungen ändert sich nichts."""
    E, G = fE["frames"], fG["frames"]
    if len(E) < 50 or len(G) < 50:
        return []
    vE, vG, vM = block_vectors(E), block_vectors(G), block_vectors(G[:, :, ::-1])
    edges = [0, *np.searchsorted(fG["times"], shot_cuts(vG, fG["times"])).tolist(), len(G)]
    shots = [(a, b) for a, b in zip(edges, edges[1:]) if b - a >= 0.6 * VFPS]
    vE = vE[::2]                                # jedes zweite Bild genügt zum Suchen
    n, reach = len(vE), int(DRIFT * VFPS / 2)

    def find(v, k, lo=0, hi=n):
        """Wo in den Bildern lo bis hi passen die Bilder k am besten? -> (Ähnlichkeit, Bild)"""
        c, m = vE[lo:hi] @ v[k].T, hi - lo
        sc = np.zeros(m, np.float32)
        for q, i in enumerate(k):
            j = (i - k[0]) // 2
            sc[:m - j] += c[j:, q]
            sc[m - j:] -= 9
        best = int(sc.argmax())
        return float(sc[best]) / len(k), (best + lo) * 2

    got, last = [], None                        # last: so liegt die vorige sichere Einstellung. Fast immer liegt die nächste gleich
    for a, b in shots:
        # sehr gleichförmige Bilder (schwarz, Himmel) sagen nichts aus
        if G[a:b].std((1, 2)).mean() < 8:
            got.append(None)
            continue
        k = np.unique(np.linspace(0, (min(b - 2, a + int(longest * VFPS)) - a - 1) // 2, 10).astype(int)) * 2 + a + 1
        plain = None
        if last is not None:
            at = (int(k[0]) + last) // 2
            lo, hi = max(0, at - reach), min(n, at + reach + int(longest * VFPS / 2))
            plain = find(vG, k, lo, hi) if hi - lo > 4 * VFPS else None
        if plain is None or plain[0] < SURE:
            plain = find(vG, k)                 # nicht dort, wo die Nachbarn liegen: im ganzen Film
        if plain[0] >= SURE:
            last = plain[1] - int(k[0])
        got.append(([plain, (0.0, 0)], 0.0) if plain[0] >= MIRROR[0] else ([plain, find(vM, k)], float((vG[k] * vM[k]).sum(1).mean())))
    where = lambda m, ab: fE["times"][m] - fG["times"][ab[0]]
    sure = [(ab[0], where(g[0][0][1], ab)) for g, ab in zip(got, shots) if g and g[0][0][0] >= SURE]
    out = []
    for g, ab in zip(got, shots):
        if not g:
            continue
        (plain, _), (turned, m) = g[0]
        if turned < MIRROR[0] or turned - plain < MIRROR[1] or g[1] > 0.93:
            continue
        near = [d for i, d in sorted(sure, key=lambda x: abs(x[0] - ab[0]))[:12]]
        if near and abs(where(m, ab) - float(np.median(near))) <= DRIFT:
            out.append(ab)
    return out


def unmirror(fE, fG):
    """Spiegelverkehrte Einstellungen für den Vergleich umdrehen. -> (Bilder der anzupassenden Datei, [(von, bis)] in Sekunden)"""
    spans = mirrored(fE, fG)
    if not spans:
        return fG, []
    F = fG["frames"].copy()
    for a, b in spans:
        F[a:b] = F[a:b, :, ::-1]
    T = fG["times"]
    return dict(fG, frames=F), [(float(T[a]), float(T[b - 1]) + 1 / VFPS) for a, b in spans]


class VideoTrack:
    """Fingerabdrücke einer Datei, abgebildet auf die Zeitachse ihrer (ggf. tempo-korrigierten) Tonspur."""

    def __init__(self, fp, audio_start_rel, ratio=1.0):
        self.ratio = float(ratio)
        # Dateizeit -> Zeit der Tonspur (0 = erstes Ton-Sample), dann Tempo-Korrektur
        self.t = (fp["times"] - audio_start_rel) * self.ratio
        self.vec = block_vectors(fp["frames"])
        self.reg = region_series(fp["frames"], self.vec)
        self.cuts = (shot_cuts(self.vec, fp["times"]) - audio_start_rel) * self.ratio
        self.moved = 0.0        # um so viel (s) hat shift() das Bild verschoben
        self.loose = 0.0        # so weit (s) kann der Ton der Datei zusätzlich um ihr Bild schwanken

    def shift(self, dt):
        """Bild auf den Ton der Datei beziehen: Liegt ihr Ton fest um dt gegen das Bild versetzt, würden sonst alle
        Bildvergleiche beim (richtigen) Versatz des Tons das falsche Bild prüfen."""
        self.t = self.t + dt
        self.moved += dt
        self.cuts = self.cuts + dt

    def idx(self, t):
        """Bild-Index zur Zeit t (Tonspur-Zeit), -1 wenn außerhalb."""
        i = np.searchsorted(self.t, np.asarray(t), side="right") - 1
        return np.where((i >= 0) & (np.asarray(t) <= self.t[-1] + 1.0 / VFPS * self.ratio), i, -1)

    def coarse(self, n_frames, fps=100, frame_t0=0.0):
        """Regionen-Zeitreihen auf das Raster der Ton-Merkmale (100/s) gebracht: (9, n_frames)."""
        tt = np.arange(n_frames) / fps + frame_t0
        i = self.idx(tt)
        out = np.zeros((self.reg.shape[0], n_frames), np.float32)
        ok = i >= 0
        out[:, ok] = self.reg[:, i[ok]]
        return out

    def sim(self, other, t_self, t_other):
        """Bild-Ähnlichkeit (Kosinus) zwischen self bei t_self und other bei t_other (Arrays)."""
        a, b = self.idx(t_self), other.idx(t_other)
        s = np.full(len(np.atleast_1d(t_self)), np.nan, np.float32)
        ok = (a >= 0) & (b >= 0)
        s[ok] = (self.vec[a[ok]] * other.vec[b[ok]]).sum(1)
        return s


def locate_cut(vE, vG, T, dA, dB, L, srcA="de", srcB="de", win=2.5, thr=0.55):
    """Schnittstelle per Bild suchen.

    Vor T zeigt die Referenz dasselbe wie die anzupassende Datei bei t+dA, ab T+L dasselbe wie bei t+dB
    (L>0: dazwischen fehlt das Stück). Rückgabe (T_neu, Deutlichkeit 0..1, auf_Kameraschnitt) oder None.
    """
    step = 1.0 / VFPS
    ts = np.arange(T - win, T + win, step)
    Lp = max(L, 0.0)

    def side(src, d, tt):
        if src != "de":
            return np.full(len(tt), np.nan, np.float32)
        return vE.sim(vG, tt, tt + d)
    vA = side(srcA, dA, ts)
    vB = side(srcB, dB, ts + Lp)
    okA, okB = np.isfinite(vA), np.isfinite(vB)
    if okA.mean() < 0.6 and okB.mean() < 0.6:
        return None
    gA = np.where(okA, vA - thr, 0.0)
    gB = np.where(okB, vB - thr, 0.0)
    # Punktzahl für Schnitt vor Bild i: Summe gA[:i] + Summe gB[i:]
    score = np.concatenate([[0.0], np.cumsum(gA)]) + np.concatenate([np.cumsum(gB[::-1])[::-1], [0.0]])
    i = int(np.argmax(score))
    if i < 3 or i > len(ts) - 3:
        return None
    # Deutlichkeit: Vorsprung je Bild gegenüber der Ton-Position (bzw. gegenüber dem Rand des Fensters)
    ia = int(np.clip(round((T - ts[0]) / step + 0.5), 0, len(ts)))
    if abs(i - ia) >= 2:
        clarity = (score[i] - score[ia]) / abs(i - ia)
    else:
        clarity = (score[i] - max(score[0], score[-1])) / (len(ts) / 2)
    clarity = float(np.clip(clarity, 0, 1))
    Tn = float(ts[i] - step / 2)
    snapped = False
    # Szenen werden fast immer an Kameraschnitten entfernt/eingefügt: passende Schnitt-Paare bevorzugen
    # (Referenz-Schnitt bei T, ggf. bei T+L, und Schnitt in der anzupassenden Datei an der Nahtstelle).
    tol = 1.6 * step
    near = lambda arr, x: len(arr) > 0 and float(np.min(np.abs(arr - x))) <= tol
    best = None
    for c in vE.cuts[(vE.cuts > ts[0] + 3 * step) & (vE.cuts < ts[-1] - 3 * step)]:
        cnt = 1
        if L > 0.04:
            cnt += near(vE.cuts, c + L)
            cnt += near(vG.cuts, c + dA) or near(vG.cuts, c + L + dB)
        else:
            cnt += near(vG.cuts, c + dA)
            cnt += near(vG.cuts, c + dB) if abs(dB - dA) > 0.04 else 0
        ic = int(np.clip(round((c - ts[0]) / step + 0.5), 0, len(ts)))
        if score[ic] < score[i] - 1.0:      # Bild spricht klar dagegen
            continue
        key = (cnt, -abs(c - Tn))
        if best is None or key > best[0]:
            best = (key, float(c), cnt)
    if best is not None and (best[2] >= 2 or abs(best[1] - Tn) <= tol):
        if best[2] >= 2:
            clarity = max(clarity, 0.5 if best[2] >= 3 else 0.3)
        Tn, snapped = best[1], True
    return Tn, clarity, snapped


def verify_segment(vE, vG, a, b, d, every=2.0):
    """Mittlere Bild-Ähnlichkeit eines Abschnitts (Referenz a..b gegen anzupassende Datei bei t+d)."""
    if b - a < 1.0:
        return None
    ts = np.arange(a + 0.3, b - 0.3, min(every, max(0.2, (b - a) / 10)))
    best = None
    for o in (0.0,) if not vG.loose else np.linspace(-vG.loose, vG.loose, 7):
        s = vE.sim(vG, ts, ts + d + o)
        s = s[np.isfinite(s)]
        if len(s) >= 3:
            best = max(float(np.median(s)), -1.0 if best is None else best)
    return best


# ---------------------------------------------------------------------------
# Kapitel, wo die Quelle keine hat
# ---------------------------------------------------------------------------
CHAPTER, CHAPTER_LEAST = 480.0, 200.0       # s: angestrebte und kürzeste Länge


def chapters(track, env, env_hz, dur):
    """Sinnvolle Kapitelanfänge: Kamerawechsel, an denen ein anderer Schauplatz beginnt, am liebsten nach Schwarzbild oder Stille. env: Pegel der Referenz (dB).
    Rückgabe: [Zeit], beginnt mit 0; nur [0], wenn der Film zu kurz ist"""
    if dur < 3 * CHAPTER_LEAST:
        return [0.0]
    bright = track.reg[:8].mean(0)

    def mean(a, b):
        i, j = np.searchsorted(track.t, (a, b))
        m = track.vec[i:max(i + 1, j)].mean(0)
        return m / (np.linalg.norm(m) + 1e-6)
    cand = []
    for c in track.cuts[(track.cuts > CHAPTER_LEAST) & (track.cuts < dur - CHAPTER_LEAST)]:
        i = int(np.searchsorted(track.t, c))
        dark = float(bright[max(0, i - VFPS):i + VFPS // 2].min()) < 22
        k = int(c * env_hz)
        near = env[max(0, k - env_hz // 2):k + env_hz // 2 + 1] if env is not None else ()
        around = env[max(0, k - 20 * env_hz):k + 20 * env_hz] if env is not None else ()
        quiet = float(np.clip((np.median(around) - near.min()) / 20, 0, 1)) if len(near) and len(around) else 0.0
        other = 1 - float(mean(c - 25, c - 0.2) @ mean(c + 0.2, c + 25))                      # Schauplatz davor und danach
        cand.append((float(c), 1.2 * dark + quiet + 1.5 * other))
    out, pos = [0.0], 0.0
    while dur - pos > 1.5 * CHAPTER:
        near = [(s - 0.8 * abs(c - pos - CHAPTER) / CHAPTER, c) for c, s in cand if pos + CHAPTER_LEAST <= c <= pos + 1.6 * CHAPTER]
        if not near:
            pos += CHAPTER
            continue
        pos = max(near)[1]
        out.append(pos)
    return out


# ---------------------------------------------------------------------------
# Versatz laufend nachführen
# ---------------------------------------------------------------------------
TRACK_REACH = 0.5       # so weit (s) darf das Bild vom bekannten Versatz abweichen
TRACK_STAY = 2.5        # Hürde für einen Wechsel: so viel mehr „Bewegung passt“ muss der neue Versatz bieten
TRACK_MIN = 3.0         # kürzere Teilstücke (s) werden nicht eigens nachgeführt


def _motion(track, t):
    """Änderung des Bildes von t zum nächsten Raster (Bewegung und Schnitte), begrenzt auf Länge 1."""
    i, j = track.idx(t), track.idx(np.asarray(t) + 1.0 / VFPS)
    ok = (i >= 0) & (j >= 0)
    m = np.zeros((len(i), track.vec.shape[1]), np.float32)
    m[ok] = track.vec[j[ok]] - track.vec[i[ok]]
    return m


def _fit(vE, vG, a, b, d, span=0.06, step=0.01):
    """Versatz eines Teilstücks feiner als ein Bild: (Versatz, Übereinstimmung der Bewegung -1..1)."""
    t = np.arange(a, b, 1.0 / VFPS)
    mE = _motion(vE, t)
    nE = float((mE ** 2).sum())
    cand = np.arange(d - span, d + span + step / 2, step)
    c = []
    for x in cand:
        mG = _motion(vG, t + x)
        c.append(float((mE * mG).sum()) / (np.sqrt(nE * float((mG ** 2).sum())) + 1e-9))
    c = np.array(c)
    w = np.maximum(0, c - c.max() + 0.1 * abs(c.max()) + 1e-9)      # Mitte der Kuppe statt zufälliger Spitze
    return float((cand * w).sum() / w.sum()), float(c.max())


def track_offset(vE, vG, a, b, d):
    """Versatz der anzupassenden Datei im Bereich a..b laufend am Bild verfolgen (d = bekannter Versatz).

    Verglichen wird die Bewegung im Bild, nicht das Bild selbst: Ein stehendes Bild sagt nichts über den Versatz.
    Gesucht ist die wahrscheinlichste Folge von Versätzen über alle Bilder (Viterbi); ein Wechsel lohnt sich nur,
    wenn der neue Versatz die folgenden Bewegungen deutlich besser erklärt.
    Rückgabe: [(von, bis, Versatz, Übereinstimmung)]"""
    t = np.arange(a, b, 1.0 / VFPS)
    if len(t) < 2 * VFPS:
        return []
    off = np.arange(-round(TRACK_REACH * VFPS), round(TRACK_REACH * VFPS) + 1) / VFPS
    mE = _motion(vE, t)
    E = np.stack([(mE * _motion(vG, t + d + o)).sum(1) for o in off])       # Versatz x Bild
    nE = (mE ** 2).sum(1)
    # Kleine Bewegungen nicht untergehen lassen, einzelne Schnitte nicht alles bestimmen lassen
    k = 2 * VFPS
    loc = np.convolve(np.pad(nE, (k, k), mode="edge"), np.ones(2 * k + 1) / (2 * k + 1), mode="valid")[:len(t)]
    E = E / (nE + loc + 1e-4)
    S, back = E[:, 0].copy(), np.zeros((len(t), len(off)), np.int16)
    here = np.arange(len(off))
    for n in range(1, len(t)):
        m = int(np.argmax(S))
        jump = S[m] - TRACK_STAY > S
        back[n] = np.where(jump, m, here)
        S = np.where(jump, S[m] - TRACK_STAY, S) + E[:, n]
    path = np.empty(len(t), int)
    path[-1] = int(np.argmax(S))
    for n in range(len(t) - 1, 0, -1):
        path[n - 1] = back[n, path[n]]
    edges = np.concatenate([[0], np.flatnonzero(np.diff(path)) + 1, [len(t)]])
    out = []
    for i, j in zip(edges, edges[1:]):
        x, y = float(t[i]), float(t[j - 1]) + 1.0 / VFPS
        o, c = _fit(vE, vG, x, y, d + off[path[i]])
        if out and (abs(o - out[-1][2]) < 0.03 or y - x < TRACK_MIN):       # kein echter Wechsel bzw. zu kurz
            x = out[-1][0]
            o, c = _fit(vE, vG, x, y, out[-1][2]) if y - x > 0.2 else out[-1][2:]
            out[-1] = (x, y, o, c)
        else:
            out.append((x, y, o, c))
    if len(out) > 1 and out[0][1] - out[0][0] < TRACK_MIN:
        out[1] = (out[0][0],) + out[1][1:]
        out.pop(0)
    out[-1] = (out[-1][0], b) + out[-1][2:]
    return out


# ---------------------------------------------------------------------------
# Umgeschnittene Fassungen: Einstellung für Einstellung zuordnen
# ---------------------------------------------------------------------------
SHOT_JUMP = 9.0         # Hürde für einen Wechsel des Versatzes (in „Bildern, die klar passen“)
SHOT_NONE = 0.30        # so viel zählt ein Bild, das nirgends passt (dann bleibt die Referenz)


def align_shots(vE, vG, a, b, lo, hi):
    """Referenz a..b Bild für Bild den Stellen der anzupassenden Datei mit Versatz lo..hi zuordnen.

    Die grobe Suche vergleicht 10-s-Blöcke; in umgeschnittenen Fassungen haben kurze Einstellungen aber eigene Versätze.
    Gesucht ist die beste Folge über alle Bilder: Aussehen und Bewegung müssen passen, jeder Wechsel kostet etwas, und
    wo nichts passt, ist „nicht vorhanden“ besser als ein falscher Treffer.
    Rückgabe: [(von, bis, Versatz oder None, Güte 0..1)]"""
    step = 1.0 / VFPS
    t = np.arange(a, b, step)
    off = np.arange(lo, hi + step / 2, step)
    if len(t) < 5 or len(off) < 1:
        return []
    tg = np.arange(len(t) + len(off) - 1) * step + a + lo        # Bild n bei Versatz m = Rasterbild n + m
    iE, iG = vE.idx(t), vG.idx(tg)
    XE, XG = vE.vec[np.maximum(iE, 0)] * (iE >= 0)[:, None], vG.vec[np.maximum(iG, 0)] * (iG >= 0)[:, None]
    ME, MG = _motion(vE, t), _motion(vG, tg)
    look = XE @ XG.T
    nE, nG = (ME ** 2).sum(1), (MG ** 2).sum(1)
    k = VFPS
    smooth = lambda x: np.convolve(np.pad(x, (k, k), mode="edge"), np.ones(2 * k + 1) / (2 * k + 1), mode="valid")
    move = (ME @ MG.T) / (0.5 * (nE[:, None] + nG[None, :]) + smooth(nE)[:, None] + 2e-3)
    rows = np.arange(len(t))[:, None]
    cols = rows + np.arange(len(off))[None, :]
    # Aussehen: gleiche Einstellung hat meist > 0,9; Bewegung entscheidet zwischen ähnlichen Einstellungen
    score = np.clip((look[rows, cols] - 0.70) / 0.25, -1.0, 1.0) + 1.5 * move[rows, cols]
    n = len(off)
    S = np.concatenate([score[0], [SHOT_NONE]])
    back = np.zeros((len(t), n + 1), np.int32)
    here = np.arange(n + 1)
    for i in range(1, len(t)):
        m = int(np.argmax(S))
        up = S[m] - SHOT_JUMP > S
        back[i] = np.where(up, m, here)
        S = np.where(up, S[m] - SHOT_JUMP, S)
        S[:n] += score[i]
        S[n] += SHOT_NONE
    path = np.empty(len(t), int)
    path[-1] = int(np.argmax(S))
    for i in range(len(t) - 1, 0, -1):
        path[i - 1] = back[i, path[i]]
    cut = np.concatenate([[0], np.flatnonzero(np.diff(path)) + 1, [len(t)]])
    out = []
    for i, j in zip(cut, cut[1:]):
        m = path[i]
        x, y = float(t[i]), float(t[j - 1] + step)
        if m == n:
            out.append((x, y, None, 0.0))
        else:
            q = float(np.median(look[np.arange(i, j), np.arange(i, j) + m]))
            out.append((x, y, float(off[m]), max(0.0, q)))
    return out
