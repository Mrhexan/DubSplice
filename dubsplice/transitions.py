"""Note für jeden Übergang der neuen Tonspur: Hört man, dass hier zwei Stücke aneinanderstoßen?

Verglichen werden die Sekunden vor und nach dem Schnitt: der leise Hintergrund (Raumton, Rauschen) und das grobe Klangbild. Wechselt im Original an
derselben Stelle auch etwas, gehört es zum Film. Abzüge gibt es nur für das, was darüber hinausgeht."""
import numpy as np

SR, SIDE, GAP = 16000, 1.6, 0.12
EDGES = (120, 300, 600, 1200, 2400, 4200, 7000)
FAIR, POOR = 80, 60


def _face(x):
    """(Pegel des Hintergrunds in dB, Klangbild des Hintergrunds) eines kurzen Stücks, None bei Stille."""
    n = 1024
    k = len(x) // (n // 2) - 1
    if k < 12:
        return None
    S = np.abs(np.fft.rfft(np.lib.stride_tricks.sliding_window_view(x, n)[::n // 2] * np.hanning(n), axis=1)) ** 2
    e = 10 * np.log10(S.mean(1) + 1e-9)
    quiet = S[e <= np.percentile(e, 35)].mean(0)
    f = np.fft.rfftfreq(n, 1 / SR)
    b = np.array([10 * np.log10(quiet[(f >= u) & (f < v)].mean() + 1e-9) for u, v in zip(EDGES, EDGES[1:])])
    floor = 10 * np.log10(quiet.mean() + 1e-9)
    return (floor, b - b.mean()) if floor > -45 else None


def score(before, after, ref_before, ref_after):
    """(Note 0 bis 100, Gründe) oder None, wenn sich nichts vergleichen lässt."""
    a, b = _face(before), _face(after)
    if a is None or b is None:
        return None
    r, s = _face(ref_before), _face(ref_after)
    same = r is not None and s is not None
    level = abs(b[0] - a[0]) - (abs(s[0] - r[0]) if same else 0.0)
    tint = float(np.sqrt(np.mean((b[1] - a[1]) ** 2))) - (float(np.sqrt(np.mean((s[1] - r[1]) ** 2))) if same else 0.0)
    p, why = 100.0, []
    if level > 6:
        p -= min(50, 5 * (level - 6))
        why.append(f"Hintergrund springt um {abs(b[0] - a[0]):.0f} dB")
    if tint > 4:
        p -= min(40, 8 * (tint - 4))
        why.append("Klangfarbe wechselt")
    return int(round(p)), why


def rate(new, ref, segs, offset=0.0):
    """Alle Schnitte benoten. new, ref: neue Spur und Originalton (Mono, 16 kHz, gleiche Zeitachse); offset: Beginn der Zeitachse in den Spuren.
    Rückgabe: [dict(t, points, why)]"""
    out = []
    cut = lambda x, u, v: x[max(0, int((u + offset) * SR)):max(0, int((v + offset) * SR))]
    for L, R in zip(segs, segs[1:]):
        t = float(R["a"])
        if L.get("keep_short") or R.get("keep_short") or min(L["b"] - L["a"], R["b"] - R["a"]) < 0.6:
            continue
        if L["src"] == R["src"] == "de" and abs(L.get("d", 0) - R.get("d", 0)) < 0.02:         # dieselbe Aufnahme läuft weiter
            continue
        u, v = max(L["a"], t - SIDE), min(R["b"], t + SIDE)
        r = score(cut(new, u, t - GAP), cut(new, t + GAP, v), cut(ref, u, t - GAP), cut(ref, t + GAP, v))
        if r is not None:
            out.append(dict(t=t, points=r[0], why=r[1]))
    return out


def summary(rated):
    """Ein Satz für das Protokoll."""
    if not rated:
        return "Übergänge: keiner zu benoten."
    bad = [x for x in rated if x["points"] < POOR]
    return f"Übergänge benotet: {len(rated)}, im Mittel {np.mean([x['points'] for x in rated]):.0f} von 100" + (f", {len(bad)} davon auffällig." if bad else ", keiner auffällig.")
