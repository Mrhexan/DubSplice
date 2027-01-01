"""Tempo am Bild verfolgen: für Filme, in denen es von Szene zu Szene wechselt.

Manche Sender und Anbieter kürzen Filme, indem sie einzelne Szenen schneller laufen lassen. Am Ton lässt sich das nicht verfolgen, wenn beide Fassungen kaum
gemeinsame Geräusche haben. Am Bild schon: Zu jedem Bild der Referenz wird das passende der Aufnahme gesucht, der Anstieg dieser Linie ist das Tempo.
Innerhalb einer Szene ist es fest, und es gibt nur wenige Stufen."""
import numpy as np

from . import ff, oddtempo as OT, video as VID

STEP = 2                    # jedes zweite Bild der Referenz genügt (12,5 je Sekunde), die Aufnahme zählt mit allen 25
HALF = 20.0                 # s um die erwartete Lage, in denen gesucht wird
JUMP = 6.0                  # Hürde für einen Schnitt, in Bildern, die klar besser passen
WIN = 4.0                   # s, über die ein Tempo gemessen wird
NEAR = 0.022                # so weit darf eine Messung von ihrer Stufe abweichen
APART = 0.045               # so weit liegen zwei Stufen mindestens auseinander
SURE, RUN = 0.85, 8.0       # so viel vom Film muss messbar sein, und so lang (s) ist eine Strecke, die zählt
CUT = 0.35                  # s: springt die Lage weiter, ist es ein Schnitt und kein Tempowechsel
LOOSE = 0.2                 # s: weicht die Linie weiter von einer Geraden ab, bekommt sie einen Knick
LEAST, WEIGHT = 0.12, 0.75  # so viel vom Film braucht die zweite Stufe, und so viel müssen beide zusammen erklären


def _chain(P):
    """Die längste Folge von Treffern, die in beiden Fassungen vorwärts läuft"""
    P = P[np.argsort(P[:, 0])]
    n, best, prev = len(P), np.ones(len(P)), np.full(len(P), -1)
    for i in range(n):
        a = np.flatnonzero((P[:i, 1] < P[i, 1]) & (P[:i, 0] < P[i, 0]))
        if len(a):
            s = (P[i, 1] - P[a, 1]) / (P[i, 0] - P[a, 0])
            v = best[a] + np.where((s > 0.85) & (s < 1.18), 1.0, 0.3)            # ohne Schnitt dazwischen ist glaubwürdiger
            k = int(v.argmax())
            best[i], prev[i] = v[k], a[k]
    out, i = [], int(best.argmax())
    while i >= 0:
        out.append(P[i])
        i = prev[i]
    return np.array(out[::-1])


def path(fE, fG, say=lambda f: None):
    """(Zeiten der Referenz, Zeit der Aufnahme dazu, Ähnlichkeit, Stellen mit Schnitt) oder None"""
    P = OT._hits(fE, fG)
    say(0.3)
    if len(P) < 12:
        return None
    P = _chain(P)
    if len(P) < 12:
        return None
    x, y = VID.block_vectors(fE["frames"])[::STEP], VID.block_vectors(fG["frames"])
    tE, tG, fps = fE["times"][::STEP], fG["times"], VID.VFPS
    lo, hi = np.searchsorted(tE, P[0, 0] - 30), np.searchsorted(tE, P[-1, 0] + 30)
    x, tE = x[lo:hi], tE[lo:hi]
    mid = np.interp(tE, P[:, 0], P[:, 1])
    mid += np.minimum(0, tE - P[0, 0]) + np.maximum(0, tE - P[-1, 0])
    w = int(2 * HALF * fps)
    base = ((mid - tG[0]) * fps).astype(int) - w // 2
    n, back, leap, S = len(x), np.zeros((len(x), w), np.int8), np.zeros(len(x), np.int32), np.zeros((len(x), w), np.float32)

    def row(i):
        k = base[i] + np.arange(w)
        ok = (k >= 0) & (k < len(y))
        r = np.zeros(w, np.float32)
        r[ok] = y[k[ok]] @ x[i]
        return r
    S[0] = C = row(0)
    for i in range(1, n):
        if i % 2000 == 0:
            say(0.3 + 0.65 * i / n)
            if ff.CANCEL.is_set():
                raise ff.Cancelled()
        sh, best, arg = base[i] - base[i - 1], np.full(w, -1e9, np.float32), np.zeros(w, np.int8)
        for k in range(0, 3 * STEP):
            o = sh - k
            a, b = max(0, -o), min(w, w - o)
            if b <= a:
                continue
            p = C[a + o:b + o] - 0.01 * abs(k - STEP)
            m = p > best[a:b]
            best[a:b][m], arg[a:b][m] = p[m], k
        j = int(C.argmax())
        m = C[j] - JUMP > best
        best[m], arg[m], leap[i] = C[j] - JUMP, -1, j
        S[i], back[i] = row(i), arg
        C = best + S[i]
    at, cuts, j = np.zeros(n, int), [], int(C.argmax())
    for i in range(n - 1, -1, -1):
        at[i] = base[i] + j
        if i:
            k = back[i][j]
            if k == -1:
                cuts.append(i)
                j = int(leap[i])
            else:
                j = int(np.clip(j + base[i] - k - base[i - 1], 0, w - 1))
    say(1.0)
    return tE, tG[0] + at / fps, S[np.arange(n), np.clip(at - base, 0, w - 1)], cuts[::-1]


def levels(v, ok):
    """Die Tempostufen: [Stufe], die häufigste zuerst. Leer, wenn es nur eine gibt oder die Messungen zu sehr streuen"""
    v = v[ok]
    if len(v) < 60:
        return []
    grid = np.arange(0.84, 1.2, 0.002)
    h = np.array([(np.abs(v - g) < 0.012).mean() for g in grid])
    out = []
    while len(out) < 3 and h.max() > LEAST * 0.6:
        g = grid[int(h.argmax())]
        near = v[np.abs(v - g) < NEAR]
        out.append(float(np.median(near)))
        h[np.abs(grid - g) < APART] = 0
    share = [float((np.abs(v - g) < NEAR).mean()) for g in out]
    keep = [(g, s) for g, s in zip(out, share) if s >= LEAST]
    # Echte Stufen sind zwei Gipfel mit einem Tal dazwischen. Eine unruhige Aufnahme streut nur breit um eine
    at = lambda g: (np.abs(v - g) < 0.008).mean()
    keep = keep[:1] + [(g, s) for g, s in keep[1:] if max(at(x) for x in np.linspace(g, keep[0][0], 7)[2:5]) < 0.5 * at(g)]
    return [g for g, _ in keep] if len(keep) > 1 and sum(s for _, s in keep) >= WEIGHT else []


def _bends(x, y, a, b):
    """Die Linie y(x) zwischen a und b als möglichst wenige Geraden (Douglas-Peucker), jede mindestens 2 s lang"""
    least, todo, out = int(2 * VID.VFPS / STEP), [(a, b)], []
    while todo:
        c, d = todo.pop()
        e = np.abs(y[c:d] - np.interp(x[c:d], [x[c], x[d - 1]], [y[c], y[d - 1]]))
        m = c + int(e.argmax())
        if e.max() > LOOSE and m - c >= least and d - m >= least:
            todo += [(m, d), (c, m)]
        else:
            out.append((c, d))
    return sorted(out)


MANY = 3.0                  # Stücke je Minute: So zerfällt ein Film, wenn das Tempo wechselt, oder wenn er stark umgeschnitten ist


def suspect(job, segs, dur, log):
    """Zerfällt der Film in auffällig viele Stücke, am Bild nachsehen, ob das Tempo wechselt. Rückgabe: (langsamstes, schnellstes) oder None"""
    reading = getattr(job, "_vfp", None)
    if not reading or dur < 600 or len(segs) / (dur / 60) < MANY:
        return None
    got = measure(*reading)
    if not got:
        return None
    lo, hi = min(got["levels"]), max(got["levels"])
    pct = lambda x: f"{100 * x:.1f}".replace(".", ",")
    log(f"Achtung: Das Tempo wechselt {got['knots']}-mal von Szene zu Szene, zwischen {pct(lo)} und {pct(hi)} %. Mit „Schwankt das Tempo?“ zuerst begradigen, dann passt es viel besser.")
    return [round(lo, 4), round(hi, 4), got["knots"]]


def measure(fE, fG, say=lambda f: None):
    """Wechselt das Tempo in Stufen? dict(t, w = Zeit der Aufnahme -> Zeit im Tempo der Referenz, tempi = Faktor ab jedem t, levels, share) oder None"""
    got = path(fE, fG, say)
    if got is None:
        return None
    tE, tG, sim, cuts = got
    hz = VID.VFPS / STEP
    m = int(WIN * hz)
    # Anstieg über WIN Sekunden, nie über einen Schnitt hinweg
    c1, c2, k = np.cumsum(np.r_[0.0, tG]), np.cumsum(np.r_[0.0, tG * np.arange(len(tG))]), np.arange(len(tG) - m + 1)
    sy, sxy = c1[k + m] - c1[k], (c2[k + m] - c2[k]) - k * (c1[k + m] - c1[k])
    mx = (m - 1) / 2
    v = (sxy - mx * sy) / (m * (m * m - 1) / 12) * hz
    ok = np.ones(len(v), bool)
    for c in cuts:
        ok[max(0, c - m):c] = False
    q = np.convolve(sim, np.ones(m) / m, "valid")
    ok &= (q > 0.6) & (v > 0.84) & (v < 1.2)
    if ok.mean() < SURE:
        return None
    lv = levels(v[::int(hz)], ok[::int(hz)])
    if not lv:
        return None
    # Welche Stufe gilt wann? Wechseln kostet, kurze Ausreißer zählen nicht
    cost = np.minimum(np.abs(v[:, None] - np.array(lv)[None]), 0.05)
    cost[~ok] = 0.0
    stay = 0.05 * hz * 1.6
    D, B = cost[0].copy(), np.zeros(cost.shape, np.int8)
    for i in range(1, len(cost)):
        j = int(D.argmin())
        sw = D[j] + stay < D
        B[i] = np.where(sw, j, np.arange(len(lv)))
        D = np.minimum(D, D[j] + stay) + cost[i]
    z, s = int(D.argmin()), np.zeros(len(cost), int)
    for i in range(len(cost) - 1, -1, -1):
        s[i] = z
        z = B[i][z]
    z = np.r_[np.full(m // 2, s[0]), s, np.full(len(tG) - len(s) - m // 2, s[-1])]
    # Jede Stufe muss längere Strecken am Stück tragen, sonst ist sie ein Zufall
    runs = np.flatnonzero(np.diff(z, prepend=-1, append=-1))
    held = np.zeros(len(lv))
    for a, b in zip(runs, runs[1:]):
        x = ok[min(a, len(ok) - 1):max(a + 1, b - m)]
        u = v[min(a, len(ok) - 1):max(a + 1, b - m)][x]
        if b - a >= RUN * hz and len(u) and np.median(np.abs(u - lv[z[a]])) < NEAR:
            held[z[a]] += b - a
    if (held < LEAST * 0.7 * len(z)).any():
        return None
    # Stücke mit einer Stufe: Gerade durch die Messung, Knicke dort, wo sich zwei Geraden treffen
    edge = sorted({0, len(z), *cuts, *(np.flatnonzero(np.diff(z)) + 1)})
    parts = []
    for a, b in zip(edge, edge[1:]):
        if b - a <= hz / 2 or np.median(sim[a:b]) < 0.75:             # zu kurz, oder hier gibt es kein Gegenstück, etwa einen fehlenden Anfang
            continue
        r = lv[z[a]]
        if b - a > 20 * hz:                         # lange Strecken verraten ihr Tempo genauer als die Stufe
            x = np.polyfit(tE[a:b], tG[a:b], 1)[0]
            r = float(x) if abs(x - r) < 0.006 else r
        rest = tG[a:b] - r * tE[a:b]
        o = float(np.median(rest))
        if np.percentile(np.abs(rest - o), 90) <= LOOSE:
            parts.append((a, b, r, o))
            continue
        for c, d in _bends(tE, tG, a, b):           # passt keine Stufe, gilt die gemessene Linie selbst
            r, o = np.polyfit(tE[c:d], tG[c:d], 1)
            if 0.84 < r < 1.2:
                parts.append((c, d, float(r), float(o)))
    if len(parts) < 2:
        return None
    # (Zeit der Aufnahme, neue Zeit). Zwischen zwei Schnitten ist die neue Zeit die der Referenz, bis auf einen festen Versatz. So summiert sich kein Messfehler auf
    a, b, r, o = parts[0]
    off = -(tE[a] - (r * tE[a] + o) / r)            # was vor dem ersten Treffer liegt, läuft in dessen Tempo
    knots = [(0.0, 0.0)]
    for (a, b, r, o), (c, d, r2, o2) in zip(parts, parts[1:]):
        g1, g2 = r * tE[b - 1] + o, r2 * tE[c] + o2
        if c - b > hz or abs((g2 - g1) / r - (tE[c] - tE[b - 1])) > CUT:          # ein Schnitt, oder dazwischen passt nichts
            w1 = tE[b - 1] + off
            if abs((g2 - g1) / r - (tE[c] - tE[b - 1])) > CUT:
                off = w1 + max(0.0, g2 - g1) / r - tE[c]                          # was nur in der Aufnahme ist, behält deren Tempo
            knots += [(g1, w1), (g2, tE[c] + off)]
        else:
            e = (o2 - o) / (r - r2) if abs(r - r2) > 0.01 else tE[c]
            e = float(np.clip(e, tE[c] - 1.5, tE[c] + 1.5))
            knots.append(((r * e + o + r2 * e + o2) / 2, e + off))
    a, b, r, o = parts[-1]
    knots.append((r * tE[-1] + o, tE[-1] + off))
    end = float(fG["times"][-1]) + 5
    knots.append((end, knots[-1][1] + (end - knots[-1][0]) / r))
    t, w = [0.0], [0.0]
    for g, x in knots[1:]:
        if g > t[-1] + 0.1 and x > w[-1] + 0.1:
            t.append(g)
            w.append(x)
    t, w = np.array(t), np.array(w)
    tempi = np.diff(w) / np.diff(t)
    return dict(t=t, w=w, tempi=tempi, levels=[1 / x for x in lv], share=float(ok.mean()), knots=int((np.diff(z) != 0).sum()), sim=float(np.median(sim)))
