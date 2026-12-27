"""Abläufe: mehrere Werkzeuge hintereinander mit einem Klick, auf Wunsch von selbst für jede neue Datei in einem Ordner.

Jeder Schritt bekommt die Datei des vorigen. Übrig bleibt nur das letzte Ergebnis neben der Quelle, Zwischenschritte entstehen in einem eigenen Ordner und
verschwinden wieder. Die Quelle bleibt unverändert."""
import os
import shutil
import tempfile
import time

from . import ff, filetools as FT, store as ST, tracksort as TSO

FILE, WATCH = "ablaeufe.json", "ablauf_ordner.json"
MOST = 12
# Diese Werkzeuge schreiben keinen Film, an dem es weitergehen könnte
END_ONLY = {"split", "extract", "sheet", "compare", "device", "sums", "rescue", "louder", "join", "snippet", "comments", "subclean", "subtwo", "subforced", "subconvert", "subheard", "speed", "scan", "clicks", "template"}


def _refresh(path, q, say):
    from . import refresh as RSH
    r = RSH.build(path, 0, {k for k in RSH.KINDS if q.get(k, True)}, q.get("noise") or "", say=say)
    return dict(text=RSH.text(r), out=r["out"])


def _sort(path, q, say):
    p = TSO.plan(path, TSO.options(dict(first=q.get("first") or "", audio=q.get("audio") or "", subs=q.get("subs") or "", subs_mode=q.get("subs_mode") or "all", clean=bool(q.get("clean")))))
    return dict(text="Spuren schon in Ordnung.", out=None, same=True) if p["same"] else dict(text="Spuren geordnet.", out=TSO.write(p, say=say))


F = FT.F
EXTRA = dict(
    refresh=dict(name="Tonspur auffrischen", group="Ton", text="", run=_refresh, fields=[F("hum", "Netzbrummen", "flag", value=True), F("whistle", "Pfeifton", "flag", value=True), F("clicks", "Knackser", "flag", value=True), F("clip", "Übersteuerte Spitzen", "flag", value=True),
                                                                                    F("noise", "Rauschen", "choice", options=[("", "Lassen"), ("light", "Vorsichtig mindern"), ("strong", "Kräftig mindern")])]),
    sort=dict(name="Spuren ordnen", group="Spuren", text="", run=_sort, fields=[F("first", "Deine Sprache", "lang"), F("audio", "Tonspuren behalten", hint="de, en"), F("subs", "Untertitel behalten", hint="de"), F("subs_mode", "Arten", "choice", options=[("all", "Alle Arten"), ("forced", "Nur Forced"), ("none", "Keine")]), F("clean", "Werbetexte leeren", "flag")]),
)


def steps():
    """Werkzeuge, die in einem Ablauf stehen können"""
    all_ = {**EXTRA, **{k: t for k, t in FT.TOOLS.items() if k not in END_ONLY and not t.get("folder")}}
    return [dict(id=k, name=t["name"], group=t["group"], fields=[f for f in t["fields"]]) for k, t in all_.items()]


def _tool(i):
    return EXTRA.get(i) or FT.TOOLS.get(i)


def listed():
    return [x for x in ST._read(FILE) if isinstance(x, dict) and x.get("steps")]


def save(q):
    """Ablauf speichern. q: name, steps=[dict(tool, q)], id beim Ändern"""
    name, rows, known = str(q.get("name") or "").strip()[:60], q.get("steps") or [], {x["id"] for x in steps()}
    if not name:
        raise FT.ToolError("Gib dem Ablauf einen Namen.")
    if not rows or len(rows) > MOST or any(not isinstance(x, dict) or x.get("tool") not in known for x in rows):
        raise FT.ToolError(f"Ein Ablauf braucht einen bis {MOST} Schritte.")
    clean = lambda d: {str(k): v for k, v in (d or {}).items() if isinstance(v, (str, int, float, bool))}
    got = listed()
    i = str(q.get("id") or "") or f"{time.time():.3f}"
    new = dict(id=i, name=name, steps=[dict(tool=x["tool"], q=clean(x.get("q"))) for x in rows])
    ST._write(FILE, [new if x["id"] == i else x for x in got] if any(x["id"] == i for x in got) else got + [new])
    return new


def drop(i):
    ST._write(FILE, [x for x in listed() if x["id"] != i])
    ST._write(WATCH, [w for w in ST._read(WATCH) if w.get("flow") != i])


def run(flow, path, say=lambda f, t="": None):
    """Rückgabe: dict(text, out, lines). Ein Schritt ohne Befund (kein Balken, nichts zu tun) wird übersprungen, ein echter Fehler bricht ab"""
    path = os.path.abspath(path)
    if not os.path.isfile(path):
        raise FT.ToolError("Diese Datei gibt es nicht mehr.")
    lines, now, n = [], path, len(flow["steps"])
    with tempfile.TemporaryDirectory(prefix="_ablauf_", dir=os.path.dirname(path)) as td:
        for k, s in enumerate(flow["steps"]):
            t = _tool(s["tool"])
            if not t:
                raise FT.ToolError("Ein Werkzeug dieses Ablaufs gibt es nicht mehr.")
            here = os.path.join(td, str(k))
            os.mkdir(here)
            src = os.path.join(here, os.path.basename(path) if now == path else os.path.splitext(os.path.basename(path))[0] + os.path.splitext(now)[1])
            if now == path:                     # Die Quelle selbst bekommt nur einen zweiten Namen, kopiert wird sie nicht
                try:
                    os.link(path, src)
                except OSError:
                    os.symlink(path, src) if os.name != "nt" else shutil.copyfile(path, src)
            else:
                os.replace(now, src)
            try:
                r = t["run"](src, s["q"], lambda f, x="", k=k, t=t: say((k + f) / n, f"{t['name']}: {x}" if x else t["name"]))
            except ValueError as e:
                lines.append(f"{t['name']}: {e}")
                now = src if now != path else path
                continue
            lines.append(f"{t['name']}: {r['text']}")
            now = r.get("out") or (src if now != path else path)
        if now == path:
            return dict(text="An dieser Datei gab es nichts zu tun.", out=None, lines=lines)
        out = FT.beside(path, flow["name"].replace("/", "-").replace("\\", "-").replace(":", "-"), os.path.splitext(now)[1])
        os.replace(now, out)
    FT.remember(f"Ablauf „{flow['name']}“", path, [out])
    say(1.0, "Fertig")
    return dict(text=f"{n} Schritte erledigt.", out=out, lines=lines)


def run_many(i, files, say=lambda f, t="": None):
    flow = next((x for x in listed() if x["id"] == i), None)
    if not flow:
        raise FT.ToolError("Diesen Ablauf gibt es nicht mehr.")
    out, lines = [], []
    for k, p in enumerate(files):
        if ff.CANCEL.is_set():
            raise ff.Cancelled()
        try:
            r = run(flow, p, lambda f, t="", k=k: say((k + f) / len(files), t))
            lines += [os.path.basename(p) + ": " + r["text"], *("  " + x for x in r["lines"])]
            out += [r["out"]] if r["out"] else []
        except (ValueError, RuntimeError, OSError) as e:
            lines.append(f"{os.path.basename(p)}: {str(e).splitlines()[0][:200]}")
    return dict(text=f"{len(out)} von {len(files)} Dateien geschrieben.", outs=out, lines=lines)


# ---------------------------------------------------------------------------- Ordner überwachen
def watched():
    return [w for w in ST._read(WATCH) if isinstance(w, dict) and w.get("folder")]


def watch(folder, i):
    """Ab jetzt läuft für jede neue Datei in diesem Ordner der Ablauf i. Was schon da liegt, bleibt unberührt"""
    folder = os.path.abspath(os.path.expanduser(str(folder or "")))
    if not os.path.isdir(folder):
        raise FT.ToolError("Diesen Ordner gibt es nicht.")
    if not any(x["id"] == i for x in listed()):
        raise FT.ToolError("Diesen Ablauf gibt es nicht mehr.")
    ST._write(WATCH, [w for w in watched() if w["folder"] != folder] + [dict(folder=folder, flow=i, seen={p: os.path.getsize(p) for p in _files(folder)}, wait={})])


def unwatch(folder):
    ST._write(WATCH, [w for w in watched() if w["folder"] != folder])


def _files(folder):
    try:
        return [os.path.join(folder, n) for n in sorted(os.listdir(folder)) if n.lower().endswith((".mkv", ".mp4", ".m4v", ".avi", ".ts")) and not n.startswith((".", "_")) and ".neu." not in n]
    except OSError:
        return []


def due():
    """Neue Dateien, die sich seit dem letzten Blick nicht mehr geändert haben: [(Ablauf, Datei)]. Eine Kopie, die noch läuft, wächst und wartet"""
    ws, out = watched(), []
    names = {x["id"]: x["name"] for x in listed()}
    for w in ws:
        wait = {}
        for p in _files(w["folder"]):
            try:
                size, age = os.path.getsize(p), time.time() - os.path.getmtime(p)
            except OSError:
                continue
            if p in w["seen"] or f" - {names.get(w['flow'], '?')}" in os.path.basename(p):
                continue
            if w["wait"].get(p) == size and size and age > 30:
                out.append((w["flow"], p))
                w["seen"][p] = size
            else:
                wait[p] = size
        w["wait"] = wait
        w["seen"] = {p: s for p, s in w["seen"].items() if os.path.exists(p)}
    if ws:
        ST._write(WATCH, ws)
    return out
