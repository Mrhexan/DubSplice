"""Dub Doctor: einen fertigen Film prüfen, egal womit er gemacht wurde.

Verglichen wird die synchronisierte Tonspur mit dem Originalton derselben Datei: Liegt sie richtig, ist sie vollständig, klingt sie gut, bleibt
sie gleich laut? Jede Teilnote beruht auf genannten Befunden mit Zeitangabe. Alle Schwellen sind so gewählt, dass einwandfreie Filme ohne
Befund bleiben: Was auch im Originalton vorkommt (Geräusche, die wie Knackser aussehen), zählt nicht."""
import html
import json
import os
import re
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from . import analysis as A, control as CT, diagnose as DG, dubs as DU, echoes as EC, ff, losses as LS, output as OP, picture as PIC, pitch as PT, projectfile as PF, quality as QL, scenes as SC, subcheck as SK, trackrules as TRR, translate as TR, video as VID, pagestyle as PS, soundfix as SX
from .ff import fmt_time

SR, FINE = 8000, 24000
PARTS = ("Synchronität", "Vollständigkeit", "Klang", "Übergänge", "Lautstärke")
OFF_MANY = 3                    # ab so vielen sicher versetzten Dialogstellen ist der Film nicht mehr „gut“
WEIGHT = (0.35, 0.25, 0.15, 0.1, 0.15)


def limits():
    """(ab hier gut, darunter schwach): 78 und 60, außer in den Einstellungen steht etwas anderes"""
    from . import branding as B
    try:
        with open(os.path.join(B.data_dir(), "browser_einstellungen.json"), encoding="utf-8") as f:
            a, b = json.load(f)["marks"]
        return (int(a), int(b)) if 1 <= int(b) < int(a) <= 99 else (78, 60)
    except (OSError, ValueError, KeyError, TypeError):
        return 78, 60


class DoctorError(RuntimeError):
    pass


def tracks(info, dub=None, orig=None):
    """(synchronisierte Spur, Originalspur): nach Sprachangabe, sonst erste und zweite."""
    au = info["audio"]
    if not au:
        raise DoctorError("Diese Datei hat keine Tonspur.")
    code = lambda a: TR.lang_from_tag(a["lang"])
    talk = [a["rel"] for a in au if not {"comment", "visual_impaired"} & set(a.get("flags", ()))] or [0]
    if dub is None:
        dub = next((r for r in talk if code(au[r]) == "de"), next((r for r in talk if au[r].get("default")), talk[0]))
    if orig is None:
        rest = [r for r in talk if r != dub]
        orig = next((r for r in rest if code(au[r]) and code(au[r]) != code(au[dub])), rest[0] if rest else None)
    return dub, orig


def _runs(mask, least):
    e = np.flatnonzero(np.diff(np.concatenate([[0], np.asarray(mask).astype(np.int8), [0]])))
    return [(int(a), int(b)) for a, b in zip(e[::2], e[1::2]) if b - a >= least]


def _db(x):
    return 20 * np.log10(np.asarray(x) + 1e-7)


def _lowpass(taps=95, edge=3600.0):
    """Filter vor dem Verkleinern auf 8 kHz. Er muss die Stimmen bis über 3 kHz durchlassen, sonst überhört die Spracherkennung Sätze."""
    t = np.arange(taps) - taps // 2
    k = np.sinc(2 * edge / FINE * t) * np.blackman(taps)
    return (k / k.sum()).astype(np.float32)


def _scan(path, rel, say):
    """Ganze Spur lesen: Ton mit 8 kHz, Pegel je 0,1 s, Knackser [(Zeit, Stärke)]."""
    n, w = FINE // 10, FINE // 100
    st = ff.PCMStream(ff.decode_cmd(path, rel, FINE, mono=True), 1, 1)
    low, lev, clicks, t0 = [], [], [], 0.0
    rest = np.zeros(0, np.float32)
    k = _lowpass()
    while not st.eof:
        x = np.concatenate([rest, st._pull(FINE * 60)[:, 0]])
        if ff.CANCEL.is_set():
            st.close()
            raise ff.Cancelled()
        m = len(x) // n * n
        rest, x = x[m:], x[:m]
        if not m:
            break
        lev.append(np.sqrt((x.reshape(-1, n) ** 2).mean(1)))
        low.append(np.convolve(x, k, "same")[::3])
        # Knackser: ein Ausschlag von weniger als einer halben Millisekunde, weit über allem ringsum
        d = np.abs(np.diff(x, 2))
        z = d[:len(d) // w * w].reshape(-1, w)
        med = np.median(z, 1)
        med = np.maximum(np.maximum(med, np.roll(med, 1)), np.roll(med, -1)) + 2e-5
        top, at = z.max(1), z.argmax(1)
        for i in np.flatnonzero((top > 30 * med) & (top > 0.03)):
            p = i * w + at[i]
            if (d[max(0, p - w // 2):p + w // 2] > 0.15 * top[i]).sum() <= 12:
                clicks.append((t0 + p / FINE, float(top[i] / med[i])))
        t0 += m / FINE
        say(t0)
    err = st.errors()
    st.close()
    if not low:
        raise DoctorError("Die Tonspur lässt sich nicht lesen. " + err.strip()[-200:])
    return np.concatenate(low), np.concatenate(lev), clicks


def _offsets(D, O, dur, say):
    """Versatz der neuen Spur gegen das Original, alle 2 s: (Zeit, Versatz, Güte)."""
    snd = LS._Sound(O, D)
    ts = np.arange(4, dur - 13, 2.0)

    def one(t):
        c, lo = snd.curve(t, 8.0, -2.5, 2.5)
        i = int(c.argmax())
        return t, lo + i / SR, float(c[i])
    out = []
    with ThreadPoolExecutor(8) as ex:
        for i, r in enumerate(ex.map(one, ts)):
            out.append(r)
            if i % 100 == 0:
                LS._stop()
                say(i / max(1, len(ts)))
    return np.array(out).reshape(-1, 3)


def _agree(off):
    """Zusammenhängende, sich bestätigende Messungen: [(von, bis, Versatz, Zahl)]. Einzelne Treffer können Zufall sein."""
    out = []
    for t, o, q in off:
        if q < 12:
            continue
        if out and t - out[-1]["t1"] <= 14 and abs(o - np.median(out[-1]["o"])) < 0.012:
            out[-1]["t1"] = t
            out[-1]["o"].append(o)
        elif len(out) > 1 and t - out[-2]["t1"] <= 14 and abs(o - np.median(out[-2]["o"])) < 0.012:       # ein Ausreißer dazwischen
            out.pop()
            out[-1]["t1"] = t
            out[-1]["o"].append(o)
        else:
            out.append(dict(t0=t, t1=t, o=[o]))
    return [(x["t0"], x["t1"] + 8, float(np.median(x["o"])), len(x["o"])) for x in out if len(x["o"]) >= 4]


# Ab wann merkt man, dass Ton und Lippen nicht zusammenpassen, und ab wann stört es (s)? Richtwerte aus ITU-R BT.1359. Zu später Ton fällt viel
# weniger auf, das ist man von der Entfernung gewohnt
EARLY, LATE = 45, 125                   # ms: ab hier merkt man es. Wer genauer oder großzügiger prüfen will, stellt eigene Werte ein
HURTS = (2.0, 1.48)                     # beim Wievielfachen davon es stört (90 und 185 ms)
BLUR = 0.06                             # s: so weit können Messungen einzelner Stellen streuen, darunter wird nichts gemeldet
OWN = [None]                            # für einen Aufruf vorgegeben (Kommandozeile), sonst gilt die Einstellung


def tolerance():
    """(zu früh ab ms, zu spät ab ms)"""
    if OWN[0]:
        return OWN[0]
    from . import branding as B
    try:
        with open(os.path.join(B.data_dir(), "browser_einstellungen.json"), encoding="utf-8") as f:
            a, b = json.load(f)["sync_limits"]
        return (int(a), int(b)) if 10 <= int(a) <= 500 and 10 <= int(b) <= 500 else (EARLY, LATE)
    except (OSError, ValueError, KeyError, TypeError):
        return EARLY, LATE


def felt(o, least=0.0, limits=(EARLY, LATE)):
    """Wie sehr fällt ein Versatz auf? 0: gar nicht, 0,5: ab hier stört es, 1: grob daneben. o > 0: Der Ton kommt zu spät"""
    k = int(o > 0)
    lo, hi, x = max(limits[k] / 1000, least), limits[k] / 1000 * HURTS[k], abs(o)
    return 0.0 if x <= lo else 0.5 * (x - lo) / (hi - lo) if x < hi else min(1.0, 0.5 + 0.5 * (x - hi) / 0.3)


def _placed(good):
    """Lage der Spur beurteilen. good: [(von, bis, Versatz, Zahl der Messungen)]. Rückgabe: (Versatz der ganzen Spur, [Befund mit cost], Satz)
    Gewertet wird, was man merkt. Kleinere Abweichungen stehen als Hinweis da: Wer von Hand nach Gehör schneidet, hat davon viele, und das ist kein Fehler."""
    t_off = np.repeat([o for _, _, o, _ in good], [k for *_, k in good])
    whole, n, out, lim = float(np.median(t_off)), len(t_off), [], tolerance()

    def put(level, cost, title, cause, advice, places=()):
        out.append(dict(level=level, cost=cost, title=title, cause=cause, advice=advice, places=places))
    bad = felt(whole, limits=lim)
    if bad or abs(whole) >= 0.045:
        put(DG.ACT if bad >= 0.5 else DG.LISTEN if bad else DG.INFO, min(90, 10 + 80 * bad) if bad else 0, f"Die ganze Spur liegt {abs(whole) * 1000:.0f} ms zu {'spät' if whole > 0 else 'früh'}",
            "Der Ton wurde mit einem falschen Startwert eingefügt." if bad else "So wenig merkt man meist nicht.",
            f"In DubSplice „Ganze Spur verschieben“ auf {-whole * 1000:+.0f} ms stellen, oder im Player ausgleichen.")
    base = whole if bad else 0.0                    # ein merklicher Gesamtversatz ist schon gemeldet, hier zählt, was davon abweicht
    off = [(u, w, o - base, k, felt(o - base, BLUR, lim)) for u, w, o, k in good if abs(o - base) > BLUR]
    count = lambda xs: len(DG._join([(u, w) for u, w, *_ in xs], 1.0))
    heard, faint = [x for x in off if x[4] > 0], [x for x in off if not x[4] and abs(x[2] + base - whole) > BLUR]
    if heard:
        worst, share, much = max(abs(o) for _, _, o, *_ in heard), sum(x[3] for x in heard) / n, max(x[4] for x in heard)
        short = max(w - u for u, w, *_ in heard) <= 30
        put(DG.ACT if worst > 0.25 and share > 0.03 else DG.LISTEN, min(75, 6 + 140 * share + 25 * min(1.0, worst)) * (0.4 + 0.6 * min(1.0, 2 * much)),
            DG._n(count(heard), "An einer Stelle", "An {} Stellen") + f" liegt der Ton {'daneben' if much >= 0.5 else 'leicht daneben'}, bis zu {worst * 1000:.0f} ms",
            "Gemeinsame Geräusche beider Tonspuren kommen dort nicht gleichzeitig. " + ("Bei so kurzen Stellen wurde oft schon die Synchronfassung so gemischt." if short else
                                                                                      "Meist fehlt in einer Fassung ein Stück, oder die Geschwindigkeit stimmt nicht."),
            ("Ansehen und auf die Lippen achten. Passen sie nicht, die Tonspur mit DubSplice neu anpassen." if short else
             "Die Tonspur mit DubSplice neu anpassen: Sie wird dann abschnittsweise ausgerichtet.") if much >= 0.5 else "Ansehen und auf die Lippen achten. Fällt dir nichts auf, ist nichts zu tun.",
            [(u, w) for u, w, *_ in heard])
    if faint:
        put(DG.INFO, 0, DG._n(count(faint), "An einer Stelle", "An {} Stellen") + f" weicht der Ton leicht ab, bis zu {max(abs(o) for _, _, o, *_ in faint) * 1000:.0f} ms",
            "So wenig merkt man beim Ansehen meist nicht, vor allem wenn der Ton etwas später kommt.", "", [(u, w) for u, w, *_ in faint])
    calm = 100 * np.mean([felt(o, BLUR, lim) == 0 for o in t_off])
    return whole, out, f"An {calm:.0f} % der gemessenen Stellen fällt kein Versatz auf. Auf 40 ms genau: {100 * np.mean(np.abs(t_off - whole) <= 0.04):.0f} %"


def _score(raw, items):
    """(Teilnoten, Gesamtnote) aus den ungerundeten Punkten"""
    pts = {p: None if v is None else int(round(max(0.0, min(100.0, v)))) for p, v in raw.items()}
    known = [(pts[p], w) for p, w in zip(PARTS, WEIGHT) if pts[p] is not None]
    mean = sum(p * w for p, w in known) / sum(w for _, w in known)
    total = int(round(min(mean, min(p for p, _ in known) + 30)))               # eine schlechte Teilnote lässt sich nicht wegmitteln
    return pts, min(total, 70) if any(x["level"] == DG.ACT for x in items) else total


OURS = ("Synchronität", "Übergänge")             # daran arbeitet DubSplice, die übrigen Teile bringt vor allem die Synchronfassung mit


def two_sides(points):
    """Zwei Zahlen statt einer: Wie gut sitzt der Ton, und wie viel gibt die Synchronfassung her? points: {Teil: Punkte}. Eine gekürzte oder anders abgemischte
    Fassung drückt die Note, auch wenn alles richtig sitzt. -> dict(fit, source), None ohne Messung"""
    def mean(ours):
        known = [(points[p], w) for p, w in zip(PARTS, WEIGHT) if (p in OURS) == ours and points.get(p) is not None]
        return int(round(sum(p * w for p, w in known) / sum(w for _, w in known))) if known else None
    return dict(fit=mean(True) if points.get("Synchronität") is not None else None, source=mean(False))


def label(items):
    """Was gefunden wurde, als Zahl und ohne Urteil: Ob es stört, hört nur ein Mensch"""
    n = sum(max(1, len(x.get("places") or ())) for x in items if x["level"] != DG.INFO)
    return DG._n(n, "eine Stelle zum Nachhören", "{} Stellen zum Nachhören") if n else "nichts zum Nachhören"


def without(r, wrong):
    """Ergebnis neu rechnen, ohne die Befunde mit diesen Titeln: Was jemand als „kein Fehler“ abhakt, zählt nicht mehr. Der Mensch hat das letzte Wort"""
    if not r.get("raw"):
        return r
    rest = [x for x in r["items"] if x["title"] not in wrong]
    raw = dict(r["raw"])
    for x in r["items"]:
        if x["title"] in wrong and raw.get(x["part"]) is not None:
            raw[x["part"]] += x.get("cost") or 0
    pts, total = _score(raw, rest)
    return dict(r, total=total, grade=label(rest), parts=[dict(p, points=pts[p["name"]]) for p in r["parts"]])


def shown():
    """Will der Benutzer die Note sehen? Ohne sie bleiben die Befunde"""
    from . import branding as B
    try:
        with open(os.path.join(B.data_dir(), "browser_einstellungen.json"), encoding="utf-8") as f:
            return "grade" not in (json.load(f).get("film_info_off") or [])
    except (OSError, ValueError, AttributeError, TypeError):
        return True


def _over_minutes(D, O, dur, known, win=90.0, hop=30.0):
    """Lage dort messen, wo kurze Stücke nichts hergeben: gemeinsame Geräusche über anderthalb Minuten zusammengezählt. known: schon sicher gemessene
    Bereiche. Rückgabe wie _agree. Unabhängig von der Zuordnung, denn gemessen wird nur an der fertigen Datei."""
    from . import track as TK
    got = TK.measure(O, D, [(2.0, dur - 2, 0.0)], reach=0.6)[0]
    if got is None:
        return []
    ts, C = got
    K = np.hanning(11)[1:-1]
    V = np.stack([np.convolve(r, K / K.sum(), "same") for r in np.clip(C - TK.FLOOR, 0, TK.TOP)])
    mid, c, out = V.shape[1] // 2, ts + TK.WIN / 2, []
    for t in np.arange(0, dur - win / 2, hop):
        rows = (c >= t) & (c < t + win)
        if rows.sum() < 0.4 * win / TK.HOP or sum(max(0.0, min(w, t + win) - max(u, t)) for u, w, *_ in known) > win / 3:
            continue
        s = V[rows].sum(0)
        m = np.median(s)
        z = (s - m) / (1.4826 * np.median(np.abs(s - m)) + 1e-9)
        i = int(z.argmax())
        rest = max(z[:max(0, i - 25)].max(initial=0), z[i + 26:].max(initial=0))
        if z[i] < 5.5 or z[i] < 1.5 * rest:
            continue
        o = (i - mid) / 1000
        if out and t <= out[-1][1] and abs(o - out[-1][2]) < 0.02:
            u, w, p, k = out[-1]
            out[-1] = (u, t + win, (p * k + o * 6) / (k + 6), k + 6)
        else:
            out.append((t, t + win, o, 6))
    return out


# Weite Suche: Ton, der um viele Sekunden falsch liegt. Beim feinen Messen fällt er nicht auf, dort sieht er aus wie „nicht messbar“
FAR, FAR_WIN, FAR_HOP = 30.0, 12.0, 6.0


def _bands(x):
    """Lautstärke-Änderungen in vier Tonlagen, 100 Werte je Sekunde. Geräusche und Musik beider Fassungen stimmen darin überein, Stimmen nicht."""
    n = SR // 100
    if len(x) < 4 * n:
        return np.zeros((0, 4), np.float32)
    s = np.abs(np.fft.rfft(x[:len(x) // n * n].reshape(-1, n) * np.hanning(n), axis=1)) ** 2
    y = np.diff(np.log(np.stack([s[:, a:b].sum(1) for a, b in ((1, 4), (4, 9), (9, 18), (18, 38))], 1) + 1e-6), axis=0)
    return ((y - y.mean(0)) / (y.std(0) + 1e-6)).astype(np.float32)


def _far(D, O, dur, known):
    """Wo liegt der Ton um mehr als 2 bis 30 s falsch? known: sicher gemessene Bereiche, dort wird nicht gesucht. Rückgabe: [(von, bis, Versatz)]
    Zusammengezählt werden 5 und 12 Fenster (36 und 78 s): Eines allein sagt bei leiser Tonmischung zu wenig. Gezählt wird nur, was mehrmals
    nacheinander denselben Versatz ergibt, während an der richtigen Stelle nichts übereinstimmt: Ein sich wiederholendes Musikstück passt auch an
    der falschen Stelle, dann aber ebenso an der richtigen."""
    eo, ed, n, L = _bands(O), _bands(D), int(FAR_WIN * 100), int(FAR * 100)
    ts = np.arange(0, max(0.0, dur - FAR_WIN), FAR_HOP)
    free = np.array([sum(max(0.0, min(w, t + FAR_WIN) - max(u, t)) for u, w, *_ in known) < FAR_WIN / 3 for t in ts], bool)

    def one(t):
        LS._stop()
        i = int(t * 100)
        a = eo[i:i + n]
        b = np.zeros((2 * L + n, 4), np.float32)                                       # vor dem Anfang und nach dem Ende: Stille
        part = ed[max(0, i - L):i + L + n]
        b[max(0, L - i):max(0, L - i) + len(part)] = part
        N = 1 << int(np.ceil(np.log2(len(b) + n)))
        c = np.fft.irfft((np.fft.rfft(b, N, axis=0) * np.conj(np.fft.rfft(a, N, axis=0))).sum(1), N)[:2 * L + 1]
        c = np.convolve((c - c.mean()) / (c.std() + 1e-9), (0.5, 1.0, 0.5), "same")   # 10 ms Unschärfe
        return np.clip(c / (c.std() + 1e-9), -4, 9).astype(np.float32)                 # ein einzelner Knall überstimmt die anderen Fenster nicht
    out = []
    with ThreadPoolExecutor(8) as ex:
        for u, w in _runs(free, 5):
            Z = np.stack(list(ex.map(one, ts[u:w])))
            for join in (5, 12):
                S = Z[:join].sum(0) if len(Z) >= join else None
                for k in range(len(Z) - join + 1):
                    if k:
                        S = S + Z[k + join - 1] - Z[k - 1]
                    z = S / np.sqrt(join)
                    m = int(z.argmax())
                    o, here = (m - L) / 100, z[L - 60:L + 61].max()
                    rest = max(z[:max(0, m - 5)].max(initial=0), z[m + 6:].max(initial=0))
                    if z[m] < 7 or abs(o) <= 2 or here > 0.6 * z[m] or rest > 0.75 * z[m]:
                        continue
                    on = np.flatnonzero(Z[k:k + join, max(0, m - 3):m + 4].max(1) >= 3)     # wo im Fenster es tatsächlich passt
                    on = np.array([x for x in on if x - 1 in on or x + 1 in on])           # ein einzelnes Fenster am Rand ist Zufall
                    if len(on) < 3:
                        continue
                    a, b = float(ts[u + k + on[0]]), float(ts[u + k + on[-1]] + FAR_WIN)
                    x = next((x for x in out if a <= x["b"] + FAR_HOP and b >= x["a"] - FAR_HOP and abs(o - x["o"][-1]) <= 0.06), None)
                    if x:
                        x["a"], x["b"] = min(x["a"], a), max(x["b"], b)
                        x["o"].append(o)
                    else:
                        out.append(dict(a=a, b=b, o=[o]))
    return [(x["a"], x["b"], float(np.median(x["o"]))) for x in sorted(out, key=lambda x: x["a"]) if len(x["o"]) >= 3]


def _far_words(wide, dur):
    """(Stufe, Punktabzug, Titel, Ursache, Rat) für weit verschobenen Ton. Kurze Stellen können schon in der Synchronmischung so sein"""
    places, worst = DG._join([(u, w) for u, w, _ in wide], 1.0), max((o for *_, o in wide), key=abs)
    long = sum(w - u for u, w in places)
    short = long < 60
    return (DG.LISTEN if short else DG.ACT, 8 if short else min(90, 25 + 150 * long / max(1.0, dur)), DG._n(len(places), "An einer Stelle", "An {} Stellen") + f" liegt der Ton weit daneben, bis zu {DG._num(abs(worst), 's')}",
            "Was dort zu hören ist, gehört zu einer anderen Stelle des Films" + (": Es kommt zu spät. " if worst > 0 else ": Es kommt zu früh. ") + ("Bei so kurzen Stellen kann schon die Synchronfassung so gemischt sein." if short else "So etwas entsteht, wenn in einer Quelle ein Stück fehlt oder Bild und Ton der Quelle selbst nicht zusammenpassen."),
            "Ansehen und auf die Lippen achten." if short else "Die Tonspur mit DubSplice neu anpassen: Sie wird dann abschnittsweise ausgerichtet.")


def _from_dub(path, dur):
    """[(von, bis)], wo der Ton laut der Projektdatei neben dem Film aus der anderen Fassung stammt. Leer, wenn es keine passende gibt."""
    from . import refill
    try:
        p, start = refill.project_of(path) or ("", 0.0)
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
        return DG._join([(s["a"] - start, s["b"] - start) for s in d["segs"] if s["src"] in ("de", "alt")], 0.1) if start or abs(d["E_dur"] - dur) < 2 else []
    except (OSError, ValueError, KeyError, TypeError):
        return []


def _one_line(path, dur):
    """Hat DubSplice diesen Film ohne Schnitte angelegt, weil Bild und Stimmen durchgehend passen (siehe steady.py)?"""
    from . import refill, steady
    try:
        p, start = refill.project_of(path) or ("", 0.0)
        with open(p, encoding="utf-8") as f:
            return not start and steady.whole(json.load(f), dur)
    except (OSError, ValueError, KeyError, TypeError):
        return False


def _by_picture(x):
    """Befund zur Lage der Geräusche, wenn Bild und Stimmen durchgehend passen: Dann ist nur die Musik anders angelegt, und das ist kein Fehler"""
    n = len(DG._join(x["places"], 1.0))
    return dict(x, level=DG.INFO, cost=0, title=DG._n(n, "An einer Stelle", "An {} Stellen") + " liegen Musik oder Geräusche anders als im Original",
                cause="So wurde diese Synchronfassung gemischt. Das Bild läuft ohne Schnitt durch, und die Dialoge passen dazu.", advice="")


def _in_source(places, O, src, say=lambda f: None):
    """Welche Stellen laufen auch in der Quelle der Synchronfassung im Original? Für Filme ohne Projektdatei. Rückgabe: [(von, bis)]"""
    info = ff.probe(src)
    if not info["audio"]:
        return []
    k = next((a["rel"] for a in info["audio"] if TR.lang_from_tag(a["lang"]) == "de"), 0)
    x = ff.read_all_mono(src, k, SR)
    CO, CX = (A.coarse_feat(A.features(y)) for y in (O, x))
    n, out, tempo = 6 * SR, [], (1.0, 25 / (24000 / 1001), (24000 / 1001) / 25)
    for i, (u, w) in enumerate(places):
        say(i / len(places))
        spots = [t for t in np.linspace(u + 0.5, max(u + 0.5, w - 6.5), int(min(5, max(1, (w - u) // 8)))) if t + 6 <= len(O) / SR]
        hits = 0
        for t in spots:
            e = CO[:, int(t * A.FPS):int((t + 6) * A.FPS)]
            best = (0.0, 0, 1.0)
            for r in tempo:
                g = A.norm_rows(A._resample_feat(e, 1 / r))                        # so lang ist die Stelle in der Quelle
                q = A.ncc_search(g, CX, 0, CX.shape[1])
                if q and q[1] > best[0]:
                    best = (q[1], q[0], r)
            q, at, r = best
            ref = O[int(t * SR):int(t * SR) + n]
            a0 = max(0, int(at / A.FPS * SR) - SR // 10)
            y = x[a0:a0 + int((n + SR // 5) / r) + 8]
            if r != 1:
                y = np.interp(np.arange(int(len(y) * r)) / r, np.arange(len(y)), y).astype(np.float32)
            if q < 0.3 or len(y) < SR or len(ref) < n:
                continue
            m = 1 << int(np.ceil(np.log2(len(y) + n)))
            part = ref[n // 3:n // 3 + SR]                                          # eine Sekunde: länger laufen alte Bänder auseinander
            c = np.abs(np.fft.irfft(np.fft.rfft(y, m) * np.conj(np.fft.rfft(part, m)), m)[:max(1, len(y) - SR)])
            s = np.concatenate([[0.0], np.cumsum(y.astype(np.float64) ** 2)])
            lev = np.sqrt((part ** 2).sum()) * np.sqrt(s[SR:SR + len(c)] - s[:len(c)]) + 1e-9
            hits += float((c / lev).max()) > 0.75
        if spots and hits >= 0.5 * len(spots):
            out.append((u, w))
    return out


def _same_there(places, own):
    """Aufteilen in (fehlt, läuft schon in der anderen Fassung so)"""
    out = [], []
    for u, w in places:
        out[sum(max(0.0, min(w, y) - max(u, x)) for x, y in own) >= 0.8 * (w - u)].append((u, w))
    return out


def _meant(late, O, D, pO, pD, whole, lang_o, lang_d, log):
    """Versetzt wirkende Dialoge nach der Bedeutung gegenprüfen. Was richtig liegt, fällt weg."""
    from . import meaning as MN
    out = []
    for x in late[:8]:
        mid = (x["a"] + x["b"]) / 2
        try:
            got = MN.find(O, D, SR, mid - 4, mid + 4, whole, lang_o, lang_d, reach=6.0, voices=(pO, pD), hz=CT.HZ)
        except ff.Cancelled:
            raise
        except Exception as e:      # noqa: BLE001 – dann bleibt der Befund, wie er war
            ff.dbg(f"[Doctor] Bedeutung: {e}")
            return late
        if not MN.sure(got):
            out.append(x)
        elif abs(got[0][0] - whole) >= 0.35:
            out.append(dict(x, lag=round(got[0][0] - whole, 2), meant=got[0][2]))
    return out + late[8:]


def _off_words(off):
    """Befund zu Dialogen, deren Versatz auch die Geräusche zeigen. Drei solche Stellen kann niemand überhören, dann ist die Note begrenzt"""
    secs = sum(x["b"] - x["a"] for x in off)
    return (DG.ACT if len(off) >= OFF_MANY else DG.LISTEN, "Synchronität", min(60, 6 * len(off) + secs / 10),
            DG._n(len(off), "An einer Stelle", "An {} Stellen") + " liegt der Dialog daneben, " + ("um " if len(off) == 1 else "bis zu ") + DG._num(max(abs(x["lag"]) for x in off), "s"),
            "Stimmen und Geräusche zeigen dort denselben Versatz.", "Im Editor die Stelle wählen und den Block verschieben, oder „Andere Stelle suchen“.", [(x["a"], x["b"]) for x in off])


def _picture(path, info, full):
    """Befunde zum Bild. full: jedes Bild ansehen (Standbild, Schwarzbild, durchlaufendes Bild), sonst nur Stichproben."""
    if not info["video"]:
        return []
    r = PIC.look(path, info)
    fp = VID.fingerprints(path, info) if full else None
    seen = PIC.faults(fp) if fp else ()
    r["faulty"] = fp["faulty"] if fp else 0
    return PIC.findings("diesem Film", seen, r, True, info["duration"])


def check(path, dub=None, orig=None, progress=None, log=lambda m: None, picture=False, source=None, home=None):
    """Film prüfen, mit picture auch jedes einzelne Bild. source: Quelle der Synchronfassung, um zu wissen, was dort schon im Original lief. Rückgabe: dict(total, grade, parts=[dict(name, points, text)], items=[wie diagnose.findings], …)."""
    P = progress or (lambda f, t="": None)
    ff.check_tools()
    info = ff.probe(path)
    dub, orig = tracks(info, dub, orig)
    a = info["audio"][dub]
    dur = a["duration"] or info["duration"] or 1.0
    done = [0.0, 0.0 if orig is not None else 1.0]

    def scan(k, rel):
        def say(t):
            done[k] = min(1.0, t / dur)
            P(0.02 + 0.28 * min(done), "Beide Tonspuren werden gelesen")
        return _scan(path, rel, say)
    items, notes = [], []
    pts = dict.fromkeys(PARTS, 100.0)
    text = {}

    def add(level, part, cost, title, cause, advice, places=()):
        pts[part] -= cost
        items.append(dict(level=level, part=part, cost=round(float(cost), 1), title=title, cause=cause, advice=advice, places=DG._join(places, 1.0)))
    n_ = DG._n
    TX = SK.tracks(info)
    # Der Vergleich aller Sprachen braucht nichts von den übrigen Messungen und dauert am längsten: Er läuft von Anfang an nebenher
    more = ThreadPoolExecutor(1)
    all_ = more.submit(matrix, path, orig) if orig is not None and len(info["audio"]) > 2 else None
    side = ThreadPoolExecutor(9)
    try:
        return _check(side, all_, path, info, dub, orig, a, scan, picture, source, items, notes, pts, text, add, n_, TX, P, log, home or path)
    finally:
        more.shutdown(wait=True, cancel_futures=True)
        side.shutdown(wait=True, cancel_futures=True)


def _check(side, all_, path, info, dub, orig, a, scan, picture, source, items, notes, pts, text, add, n_, TX, P, log, home):
    """Erster Teil von check: alles lesen"""
    with tempfile.TemporaryDirectory(prefix="dubsplice_") as td, ThreadPoolExecutor(5) as ex:
        pic = ex.submit(_picture, path, info, picture)
        texts = ex.submit(SK.extract, path, TX, td)
        jobs = [ex.submit(scan, 0, dub)] + ([ex.submit(scan, 1, orig)] if orig is not None else [])
        q = side.submit(QL.measure, path, dub)               # gebraucht wird sie erst beim Klang
        (D, lD, cD), *rest = [j.result() for j in jobs]
        if picture:
            P(0.31, "Bilder werden geprüft")
        try:
            items += [dict(x, part="Bild") for x in pic.result()]
        except (RuntimeError, ValueError, OSError) as e:
            notes.append("Das Bild ließ sich nicht prüfen.")
            ff.dbg(f"[Doctor] Bild: {e}")
        try:
            texts = texts.result()
        except (RuntimeError, OSError) as e:
            texts = {}
            ff.dbg(f"[Doctor] Untertitel: {e}")
    O, lO, cO = rest[0] if rest else (None, None, [])
    sec = len(D) / SR
    P(0.32, "Stimmen werden gesucht")
    # Was voneinander nichts wissen muss, wird gleichzeitig gemessen. Verwendet werden die Werte unten in derselben Reihenfolge wie immer
    return _judge(side, all_, path, info, dub, orig, sec, D, lD, cD, O, lO, cO, q, texts, TX, items, notes, pts, text, add, n_, P, a, source, log, home)


def _judge(side, all_, path, info, dub, orig, sec, D, lD, cD, O, lO, cO, q, texts, TX, items, notes, pts, text, add, n_, P, a, source, log, home):
    """Zweiter Teil von check: aus den gelesenen Spuren die Befunde und Noten bilden"""
    first = [side.submit(CT.voice, x) for x in (D, O) if x is not None]
    rooms = [side.submit(SC.measure, path, k, v.result) for k, v in zip((dub, orig), first)]           # braucht die Stimmen erst ganz am Ende
    raw_ = side.submit(_offsets, D, O, min(sec, len(O) / SR), lambda f: None) if O is not None else None
    pD, pO = first[0].result(), first[1].result() if len(first) > 1 else None
    code_ = TR.lang_from_tag(info["audio"][dub]["lang"])
    talk_ = side.submit(DU.language_map, D, pD) if pO is not None and pD is not None and code_ else None
    both_ = side.submit(CT.same_voices, D, O, pO) if pO is not None and pD is not None else None
    twice_ = side.submit(EC.find, D, O, pD) if pD is not None else None
    tones_ = side.submit(lambda: SX.whistles(SX._pieces(path, dub, info["duration"] or 0.0), 48000))

    P(0.36, "Klang wird Stelle für Stelle gemessen")
    sD, sO = rooms[0].result(), rooms[1].result() if len(rooms) > 1 else None

    # --- Klang
    q = q.result()
    v = QL.judge(q)
    pts["Klang"] = v["points"]
    for cost, what, why in v["minus"]:
        items.append(dict(level=DG.LISTEN if cost >= 12 else DG.INFO, part="Klang", title=what, cause=why,
                          advice="Eine andere Aufnahme suchen oder in DubSplice „Alten Ton auffrischen“ probieren." if cost >= 12 else "", places=[]))
    notes += v["notes"]

    bad = SC.distorted(sD)
    if bad and v["points"] >= 80:                       # sonst steht die Übersteuerung schon für die ganze Spur da
        add(DG.LISTEN, "Klang", min(15, 3 * len(bad)), n_(len(DG._join(bad, 1.0)), "Eine Stelle ist", "{} Stellen sind") + " übersteuert", "Die lautesten Töne sind dort abgeschnitten und können verzerren.",
            "Anhören. „Übersteuerung mindern“ in DubSplice glättet das zum Teil.", bad)
    if sO is not None:
        mud = SC.unclear(sD, sO)
        if mud:
            add(DG.LISTEN, "Klang", min(15, 4 * len(mud)), n_(len(mud), "An einer Stelle", "An {} Stellen") + " sind die Stimmen schlecht zu verstehen", "Sie gehen dort im Hintergrund unter, im Original nicht.",
                "Anhören. „Leise Dialoge anheben“ kann helfen.", mud)
        turn = [t for t in SC.width_changes(sD) if not any(abs(t - x) < 60 for x in SC.width_changes(sO))]
        if turn:
            add(DG.LISTEN, "Übergänge", min(20, 6 * len(turn)), n_(len(turn), "Einmal wechselt", "{} Mal wechselt") + " der Ton zwischen Mono und Stereo", "Dort beginnt vermutlich ein Stück aus einer anderen Aufnahme.",
                "Über Kopfhörer anhören, dort fällt es am meisten auf.", [(t, t) for t in turn])
        tint = SC.timbre_changes(sD, sO)
        if tint:
            add(DG.LISTEN, "Übergänge", min(20, 6 * len(tint)), n_(len(tint), "Einmal ändert", "{} Mal ändert") + " sich der Klang der neuen Spur dauerhaft", "Ab dort klingt sie heller oder dumpfer als vorher, das Original aber nicht. So klingt es, wenn "
                "eine andere Aufnahme beginnt.", "Anhören. DubSplice gleicht den Klang eingesetzter Stücke an.", [(t, t) for t, _ in tint])

    # --- Pfeifton: ein schmaler Ton über den ganzen Film. Viele hören ihn nicht, deshalb kostet er keine Punkte
    tones = tones_.result()
    if tones:
        add(DG.INFO, "Klang", 0, f"Dauernder Pfeifton bei {tones[0][0] / 1000:.1f} kHz".replace(".", ","), SX.origin(tones[0][0]) or "Er steht den ganzen Film über, an lauten wie an leisen Stellen.",
            "„Pfeifton entfernen“ schreibt eine Kopie ohne ihn. So hohe Töne hören vor allem jüngere Leute.")

    # --- Knackser: nur, wenn es viel mehr sind als im Original
    near = np.array([t for t, _ in cO])
    own = [(t, s) for t, s in cD if not len(near) or np.abs(near - t).min() > 0.1]
    rate, base = 3600 * len(own) / sec, 3600 * len(cO) / sec if O is not None else 60.0
    if rate > 150 and rate > 4 * max(base, 20):
        add(DG.LISTEN, "Klang", 12, f"Knistern: etwa {rate:.0f} Knackser je Stunde", f"Der Originalton hat nur {base:.0f}. Das ist typisch für alte Bänder und Lichtton.",
            "In DubSplice „Alten Ton auffrischen“ wählen, das entfernt die meisten.", [(t, t) for t, _ in sorted(own, key=lambda x: -x[1])[:8]])
    hard = [(t, t) for t, s in own if s > 100]
    if 0 < len(hard) <= 12:
        add(DG.LISTEN, "Übergänge", min(30, 5 * len(hard)), n_(len(hard), "Ein deutlicher Knackser", "{} deutliche Knackser"), "Oft sitzt so etwas an einer Schnittstelle ohne Überblendung.",
            "Anhören. Mit DubSplice neu geschnitten, wird jeder Übergang überblendet.", hard)

    # --- Doppelte Silben: an einem Schnitt springt der Ton zurück
    twice = twice_.result() if twice_ else []
    if twice:
        add(DG.LISTEN, "Übergänge", min(30, 3 * len(twice)), n_(len(twice), "An einer Stelle", "An {} Stellen") + " läuft ein kurzes Stück Sprache doppelt",
            "Das klingt wie ein Echo oder eine doppelte Silbe. Meist springt der Ton dort an einem Schnitt ein Stück zurück, manchmal steckt es schon in der Aufnahme.", "Anhören. Mit DubSplice neu angepasst, liegen die Schnitte in Sprechpausen.", [(t, t + q) for t, q in twice])

    # --- Aussetzer
    m = min(len(lD), len(lO)) if O is not None else len(lD)
    dD = _db(lD[:m])
    dO = _db(lO[:m]) if O is not None else np.full(m, -30.0)
    gone = [(u / 10, w / 10) for u, w in _runs((dD < -65) & (dO > -45), 4) if u > 20 and w < m - 20]
    if gone and O is not None:
        lost = sum(w - u for u, w in gone)
        add(DG.LISTEN if lost < 20 else DG.ACT, "Vollständigkeit", min(60, 5 * len(gone) + 2 * lost), n_(len(gone), "Ein Aussetzer", "{} Aussetzer") + f", zusammen {DG._num(lost, 's')}",
            "Dort ist die neue Spur ganz still, das Original aber nicht.", "Anhören. DubSplice füllt solche Lücken aus dem Original oder einer zweiten Fassung.", gone)

    if O is None:
        notes.append("Die Datei hat nur eine Tonspur. Ohne Originalton lassen sich Synchronität, Vollständigkeit und Lautstärkeverlauf nicht prüfen.")
        for p in ("Synchronität", "Vollständigkeit", "Lautstärke"):
            pts[p] = None
        text["Übergänge"] = "Nur Knackser geprüft"
    else:
        # --- Lautstärke im Verhältnis zum Original
        both = (dD > -50) & (dO > -50)
        diff = np.where(both, dD - dO, np.nan)
        if both.sum() > 300:
            med = float(np.nanmedian(diff))
            sm = np.array([np.nanmedian(w) if np.isfinite(w := diff[max(0, i - 100):i + 100]).sum() > 40 else med for i in range(0, m, 10)]) - med
            for sign, word in ((1, "lauter"), (-1, "leiser")):
                bad = _runs(sign * sm > 9, 15)
                if bad:
                    big = max(float(np.abs(sm[u:w]).max()) for u, w in bad)
                    add(DG.LISTEN, "Lautstärke", min(40, 8 * len(bad) + sum(w - u for u, w in bad) / 20), n_(len(bad), "Eine Stelle ist", "{} Stellen sind") +
                        f" bis zu {big:.0f} dB {word} als der übrige Film", "Verglichen mit dem Original springt dort die Lautstärke. Das kann eine andere Abmischung sein oder ein eingesetztes Stück.",
                        "Anhören. In der Kontrolle vor dem Schreiben lässt sich die Lautstärke je Stück ändern.", bad)
            if abs(med) >= 4:
                items.append(dict(level=DG.INFO, part="Lautstärke", title=f"Die neue Spur ist insgesamt {abs(med):.0f} dB {'lauter' if med > 0 else 'leiser'} als das Original",
                                  cause="Die Quellen sind verschieden laut.", advice="Fällt nur beim Umschalten zwischen den Sprachen auf.", places=[]))
                pts["Lautstärke"] -= min(10, abs(med) / 2)
        whole = 0.0
        # --- Lage
        P(0.45, "Lage der Tonspur wird gemessen")
        raw = raw_.result()
        good = _agree(raw)
        good = sorted(good + _over_minutes(D, O, min(sec, len(O) / SR), good))
        n_ok = sum(k for *_, k in good)
        P(0.74, "Weit verschobener Ton wird gesucht")
        dur_ = min(sec, len(O) / SR)
        wide = _far(D, O, dur_, good)
        seen = sum(w - u for u, w in DG._join([(u, min(w, dur_)) for u, w, *_ in [*good, *wide]], 0.1)) / max(1.0, dur_)
        if wide:
            level, *said = _far_words(wide, dur_)
            add(level, "Synchronität", *said, DG._join([(u, w) for u, w, _ in wide], 1.0))
        if n_ok < 12 and wide:
            text["Synchronität"] = f"Messbar waren {100 * seen:.0f} % des Films"
        elif n_ok < 12:
            pts["Synchronität"] = None
            text["Synchronität"] = "Nicht messbar: zu wenig gemeinsame Geräusche"
        else:
            whole, found, text["Synchronität"] = _placed(good)
            if _one_line(home, sec):
                whole, wide = 0.0, []               # der mittlere Versatz stammt von der Musik und sagt hier nichts über die Spur
                found = [_by_picture(x) for x in found if x["places"]]
            text["Synchronität"] += f". Messbar waren {100 * seen:.0f} % des Films"
            for x in found:
                add(x["level"], "Synchronität", x["cost"], x["title"], x["cause"], x["advice"], x["places"])
        if info["audio"][dub]["channels"] == info["audio"][orig]["channels"] == 2 and _swapped(path, dub, orig, sec, whole):
            add(DG.LISTEN, "Klang", 12, "Links und rechts sind vertauscht", "Was im Original von links kommt, kommt in der neuen Spur von rechts.", "Über Kopfhörer prüfen. Die Kanäle lassen sich beim Umwandeln tauschen.")
        # --- Tonhöhe und Leiern, Lautstärke-Angabe für den Verstärker
        P(0.81, "Tonhöhe wird mit dem Original verglichen")
        ph = PT.compare(D, O, whole, 60)
        if ph["sure"] and abs(ph["ratio"] - 1) >= 0.012:
            add(DG.LISTEN, "Klang", 15, f"Die neue Spur klingt {PT.words(ph['ratio'])}", "Gemessen an Musik, die in beiden Spuren zugleich läuft. Typisch ist eine PAL-Fassung, deren Tonhöhe beim Anpassen falsch behandelt wurde.",
                "Den Film mit DubSplice neu anpassen: Die Tonhöhe wird dabei geprüft.")
        if ph["wow"] is not None and ph["wow"] >= PT.WOW:
            add(DG.LISTEN, "Klang", 8, f"Die Aufnahme leiert, die Tonhöhe schwankt um etwa {ph['wow']:.1f} %".replace(".", ","), "Das kommt von ungleichmäßig laufenden Bändern.", "An langen Tönen anhören. Unter „Aufträge“ lässt es sich beim fertigen Film mit „Leiernden Ton glätten“ mindern.")
        dn = [OP.dialnorm(path, k, info["audio"][k]["codec"]) for k in (dub, orig)]
        if None not in dn and abs(dn[0] - dn[1]) >= 3:
            items.append(dict(level=DG.INFO, part="Lautstärke", title=f"Über einen Verstärker spielt die neue Spur {abs(dn[0] - dn[1])} dB {'leiser' if dn[0] > dn[1] else 'lauter'} als gemessen",
                              cause=f"In den Tonspuren stehen verschiedene Lautstärke-Angaben (Dialnorm {dn[0]} und {dn[1]} dB), nach denen sich manche Geräte richten.", advice="Beim neuen Schreiben übernimmt DubSplice die Angabe des Originals.", places=[]))
        # --- Vollständigkeit
        P(0.82, "Stimmen beider Fassungen werden verglichen")
        if pO is not None and pD is not None:
            both = both_.result()
            own = _from_dub(home, sec)
            if both and source and not own:
                P(0.83, "Lieder werden in der Quelle gesucht")
                own = _in_source(both, O, source)
            for_, same = _same_there(both, own)
            if same:
                items.append(dict(level=DG.INFO, part="Vollständigkeit", title=n_(len(same), "An einer Stelle", "An {} Stellen") + f" ist schon in der anderen Fassung der Originalton zu hören, zusammen {sum(w - u for u, w in same):.0f} s",
                                  cause="Meist sind das Lieder, zum Beispiel im Vor- und Abspann, seltener Szenen, die nie vertont wurden. Beim Anpassen ging dort nichts verloren.", advice="", places=DG._join(same, 1.0)))
            tune = SC.other_music(sD, sO, raw, (pD, pO)) if n_ok >= 12 else []
            if tune:
                items.append(dict(level=DG.INFO, part="Klang", title=n_(len(tune), "An einer Stelle", "An {} Stellen") + " läuft andere Musik als im Original",
                                  cause="Beide Spuren sind dort laut, haben aber nichts gemeinsam. Manche Synchronfassungen bekamen eine eigene Musik.", advice="", places=DG._join(tune, 1.0)))
            if for_:
                s = sum(w - u for u, w in for_)
                add(DG.LISTEN, "Vollständigkeit", min(60, 2 * len(for_) + s / 6), n_(len(for_), "An einer Stelle", "An {} Stellen") + f" läuft der Originalton mitsamt Stimmen, zusammen {s:.0f} s",
                    "Dort fehlt die Synchronfassung, zum Beispiel weil die Szene für sie nie vertont wurde.", "Mit einer anderen Aufnahme als zweiter Fassung lassen sich solche Stellen vielleicht füllen.", for_)
            still = [(u, w) for u, w in CT.missing(pO, pD, [dict(src="de", a=0.0, b=sec, d=whole)], (O, D)) if not any(u < y and w > x for x, y in list(gone) + both)]
            if still:
                add(DG.LISTEN, "Vollständigkeit", min(40, sum(6 if w - u >= 6 else 2 for u, w in still)), n_(len(DG._join(still, 1.0)), "An einer Stelle", "An {} Stellen") + " fehlen Stimmen",
                    "Im Original wird gesprochen, in der neuen Spur ist nur Hintergrund zu hören.", "Anhören. Vielleicht wurde hier nicht synchronisiert.", still)
            late = CT.dialogs(pO, pD, [dict(src="de", a=0.0, b=sec, d=whole)], (O, D))
            code = lambda k: TR.lang_from_tag(info["audio"][k]["lang"])
            if late and code(orig) and code(dub):
                P(0.88, "Versetzte Dialoge werden nach ihrer Bedeutung geprüft")
                late = _meant(late, O, D, pO, pD, whole, code(orig), code(dub), log)
            tm = DU.timing(pO, pD, whole)
            if tm:
                notes.append(DU.timing_words(tm))
            P(0.93, "Gesprochene Sprache wird geprüft")
            tongue = [x for x in DU.foreign_spans(talk_.result(), code(dub)) if not any(x[0] < w and x[1] > u for u, w in both)] if code(dub) else []
            if tongue:
                add(DG.LISTEN, "Vollständigkeit", min(30, 6 * len(tongue)), n_(len(tongue), "An einer Stelle", "An {} Stellen") + f" wird {' und '.join(sorted({TR.lang_name(c) for *_, c in tongue}))} gesprochen",
                    f"Die Spur soll {TR.lang_name(code(dub))} sein. Das kann zum Film gehören, etwa in einer fremdsprachigen Szene.", "Kurz anhören.", [(u, w) for u, w, _ in tongue])
            off, late = [x for x in late if x["sure"]], [x for x in late if not x["sure"]]
            if off:                                 # zwei Messungen sagen dasselbe: Das ist keine freiere Übersetzung mehr
                add(*_off_words(off))
            if late:
                add(DG.LISTEN, "Synchronität", min(20, sum(4 if x.get("meant") else 1 for x in late)), n_(len(late), "An einer Stelle", "An {} Stellen") + " setzt der Dialog zu anderen Zeiten ein als im Original",
                    "Was gesagt wird, passt dort ebenfalls erst mit diesem Versatz." if any(x.get("meant") for x in late) else "Das kann ein Versatz sein oder nur eine freiere Übersetzung.",
                    "Ansehen und auf die Lippen achten.", [(x["a"], x["b"]) for x in late])
        else:
            notes.append("Für die Prüfung der Stimmen fehlt die Spracherkennung (faster-whisper).")
    for s in TX:
        if texts.get(s["rel"]) is None:
            continue
        code = TR.lang_from_tag(s["lang"])
        own = pD if code and code == TR.lang_from_tag(a["lang"]) or pO is None else pO
        full = not s["forced"] and "forced" not in s["title"].lower() and len(texts[s["rel"]]) > sec / 60
        for x in SK.check(texts[s["rel"]], sec, own, code, full):
            items.append(dict(x, part="Untertitel", title=f"Untertitel {s['rel'] + 1} ({TR.lang_name(code) if code else s['title'] or 'ohne Sprache'}): {x['title']}"))
    if len(info["subs"]) > len(TX):
        notes.append("Bild-Untertitel lassen sich nicht auf ihren Inhalt prüfen.")
    items += [dict(x, part="Datei") for x in TRR.check(info)] if len(info["audio"]) > 1 else []
    more = []
    if all_:
        P(0.95, "Alle Sprachen der Datei werden verglichen")
        more = all_.result()
        notes += ["Alle Spuren verglichen mit dem Original:"] + matrix_lines(more)
    raw = dict(pts)
    for p in PARTS:
        if pts[p] is not None:
            text.setdefault(p, "; ".join(x["title"] for x in items if x["part"] == p) or "Nichts Auffälliges")
    pts, total = _score(raw, items)
    P(1.0, "Fertig")
    items.sort(key=lambda x: -x["level"])
    r = dict(path=home, dub=dub, orig=orig, name=os.path.basename(home), dub_name=_name(info, dub), orig_name=_name(info, orig) if orig is not None else "", dur=sec, total=total, lufs=q["lufs"], matrix=more,
             grade=label(items), raw=raw, channels={a["rel"]: a["channels"] for a in info["audio"]}, tracks=_names(info), parts=[dict(name=p, points=pts[p], text=text.get(p, "")) for p in PARTS], items=items, notes=notes,
             scenes=dict(step=SC.WIN, points=[None if not np.isfinite(x) else int(x) for x in SC.points(sD)],
                         level=[round(float(x), 1) for x in sD["level"]], level_orig=[round(float(x), 1) for x in sO["level"]] if sO is not None else []))
    for x in lines(r):
        log(x)
    return r


def matrix(path, orig, progress=None):
    """Alle Tonspuren einer Datei gegen das Original: [dict(rel, name, kind, off, missing, share, lufs)]. off in ms oder None, missing: fehlende
    Sätze, share: Anteil der Einsätze auf 0,3 s genau."""
    au = ff.probe(path)["audio"]
    info = dict(audio=au)
    P = progress or (lambda f: None)
    with ThreadPoolExecutor(3) as ex:
        xs = list(ex.map(lambda a: ff.read_all_mono(path, a["rel"], SR), au))
    P(0.5)
    with ThreadPoolExecutor(3) as ex:
        vs = list(ex.map(CT.voice, xs))
    O, pO = xs[orig], vs[orig]

    def one(k):
        a = au[k]
        good = _agree(_offsets(xs[k], O, min(len(xs[k]), len(O)) / SR, lambda f: None))
        n = sum(g[3] for g in good)
        off = float(np.median(np.repeat([g[2] for g in good], [g[3] for g in good]))) if n >= 12 else None
        seg = [dict(src="de", a=0.0, b=len(xs[k]) / SR, d=off or 0.0)]
        what = DU.kind(O, xs[k], pO, vs[k])
        gone = CT.missing(pO, vs[k], seg, (O, xs[k])) if what not in ("same", "commentary") else []
        t = DU.timing(pO, vs[k], off or 0.0)
        lev = lambda x: _db(np.sqrt(np.square(x[:len(x) // 800 * 800].reshape(-1, 800)).mean(1)))
        m = min(len(O), len(xs[k])) // 800
        mute = sum(b - a for a, b in _runs((lev(xs[k])[:m] < -65) & (lev(O)[:m] > -45), 10)) / 10
        level = 10 * np.log10(float(np.mean(np.square(xs[k], dtype=np.float64))) + 1e-12)
        return dict(rel=k, name=_name(info, k), channels=a["channels"], kind=what, off=None if off is None else int(round(off * 1000)), missing=len(gone), places=gone[:40], mute=round(mute, 1),
                        share=t["near"] if t else None, level=round(level - 10 * np.log10(float(np.mean(np.square(O, dtype=np.float64))) + 1e-12), 1))
    with ThreadPoolExecutor(3) as ex:
        return list(ex.map(one, [k for k in range(len(au)) if k != orig and pO is not None]))


def matrix_lines(rows):
    what = {"same": "derselbe Ton wie das Original", "commentary": "Audiokommentar", "described": "Hörfassung"}
    out = []
    for r in rows:
        x = [what[r["kind"]]] if r["kind"] in what else ["vollständig" if not r["missing"] else f"{r['missing']} Stelle{'n' if r['missing'] != 1 else ''} ohne Stimmen"]
        x.append("Lage nicht messbar" if r["off"] is None else "liegt richtig" if abs(r["off"]) <= 45 else f"{abs(r['off'])} ms zu {'spät' if r['off'] > 0 else 'früh'}")
        if r["mute"] >= 1:
            x.append(f"{r['mute']:.0f} s stumm")
        if abs(r["level"]) >= 3:
            x.append(f"{abs(r['level']):.0f} dB {'lauter' if r['level'] > 0 else 'leiser'}")
        out.append(f"{r['name']} (Spur {r['rel'] + 1}): " + ", ".join(x))
    return out


def many(folder, say=lambda n, k, name: None):
    """Alle Filme eines Ordners prüfen. Ergebnis als Zeilen: Noten, Ausreißer gegenüber den übrigen und Veränderungen seit der letzten Prüfung.
    Die Noten liegen als dubsplice-noten.json im Ordner, nur mit Dateinamen."""
    import json
    files = sorted(os.path.join(d, f) for d, _, fs in os.walk(folder) for f in fs if f.lower().endswith((".mkv", ".mp4", ".m4v")) and not f.startswith(".") and "_tmp" not in d)
    memo = PF.memo(folder, "dubsplice-noten.json")
    try:
        with open(memo, encoding="utf-8") as f:
            old = json.load(f)
    except (OSError, ValueError):
        old = {}
    out, got = [], {}
    for n, p in enumerate(files, 1):
        name = os.path.relpath(p, folder)
        say(n, len(files), name)
        try:
            r = check(p)
        except (DoctorError, RuntimeError, ValueError, OSError) as e:
            out.append(f"  –   {name}: nicht prüfbar ({str(e).splitlines()[0][:120]})")
            continue
        got[name] = dict(total=r["total"], parts={x["name"]: x["points"] for x in r["parts"]}, lufs=r["lufs"], items=[x["title"] for x in r["items"] if x["level"]])
        was = (old.get(name) or {}).get("total")
        out.append(f"  {r['total']:3d}  {name}" + (f"  (zuletzt {was})" if was is not None and was != r["total"] else "") + (f": {got[name]['items'][0]}" if got[name]["items"] else ""))
    out += outliers(got) + worse(old, got)
    try:
        with open(memo, "w", encoding="utf-8") as f:
            json.dump({**old, **got}, f, ensure_ascii=False, indent=1)
    except OSError as e:
        out.append(f"Die Noten ließen sich nicht merken: {e.strerror}")
    return out


def outliers(got):
    """Filme oder Folgen, die aus der Reihe fallen: lauter, leiser oder schlechter als die übrigen."""
    out = []
    if len(got) < 4:
        return out
    loud = {n: g["lufs"] for n, g in got.items() if g["lufs"] is not None}
    if len(loud) >= 4:
        mid = float(np.median(list(loud.values())))
        out += [f"Auffällig: {n} ist {abs(v - mid):.0f} dB {'lauter' if v > mid else 'leiser'} als die übrigen" for n, v in loud.items() if abs(v - mid) >= 5]
    for p in PARTS:
        v = {n: g["parts"].get(p) for n, g in got.items() if g["parts"].get(p) is not None}
        if len(v) >= 4:
            mid = float(np.median(list(v.values())))
            out += [f"Auffällig: {n} hat bei „{p}“ nur {x} Punkte, üblich sind hier {mid:.0f}" for n, x in v.items() if x <= mid - 25]
    return out


def worse(old, got, least=4):
    """Was ist seit der letzten Prüfung schlechter geworden? So zeigt sich, ob eine neue Programmfassung Filme verschlechtert."""
    out = []
    for n, g in got.items():
        o = old.get(n)
        if not o:
            continue
        d = [f"{p} {o['parts'][p]} → {x}" for p, x in g["parts"].items() if x is not None and (o["parts"].get(p) or 0) - x >= least]
        if d or o["total"] - g["total"] >= least:
            out.append(f"Schlechter als beim letzten Mal: {n} ({o['total']} → {g['total']}" + (f"; {', '.join(d)}" if d else "") + ")")
    return out


def _name(info, rel):
    a = info["audio"][rel]
    code = TR.lang_from_tag(a["lang"])
    return TR.lang_name(code) if code else a["title"] or f"Tonspur {rel + 1}"


def _names(info):
    """Alle Tonspuren mit eindeutigem Namen. Gibt es eine Sprache mehrmals, steht dabei, welche es ist: [(Nummer, Name)]"""
    plain = [_name(info, a["rel"]) for a in info["audio"]]
    out = []
    for a, n in zip(info["audio"], plain):
        if plain.count(n) > 1:
            title = (a["title"] or "").strip()
            others = [(b["title"] or "").strip() for b, m in zip(info["audio"], plain) if m == n]
            n = f"{n}, {title}" if title and title != n and others.count(title) == 1 else f"{n}, Tonspur {a['rel'] + 1}"
        out.append((a["rel"], n))
    return out


def lines(r):
    """Ergebnis als Text."""
    own = r.get("own")                                                      # der eigene Dub: zeigen, was auffällt, ohne ihn zu benoten
    out = [f"{r['name']}: {'' if own else str(r['total']) + ' von 100, '}{r['grade']}  (geprüft: {r['dub_name']}" + (f", Original: {r['orig_name']})" if r["orig_name"] else ")")]
    out += [f"  {p['name']:<16}{'' if own else '  –' if p['points'] is None else format(p['points'], '3d')}   {p['text']}" for p in r["parts"]]
    two = {} if own else two_sides({p["name"]: p["points"] for p in r["parts"]})
    if two.get("fit") is not None and two["source"] is not None:
        out.append(f"  Anpassung {two['fit']}, Quelle {two['source']}")
    for x in r["items"]:
        out.append(f"  [{DG.NAMES[x['level']]}] {x['title']}" + (f" (bei {DG.where(x['places'])})" if x["places"] else ""))
        if x["cause"]:
            out.append("      Ursache: " + x["cause"])
        if x["advice"]:
            out.append("      Was tun: " + x["advice"])
    return out + ["  " + n for n in r["notes"]]


EVEN = -23.0            # dB: So laut klingt jede Spur im Mittel, wenn sie zum Vergleich gleich laut sein sollen


def _level(src, rel):
    """Mittlere Lautstärke des Stücks in dB, None bei Stille"""
    p = subprocess.run([ff.FFMPEG, "-v", "info", "-nostdin", *src, "-map", f"0:a:{int(rel)}", "-af", "volumedetect", "-f", "null", "-"], capture_output=True, text=True, errors="replace", check=False, timeout=60, **ff._POPEN_KW)
    m = re.search(r"mean_volume: (-?[\d.]+) dB", p.stderr)
    return float(m[1]) if m and float(m[1]) > -60 else None


def clip(path, rel, t, length=10.0, shift=0.0, ch=None, even=False):
    """Kurzes Video (MP4) um die Stelle t mit einer der Tonspuren. shift: Ton zur Probe um so viele Sekunden später, ch: nur diesen Kanal, even: auf eine
    gemeinsame Lautstärke bringen, denn sonst wirkt beim Vergleichen immer die lautere Spur besser."""
    info = ff.probe(path)
    a = max(0.0, t - 3.0)
    n = info["audio"][int(rel)]["channels"]
    if ch is not None and not 0 <= ch < n:
        raise DoctorError("Diesen Kanal gibt es nicht.")
    flt = ([f"pan=mono|c0=c{ch}"] if ch is not None else []) + ([f"adelay={round(shift * 1000)}:all=1"] if shift > 0 else [f"atrim=start={-shift:.3f},asetpts=PTS-STARTPTS"] if shift < 0 else [])
    cmd = [ff.FFMPEG, "-v", "error", "-nostdin", "-y", "-ss", f"{a:.3f}", "-t", f"{length:.2f}", "-i", path]
    cmd += ["-map", "0:V:0", "-vf", "yadif=deint=interlaced,scale=640:-2,format=yuv420p", "-c:v", "libx264", "-preset", "veryfast", "-crf", "23"] if info["video"] else []
    src = "0"
    if str(path).lower().endswith((".avi", ".divx")):
        k = cmd.index(path) + 1
        cmd[k:k], src = ff.sound_at(path, a, length), "1"
    if even and (now := _level(ff.sound_at(path, a, length), rel)) is not None:
        flt.append(f"volume={min(15.0, EVEN - now):.1f}dB,alimiter=limit=0.95")
    p = subprocess.run(cmd + ["-map", f"{src}:a:{int(rel)}", *(["-af", ",".join(flt)] if flt else []), "-ac", "2", "-ar", "48000", "-c:a", "aac", "-b:a", "160k", "-movflags", "frag_keyframe+empty_moov", "-f", "mp4", "pipe:1"],
                       capture_output=True, check=False, timeout=90, **ff._POPEN_KW)
    if not p.stdout:
        raise DoctorError("Diese Stelle lässt sich nicht abspielen.")
    return p.stdout


def _swapped(path, dub, orig, dur, shift):
    """Sind links und rechts gegenüber dem Original vertauscht? Verglichen wird, was nur auf einer Seite liegt. True, False oder None.
    Eine umgepolte Spur sieht dort genauso aus. Deshalb zählt nur, ob die Seiten anders herum liegen als die Mitte."""
    got = []
    for t in np.linspace(0.08, 0.9, 24) * dur:
        a, b = QL._piece(path, orig, 2, t), QL._piece(path, dub, 2, max(0.0, t + shift))
        if a is None or b is None:
            continue
        n = min(len(a), len(b))
        cs = []
        for sg in (-1, 1):                  # Seiten (links minus rechts), dann Mitte
            x, y = (a[:n, 0] + sg * a[:n, 1])[::6], (b[:n, 0] + sg * b[:n, 1])[::6]
            N = 1 << int(np.ceil(np.log2(2 * len(x))))
            c = np.fft.irfft(np.fft.rfft(y, N) * np.conj(np.fft.rfft(x, N)), N)
            cs.append(np.concatenate([c[-800:], c[:801]]) / (np.linalg.norm(x) * np.linalg.norm(y) + 1e-9) if min(x.std(), y.std()) >= 1e-4 else None)
        if cs[0] is None or cs[1] is None:
            continue
        k = int(np.abs(cs[0]).argmax())
        if abs(cs[0][k]) > 0.25 and abs(cs[1][k]) > 0.1:
            got.append(np.sign(cs[0][k] * cs[1][k]))
    return None if len(got) < 6 else float(np.mean(got)) < -0.6


def _strip(r):
    """Verlauf der Klangnote über den Film als kleine Grafik (SVG)."""
    p = (r.get("scenes") or {}).get("points") or []
    if not p:
        return ""
    w = 1000 / len(p)
    bars = "".join(f"<rect class='{'low' if v < 60 else ''}' x='{i * w:.2f}' y='{60 - 0.6 * v:.1f}' width='{w * (0.8 if len(p) <= 150 else 1.05):.2f}' height='{0.6 * v:.1f}'><title>{fmt_time(i * r['scenes']['step'], ms=False)}: {v}</title></rect>" for i, v in enumerate(p) if v is not None)
    return f"<section><h2>Klang im Verlauf</h2><p class='soft'>Jeder Strich steht für {r['scenes']['step']:.0f} Sekunden, je höher, desto besser. Gelb: schwach.</p><svg class='run' viewBox='0 0 1000 60' preserveAspectRatio='none' role='img' aria-label='Klangnote über den Film'>{bars}</svg></section>"


def finds(items, most=40):
    """Befunde als Liste, das Wichtige nummeriert, der Rest zugeklappt"""
    e = html.escape
    todo, info = [x for x in items if x["level"] != DG.INFO], [x for x in items if x["level"] == DG.INFO]
    one = lambda n, x: (f"<li class='{'act' if x['level'] == DG.ACT else ''}'><span class='nr'>{n}</span><div><h3>{e(x['title'])}</h3>" + (f"<p class='soft'>{e(x['cause'])}</p>" if x["cause"] else "") + (f"<p><b>Was tun:</b> <span>{e(x['advice'])}</span></p>" if x["advice"] else "")
                        + (f"<div class='at'>{''.join(f'<span>{fmt_time(a, ms=False)}</span>' for a, b in x['places'][:most])}{f'<small>und {len(x["places"]) - most} weitere</small>' if len(x['places']) > most else ''}</div>" if x["places"] else "") + "</div></li>")
    known = "".join(f"<li><b>{e(x['title'])}</b>" + (f" <span>{e(x['cause'])}</span>" if x["cause"] else "") + (f" <span>({e(DG.where(x['places'], 6))})</span>" if x["places"] else "") + "</li>" for x in info)
    return ("<ol class='finds'>" + "".join(one(n, x) for n, x in enumerate(todo, 1)) + "</ol>" if todo else "<p>Nichts gefunden.</p>") + (f"<details><summary>Gut zu wissen ({len(info)})</summary><ul>{known}</ul></details>" if info else "")


def write_report(r, out=None):
    """Bericht (HTML) neben den Film legen. Rückgabe: Pfad."""
    from . import titles as TT
    e = html.escape
    title, year = TT.label(r["name"])
    lead = f"<span>Geprüft: {e(r['dub_name'])}" + (f", verglichen mit {e(r['orig_name'])}" if r["orig_name"] else "") + f".</span> <span class='soft'>{fmt_time(r['dur'], ms=False)}</span>"
    notes = "".join(f"<p class='soft'>{e(n)}</p>" for n in r["notes"])
    out = out or PF.place(os.path.splitext(r["path"])[0], "_Doctor.html")
    with open(out, "w", encoding="utf-8") as f:
        f.write(PS.page("Dub Doctor: " + title, PS.head(title, lead + f" <span class='soft'>{e(r['grade'][0].upper() + r['grade'][1:])}</span>", year, r["total"] if shown() and not r.get("own") else None, "von 100") + f"<section style='margin-top:1.5rem'><h2>Befunde</h2>{finds(r['items'])}</section><section><h2>Messwerte</h2>{PS.bars(r['parts'], not r.get('own'))}<div class='said'>{notes}</div></section>{_strip(r)}",
                        css=".run{display:block;width:100%;height:5rem}.run rect{fill:var(--track)}.run .low{fill:var(--sig)}.said{margin-top:1rem}"))
    return out
