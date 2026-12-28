"""Synchronfassungen verstehen: gleiche Stimmen oder neu eingesprochen, Einsatzzeiten der Dialoge, fremde Sprache mitten in der Spur, Art der Spur."""
import numpy as np

from . import control as CT, ff

SR, HOP, N = 8000, 320, 1024
BANDS = ((300, 450), (450, 700), (700, 1050), (1050, 1550), (1550, 2200), (2200, 3200))
SAME_VOICES, OTHER_VOICES = 0.7, 0.55       # Mitte der Ähnlichkeit: darüber dieselbe Aufnahme, darunter eine andere


def _shape(x):
    """Verlauf der Sprachbänder (logarithmisch), 25 Werte je Sekunde."""
    f = np.fft.rfftfreq(N, 1 / SR)
    if len(x) < N + 10 * HOP:
        return None
    S = np.abs(np.fft.rfft(np.lib.stride_tricks.sliding_window_view(x, N)[::HOP] * np.hanning(N).astype(np.float32), axis=1)) ** 2
    return np.log(np.stack([S[:, (f >= a) & (f < b)].sum(1) for a, b in BANDS], 1) + 1e-6)


def alike(x, y, wiggle=3):
    """Ähnlichkeit zweier Sprachstücke, −1 bis 1. Lautstärke, Klangfarbe und Rauschen zählen kaum, kleine Verschiebungen auch nicht."""
    a, b = _shape(x), _shape(y)
    if a is None or b is None:
        return 0.0
    n = min(len(a), len(b))
    a, b, best = a[:n], b[:n], -1.0
    for k in range(-wiggle, wiggle + 1):
        p, q = (a[k:], b[:n - k]) if k >= 0 else (a[:k], b[-k:])
        p, q = p - p.mean(0), q - q.mean(0)
        best = max(best, float((p * q).sum() / np.sqrt((p * p).sum() * (q * q).sum() + 1e-9)))
    return best


def same_voices(A, B, voice, offset=lambda t: 0.0, every=20.0, length=6.0):
    """Sprechen in A und B dieselben Aufnahmen? offset(t): Versatz von B gegenüber A. Rückgabe: dict(same=True | False | None, score, n)."""
    out = []
    for t in np.arange(30.0, min(len(A), len(B)) / SR - 30, every):
        if (voice[int(t * CT.HZ):int((t + length) * CT.HZ)] > 0.5).mean() < 0.6:
            continue
        o = offset(t)
        if o is None:
            continue
        x, y = A[int(t * SR):int((t + length) * SR)], B[int(max(0, t + o) * SR):int(max(0, t + length + o) * SR)]
        if min(np.abs(x).max(initial=0), np.abs(y).max(initial=0)) > 1e-3:
            out.append(alike(x, y))
    if len(out) < 8:
        return dict(same=None, score=None, n=len(out))
    m = float(np.median(out))
    return dict(same=True if m >= SAME_VOICES else False if m <= OTHER_VOICES else None, score=round(m, 2), n=len(out))


# ---------------------------------------------------------------------------- Einsatzzeiten
def phrases(p, gap=0.45, least=0.4):
    """Äußerungen einer Spur als [(von, bis)] in Sekunden."""
    e = np.flatnonzero(np.diff(np.concatenate([[0], (np.asarray(p) > 0.5).astype(np.int8), [0]]))) / CT.HZ
    out = []
    for a, b in zip(e[::2], e[1::2]):
        if out and a - out[-1][1] < gap:
            out[-1][1] = float(b)
        else:
            out.append([float(a), float(b)])
    return [(a, b) for a, b in out if b - a >= least]


def timing(pO, pD, shift=0.0, reach=1.5):
    """Setzen die Synchronstimmen mit dem Original ein? Je Äußerung des Originals das zeitlich passende Gegenstück. Rückgabe: dict(n, start, spread,
    near, longer, odd=[(Zeit, Unterschied)]) oder None. start > 0: die Synchronfassung setzt später ein; longer: Unterschied der Sprechdauer."""
    O, D = phrases(pO), phrases(np.asarray(pD))
    if len(O) < 30 or len(D) < 30:
        return None
    starts = np.array([a - shift for a, _ in D])
    got = []
    for i, (a, b) in enumerate(O):
        if i and a - O[i - 1][1] < 0.8:                    # nur nach einer deutlichen Pause ist klar, welcher Einsatz gemeint ist
            continue
        k = int(np.argmin(np.abs(starts - a)))
        if abs(starts[k] - a) <= reach and (k == 0 or D[k][0] - D[k - 1][1] >= 0.5):
            got.append((a, float(starts[k] - a), (D[k][1] - D[k][0]) - (b - a)))
    if len(got) < 20:
        return None
    s = np.array([g[1] for g in got])
    mid = float(np.median(s))
    return dict(n=len(got), start=round(mid, 2), spread=round(float(np.percentile(np.abs(s - mid), 90)), 2), near=round(float((np.abs(s - mid) <= 0.3).mean()), 2),
                longer=round(float(np.median([g[2] for g in got])), 2), odd=[(g[0], round(g[1], 2)) for g in got if abs(g[1] - mid) > 0.8])


def timing_words(t):
    num = lambda x: f"{abs(x):.2f}".replace(".", ",")
    way = "gleichzeitig mit dem" if abs(t["start"]) < 0.06 else f"{num(t['start'])} s {'später' if t['start'] > 0 else 'früher'} als das"
    return f"Die Dialoge setzen im Mittel {way} Original ein, {t['near'] * 100:.0f} % davon auf 0,3 s genau ({t['n']} Einsätze verglichen)."


# ---------------------------------------------------------------------------- Sprache im Verlauf
def language_map(x, voice, model="small", log=lambda m: None, progress=None, every=120.0):
    """Gesprochene Sprache entlang der Spur (x: Mono, 8 kHz): [(Zeit, Kürzel, Sicherheit)]. Leer ohne Spracherkennung."""
    from . import speech as SP
    if voice is None or not SP.whisper_available():
        return []
    m = SP.full_model(model, log)
    if not hasattr(m, "detect_language"):
        return []
    out, L = [], 25.0
    for t0 in np.arange(0, len(x) / SR - L, every):
        # in jedem Abschnitt die Stelle mit dem meisten Text
        c = [((voice[int(t * CT.HZ):int((t + L) * CT.HZ)] > 0.5).mean(), t) for t in np.arange(t0, min(t0 + every, len(x) / SR - L), 5.0)]
        share, t = max(c, default=(0, 0))
        if share < 0.3:
            continue
        if ff.CANCEL.is_set():
            raise ff.Cancelled()
        y = SP.resample_to_16k(x[int(t * SR):int((t + L) * SR)], SR)
        code, p = m.detect_language(y / (np.abs(y).max() + 1e-6) * 0.8)[:2]
        out.append((float(t), code, float(p)))
        if progress:
            progress(t / (len(x) / SR))
    return out


def foreign_spans(found, want, length=25.0):
    """Stellen in einer anderen Sprache als want: [(von, bis, Kürzel)]. Leicht verwechselbare Sprachen und unsichere Messungen zählen nicht."""
    from . import quality as QL
    return [(t, t + length, code) for t, code, p in found if p >= 0.8 and QL.other_language((code, p), want)]


# ---------------------------------------------------------------------------- Art der Spur
def kind(A, B, vA, vB):
    """Was ist B, verglichen mit der Hauptspur A derselben Datei? "same" (gleicher Ton), "commentary" (jemand spricht über den Film),
    "described" (Hörfassung: gleicher Ton, dazu eine Stimme in den Pausen) oder "other" (z. B. eine andere Sprache)."""
    n = min(len(A), len(B)) // SR - 10
    if n < 120 or vA is None or vB is None:
        return None
    alike_, quiet_talk, talk_b = [], [], []
    for t in np.arange(20.0, n - 10, max(10.0, n / 120)):
        i, j = int(t * SR), int((t + 6) * SR)
        a, b = vA[int(t * CT.HZ):int((t + 6) * CT.HZ)] > 0.5, vB[int(t * CT.HZ):int((t + 6) * CT.HZ)] > 0.5
        talk_b.append(b.mean())
        if a.mean() > 0.5:
            alike_.append(alike(A[i:j], B[i:j]))
        if a.mean() < 0.1:
            quiet_talk.append(b.mean() > 0.4)
    if len(alike_) < 8:
        return None
    s, q = float(np.median(alike_)), float(np.mean(quiet_talk)) if len(quiet_talk) >= 5 else 0.0
    if s >= SAME_VOICES:
        return "described" if q > 0.3 else "same"
    return "commentary" if np.mean(talk_b) > 0.55 and q > 0.5 else "other"
