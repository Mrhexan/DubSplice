"""Sätze nach ihrer Bedeutung zuordnen: für Szenen, in denen zwei Fassungen weder Geräusche noch Bild gemeinsam haben.

Whisper schreibt die Referenz mit und übersetzt die andere Fassung beim Mitschreiben ins Englische. Danach stehen beide in derselben Sprache.
Verglichen werden die Wörter, die etwas sagen: Namen, Zahlen, seltene Wörter. Ein einzelner ähnlicher Satz beweist nichts, deshalb müssen mehrere
Sätze denselben Versatz nennen."""
import re

import numpy as np

from . import ff, speech as SP

STOP = set("a an the and or but if so to of in on at for with from by as is are was were be been am do does did have has had i you he she it we they me him her us them my your "
           "his its our their this that these those there here what who how why when where which not no yes oh ah well just can could will would shall should may might must "
           "get got go going gonna come know think say said tell let like now then up out down all some any one".split())
AGREE = 0.6             # so nah (s) müssen die Versätze zweier Sätze beieinanderliegen


def words(text):
    """Wortstämme, die etwas aussagen."""
    out = set()
    for w in re.findall(r"[a-z0-9']+", text.lower()):
        w = w.replace("'", "")
        if len(w) < 2 or w in STOP:
            continue
        for end in ("ingly", "ing", "edly", "ed", "ies", "es", "s", "ly", "er"):
            if w.endswith(end) and len(w) - len(end) >= 3:
                w = w[:-len(end)]
                break
        out.add(w)
    return out


def write_down(model, x16, lang, t0=0.0):
    """Mitschrift auf Englisch: [(von, bis, Text)]. Andere Sprachen werden dabei übersetzt."""
    peak = float(np.abs(x16).max()) if len(x16) else 0.0
    if len(x16) < SP.SR16 or peak < 1e-4:
        return []
    kw = dict(language=lang, beam_size=3, vad_filter=True, condition_on_previous_text=False, vad_parameters=dict(min_silence_duration_ms=250, max_speech_duration_s=8))
    segs, _ = model.transcribe((x16 / peak * 0.9).astype(np.float32), task="transcribe" if lang == "en" else "translate", **kw)
    out = []
    for s in segs:
        if ff.CANCEL.is_set():
            raise ff.Cancelled()
        if s.text.strip() and s.avg_logprob > -1.3 and s.no_speech_prob < 0.8:
            out.append((t0 + float(s.start), t0 + float(s.end), s.text.strip()))
    return out


def likeness(A, B):
    """Ähnlichkeit aller Satzpaare (len(A) × len(B)), 0 bis 1. Seltene Wörter zählen mehr als häufige."""
    wa, wb = [words(t[2]) for t in A], [words(t[2]) for t in B]
    count = {}
    for w in wa + wb:
        for x in w:
            count[x] = count.get(x, 0) + 1
    n = len(wa) + len(wb)
    idf = {x: np.log(1 + n / c) for x, c in count.items()}
    size = lambda w: sum(idf[x] for x in w)
    out = np.zeros((len(A), len(B)))
    for i, a in enumerate(wa):
        for j, b in enumerate(wb):
            if a and b and a & b:
                out[i, j] = size(a & b) / max(1e-6, (size(a) * size(b)) ** 0.5)
    return out


def offsets(A, B, reach):
    """Versätze, für die mehrere Sätze sprechen: [(Versatz, Punkte, Zahl der Sätze)], beste zuerst. Zeit in B = Zeit in A + Versatz."""
    if not A or not B:
        return []
    L = likeness(A, B)
    votes = []
    for i, a in enumerate(A):
        for j, b in enumerate(B):
            d = b[0] - a[0]
            if L[i, j] >= 0.25 and abs(d) <= reach:
                votes.append((d, float(L[i, j]), i, j))
    out = []
    for d, *_ in votes:
        near = [v for v in votes if abs(v[0] - d) <= AGREE]
        best = {}
        for v in near:                                          # je Satz der Referenz zählt nur sein bestes Gegenstück
            if v[1] > best.get(v[2], (0, 0))[1]:
                best[v[2]] = v
        v = list(best.values())
        w = np.array([x[1] for x in v])
        out.append((float(np.average([x[0] for x in v], weights=w)), float(w.sum()), len(v)))
    out.sort(key=lambda x: -x[1])
    best = []
    for o in out:
        if all(abs(o[0] - x[0]) > 2 * AGREE for x in best):
            best.append(o)
    return best[:4]


def settle(voices, hz, a, b, d, side=2.0):
    """Versatz d am Sprechrhythmus fein legen: (Versatz, Güte). Whisper setzt Satzanfänge nur auf etwa eine Sekunde genau."""
    pE, pG = voices
    i, n, r = max(0, int(a * hz)), int((b - a) * hz), int(side * hz)
    e = pE[i:i + n]
    if len(e) < n or e.std() < 0.15:
        return d, 0.0
    e = (e - e.mean()) / (np.linalg.norm(e - e.mean()) + 1e-6)
    best = (d, 0.0)
    for k in range(-r, r + 1):
        j = i + int(round(d * hz)) + k
        g = pG[max(0, j):max(0, j) + n]
        if j < 0 or len(g) < n:
            continue
        g = g - g.mean()
        c = float(e @ g) / (float(np.linalg.norm(g)) + 1e-6)
        if c > best[1]:
            best = (d + k / hz, c)
    return best


def find(E, G, sr, a, b, d, lang_ref, lang_adj, reach=15.0, around=12.0, model="small", log=lambda m: None, voices=None, hz=31.25, cues=None):
    """Wo in G (Mono, sr) wird gesagt, was E zwischen a und b sagt? d: jetziger Versatz. Rückgabe wie offsets, Versätze absolut und, mit voices
    (Sprechwahrscheinlichkeit beider Spuren), am Rhythmus fein gelegt. cues: englische Untertitel der Referenz. Dann kommt zu den zwei besten Funden der beste
    nach den Untertiteln dazu. An 79 bekannten Stellen war der richtige Vorschlag damit 41- statt 31-mal dabei. Allein lagen die Untertitel aber auch einmal sicher und
    falsch. Darum nur für Vorschläge, zwischen denen ein Mensch wählt."""
    if not SP.whisper_available():
        return []
    m = SP.full_model(model, log)
    if not hasattr(m, "detect_language"):
        return []
    cut = lambda X, u, v: (max(0.0, u), SP.resample_to_16k(X[int(max(0.0, u) * sr):int(v * sr)], sr))
    t0, x = cut(E, a - around, b + around)
    t1, y = cut(G, a + d - around - reach, b + d + around + reach)
    A, B = write_down(m, x, lang_ref, t0), write_down(m, y, lang_adj, t1)
    ff.dbg(f"[Bedeutung] Referenz: {len(A)} Sätze, andere Fassung: {len(B)} Sätze")

    def rated(A):
        got = [(o + d, p, n) for o, p, n in offsets(A, [(u - d, v - d, t) for u, v, t in B], reach)]
        if voices is None:
            return got
        out = []
        for o, p, n in got:
            x, c = settle(voices, hz, max(0.0, a - around), b + around, o)
            out.append((x if c >= 0.4 else o, p * (1.0 + max(0.0, c)), n))
        return sorted(out, key=lambda x: -x[1])
    best = rated(A)
    if not cues:
        return best
    more = rated([c for c in cues if c[0] < b + around and c[1] > a - around])[:1]
    return best[:2] + [x for x in more if all(abs(x[0] - y[0]) > AGREE for y in best[:2])]


def sure(found):
    """Ist der beste Fund eindeutig? Mindestens zwei Sätze, und klar vor dem nächsten."""
    return bool(found) and found[0][2] >= 3 and found[0][1] >= 2.0 and (len(found) < 2 or found[0][1] >= 1.5 * found[1][1])
