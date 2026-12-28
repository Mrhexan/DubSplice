"""Einem fertigen Film an einzelnen Stellen den Originalton geben, ohne ihn neu zu analysieren: Die gespeicherte Schnittliste wird geändert und neu geschrieben."""
import json
import os

import numpy as np

from . import cutout as CO, edits as ED, projectfile as PF, store as ST, tidyname as TN

SIDE = 0.25             # s: so viel davor und danach, damit kein Wort angeschnitten wird


def project_of(path):
    """(Projektdatei, Beginn) zu einem fertigen Film: aus dem Verlauf oder daneben. None, wenn es keine gibt."""
    norm = lambda p: os.path.normcase(os.path.abspath(p))
    for e in ST.history():
        if norm(e["output"]) == norm(path) and e["has_project"]:
            return e["project"], float(e.get("start") or 0.0)
    p = PF.beside(os.path.splitext(path)[0])
    return (p, 0.0) if os.path.isfile(p) else None


def carry(project, segs, G_dur=None):
    """Eigene Änderungen (Originalton an einer Stelle) aus einem Projekt mit anderer Referenz übernehmen. Brücke ist die Zeit in der Synchronfassung.
    Rückgabe: (Schnittliste, Zahl der übernommenen)"""
    with open(project, encoding="utf-8") as f:
        old = json.load(f)["segs"]
    n = 0
    for i, s in enumerate(old):
        if s["src"] != "en" or not s.get("edited_src"):
            continue
        near = next((x for x in [*reversed(old[:i]), *old[i + 1:]] if x["src"] == "de"), None)
        if near is None:
            continue
        g = s["a"] + near["d"], s["b"] + near["d"]
        hit = next((x for x in segs if x["src"] == "de" and x["a"] <= g[0] - x["d"] < x["b"]), None)
        if hit is None:
            continue
        a, b = g[0] - hit["d"], min(hit["b"], g[1] - hit["d"])
        if b - a > 0.2:
            segs = ED.set_range(segs, a, b, "en", G_dur=G_dur)
            n += 1
    return segs, n


def with_ref(project, ref):
    """Auftrag: derselbe Ton, dieselben Einstellungen und eigenen Änderungen, aber eine andere Referenz (etwa Blu-ray statt DVD)."""
    from . import ff, translate as TR
    with open(project, encoding="utf-8") as f:
        j = json.load(f)["job"]
    if not os.path.exists(j["de_path"]):
        raise ValueError("Die Synchronfassung ist nicht mehr da, wo sie war: " + os.path.basename(j["de_path"]))
    info = ff.probe(ref)
    if not info["audio"] or not info["video"]:
        raise ValueError("Die neue Referenz braucht Bild und Ton.")
    k = next((a["rel"] for a in info["audio"] if TR.lang_from_tag(a["lang"]) == j.get("ref_lang", "en")), 0)
    stem = PF.stem(os.path.basename(project))
    return ST.job_from(j, en_path=os.path.abspath(ref), en_track=k, video_path="", project_file="", carry=os.path.abspath(project), out_dir=os.path.dirname(os.path.abspath(project)), out_name=stem + " (neue Referenz)", tracks=(), subs_mode="none", film_folder=False)


def scene_of(segs, t):
    """Stücke der Synchronfassung um t, die zusammen eine Szene sind: nahtlos und mit fast demselben Versatz. Leer, wenn dort keine läuft"""
    k = next((i for i, s in enumerate(segs) if s["src"] == "de" and s["a"] <= t < s["b"]), None)
    if k is None:
        return []
    same = lambda i, j: segs[i]["src"] == "de" and abs(segs[i]["d"] - segs[j]["d"]) < 0.05 and abs(segs[max(i, j)]["a"] - segs[min(i, j)]["b"]) < 0.01
    lo = hi = k
    while lo > 0 and same(lo - 1, lo):
        lo -= 1
    while hi + 1 < len(segs) and same(hi + 1, hi):
        hi += 1
    return list(range(lo, hi + 1))


def job(path, places, changes=None, shifts=()):
    """Auftrag, der den Film neu schreibt und an places [(von, bis)] (Zeit im fertigen Film) den Originalton nimmt. changes: geänderte Einstellungen.
    shifts: [(Zeit, Sekunden)], dort kommt der Ton der ganzen Szene um so viel später (oder früher). ValueError, wenn es nicht geht."""
    got = project_of(path)
    if not got:
        raise ValueError("Zu diesem Film gibt es keine Projektdatei mehr. Passe ihn neu an und entscheide in der Kontrolle.")
    if not places and not changes and not shifts:
        raise ValueError("Es ist keine Stelle gewählt.")
    with open(got[0], encoding="utf-8") as f:
        d = json.load(f)
    CO.refuse(d)
    for k in ("en_path", "de_path"):
        d["job"][k] = TN.now(d["job"][k])
    lost = [os.path.basename(p) for p in (d["job"]["en_path"], d["job"]["de_path"]) if not os.path.exists(p)]
    if lost:
        raise ValueError("Diese Quelle ist nicht mehr da, wo sie war: " + ", ".join(lost))
    level = [s.get("gain", 0.0) for s in d["segs"] if s["src"] == "en" and s.get("gain")]
    segs = d["segs"]
    for t, secs in shifts:
        run = scene_of(segs, t + got[1])
        if not run:
            raise ValueError("An dieser Stelle läuft keine Synchronfassung, dort lässt sich nichts verschieben.")
        for i in run:
            segs[i]["d"] -= secs
            segs[i]["nudged"] = True
        # Reicht der Ton dafür am Anfang oder Ende der Fassung nicht, läuft das fehlende Stück im Original
        first, last = segs[run[0]], segs[run[-1]]
        lead, tail = -(first["a"] + first["d"]), last["b"] + last["d"] - d["G_dur"]
        if max(lead, tail) > 5:
            raise ValueError("So weit reicht der Ton der Synchronfassung nicht.")
        if lead > 0:
            segs = ED.set_range(segs, first["a"], first["a"] + max(0.2, lead), "en", G_dur=d["G_dur"])
        if tail > 0:
            segs = ED.set_range(segs, last["b"] - max(0.2, tail), last["b"], "en", G_dur=d["G_dur"])
    for a, b in places:
        a, b = max(0.0, a + got[1] - SIDE), min(d["E_dur"], b + got[1] + SIDE)
        if b - a > 0.2:
            segs = ED.set_range(segs, a, b, "en", G_dur=d["G_dur"])
            for s in segs:
                if s.get("edited_src") and s["src"] == "en" and s["a"] >= a - 0.01 and s["b"] <= b + 0.01 and not s.get("gain"):
                    s["gain"] = float(np.median(level)) if level else 0.0         # so laut wie die übrigen Stellen im Original
    new, n = os.path.splitext(path)[0] + " (ergänzt)", 1
    while os.path.exists((stem := f"{new}{f' {n}' if n > 1 else ''}") + os.path.splitext(path)[1]):
        n += 1
    d["segs"] = segs
    with open(stem + PF.END, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1, default=float)
    return ST.job_from(d["job"], project_file=stem + PF.END, out_dir=os.path.dirname(os.path.abspath(path)), out_name=os.path.basename(stem), film_folder=False, review=False, **(changes or {}))
