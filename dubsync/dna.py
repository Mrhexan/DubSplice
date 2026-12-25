"""Fingerabdruck der Sprache: ein Tonstück in vielen Filmen wiederfinden, dieselbe Synchronfassung erkennen.

Je Spur werden sechs Sprachbänder, 25-mal je Sekunde, als kleine Zahlen gespeichert (rund 0,8 MB je Film). Das übersteht dumpfen, verrauschten und
leisen Ton. Was gesagt wird, lässt sich daraus nicht zurückgewinnen."""
import numpy as np

from . import cache as CA, control as CT, dubs as DU, ff

HZ = DU.SR / DU.HOP
FOUND = 0.72            # ab dieser Übereinstimmung ist es dieselbe Aufnahme


def shape(path, rel=0):
    """Sprachbänder einer Spur, (n, 6) Werte als int8."""
    old = CA.get(path, f"dna{rel}")
    if old is not None and "f" in old:
        return old["f"]
    x = ff.read_all_mono(path, rel, DU.SR)
    parts = []
    for i in range(0, max(1, len(x) - DU.N), DU.SR * 300):                         # in Stücken, sonst wird der Speicher knapp
        s = DU._shape(x[i:i + DU.SR * 300 + DU.N - DU.HOP])
        if s is not None:
            parts.append(np.clip(np.round(s * 8), -127, 127).astype(np.int8))
    f = np.concatenate(parts) if parts else np.zeros((0, 6), np.int8)
    if len(f) > 300 * HZ:
        CA.put(path, f"dna{rel}", f=f)
    return f


def find(piece, whole):
    """Stück (n, 6) im Ganzen suchen: (Übereinstimmung −1 bis 1, Zeit in s)."""
    p, w = piece.astype(np.float32), whole.astype(np.float32)
    n, m = len(p), len(w)
    if n < 25 or m < n:
        return 0.0, 0.0
    p = p - p.mean(0)
    N = 1 << int(np.ceil(np.log2(m + n)))
    top = np.zeros(m - n + 1)
    var = np.zeros(m - n + 1)
    for b in range(p.shape[1]):
        c = np.fft.irfft(np.fft.rfft(w[:, b], N) * np.conj(np.fft.rfft(p[:, b], N)), N)[:m - n + 1]
        s1, s2 = (np.concatenate([[0.0], np.cumsum(w[:, b].astype(np.float64) ** k)]) for k in (1, 2))
        top += c
        var += (s2[n:] - s2[:-n]) - (s1[n:] - s1[:-n]) ** 2 / n
    q = top / np.sqrt(np.maximum(var, 1e-6) * float((p * p).sum()) + 1e-9)
    k = int(q.argmax())
    return float(q[k]), k / HZ


def find_any(piece, whole):
    """Wie find, auch wenn eine Fassung im PAL-Tempo läuft."""
    best = find(piece, whole)
    for r in (25 / 24000 * 1001, 24000 / 1001 / 25):
        if best[0] >= 0.85:
            break
        n = int(len(piece) * r)
        i = np.linspace(0, len(piece) - 1, n)
        p = np.stack([np.interp(i, np.arange(len(piece)), piece[:, b].astype(np.float32)) for b in range(piece.shape[1])], 1)
        best = max(best, find(p, whole))
    return best


def search(clip, paths, rel=0):
    """Tonstück (Datei, ab etwa 3 s) in Filmen suchen: [(Übereinstimmung, Pfad, Spur, Zeit)], beste zuerst."""
    p = shape(clip, rel)
    if len(p) < 3 * HZ:
        raise RuntimeError("Das Tonstück ist zu kurz. Es braucht mindestens drei Sekunden mit Sprache.")
    p, out = p[:int(30 * HZ)], []
    for f in paths:
        for a in ff.probe(f)["audio"]:
            q, t = find_any(p, shape(f, a["rel"]))
            if q >= FOUND:
                out.append((round(q, 2), f, a["rel"], t))
    return sorted(out, key=lambda x: -x[0])


def same_dub(a, ra, b, rb, tries=14):
    """Enthalten zwei Dateien dieselbe Synchronfassung, auch bei anderem Schnitt? Rückgabe: (Anteil wiedergefundener Stellen, Zahl der Stellen)."""
    A, B = shape(a, ra), shape(b, rb)
    v = CT.voice(ff.read_all_mono(a, ra, DU.SR))
    n, hits, used = int(8 * HZ), 0, 0
    for t in np.linspace(0.06, 0.92, tries * 2) * len(A) / HZ:
        if used >= tries or v is not None and (v[int(t * CT.HZ):int((t + 8) * CT.HZ)] > 0.5).mean() < 0.5:
            continue
        i = int(t * HZ)
        used += 1
        hits += find_any(A[i:i + n], B)[0] >= FOUND
    return (hits / used if used else 0.0), used
