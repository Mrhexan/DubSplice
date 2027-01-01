"""Frühere Schnittpläne eines Films behalten, vergleichen und zurückholen.

Wird ein Film neu angepasst, überschreibt der neue Schnittplan den alten. Ist er schlechter, wäre der gute Stand verloren. Deshalb wandert der alte vorher
in den Datenordner: nur Zeiten und Einstellungen, kein Ton und kein Bild, gepackt rund 50 KB."""
import gzip
import hashlib
import json
import os

from . import branding as B, ff, projectfile as PF

MOST = 12               # so viele Stände je Film bleiben, der älteste geht zuerst
NEAR = 0.02             # s: kleinere Unterschiede im Versatz hört niemand


class PlanError(ValueError):
    """Fehler, dessen Text der Nutzer sehen soll"""


def _folder(project):
    # immer mit der alten Endung gerechnet: So gehören Stände von vor und nach der Umbenennung zusammen
    return os.path.join(B.data_dir(), "schnittplaene", hashlib.sha1(os.path.normcase(PF.stem(os.path.abspath(project)) + PF.OLD).encode()).hexdigest()[:16])


def _read(path):
    with (gzip.open if path.endswith(".gz") else open)(path, "rt", encoding="utf-8") as f:
        return json.load(f)


def keep(project):
    """Den jetzigen Stand sichern, bevor er überschrieben wird. Ein Fehler darf den Auftrag nicht aufhalten. -> wo er liegt"""
    try:
        if not os.path.isfile(project):
            return
        d = _folder(project)
        with open(project, "rb") as f:
            raw = f.read()
        name = os.path.join(d, f"{int(os.path.getmtime(project))}-{hashlib.sha1(raw).hexdigest()[:8]}.json.gz")
        json.loads(raw)["segs"]                                                      # nur ganze Projekte
        os.makedirs(d, exist_ok=True)
        if not any(n.endswith(name[-16:]) for n in os.listdir(d)):
            with gzip.open(name + ".neu", "wb") as f:
                f.write(raw)
            os.replace(name + ".neu", name)
            kept = name
        else:
            kept = next(os.path.join(d, n) for n in os.listdir(d) if n.endswith(name[-16:]))
        for n in sorted(n for n in os.listdir(d) if n.endswith(".json.gz"))[:-MOST]:
            os.remove(os.path.join(d, n))
        return kept
    except (OSError, ValueError, KeyError) as e:
        ff.dbg(f"[Schnittpläne] nicht gesichert: {e}")


def graded(project, grade):
    """Die Note des Dub Doctors zum Stand schreiben, dann lässt sich später vergleichen"""
    try:
        d = _read(project)
        d["grade"] = dict(total=grade["total"], parts={p["name"]: p["points"] for p in grade["full"]["parts"]})
        with open(project + ".neu", "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
        os.replace(project + ".neu", project)
    except (OSError, ValueError, KeyError, TypeError) as e:
        ff.dbg(f"[Schnittpläne] Note nicht gemerkt: {e}")


def _facts(d):
    en = [s["b"] - s["a"] for s in d["segs"] if s["src"] == "en"]
    return dict(time=d.get("created", ""), grade=(d.get("grade") or {}).get("total"), parts=(d.get("grade") or {}).get("parts") or {}, cuts=max(0, len(d["segs"]) - 1), orig=round(sum(en), 1), n_orig=len(en))


def differ(a, b):
    """Stellen, an denen zwei Schnittlisten etwas anderes spielen: [(von, bis)]"""
    ts = sorted({x for segs in (a, b) for s in segs for x in (s["a"], s["b"])})
    out, i, j = [], 0, 0
    for u, w in zip(ts, ts[1:]):
        m = (u + w) / 2
        while i < len(a) - 1 and a[i]["b"] <= m:
            i += 1
        while j < len(b) - 1 and b[j]["b"] <= m:
            j += 1
        x, y = a[i], b[j]
        if x["src"] == y["src"] and (x["src"] != "de" or abs(x["d"] - y["d"]) <= NEAR):
            continue
        if out and u - out[-1][1] < 0.5:
            out[-1][1] = w
        else:
            out.append([u, w])
    return [(u, w) for u, w in out if w - u >= 0.1]


def listing(project):
    """Der jetzige Stand und die früheren, neueste zuerst: [dict(id, now, time, grade, parts, cuts, orig, n_orig, places, secs)]"""
    try:
        now = _read(project)
    except (OSError, ValueError):
        raise PlanError("Zu diesem Film gibt es keine Projektdatei mehr.") from None
    out, d = [dict(_facts(now), id="", now=True, places=[], secs=0.0)], _folder(project)
    for n in sorted(os.listdir(d), reverse=True) if os.path.isdir(d) else []:
        if n.endswith(".json.gz"):
            try:
                x = _read(os.path.join(d, n))
                ps = differ(now["segs"], x["segs"])
                out.append(dict(_facts(x), id=n[:-8], now=False, places=[(round(u, 1), round(w, 1)) for u, w in ps], secs=round(sum(w - u for u, w in ps), 1)))
            except (OSError, ValueError, KeyError, IndexError) as e:
                ff.dbg(f"[Schnittpläne] {n}: {e}")
    return out


def fetch(project, pid):
    """Den Inhalt eines früheren Stands holen"""
    p = os.path.join(_folder(project), os.path.basename(pid) + ".json.gz")
    if not pid or not os.path.isfile(p):
        raise PlanError("Diesen Stand gibt es nicht mehr.")
    return _read(p)


def job(film, project, pid):
    """Auftrag, der den Film mit einem früheren Schnittplan neu schreibt, als eigene Datei daneben"""
    from . import store as ST, tidyname as TN
    d = fetch(project, pid)
    for k in ("en_path", "de_path"):
        d["job"][k] = TN.now(d["job"][k])
        if not os.path.isfile(d["job"][k]):
            raise PlanError("Diese Quelle ist nicht mehr da, wo sie war: " + os.path.basename(d["job"][k]))
    stem, n = os.path.splitext(film)[0] + " (früherer Schnitt", 1
    while os.path.exists((new := stem + (f" {n}" if n > 1 else "") + ")") + os.path.splitext(film)[1]):
        n += 1
    with open(PF.place(new, PF.END), "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    return ST.job_from(d["job"], project_file=PF.beside(new), out_dir=os.path.dirname(os.path.abspath(film)), out_name=os.path.basename(new), film_folder=False, review=False)


def words(x):
    """Ein Stand in einem Satz"""
    out = [x["time"] or "ohne Datum", f"Note {x['grade']}" if x["grade"] is not None else "ohne Note", f"{x['cuts']} Schnitte", f"{x['orig']:.0f} s Originalton"]
    return ", ".join(out) + (" (jetziger Stand)" if x["now"] else f", anders an {len(x['places'])} Stellen, zusammen {x['secs']:.0f} s")
