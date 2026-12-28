"""Texte im Editor: Was wird an den Stellen gesagt, die im Original laufen? Häppchenweise, die Stelle beim Zeiger zuerst, damit niemand warten muss.

Quelle sind Text-Untertitel der Referenz, sonst eine Mitschrift. Übersetzt wird wie sonst: auf dem eigenen Rechner oder mit dem gewählten Dienst."""
import re
import time

import numpy as np

from . import gapsubs as GS, speech as SP, translate as TR
from .cutlist import _make_cues

LONG = 30.0             # s: längere Stellen gehen in Teilen, sonst dauert ein Schritt zu lange
AROUND = 0.4            # s: so viel hört die Mitschrift davor und danach mit


def parts(segs):
    """Stellen im Original in Teilen von höchstens LONG Sekunden: [(von, bis)]"""
    out = []
    for a, b in GS.spans(segs):
        n = max(1, int(np.ceil((b - a) / LONG)))
        out += [(round(a + (b - a) * k / n, 1), round(a + (b - a) * (k + 1) / n, 1)) for k in range(n)]
    return out


def _plain(t):
    return re.sub(r"<[^>]+>|\{[^}]+\}", "", t).replace("\n", " ").strip()


def heard(sound, sr, a, b, lang, model):
    """Mitschrift von a bis b: [(von, bis, Text)]"""
    u = max(0.0, a - AROUND)
    x = np.asarray(sound[int(u * sr):int((b + AROUND) * sr)], np.float32)
    if len(x) < 0.3 * sr:
        return []
    words = SP.transcribe_words(model, SP.resample_to_16k(x, sr), lang)
    return [(max(a, p), min(b, q), t.strip()) for p, q, t in _make_cues([(u + s, u + e, w) for s, e, w, _ in words if a <= u + (s + e) / 2 <= b]) if t.strip()]


def step(segs, memo, at, source, translate, budget=2.0):
    """Ein Stück weiter. memo: {(von, bis): Zeilen}, source(a, b) -> [(von, bis, Text)], translate(Texte) -> Texte. -> dict(done, rows=[dict(a, b, was, text)])"""
    all_, t0 = parts(segs), time.monotonic()
    open_ = sorted((p for p in all_ if p not in memo), key=lambda p: max(p[0] - at, at - p[1], 0.0))
    for a, b in open_:
        got = [(p, q, _plain(t)) for p, q, t in source(a, b)]
        got = [x for x in got if x[2]]
        new = translate([t for *_, t in got]) if got else []
        memo[(a, b)] = [dict(a=round(p, 2), b=round(max(q, p + 0.3), 2), was=t, text=n) for (p, q, t), n in zip(got, new)]
        if time.monotonic() - t0 >= budget:                 # gleich zählt mit: Unter Windows geht die Uhr in Schritten von 15 ms
            break
    long = sum(b - a for a, b in all_)
    rows = [r for p in all_ for r in memo.get(p) or []]
    return dict(done=1.0 if not all_ else round(sum(b - a for a, b in all_ if (a, b) in memo) / max(1e-6, long), 3), rows=rows, spans=len(all_))


def from_subs(cues, off, a, b):
    """Zeilen vorhandener Untertitel, die zwischen a und b beginnen oder dort überwiegend stehen"""
    return [(max(a, p - off), min(b, q - off), t) for p, q, t in cues if a <= (p + q) / 2 - off < b]


def translator(ref, adj, key, log):
    return lambda texts: TR.translate(texts, adj, key, log, source=ref)[0]
