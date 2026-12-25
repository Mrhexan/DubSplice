"""Schiefer Tonkopf: Bei Bandaufnahmen liegen links und rechts oft um Bruchteile einer Millisekunde auseinander. Zusammengemischt löschen sich dann
die Höhen aus. Gemessen wird nur, wenn beide Kanäle dieselbe Aufnahme sind: Bei echtem Stereo gehören Laufzeitunterschiede zum Klang."""
import numpy as np

LEAST, MOST = 35e-6, 1e-3        # s: weniger hört man nicht, mehr kommt von etwas anderem
FINE = 192000                    # Hz: so fein wird ausgeglichen (5 Mikrosekunden)


def skew(pieces, sr):
    """Um wie viele Sekunden liegt der linke Kanal hinter dem rechten? None, wenn es nichts auszugleichen gibt oder es echtes Stereo ist."""
    lag, like = [], []
    for x in pieces:
        x = x[:sr * 4, :2]
        if len(x) < sr or min(x[:, 0].std(), x[:, 1].std()) < 1e-3:
            continue
        N = 1 << int(np.ceil(np.log2(2 * len(x))))
        f = np.fft.rfftfreq(N, 1 / sr)
        band = (f > 300) & (f < min(9000, sr * 0.45))
        L, R = (np.fft.rfft(x[:, c], N) * band for c in (0, 1))
        c = np.fft.irfft(L * np.conj(R), N * 8) * 8
        m = int(MOST * sr * 8)
        c = np.concatenate([c[-m:], c[:m + 1]]) / (np.sqrt((np.abs(L) ** 2).sum() * (np.abs(R) ** 2).sum()) * 2 / N + 1e-12)
        k = int(c.argmax())
        lag.append((k - m) / (sr * 8))
        like.append(float(c[k]))
    if len(lag) < 6:
        return None
    lag, like = np.array(lag), np.array(like)
    mid = float(np.median(lag))
    if np.median(like) < 0.9 or abs(mid) < LEAST or abs(mid) > 0.95 * MOST or np.mean(np.abs(lag - mid) < 25e-6) < 0.7:
        return None
    return mid


def filters(s):
    """ffmpeg-Filter, der den früheren Kanal um s Sekunden aufhält"""
    n = round(abs(s) * FINE)
    return [f"aresample={FINE}", f"adelay=delays={f'0S|{n}S' if s > 0 else f'{n}S|0S'}"] if n else []


def measure(path, stream):
    """skew() einer Tonspur an zwanzig Stellen"""
    from . import quality as QL
    dur = stream["duration"] or 0
    ps = [QL._piece(path, stream["rel"], 2, t) for t in (np.linspace(0.03, 0.95, 20) * dur if dur > 150 else np.arange(0, max(1, dur - 6), 6))]
    return skew([p for p in ps if p is not None], QL.SR)
