"""Lange Fassung zusammensetzen: Szenen, die es nur in der anzupassenden Fassung gibt, samt Bild und Ton in den fertigen Film einsetzen.

Grundlage ist die Projektdatei eines fertigen Films. Der Ton der eingesetzten Szenen kommt aus der anzupassenden Fassung, auch auf der Originalspur, denn
im Original gibt es sie nicht. Das Bild wird an Größe, Ausschnitt, Bildrate und Farben der Referenz angeglichen und der ganze Film neu kodiert."""
import gc
import json
import os
import re
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction
from types import SimpleNamespace

import numpy as np

from . import cutout as CO, depth as DE, ff, projectfile as PF, small as SMA, smartcut as SC, translate as TR, video as VID
from .jobs import de_pre

LEAST = 1.0             # s: Kürzeres einzusetzen lohnt nicht
JOIN = 0.6              # s: so nah müssen Stück und Lücke aneinanderstoßen


LONGEST = 60.0          # s: so viel einer Szene wird mit dem ganzen Film verglichen
LEAD, SHARE = 0.15, 0.6    # so weit muss die beste Stelle vor der nächstbesten liegen, und so viel der Szene muss dort im Bild passen


def load(project):
    """Projektdatei, fertiger Film daneben und die anzupassende Fassung: dict"""
    with open(project, encoding="utf-8") as f:
        data = json.load(f)
    CO.refuse(data)
    j, film, adj = data["job"], PF.stem(project) + ".mkv", data["job"]["de_path"]
    for x, what in ((film, "Der fertige Film"), (adj, "Die anzupassende Fassung")):
        if not os.path.isfile(x):
            raise ValueError(f"{what} {os.path.basename(x)} liegt nicht mehr dort.")
    ie, ig = ff.probe(film), ff.probe(adj)
    if not ie["video"] or not ig["video"]:
        raise ValueError("Beide Fassungen brauchen ein Bild.")
    if SMA.is_small(ig):
        raise ValueError("Die Synchronfassung hat nur ein kleines Vergleichsbild. Lies die DVD oder Blu-ray dafür ganz aus.")
    if not ie["audio"] or data.get("patched"):
        raise ValueError("Mit dieser Aufnahme geht das nicht: Ihr fehlt laufend Ton.")
    return dict(project=project, data=data, job=j, ref=film, adj=adj, ie=ie, ig=ig, r=data["ratio"][0] / data["ratio"][1], oe=ie["audio"][0]["start_time"] - ie["start_time"],
                og=ig["audio"][j["de_track"]]["start_time"] - ig["start_time"])


def scenes(p, say=lambda f, t="": None, least=LEAST):
    """Welche Szenen gibt es nur in der anzupassenden Fassung, und wo genau setzen sie ein?
    Rückgabe: [dict(at, u, v, shift, sure)], at = Zeit der Referenz, u..v = Zeit der anzupassenden Tonspur (im Tempo der Referenz), shift = Bild gegen Ton."""
    fe = VID.fingerprints(p["ref"], p["ie"], lambda f: say(0.5 * f, "Bild der Referenz wird gelesen"))
    fg = VID.fingerprints(p["adj"], p["ig"], lambda f: say(0.5 + 0.4 * f, "Bild der anderen Fassung wird gelesen"))
    vE, vG = VID.VideoTrack(fe, p["oe"], 1), VID.VideoTrack(fg, p["og"], p["r"])
    segs = [dict(s) for s in p["data"]["segs"]]
    de = [s for s in segs if s["src"] == "de" and not s.get("room") and s["b"] - s["a"] > 0.2]
    if not de:
        return [], vE, vG
    # Fester Abstand Bild − Ton der anzupassenden Datei, aus den langen Stücken
    off = []
    for s in sorted(de, key=lambda s: s["a"] - s["b"])[:40]:
        d, c = VID._fit(vE, vG, s["a"] + 0.5, min(s["b"] - 0.5, s["a"] + 60), s["d"], span=0.24)
        if c > 0.3:
            off.append(d - s["d"])
    shift = float(np.median(off)) if len(off) >= 3 else 0.0
    vM = VID.VideoTrack(dict(fg, frames=fg["frames"][:, :, ::-1]), p["og"], p["r"])
    vM.shift(-shift)
    p["mirror"] = vM
    vG.shift(-shift)                                        # ab hier gilt der Versatz des Tons auch für das Bild

    def local(*ks):
        """Alte Bänder verschieben Bild gegen Ton stellenweise: der Abstand in den Stücken direkt neben der Szene"""
        got = []
        for k, end in ks:
            s = de[k]
            a, b = (max(s["a"] + 0.2, s["b"] - 25), s["b"] - 0.2) if end else (s["a"] + 0.2, min(s["b"] - 0.2, s["a"] + 25))
            if b - a >= 2.5:
                d, c = VID._fit(vE, vG, a, b, s["d"], span=0.36)
                if c > 0.4:
                    got.append(d - s["d"])
        return shift + (float(np.mean(got)) if got else 0.0)

    def edge(k):
        """Bildgenauer Schnitt der Referenz zwischen den Stücken k und k + 1 (nach dem Ton)"""
        L, R = de[k], de[k + 1]
        t = L["b"] if R["a"] - L["b"] < JOIN else None
        if t is None:
            return None
        got = VID.locate_cut(vE, vG, t, L["d"], R["d"], 0.0, win=min(3.0, 0.45 * max(1.2, min(L["b"] - L["a"], R["b"] - R["a"]) * 2)))
        return (got[0], got[1], got[2]) if got and got[1] >= 0.15 else (t, 0.0, False)
    order = sorted(range(len(de)), key=lambda k: de[k]["a"] + de[k]["d"])
    out, last = [], None
    end = float("-inf")
    for k in order:
        s = de[k]
        a, b = s["a"] + s["d"], s["b"] + s["d"]
        if last is not None and a - end >= least:
            P = de[last]
            after = edge(last) if last + 1 < len(de) else None             # wo die Szene davor in der Referenz aufhört
            before = edge(k - 1) if k > 0 else None                         # wo die danach anfängt
            tp, tn = after[0] if after else P["b"], before[0] if before else s["a"]
            u, v = tp + P["d"], tn + s["d"]
            if v - u >= least:
                out.append(dict(at=float(tp), u=float(u), v=float(v), shift=local((last, True), (k, False)), sure=bool(after and before and after[1] >= 0.15 and before[1] >= 0.15), back=float(tn), joined=k == last + 1 and after is not None))
        if b > end:
            end, last = b, k
    # Was vor dem ersten und nach dem letzten gemeinsamen Stück liegt, ist oft nur ein anderer Vorspann, Logo oder Werbung. Es kommt nur auf Wunsch hinein
    first = de[order[0]]
    if first["a"] + first["d"] >= max(least, 0.5):
        out.append(dict(at=float(first["a"]), u=0.0, v=float(first["a"] + first["d"]), shift=local((order[0], False)), sure=False, back=float(first["a"]), joined=False, edge="head"))
    G = float(p["data"]["G_dur"])
    if G - end >= max(least, 0.5):
        out.append(dict(at=float(de[last]["b"]), u=float(end), v=G, shift=local((last, True)), sure=False, back=float(de[last]["b"]), joined=False, edge="tail"))
    return credits(sorted(out, key=lambda x: (x["at"], x["u"])), fe, fg, vE, vG, float(p["data"]["E_dur"])), vE, vG


CREDITS, DARK, NIGHT = 420.0, 0.8, (45, 30)     # s vor dem Ende, Anteil dunkler Bilder in beiden Fassungen, und so dunkel ist eines (Mittel, Median)


def _night(fp, track, a, b):
    """Wie viel von a bis b ist schwarz mit etwas Schrift?"""
    i = track.idx(np.arange(a, b, 0.5))
    x = fp["frames"][i[i >= 0]]
    if len(x) < 4:
        return 0.0
    x = x.reshape(len(x), -1)
    return float(np.mean((x.mean(1) < NIGHT[0]) & (np.median(x, axis=1) < NIGHT[1])))


def credits(xs, fE, fG, vE, vG, E_dur):
    """Läuft der Abspann in einer Fassung langsamer, bleibt ein Stück davon übrig und sieht aus wie eine zusätzliche Szene. Erkannt an schwarzem Bild in beiden
    Fassungen kurz vor dem Ende. An 22 Filmen verglichen: beide solchen Stellen, keine echte Szene. Schreibt x["credits"]"""
    for x in xs:
        x["credits"] = not x.get("edge") and E_dur - x["at"] <= min(CREDITS, 0.1 * E_dur) and _night(fG, vG, x["u"] + 0.3, x["v"] - 0.3) >= DARK and _night(fE, vE, max(0.0, x["at"] - 5), min(E_dur, x["at"] + 60)) >= DARK
    return xs


WHOLE = 20.0            # s: ab dieser Länge fehlt dem Film etwas Nennenswertes


def absent(segs, spans, fE, fG, vE, vG, E_dur, G_dur):
    """Welche ganzen Szenen der anderen Fassung fehlen dem Film? spans: ihre nicht verwendeten Teile. Ohne Vorspann und Abspann und ohne das, was der Film an anderer Stelle
    schon zeigt. -> [[Zeit im Film, Länge]]"""
    de = [s for s in segs if s["src"] == "de" and not s.get("alt")]
    if not de or vE is None or vG is None:
        return []
    lo, hi, xs = min(s["a"] + s["d"] for s in de), max(s["b"] + s["d"] for s in de), []
    for u, v in spans:
        before = [s for s in de if s["b"] + s["d"] <= u + 0.6]
        if v - u >= WHOLE and u > lo and v < hi and before:
            xs.append(dict(at=float(max(before, key=lambda s: s["b"] + s["d"])["b"]), u=float(u), v=float(v)))
    credits(known(xs, vE, vG, E_dur), fE, fG, vE, vG, E_dur)
    return sorted([round(x["at"], 2), round(x["v"] - x["u"], 1)] for x in xs if x["known"] is None and not x["credits"])


def _grid(track, a, b):
    """Bild und Bewegung von a bis b in gleichen Schritten, dazu die Bewegungsenergie"""
    t = np.arange(a, b, 1.0 / VID.VFPS)
    i = track.idx(t)
    x, m = track.vec[np.maximum(i, 0)] * (i >= 0)[:, None], VID._motion(track, t)
    return x.astype(np.float32), m, (m ** 2).sum(1)


def known(xs, vE, vG, E_dur, say=lambda f: None, vM=None):
    """Szenen, die es in der Referenz an anderer Stelle schon gibt: Läuft dort der Originalton, ist die Szene der anderen Fassung unbenutzt, neu ist sie deshalb nicht.
    Verglichen wird die ganze Szene mit jeder Stelle des Films, Bild und Bewegung zusammen. vM: die andere Fassung spiegelverkehrt. Schreibt x["known"] = Zeit in der Referenz oder None"""
    if not xs:
        return xs
    XE, ME, nE = _grid(vE, 0.0, E_dur)
    n = 1 << int(np.ceil(np.log2(len(XE) + int(LONGEST * VID.VFPS) + 1)))
    FX, FM = (np.fft.rfft(x, n, axis=0).astype(np.complex64) for x in (XE, ME))
    energy = np.concatenate([[0.0], np.cumsum(nE, dtype=np.float64)])
    for k, x in enumerate(xs):
        if ff.CANCEL.is_set():
            raise ff.Cancelled()
        x["known"], x["maybe"], x["turned"], long = None, None, False, x["v"] - x["u"]
        cut = min(0.3, long * 0.1)                  # die Ränder sitzen nicht immer bildgenau
        for turned, track in ((False, vG), (True, vM)):               # manche Fassungen zeigen einzelne Szenen spiegelverkehrt
            if track is None or x["known"] is not None:
                continue
            XG, MG, nG = _grid(track, x["u"] + cut, min(x["v"] - cut, x["u"] + cut + LONGEST))
            T, m = len(XG), len(XE) - len(XG) + 1
            if T < 15 or m < 50:
                continue
            look = np.fft.irfft((FX * np.conj(np.fft.rfft(XG, n, axis=0))).sum(1), n)[:m] / T
            move = np.fft.irfft((FM * np.conj(np.fft.rfft(MG, n, axis=0))).sum(1), n)[:m] / T
            move /= 0.5 * (nG.mean() + (energy[T:T + m] - energy[:m]) / T) + 2e-3
            score = look + move
            q = int(score.argmax())
            mid = float(np.median(score))
            z = (float(score[q]) - mid) / (float(np.median(np.abs(score - mid))) * 1.48 + 1e-6)
            rest = score.copy()
            rest[max(0, q - 15):q + 16] = -9
            lead = float(score[q] - rest.max())
            # Wie viel der Szene passt dort? Ist nur ein Teil schon da, bleibt sie drin
            same = (XG * XE[q:q + T]).sum(1)
            parts = [float(np.median(same[a:a + VID.VFPS])) for a in range(0, max(1, T - 12), VID.VFPS)]
            share = float(np.mean([v >= 0.6 for v in parts]))
            proof = dict(z=round(z, 1), look=round(float(look[q]), 2), move=round(float(move[q]), 2), lead=round(lead, 2), share=round(share, 2), at=round(q / VID.VFPS - cut, 1))
            if not turned:
                x["proof"] = proof
            there = max(0.0, q / VID.VFPS - cut)
            if lead >= LEAD and (share >= SHARE and look[q] >= 0.75 if turned else share >= SHARE or z > 7 and look[q] >= 0.5):          # gespiegelt nur, wenn es eindeutig ist
                x["known"], x["turned"], x["proof"] = there, turned, proof
            elif not turned and share >= 0.8 and look[q] >= 0.85:          # sieht genauso aus, das tut aber auch eine zweite Einstellung im selben Raum: Das entscheidet der Nutzer
                x["maybe"] = there
        ff.dbg(f"[Langfassung] Szene bei {x['at']:.1f} s, {long:.1f} s: {x.get('proof')}{' gespiegelt' if x['turned'] else ''}" + (" -> gibt es schon" if x["known"] is not None else " -> neu"))
        say((k + 1) / len(xs))
    return xs


# ---------------------------------------------------------------------------- Bild angleichen
SMALL = (96, 72)


def _frame(path, t, w, h, deint=True, pre=""):
    """Ein Bild als YUV 4:4:4, float32[3, h, w], oder None"""
    p = subprocess.run([ff.FFMPEG, "-v", "error", "-nostdin", "-ss", f"{max(0.0, t):.3f}", "-i", path, "-map", "0:V:0", "-frames:v", "1", "-vf", ("yadif=deint=interlaced," if deint else "") + pre +
                        f"scale={w}:{h}:flags=area,format=yuv444p", "-f", "rawvideo", "pipe:1"], capture_output=True, check=False, **ff._POPEN_KW)
    x = np.frombuffer(p.stdout, np.uint8)
    return x.reshape(3, h, w).astype(np.float32) if len(x) == 3 * w * h else None


def pairs(p, xs, near=6):
    """Bildpaare (Referenz, andere Fassung) rund um jede Einsatzstelle, dort wo beide dasselbe zeigen: [(Nummer der Stelle, a, b)]"""
    de = [s for s in p["data"]["segs"] if s["src"] == "de" and s["b"] - s["a"] > 1.5]
    want, lift = [], looks(p)["lift"]
    for n, x in enumerate(xs):
        ts = [(abs(t - x["at"]), t, s["d"] + x["shift"]) for s in de if s["a"] < x["at"] + 40 and s["b"] > x["at"] - 40 for t in np.arange(s["a"] + 0.6, s["b"] - 0.6, 1.7)]
        want += [(n, t, d) for _, t, d in sorted(ts)[:near]]

    def get(w):
        n, t, d = w
        a, b = _frame(p["ref"], t + p["oe"], *SMALL), _frame(p["adj"], (t + d) / p["r"] + p["og"], *SMALL, pre=lift)
        return None if a is None or b is None else (n, a, b)
    with ThreadPoolExecutor(8) as ex:
        return [x for x in ex.map(get, want) if x]


def _warp(b, box):
    """Bild(er) [..., h, w] auf den Ausschnitt box = (x0, y0, Breite, Höhe; 0..1) bringen, außerhalb NaN"""
    h, w = b.shape[-2:]
    x = (box[0] + (np.arange(w) + 0.5) / w * box[2]) * w - 0.5
    y = (box[1] + (np.arange(h) + 0.5) / h * box[3]) * h - 0.5
    i, j = np.clip(np.floor(x).astype(int), 0, w - 2), np.clip(np.floor(y).astype(int), 0, h - 2)
    fx, fy = np.clip(x - i, 0, 1), np.clip(y - j, 0, 1)[:, None]
    g = lambda jj, ii: b[..., jj[:, None], ii[None, :]]
    out = (g(j, i) * (1 - fx) + g(j, i + 1) * fx) * (1 - fy) + (g(j + 1, i) * (1 - fx) + g(j + 1, i + 1) * fx) * fy
    out[..., :, (x < -0.5) | (x > w - 0.5)] = np.nan
    out[..., (y < -0.5) | (y > h - 0.5), :] = np.nan
    return out


def _like(A, B, box):
    """Ähnlichkeit der Helligkeit im Mittel über alle Paare (Korrelation je Bild)"""
    W = _warp(B, box)
    ok = np.isfinite(W[0])
    if ok.mean() < 0.55:
        return -1.0
    a, w = A[:, ok], W[:, ok]
    a, w = a - a.mean(1, keepdims=True), w - w.mean(1, keepdims=True)
    return float(np.median((a * w).sum(1) / np.sqrt((a ** 2).sum(1) * (w ** 2).sum(1) + 1e-6)))


def framing(got):
    """Welcher Ausschnitt der anderen Fassung zeigt dasselbe wie das Referenzbild? ((x0, y0, Breite, Höhe) als Anteil 0..1, Ähnlichkeit)"""
    pick = [x for x in got if x[1][0].std() > 12][::max(1, len(got) // 60)]
    A, B = np.stack([x[1][0] for x in pick]), np.stack([x[2][0] for x in pick])
    best = (max((_like(A, B, (0.5 - w / 2 + x, 0.5 - h / 2 + y, w, h)), (0.5 - w / 2 + x, 0.5 - h / 2 + y, w, h)) for w in np.arange(0.8, 1.21, 0.1) for h in np.arange(0.7, 1.31, 0.1)
                 for x in (-0.05, 0, 0.05) for y in (-0.06, 0, 0.06)))
    step = 0.04
    while step > 0.0012:
        moved = False
        for k in range(4):
            for q in (-step, step):
                box = list(best[1])
                box[k] += q
                if k >= 2:
                    box[k - 2] -= q / 2                 # um die Mitte wachsen
                v = _like(A, B, tuple(box))
                if v > best[0] + 1e-5:
                    best, moved = (v, tuple(box)), True
        if not moved:
            step /= 2
    return best[1], best[0]


def colours(got, box, n):
    """Je Einsatzstelle 3 x 4 Zahlen: Y, U und V der Referenz als Mischung von Y, U, V der anderen Fassung und einer Zugabe. Gelernt an den Bildern
    ringsum, mit Rückhalt am ganzen Film: Bandfarben schwanken von Szene zu Szene, und der Farbton ist oft verdreht."""
    sums = {}
    for k, a, b in got:
        w = _warp(b, box)
        ok = np.isfinite(w[0])
        x, y = w[:, ok], a[:, ok]
        if np.corrcoef(x[0], y[0])[0, 1] < 0.8:                     # zeigt doch nicht dasselbe
            continue
        x = np.stack([x[0], x[1] - 128, x[2] - 128, np.full(x.shape[1], 50.0)])
        y = np.stack([y[0], y[1] - 128, y[2] - 128])
        q = sums.setdefault(k, [np.zeros((4, 4)), np.zeros((4, 3)), 0])
        q[0] += x @ x.T / x.shape[1]
        q[1] += x @ y.T / x.shape[1]
        q[2] += 1

    def fit(XX, XY, m, to):
        """Ausgleichsrechnung, die ohne deutlichen Grund bei to bleibt"""
        out, keep = np.zeros((3, 4)), np.diag([60.0, 25.0, 25.0, 60.0])
        for c, use in enumerate(([0, 3], [1, 2, 3], [1, 2, 3])):    # Helligkeit und Farbe nicht vermischen
            i = np.ix_(use, use)
            out[c, use] = np.linalg.solve(XX[i] / m + keep[i], XY[use, c] / m + keep[i] @ to[c, use])
        return out
    same = np.hstack([np.eye(3), np.zeros((3, 1))])
    if not sums:
        return [same] * n
    whole = fit(sum(q[0] for q in sums.values()), sum(q[1] for q in sums.values()), sum(q[2] for q in sums.values()), same)
    return [fit(*sums[k], whole) if k in sums and sums[k][2] >= 2 else whole for k in range(n)]


def _paint(b, w, h, C, deep=False):
    """Bild (yuv420p, Bytes) umfärben. deep: 10 Bit, je Wert zwei Bytes"""
    if deep:
        x, q = np.frombuffer(b, np.uint16), w * h // 4
        y, u, v = x[:w * h], x[w * h:w * h + q].astype(np.float32) - 512, x[w * h + q:].astype(np.float32) - 512
        lut = np.clip(np.arange(1024) * C[0, 0] + 200 * C[0, 3], 64, 940).round().astype(np.uint16)
        f = lambda c: np.clip(u * C[c, 1] + v * C[c, 2] + 200 * C[c, 3] + 512, 64, 960).round().astype(np.uint16).tobytes()
        return lut[np.minimum(y, 1023)].tobytes() + f(1) + f(2)
    x = np.frombuffer(b, np.uint8)
    q = w * h // 4
    y, u, v = x[:w * h], x[w * h:w * h + q].astype(np.float32) - 128, x[w * h + q:].astype(np.float32) - 128
    lut = np.clip(np.arange(256) * C[0, 0] + 50 * C[0, 3], 16, 235).round().astype(np.uint8)
    f = lambda c: np.clip(u * C[c, 1] + v * C[c, 2] + 50 * C[c, 3] + 128, 16, 240).round().astype(np.uint8).tobytes()
    return lut[y].tobytes() + f(1) + f(2)


# ---------------------------------------------------------------------------- Zusammensetzen
SR = 48000
SOFT = 0.012            # s: so weich gehen die Tonstücke ineinander über
CRF = 17


def _rate(v):
    try:
        a, b = (int(x) for x in str(v.get("fps") or "0/1").split("/"))
        return Fraction(a, b)
    except (ValueError, ZeroDivisionError):
        return Fraction(0)


def _nature(path, dur, v):
    """Wie das Bild wirklich gespeichert ist: (Bilder je Sekunde, verkämmt). Die Angabe in der Datei stimmt bei DVDs oft nicht"""
    at = max(0.0, min(dur * 0.4, dur - 25))
    r = ff.run([ff.FFPROBE, "-v", "error", "-select_streams", "V:0", "-read_intervals", f"{at:.1f}%+20", "-show_entries", "packet=pts_time", "-of", "csv=p=0", path], check=False)
    t = sorted(float(x) for x in re.findall(r"^\d+\.\d+", r.stdout, re.M))
    rate = (len(t) - 1) / (t[-1] - t[0]) if len(t) > 50 and t[-1] > t[0] else float(_rate(v))
    p = ff.run([ff.FFMPEG, "-v", "info", "-nostdin", "-ss", f"{at:.1f}", "-t", "20", "-i", path, "-map", "0:V:0", "-vf", "idet", "-f", "null", "-"], check=False)
    n = [int(x) for x in re.findall(r"Multi frame detection: TFF:\s*(\d+) BFF:\s*(\d+) Progressive:\s*(\d+)", p.stderr)[-1]] if "Multi frame" in p.stderr else [0, 0, 1]
    return rate, n[0] + n[1] > 0.05 * max(1, sum(n))


LOOKS = {}              # Dateien -> Lesart: Bei der Feineinstellung wird sie für jeden Klick gebraucht


def looks(p):
    """Wie das Bild beider Fassungen zu lesen ist: dict(fps, ref, adj = Filter)"""
    key = tuple((f, os.path.getmtime(f), os.path.getsize(f)) for f in (p["ref"], p["adj"]))
    if key not in LOOKS:
        while len(LOOKS) >= 8:
            LOOKS.pop(next(iter(LOOKS)))
        LOOKS[key] = _looks(p)
    return dict(LOOKS[key])


def _looks(p):
    v = p["ie"]["video"][0]
    rate, woven = _nature(p["ref"], p["ie"]["duration"], v)
    fps = min((Fraction(24000, 1001), Fraction(24), Fraction(25), Fraction(30000, 1001), Fraction(30), Fraction(50), Fraction(60000, 1001)), key=lambda x: abs(float(x) - rate))
    if abs(float(fps) - rate) > 0.02 * rate:
        fps = _rate(v) if 10 < float(_rate(v)) < 121 else Fraction(24000, 1001)
    ref = ""
    if woven and abs(rate - 30000 / 1001) < 0.1 and abs(p["r"] - 25025 / 24000) < 0.002:
        fps, ref = Fraction(24000, 1001), "fieldmatch=order=auto:combmatch=full,yadif=deint=interlaced,decimate,"        # 3:2-Pulldown rückgängig machen
    elif woven:
        ref = "bwdif=mode=send_frame:deint=interlaced,"
    adj = "fieldmatch=order=auto:combmatch=full,yadif=deint=interlaced," if _nature(p["adj"], p["ig"]["duration"], p["ig"]["video"][0])[1] else ""
    ff.dbg(f"[Lange Fassung] Referenz {rate:.3f} Bilder/s, {'verkämmt' if woven else 'Vollbilder'}, Ausgabe {float(fps):.3f}; andere Fassung {'verkämmt' if adj else 'Vollbilder'}")
    a, b = DE.kind(p["ref"]), DE.kind(p["adj"])
    if a["vision"] == 5 or a["vision"] and not a["hdr"]:
        raise ValueError("Dieser Film hat Dolby Vision ohne HDR10 darunter. Neu kodierte Stellen hätten falsche Farben, deshalb geht das hier nicht.")
    # kind: so ist das Bild des Films. lift: bringt die andere Fassung auf seinen Kontrastumfang. show: bringt HDR für die Vorschau im Browser auf SDR
    return dict(fps=fps, ref=ref, adj=adj, kind=a, lift=DE.bridge(b, a), show=dict(ref=DE.bridge(a, DE.SDR), adj=DE.bridge(b, DE.SDR)))


def _cut_near(path, t, flt, back=0.17, ahead=0.17, take="best"):
    """Den Kameraschnitt nahe t bildgenau finden: Dateizeit des ersten neuen Bildes, sonst None.
    take: der deutlichste (best), der erste (first) oder der letzte (last): Sonst blitzen am Rand ein, zwei Bilder der Nachbarszene auf."""
    a = max(0.0, t - 0.7)
    p = subprocess.run([ff.FFMPEG, "-v", "info", "-nostdin", "-ss", f"{a:.4f}", "-t", "1.5", "-i", path, "-map", "0:V:0", "-vf", f"{flt}scale=48:36:flags=area,format=gray,showinfo", "-fps_mode", "passthrough",
                        "-f", "rawvideo", "pipe:1"], capture_output=True, check=False, **ff._POPEN_KW)
    x = np.frombuffer(p.stdout, np.uint8)
    x = x[:len(x) // 1728 * 1728].reshape(-1, 1728).astype(np.float32)
    at = np.array([float(v) for v in re.findall(r"pts_time:(-?[\d.]+)", p.stderr.decode("utf-8", "replace"))]) + a
    if len(x) < 8 or len(at) != len(x):
        return None
    d, at = np.abs(np.diff(x, axis=0)).mean(1), at[1:]
    ok = np.flatnonzero((at >= t - back) & (at <= t + ahead) & (d > 3) & (d > 3 * (np.median(d) + 0.5)))
    if not len(ok):
        return None
    ok = [i for i in ok if d[i] > 0.4 * d[ok].max()]
    return float(at[{"best": max(ok, key=lambda i: d[i]), "first": ok[0], "last": ok[-1]}[take]])


SEAM = (64, 48)          # so klein werden die Bilder an einer Kante verglichen
NUDGE = np.arange(-0.16, 0.1601, 0.01)      # s: so weit darf das Bild vom Ton abweichen
REACH, AROUND = 0.8, 2.0    # s: so weit neben der vermuteten Stelle wird gesucht, und so viel Film ringsum verglichen
OWN = 30.0              # s: so lange eigene Stücke der Referenz werden Bild für Bild verglichen
ALIKE = 0.6             # so ähnlich müssen sich beide Fassungen neben der Kante sein, sonst ist auf den Vergleich kein Verlass


def _near(path, a, b, flt):
    """Alle Bilder von a bis b (Dateizeit) klein und grau, dazu ihre Zeiten"""
    a = max(0.0, a)
    p = subprocess.run([ff.FFMPEG, "-v", "info", "-nostdin", "-ss", f"{a:.4f}", "-t", f"{max(0.1, b - a):.3f}", "-i", path, "-map", "0:V:0", "-vf", f"{flt}scale={SEAM[0]}:{SEAM[1]}:flags=area,format=gray,showinfo",
                        "-fps_mode", "passthrough", "-f", "rawvideo", "pipe:1"], capture_output=True, check=False, **ff._POPEN_KW)
    x = np.frombuffer(p.stdout, np.uint8)
    x = x[:len(x) // (SEAM[0] * SEAM[1]) * SEAM[0] * SEAM[1]].reshape(-1, SEAM[1], SEAM[0]).astype(np.float32)
    at = np.array([float(v) for v in re.findall(r"pts_time:(-?[\d.]+)", p.stderr.decode("utf-8", "replace"))]) + a
    n = min(len(x), len(at))
    return x[:n], at[:n]


def _blocks(x, box=None):
    x = x if box is None else _warp(x, box)
    with np.errstate(all="ignore"):
        return x[:, 3:45, 4:60].reshape(-1, 14, 3, 14, 4).mean((2, 4)).reshape(len(x), -1)          # Blöcke ohne Bild bleiben NaN


def _matches(V, tv, G, tg, r, d, box):
    """Wie ähnlich ist jedes Bild der Referenz dem Bild der anderen Fassung zur Zeit t / r + d + NUDGE? float[NUDGE, Bilder]"""
    A, B = _blocks(V), _blocks(G, box)
    ok = np.isfinite(B).all(0)
    A, B = (x[:, ok] - x[:, ok].mean(1, keepdims=True) for x in (A, B))
    A, B = (x / (np.linalg.norm(x, axis=1, keepdims=True) + 5 * x.shape[1] ** 0.25) for x in (A, B))
    S, out = A @ B.T, np.zeros((len(NUDGE), len(tv)))
    for k, o in enumerate(NUDGE):
        want = tv / r + d + o
        j = np.clip(np.searchsorted(tg, want), 1, len(tg) - 1)
        j = j - (want - tg[j - 1] < tg[j] - want)
        out[k] = np.where(np.abs(tg[j] - want) > 0.08, 0.0, S[np.arange(len(tv)), j])
    return out


def _pick(score, ts, at, jump):
    """Die beste Stelle. Gleich gut sind bei ruhigem Bild oft mehrere: dann der Kameraschnitt, sonst die nächste an der vermuteten"""
    score = np.where(np.abs(ts - at) <= REACH, score, -1e9)
    same = np.flatnonzero(score >= score.max() - 0.12)
    hard = [i for i in same if jump[i] > 3 and jump[i] > 3 * (np.median(jump) + 0.5)]
    return max(hard, key=lambda i: jump[i]) if hard else min(same, key=lambda i: (round(score.max() - score[i], 2), abs(ts[i] - at)))


def seam(V, tv, before, after, r, at, f0, f1, box):
    """Einsatzstelle, Anfang und Ende einer Szene gemeinsam am Bild bestimmen. Einzeln auf den nächsten Kameraschnitt gerückt passen sie nicht mehr zueinander, dann laufen Bilder doppelt oder fehlen.
    V, tv: Bilder der Referenz um die Stelle. before, after: (Bilder, Zeiten) der anderen Fassung um Anfang und Ende. at, f0, f1: die vermuteten Zeiten in den Dateien.
    Gilt, wo die Referenz an der Stelle ohne eigenes Bild weiterläuft. Sonst wird jede Seite für sich gesucht, siehe side. -> (Stelle, Anfang, Ende) oder None"""
    w = np.abs(tv - at) < AROUND
    V, tv = V[w], tv[w]
    if len(V) < 20 or min(len(before[1]), len(after[1])) < 20:
        return None
    L, R = _matches(V, tv, *before, r, f0 - at / r, box), _matches(V, tv, *after, r, f1 - at / r, box)
    few = 0.02 * np.abs(NUDGE)[:, None] * len(tv) / 4           # ohne Grund nicht vom Ton abweichen
    none = np.zeros((len(NUDGE), 1))
    jump = np.concatenate([[0], np.abs(np.diff(V, axis=0)).mean((1, 2)), [0]])
    ts = np.append(tv, tv[-1] + np.median(np.diff(tv)))
    a, b = np.concatenate([none, np.cumsum(L, 1)], 1) - few, np.concatenate([np.cumsum(R[:, ::-1], 1)[:, ::-1], none], 1) - few
    c = _pick(a.max(0) + b.max(0), ts, at, jump)
    x, y = int(a[:, c].argmax()), int(b[:, c].argmax())
    n = max(1, int(round(1.0 / np.median(np.diff(tv)))))
    if c < 5 or len(tv) - c < 5 or min(np.median(L[x, max(0, c - n):c]), np.median(R[y, c:c + n])) < ALIKE:
        return None
    t = float(ts[c])
    return t, t / r + f0 - at / r + NUDGE[x], t / r + f1 - at / r + NUDGE[y]


def stretch(V, tv, before, after, r, at, back, f0, f1, box):
    """Wie seam, wenn zwischen at und back in der Referenz der Originalton läuft. Oft ist dort nur der Ton anders, das Bild aber dasselbe: Dann stünde es im neuen Film doppelt.
    Deshalb gilt, bis wohin beide wirklich dasselbe zeigen, und ab wo wieder. -> (Stelle, Rückkehr, Anfang, Ende) oder None"""
    w = (tv > at - AROUND) & (tv < back + AROUND)
    V, tv = V[w], tv[w]
    if len(V) < 20 or min(len(before[1]), len(after[1])) < 20:
        return None
    L, R = _matches(V, tv, *before, r, f0 - at / r, box), _matches(V, tv, *after, r, f1 - back / r, box)
    first, last = tv < at - REACH, tv > back + REACH
    if not first.any() or not last.any():
        return None
    level = min(float(np.percentile(L[:, first].max(0), 60)), float(np.percentile(R[:, last].max(0), 60)))
    if level < ALIKE:
        return None
    own = max(0.45, level - 0.15)                               # so viel zählt ein Bild, das nur die Referenz hat
    few, none = 0.02 * np.abs(NUDGE)[:, None], np.zeros((len(NUDGE), 1))
    A = np.concatenate([none, np.cumsum(L - own, 1)], 1) - few * 2
    B = np.concatenate([np.cumsum((R - own)[:, ::-1], 1)[:, ::-1], none], 1) - few * 2
    ts, jump = np.append(tv, tv[-1] + np.median(np.diff(tv))), np.concatenate([[0], np.abs(np.diff(V, axis=0)).mean((1, 2)), [0]])
    hard = (jump > 3) & (jump > 3 * (np.median(jump) + 0.5))
    a = np.where((ts >= at - REACH) & (ts <= back + REACH), A.max(0), -1e9) + 0.1 * hard        # im Zweifel am Kameraschnitt
    b = np.where((ts >= at - REACH) & (ts <= back + REACH), B.max(0), -1e9) + 0.1 * hard
    best = np.maximum.accumulate(a)
    y = int((best + b).argmax())
    x = int(np.flatnonzero(a[:y + 1] >= best[y] - 1e-9)[0])
    t, u = float(ts[x]), float(ts[y])
    return t, u, t / r + f0 - at / r + NUDGE[int(A[:, x].argmax())], u / r + f1 - back / r + NUDGE[int(B[:, y].argmax())]


def side(V, tv, other, r, at, f, box, left):
    """Wie weit zeigen beide Fassungen dasselbe? left: vor der Stelle, danach hat die Referenz eigenes Bild; sonst umgekehrt. -> (Stelle, Zeit in der anderen Fassung) oder None"""
    w = np.abs(tv - at) < AROUND
    V, tv = V[w], tv[w]
    if len(V) < 20 or len(other[1]) < 20:
        return None
    S, ts = _matches(V, tv, *other, r, f - at / r, box), np.append(tv, tv[-1] + np.median(np.diff(tv)))
    jump = np.concatenate([[0], np.abs(np.diff(V, axis=0)).mean((1, 2)), [0]])
    far = tv < at - REACH if left else tv > at + REACH
    if not far.any():
        return None
    level = float(np.percentile(S[:, far].max(0), 60))
    if level < ALIKE:
        return None
    if not left:
        S, ts, jump = S[:, ::-1], ts[::-1], jump[::-1]
    P = np.concatenate([np.zeros((len(NUDGE), 1)), np.cumsum(S - max(0.45, level - 0.15), 1)], 1) - 0.02 * np.abs(NUDGE)[:, None] * len(tv) / 4
    c = _pick(P.max(0), ts, at, jump)
    t = float(ts[c])
    return t, t / r + f - at / r + NUDGE[int(P[:, c].argmax())]


def refine(p, xs, look, box=None, say=lambda f: None):
    """Einsatzstelle, Anfang und Ende jeder Szene auf das Bild genau: ergänzt cut (Referenz), p0 und p1 (Dateizeit der anderen Fassung).
    exact: 3 = alles am Bild bestimmt, 2 = nur eine Seite, 0 = nach dem Ton"""
    late, late_adj = (max(0.0, (i["video"][0].get("start_time") or i["start_time"]) - i["start_time"]) for i in (p["ie"], p["ig"]))
    dur, r = float(p["data"]["E_dur"]), p["r"]
    box = box if box and box != (0.0, 0.0, 1.0, 1.0) else None

    def one(x):
        edge, back = x.get("edge"), x.get("back", x["at"])
        x = dict(x, at=x["at"] - late, u=x["u"] - late, v=x["v"] - late)
        f0, f1 = ((x[k] + x["shift"] + late) / r + p["og"] - late_adj for k in ("u", "v"))
        at, back = x["at"] + p["oe"], back - late + p["oe"]
        rim = edge and (x["at"] + late < 0.2 or x["at"] + late > dur - 0.2)         # ganz außen gibt es keinen Schnitt zu suchen
        ref = lambda t, more=0.0: _near(p["ref"], t - AROUND - 0.1, t + more + AROUND + 0.1, look["ref"])
        adj = lambda t, more=0.0, less=0.0: _near(p["adj"], t - (less + AROUND + REACH) / r - 0.3, t + (more + AROUND + REACH) / r + 0.3, look["adj"])
        t, p0, p1, exact = at, f0, f1, 0
        if rim:
            t = p["oe"] + (0.0 if x["at"] + late < 0.2 else dur)
        elif not edge and x.get("joined"):
            got = seam(*ref(at), adj(f0), adj(f1), r, at, f0, f1, box)
            if got:
                (t, p0, p1), exact = got, 3
        elif not edge and 0 <= back - at <= OWN:
            got = stretch(*ref(at, back - at), adj(f0, more=back - at), adj(f1, less=back - at), r, at, back, f0, f1, box)
            if got:
                (t, back, p0, p1), exact = got, 3
        else:
            a = side(*ref(at), adj(f0), r, at, f0, box, True) if edge != "head" else None
            b = side(*ref(back), adj(f1), r, back, f1, box, False) if edge != "tail" else None
            if a:
                t, p0 = a
            elif b and edge == "head":
                t = b[0]
            if b:
                p1 = b[1]
            exact = 3 if a and b or edge and (a or b) else 2 if a or b else 0
        if not exact and not rim:
            # Beide Fassungen sehen hier zu verschieden aus: Anfang und Ende rücken mit der Stelle zum Kameraschnitt, damit sie zueinander passen
            c = _cut_near(p["ref"], at, look["ref"])
            if c is not None:
                t, p0, p1 = c, f0 + (c - at) / r if edge != "head" else f0, f1 + (c - at) / r if x.get("joined") else f1
        # Bleibt nichts übrig, zeigt die Referenz hier dasselbe, nur mit anderem Ton. Wer die Szene trotzdem will, bekommt sie nach dem Ton
        gone = exact == 3 and (p1 - p0) * r < 0.5
        if gone or p1 - p0 < 0.2:
            t, back, p0, p1 = at, x.get("back", x["at"] + late) - late + p["oe"], f0, f1
        ff.dbg(f"[Langfassung] Szene bei {x['at']:.2f} s: Stelle {t - at:+.3f}, Anfang {p0 - f0:+.3f}, Ende {p1 - f1:+.3f} s, Stufe {exact}")
        sound = lambda f: (f - p["og"] + late_adj) * r - x["shift"] - late               # der Ton gehört genau zu diesem Bild
        return dict(x, cut=t - p["oe"], resume=back - p["oe"], p0=p0, p1=p1, u=sound(p0), v=sound(p1), exact=0 if gone else exact, gone=gone)
    out = []
    with ThreadPoolExecutor(4) as ex:
        for x in ex.map(one, xs):
            out.append(x)
            say(len(out) / len(xs))
    return out


def shifted(x, by, fps, r, dur):
    """Eine Szene von Hand nachgestellt. by: (Anfang, Ende, Einsatzstelle) in Bildern, + ist später"""
    a, b, c = ([int(v) for v in by] + [0, 0, 0])[:3]
    fps = float(fps)
    x = dict(x, p0=max(0.0, x["p0"] + a / fps / r), u=x["u"] + a / fps, p1=x["p1"] + b / fps / r, v=x["v"] + b / fps, cut=min(dur, max(0.0, x["cut"] + c / fps)))
    if (x["p1"] - x["p0"]) * r < 3 / fps:
        raise ValueError("Von dieser Szene bliebe nichts übrig.")
    return x


def _fitted(p, xs, trim=None):
    """Die gewählten Szenen mit ihren Kanten in der Reihenfolge des Films, dazu Bildpaare für die Farben, Ausschnitt und Ähnlichkeit. trim: von Hand nachgestellt, {Nummer: siehe shifted}"""
    trim, fps, dur = trim or {}, looks(p)["fps"], float(p["data"]["E_dur"])
    xs = sorted((shifted(dict(x["fine"], id=x["id"]), trim.get(x["id"], ()), fps, p["r"], dur) for x in xs), key=lambda x: (x["cut"], x["u"]))
    return xs, pairs(p, xs), p["box"], p["like"]


def timeline(xs, dur, fps):
    """Ablauf der langen Fassung: [dict(kind, a, b, n0, n1, x)] – Bilder n0..n1 des Ergebnisses"""
    out, pos, n = [], 0.0, 0

    def add(kind, a, b, x=None, secs=None):
        nonlocal n
        k = int(round((b - a if secs is None else secs) * float(fps)))
        if k > 0:
            out.append(dict(kind=kind, a=a, b=b, n0=n, n1=n + k, x=x))
            n += k
    for k, x in enumerate(xs):
        if x["cut"] > pos:
            add("ref", pos, x["cut"])
            pos = x["cut"]
        add("adj", x["u"], x["v"], k)
    add("ref", pos, dur)
    return out


def reel(xs, dur, fps, around):
    """Nur die zusätzlichen Szenen hintereinander, mit so vielen Sekunden Film davor und danach. Wie timeline"""
    out, n = [], 0
    for k, x in enumerate(xs):
        for kind, a, b in (("ref", max(0.0, x["cut"] - around), x["cut"]), ("adj", x["u"], x["v"]), ("ref", x["cut"], min(dur, x["cut"] + around))):
            m = int(round((b - a) * float(fps)))
            if m > 0:
                out.append(dict(kind=kind, a=a, b=b, n0=n, n1=n + m, x=k if kind == "adj" else None, scene=k))
                n += m
    return out


FITS = ("auto", "whole", "fill")        # wie der Film, ganzes Bild mit Balken, Fläche füllen


def _place(p, box, fit, w, h):
    """Filter, der das Bild der anderen Fassung auf w x h bringt. auto: derselbe Ausschnitt wie im Film, an gemeinsamen Szenen gemessen. whole: das ganze Bild, wo nötig
    mit schwarzen Balken. fill: die Mitte, so weit vergrößert, dass nichts schwarz bleibt. Eigene Balken der Quelle fallen bei whole und fill vorher weg"""
    if fit not in ("whole", "fill"):
        x0, y0, x1, y1 = max(0.0, box[0]), max(0.0, box[1]), min(1.0, box[0] + box[2]), min(1.0, box[1] + box[3])
        return f"crop=iw*{x1 - x0:.5f}:ih*{y1 - y0:.5f}:iw*{x0:.5f}:ih*{y0:.5f}:exact=1,scale={w}:{h}:flags=lanczos"
    v, r = p["ig"]["video"][0], p["ie"]["video"][0]
    W, H = v["width"], v["height"]
    if "bars" not in p:
        p["bars"] = VID.detect_crop(p["adj"], v["rel"], p["ig"]["duration"]) or (W, H, 0, 0)
    cw, ch, cx, cy = p["bars"]
    goal, have = r["dar"] or w / h, (v["dar"] or W / H) * (cw / W) / (ch / H)               # Seitenverhältnis, wie es am Bildschirm erscheint
    even = lambda x, most: max(2, min(most, int(round(x / 2)) * 2))
    if fit == "whole":
        tw, th = (w, even(h * goal / have, h)) if have > goal else (even(w * have / goal, w), h)
        return f"crop={cw}:{ch}:{cx}:{cy},scale={tw}:{th}:flags=lanczos,pad={w}:{h}:{(w - tw) // 4 * 2}:{(h - th) // 4 * 2}"
    nw, nh = (even(cw * goal / have, cw), ch) if have > goal else (cw, even(ch * have / goal, ch))
    return f"crop={nw}:{nh}:{cx + (cw - nw) // 2}:{cy + (ch - nh) // 2},scale={w}:{h}:flags=lanczos"


FOUND = {}              # Projekt -> (Stand, Szenen): Nach dem Ansehen der Liste muss niemand beide Filme noch einmal lesen


def _all(p, say, least=LEAST):
    """Alle Szenen, die der Schnittplan nicht verwendet, mit Nummer und dem, was über sie bekannt ist"""
    key = (p["project"], os.path.getmtime(p["project"]), os.path.getmtime(p["ref"]), least)
    if key not in FOUND:
        xs, vE, vG = scenes(p, lambda f, t="": say(0.09 * f, t), least)
        known(xs, vE, vG, p["data"]["E_dur"], lambda f: say(0.09 + 0.01 * f, "Gibt es die Szenen im Film schon?"), p.pop("mirror", None))
        say(0.1, "Schnittstellen werden auf das Bild genau gesucht")
        got = pairs(p, xs)                                  # erst wenn beide Bilder deckungsgleich liegen, lassen sich die Kanten vergleichen
        box, like = framing(got) if len(got) >= 8 else ((0.0, 0.0, 1.0, 1.0), 0.0)
        for k, (x, fine) in enumerate(zip(xs, refine(p, xs, looks(p), box, lambda f: say(0.1 + 0.02 * f, ""))), 1):
            x.update(id=k, fine=fine, box=box, like=like)
            if fine["gone"]:
                x["known"], x["maybe"] = max(0.0, fine["cut"]), None
        while len(FOUND) >= 4:
            FOUND.pop(next(iter(FOUND)))
        FOUND[key] = xs
    if FOUND[key]:
        p.update(box=FOUND[key][0]["box"], like=FOUND[key][0]["like"])
    return [dict(x) for x in FOUND[key]]


def listed(project, say=lambda f, t="": None, least=LEAST):
    """Die Szenen zum Aussuchen: [dict(id, at, secs, a, b, known, maybe, sure, edge, on)]. a, b: Dateizeit in der anderen Fassung. on: Das käme ohne eigene Wahl hinein"""
    p = load(project)
    fps = float(looks(p)["fps"])
    return [dict(id=x["id"], at=round(x["fine"]["cut"], 2), secs=round(x["fine"]["v"] - x["fine"]["u"], 2), a=round(max(0.0, x["fine"]["p0"]), 3), b=round(max(0.0, x["fine"]["p1"]), 3), known=x["known"], maybe=x["maybe"], sure=x["sure"], edge=x.get("edge") or "", fps=fps,
                 credits=x["credits"], on=x["known"] is None and not x.get("edge") and not x["credits"]) for x in _all(p, lambda f, t="": say(min(1.0, f / 0.12), t), least)]


def list_text(xs):
    """Die Szenen als Zeilen, * kommt ohne eigene Wahl hinein"""
    T = lambda t: ff.fmt_time(t, ms=False)
    why = lambda x: ", ".join(t for t in ({"head": "vor dem ersten gemeinsamen Bild", "tail": "nach dem letzten gemeinsamen Bild"}.get(x["edge"], ""), f"gibt es im Film schon bei {T(x['known'])}" if x["known"] is not None else f"vielleicht schon im Film bei {T(x['maybe'])}" if x["maybe"] is not None else "", "vermutlich nur der Abspann" if x["credits"] else "") if t)
    return "\n".join(f"{'*' if x['on'] else ' '} {x['id']:3d}  bei {T(x['at'])}, {x['secs']:.0f} s" + (f"  ({why(x)})" if why(x) else "") for x in xs) or "Die andere Fassung hat keine zusätzlichen Szenen."


def clip(project, a, b, most=90.0, film=False):
    """Eine Szene der anderen Fassung als kleines Video zum Ansehen, a und b in Dateizeit. film: aus dem fertigen Film"""
    p = load(project)
    if film:
        p.update(adj=p["ref"], job=dict(p["job"], de_track=0))
    a, b = max(0.0, a), min(b, a + most)
    if not 0.2 <= b - a:
        raise ValueError("Diese Szene gibt es nicht.")
    with tempfile.TemporaryDirectory(prefix="dubsplice_") as td:
        out = os.path.join(td, "s.mp4")
        # Bild und Ton getrennt lesen: In AVI-Dateien springt ffmpeg beim Ton sonst an eine andere Stelle, dort liest es ihn von vorn
        pre = 0.0 if p["adj"].lower().endswith(".avi") else max(0.0, a - 5.0)
        ff.run([ff.FFMPEG, "-v", "error", "-nostdin", "-y", *(["-ss", f"{a:.3f}"] if a >= 1 else []), "-i", p["adj"], *(["-ss", f"{pre:.3f}"] if pre else []), "-i", p["adj"], "-map", "0:V:0", "-map", f"1:a:{p['job']['de_track']}",
                "-vf", (f"trim=start={a:.3f}," if 0 < a < 1 else "") + "setpts=PTS-STARTPTS,yadif=deint=interlaced,scale=640:-2,format=yuv420p", "-af", f"aresample=48000,asetpts=N/SR/TB,atrim=start={a - pre:.3f},asetpts=PTS-STARTPTS", "-t", f"{b - a:.3f}", "-c:v", "libx264", "-preset",
                "veryfast", "-crf", "24", "-c:a", "aac", "-ac", "2", "-ar", "48000", "-b:a", "160k", "-movflags", "+faststart", out])
        with open(out, "rb") as f:
            return f.read()


def _prepare(p, say, sure=False, least=LEAST, pick=None):
    """Szenen, Lesart, Ausschnitt und Bildpaare: der gemeinsame Anfang von build und preview. pick: Nummern aus listed, dann gilt genau diese Wahl"""
    xs = _all(p, say, least)
    if pick is not None:
        p["known"] = []
        return [x for x in xs if x["id"] in set(pick)], 0
    p["known"] = [dict(at=x["known"], secs=x["v"] - x["u"]) for x in xs if x["known"] is not None]
    xs = [x for x in xs if x["known"] is None and not x.get("edge") and not x["credits"]]
    return [x for x in xs if not sure or x["sure"]], sum(1 for x in xs if sure and not x["sure"])


def _there(known):
    """Satz zu den Szenen, die draußen blieben, weil es sie schon gibt"""
    if not known:
        return ""
    n, where = len(known), ", ".join(ff.fmt_time(x["at"], ms=False) for x in known[:8]) + (" …" if len(known) > 8 else "")
    return f"{n} Szene{'n' if n != 1 else ''} gibt es im Film schon ({where}), {'sie wurden' if n != 1 else 'sie wurde'} nicht noch einmal eingesetzt."


def preview(project, say=lambda f, t="": None, most=2):
    """Wie sähen eingesetzte Szenen aus? Für die längsten: das Bild im Film kurz davor, die Szene in jeder Art der Anpassung und die Quelle, als kleine JPEG-Bilder in Base64.
    -> dict(scenes=[dict(at, before, source, auto, whole, fill)], n)"""
    import base64
    p = load(project)
    xs, _ = _prepare(p, lambda f, t="": say(5 * f, t))
    if not xs:
        raise ValueError(("Die anzupassende Fassung hat keine zusätzlichen Szenen, die sich einsetzen lassen. " + _there(p["known"])).strip())
    say(0.7, "Ausschnitt wird gemessen")
    look = looks(p)
    xs, _, box, _ = _fitted(p, xs)
    v, a = p["ie"]["video"][0], p["ig"]["video"][0]
    w, h = v["width"] // 2 * 2, v["height"] // 2 * 2
    tall = 270

    def shot(path, t, flt, dar):
        q = subprocess.run([ff.FFMPEG, "-v", "error", "-nostdin", "-ss", f"{max(0.0, t):.3f}", "-i", path, "-map", "0:V:0", "-frames:v", "1", "-vf", f"{flt}scale={int(tall * dar) // 2 * 2}:{tall},setsar=1", "-q:v", "4", "-f", "mjpeg", "pipe:1"],
                           capture_output=True, check=False, **ff._POPEN_KW)
        return base64.b64encode(q.stdout).decode()
    out, shape = [], v["dar"] or w / h
    for k, x in enumerate(sorted(sorted(xs, key=lambda x: x["u"] - x["v"])[:most], key=lambda x: x["cut"])):
        say(0.8 + 0.2 * k / most, "Bilder werden erstellt")
        mid = (x["p0"] + x["p1"]) / 2
        out.append(dict(at=round(x["cut"], 1), before=shot(p["ref"], x["cut"] + p["oe"] - 0.5, "yadif=deint=interlaced," + look["show"]["ref"], shape), source=shot(p["adj"], mid, "yadif=deint=interlaced," + look["show"]["adj"], a["dar"] or a["width"] / a["height"]),
                        **{f: shot(p["adj"], mid, f"yadif=deint=interlaced,{_place(p, box, f, w, h)},{look['show']['adj']}", shape) for f in FITS}))
    say(1.0, "Fertig")
    return dict(scenes=out, n=len(xs))


def _video(p, line, xs, look, box, cols, out, say, fit="auto", codec=None):
    """Die Stücke von line kodieren. codec: weitere Angaben für den Kodierer, siehe smartcut"""
    fps = look["fps"]
    v = p["ie"]["video"][0]
    w, h = v["width"] // 2 * 2, v["height"] // 2 * 2
    sar = ff.run([ff.FFPROBE, "-v", "error", "-select_streams", "V:0", "-show_entries", "stream=sample_aspect_ratio", "-of", "csv=p=0", p["ref"]], check=False).stdout.strip().strip(",").replace(":", "/")
    sar = sar if re.fullmatch(r"[1-9]\d*/[1-9]\d*", sar) else "1/1"
    like, deep = look["kind"], look["kind"]["deep"]
    fmt = "yuv420p10le" if deep else "yuv420p"
    size, total = w * h * 3 // 2 * (2 if deep else 1), line[-1]["n1"]
    place = _place(p, box, fit, w, h)

    half = 0.4 / float(fps)
    calm = (p["ig"]["video"][0].get("height") or 0) <= 576          # Bandaufnahmen rauschen: mild beruhigen und nachschärfen, damit der Wechsel weniger auffällt

    def start(s):
        """Leser für ein Stück: genau die Bilder von seinem Anfang bis vor den nächsten Schnitt"""
        if s["kind"] == "ref":
            path, t0, t1, flt, slow, crop = p["ref"], s["a"] + p["oe"], s["b"] + p["oe"], look["ref"], 1.0, f"scale={w}:{h}:flags=lanczos"
        else:
            x = xs[s["x"]]
            path, t0, t1, flt, slow = p["adj"], x["p0"], x["p1"], look["adj"], p["r"]
            crop = ("hqdn3d=2.5:2.5:5:5," if calm else "") + place + ("," + look["lift"].rstrip(",") if look["lift"] else "")
        lead = t0 if t0 < 1 else 0.5            # ganz vorn nicht springen: In AVI-Dateien fehlen den ersten Bildern sonst die Zeiten, und sie fallen weg
        # Nach der Zeit verteilen, ab dem ersten Bild gerechnet: Rundungen der DVD schaden dann nicht, und fehlende Bilder verschieben nichts
        pace = f"setpts=(PTS-STARTPTS)*{slow:.8f},fps=fps={fps}:start_time=0:round=near"
        vf = f"{flt}trim=start={max(0.0, lead - half / slow):.4f}:end={t1 - t0 + lead - half / slow:.4f},{pace},{crop},{'unsharp=5:5:0.5:3:3:0,' if s['kind'] != 'ref' and calm else ''}format={fmt}"
        return ff.popen([ff.FFMPEG, "-v", "error", "-nostdin", *(["-ss", f"{t0 - lead:.4f}"] if t0 > lead else []), "-t", f"{t1 - t0 + lead + 1:.3f}", "-i", path, "-map", "0:V:0", "-an", "-sn", "-vf", vf, "-fps_mode", "passthrough", "-f", "rawvideo", "pipe:1"],
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=size, **ff._POPEN_KW)
    enc = ff.popen([ff.FFMPEG, "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", fmt, "-s", f"{w}x{h}", "-r", str(fps), "-i", "pipe:0", "-vf", f"setsar={sar}" + (f",setfield={codec['field']}" if codec and codec.get("field") else ""), *DE.encoder(like, CRF, codec), out], stdin=subprocess.PIPE, stderr=subprocess.PIPE, **ff._POPEN_KW)
    ahead, done, off = [], 0, 0
    try:
        for k, s in enumerate(line):
            while len(ahead) < 3 and k + len(ahead) < len(line):            # die nächsten Stücke lesen schon voraus
                ahead.append(start(line[k + len(ahead)]))
            q, n = ahead[0], 0
            while len(b := q.stdout.read(size)) == size:
                enc.stdin.write(_paint(b, w, h, cols[s["x"]], deep) if s["kind"] != "ref" else b)
                n += 1
                if n % 48 == 0:
                    if ff.CANCEL.is_set():
                        raise ff.Cancelled()
                    say(min(1.0, (done + n) / total))
            ahead.pop(0)
            q.stdout.close()
            q.wait()
            off = max(off, abs(n - (s["n1"] - s["n0"])))
            if n < 0.9 * (s["n1"] - s["n0"]) - 3:
                raise RuntimeError(f"Ein Stück Bild ließ sich nicht lesen ({ff.fmt_time(s['a'], ms=False)}).")
            s.update(n0=done, n1=done + n)                                  # ab hier zählt, was wirklich geschrieben wurde: Der Ton richtet sich danach
            done += n
        enc.stdin.close()
        err = enc.stderr.read().decode("utf-8", "replace")
        if enc.wait():
            raise RuntimeError("Das Bild ließ sich nicht schreiben: " + ff.anon(err)[-300:])
    finally:
        for q in ahead + [enc]:
            if q.poll() is None:
                ff.kill(q)
                q.wait()
    ff.dbg(f"[Lange Fassung] {done} Bilder, je Stück höchstens {off} anders als gerechnet")


def _pcm(path, rel, out, ch, pre=()):
    """Tonspur als PCM 16 Bit auf die Platte, damit sich beliebige Stellen lesen lassen"""
    layout = {1: "mono", 2: "stereo", 6: "5.1", 8: "7.1"}[ch]
    cmd = ff.decode_cmd(path, rel, SR, layout=layout, pre_filters=pre)
    ff.run(cmd[:cmd.index("-f")] + ["-f", "s16le", "-y", out])
    return np.memmap(out, np.int16, "r").reshape(-1, ch)


def _piece(m, a, n):
    """n Werte ab a, außerhalb Stille"""
    out = np.zeros((n, m.shape[1]), np.float32)
    lo, hi = max(0, a), min(len(m), a + n)
    if hi > lo:
        out[lo - a:hi - a] = m[lo:hi]
    return out


def _levels(p, xs, dub, adj):
    """Wie laut die andere Fassung im fertigen Film gespielt wird: Faktor je Szene, aus den Stücken ringsum"""
    out, de = [], [s for s in p["data"]["segs"] if s["src"] == "de" and s["b"] - s["a"] > 2]
    for x in xs:
        g = []
        for s in sorted(de, key=lambda s: min(abs(s["a"] - x["at"]), abs(s["b"] - x["at"])))[:4]:
            t = min(max(x["at"], s["a"] + 0.5), s["b"] - 1.5)
            n = int(min(6.0, s["b"] - 0.5 - t if t > x["at"] else 6.0) * SR)
            t0 = t if t > x["at"] or s["b"] - t > 6 else max(s["a"] + 0.5, s["b"] - 6.5)
            u, w = _piece(dub, int(t0 * SR), max(n, SR)), _piece(adj, int((t0 + s["d"]) * SR), max(n, SR))
            if w.std() > 30:
                g.append(float((u * w).sum() / (w * w).sum()))
        g = [v for v in g if 0.1 < v < 10]
        out.append(float(np.median(g)) if g else 1.0)
    return out


def _sound(line, xs, segs, own, adj, gain, dubbed, fps, enc):
    """Eine Tonspur Stück für Stück schreiben. dubbed: die angepasste Spur; bei ihr sind die Schnitte des Tons an die des Bildes zu legen."""
    ch, soft = own.shape[1], int(SOFT * SR)
    parts = []                                              # (Beginn im Ergebnis, Länge, Quelle, Beginn darin, Faktor)

    def put(at, n, m, a, g):
        if n > 0:
            parts.append((at, n, m, a, g))
    de = [s for s in segs if s["src"] == "de"]
    for s in line:
        o, e = int(round(s["n0"] / fps * SR)), int(round(s["n1"] / fps * SR))
        if s["kind"] == "adj":
            put(o, e - o, adj, int(round(s["a"] * SR)), gain[s["x"]])
            continue
        a, n = int(round(s["a"] * SR)), e - o
        head = tail = 0
        if dubbed:
            # Der Ton wechselt absichtlich in einer Sprechpause neben dem Bildschnitt. Hier liegt am Bildschnitt die neue Szene, also muss auch der Ton genau dort wechseln
            k = next((i for i, x in enumerate(xs) if abs(x["cut"] - s["a"]) < 1e-6), None)
            if k is not None:
                R = next((q for q in de if q["a"] > s["a"] and q["a"] - s["a"] < 3 and q["b"] > s["a"] + 0.2), None)
                if R:
                    head = min(n, int((R["a"] - s["a"]) * SR))
                    put(o, head, adj, a + int(round(R["d"] * SR)), gain[k])
            k = next((i for i, x in enumerate(xs) if abs(x["cut"] - s["b"]) < 1e-6), None)
            if k is not None:
                P = next((q for q in reversed(de) if q["b"] < s["b"] and s["b"] - q["b"] < 3 and q["a"] < s["b"] - 0.2), None)
                if P:
                    tail = min(n - head, int((s["b"] - P["b"]) * SR))
                    put(e - tail, tail, adj, a + n - tail + int(round(P["d"] * SR)), gain[k])
        put(o + head, n - head - tail, own, a + head, 1.0)
    parts.sort(key=lambda x: x[0])
    ramp = np.linspace(0, 1, 2 * soft, dtype=np.float32)[:, None]
    carry = None
    for i, (at, n, m, a, g) in enumerate(parts):
        pos, first = 0, True
        while pos < n:
            if ff.CANCEL.is_set():
                raise ff.Cancelled()
            k = min(n - pos, 20 * SR)
            y = _piece(m, a + pos, k) * g
            if first and carry is not None and k >= 2 * soft:
                q = len(carry)
                y[:q] = y[:q] * ramp[:q] + carry * (1 - ramp[:q])
            first = False
            enc.write(np.clip(np.round(y), -32768, 32767).astype("<i2").tobytes())
            pos += k
        carry = _piece(m, a + n, 2 * soft) * g if i + 1 < len(parts) and parts[i + 1][2].shape[1] == ch else None


def _moved(t, line, fps):
    """Zeit der Referenz -> Zeit der langen Fassung"""
    for s in line:
        if s["kind"] != "adj" and s["a"] <= t < s["b"]:
            return s["n0"] / fps + t - s["a"]
    return line[-1]["n1"] / fps


def build(project, out=None, least=LEAST, sure=False, say=lambda f, t="": None, only=None, around=None, fit="auto", pick=None, trim=None, whole=False):
    """Langfassung schreiben. whole: das ganze Bild neu kodieren, siehe smartcut. pick: nur diese Szenen, Nummern aus listed. trim: von Hand nachgestellte Kanten, {Nummer: (Anfang, Ende, Einsatzstelle)} in Bildern. fit: wie das Bild der Szenen angepasst wird, siehe _place. least: nur Szenen ab dieser Länge (s). sure: nur bildgenau verortete. only: (von, bis) der Referenz als Probe.
    around: statt des ganzen Films nur die zusätzlichen Szenen als eigene Datei, mit so vielen Sekunden davor und danach und einem Kapitel je Szene.
    Rückgabe: dict(out, scenes, seconds, skipped, report)"""
    p = load(project)
    xs, skipped = _prepare(p, say, sure, least, pick)
    if only:
        xs = [x for x in xs if only[0] < x["at"] < only[1]]
    if not xs:
        raise ValueError(("Die anzupassende Fassung hat keine zusätzlichen Szenen, die sich einsetzen lassen. " + _there(p["known"])).strip())
    look = looks(p)
    xs, got, box, like = _fitted(p, xs, trim)
    say(0.17, "Farben werden angeglichen")
    cols = colours(got, box, len(xs)) if got else [np.hstack([np.eye(3), np.zeros((3, 1))])] * len(xs)
    fps = float(look["fps"])
    line = timeline(xs, p["data"]["E_dur"], look["fps"]) if around is None else reel(xs, p["data"]["E_dur"], look["fps"], around)
    if only:
        line = [s for s in line if s["b"] > only[0] and (s["kind"] == "adj" or s["a"] < only[1])]
        line[0].update(a=max(line[0]["a"], only[0]))
        line[-1].update(b=min(line[-1]["b"], only[1]))
        n = 0
        for s in line:
            k = int(round((s["b"] - s["a"]) * fps))
            s.update(n0=n, n1=n + k)
            n += k
    out = out or PF.stem(project) + (" - Langfassung.mkv" if around is None else " - Zusätzliche Szenen.mkv")
    fresh = _render(p, line, xs, look, box, cols, out, say, whole=whole or bool(only), fit=fit, names=None if around is None else [f"Szene {k + 1}, im Film bei {ff.fmt_time(x['cut'], ms=False)}" for k, x in enumerate(xs)], extras=not only and around is None)
    secs = sum((s["n1"] - s["n0"]) / fps for s in line if s["kind"] == "adj")
    where = [dict(id=x["id"], at=_out_at(line, k, fps), ref=x["cut"], u=x["u"], v=x["v"], secs=x["v"] - x["u"], sure=x["sure"] and x["exact"] >= 2) for k, x in enumerate(xs)]
    return dict(out=out, reel=around is not None, scenes=len(xs), seconds=secs, skipped=skipped, known=p["known"], where=where, like=like, dur=line[-1]["n1"] / fps, fresh=fresh, vision=look["kind"]["vision"])


def _render(p, line, xs, look, box, cols, out, say, names=None, extras=True, fit="auto", whole=False):
    """Bild und alle Tonspuren nach dem Ablauf line schreiben. whole: das ganze Bild neu kodieren, auch wo es unverändert bliebe. Rückgabe: neu kodierte Sekunden oder None = alles. names: ein Kapitel je Szene statt der Kapitel des Films. extras: Untertitel und Kapitel mitführen"""
    fps = float(look["fps"])
    tmp = tempfile.mkdtemp(prefix="_lang_", dir=os.path.dirname(os.path.abspath(out)))
    try:
        vid = os.path.join(tmp, "bild.mkv")
        fresh, plan = None, [dict(s) for s in line]
        codec = None if whole or names else SC.possible(p["ref"], look)
        if codec:
            try:
                n = SC.write(dict(p, fps=look["fps"]), line, codec, lambda ss, f, c, tell: _video(p, ss, xs, look, box, cols, f, tell, fit, c), vid, tmp, lambda f: say(0.2 + 0.6 * f, "Film wird geschnitten, das meiste bleibt unverändert"))
                fresh = n / fps
            except (RuntimeError, OSError, IndexError, ValueError) as e:          # dann eben wie früher
                ff.dbg(f"[Schneiden] ohne Neukodieren nicht möglich: {e}")
                for s, o in zip(line, plan):
                    s.update(o)
                codec = None
        if not codec:
            _video(p, line, xs, look, box, cols, vid, lambda f: say(0.2 + 0.6 * f, "Film wird geschnitten und kodiert"), fit)
        say(0.8, "Ton wird zusammengesetzt")
        da = p["ig"]["audio"][p["job"]["de_track"]]
        tempo = de_pre(SimpleNamespace(channel_map=p["job"].get("channel_map") or "", keep_pitch=p["job"].get("keep_pitch", False), de_track=p["job"]["de_track"], _de_ts="mpegts" in p["ig"]["format_name"]),
                       Fraction(*p["data"]["ratio"]), da)
        adjs, files = {}, []
        tracks = p["ie"]["audio"]
        for k, t in enumerate(tracks):
            ch = t["channels"] if t["channels"] in (1, 2, 6, 8) else 2
            raw = os.path.join(tmp, f"spur{k}.pcm")                # eigener Name je Spur: Windows überschreibt keine Datei, die noch eingeblendet ist
            own = _pcm(p["ref"], k, raw, ch)
            if ch not in adjs and any(s["kind"] == "adj" for s in line):
                adjs[ch] = _pcm(p["adj"], p["job"]["de_track"], os.path.join(tmp, f"andere{ch}.pcm"), ch, tempo)
            if k == 0:
                gain = _levels(p, xs, own, adjs[ch]) if ch in adjs else []
            f = os.path.join(tmp, f"ton{k}.mka")
            enc = ff.popen([ff.FFMPEG, "-v", "error", "-y", "-f", "s16le", "-ar", str(SR), "-ac", str(ch), "-i", "pipe:0", *(["-c:a", "ac3", "-b:a", "448k" if ch > 2 else "224k"] if ch <= 6 else ["-c:a", "flac"]), f],
                                   stdin=subprocess.PIPE, stderr=subprocess.DEVNULL, **ff._POPEN_KW)
            _sound(line, xs, p["data"]["segs"], own, adjs.get(ch), gain, k == 0 and ch in adjs, fps, enc.stdin)
            enc.stdin.close()
            if enc.wait():
                raise RuntimeError("Der Ton ließ sich nicht schreiben.")
            files.append((f, t))
            del own
            gc.collect()
            os.remove(raw)
            say(0.8 + 0.14 * (k + 1) / len(tracks), "Ton wird zusammengesetzt")
        chap = os.path.join(tmp, "kapitel.txt")
        with open(chap, "w", encoding="utf-8") as f:
            f.write(";FFMETADATA1\n")
            for k, title in enumerate(names or []):
                own = [s for s in line if s["scene"] == k]
                f.write(f"[CHAPTER]\nTIMEBASE=1/1000\nSTART={int(own[0]['n0'] / fps * 1000)}\nEND={int(own[-1]['n1'] / fps * 1000)}\ntitle={title}\n")
            for c in p["ie"]["chapters"] if extras else []:
                a, b = (_moved(max(0.0, c[x] - p["oe"]), line, fps) for x in ("start", "end"))
                if b > a:
                    f.write(f"[CHAPTER]\nTIMEBASE=1/1000\nSTART={int(a * 1000)}\nEND={int(b * 1000)}\ntitle={c['title']}\n")
        cmd = [ff.FFMPEG, "-v", "error", "-nostdin", "-y", "-i", vid]
        for f, _ in files:
            cmd += ["-i", f]
        cmd += ["-i", chap, "-i", p["ref"], "-map", "0:v"]
        for k in range(len(files)):
            cmd += ["-map", f"{k + 1}:a"]
        subs = p["ie"]["subs"] if extras else []
        jump = "+".join(f"gte(TS*TB,{s['a']:.3f})*{s['n0'] / fps - s['a'] - (o['n0'] / fps - o['a'] if o else 0):.3f}" for o, s in _steps(line))
        for _ in subs[:1]:
            cmd += ["-map", f"{len(files) + 2}:s", "-c:s", "copy"] + (["-bsf:s", f"setts=ts='TS+({jump})/TB'"] if jump else [])
        cmd += ["-map_chapters", str(len(files) + 1), "-map_metadata:g", "-1", "-c:v", "copy", "-c:a", "copy"]
        adjs_used = any(s["kind"] == "adj" for s in line)
        other = TR.lang_name(p["job"].get("adj_lang") or "de")
        for k, (_, t) in enumerate(files):
            cmd += [f"-metadata:s:a:{k}", f"language={t['lang']}", f"-metadata:s:a:{k}", "title=" + ((t["title"] or TR.lang_name(TR.lang_from_tag(t["lang"]) or "en")) + ("" if k == 0 or not adjs_used else f", eingesetzte Szenen {other}"))]
            cmd += [f"-disposition:a:{k}", "default" if k == 0 else "0"]
        for k, s in enumerate(subs):
            cmd += [f"-metadata:s:s:{k}", f"language={s['lang']}"] + ([f"-metadata:s:s:{k}", f"title={s['title']}"] if s["title"] else [])
        say(0.95, "Datei wird geschrieben")
        ff.run(cmd + ["-default_mode", "passthrough", out])
    finally:
        own = adjs = None
        gc.collect()
        ff.remove_tree(tmp)
    say(1.0, "Fertig")
    return fresh


def _kept(r):
    return ("Dolby Vision fällt dabei weg, HDR10 bleibt. " if r.get("vision") else "") + (f"Neu kodiert sind nur {ff.fmt_time(r['fresh'], ms=False)} davon, das übrige Bild ist unverändert." if r.get("fresh") is not None and r["fresh"] < 0.5 * r["dur"] else "")


def told(r):
    """Das Ergebnis in einem Satz"""
    if "cut" in r:
        return (f"{r['cut']} Stelle{'n' if r['cut'] != 1 else ''} herausgenommen, zusammen {ff.fmt_time(r['seconds'], ms=False)}. Der Film ist jetzt {ff.fmt_time(r['dur'], ms=False)} lang. " + _kept(r)).strip()
    if "spans" in r:
        if r.get("titles"):
            return f"Hier steht jetzt das Bild der Synchronfassung, zusammen {r['seconds']:.0f} s: {', '.join(ff.fmt_time(a, ms=False) for a, _ in r['spans'][:8])}. Der Ton ist unverändert."
        return f"Gestörtes Bild an {len(r['spans'])} Stelle{'n' if len(r['spans']) != 1 else ''} ersetzt, zusammen {r['seconds']:.0f} s (bei {', '.join(ff.fmt_time(a, ms=False) for a, _ in r['spans'][:8])}). Der Ton ist unverändert."
    n, m = r["scenes"], sum(not w["sure"] for w in r["where"])
    if r["reel"]:
        return (f"{n} zusätzliche Szene{'n' if n != 1 else ''} als eigene Datei gespeichert, zusammen {ff.fmt_time(r['seconds'], ms=False)}. Die Kapitel nennen die Stelle im Film. " + _there(r.get("known"))).strip()
    return (f"{n} Szene{'n' if n != 1 else ''} eingesetzt, zusammen {ff.fmt_time(r['seconds'], ms=False)}. Der Film ist jetzt {ff.fmt_time(r['dur'], ms=False)} lang."
            + ((f" Bei {m} davon" if m < n else " Bei ihr" if n == 1 else " Bei allen") + " kann der Übergang ein paar Bilder zu früh oder zu spät sitzen, das Bild war dort nicht eindeutig." if m else "") + (f" {r['skipped']} unsichere blieben draußen." if r["skipped"] else "") + " " + _kept(r) + " " + _there(r.get("known"))).replace("  ", " ").strip()


def _steps(line):
    """(voriges Stück, Stück) der Referenz: dort springt die Zeit"""
    refs = [s for s in line if s["kind"] != "adj"]
    return list(zip([None, *refs], refs))


def _out_at(line, k, fps):
    return next((s["n0"] / fps for s in line if s["x"] == k), 0.0)


# ---------------------------------------------------------------------------- Film auf die Synchronfassung kürzen
AD_LEAST, AD_MOST = 40.0, 900.0         # s: so lang ist ein Werbeblock


def ads(project, say=lambda f, t="": None):
    """Werbeblöcke mitten im Bild der Referenz: Stellen, die der Synchronfassung fehlen, mit auffällig schnellen Schnitten und Schwarzbild am Rand.
    Nur ein Verdacht, entscheiden muss ein Mensch: Eine Szene, die der anderen Fassung fehlt, sieht ähnlich aus. Rückgabe: [dict(a, b, cuts, dark)]"""
    p = load(project)
    fe = VID.fingerprints(p["ref"], p["ie"], lambda f: say(f, "Bild der Referenz wird gelesen"))
    vE = VID.VideoTrack(fe, p["oe"], 1)
    dur, bright = p["data"]["E_dur"], fe["frames"].reshape(len(fe["frames"]), -1).mean(1)
    usual = len(vE.cuts) / dur * 60
    out, gone = [], []
    for s in p["data"]["segs"]:
        if s["src"] == "en" and not s.get("glitch"):
            if gone and s["a"] - gone[-1][1] < 0.5:
                gone[-1][1] = s["b"]
            else:
                gone.append([s["a"], s["b"]])

    def dark(t):
        i, j = np.searchsorted(vE.t, (t - 2.5, t + 2.5))
        return bool(j > i and bright[i:j].min() < 20)
    for a, b in gone:
        if not AD_LEAST <= b - a <= AD_MOST or a < 60 or b > dur - 60:
            continue
        rate = float(((vE.cuts > a) & (vE.cuts < b)).sum() / (b - a) * 60)
        edges = dark(a) + dark(b)
        if rate > 1.8 * usual and rate > 12 or rate > 1.3 * usual and edges == 2:
            out.append(dict(a=float(a), b=float(b), cuts=rate / max(usual, 0.1), dark=edges))
    return out


def originals(data, least=LEAST):
    """Stellen, die im Original laufen: [(von, bis)] in Zeit der Referenz"""
    out = []
    for s in data["segs"]:
        if s["src"] == "en" and not s.get("glitch"):
            if out and s["a"] - out[-1][1] < 0.3:
                out[-1][1] = s["b"]
            else:
                out.append([s["a"], s["b"]])
    return [(a, b) for a, b in out if b - a >= least]


def short_list(project, least=LEAST):
    """Was in der Kurzfassung wegfallen kann, zum Aussuchen: wie listed. a, b: Zeit im fertigen Film"""
    p = load(project)
    return _rows(p, _snapped(p, originals(p["data"], least)))


def ad_list(project, say=lambda f, t="": None):
    """Vermutete Werbung zum Aussuchen: wie short_list, dazu raw = die Stelle, wie shorten sie als spans braucht"""
    got = [(x["a"], x["b"]) for x in ads(project, say)]
    p = load(project)
    return [dict(x, raw=list(raw)) for x, raw in zip(_rows(p, _snapped(p, got)), got)]


def _rows(p, spans):
    dur, fps = float(p["data"]["E_dur"]), float(looks(p)["fps"])
    return [dict(id=k, fps=fps, at=round(a, 2), secs=round(b - a, 2), a=round(a + p["oe"], 3), b=round(b + p["oe"], 3), known=None, maybe=None, sure=True, edge="head" if a < 0.5 else "tail" if b > dur - 0.5 else "", on=True) for k, (a, b) in enumerate(spans, 1)]


def _snapped(p, spans):
    """Beide Enden jeder Stelle auf den nächsten Kameraschnitt gerückt. Derselbe Film ergibt immer dasselbe, darauf baut das Nachstellen von Hand auf"""
    look, dur = looks(p), float(p["data"]["E_dur"])

    def near(t):
        c = _cut_near(p["ref"], t + p["oe"], look["ref"], back=0.6, ahead=0.6) if 1 < t < dur - 1 else None
        return t if c is None else c - p["oe"]
    with ThreadPoolExecutor(6) as ex:
        ends = list(ex.map(near, [t for g in spans for t in g]))
    return [(a, b) if b > a else g for a, b, g in zip(ends[::2], ends[1::2], spans)]


def _dropped(span, by, fps, dur):
    """Eine wegfallende Stelle von Hand nachgestellt. by: (Film bis, weiter ab) in Bildern, + ist später"""
    a, b = ([int(v) for v in by] + [0, 0])[:2]
    a, b = max(0.0, span[0] + a / float(fps)), min(dur, span[1] + b / float(fps))
    if b - a < 1 / float(fps):
        raise ValueError("Hier bliebe nichts zum Weglassen übrig.")
    return a, b


STRIP = 5               # so viele Bilder vor und nach einem Übergang zeigt die Feineinstellung


def _sides(p, scene, edge, by, spans=None, brief=False):
    """Was trifft an einem Übergang aufeinander? -> [(Quelle, Zeit in der Datei)] für davor und danach, None = der Film fängt hier an oder hört auf"""
    fps, dur = looks(p)["fps"], float(p["data"]["E_dur"])
    rim = lambda t: None if t < 0.05 or t > dur - 0.05 else ("ref", t + p["oe"])
    if brief:
        got = _snapped(p, spans) if spans else _snapped(p, originals(p["data"]))
        if not 1 <= scene <= len(got):
            raise ValueError("Diese Szene gibt es nicht.")
        return [rim(t) for t in _dropped(got[scene - 1], by, fps, dur)]
    x = next((x for x in _all(p, lambda f, t="": None) if x["id"] == scene), None)
    if x is None:
        raise ValueError("Diese Szene gibt es nicht.")
    x = shifted(dict(x["fine"]), by, fps, p["r"], dur)
    return [rim(x["cut"]), ("adj", x["p0"])] if edge == "start" else [("adj", x["p1"]), rim(x["cut"])]


def _piece_filter(p, kind, t0, secs, w, h):
    """Dieselben Bilder wie beim Schreiben (siehe _video), nur klein: (Argumente vor -i, Datei, Filter)"""
    look, slow = looks(p), 1.0 if kind == "ref" else p["r"]
    half, secs = 0.4 / float(look["fps"]), secs / slow
    lead = t0 if t0 < 1 else 0.5
    size = f"scale={w}:{h}" if kind == "ref" else _place(p, p.get("box", (0.0, 0.0, 1.0, 1.0)), "auto", w, h)
    return (["-ss", f"{t0 - lead:.4f}"] if t0 > lead else []) + ["-t", f"{secs + lead + 1:.3f}"], p[kind], (
        f"{look[kind]}trim=start={max(0.0, lead - half / slow):.4f}:end={secs + lead - half / slow:.4f},setpts=(PTS-STARTPTS)*{slow:.8f},fps=fps={look['fps']}:start_time=0:round=near,{size},setsar=1,{look['show'][kind]}format=yuv420p")


def seam_look(project, scene, edge="start", by=(), spans=None, brief=False):
    """Die letzten Bilder vor und die ersten nach einem Übergang, wie sie im neuen Film stehen: dict(before, after) als JPEG in Base64 oder None. Doppelte sieht man so sofort"""
    import base64
    p = load(project)
    sides, fps = _sides(p, scene, edge, by, spans, brief), float(looks(p)["fps"])
    v = p["ie"]["video"][0]
    h = 108
    w = int(h * min(2.6, max(1.0, v["dar"] or v["width"] / v["height"])) / 2) * 2

    def strip(k):
        if sides[k] is None:
            return None
        kind, t = sides[k]
        slow = p["r"] if kind == "adj" else 1.0
        n = STRIP if k else min(STRIP, max(1, int(t * slow * fps)))
        pre, path, vf = _piece_filter(p, kind, t if k else max(0.0, t - n / fps / slow), n / fps, w, h)
        q = subprocess.run([ff.FFMPEG, "-v", "error", "-nostdin", *pre, "-i", path, "-map", "0:V:0", "-an", "-vf", f"{vf},tile={n}x1:padding=3:color=black", "-frames:v", "1", "-f", "image2pipe", "-c:v", "mjpeg", "-q:v", "4", "pipe:1"],
                           capture_output=True, check=False, timeout=60, **ff._POPEN_KW)
        return base64.b64encode(q.stdout).decode() if q.stdout else None
    with ThreadPoolExecutor(2) as ex:
        before, after = ex.map(strip, (0, 1))
    return dict(before=before, after=after)


def seam_clip(project, scene, edge="start", by=(), spans=None, brief=False, secs=2.0):
    """Einen Übergang abspielen, zwei Sekunden davor bis zwei danach (MP4)"""
    p = load(project)
    v = p["ie"]["video"][0]
    h = 360
    w = int(h * min(2.6, max(1.0, v["dar"] or v["width"] / v["height"])) / 2) * 2
    args, flt, n = [], [], 0
    for k, s in enumerate(_sides(p, scene, edge, by, spans, brief)):
        if s is None:
            continue
        kind, t = s
        slow = p["r"] if kind == "adj" else 1.0
        long = secs if k else min(secs, t * slow)
        if long < 0.1:
            continue
        a = t if k else max(0.0, t - long / slow)
        pre, path, vf = _piece_filter(p, kind, a, long, w, h)
        lead = 0.0 if path.lower().endswith(".avi") else max(0.0, a - 5.0)          # siehe clip
        args += [*pre, "-i", path, *(["-ss", f"{lead:.3f}"] if lead else []), "-i", path]
        flt.append(f"[{2 * n}:V:0]{vf}[v{n}];[{2 * n + 1}:a:{p['job']['de_track'] if kind == 'adj' else 0}]aresample=48000,asetpts=N/SR/TB,atrim=start={a - lead:.4f}:duration={long / slow:.4f},asetpts=PTS-STARTPTS,"
                   + (f"atempo={1 / slow:.6f}," if abs(slow - 1) > 1e-4 else "") + f"aformat=channel_layouts=stereo[a{n}]")
        n += 1
    if not n:
        raise ValueError("Hier gibt es keinen Übergang.")
    with tempfile.TemporaryDirectory(prefix="dubsplice_") as td:
        out = os.path.join(td, "s.mp4")
        ff.run([ff.FFMPEG, "-v", "error", "-nostdin", "-y", *args, "-filter_complex", ";".join(flt) + ";" + "".join(f"[v{k}][a{k}]" for k in range(n)) + f"concat=n={n}:v=1:a=1[v][a]", "-map", "[v]", "-map", "[a]",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", out])
        with open(out, "rb") as f:
            return f.read()


def shorten(project, out=None, least=LEAST, say=lambda f, t="": None, spans=None, pick=None, trim=None, exact=False, whole=False):
    """Kurzfassung: weglassen, was im Original läuft. Übrig bleibt der Film so, wie ihn die Synchronfassung kennt. pick: nur diese Stellen, Nummern aus short_list. spans: Werbung.
    trim: von Hand nachgestellt, {Nummer: (Film bis, weiter ab)} in Bildern, bei spans zählt die Reihenfolge. exact: spans gelten so, wie sie sind.
    Rückgabe: dict(out, cut, seconds, dur)"""
    p = load(project)
    gone = [(k, tuple(x)) for k, x in enumerate(spans, 1) if x[1] - x[0] >= least] if spans is not None else [(k, x) for k, x in enumerate(originals(p["data"], least), 1) if pick is None or k in set(pick)]
    if not gone:
        raise ValueError("Der Film läuft schon überall in der neuen Sprache, es gibt nichts zu kürzen.")
    say(0.02, "Schnittstellen werden auf das Bild genau gesucht")
    look, dur, trim = looks(p), float(p["data"]["E_dur"]), trim or {}
    ends = [x for _, x in gone] if exact else _snapped(p, [x for _, x in gone])
    gone = sorted(_dropped(x, trim.get(k, ()), look["fps"], dur) for (k, _), x in zip(gone, ends))
    line, pos, n, fps = [], 0.0, 0, look["fps"]
    for a, b in [*gone, (dur, dur)]:
        k = int(round((a - pos) * float(fps)))
        if k > 2:
            line.append(dict(kind="ref", a=pos, b=a, n0=n, n1=n + k, x=None))
            n += k
        pos = max(pos, b)
    if not line:
        raise ValueError("Von diesem Film bliebe nichts übrig.")
    out = out or PF.stem(project) + (" - Kurzfassung.mkv" if spans is None else " - ohne Werbung.mkv")
    fresh = _render(p, line, [], look, (0.0, 0.0, 1.0, 1.0), [], out, say, whole=whole)
    return dict(out=out, cut=len(gone), seconds=sum(b - a for a, b in gone), dur=line[-1]["n1"] / float(fps), fresh=fresh, vision=look["kind"]["vision"])


# ---------------------------------------------------------------------------- Defektes Bild ersetzen
def broken(p, say=lambda f, t="": None):
    """Wo ist das Bild der Referenz gestört, das der anderen Fassung aber nicht? [(von, bis)] in Zeit der Referenz. Dazu die Bildspuren beider Fassungen."""
    from . import picture as PI, refine as RF
    fe = VID.fingerprints(p["ref"], p["ie"], lambda f: say(0.5 * f, "Bild der Referenz wird gelesen"))
    fg = VID.fingerprints(p["adj"], p["ig"], lambda f: say(0.5 + 0.4 * f, "Bild der anderen Fassung wird gelesen"))
    vE, vG = VID.VideoTrack(fe, p["oe"], 1), VID.VideoTrack(fg, p["og"], p["r"])
    de = [s for s in p["data"]["segs"] if s["src"] == "de" and s["b"] - s["a"] > 0.2]
    RF._learn_framing(SimpleNamespace(_vfp=(fe, fg)), dict(vE=vE, vG=vG, plan=[dict(start=s["a"], end=s["b"], d_fine=s["d"]) for s in de]), lambda m: None)
    step, ts, sim, move = 1.0 / VID.VFPS, [], [], []
    for s in de:
        t = np.arange(s["a"], s["b"], step)
        q = np.stack([np.nan_to_num(vE.sim(vG, t, t + s["d"] + o), nan=1.0) for o in (-0.12, -0.06, 0.0, 0.06, 0.12)]).max(0)
        ts.append(t)
        sim.append(q)
        move.append(np.abs(VID._motion(vG, t + s["d"])).sum(1))
    t, q, m = np.concatenate(ts), np.concatenate(sim), np.concatenate(move)
    k = np.ones(VID.VFPS) / VID.VFPS
    low = np.convolve(q, k, "same") < 0.6
    usual = np.convolve(q, np.ones(60 * VID.VFPS) / (60 * VID.VFPS), "same") > 0.8              # ringsum passt das Bild gut
    faults = [x for x in PI.faults(fe) if x["kind"] in ("still", "roll")]
    still = np.zeros(len(t), bool)
    for x in faults:
        still |= (t + p["oe"] >= x["a"]) & (t + p["oe"] <= x["b"]) & (np.convolve(m, k, "same") > 0.05)                 # die andere Fassung bewegt sich
    bad = still | (low & usual if fe.get("faulty") and not fg.get("faulty") else np.zeros(len(t), bool))
    e = np.flatnonzero(np.diff(np.concatenate([[0], bad.astype(np.int8), [0]])))
    out = []
    for i, j in zip(e[::2], e[1::2]):
        a, b = float(t[i]) - 0.2, float(t[min(j, len(t) - 1)]) + 0.2
        if out and a - out[-1][1] < 3.0:
            out[-1][1] = b
        elif b - a >= 2.5:
            out.append([a, b])
    return [(max(0.0, a), min(p["data"]["E_dur"], b)) for a, b in out], vE, vG


TITLE_PAD, TITLE_SHOT = 0.6, 8.0           # s: so viel kommt um eine Schrift herum mit, und so weit darf ihre Einstellung darüber hinausgehen


def title_list(project, say=lambda f, t="": None):
    """Wo zeigt die Synchronfassung dieselbe Szene mit anderer Schrift: Titel, Einblendungen, Schilder. Zum Aussuchen: wie ad_list. Ersetzt wird möglichst die ganze
    Einstellung, damit der Wechsel auf einem Schnitt liegt"""
    from . import texts as TX
    p = load(project)
    done = [0.0, 0.0]

    def read(k, f, i):
        def tell(x):
            done[k] = x
            say(0.9 * min(done), "Schrift im Bild wird gesucht")
        return TX.maps(f, i, tell)
    with ThreadPoolExecutor(2) as ex:
        a, b = ex.submit(read, 0, p["ref"], p["ie"]), ex.submit(read, 1, p["adj"], p["ig"])
        found = TX.find(a.result(), b.result(), p["data"]["segs"], p["r"], p["oe"], p["og"])
    say(0.92, "Einstellungen werden gesucht")
    cuts = VID.VideoTrack(VID.fingerprints(p["ref"], p["ie"]), p["oe"], 1).cuts
    de, got = [s for s in p["data"]["segs"] if s["src"] == "de" and not s.get("alt")], []
    mids = []
    for x in found:
        s = next((s for s in de if s["a"] <= (x["a"] + x["b"]) / 2 < s["b"]), None)
        if s is None:
            continue
        u, v = max((c for c in cuts if c <= x["a"] + 0.5), default=-1e9), min((c for c in cuts if c >= x["b"] - 0.5), default=1e9)
        u = u if x["a"] - u <= TITLE_SHOT else x["a"] - TITLE_PAD
        v = v if v - x["b"] <= TITLE_SHOT else x["b"] + TITLE_PAD
        u, v = max(u, s["a"]), min(v, s["b"])
        if got and u <= got[-1][1] + 0.05:
            got[-1][1] = max(got[-1][1], v)
        elif v - u >= 0.5:
            got.append([float(u), float(v)])
            mids.append(((x["a"] + x["b"]) / 2, s["d"]))
    other = lambda t, d: (t + d) / p["r"] + p["og"]             # dieselbe Stelle in der Datei der anderen Fassung
    words = _lettering(p, got, [d for _, d in mids], other, say)
    if words:                                                   # Zahnräder und Gitter sehen aus wie Schrift, lesen lässt sich dort nichts
        keep = [k for k in range(len(got)) if words[k][0]]
        mids = [(words[k][1], mids[k][1]) for k in keep]
        got, words = [got[k] for k in keep], [words[k][0] for k in keep]
    return [dict(x, text=(words or [""] * len(got))[k], **more) for k, (x, more) in enumerate(_title_rows(p, got, mids, other))]


def _lettering(p, got, offs, other, say):
    """Was die andere Fassung an jeder Stelle zu lesen gibt und der Film nicht: [(Text, Zeitpunkt)], oder None ohne Texterkennung. Gelesen wird an drei Punkten"""
    from . import ocr as OC, signs as SG
    if not got or not OC.engine():
        return None
    at = [(k, a + (b - a) * f) for k, (a, b) in enumerate(got) for f in (0.25, 0.5, 0.75)]
    say(0.94, "Text wird erkannt")
    try:
        with ThreadPoolExecutor(4) as ex:
            G, E = list(ex.map(lambda q: SG._frame(p["adj"], other(q[1], offs[q[0]])), at)), list(ex.map(lambda q: SG._frame(p["ref"], q[1] + p["oe"]), at))
        ok = [n for n in range(len(at)) if G[n] is not None and E[n] is not None]
        T = OC.read([G[n] for n in ok] + [E[n] for n in ok], p["job"].get("adj_lang") or "de")
    except (RuntimeError, ValueError, OSError) as e:
        ff.dbg(f"[Titel] Text nicht lesbar: {e}")
        return None
    best = [("", (a + b) / 2) for a, b in got]
    for m, n in enumerate(ok):
        t, k = SG.new_lines(T[m], T[len(ok) + m]), at[n][0]
        if len(t) > len(best[k][0]) and (sum(c.isalpha() for c in t) >= 5 or "ende" in t.lower()):          # drei, vier Buchstaben liest sie auch aus Hebeln und Rohren
            best[k] = (t, at[n][1])
    return best


def _title_rows(p, got, mids, other):
    return [(x, dict(raw=list(raw), on=False, shot=round(t + p["oe"], 3), other=round(other(t, d), 3), ga=round(other(raw[0], d), 3), gb=round(other(raw[1], d), 3))) for x, raw, (t, d) in zip(_rows(p, got), got, mids)]


def titles(project, spans, say=lambda f, t="": None):
    """An den gewählten Stellen das Bild der Synchronfassung einsetzen, der Ton bleibt. Rückgabe wie mend"""
    if not spans:
        raise ValueError("Wähle mindestens eine Stelle.")
    r = mend(project, spans, PF.stem(project) + " - Titel der Synchronfassung.mkv", say, find=False)
    return dict(r, titles=True)


def mend(project, spans=None, out=None, say=lambda f, t="": None, find=True):
    """Gestörtes Bild der Referenz durch das der anderen Fassung ersetzen, der Ton bleibt. spans: [(von, bis)] in Zeit des Films, sonst sucht DubSplice.
    Rückgabe: dict(out, spans, seconds, dur)"""
    p = load(project)
    found = broken(p, lambda f, t="": say(0.15 * f, t))[0] if find or not spans else []
    spans = [(max(0.0, a), min(p["data"]["E_dur"], b)) for a, b in spans if b - a > 0.2] if spans else found
    if not spans:
        raise ValueError("Es wurde kein gestörtes Bild gefunden, das die andere Fassung besser zeigt.")
    say(0.16, "Ausschnitt und Farben werden angeglichen")
    look, de = looks(p), [s for s in p["data"]["segs"] if s["src"] == "de"]
    late, late_adj = (max(0.0, (i["video"][0].get("start_time") or i["start_time"]) - i["start_time"]) for i in (p["ie"], p["ig"]))
    xs, line, pos, n, fps = [], [], 0.0, 0, look["fps"]

    def add(kind, a, b, x=None):
        nonlocal n
        k = int(round((b - a) * float(fps)))
        if k > 0:
            line.append(dict(kind=kind, a=a, b=b, n0=n, n1=n + k, x=x))
            n += k
    for a, b in sorted(spans):
        for s in de:                                        # nur dort, wo die andere Fassung dieselbe Szene hat
            u, v = max(a, s["a"], pos), min(b, s["b"])
            if v - u < 0.2:
                continue
            add("ref", pos, u)
            at = lambda t, s=s: (t + s["d"] + late) / p["r"] + p["og"] - late_adj
            xs.append(dict(at=u, shift=0.0, p0=at(u), p1=at(v)))
            add("fix", u, v, len(xs) - 1)
            pos = v
    if not xs:
        raise ValueError("Die andere Fassung zeigt diese Stellen nicht.")
    add("ref", pos, p["data"]["E_dur"])
    clean = [s for s in p["data"]["segs"] if s["src"] == "de"]
    got = [g for g in pairs(p, xs, near=14) if g[1][0].std() > 5]
    box, like = framing(got) if len(got) >= 8 else ((0.0, 0.0, 1.0, 1.0), 0.0)
    cols = colours(got, box, len(xs)) if got and clean else [np.hstack([np.eye(3), np.zeros((3, 1))])] * len(xs)
    out = out or PF.stem(project) + " - Bild ausgebessert.mkv"
    _render(p, line, xs, look, box, cols, out, say)
    return dict(out=out, spans=[(x["a"], x["b"]) for x in line if x["kind"] == "fix"], seconds=sum(x["b"] - x["a"] for x in line if x["kind"] == "fix"), dur=line[-1]["n1"] / float(fps))
