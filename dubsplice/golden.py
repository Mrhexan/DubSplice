"""Fertige Filme nachrechnen: Kommt mit dieser Programmfassung noch dieselbe Schnittliste heraus?

Grundlage sind die Projektdateien (*.dubsplice.json) neben den Filmen. Ihre Schnittliste gilt als richtig, denn sie wurde kontrolliert und benutzt.
Gerechnet wird nur die Analyse, geschrieben wird nichts. Nebenbei zeigt sich, ob „Sicherheit: hoch“ wirklich öfter stimmt als „niedrig“."""
import json
import os
import tempfile

import numpy as np

from . import ff, projectfile as PF, report as RP, store as ST

STEP, NEAR = 0.25, 0.045            # Raster (s); so weit darf der Versatz abweichen, etwa ein Bild
MEMO = "dubsplice-nachgerechnet.json"


class _Stop(Exception):
    pass


def analyse(job, log=lambda m: None, progress=None):
    """Nur die Analyse eines Auftrags: (Schnittliste, Messungen, gefüllte Tonlücken [(von, bis)])"""
    from .pipeline import run_job
    got = {}

    def grab(d):
        got.update(segs=[dict(s) for s in d["segs"]], plan=d["res"]["plan"], spans=(d["res"].get("lost") or {}).get("spans") or [])
        raise _Stop()
    try:
        run_job(job, log, progress or (lambda d: None), ask=lambda q: True, review=grab)
    except _Stop:
        pass
    if not got:
        raise RuntimeError("Die Analyse lief nicht bis zur Schnittliste.")
    return got["segs"], got["plan"], got["spans"]


def grid(segs, dur):
    """(Herkunft, Versatz) im Raster"""
    n = int(dur / STEP)
    src, d = np.zeros(n, np.int8), np.zeros(n)
    for s in segs:
        i, j = int(round(s["a"] / STEP)), int(round(s["b"] / STEP))
        src[i:j] = {"de": 1, "en": 2}.get(s["src"], 3)
        d[i:j] = s.get("d", 0.0) if s["src"] == "de" else 0.0
    return src, d


def moved(d, t, spans):
    """Versatz einer früheren Analyse umrechnen, die den Ton noch ohne gefüllte Lücken (spans) gezählt hat."""
    if not len(spans):
        return d
    a, n = np.array([x for x, _ in spans]), np.array([y - x for x, y in spans])
    before = np.concatenate([[0.0], np.cumsum(n)])
    return d + before[np.searchsorted(a - before[:-1], t + d, "right")]


def compare(old, new, dur, spans=()):
    """dict(share=Anteil gleich, places=[(von, bis, wie weit daneben)]) – gleich heißt: dieselbe Quelle und derselbe Versatz auf ein Bild genau."""
    (a, x), (b, y) = grid(old, dur), grid(new, dur)
    x = np.where(a == 1, moved(x, np.arange(len(x)) * STEP, spans), 0.0)
    ok = (a == b) & (np.abs(x - y) <= NEAR)
    z = np.flatnonzero(np.diff(np.concatenate([[0], (~ok).astype(int), [0]])))
    how = lambda i, j: f"{1000 * float(np.median(np.abs(x[i:j] - y[i:j]))):.0f} ms" if (a[i:j] == b[i:j]).mean() > 0.5 else "andere Quelle"
    return dict(share=float(ok.mean()) if len(ok) else 1.0, ok=ok, places=[(i * STEP, j * STEP, how(i, j)) for i, j in zip(z[::2], z[1::2]) if (j - i) * STEP >= 1.0])


def sure(segs, plan, ok, tally):
    """Zu jeder Angabe der Sicherheit zählen: Sekunden insgesamt und Sekunden, die stimmen."""
    for s in segs:
        word = RP._conf(s, plan)[0].split(" ")[0]
        if word in ("hoch", "mittel", "niedrig"):
            w = ok[int(round(s["a"] / STEP)):int(round(s["b"] / STEP))]
            t = tally.setdefault(word, [0.0, 0.0])
            t[0] += len(w) * STEP
            t[1] += float(w.sum()) * STEP


def projects(place):
    if os.path.isfile(place):
        return [place]
    return sorted(os.path.join(d, f) for d, _, fs in os.walk(place) for f in fs if PF.is_project(f) and "_tmp" not in d)


def redo(path, progress=None):
    """Ein Projekt nachrechnen: dict(got=wie compare, segs, plan)"""
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    with tempfile.TemporaryDirectory(prefix="dubsplice_") as td:
        job = ST.job_from(data["job"], out_dir=td, project_file="", review=True, previews=False, save_project=False, debug=False, shift_ms=0.0, film_folder=False,
                          de2_path="", de_more=(), subs_mode="none", adj_subs_mode="none", adj_subs_more=(), clip=(), deepl_key="")
        for q in (job.en_path, job.de_path):
            if not os.path.exists(q):
                raise RuntimeError(f"Die Quelle {os.path.basename(q)} liegt nicht mehr dort.")
        segs, plan, spans = analyse(job, progress=progress)
    r = compare(data["segs"], segs, data["E_dur"], () if data.get("patched") else spans)
    fit = _fits(job, data, segs) if r["share"] < 0.999 and not spans and not data.get("patched") else None        # bei reparierten Bändern zählen die Zeiten verschieden
    return dict(got=r, segs=segs, plan=plan, fit=fit)


def _fits(job, data, segs):
    """(Güte der gespeicherten, Güte der neuen Schnittliste) an den gemeinsamen Geräuschen, oder None. Anders heißt nicht schlechter."""
    from fractions import Fraction
    from . import refine as RF, remeasure as RM
    try:
        ea, da = ff.probe(job.en_path)["audio"][job.en_track], ff.probe(job.de_path)["audio"][job.de_track]
        sound = (ff.read_all_mono(job.en_path, ea["rel"], RM.SR, RF.en_pre(job)), ff.read_all_mono(job.de_path, da["rel"], RM.SR, RF.de_pre(job, Fraction(*data["ratio"]), da)))
        return tuple(round(x, 5) for x in RM.score((data["segs"], segs), sound))
    except (OSError, RuntimeError, ValueError, KeyError, IndexError, TypeError) as e:
        ff.dbg(f"[Nachrechnen] Güte nicht messbar: {e}")
        return None


def run(place, say=lambda t: None):
    """Alle Projekte eines Ordners nachrechnen. Rückgabe: Zeilen."""
    files = projects(place)
    if not files:
        return ["Hier liegen keine Projektdateien (*.dubsplice.json)."]
    memo = PF.memo(place if os.path.isdir(place) else os.path.dirname(place), MEMO)
    try:
        with open(memo, encoding="utf-8") as f:
            was = json.load(f)
    except (OSError, ValueError):
        was = {}
    out, tally, now = [], {}, {}
    for n, p in enumerate(files, 1):
        name = PF.stem(os.path.basename(p))
        say(f"[{n}/{len(files)}] {name}")
        try:
            d = redo(p)
        except (RuntimeError, ValueError, KeyError, OSError, TypeError) as e:
            out.append(f"   –     {name}: nicht nachgerechnet ({str(e).splitlines()[0][:140]})")
            continue
        r = d["got"]
        sure(d["segs"], d["plan"], r["ok"], tally)
        now[name] = round(100 * r["share"], 2)
        o = was.get(name)
        out.append(f"{100 * r['share']:6.2f} %  {name}" + (f"  (zuletzt {o:.2f} %)" if o is not None and abs(o - now[name]) >= 0.01 else "")
                   + (": anders bei " + ", ".join(f"{ff.fmt_time(a, ms=False)} ({b - a:.0f} s, {w})" for a, b, w in r["places"][:8]) + (f" und {len(r['places']) - 8} weiteren" if len(r["places"]) > 8 else "") if r["places"] else ""))
        if o is not None and now[name] < o - 0.5:
            out.append(f"         Schlechter als beim letzten Mal: {name}")
    if tally:
        out.append("Wie oft stimmte die angegebene Sicherheit?")
        out += [f"  {w}: {100 * tally[w][1] / max(1e-9, tally[w][0]):.1f} % von {tally[w][0] / 60:.0f} min" for w in ("hoch", "mittel", "niedrig") if w in tally]
    if now:
        try:
            with open(memo, "w", encoding="utf-8") as f:
                json.dump({**was, **now}, f, ensure_ascii=False, indent=1)
        except OSError as e:
            out.append(f"Das Ergebnis ließ sich nicht merken: {e.strerror}")
    return out
