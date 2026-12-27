"""Untertitel ohne Neukodieren auf eine andere Zeitachse legen, und Untertitel-Dateien am Sprechrhythmus ausrichten.

Bild-Untertitel (Blu-ray, DVD) bestehen aus Paketen mit Zeitstempel. Es genügt, die Stempel umzurechnen und Pakete aus Szenen wegzulassen, die
es im Zielfilm nicht gibt. Text-Untertitel unbekannter Herkunft passen oft nicht zum Film: Wann gesprochen wird, verrät Versatz und Tempo."""
import numpy as np

from . import ff

IMAGE = {"hdmv_pgs_subtitle": "Blu-ray", "dvd_subtitle": "DVD", "dvb_subtitle": "DVB"}
HZ = 10
TEMPI = (1.0, 25 / (24000 / 1001), (24000 / 1001) / 25, 25 / 24, 24 / 25, 1001 / 1000, 1000 / 1001)


def spans(segs, ratio, off):
    """Stücke der anzupassenden Fassung als [(von, bis, Versatz)] in ihrer Dateizeit, geordnet. Neue Zeit = (alte − off) · ratio − Versatz."""
    r = float(ratio)
    out = []
    for s in sorted((s for s in segs if s["src"] == "de" and not s.get("room")), key=lambda s: s["a"] + s["d"]):
        a, b = (s["a"] + s["d"]) / r + off, (s["b"] + s["d"]) / r + off
        if out and abs(out[-1][2] - s["d"]) < 0.04 and a - out[-1][1] < 0.3:        # Zehntelbilder sind bei Untertiteln egal
            out[-1][1] = max(out[-1][1], b)
        elif b - a > 0.2:
            out.append([a, b, s["d"]])
    return [tuple(x) for x in out]


def move_images(path, rel, codec, segs, ratio, off, out, raw=False):
    """Bild-Untertitel-Spur auf die Zeitachse des Zielfilms umschreiben (MKS). raw: eigene Untertitel-Datei, deren Zeiten unverändert gelten
    (ffmpeg zöge sonst die Zeit des ersten Untertitels ab). Rückgabe: (Pakete vorher, Pakete nachher)."""
    sp = spans(segs, ratio, off)
    if not sp:
        return 0, 0
    r = float(ratio)
    # Was nach dem Ende eines Stücks kommt, fällt weg. Ausnahme bei Blu-ray: Das kleine Paket, das den Text löscht, rückt ans Ende des Stücks
    where, keep, last = "0", [], None
    for a, b, d in sp:
        new = f"((clip(PTS*TB,{a:.4f},{b:.4f})-{off:.6f})*{r:.9f}-{d:.6f})/TB"
        where = new if last is None else f"if(lt(PTS*TB,{a:.4f}),{where},{new})"
        keep.append(f"between(pts*tb,{a - 0.02:.4f},{b:.4f})")
        last = b
    alive = "+".join(keep)
    if codec == "hdmv_pgs_subtitle":
        alive += "+lt(size,80)"
    ff.run([ff.FFMPEG, "-v", "error", "-nostdin", "-y", *(["-copyts"] if raw else []), "-i", path, "-map", f"0:s:{rel}", "-c", "copy", "-bsf:s", f"noise=drop='not({alive})':amount=0,setts=ts='{where}'",
            "-default_mode", "infer_no_subs", "-f", "matroska", out])
    count = lambda p, k: ff.run([ff.FFPROBE, "-v", "error", "-select_streams", f"s:{k}", "-count_packets", "-show_entries", "stream=nb_read_packets", "-of", "csv=p=0", p]).stdout.strip(", \n")
    n = [int(x) if x.isdigit() else 0 for x in (count(path, rel), count(out, 0))]
    return n[0], n[1]


def move_chapters(chapters, segs, ratio, off):
    """Kapitel der anzupassenden Fassung auf den Zielfilm übertragen: [(Zeit, Titel)]. Kapitel in fehlenden Szenen rücken an die nächste Stelle."""
    sp = sorted(spans(segs, ratio, off))
    out = []
    for c in chapters:
        t = c["start"]
        s = next((x for x in sp if x[0] - 0.05 <= t < x[1]), None) or next((x for x in sp if x[0] > t), None)
        if s is None:
            continue
        new = max(0.0, (max(t, s[0]) - off) * float(ratio) - s[2])
        if all(abs(new - x) > 2.0 for x, _ in out):
            out.append((new, c["title"]))
    return sorted(out)


def same_chapters(a, b, tol=2.0):
    """Wie viele der Zeiten aus a gibt es auch in b?"""
    b = np.asarray(b, float)
    return sum(1 for t in a if len(b) and np.abs(b - t).min() <= tol)


# ---------------------------------------------------------------------------- Text am Sprechrhythmus ausrichten
def _track(cues, n, tempo=1.0):
    x = np.zeros(n, np.float32)
    for a, b, *_ in cues:
        x[max(0, int(a * tempo * HZ)):max(0, int(min(b, a + 6) * tempo * HZ) + 1)] = 1
    return x


def align(cues, voice, voice_hz, reach=120.0):
    """Passen die Untertitel zum Film? voice: Sprechwahrscheinlichkeit seiner Tonspur. Rückgabe: dict(shift, tempo, score, now, sure): neue Zeit =
    alte · tempo + shift; score und now sind die Übereinstimmung mit und ohne Korrektur (−1 bis 1)."""
    k = max(1, int(round(voice_hz / HZ)))
    n = int(len(voice) / voice_hz * HZ)
    v = (np.asarray(voice)[np.minimum((np.arange(n) * voice_hz / HZ).astype(int) + k // 2, len(voice) - 1)] > 0.5).astype(np.float32)
    if n < 600 or len(cues) < 10 or v.std() < 0.05:
        return None
    v0 = v - v.mean()
    N = 1 << int(np.ceil(np.log2(2 * n)))
    FV = np.fft.rfft(v0, N)
    m = int(reach * HZ)
    best, now, rest = None, 0.0, []
    for tempo in TEMPI:
        x = _track(cues, n, tempo)
        if x.std() < 0.05:
            continue
        x0 = x - x.mean()
        c = np.fft.irfft(FV * np.conj(np.fft.rfft(x0, N)), N) / (n * v.std() * x.std())
        c = np.concatenate([c[-m:], c[:m + 1]])
        i = int(c.argmax())
        far = np.delete(c, slice(max(0, i - 30), i + 31))
        rest.append((float(c[i]), tempo, (i - m) / HZ, float(far.max())))
        if tempo == 1.0:
            now = float(c[m - 3:m + 4].max())
    if not rest:
        return None
    best = max(rest)
    second = max(max(r[3] for r in rest), max((r[0] for r in rest if abs(r[1] - best[1]) > 0.002), default=0.0))
    if best[1] == 1.0 and abs(best[2]) <= 0.6 and now >= best[0] - 0.02:             # so kleine Unterschiede sind Geschmackssache
        best = (best[0], 1.0, 0.0, best[3])
    return dict(shift=round(best[2], 1), tempo=best[1], score=round(best[0], 3), now=round(now, 3), sure=best[0] >= 0.25 and best[0] >= second + 0.08)


JUMP, PART = 14.0, 20        # so viele Sekunden mehr Übereinstimmung muss ein Sprung bringen; so viele Zeilen braucht ein Abschnitt


def pieces(cues, voice, voice_hz, tempo=1.0, reach=300.0):
    """Untertitel zu einem anderen Schnitt: Versatz abschnittsweise bestimmen. Rückgabe: [(erste Zeile, Versatz)], ein Eintrag heißt: kein Sprung.

    Für jede Zeile und jeden Versatz zählt, wie viel dort gesprochen wird, und dagegen, wie viel in der Pause davor. Der beste Weg durch alle
    Zeilen darf den Versatz wechseln, jeder Wechsel kostet aber JUMP."""
    k = voice_hz / HZ
    n = int(len(voice) / k)
    v = (np.asarray(voice)[np.minimum((np.arange(n) * k + k / 2).astype(int), len(voice) - 1)] > 0.5).astype(np.float32) * 2 - 1
    c = np.concatenate([[0.0], np.cumsum(v)])
    m = int(reach * HZ)
    lags = np.arange(-m, m + 1)

    def talk(a, b):                             # Summe der Sprechwerte zwischen a und b für jeden Versatz
        i, j = np.clip(np.round(a * HZ).astype(int) + lags, 0, n), np.clip(np.round(b * HZ).astype(int) + lags, 0, n)
        return (c[j] - c[i]) / HZ
    score, back = np.zeros(len(lags), np.float32), np.zeros((len(cues), 1), np.int32)
    stay = np.ones((len(cues), len(lags)), bool)
    end = 0.0
    for i, (a, b, *_) in enumerate(cues):
        a, b = a * tempo, min(b, a + 6) * tempo
        top = int(score.argmax())
        back[i, 0] = top
        jump = score[top] - JUMP
        stay[i] = score >= jump
        score = np.maximum(score, jump) + talk(np.float64(a), np.float64(b)).astype(np.float32)
        gap = max(end, a - 4)
        if a - gap > 0.2:
            score -= talk(np.float64(gap), np.float64(a)).astype(np.float32)
        end = max(end, b)
    s, way = int(score.argmax()), []
    for i in range(len(cues) - 1, -1, -1):
        way.append(s)
        if not stay[i, s]:
            s = int(back[i, 0])
    way = way[::-1]
    out = [(0, way[0])]
    for i, s in enumerate(way):
        if abs(s - out[-1][1]) > 2:
            out.append((i, s))
    keep = [x for x, y in zip(out, [i for i, _ in out[1:]] + [len(cues)]) if y - x[0] >= PART]         # kurze Abschnitte sind Zufall
    return [(0 if j == 0 else i, round(lags[s] / HZ, 1)) for j, (i, s) in enumerate(keep)] or [(0, round(float(lags[out[0][1]]) / HZ, 1))]


def _agree(cues, voice, voice_hz):
    """Übereinstimmung fertiger Untertitel mit der Sprache, −1 bis 1"""
    k = voice_hz / HZ
    n = int(len(voice) / k)
    v = (np.asarray(voice)[np.minimum((np.arange(n) * k + k / 2).astype(int), len(voice) - 1)] > 0.5).astype(np.float32)
    x = _track(cues, n)
    return float(np.corrcoef(v, x)[0, 1]) if v.std() > 0 and x.std() > 0 else 0.0


def align_cut(cues, voice, voice_hz, fit=None):
    """Wie align, aber mit Sprüngen in der Mitte. Rückgabe wie align mit parts=[(erste Zeile, Versatz)], oder None, wenn Sprünge nichts bringen."""
    if len(cues) < 2 * PART:
        return None
    base = _agree(corrected(cues, fit), voice, voice_hz) if fit and fit["sure"] else 0.0
    best = None
    for tempo in (fit["tempo"],) if fit and fit["sure"] else TEMPI[:5]:
        p = pieces(cues, voice, voice_hz, tempo)
        f = dict(tempo=tempo, shift=p[0][1], parts=p, now=fit["now"] if fit else 0.0, sure=True)
        f["score"] = round(_agree(corrected(cues, f), voice, voice_hz), 3)
        if best is None or f["score"] > best["score"]:
            best = f
    return best if len(best["parts"]) > 1 and best["score"] >= max(0.45, base + 0.05) else None


def corrected(cues, fit):
    if fit.get("parts"):
        out, p = [], fit["parts"]
        for (i, s), j in zip(p, [x for x, _ in p[1:]] + [len(cues)]):
            for a, b, *rest in cues[i:j]:
                a, b = a * fit["tempo"] + s, b * fit["tempo"] + s
                if out and a < out[-1][0]:                  # gehört zu einer Szene, die es im Film nicht gibt
                    continue
                if b > 0:
                    out.append((max(0.0, a), b, *rest))
        return [(a, min(b, max(a + 0.3, z[0])) if z else b, *rest) for (a, b, *rest), z in zip(out, out[1:] + [None])]
    return [(max(0.0, a * fit["tempo"] + fit["shift"]), b * fit["tempo"] + fit["shift"], *rest) for a, b, *rest in cues if b * fit["tempo"] + fit["shift"] > 0]


def words(fit):
    """Ergebnis als Satz."""
    if fit is None:
        return "Zu wenig Sprache oder Untertitel für einen Vergleich."
    if not fit["sure"]:
        return "Die Untertitel passen nicht erkennbar zum Film."
    if fit.get("parts"):
        return f"Die Untertitel gehören zu einem anderen Schnitt: {len(fit['parts'])} Abschnitte mit eigenem Versatz (" + ", ".join(f"{s:+.1f} s".replace(".", ",") for _, s in fit["parts"][:6]) + ")."
    if abs(fit["shift"]) < 0.35 and fit["tempo"] == 1.0:
        return "Die Untertitel passen zum Film."
    t = f"Die Untertitel lagen {abs(fit['shift']):.1f} s zu {'früh' if fit['shift'] > 0 else 'spät'}".replace(".", ",") if abs(fit["shift"]) >= 0.35 else "Die Untertitel liefen"
    return t + (f" und {abs(fit['tempo'] - 1) * 100:.1f} % zu {'schnell' if fit['tempo'] > 1 else 'langsam'}".replace(".", ",") if fit["tempo"] != 1.0 else "") + "."
