"""Prüfsatz: ausgewählte fertige Filme, die nach jeder Änderung am Zuordnen nachgerechnet werden. Fällt einer zurück, meldet DubSplice das.

Verglichen wird mit dem ersten Lauf, nicht mit 100 %: In der Projektdatei können Korrekturen von Hand stecken, die keine Berechnung findet.
Anders heißt nicht schlechter: Weicht die Schnittliste ab, entscheiden die gemeinsamen Geräusche, welche besser passt."""
import hashlib
import os
import sys
import time

from . import ff, golden as GO, projectfile as PF, store as ST
from .version import VERSION

FILE = "pruefsatz.json"
WORSE = 0.5                     # Prozentpunkte: ab hier ist ein Film anders als am Anfang
FIT = 0.985                     # so viel der bisherigen Güte muss eine andere Schnittliste mindestens haben
MOST = 30
PARTS = ("align", "analysis", "anchor", "assemble", "checks", "control", "cutlist", "edits", "ff", "jobs", "losses", "meaning", "picturemove", "pipeline", "refine", "remeasure", "takes", "track", "transitions", "video")


def stamp():
    """Kennung der Programmteile, von denen die Zuordnung abhängt. In der gepackten App liegen sie nicht einzeln vor, dort zählt das Programm selbst."""
    s, d = hashlib.sha1(VERSION.encode()), os.path.dirname(os.path.abspath(__file__))
    for n in PARTS:
        try:
            with open(os.path.join(d, n + ".py"), "rb") as f:
                s.update(f.read().replace(b"\r\n", b"\n"))
        except OSError:
            s.update(str(os.path.getmtime(sys.executable)).encode())
            break
    return s.hexdigest()[:12]


def members():
    return [x for x in ST._read(FILE) if isinstance(x, dict) and x.get("id") and x.get("project")]


def add(hid):
    """Fertigen Film aufnehmen (Kennung aus dem Verlauf)"""
    e = next((x for x in ST.history() if x["id"] == hid), None)
    if e is None or e["clip"]:
        raise ValueError("Diesen Film gibt es im Verlauf nicht.")
    if not e["has_project"]:
        raise ValueError("Zu diesem Film gibt es keine Projektdatei, ohne sie lässt er sich nicht nachrechnen.")
    _put(hid, os.path.basename(e["output"]), e["project"])


def add_project(path):
    """Eine Projektdatei aufnehmen, auch wenn der Film nicht im Verlauf steht"""
    path = os.path.abspath(path)
    if not os.path.isfile(path):
        raise ValueError("Diese Projektdatei gibt es nicht.")
    _put(hashlib.sha1(os.path.normcase(path).encode()).hexdigest()[:12], PF.stem(os.path.basename(path)), path)


def _put(hid, name, project):
    have = members()
    if any(x["id"] == hid or x["project"] == project for x in have):
        return
    if len(have) >= MOST:
        raise ValueError(f"Mehr als {MOST} Filme sind nicht sinnvoll, das Nachrechnen dauert sonst zu lange.")
    ST._write(FILE, [*have, dict(id=hid, name=name, project=project)])


def drop(hid):
    ST._write(FILE, [x for x in members() if x["id"] != hid])


def due(now=None):
    """Der nächste Film, der seit der letzten Änderung am Programm nicht nachgerechnet wurde, oder None"""
    now, s = now or time.time(), stamp()
    todo = [x for x in members() if x.get("stamp") != s and not (x.get("miss") and now - x.get("time", 0) < 7 * 86400)]         # Quelle fehlt: erst nach einer Woche wieder
    return min(todo, key=lambda x: x.get("time") or 0, default=None)


def tell(x):
    """Ein Satz zum Stand eines Films"""
    if x.get("miss"):
        return f"{x['name']}: nicht nachgerechnet, {x['miss']}"
    if x.get("share") is None:
        return f"{x['name']}: noch nicht nachgerechnet"
    if other(x) and not bad(x):
        return f"{x['name']}: anders geschnitten als am Anfang ({_pc(x['share'])} % gleich), aber " + ("besser" if x["fit"][1] > x["fit"][0] / FIT else "ebenso gut")
    if bad(x):
        return f"{x['name']}: schlechter als am Anfang, {_pc(x['share'])} statt {_pc(x['first'])} % gleich" + (f", anders bei {x['where']}" if x.get("where") else "")
    return f"{x['name']}: in Ordnung, {_pc(x['share'])} % gleich"


def _pc(v):
    return f"{v:.1f}".replace(".", ",")


def other(x):
    return x.get("share") is not None and not x.get("miss") and x["share"] < x["first"] - WORSE


def bad(x):
    return other(x) and not (x.get("fit") and x["fit"][1] >= FIT * x["fit"][0])


def check(x, progress=None):
    """Einen Film nachrechnen und das Ergebnis merken. Rückgabe: der neue Eintrag"""
    new = dict(x, time=time.time(), stamp=stamp())
    try:
        d = GO.redo(x["project"], (lambda d: progress(d["overall"], d.get("step") or "")) if progress else None)
        r = d["got"]
        new.update(share=round(100 * r["share"], 2), fit=d.get("fit"), where=", ".join(ff.fmt_time(a, ms=False) for a, _, _ in r["places"][:6]))
        new.setdefault("first", new["share"])
        new.pop("miss", None)
    except (RuntimeError, ValueError, KeyError, OSError, TypeError) as e:
        new.update(miss=ff.anon((str(e) or type(e).__name__).splitlines()[0])[:200], stamp="")
    ST._write(FILE, [new if y["id"] == x["id"] else y for y in members()])          # frisch gelesen: Inzwischen kann einer dazugekommen oder weggefallen sein
    return new
