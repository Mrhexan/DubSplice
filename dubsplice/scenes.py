"""Klang je Stelle: eine Tonspur in Fenstern von zehn Sekunden messen und zwei Spuren derselben Zeitachse vergleichen.

Eine Note für den ganzen Film verdeckt, wo es schlecht klingt. Hier bekommt jedes Fenster eigene Werte: wie deutlich die Stimmen über dem
Hintergrund liegen, Höhen, Rauschen, Übersteuerung, Mono oder Stereo und ein grobes Klangbild."""
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from . import ff

SR, WIN = 48000, 10.0
NFFT = 2048
EDGES = (100, 250, 500, 1000, 2000, 3500, 6000, 10000, 16000)       # Bänder des groben Klangbilds (Hz)
MONO, WIDE = -42.0, -24.0               # Seitenanteil in dB: darunter mono, darüber stereo


def _db(x):
    return 10 * np.log10(np.maximum(x, 1e-12))


def measure(path, rel=0, voice=None, hz=31.25, progress=None, pre=()):
    """Messwerte je Fenster: dict(t=Beginn, level, speech, back, clear, treble, hiss, clips, side, bands). voice: Sprechwahrscheinlichkeit
    dieser Spur, hz Werte je Sekunde, oder eine Funktion, die sie am Ende liefert (so läuft das Lesen schon, während die Stimmen noch gesucht werden). Pegel in dB, wo sich nichts messen lässt nan."""
    info = ff.probe(path)
    a = info["audio"][rel]
    ch = 2 if a["channels"] >= 2 else 1
    st = ff.PCMStream(ff.decode_cmd(path, rel, SR, layout="stereo" if ch == 2 else "mono", pre_filters=list(pre)), ch, 1)
    n, per = int(WIN * SR), int(WIN * SR) // NFFT
    f = np.fft.rfftfreq(NFFT, 1 / SR)
    band = [(f >= x) & (f < y) for x, y in zip(EDGES, EDGES[1:])]
    talk = (f >= 200) & (f < 4000)
    w = np.hanning(NFFT).astype(np.float32)
    total = max(1.0, a["duration"] or info["duration"] or 1.0)

    def one(q):
        k, x = q
        # verdrehte Kanäle löschen sich beim Mischen aus: dann nur einen nehmen
        m = x.mean(1) if ch == 2 and np.abs(x.sum(1)).mean() > 0.3 * np.abs(x).sum(1).mean() else x[:, 0]
        S = np.abs(np.fft.rfft(m[:per * NFFT].reshape(per, NFFT) * w, axis=1)) ** 2 / (NFFT * NFFT * 0.1875)
        e, t0 = S[:, talk].sum(1), k * WIN
        r = dict(t=t0, level=float(_db((x * x).mean())), speech=np.nan, back=np.nan, clear=np.nan, treble=np.nan, hiss=np.nan, side=np.nan, bands=np.full(len(band), np.nan))
        if voice is not None:
            r["e"] = e
        if r["level"] > -60:
            loud, soft = S[e >= np.percentile(e, 60)].mean(0), S[e <= np.percentile(e, 10)].mean(0)
            r["bands"] = np.array([_db(loud[b].mean()) for b in band])
            L, Q = _db(np.convolve(loud, np.ones(7) / 7, "same")), _db(np.convolve(soft, np.ones(7) / 7, "same"))
            mid = L[(f > 300) & (f < 3000)].mean()
            up = np.flatnonzero((L > mid - 60) & (L > Q + 6) & (f < 23000))
            r["treble"] = float(f[up[-1]]) if len(up) else np.nan
            r["hiss"] = float(Q[(f > 3000) & (f < 9000)].mean() - mid)
            if ch == 2:
                r["side"] = float(_db(((x[:, 0] - x[:, 1]) ** 2).mean()) - _db((x.sum(1) ** 2).mean()))
        hot = (np.abs(x) >= 0.985).any(1)
        r["clips"] = int((hot[2:] & hot[1:-1] & hot[:-2] & ~np.concatenate([[False], hot[:-3]])).sum())
        return r

    out, rest, k = [], np.zeros((0, ch), np.float32), 0
    ex = ThreadPoolExecutor(4)                      # die Fenster wissen nichts voneinander
    try:
        while True:
            if ff.CANCEL.is_set():
                raise ff.Cancelled()
            while len(rest) < 12 * n and not st.eof:
                rest = np.concatenate([rest, st._pull(SR * 30)])
            m = min(12, len(rest) // n)
            if not m:
                break
            out += ex.map(one, [(k + i, rest[i * n:(i + 1) * n]) for i in range(m)])
            rest, k = rest[m * n:], k + m
            if progress:
                progress(min(1.0, k * WIN / total))
    finally:
        ex.shutdown(wait=True, cancel_futures=True)
        st.close()
    said = voice() if callable(voice) else voice
    for r in out:
        e = r.pop("e", None)
        if e is None or said is None or not len(said):
            continue
        i = np.clip(((r["t"] + (np.arange(per) + 0.5) * NFFT / SR) * hz).astype(int), 0, len(said) - 1)
        on, off = said[i] > 0.7, said[i] < 0.15
        if on.sum() >= 1.5 * SR / NFFT:
            r["speech"] = float(_db(e[on].mean()))
            if off.sum() >= 1.0 * SR / NFFT:
                r["back"] = float(_db(e[off].mean()))
                r["clear"] = r["speech"] - r["back"]
    keys = ("t", "level", "speech", "back", "clear", "treble", "hiss", "clips", "side")
    d = {q: np.array([x[q] for x in out], np.float64) for q in keys}
    d["bands"] = np.array([x["bands"] for x in out]).reshape(-1, len(band))
    return d


def _runs(mask, least=1):
    e = np.flatnonzero(np.diff(np.concatenate([[0], np.asarray(mask).astype(np.int8), [0]])))
    return [(int(a), int(b)) for a, b in zip(e[::2], e[1::2]) if b - a >= least]


def _med(x, k):
    """Gleitender Median über 2k+1 Fenster, Lücken werden übergangen."""
    out = np.full(len(x), np.nan)
    for i in range(len(x)):
        v = x[max(0, i - k):i + k + 1]
        v = v[np.isfinite(v)]
        if len(v) > k // 2:
            out[i] = np.median(v)
    return out


def unclear(d, o=None):
    """Stellen, an denen die Stimmen im Hintergrund untergehen: [(von, bis)]. Ist es im Original ebenso, gehört es zum Film."""
    bad = d["clear"] < 3
    if o is not None:
        n = min(len(bad), len(o["clear"]))
        ref = np.concatenate([o["clear"][:n], np.full(len(bad) - n, np.nan)])
        bad = bad & np.isfinite(ref) & (d["clear"] < ref - 9)
    return [(a * WIN, b * WIN) for a, b in _runs(bad, 2)]


def distorted(d, least=25):
    """Übersteuerte Stellen: [(von, bis)]"""
    return [(a * WIN, b * WIN) for a, b in _runs(d["clips"] >= least)]


def width_changes(d):
    """Wechsel zwischen Mono und Stereo: [Zeit]. Nur, wo beides länger anhält."""
    s = _med(d["side"], 1)
    kind = np.where(s < MONO, 0, np.where(s > WIDE, 1, -1))
    parts = sorted([(a, b, k) for k in (0, 1) for a, b in _runs(kind == k, 3)])
    return [float(y[0] * WIN) for x, y in zip(parts, parts[1:]) if x[2] != y[2] and y[0] - x[1] <= 3]


def timbre_changes(d, o):
    """Stellen, an denen die Spur gegenüber dem Original dauerhaft anders zu klingen beginnt: [(Zeit, Stärke in dB)].
    Verglichen werden die Bänder über 500 Hz, die Lautstärke zählt nicht."""
    n = min(len(d["t"]), len(o["t"]))
    x = d["bands"][:n, 2:] - o["bands"][:n, 2:]
    if n < 24 or np.isfinite(x).all(1).sum() < 20:
        return []
    x = x - x.mean(1, keepdims=True)
    k, out, step = 9, [], np.zeros(n)               # anderthalb Minuten davor gegen anderthalb danach
    for i in range(k, n - k):
        a, b = x[i - k:i], x[i:i + k]
        a, b = a[np.isfinite(a).all(1)], b[np.isfinite(b).all(1)]
        if len(a) >= 6 and len(b) >= 6:
            gap = np.median(a, 0) - np.median(b, 0)
            wobble = np.maximum(np.median(np.abs(a - np.median(a, 0)), 0), np.median(np.abs(b - np.median(b, 0)), 0))
            step[i] = np.sqrt(np.mean(np.maximum(np.abs(gap) - 2 * wobble, 0) ** 2))
    while step.max() >= 7:
        i = int(step.argmax())
        out.append((float(i * WIN), float(step[i])))
        step[max(0, i - k):i + k + 1] = 0
    return sorted(out)


def other_music(d, o, off, voices, hz=31.25, least=30.0):
    """Stellen ohne Stimmen, an denen beide Spuren laut sind, aber nichts gemeinsam haben: [(von, bis)]. off: Messungen (Zeit, Versatz, Güte)."""
    if not len(off):
        return []
    talk = lambda p, t: float((p[int(t * hz):int((t + 8) * hz)] > 0.5).mean()) if len(p) > t * hz + 8 else 1.0
    lev = lambda x, t: x["level"][min(len(x["level"]) - 1, int((t + 4) // WIN))]
    odd = [q < 7 and max(talk(p, t) for p in voices) < 0.1 and lev(d, t) > -38 and lev(o, t) > -38 for t, _, q in off]
    step = float(np.median(np.diff(off[:, 0]))) if len(off) > 1 else 2.0
    return [(float(off[a, 0]), float(off[b - 1, 0] + 8)) for a, b in _runs(odd, max(1, int((least - 8) / step)))]


def points(d):
    """Note je Fenster, 0 bis 100; nan, wo es nichts zu bewerten gibt."""
    p = np.full(len(d["t"]), 100.0)
    t, h = np.nan_to_num(d["treble"], nan=20000), np.nan_to_num(d["hiss"], nan=-90)
    p -= np.where(t < 5000, 30, np.where(t < 8000, 16, np.where(t < 11000, 6, 0)))
    p -= np.where(h > -22, 22, np.where(h > -30, 10, 0))
    p -= np.where(d["clips"] >= 100, 30, np.where(d["clips"] >= 25, 15, 0))
    c = np.nan_to_num(d["clear"], nan=30)
    p -= np.where(c < 3, 20, np.where(c < 6, 8, 0))
    p[d["level"] < -60] = np.nan
    return p


def better(a, b, least=20.0, lead=25.0):
    """Wo klingt b deutlich besser als a? [(von, bis, Vorsprung)], nur zusammenhängende Stellen ab least Sekunden."""
    n = min(len(a["t"]), len(b["t"]))
    gap = _med(points(b)[:n] - points(a)[:n], 1)
    return [(i * WIN, j * WIN, float(np.nanmedian(gap[i:j]))) for i, j in _runs(np.nan_to_num(gap) >= lead, int(np.ceil(least / WIN)))]
