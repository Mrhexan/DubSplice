"""Starke Pegelsprünge innerhalb der Synchronspur, die das Original an dieser Stelle nicht hat.

Synchronfassungen mischen viele Szenen anders als das Original, deshalb ändert DubSplice hier nichts von selbst. Es zeigt nur, wo die Lautstärke
mitten im Stück plötzlich und für längere Zeit eine andere ist. Ob das ein Fehler der Aufnahme ist, entscheidet das Ohr."""
import numpy as np

HZ = 10                 # Werte je Sekunde
STRONG = 8.0            # dB: ab hier ist ein Sprung deutlich zu hören
SIDE = 20.0             # s: so lange muss es davor und danach gleichmäßig sein
QUIET = -55.0           # dB: darunter ist nichts zu vergleichen
MANY = 10               # so viele Sprünge in einem Film sind kein Fehler mehr, dann ist eine der Fassungen durchgehend anders geregelt
LONGEST = 900.0         # s: so weit reicht eine Stelle höchstens bis zum Gegensprung


def levels(x, sr=8000):
    """Lautstärke in dB, zehn Werte je Sekunde"""
    n = sr // HZ
    m = len(x) // n
    return 10 * np.log10((np.asarray(x[:m * n], np.float32).reshape(m, n) ** 2).mean(1) + 1e-12)


def _difference(envE, envG, segs):
    """Fassung minus Original je Zehntelsekunde, auf der Zeitachse des Films. Nur wo die Fassung läuft und beide etwas hören lassen"""
    D = np.full(len(envE), np.nan)
    for s in segs:
        if s["src"] != "de" or s.get("alt") or s.get("own"):
            continue
        i = np.arange(int(np.ceil(s["a"] * HZ)), min(len(envE), int(s["b"] * HZ)))
        j = np.round(i + s["d"] * HZ).astype(int)
        ok = (j >= 0) & (j < len(envG))
        i, j = i[ok], j[ok]
        ok = (envE[i] > QUIET) & (envG[j] > QUIET)
        D[i[ok]] = envG[j[ok]] + s.get("gain", 0.0) - envE[i[ok]]
    return D


def _mid(x, least=0.4):
    """(Median, Streuung) oder None, wenn zu wenig da ist"""
    y = x[np.isfinite(x)]
    if len(y) < least * max(1, len(x)):
        return None
    return float(np.median(y)), float(np.subtract(*np.percentile(y, (75, 25))))


def find(envE, envG, segs, strong=STRONG):
    """[dict(t, db, b)]: Bei t wird die Fassung um db lauter, gemessen am Original. b: wo es wieder zurückspringt, oder None"""
    if envE is None or envG is None or not len(envE):
        return []
    D = _difference(np.asarray(envE, float), np.asarray(envG, float), segs)
    n, out, per = int(SIDE * HZ), [], HZ // 2
    step = np.zeros(len(D))
    F = D[:len(D) // per * per].reshape(-1, per)                 # halbe Sekunden genügen für die Suche
    w = n // per
    if len(F) < 2 * w:
        return []
    some = np.isfinite(F).any(1)
    half = np.full(len(F), np.nan)
    half[some] = np.nanmedian(F[some], axis=1)
    W = np.sort(np.lib.stride_tricks.sliding_window_view(half, w), axis=1)          # was fehlt, steht am Ende
    have = np.isfinite(W).sum(1)
    at = lambda q: W[np.arange(len(W)), np.clip((q * (have - 1)).round().astype(int), 0, w - 1)]
    mid, wide, fine = at(0.5), at(0.75) - at(0.25), have >= 0.4 * w
    up = mid[w:] - mid[:-w]
    hit = fine[w:] & fine[:-w] & (np.abs(up) >= strong) & (np.maximum(wide[w:], wide[:-w]) < 0.9 * np.abs(up))
    step[(np.flatnonzero(hit) + w) * per] = up[hit]
    i = 0
    while i < len(step):
        if not step[i]:
            i += 1
            continue
        j = i
        while j + 1 < len(step) and np.any(step[j + 1:j + 11]):
            j += 1
        k = i + int(np.argmax(np.abs(step[i:j + 1])))
        t = _edge(D, k, n, step[k])
        if t is not None:
            out.append(dict(t=round(t / HZ, 1), db=round(float(step[k]), 1), b=None))
        i = j + 1
    if len(out) > MANY:
        return []
    for a, b in zip(out, out[1:]):
        if a["db"] * b["db"] < 0 and b["t"] - a["t"] <= LONGEST and abs(a["db"] + b["db"]) < 0.5 * abs(a["db"]):
            a["b"] = b["t"]
    return out


def _edge(D, k, n, size):
    """Genauer Ort des Sprungs, oder None, wenn die Lautstärke eher allmählich wandert"""
    lo, hi = max(0, k - 60), min(len(D), k + 60)
    best, at = 0.0, None
    for i in range(lo + 15, hi - 15):
        L, R = _mid(D[max(lo, i - 40):i], 0.25), _mid(D[i:min(hi, i + 40)], 0.25)
        if L and R and (R[0] - L[0]) * np.sign(size) > best:
            best, at = (R[0] - L[0]) * np.sign(size), i
    return at if best >= 0.7 * abs(size) else None
