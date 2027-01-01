"""Untertitel prüfen: Zeiten, Lesbarkeit, Zeichensatz, Sprache, Lücken gegenüber dem gesprochenen Dialog."""
import os
import re

import numpy as np

from . import control as CT, ff, output as O, subsync as SS, translate as TR

FAST = 25.0             # Zeichen je Sekunde, mehr liest kaum jemand mit
HOLE, TALK = 60.0, 25.0         # s: so lange ohne Untertitel, obwohl darin so viel gesprochen wird
BROKEN = re.compile("\u00c3[\u00a4\u00b6\u00bc\u009f\u0178\u201e\u2013\u0153\u00a9\u00a8]|\u00e2\u20ac|\ufffd")
WORDS = {"de": "der die das und ich nicht ist ein sie wir es mit den auf was", "en": "the and you to is that it of what have this for not are was",
         "fr": "le la les et je vous que est pas une dans pour nous ce des", "es": "el los que no una por con para esta pero como muy las yo se",
         "it": "il che non di per una sono con mi ti ma gli della questo ho", "nl": "het een niet dat van ik en je we zijn maar voor met wat"}


def language(cues):
    """Sprache des Textes an häufigen kleinen Wörtern: Kürzel oder None, wenn es nicht klar ist."""
    t = re.findall(r"[^\W\d_]+", " ".join(x[2] for x in cues).lower())
    if len(t) < 60:
        return None
    n = sorted(((sum(w in set(v.split()) for w in t) / len(t), k) for k, v in WORDS.items()), reverse=True)
    return n[0][1] if n[0][0] >= 0.12 and n[0][0] >= 1.4 * n[1][0] else None


def _n(k, one, many):
    return one if k == 1 else many.format(k)


def check(cues, dur=None, voice=None, lang=None, full=True):
    """[dict(level, title, cause, advice, places)], level 1 = ansehen, 0 = gut zu wissen. voice: Sprechwahrscheinlichkeit der Tonspur."""
    out = []

    def add(level, title, cause, advice="", places=()):
        out.append(dict(level=level, title=title, cause=cause, advice=advice, places=[[round(float(a), 1), round(float(b), 1)] for a, b in places][:60]))
    plain = [re.sub(r"<[^>]+>|\{[^}]+\}", "", c[2]).strip() for c in cues]
    bad = [c[:2] for c, t in zip(cues, plain) if BROKEN.search(t)]
    if bad:
        add(1, "Umlaute oder Sonderzeichen sind kaputt", "Der Text wurde einmal mit dem falschen Zeichensatz gelesen.", "Eine andere Untertitel-Datei besorgen oder diese als UTF-8 neu speichern.", bad)
    got = language(cues)
    if got and lang in WORDS and got != lang:
        add(1, f"Der Text ist {TR.lang_name(got)}, angegeben ist {TR.lang_name(lang)}", "Die Sprachangabe der Spur stimmt nicht.", "Sprache beim Schreiben richtig eintragen.")
    if dur:
        late = [c[:2] for c in cues if c[0] > dur + 1]
        if late:
            add(1, _n(len(late), "Ein Untertitel liegt", "{} Untertitel liegen") + " hinter dem Ende des Films", "Sie gehören wohl zu einer längeren Fassung oder laufen zu langsam.", "Untertitel am Film ausrichten.", late)
    order = sorted(range(len(cues)), key=lambda i: cues[i][0])
    over = [(cues[j][0], cues[i][1]) for i, j in zip(order, order[1:]) if cues[i][1] - cues[j][0] > 0.15 and abs(cues[i][0] - cues[j][0]) > 0.05]
    if len(over) >= 3:
        add(0, f"{len(over)} Untertitel überlappen sich", "Der nächste erscheint, bevor der vorige verschwindet.", "", over)
    fast = [c[:2] for c, t in zip(cues, plain) if len(t) > 20 and len(t) / max(0.05, c[1] - c[0]) > FAST]
    if len(fast) > max(3, 0.05 * len(cues)):
        add(0, f"{len(fast)} Untertitel stehen sehr kurz", f"Mehr als {FAST:.0f} Zeichen je Sekunde liest kaum jemand mit.", "", fast)
    if voice is not None and full and len(cues) >= 20:
        on = np.asarray(voice) > 0.5
        n = int(len(on) / CT.HZ)
        talk = np.array([on[int(i * CT.HZ):int((i + 1) * CT.HZ)].mean() for i in range(n)]) if n else np.zeros(0)
        text = np.zeros(n, bool)
        for a, b, *_ in cues:
            text[max(0, int(a - 2)):max(0, int(b + 3))] = True
        holes, i = [], 0
        while i < n:
            if text[i]:
                i += 1
                continue
            j = i
            while j < n and not text[j]:
                j += 1
            if j - i >= HOLE and talk[i:j].sum() >= TALK:
                holes.append((i, j))
            i = j
        if holes:
            add(1, _n(len(holes), "An einer Stelle", "An {} Stellen") + " fehlen Untertitel über längere Zeit", "Dort wird gesprochen, aber es steht nichts da.", "Vielleicht gehören die Untertitel zu einer gekürzten Fassung.", holes)
        fit = SS.align(cues, voice, CT.HZ)
        if fit and fit["sure"] and SS.words(fit) != "Die Untertitel passen zum Film.":
            add(1, SS.words(fit).rstrip("."), "Sie gehören zu einer anderen Fassung oder Bildrate.", "Im Browser unter „Prüfen und vergleichen“ am Film ausrichten.")
    return out


def tracks(info):
    """Prüfbare Untertitel einer Datei: Text, höchstens sechs."""
    return [s for s in info["subs"] if s["text"] and s["codec"] != "dvb_teletext"][:6]


def extract(path, subs, folder):
    """Alle Text-Untertitel in einem Durchgang lesen: {rel: Zeilen}"""
    if not subs:
        return {}
    ff.run([ff.FFMPEG, "-v", "error", "-nostdin", "-y", "-i", path, *(x for s in subs for x in ("-map", f"0:s:{s['rel']}", "-c:s", "srt", os.path.join(folder, f"u{s['rel']}.srt")))], check=False)
    out = {}
    for s in subs:
        p = os.path.join(folder, f"u{s['rel']}.srt")
        if os.path.isfile(p):
            out[s["rel"]] = O.parse_srt(O.read_text_file(p))
    return out


def fit_files(film, paths, rel=0, progress=lambda f, t="": None):
    """Untertitel-Dateien am Sprechrhythmus des Films ausrichten. Rückgabe: [dict(name, text, out, items, score)], out = berichtigte Datei oder ''."""
    a = ff.probe(film)["audio"]
    if not a:
        raise RuntimeError("Diese Datei hat keinen Ton.")
    progress(0.02, "Der Ton wird gelesen")
    v = CT.voice(ff.read_all_mono(film, rel, 8000, expected_dur=a[rel]["duration"], progress=lambda f: progress(0.02 + 0.8 * f, "Der Ton wird gelesen")))
    if v is None:
        raise RuntimeError("Dafür wird die Spracherkennung (faster-whisper) gebraucht.")
    out = []
    for n, p in enumerate(paths):
        progress(0.85 + 0.15 * n / len(paths), "Untertitel werden verglichen")
        cues = O.parse_srt(O.read_text_file(p))
        fit = SS.align(cues, v, CT.HZ)
        fit = SS.align_cut(cues, v, CT.HZ, fit) or fit
        r = dict(path=p, name=os.path.basename(p), text=SS.words(fit), out="", score=fit["score"] if fit and fit["sure"] else None, now=fit["now"] if fit else None)
        fixed = cues
        if fit and fit["sure"] and r["text"] != "Die Untertitel passen zum Film.":
            fixed = SS.corrected(cues, fit)
            r["out"] = os.path.splitext(p)[0] + ".synchron.srt"
            O.write_srt(fixed, r["out"])
        r["items"] = check(fixed, a[rel]["duration"], v if fit and fit["sure"] else None)
        out.append(r)
    progress(1.0, "Fertig")
    return out
