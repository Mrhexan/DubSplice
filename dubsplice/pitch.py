"""Tonhöhe zweier Fassungen vergleichen: Klingt gemeinsame Musik gleich hoch, und schwankt sie (Leiern)?

Töne, die in beiden Spuren zugleich klingen, liegen im Spektrum an derselben Stelle. Das Verhältnis ihrer Frequenzen zeigt auf ein paar Promille
genau, ob eine Fassung höher klingt. Weil das Original immer mitläuft, stört sein eigenes Vibrato nicht."""
import numpy as np

SR, N, HOP = 8000, 2048, 256            # 256 ms Fenster, alle 32 ms
LOW, HIGH = 180.0, 1800.0               # Hz: hier liegen Töne der Musik, darunter Brummen, darüber Rauschen
WOW = 0.3                               # Prozent: ab hier hört man das Leiern an langen Tönen (saubere Aufnahmen: unter 0,2)
EDGE = 0.1                              # so viel vom Film gilt als Anfang und Ende: Dort ist der Ton oft vom Original geliehen
FAR = 0.075                             # so weit (relativ) wird gesucht, etwas mehr als ein Halbton


def _tones(x, at, frames):
    """Genaue Frequenzen und Stärken der Spektrumsspitzen je Fenster: [(f, a)]"""
    w = np.hanning(N)
    i = at[:, None] + np.arange(N)[None]
    A = np.abs(np.fft.rfft(x[i] * w, axis=1)) + 1e-9
    out = []
    lo, hi = int(LOW * N / SR), int(HIGH * N / SR)
    for a in A:
        b = a[lo - 1:hi + 2]
        top = np.flatnonzero((b[1:-1] > b[:-2]) & (b[1:-1] >= b[2:]) & (b[1:-1] > 0.08 * b.max()) & (b[1:-1] > 6 * np.median(b))) + 1
        if not len(top):
            out.append((np.zeros(0), np.zeros(0)))
            continue
        p, q, r = (np.log(b[top + k]) for k in (-1, 0, 1))
        d = np.clip(0.5 * (p - r) / (p - 2 * q + r - 1e-12), -0.5, 0.5)           # Scheitel der Parabel durch drei Werte
        out.append(((top + d + lo - 1) * SR / N, b[top]))
    return out


def _ratio(a, b, grid):
    """Bei welchem Verhältnis passen die Spitzen von b am besten auf die von a? Punkte je Wert von grid."""
    (fa, wa), (fb, wb) = a, b
    if len(fa) < 3 or len(fb) < 3:
        return None
    wa, wb = np.sqrt(wa / wa.max()), np.sqrt(wb / wb.max())
    r = np.log(fb[None, :] / fa[:, None])
    s = np.exp(-0.5 * ((r[:, :, None] - grid[None, None, :]) / 0.0025) ** 2)
    return (s.max(1) * wa[:, None]).sum(0) / wa.sum()


def _spread(x, n):
    """Größter Wert im Umkreis von n Werten"""
    return np.lib.stride_tricks.sliding_window_view(np.pad(x, n, mode="edge"), 2 * n + 1).max(1)


def compare(D, O, offset=0.0, pieces=90, say=lambda f: None):
    """D neue Spur, O Original (8 kHz, mono); offset: D liegt so viele Sekunden später. Zahl oder Funktion der Zeit im Original.
    Rückgabe: dict(ratio=Tonhöhe von D gegen O, sure, n=verwertbare Stellen, wow=Schwankung in Prozent oder None)"""
    off = offset if callable(offset) else lambda t: offset
    grid = np.linspace(-FAR, FAR, 601)
    dur, votes, wow = min(len(D), len(O)) / SR, [], []
    for k, t in enumerate(np.linspace(0.03, 0.97, pieces) * dur):
        say(k / pieces)
        o = off(t)
        if o is None:
            continue
        i, j, m = int(t * SR), int((t + o) * SR), 4 * SR
        if min(i, j) < 0 or i + m + N > len(O) or j + m + N > len(D) or min(np.abs(O[i:i + m]).max(), np.abs(D[j:j + m]).max()) < 0.003:
            continue
        at = np.arange(0, m, HOP * 2)
        a, b = _tones(O[i:i + m + N], at, None), _tones(D[j:j + m + N], at, None)
        s = [x for x in (_ratio(p, q, grid) for p, q in zip(a, b)) if x is not None]
        if len(s) < 0.6 * len(at):
            continue
        each, s = s, np.mean(s, 0)
        g = int(s.argmax())
        rest = np.delete(s, slice(max(0, g - 48), g + 49))
        if s[g] < 0.45 or s[g] < 1.25 * rest.max():
            wide = np.mean([_spread(x, 40) for x in each], 0)               # leiert es stark, wandert die Spitze von Fenster zu Fenster
            g = int(np.flatnonzero(wide >= wide.max() - 0.02).mean())
            rest = np.delete(wide, slice(max(0, g - 130), g + 131))
            if wide[g] < 0.62 or not len(rest) or wide[g] < 1.3 * rest.max():         # Sprache oder Geräusch: kein gemeinsamer Ton
                continue
        votes.append((grid[g], t / dur))
        near = grid[g] + np.linspace(-0.02, 0.02, 161)
        line = [x for x in (_ratio(p, q, near) for p, q in zip(a, b)) if x is not None]
        line = np.array([near[int(x.argmax())] for x in line if x.max() > 0.5])
        if len(line) >= 0.7 * len(at):
            line = line - np.convolve(np.pad(line, 12, mode="edge"), np.ones(25) / 25, "valid")
            wow.append(float(np.percentile(np.abs(line), 70)))
    if len(votes) < 6:
        return dict(ratio=1.0, sure=False, n=len(votes), wow=None)
    mids = [x for x in votes if EDGE <= x[1] <= 1 - EDGE]
    v = np.array([x for x, _ in (mids if len(mids) >= 6 else votes)])
    mid = float(np.median(v))
    same = np.abs(v - mid) < 0.006
    return dict(ratio=float(np.exp(np.median(v[same]))), sure=bool(same.sum() >= 6 and same.mean() >= 0.6), n=len(v), wow=100 * float(np.median(wow)) if len(wow) >= 6 else None)


def words(ratio):
    h = 12 * np.log2(ratio)
    return f"{abs(h):.1f} Halbtöne zu {'hoch' if h > 0 else 'tief'}".replace(".", ",")
