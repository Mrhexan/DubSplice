"""Übersetzte Schilder, Briefe und Tafeln: Die Synchronfassung zeigt sie im Bild, der neue Film mit dem Bild der Referenz nicht mehr. Ihr Text wird abgelesen
und als Forced-Untertitel daneben gelegt."""
import json
import os
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from . import ff, ocr as OC, output as O, texts as TX, translate as TR

LEAST = 2.0             # s: so lange steht der Untertitel mindestens


def _frame(path, t):
    """Ein Bild in Graustufen, 960 breit, oder None"""
    p = subprocess.run([ff.FFMPEG, "-v", "error", "-nostdin", "-ss", f"{max(0.0, t):.3f}", "-i", path, "-map", "0:V:0", "-frames:v", "1", "-vf", "yadif=deint=interlaced,scale=960:720:flags=lanczos,format=gray", "-f", "rawvideo", "pipe:1"],
                       capture_output=True, **ff._POPEN_KW)
    return np.frombuffer(p.stdout, np.uint8).reshape(720, 960) if len(p.stdout) == 960 * 720 else None


def _words(t):
    return set(re.findall(r"\w{2,}", t.lower()))


def new_lines(adj, ref):
    """Zeilen, die nur in der anderen Fassung stehen. Was die Referenz genauso zeigt (Senderlogo, Name auf der Tür), fällt weg."""
    have = [_words(x) for x in ref.split("\n")]
    out = []
    for x in adj.split("\n"):
        w = _words(x)
        if sum(map(len, w)) < 3 or any(h and len(w & h) >= 0.6 * len(w) for h in have):
            continue
        out.append(x)
    return "\n".join(out)


def build(project, out=None, say=lambda f, t="": None):
    """Forced-Untertitel zu einem fertigen Film. Rückgabe: dict(out, n, places) – out ist None, wenn es nichts abzulesen gab"""
    with open(project, encoding="utf-8") as f:
        data = json.load(f)
    j = data["job"]
    en, de = j["en_path"], j["de_path"]
    for p in (en, de):
        if not os.path.isfile(p):
            raise ValueError(f"Diese Quelle ist nicht mehr da, wo sie war: {os.path.basename(p)}")
    if not OC.engine():
        OC.read([], "de")
    ie, ig = ff.probe(en), ff.probe(de)
    if not ie["video"] or not ig["video"]:
        raise ValueError("Dafür brauchen beide Fassungen ein Bild.")
    r = data["ratio"][0] / data["ratio"][1]
    oe, og = (i["audio"][j[k]]["start_time"] - i["start_time"] for i, k in ((ie, "en_track"), (ig, "de_track")))
    done = [0.0, 0.0]

    def read(k, p, i):
        def tell(f):
            done[k] = f
            say(0.75 * min(done), "Schrift im Bild wird gesucht")
        return TX.maps(p, i, tell)
    with ThreadPoolExecutor(2) as ex:
        a, b = ex.submit(read, 0, en, ie), ex.submit(read, 1, de, ig)
        found = TX.find(a.result(), b.result(), data["segs"], r, oe, og)
    lang = j.get("adj_lang") or "de"
    at = lambda t: next(((t + s["d"]) / r + og for s in data["segs"] if s["src"] == "de" and s["a"] <= t < s["b"]), None)
    spots = [(x, (x["a"] + x["b"]) / 2) for x in found]
    spots = [(x, t) for x, t in spots if at(t) is not None]
    with ThreadPoolExecutor(4) as ex:
        say(0.78, "Standbilder werden geholt")
        G, E = list(ex.map(lambda q: _frame(de, at(q[1])), spots)), list(ex.map(lambda q: _frame(en, q[1] + oe), spots))
    ok = [k for k in range(len(spots)) if G[k] is not None and E[k] is not None]
    texts = OC.read([G[k] for k in ok] + [E[k] for k in ok], lang, lambda f: say(0.82 + 0.17 * f, "Text wird erkannt")) if ok else []
    cues = []
    for n, k in enumerate(ok):
        t = new_lines(texts[n], texts[len(ok) + n])
        if t:
            x = spots[k][0]
            cues.append((x["a"], max(x["b"], x["a"] + LEAST), t))
    cues = OC.join(cues)
    if not cues:
        return dict(out=None, n=0, places=len(found))
    out = out or project[:-len(".dubsync.json")] + f".{lang}.schilder.forced.srt"
    lead = 0.0
    film = project[:-len(".dubsync.json")] + ".mkv"
    if os.path.isfile(film):
        i = ff.probe(film)
        lead = (i["audio"][0]["start_time"] if i["audio"] else 0.0) - i["start_time"]
    O.write_srt([(a + lead, b + lead, t) for a, b, t in cues], out)
    say(1.0, "Fertig")
    return dict(out=out, n=len(cues), places=len(found), lang=lang)


def told(r):
    if not r["n"]:
        return "Keine Schilder gefunden, die nur die Synchronfassung übersetzt zeigt." if not r["places"] else f"An {r['places']} Stellen steht andere Schrift im Bild, lesbar war sie nicht. Der Schnittbericht zeigt sie."
    return f"{r['n']} Texte abgelesen ({TR.lang_name(r['lang'])}) und als Forced-Untertitel daneben gelegt. Bitte kurz durchsehen: Vorspann und Namen können dabei sein."
