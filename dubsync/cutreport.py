"""Schnittbericht: Was fehlt in der anzupassenden Fassung, was hat sie zusätzlich? Eine Seite mit Standbild, Zeit und Länge, aus der Projektdatei."""
import base64
import html
import json
import os
import subprocess
from concurrent.futures import ThreadPoolExecutor

from . import ff, texts as TX, translate as TR

LEAST = 1.5             # s: kürzere Unterschiede sind meist nur ungenaue Schnittstellen


def _still(path, t, w=320):
    if not path or t < 0:
        return ""
    p = subprocess.run([ff.FFMPEG, "-v", "error", "-nostdin", "-ss", f"{t:.2f}", "-i", path, "-map", "0:V:0", "-frames:v", "1", "-vf", f"yadif=deint=interlaced,scale={w}:-2", "-f", "image2pipe", "-c:v", "mjpeg", "-q:v", "5", "pipe:1"],
                       capture_output=True, check=False, timeout=90, **ff._POPEN_KW)
    return base64.b64encode(p.stdout).decode() if p.stdout else ""


def pieces(data):
    """(fehlt, zusätzlich): [(von, bis)] in Zeit der Referenz und in Zeit der anzupassenden Spur (schon im Tempo der Referenz)"""
    gone = []
    for s in data["segs"]:
        if s["src"] == "en" and not s.get("glitch") and not s.get("alt") or s.get("alt"):
            if gone and s["a"] - gone[-1][1] < 0.5:
                gone[-1][1] = s["b"]
            else:
                gone.append([s["a"], s["b"]])
    used = sorted((s["a"] + s["d"], s["b"] + s["d"]) for s in data["segs"] if s["src"] == "de" and not s.get("room"))
    extra, pos = [], 0.0
    for a, b in used:
        if a - pos >= LEAST:
            extra.append((pos, a))
        pos = max(pos, b)
    if data["G_dur"] - pos >= LEAST:
        extra.append((pos, data["G_dur"]))
    return [(a, b) for a, b in gone if b - a >= LEAST], extra


def where_in_ref(data, g):
    """Zu welcher Zeit der Referenz gehört eine zusätzliche Szene ungefähr?"""
    before = [s for s in data["segs"] if s["src"] == "de" and s["b"] + s["d"] <= g + 0.6]
    return max(before, key=lambda s: s["b"] + s["d"])["b"] if before else 0.0


def build(project, out=None, progress=lambda f, t="": None, find_texts=False):
    """Bericht (HTML) neben das Projekt legen. find_texts: auch abweichende Schrift im Bild suchen (liest beide Filme ganz). Rückgabe: dict(report, missing, extra, texts)"""
    with open(project, encoding="utf-8") as f:
        data = json.load(f)
    j = data["job"]
    en, de = j["en_path"], j["de_path"]
    for p in (en, de):
        if not os.path.isfile(p):
            raise RuntimeError(f"Die Quelle {os.path.basename(p)} liegt nicht mehr dort.")
    ie, ig = ff.probe(en), ff.probe(de)
    r = data["ratio"][0] / data["ratio"][1]
    oe = ie["audio"][j["en_track"]]["start_time"] - ie["start_time"]
    og = ig["audio"][j["de_track"]]["start_time"] - ig["start_time"]
    ve, vg = en if ie["video"] else "", de if ig["video"] else ""
    ref, adj = TR.lang_name(j.get("ref_lang", "en")), TR.lang_name(j.get("adj_lang", "de"))
    gone, extra = pieces(data)
    found = []
    if find_texts and ve and vg and not data.get("patched"):
        done = [0.0, 0.0]

        def read(k, p, i):
            def say(f):
                done[k] = f
                progress(0.7 * min(done), "Schrift im Bild wird gesucht")
            return TX.maps(p, i, say)
        with ThreadPoolExecutor(2) as ex:
            a, b = ex.submit(read, 0, en, ie), ex.submit(read, 1, de, ig)
            found = TX.find(a.result(), b.result(), data["segs"], r, oe, og)
    at_g = lambda t: next(((t + s["d"]) / r + og for s in data["segs"] if s["src"] == "de" and s["a"] <= t < s["b"]), -1)
    jobs = [(ve, a + (b - a) * k + oe) for a, b in gone for k in ((0.5,) if b - a < 6 else (0.15, 0.5, 0.85))] + [(vg, (a + (b - a) * k) / r + og) for a, b in extra for k in ((0.5,) if b - a < 6 else (0.15, 0.5, 0.85))]
    jobs += [x for t in found for m in [(t["a"] + t["b"]) / 2] for x in ((ve, m + oe), (vg, at_g(m)))]
    pics, n = [], 0
    with ThreadPoolExecutor(6) as ex:
        for p in ex.map(lambda x: _still(*x), jobs):
            n += 1
            pics.append(f"<img src='data:image/jpeg;base64,{p}' alt=''>" if p else "")
            progress(0.7 + 0.3 * n / max(1, len(jobs)), "Standbilder werden geholt")
            if ff.CANCEL.is_set():
                raise ff.Cancelled()
    take, e, T = iter(pics), html.escape, lambda t: ff.fmt_time(t, ms=False)
    span = lambda x: T(sum(b - a for a, b in x))

    def rows(xs, line):
        return "".join(f"<li><h3>{line(a, b)}</h3><div class='p'>{''.join(next(take) for _ in range(1 if b - a < 6 else 3))}</div></li>" for a, b in xs)
    long = lambda a, b: f"{b - a:.0f} s" if b - a < 90 else f"{T(b - a)} min"
    body = (f"<h2>In der Fassung {e(adj)} fehlen {len(gone)} Szenen, zusammen {span(gone)}</h2><ol>" + rows(gone, lambda a, b: f"{T(a)} bis {T(b)}, {long(a, b)}") + "</ol>" if gone else f"<h2>In der Fassung {e(adj)} fehlt nichts</h2>")
    body += (f"<h2>Nur in der Fassung {e(adj)}: {len(extra)} Stellen, zusammen {span(extra)}</h2><p>Zusätzliche Szenen, anderer Vorspann oder Werbung. Die Zeit in Klammern gilt für ihre eigene Datei.</p><ol>"
             + rows(extra, lambda a, b: f"nach {T(where_in_ref(data, a))} der Referenz, {long(a, b)} ({T(a / r + og)})") + "</ol>" if extra else "")
    if find_texts:
        body += f"<h2>Abweichende Schrift im Bild: {len(found)} Stellen</h2><p>Links {e(ref)}, rechts {e(adj)}. Übersetzte Tafeln oder fest eingebrannte Untertitel, die im neuen Film fehlen. Gelesen wird der Text nicht, einzelne Fehlalarme sind möglich.</p><ol>" + "".join(
            f"<li><h3>{T(t['a'])}, {t['b'] - t['a']:.0f} s{', unten im Bild: vielleicht Untertitel' if t['where'] == 'unten' and t['kind'] == 'fehlt' else ''}</h3><div class='p'>{next(take)}{next(take)}</div></li>" for t in found) + "</ol>"
    out = out or project.removesuffix(".dubsync.json") + "_Schnittbericht.html"
    with open(out, "w", encoding="utf-8") as f:
        f.write(f"<!DOCTYPE html><html lang='de'><meta charset='utf-8'><title>Schnittbericht: {e(os.path.basename(en))}</title><style>body{{font-family:Segoe UI,Avenir Next,Arial,sans-serif;margin:2em auto;max-width:66em;padding:0 1em;"
                f"color:#222;line-height:1.5}}h3{{font-size:1em;margin:1.2em 0 .4em}}.p{{display:flex;flex-wrap:wrap;gap:.5em}}img{{width:20em;max-width:100%;height:auto;border-radius:3px}}ol{{padding-left:1.5em}}</style><h1>Schnittbericht</h1>"
                f"<p>Referenz ({e(ref)}): {e(os.path.basename(en))}, {T(data['E_dur'])}<br>Verglichen ({e(adj)}): {e(os.path.basename(de))}, {T(data['G_dur'])} im Tempo der Referenz</p>{body}</html>")
    progress(1.0, "Fertig")
    return dict(report=out, missing=gone, extra=extra, texts=found)
