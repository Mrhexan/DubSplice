"""Kontrolle der Schnittliste aus Sicht des Zuschauers: Liegen die Dialoge auf den Lippen, und muss der Referenz-Ton sein?

Dialoge: Synchronsprecher setzen fast gleichzeitig mit dem Original ein. Der Verlauf „spricht jemand?“ ist deshalb in
beiden Sprachen sehr ähnlich, auch wenn Stimmen und Wörter verschieden sind. Passt er deutlich besser, wenn man ihn um
Zehntelsekunden verschiebt, liegt der Dialog wahrscheinlich falsch.

Fehlende Sätze: Wo im Original jemand einen Satz spricht, muss auch in der neuen Spur jemand sprechen. Die Spracherkennung überhört leise
Stimmen, deshalb wird jede leere Stelle einzeln und auf gleichen Pegel gebracht ein zweites Mal angehört.

Abgeschnittene Wörter: Spricht in der Quelle jemand über die Schnittkante hinweg, wird das Wort dort zerteilt.

Lücken: Für jede Stelle mit Referenz-Ton wird in allen noch unbenutzten Teilen der anzupassenden Fassung nach demselben
Ton gesucht – und wenn nichts da ist, der Grund genannt.
"""
import os
import threading
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from . import ff, track as TK
from .ff import fmt_time

HZ = 16000 / 512            # Messwerte der Spracherkennung je Sekunde
WIN, HOP, REACH = 24.0, 4.0, 2.0
TOP, GAIN, LAG = 0.45, 0.15, 0.3        # Mindestgüte, Vorsprung vor „richtig“, ab dieser Verschiebung (s) wird gemeldet
OK_LAG = 6                  # Messwerte (0,2 s): so ungenau dürfen Sprecher einsetzen
SAY, SAY_GAP, SAY_SIDE = 1.0, 0.25, 0.4      # Satz ab dieser Länge (s), Pausen darin bis, Spielraum davor und danach
SOFT, SHIFT = 0.06, 1.5     # ab diesem Sprung (s) hört man ein zerteiltes Wort; so weit darf der Schnitt in eine Pause wandern
SEARCH_Z = 9.0              # Güte, ab der ein Tonstück als wiedergefunden gilt


_known = {}             # Kennung des Tons -> Sprachwerte, die letzten acht
_busy, _gate = {}, threading.Lock()         # Kennung -> Schloss: Wird dieselbe Spur schon gehört, wartet der Zweite


def voice(x8):
    """Wahrscheinlichkeit für Sprache, 31,25 Werte je Sekunde, aus Ton mit 8 kHz. None ohne Spracherkennung. Dieselbe Spur wird nur einmal gehört, auch über
    Programmstarts hinweg: Erkannt wird sie an ihrem Inhalt"""
    if len(x8) < 8000 * 60:
        return _voice(x8)
    import hashlib

    from . import cache as CA
    key = hashlib.blake2b(np.ascontiguousarray(x8, np.float32).view(np.uint8), digest_size=16).hexdigest()
    with _gate:
        turn = _busy.setdefault(key, threading.Lock())
    with turn:
        v = _known.get(key)
        if v is None:
            old = CA.by_key(key, "stimme")
            v = old["v"].astype(np.float32) if old is not None and "v" in old else _voice(x8)
            if v is None:
                return None
            if old is None and len(x8) > 8000 * 600:
                CA.keep_key(key, "stimme", v=v.astype(np.float16))
            with _gate:
                while len(_known) >= 8:
                    _known.pop(next(iter(_known)))
                _known[key] = v
                _busy.pop(key, None)
    return v.copy()


def mark(a, b):
    """Kennung zweier Tonspuren nach ihrem Inhalt"""
    import hashlib
    h = hashlib.blake2b(digest_size=16)
    for x in (a, b):
        h.update(np.ascontiguousarray(x, np.float32).view(np.uint8))
    return h.hexdigest()


def mark_of(sound, what):
    """Kennung für ein Ergebnis aus diesen Tonspuren und weiteren Angaben"""
    import hashlib
    return hashlib.blake2b(f"{sound}|{what!r}".encode(), digest_size=16).hexdigest()


def voices(a, b):
    """Beide Spuren zugleich, die Erkennung nutzt je nur einen Kern"""
    if ff.GENTLE:
        return voice(a), voice(b)
    with ThreadPoolExecutor(2) as ex:
        return tuple(ex.map(voice, (a, b)))


def _voice(x8):
    try:
        from faster_whisper.vad import get_vad_model
    except ImportError:
        return None
    n = len(x8) // 256 * 256
    if n < 256:
        return np.zeros(0, np.float32)
    y = np.zeros(2 * n, np.float32)         # auf 16 kHz: dazwischen interpolieren
    y[::2] = x8[:n]
    y[1:-1:2] = 0.5625 * (x8[:n - 1] + x8[1:n])
    y[3:-3:2] -= 0.0625 * (x8[:n - 3] + x8[3:n])
    try:
        return np.asarray(get_vad_model()(y), np.float32).ravel()
    except Exception as e:      # noqa: BLE001 – andere faster-whisper-Fassung
        ff.dbg(f"[Dialoge] Spracherkennung nicht nutzbar: {e}")
        return None


def joined(pE, pG, segs):
    """Sprachverlauf der neuen Spur aus denen der Quellen (dazu muss sie nicht geschrieben sein)."""
    out = np.zeros(len(pE), np.float32)
    for s in segs:
        i = np.arange(max(0, int(s["a"] * HZ)), min(len(out), int(s["b"] * HZ)))
        if s["src"] == "de":
            j = i + int(round(s["d"] * HZ))
            ok = (j >= 0) & (j < len(pG))
            out[i[ok]] = pG[j[ok]]
        elif s["src"] == "en":
            out[i] = pE[i]
    return out


def lags(pE, pN):
    """Je Fenster mit Dialog in beiden Spuren: (Zeiten, bester Versatz in s, Güte dort, Güte bei „richtig“)."""
    w, h, r = int(WIN * HZ), int(HOP * HZ), int(REACH * HZ)
    ts, out = [], []
    for i in range(0, min(len(pE), len(pN)) - w, h):
        e = pE[i:i + w]
        g = pN[max(0, i - r):i + w + r]
        if (e > .5).sum() < 4 * HZ or (pN[i:i + w] > .5).sum() < 4 * HZ or e.std() < 0.15:
            continue
        g = np.pad(g, (max(0, r - i), max(0, i + w + r - len(pN))))
        z = np.lib.stride_tricks.sliding_window_view(g, w)
        m = z.mean(1)
        sd = np.sqrt(np.maximum((z ** 2).mean(1) - m ** 2, 1e-6))
        c = (z @ (e - e.mean())) / (w * e.std() * sd)
        k = int(np.argmax(c))
        ts.append(i / HZ)
        out.append(((k - r) / HZ, float(c[k]), float(c[r - OK_LAG:r + OK_LAG + 1].max())))
    a = np.array(out).reshape(-1, 3)
    return np.array(ts), a[:, 0], a[:, 1], a[:, 2]


def _bed(sound, segs, a, b, reach):
    """Was sagt die Geräuschkulisse in a..b? Versätze (s) der sicheren Messungen gegenüber der Schnittliste."""
    out = []
    for s in segs:
        x, y = max(a, s["a"]), min(b, s["b"])
        if s["src"] != "de" or y - x < 6:
            continue
        m = TK.measure(*sound, [(x, y, s["d"])], reach=reach)[0]
        if m is not None:
            z = m[1]
            out += [(k - (z.shape[1] - 1) // 2) / 1000 for k in z.argmax(1)[z.max(1) >= TK.STRONG]]
    return np.array(out)


def dialogs(pE, pG, segs, sound=None):
    """Verdächtige Dialogstellen: [dict(a, b, lag, sure)]. lag > 0: Ton kommt zu spät."""
    ts, lag, top, near = lags(pE, joined(pE, pG, segs))
    bad = (np.abs(lag) >= LAG) & (top >= TOP) & (top - near >= GAIN)
    out = []
    for t, g in zip(ts[bad], lag[bad]):
        if out and t - out[-1]["t1"] <= 2 * HOP and abs(g - np.median(out[-1]["g"])) < 0.35:
            out[-1]["t1"] = t
            out[-1]["g"].append(g)
        else:
            out.append(dict(t0=t, t1=t, g=[g]))
    res = []
    for o in out:
        n, a, b = len(o["g"]), o["t0"], o["t1"] + WIN
        if n > 2:                               # die äußeren Fenster reichen in richtige Teile hinein
            a, b = a + 6, b - 6
        g, sure = float(np.median(o["g"])), False
        if sound is not None:
            m = _bed(sound, segs, a, b, 1.3)
            right, there = int((np.abs(m) < 0.03).sum()), int((np.abs(m - g) < 0.12).sum()) if len(m) else 0
            if right >= 3 and right > there:    # Geräusche liegen richtig: So wurde synchronisiert
                ff.dbg(f"[Dialoge] {fmt_time(a)}: Stimmen {g:+.2f} s, Geräusche liegen aber richtig – so synchronisiert")
                continue
            sure = there >= 3
        if n < 2 and not sure:
            continue
        if res and a < res[-1]["b"] and abs(res[-1]["lag"] - g) < 0.25:
            res[-1].update(b=max(float(b), res[-1]["b"]), sure=res[-1]["sure"] or sure)
            continue
        res.append(dict(a=float(a), b=float(b), lag=round(g, 2), sure=sure))
    return res


def silent(pE, pG, segs, least=6.0):
    """Stellen, an denen im Original länger gesprochen wird, in der anzupassenden Fassung aber niemand spricht."""
    pN = joined(pE, pG, segs)
    k = int(3 * HZ)
    flat = lambda x: np.convolve(x, np.ones(k) / k, mode="same")
    mask = (flat((pE > .5).astype(np.float32)) > 0.6) & (flat((pN > .3).astype(np.float32)) < 0.05)
    out = []
    edge = np.flatnonzero(np.diff(np.concatenate([[0], mask.astype(np.int8), [0]])))
    for i, j in zip(edge[::2], edge[1::2]):
        if (j - i) / HZ >= least:
            out.append((float(i / HZ), float(j / HZ)))
    return out


def _sound_of(sound, segs, a, b):
    """Ton der neuen Spur in a..b, aus den Quellen zusammengesetzt (8 kHz)."""
    E, G = sound
    i0, i1 = int(a * TK.SR), int(b * TK.SR)
    out = np.zeros(max(0, i1 - i0), np.float32)
    for s in segs:
        u, v = max(i0, int(s["a"] * TK.SR)), min(i1, int(s["b"] * TK.SR))
        if v <= u or s["src"] == "sil":
            continue
        X, o = (G, int(round(s["d"] * TK.SR))) if s["src"] == "de" else (E, 0)
        x = X[max(0, u + o):max(0, v + o)]
        at = u - i0 + max(0, -(u + o))
        out[at:at + len(x)] = x
    return out


def _speaks(x, u, v):
    """Spricht jemand zwischen u und v (s) in x? Zweites Anhören mit angeglichenem Pegel. Rückgabe: Sekunden mit Stimme."""
    i, j = int(max(0.0, u) * TK.SR), int(v * TK.SR)
    r = float(np.sqrt(np.mean(np.square(x[i:j], dtype=np.float64)))) if j > i else 0.0
    if r < 1e-4:
        return 0.0
    best = 0.0
    for want in (0.05, 0.15):
        p = voice(np.clip(x * (want / r), -1, 1).astype(np.float32))
        if p is not None:
            best = max(best, float((p[int(max(0.0, u) * HZ):int(v * HZ)] > 0.35).sum() / HZ))
    return best


def sentences(pE, pG, segs, sound):
    """Einzelne Sätze des Originals, zu denen die neue Spur nichts sagt: [(von, bis)]."""
    pN = joined(pE, pG, segs)
    own = np.zeros(len(pE), bool)               # nur, wo die anzupassende Fassung läuft
    for s in segs:
        if s["src"] == "de" and not s.get("room"):
            own[max(0, int(s["a"] * HZ)):int(s["b"] * HZ)] = True
    say = []
    e = np.flatnonzero(np.diff(np.concatenate([[0], (pE > .5).astype(np.int8), [0]])))
    for i, j in zip(e[::2], e[1::2]):
        if say and i - say[-1][1] <= SAY_GAP * HZ:
            say[-1][1] = j
        else:
            say.append([i, j])
    out, side = [], int(SAY_SIDE * HZ)
    for i, j in say:
        if ff.CANCEL.is_set():
            raise ff.Cancelled()
        if (j - i) / HZ < SAY or not own[i:j].all() or (pN[max(0, i - side):j + side] > .35).sum() / HZ >= 0.1:
            continue
        a, b = i / HZ, j / HZ
        t = max(0.0, a - 3)                     # mit etwas Umgebung, sonst fehlt der Erkennung der Zusammenhang
        if _speaks(_sound_of(sound, segs, t, b + 3), a - SAY_SIDE - t, b + SAY_SIDE - t) >= 0.25:
            continue
        if _speaks(sound[0][int(t * TK.SR):int((b + 3) * TK.SR)], a - t, b - t) < 0.6 * (b - a):        # Geräusch, keine Stimme
            continue
        out.append((float(a), float(b)))
    return out


def _spans(mask):
    e = np.flatnonzero(np.diff(np.concatenate([[0], np.asarray(mask).astype(np.int8), [0]])))
    return list(zip(e[::2].tolist(), e[1::2].tolist()))


def same_voices(D, O, pO):
    """Stellen, an denen in der neuen Spur der Originalton mitsamt Stimmen läuft: [(von, bis)]."""
    W, M = 2 * TK.SR, TK.SR // 50
    n = 1 << 15
    if len(pO) < min(len(O), len(D)) / TK.SR * HZ - HZ:
        return []
    count = max(0, (min(len(O), len(D)) - W - 2 * M) // (TK.SR // 2))

    def one(i):
        t = i * (TK.SR // 2)
        a, b = O[t + M:t + M + W], D[t:t + W + 2 * M]
        ea = float(np.sqrt((a * a).sum()))
        if ea < 0.3:
            return False, False
        c = np.abs(np.fft.irfft(np.fft.rfft(b, n) * np.conj(np.fft.rfft(a, n)), n)[:2 * M + 1])
        s = np.concatenate([[0.0], np.cumsum(b.astype(np.float64) ** 2)])
        same = float((c / (ea * np.sqrt(s[W:W + 2 * M + 1] - s[:2 * M + 1]) + 1e-9)).max()) > 0.9
        return same, same and (pO[int((t + M) / TK.SR * HZ):int((t + M + W) / TK.SR * HZ)] > .5).mean() > 0.35
    with ThreadPoolExecutor(8) as ex:
        r = np.array(list(ex.map(one, range(count)))).reshape(-1, 2)
    # Musik ohne Stimmen ist in beiden Fassungen gleich und zählt nicht, außer sie hängt an einer Stelle mit Stimmen
    return [(a / 2, b / 2 + 2) for a, b in _spans(r[:, 0]) if r[a:b, 1].any()]


def shared(pE, segs, sound):
    """Wo in der anderen Fassung selbst schon der Originalton mit Stimmen läuft, meist Lieder: [(von, bis)] in Zeit der Referenz"""
    only = [s for s in segs if s["src"] == "de"]
    dur = len(pE) / HZ
    x = _sound_of(sound, [dict(s, b=min(s["b"], dur)) for s in only], 0.0, dur)
    return [(max(a, s["a"]), min(b, s["b"])) for a, b in same_voices(x, sound[0], pE) for s in only if min(b, s["b"]) - max(a, s["a"]) >= 2]


def missing(pE, pG, segs, sound):
    """Alle Stellen ohne Stimmen: lange (silent) und einzelne Sätze, ohne Überschneidung."""
    out = silent(pE, pG, segs)
    return sorted(out + [(a, b) for a, b in sentences(pE, pG, segs, sound) if not any(a < y and b > x for x, y in out)])


def _through(p, t):
    """Spricht zur Zeit t jemand durchgehend, also davor und danach?"""
    i = int(round(t * HZ))
    return i >= 4 and i + 4 <= len(p) and bool((p[i - 4:i + 4] > .5).all())


def pause_near(p, t, reach):
    """Nächste Sprechpause um t (Zeit in p); t selbst, wenn es keine gibt oder p fehlt. Rückgabe: Zeit in p."""
    if p is None:
        return t
    for k in np.arange(0, int(reach * HZ) + 1) / HZ:
        for x in (t + k, t - k):
            i = int(round(x * HZ))
            if i >= 3 and i + 4 <= len(p) and (p[i - 3:i + 4] < .35).all():
                return float(x)
    return t


def said_twice(segs, pG, a, b):
    """Sekunden Sprache, die zwischen a und b läuft und in der Schnittliste noch ein zweites Mal vorkommt, egal wo"""
    de, most = [s for s in segs if s["src"] == "de" and not (s.get("alt") or s.get("room"))], 0.0
    for y in de:
        if y["b"] <= a or y["a"] >= b:
            continue
        for x in de:
            lo, hi = max(x["a"] + x["d"], max(a, y["a"]) + y["d"]), min(x["b"] + x["d"], min(b, y["b"]) + y["d"])
            if x is not y and hi - lo > 0.3:
                most = max(most, float((pG[max(0, int(lo * HZ)):max(0, int(hi * HZ))] > 0.5).sum()) / HZ)
    return most


def fewer(spots, checks, near=20.0):
    """Gleiche Meldungen dicht hintereinander werden eine. Was in einem Prüfpunkt liegt, der dasselbe fragt, fällt weg. cut: Meldung zu einem
    Schnitt, pic: Das Bild passt dort nicht. -> Stellen"""
    import re
    out = []
    for s in sorted(spots, key=lambda s: s["t"]):
        if s.get("pic") and any(c["kind"] == "uncertain" and c["a"] - 1 <= s["t"] <= c["b"] + 1 for c in checks):
            continue
        name = re.sub(r"\d+([.,]\d+)?", "#", s["why"])
        p = next((p for p in reversed(out) if p.get("_name") == name and s["t"] - p.get("b", p["t"]) <= near), None) if s.get("cut") else None
        if p:
            worst = max(p, s, key=lambda x: x.get("w", 0) if name == p["_name"] else 0)
            num = [int(n) for x in (p["why"], s["why"]) for n in re.findall(r"um (\d+) dB", x)]
            p.update(b=s["t"], n=p.get("n", 1) + 1, w=worst.get("w", 0), minor=bool(p.get("minor") and s.get("minor")))
            if num:
                p["why"] = re.sub(r"um \d+ dB", f"um {max(num)} dB", p["why"])
            continue
        out.append(dict(s, _name=name))
    return [{k: v for k, v in s.items() if k not in ("_name", "cut", "pic")} for s in out]


def calm_spots(L, R, pE, pG, lo, hi, least=0.1):
    """Zeiten zwischen lo und hi, zu denen ein Schnitt zwischen L und R kein Wort trifft: [[von, bis]]. Gemeint ist, was man hört: jedes Stück aus seiner Quelle"""
    t = np.arange(max(0.0, lo), hi, 1 / HZ)
    ok = np.ones(len(t), bool)
    for s in (L, R):
        if s["src"] == "sil" or s.get("alt"):
            continue
        p, x = (pG, t + s["d"]) if s["src"] == "de" else (pE, t)
        i = np.round(x * HZ).astype(int)
        inside = (i >= 0) & (i < len(p))
        ok &= ~inside | (np.asarray(p)[np.clip(i, 0, len(p) - 1)] < 0.35)
    e = np.flatnonzero(np.diff(np.concatenate([[0], ok.astype(np.int8), [0]])))
    return [[round(float(t[a]), 3), round(float(t[b - 1]), 3)] for a, b in zip(e[::2], e[1::2]) if (b - a) / HZ >= least]


def _hard(L, R):
    """Schnitt, der ein Wort zerteilen kann: beide Stücke nach Plan aneinandergesetzt, der Ton springt hörbar."""
    return (L["src"] == "de" and R["src"] == "de" and abs(R["a"] - L["b"]) < 1e-3 and abs(R["d"] - L["d"]) >= SOFT
            and not any(s.get(k) for s in (L, R) for k in ("room", "keep_short", "glitch", "alt", "err")))


def _spoken_between(P, u, v):
    """Sekunden Sprache zwischen zwei Zeiten der anzupassenden Fassung. P: aufsummierte Sprache je Messwert"""
    i, j = (min(max(int(round(x * HZ)), 0), len(P) - 1) for x in (min(u, v), max(u, v)))
    return (P[j] - P[i]) / HZ


JUMP = 1.5              # s: bis zu diesem Sprung wird der Schnitt verlegt. Größere sind Szenen, die ein eigenes Bild haben


def jump_cost(L, R, t, P, at):
    """Was hört man vom Schnitt bei t? Springt der Ton zurück, läuft das Stück dazwischen zweimal, springt er vor, fehlt es: Beides stört nur, wenn dort
    gesprochen wird. at: wo der Schnitt nach dem Plan liegt. Bis dahin ist der Ton um den Sprung versetzt, auch das zählt, wenn jemand spricht"""
    q = L["d"] - R["d"]
    d = R["d"] if t < at else L["d"]
    edge = 0.06                                       # am Schnitt selbst soll niemand mitten im Laut sein
    return (_spoken_between(P, t + R["d"], t + L["d"]) + 0.5 * min(1.0, abs(q)) * _spoken_between(P, t + d, at + d)
            + 0.5 * (_spoken_between(P, t + L["d"] - edge, t + L["d"] + edge) + _spoken_between(P, t + R["d"] - edge, t + R["d"] + edge)) + 0.01 * abs(t - at))


def whole_words(segs, pG, most=JUMP):
    """Schnitte mit einem Sprung bis most Sekunden dorthin legen, wo im übersprungenen oder wiederholten Stück niemand spricht. Sonst hört man ein Wort
    doppelt oder halb. Rückgabe: Zahl der verlegten Schnitte."""
    n, P = 0, np.concatenate([[0.0], np.cumsum(np.asarray(pG) > .5)])
    for L, R in zip(segs, segs[1:]):
        t = L["b"]
        if not _hard(L, R) or abs(R["d"] - L["d"]) > most or L.get("check") or R.get("check"):
            continue
        now = jump_cost(L, R, t, P, t)
        if now < 0.09:
            continue
        ts = [t + k / HZ for k in range(-int(SHIFT * HZ), int(SHIFT * HZ) + 1) if L["a"] + 0.5 < t + k / HZ < R["b"] - 0.5]
        if not ts:
            continue
        cost, to = min((jump_cost(L, R, x, P, t), abs(x - t), x) for x in ts)[::2]
        if cost > now - 0.08:
            continue
        ff.dbg(f"[Wort] Schnitt bei {fmt_time(t)} um {to - t:+.2f} s verlegt, damit nichts doppelt oder halb zu hören ist (Sprung {R['d'] - L['d']:+.3f} s, {now:.2f} auf {cost:.2f})")
        L["b"] = R["a"] = float(to)
        n += 1
    return n


HUSH = 3.0              # s: so lange darf das Original ohne Stimme laufen, wo beide sprechen. Länger sähe man Lippen ohne Ton
BACK = 6.0              # s: bis zu diesem Rücksprung läuft das Original weiter, statt dass sich der Ton wiederholt


def no_repeat(segs, pE, pG, least=0.4, hush=False):
    """Springt der Ton an einem Schnitt zurück, hört man das Stück davor noch einmal. Wird darin gesprochen und schweigt das Original dort, läuft für genau
    diese Dauer das Original: Kein Satz kommt doppelt, und es fehlt auch keiner. hush: Spricht dort auch das Original, läuft es kurz ohne Stimme.
    Rückgabe: [(von, bis)]"""
    out, P, Q = [], *(np.concatenate([[0.0], np.cumsum(np.asarray(p) > .5)]) for p in (pG, pE))
    for i in range(len(segs) - 1, 0, -1):
        L, R = segs[i - 1], segs[i]
        t, q = R["a"], L["d"] - R["d"] if L["src"] == R["src"] == "de" else 0.0
        if not 0.5 <= q <= BACK or not _hard(L, R) or any(s.get("check") or s.get("anchor") or s.get("edited_src") for s in (L, R)) or _spoken_between(P, t + R["d"], t + L["d"]) < least:
            continue
        spans = [(_spoken_between(Q, a, b), k, a, b) for k, (a, b) in enumerate(((t, t + q), (t - q, t))) if (b < R["b"] - 0.5 if not k else a > L["a"] + 0.5)]
        if not spans or min(spans)[0] >= 0.15 and not (hush and q <= HUSH):                  # auch das Original spricht: Das entscheidet ein Mensch
            continue
        both, k, a, b = min(spans)
        L["b"], R["a"] = a, b
        segs.insert(i, dict(src="en", a=a, b=b, key=None, xf=0.03, keep_short=True, norepeat=True, **(dict(calm=True) if both >= 0.15 else {})))
        out.insert(0, (a, b))
    return out


def twice(segs, pG, least=1.0, near=60.0):
    """Sätze, die kurz nacheinander zweimal laufen: [(Zeit zuerst, Zeit noch einmal, Sprechdauer, Ende)]. Mitten in der Spur springt die anzupassende Fassung dafür zurück"""
    de, out = [s for s in segs if s["src"] == "de" and not (s.get("alt") or s.get("room"))], []
    for i, y in enumerate(de):
        for x in de[:i]:
            if y["a"] - x["b"] > near:
                continue
            lo, hi = max(x["a"] + x["d"], y["a"] + y["d"]), min(x["b"] + x["d"], y["b"] + y["d"])
            said = float((pG[max(0, int(lo * HZ)):max(0, int(hi * HZ))] > 0.5).sum()) / HZ if hi - lo >= least else 0.0
            if said >= least:
                out.append((lo - x["d"], lo - y["d"], said, hi - y["d"]))
    out.sort(key=lambda r: r[1])
    keep = []
    for r in out:                               # derselbe Satz, von zerteilten Stücken mehrfach gefunden
        if keep and r[1] - keep[-1][1] < 2.0:
            keep[-1] = max(keep[-1], r, key=lambda q: q[2])
        else:
            keep.append(r)
    return keep


def chopped(segs, pG):
    """Schnitte, an denen ein Wort zerteilt bleibt: [Zeit]."""
    out = []
    for L, R in zip(segs, segs[1:]):
        t = R["a"]
        if _hard(L, R):
            hit = _through(pG, t + L["d"]) or _through(pG, t + R["d"])
        else:                                   # Wechsel zur Referenz und zurück
            hit = any(s["src"] == "de" and o["src"] in ("en", "sil") and not any(q.get(k) for q in (s, o) for k in ("room", "glitch", "alt", "err", "keep_short"))
                      and _through(pG, t + s["d"]) for s, o in ((L, R), (R, L)))
        if hit:
            out.append(float(t))
    return out


# ---------------------------------------------------------------------------- Lücken
def _free(segs, G_dur, least=0.6):
    """Teile der anzupassenden Fassung, die noch nirgends verwendet werden (Zeit dieser Fassung)."""
    used = sorted((s["a"] + s["d"], s["b"] + s["d"]) for s in segs if s["src"] == "de")
    out, pos = [], 0.0
    for a, b in used + [(G_dur, G_dur)]:
        if a - pos >= least:
            out.append((pos, a))
        pos = max(pos, b)
    return out


def _locate(E, G, a, b, u, v):
    """Ton der Referenz a..b in G zwischen u und v suchen: [(Zeit, Versatz)] der eindeutigen Fenster."""
    L = int(TK.WIN * TK.SR)
    j0, j1 = max(0, int(u * TK.SR)), min(len(G), int(v * TK.SR))
    if j1 - j0 < L:
        return []
    N = 1 << int(np.ceil(np.log2(j1 - j0 + L)))
    f = np.fft.rfftfreq(N, 1 / TK.SR)
    band = (f >= 80) & (f <= 3800)
    g = G[j0:j1].astype(np.float64)
    if g.std() < 1e-4:
        return []
    FG = np.fft.rfft(g - g.mean(), N)

    def one(t):
        i = int(t * TK.SR)
        e = E[i:i + L].astype(np.float64)
        if len(e) < L or e.std() < 1e-3 or ff.CANCEL.is_set():
            return None
        X = FG * np.conj(np.fft.rfft((e - e.mean()) * np.hanning(L), N))
        cc = np.fft.irfft(np.where(band, X / (np.abs(X) + 1e-12), 0), N)[:j1 - j0 - L + 1]
        k = int(np.argmax(cc))
        z = (cc[k] - np.median(cc)) / (1.4826 * np.median(np.abs(cc - np.median(cc))) + 1e-12)
        return (float(t), (j0 + k) / TK.SR - i / TK.SR) if z >= SEARCH_Z else None
    with ThreadPoolExecutor(min(6, ff.cores())) as ex:                  # jedes Fenster für sich, die Reihenfolge bleibt
        out = [x for x in ex.map(one, np.arange(a, b - TK.WIN + 0.01, TK.HOP)) if x]
    if ff.CANCEL.is_set():
        raise ff.Cancelled()
    return out


def _find(sound, G_dur, segs, a, b, picture=None):
    """Derselbe Ton in unbenutztem Material? (von, bis, Versatz) oder None. Mindestens zwei Fenster müssen übereinstimmen.

    Gleicher Ton heißt nicht gleiche Szene: Filmmusik kehrt wieder. Deshalb zählt nur, was genau zwischen den Nachbarn
    liegt, oder was auch das Bild bestätigt."""
    E, G = sound
    left = max((s["b"] + s["d"] for s in segs if s["src"] == "de" and s["b"] <= a + 0.01), default=0.0)
    right = min((s["a"] + s["d"] for s in segs if s["src"] == "de" and s["a"] >= b - 0.01), default=G_dur)
    if b - a < TK.WIN + 0.3:
        return None
    # Versatz der direkten Nachbarn: Geht einer mit demselben Versatz weiter, reicht der Fund bis zu ihm
    dl = next((s["d"] for s in segs if s["src"] == "de" and abs(s["b"] - a) < 0.01), None)
    dr = next((s["d"] for s in segs if s["src"] == "de" and abs(s["a"] - b) < 0.01), None)
    best = None
    for u, v in _free(segs, G_dur):
        hits = _locate(E, G, a, b, u, v)
        for _, d in hits:
            same = [t for t, x in hits if abs(x - d) < 0.004]
            if len(same) >= 2 and (best is None or len(same) > best[0]):
                # Nur das wiedergefundene Stück zählt. Am Rand kann ein Fenster schon zur nächsten Szene gehören
                x = a if dl is not None and abs(dl - d) < 0.005 else min(same) + 0.6
                y = b if dr is not None and abs(dr - d) < 0.005 else max(same) + TK.WIN - 0.6
                x, y = max(a, u - d, x), min(b, v - d, y)
                sim = picture(x, y, d) if picture and y - x >= 1.0 else None
                # Überlappende Fenster auf einem gehaltenen Akkord können sich gemeinsam irren: Ein Versatz, den keiner der
                # Nachbarn hat, braucht deutlich mehr Treffer
                known = any(q is not None and abs(q - d) < 0.2 for q in (dl, dr))
                if len(same) < (2 if known else 4 if sim is not None else 6):
                    continue
                near = left - 0.5 <= x + d and y + d <= right + 0.5
                if y - x >= 1.0 and ((near and (sim is None or sim >= 0.3)) or (sim is not None and sim >= 0.7)):
                    best = (len(same), x, y, float(np.median([q for _, q in hits if abs(q - d) < 0.004])))
    return best[1:] if best else None


def stutter(segs, log=lambda m: None):
    """Steht im Original lange dasselbe Bild und zeigt die andere Fassung es nur kurz, passt dieses kurze Stück überall ein wenig und wird immer wieder daruntergelegt: Der Ton
    stottert. Ab dem dritten Mal hintereinander ist das kein Zufall. Das erste bleibt, statt der Wiederholungen läuft das Original"""
    out, n, sec, i = [dict(s) for s in segs], 0, 0.0, 0
    while i < len(out):
        j = i
        while j + 1 < len(out) and out[j]["src"] == out[j + 1]["src"] == "de":
            x, y = out[j], out[j + 1]
            ln = min(y["b"] - y["a"], x["b"] - x["a"])
            if y["b"] - y["a"] >= 4 or x["b"] + x["d"] - y["a"] - y["d"] <= 0.5 * ln or y["a"] - x["b"] > 0.1:
                break
            j += 1
        if j - i >= 2:
            a, b = out[i + 1]["a"], out[j]["b"]
            ff.dbg(f"[Stottern] {fmt_time(a)}–{fmt_time(b)}: derselbe Ton {j - i + 1}-mal hintereinander")
            out[i + 1:j + 1] = [dict(src="en", a=a, b=b, key=f"st{a:.3f}", xf=0.03)]
            n, sec = n + 1, sec + b - a
        i += 1
    if n:
        log(f"Wiederholungen entfernt: {n} Stelle(n), zusammen {sec:.1f} s. Dort lief derselbe kurze Ton mehrmals hintereinander, jetzt läuft das Original.")
    return out


def refill(res, segs, sound, log, picture=None):
    """Referenz-Stellen durch wiedergefundenen Ton der anzupassenden Fassung ersetzen (nur bei eindeutigem Treffer)."""
    out, n, sec = [dict(s) for s in segs], 0, 0.0
    i = 0
    while i < len(out):
        s = out[i]
        if s["src"] != "en" or s.get("glitch"):
            i += 1
            continue
        hit = _find(sound, res["G_dur"], out, s["a"], s["b"], picture)
        if hit is None:
            i += 1
            continue
        x, y, d = hit
        x, y = (s["a"] if x - s["a"] < 0.3 else x), (s["b"] if s["b"] - y < 0.3 else y)
        plain = {k: v for k, v in s.items() if k not in ("bridge", "check", "moved_in", "moved_out", "gain", "run", "err")}
        new = [dict(s, b=x)] if x > s["a"] else []
        new.append(dict(plain, src="de", a=x, b=y, d=d, found=True))
        if y < s["b"]:
            new.append(dict(s, a=y))
        out[i:i + 1] = new
        n, sec = n + 1, sec + y - x
        ff.dbg(f"[Lücken] {fmt_time(x)}–{fmt_time(y)}: derselbe Ton unbenutzt gefunden bei Versatz {d:+.3f} s")
        i += len(new)
    if n:
        log(f"Lücken nachgeprüft: {n} Stelle(n), zusammen {sec:.1f} s, am Ton doch noch in der anzupassenden Fassung gefunden.")
    return out


# So nahe muss die Länge liegen, so gut muss sich decken, wann gesprochen wird. Gemessen an 700 Stücken: Bei 0,45 passt das richtige zu 80 %, ein beliebiges
# fremdes gleicher Länge zu 13 bis 29 %, bei 0,65 noch zu 1 bis 10 %. Fast gleiche Länge zwischen denselben Nachbarn ist schon für sich ein starkes Zeichen
FIT_LEN, FIT_NEAR, FIT_TALK, FIT_LOOSE = (0.7, 1.35), (0.88, 1.15), 0.45, 0.65


def fits(pE, pG, a, b, u, w):
    """Passt der ungenutzte Ton u..w der anzupassenden Fassung in die Lücke a..b der Referenz, wenn weder Geräusche noch Bild etwas verraten? Beide Stücke
    liegen zwischen denselben Nachbarn. Sind sie auch gleich lang und wird zur gleichen Zeit gesprochen, ist es dieselbe Szene.
    Rückgabe: (von, bis, Versatz, Deckung) oder None"""
    have, need = w - u, b - a
    if need < 1.0 or not FIT_LEN[0] * need <= have <= FIT_LEN[1] * need:
        return None
    e = pE[int(a * HZ):int(b * HZ)] > .5
    if e.sum() / HZ < 0.6:                                 # im Original spricht niemand: Dann gibt es keinen Anhalt, und Originalton stört nicht
        return None
    n, best = min(have, need), None
    for k in np.arange(0, abs(have - need) + 1e-6, 0.04):
        x, g = (a, u + k) if have >= need else (a + k, u)
        s = np.zeros(len(e), bool)
        part = pG[int(g * HZ):int((g + n) * HZ)] > .5
        i = int(round((x - a) * HZ))
        part = part[:max(0, len(e) - i)]
        s[i:i + len(part)] = part
        q = float((s & e).sum() / max(1, (s | e).sum()))
        if best is None or q > best[3] + 1e-9:
            best = (float(x), float(x + n), float(g - x), q)
    return best if best and best[3] >= (FIT_TALK if FIT_NEAR[0] * need <= have <= FIT_NEAR[1] * need else FIT_LOOSE) else None


def settle(segs, pE, pG, log=lambda m: None):
    """Lücken mit dem ungenutzten Ton der anzupassenden Fassung füllen, der genau dazwischen liegt (siehe fits)"""
    out, n, sec, i = [dict(s) for s in segs], 0, 0.0, 1
    while i < len(out) - 1:
        L, s, R = out[i - 1:i + 2]
        if s["src"] != "en" or s.get("glitch") or s.get("check") or s.get("edited_src") or any(x["src"] != "de" or x.get("alt") or x.get("room") for x in (L, R)):
            i += 1
            continue
        hit = fits(pE, pG, s["a"], s["b"], L["b"] + L["d"], R["a"] + R["d"])
        if hit is None:
            i += 1
            continue
        x, y, d, q = hit
        plain = {k: v for k, v in s.items() if k not in ("bridge", "check", "moved_in", "moved_out", "gain", "run", "err")}
        new = [dict(s, b=x)] if x - s["a"] > 0.02 else []
        new.append(dict(plain, src="de", a=x if new else s["a"], b=y if s["b"] - y > 0.02 else s["b"], d=d, found=True, guess=round(q, 2)))
        if s["b"] - y > 0.02:
            new.append(dict(s, a=y))
        out[i:i + 1] = new
        n, sec = n + 1, sec + y - x
        ff.dbg(f"[Lücken] {fmt_time(x)}–{fmt_time(y)}: gleich lang und gleicher Sprechrhythmus ({q:.2f}), Versatz {d:+.3f} s")
        i += len(new)
    if n:
        log(f"Lücken geschlossen: {n} Stelle(n), zusammen {sec:.1f} s, nach Länge und Sprechrhythmus mit dem Ton der anzupassenden Fassung.")
    return out


# Gemessen an Filmen, die ohne Bild zugeordnet und mit dem Ergebnis samt Bild verglichen wurden: Liegt der Ton vor und nach einer Lücke gleich, läuft die Fassung
# dort durch. Falsch war das nur, wo sich zwei Schnitte aufhoben. Dort passte der Sprechrhythmus woanders viel besser
SAME, STEADY_STEP, AWAY = 0.35, 0.04, 0.1       # s Unterschied im Versatz davor und danach, s je Stufe, so viel besser darf es woanders passen


def rhythm(pE, pG, a, b, d0, d1, win=20.0):
    """Sprechrhythmus in a..b, wenn der Versatz von d0 nach d1 läuft: (Übereinstimmung dort, beste anderswo bis 3 s daneben) oder None, wenn kaum jemand spricht"""
    near, far, ks = [], [], np.arange(-int(3 * HZ), int(3 * HZ) + 1)
    for u in np.arange(a, max(a + 0.1, b - win / 2), win / 2):
        v = min(b, u + win)
        e, d = pE[int(u * HZ):int(v * HZ)].astype(float), d0 + (d1 - d0) * ((u + v) / 2 - a) / (b - a)
        if (e > .5).sum() / HZ < 2 or e.std() < 1e-3:
            continue
        c = np.zeros(len(ks))
        for i, k in enumerate(ks):
            at = int((u + d) * HZ) + k
            g = pG[max(0, at):max(0, at + len(e))].astype(float)
            if at >= 0 and len(g) == len(e) and g.std() > 1e-3:
                c[i] = np.corrcoef(e, g)[0, 1]
        near.append(c[abs(ks) <= .25 * HZ].max())
        far.append(c[abs(ks) > .4 * HZ].max())
    return (float(np.mean(near)), float(np.mean(far))) if near else None


def through(segs, pE, pG, log=lambda m: None):
    """Quelle ohne Bild: Liegt der Ton vor und nach einer Lücke gleich, fehlt dort nichts, auch wenn die Geräusche es nicht bestätigen (schlechte Aufnahme, Band leiert).
    Dann läuft die Fassung durch, kleine Unterschiede verteilen sich in Stufen. Es sei denn, der Sprechrhythmus passt anderswo deutlich besser"""
    out, n, sec, i = [dict(s) for s in segs], 0, 0.0, 1
    while i < len(out) - 1:
        L, s, R = out[i - 1:i + 2]
        a, b = s["a"], s["b"]
        if s["src"] != "en" or s.get("glitch") or s.get("check") or s.get("edited_src") or any(x["src"] != "de" or x.get("alt") or x.get("room") for x in (L, R)) \
                or b - a < 0.02 or abs(R["d"] - L["d"]) > SAME:
            i += 1
            continue
        r = rhythm(pE, pG, a, b, L["d"], R["d"])
        if r and r[0] < r[1] - AWAY:
            ff.dbg(f"[Lücken] {fmt_time(a)}–{fmt_time(b)}: gleicher Versatz davor und danach, aber der Sprechrhythmus passt anderswo besser ({r[0]:.2f} gegen {r[1]:.2f})")
            i += 1
            continue
        plain = {k: v for k, v in s.items() if k not in ("bridge", "check", "moved_in", "moved_out", "gain", "run", "err")}
        k = min(max(1, int(np.ceil(abs(R["d"] - L["d"]) / STEADY_STEP - 1e-9))), max(1, int((b - a) / 0.5)))
        at = np.linspace(a, b, k + 1)
        new = [dict(plain, src="de", a=float(at[j]), b=float(at[j + 1]), d=float(L["d"] + (R["d"] - L["d"]) * (j + .5) / k), found=True, xf=0.03) for j in range(k)]
        new[0]["a"], new[-1]["b"] = a, b
        if b - a >= 3:                          # eine Frage je Stelle, nicht je Stufe
            new[k // 2]["guess"] = round(r[0], 2) if r else 0.7
        out[i:i + 1] = new
        n, sec = n + 1, sec + b - a
        ff.dbg(f"[Lücken] {fmt_time(a)}–{fmt_time(b)}: läuft durch, Versatz {L['d']:+.3f} -> {R['d']:+.3f} s, Rhythmus {r}")
        i += len(new)
    if n:
        log(f"Lücken geschlossen: {n} Stelle(n), zusammen {sec:.1f} s. Davor und danach liegt der Ton gleich, dort fehlt also nichts.")
    return out


def reasons(res, segs, sound, pE, pG, an):
    """Warum steht hier Referenz-Ton? [dict(a, b, why, open, talk)] – open: bitte nachhören, es könnte passendes Material geben."""
    out = []
    for i, s in enumerate(segs):
        ln = s["b"] - s["a"]
        if s["src"] != "en" or s.get("glitch") or ln < 0.5:
            continue
        L = next((x for x in reversed(segs[:i]) if x["src"] == "de"), None)
        R = next((x for x in segs[i + 1:] if x["src"] == "de"), None)
        talk = float((pE[int(s["a"] * HZ):int(s["b"] * HZ)] > .5).sum() / HZ) if pE is not None else None
        r = dict(a=float(s["a"]), b=float(s["b"]), open=False, talk=None if talk is None else round(talk, 1))
        u = L["b"] + L["d"] if L else 0.0
        v = R["a"] + R["d"] if R else res["G_dur"]
        have = v - u
        if s.get("check"):
            r["why"] = "So entschieden (Prüfpunkt)"
        elif s.get("edited_src"):
            r["why"] = "Von Hand so gewählt"
        elif L and R and have < -0.5:
            r["why"] = f"Die Szenen stehen in der Fassung {an} in anderer Reihenfolge, diese hier kommt dort nicht vor"
        elif have <= 0.35:
            r["why"] = f"Fehlt in der Fassung {an}: " + (
                "Sie schneidet hier direkt weiter" if L and R else "Sie beginnt erst danach" if R else "Sie endet hier")
        else:
            g = sound[1][int(u * TK.SR):int(v * TK.SR)] if sound is not None else np.ones(1)
            if len(g) and float(np.sqrt(np.mean(np.square(g, dtype=np.float64)))) < 10 ** (-55 / 20):
                r["why"] = f"Die Fassung {an} ist hier stumm ({have:.1f} s)"
            else:
                r["open"] = ln >= 1.5 and 0.8 * ln <= have <= 1.25 * ln and (talk is None or talk >= 0.7)
                r["why"] = (f"Die Fassung {an} hat hier {have:.1f} s eigenen Ton (gebraucht {ln:.1f} s), aber weder Bild noch "
                            "Geräusche passen zur Referenz")
        out.append(r)
    return out


def snippet(path, a_rel, t, out, length=12.0, start=0.0):
    """Hörprobe (Stereo) aus einer fertigen Datei."""
    ff.run([ff.FFMPEG, "-v", "error", "-nostdin", "-y", "-ss", f"{max(0.0, t + start - length / 2):.3f}", "-i", path, "-t",
            f"{length}", "-map", f"0:a:{a_rel}", "-ac", "2", "-ar", "48000", "-c:a", "pcm_s16le", out])
    return os.path.isfile(out)


def text(x, an):
    """Dialogstelle als Satz."""
    way = "zu spät" if x["lag"] > 0 else "zu früh"
    return (f"Dialog ({an}) vermutlich um {abs(x['lag']):.1f} s {way}".replace(".", ",") +
            (f", {x['meant']} Sätze bestätigen das ihrer Bedeutung nach" if x.get("meant") else ", die Geräusche bestätigen das" if x["sure"] else ""))
