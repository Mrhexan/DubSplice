"""Einem fertigen Film an einzelnen Stellen den Originalton geben, ohne ihn neu zu analysieren: Die gespeicherte Schnittliste wird geändert und neu geschrieben."""
import json
import os

import numpy as np

from . import edits as ED, store as ST

SIDE = 0.25             # s: so viel davor und danach, damit kein Wort angeschnitten wird


def project_of(path):
    """(Projektdatei, Beginn) zu einem fertigen Film: aus dem Verlauf oder daneben. None, wenn es keine gibt."""
    norm = lambda p: os.path.normcase(os.path.abspath(p))
    for e in ST.history():
        if norm(e["output"]) == norm(path) and e["has_project"]:
            return e["project"], float(e.get("start") or 0.0)
    p = os.path.splitext(path)[0] + ".dubsync.json"
    return (p, 0.0) if os.path.isfile(p) else None


def job(path, places):
    """Auftrag, der den Film neu schreibt und an places [(von, bis)] (Zeit im fertigen Film) den Originalton nimmt. ValueError, wenn es nicht geht."""
    got = project_of(path)
    if not got:
        raise ValueError("Zu diesem Film gibt es keine Projektdatei mehr. Passe ihn neu an und entscheide in der Kontrolle.")
    if not places:
        raise ValueError("Es ist keine Stelle gewählt.")
    with open(got[0], encoding="utf-8") as f:
        d = json.load(f)
    lost = [os.path.basename(p) for p in (d["job"]["en_path"], d["job"]["de_path"]) if not os.path.exists(p)]
    if lost:
        raise ValueError("Diese Quelle ist nicht mehr da, wo sie war: " + ", ".join(lost))
    level = [s.get("gain", 0.0) for s in d["segs"] if s["src"] == "en" and s.get("gain")]
    segs = d["segs"]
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
    with open(stem + ".dubsync.json", "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1, default=float)
    return ST.job_from(d["job"], project_file=stem + ".dubsync.json", out_dir=os.path.dirname(os.path.abspath(path)), out_name=os.path.basename(stem), film_folder=False, review=False)
