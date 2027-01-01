"""Aufräumen: welche Quellen kein fertiger Film mehr braucht, ausgelesene DVD-Ordner, und alles in Ordner je Titel einsortieren.

Hier wird nur vorgeschlagen. In den Papierkorb kommt ausschließlich, was der Nutzer selbst ankreuzt, und nie eine Datei, die ein fertiger Film oder ein
wartender Auftrag noch braucht."""
import json
import os
import re
import shutil
import subprocess
import sys

from . import dvd as D, ff, library as LI, projectfile as PF, shelf as SH, store as ST, tidyname as TN

LEAST = 30_000_000      # Bytes: Kleineres ist kein Film


class CleanError(ValueError):
    """Fehler, dessen Text der Nutzer sehen soll"""


def _norm(p):
    return os.path.normcase(os.path.realpath(p))


def _walk(folder, say):
    """(Filmdateien, DVD-Ordner) unter folder, ohne Verstecktes"""
    films, dvds = [], []
    for d, dirs, names in os.walk(folder):
        if ff.CANCEL.is_set():
            raise ff.Cancelled()
        say(0.0, os.path.basename(d) or d)
        dirs[:] = sorted(x for x in dirs if not x.startswith((".", "_", "$")) and not x.endswith("_Hoerproben"))
        if os.path.basename(d).upper() != "VIDEO_TS" and "VIDEO_TS" in {x.upper() for x in dirs}:
            dvds.append(d)
            dirs[:] = [x for x in dirs if x.upper() not in ("VIDEO_TS", "AUDIO_TS")]
            continue
        for n in sorted(names):
            p = os.path.join(d, n)
            if not n.startswith(".") and os.path.splitext(n)[1].lower() in TN.PICTURES | {".iso"} and os.path.isfile(p) and os.path.getsize(p) >= LEAST:
                films.append(p)
    return films, dvds


def _target(folder):
    """Wohin dieser DVD-Ordner ausgelesen würde. Leer, wenn er unvollständig ist"""
    return D.target(folder) if D.video_ts(folder) else ""


def _ripped(folder):
    """Ist dieser DVD-Ordner vollständig ausgelesen? Die MKV daneben muss sich öffnen lassen und so lang sein wie der Hauptfilm. Rückgabe: Pfad der MKV oder None"""
    mkv = TN.now(_target(folder))
    if not mkv or not os.path.isfile(mkv):
        return None
    try:
        main, i = max(t["duration"] for t in D.titles(D.video_ts(folder))), ff.probe(mkv)
        return mkv if i["video"] and i["audio"] and abs(i["duration"] - main) < 3 else None
    except (OSError, RuntimeError, ValueError, KeyError, D.DvdError) as e:
        ff.dbg(f"[Aufräumen] {type(e).__name__}: {e}")
        return None


BESIDE = (PF.END, "_Bericht.html", "_Bericht_Report.html", "_Doctor.html", "_Hoerproben", ".manifest.json", "_Schnittbericht.html", "_Debug.log")     # was neben einem fertigen Film liegt und nur zu ihm gehört


def outdated(folder):
    """Fertige Filme, zu denen es aus denselben zwei Quellen einen besseren oder neueren gibt: [dict(path, size, kind="old", why, more=[was dazugehört])]
    Grundlage sind die Projektdateien daneben. Behalten wird der mit der besten Note, bei gleicher der neueste."""
    groups, notes = {}, {_norm(e["output"]): (e.get("grade") or {}).get("total") for e in ST.history()}
    for d, dirs, names in os.walk(folder):
        dirs[:] = [x for x in dirs if not x.startswith((".", "_", "$")) and not x.endswith("_Hoerproben")]
        for n in names:
            film = PF.stem(os.path.join(d, n)) + ".mkv" if PF.is_project(n) else ""
            if not film or not os.path.isfile(film):
                continue
            try:
                with open(os.path.join(d, n), encoding="utf-8") as f:
                    x = json.load(f)
                j = x["job"]
                key = tuple(_norm(TN.now(j[k])) for k in ("en_path", "de_path")) + (j.get("ref_lang"), j.get("adj_lang"))
            except (OSError, ValueError, KeyError, TypeError):
                continue
            note = notes.get(_norm(film))
            note = note if note is not None else (x.get("grade") or {}).get("total")
            groups.setdefault(key, []).append(dict(path=film, note=note, time=os.path.getmtime(film), track=j.get("de_track")))
    out = []
    for xs in groups.values():
        if len(xs) < 2:
            continue
        rated = [x for x in xs if x["note"] is not None]
        keep = max(rated, key=lambda x: (x["note"], x["time"])) if len(rated) == len(xs) else max(xs, key=lambda x: x["time"])       # nur vergleichen, was überall da ist
        for x in xs:
            if x is keep:
                continue
            base = os.path.splitext(x["path"])[0]
            more = [q for e in BESIDE if os.path.exists(q := PF.find(base, e))]
            why = f"Aus denselben Quellen gibt es „{os.path.basename(keep['path'])}“" + (f" mit der Note {keep['note']} statt {x['note']}" if None not in (keep["note"], x["note"]) and keep["note"] != x["note"] else ", neuer" if keep["time"] > x["time"] else "")
            why += ", aus einer anderen Tonspur" if keep["track"] != x["track"] else ""
            out.append(dict(path=x["path"], name=os.path.relpath(x["path"], folder), size=SH._size(x["path"]), kind="old", why=why + ". Der bleibt.", more=more, keep=keep["path"]))
    return out


def _finished_beside(folder, shelves):
    """Liegt neben den anderen fertigen Filmen ein Ordner mit demselben Namen und einem Film darin? Dann stammt er wohl von diesen Quellen, auch wenn er nicht in der Liste steht"""
    for s in shelves:
        d = os.path.join(s, os.path.basename(folder))
        try:
            if _norm(d) != _norm(folder) and any(os.path.splitext(n)[1].lower() in TN.PICTURES for n in os.listdir(d)):
                return d
        except OSError:
            pass
    return None


def _sources(folders):
    """Quellen nach den Projektdateien in diesen Ordnern: ({Pfad: [Filme]}, {(Name, Größe): [Filme]}). Der Verlauf allein genügt nicht: Er beginnt nach einer
    Neueinrichtung leer und kennt Filme nicht, die auf einem anderen Rechner entstanden sind"""
    by_path, by_look, seen = {}, {}, set()
    for top in folders:
        for d, dirs, names in os.walk(top):
            if ff.CANCEL.is_set():
                raise ff.Cancelled()
            dirs[:] = [x for x in dirs if not x.startswith((".", "_", "$")) and not x.endswith("_Hoerproben")]
            for n in names:
                p = os.path.join(d, n)
                if not PF.is_project(n) or p in seen:
                    continue
                seen.add(p)
                try:
                    with open(p, encoding="utf-8") as f:
                        x = json.load(f)
                    j, sizes = x["job"], {os.path.basename(s["path"]): s.get("size") for s in (x.get("sources") or {}).values() if s.get("path")}
                    film = os.path.basename(PF.stem(p))
                    for q in (j.get("en_path"), j.get("de_path"), j.get("video_path"), j.get("de2_path"), *(m[0] for m in j.get("de_more") or ())):
                        if q:
                            by_path.setdefault(_norm(TN.now(q)), []).append(film)
                            if sizes.get(os.path.basename(q)):
                                by_look.setdefault((os.path.normcase(os.path.basename(q)), sizes[os.path.basename(q)]), []).append(film)
                except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError):
                    continue
    return by_path, by_look


def _single(p):
    """Eine einzelne Datei, die sich auslagern lässt"""
    return os.path.isfile(p) and not os.path.islink(p)


def scan(folder, busy=(), say=lambda f, t="": None):
    """Was wird in diesem Ordner noch gebraucht? [dict(path, size, kind, why)], kind: free (kein fertiger Film braucht es), dvd (vollständig ausgelesen) oder used
    move: Quelle, die sich mit offload auf eine andere Platte auslagern lässt"""
    folder = os.path.abspath(os.path.expanduser(str(folder or "")))
    if not os.path.isdir(folder):
        raise CleanError("Diesen Ordner gibt es nicht.")
    films, dvds = _walk(folder, say)
    done = {_norm(e["output"]) for e in ST.history()}
    homes = {os.path.dirname(p) for p in done} - {_norm(folder)}        # Ordner fertiger Filme: Dort liegen auch lange Fassungen, 5.1-Kopien und eigene Schnitte
    shelves = {os.path.dirname(h) for h in homes} - {_norm(folder)}
    used, waits = {}, {_norm(p) for p in busy if p}
    for e in ST.history():
        for x in SH.sources(e):
            used.setdefault(_norm(x["path"]), []).append(os.path.splitext(os.path.basename(e["output"]))[0])
    say(0.0, "Projektdateien werden gelesen")
    more, moved = _sources([folder, *(h for h in homes | shelves if os.path.isdir(h) and os.path.dirname(h) != h and h != _norm(os.path.expanduser("~")))])
    for k, names in more.items():
        used.setdefault(k, []).extend(names)
    out = []
    for n, p in enumerate([*films, *dvds]):
        say((n + 1) / (len(films) + len(dvds) + 1), "Es wird nachgesehen, was noch gebraucht wird")
        k = _norm(p)
        if k in done:
            continue
        x = dict(path=p, name=os.path.relpath(p, folder), size=SH._size(p))
        mkv = _ripped(p) if p in dvds else None
        rip = _norm(_target(p)) if p in dvds and not mkv and _target(p) else None          # ausgelesene MKV schon gelöscht: Dann ist der DVD-Ordner selbst die Quelle
        if k not in used and (was := moved.get((os.path.normcase(os.path.basename(p)), x["size"]))):          # von Hand verschoben, das Projekt kennt noch den alten Ort
            used[k] = was
        if k in waits:
            out.append(dict(x, kind="used", why="Ein Auftrag wartet darauf."))
        elif k in used:
            out.append(dict(x, kind="used", why="Quelle von: " + ", ".join(dict.fromkeys(used[k])), move=_single(p)))
        elif rip in used:
            out.append(dict(x, kind="used", why="Quelle von: " + ", ".join(dict.fromkeys(used[rip])) + ". Die ausgelesene Datei ist nicht mehr da."))
        elif os.path.dirname(k) in homes or any(n.endswith(PF.END) and os.path.splitext(os.path.basename(p))[0].startswith(PF.stem(n)) for n in PF.near(os.path.dirname(p))):
            out.append(dict(x, kind="used", why="Liegt bei einem fertigen Film, zum Beispiel als weitere Fassung."))
        elif not mkv and (home := _finished_beside(os.path.dirname(p), shelves)):
            out.append(dict(x, kind="used", why=f"Zu diesem Film gibt es schon einen fertigen im Ordner „{os.path.basename(home)}“. Vermutlich ist das seine Quelle.", move=_single(p)))
        elif mkv:
            out.append(dict(x, kind="dvd", why=f"Vollständig ausgelesen in {os.path.basename(mkv)}"))
        else:
            out.append(dict(x, kind="free", why="Aus dieser Datei ist noch kein fertiger Film entstanden, oder er steht nicht mehr in der Liste."))
    old = [x for x in outdated(folder) if _norm(x["path"]) not in waits]
    out = [x for x in out if x["path"] not in {y["path"] for y in old}] + old
    return sorted(out, key=lambda x: ({"old": 0, "dvd": 1, "free": 2, "used": 3}[x["kind"]], -x["size"]))


# ---------------------------------------------------------------------------- Papierkorb
REMAKE = re.compile(r" - Tonstudio( \d+)?$|_Hoerproben$")          # Ordner, die sich aus Film und Projekt jederzeit neu erzeugen lassen


def _bytes(folder):
    """[(Pfad, Bytes)] aller Dateien darunter, Verknüpfungen nicht"""
    out = []
    for d, _, names in os.walk(folder):
        for n in names:
            p = os.path.join(d, n)
            try:
                if not os.path.islink(p):
                    out.append((p, os.path.getsize(p)))
            except OSError:
                pass
    return out


def space(folder, found):
    """Wofür der Platz in diesem Ordner draufgeht. found: Ergebnis von scan. Rückgabe: dict(parts=[dict(kind, size, n)], total, free, cache, models)
    kind: done (fertige Filme), used, old, dvd, free wie bei scan, remake (jederzeit neu erzeugbar), rest"""
    from . import cache as CA, speech as SP
    folder = os.path.abspath(os.path.expanduser(str(folder or "")))
    done, kinds = {_norm(e["output"]) for e in ST.history()}, {_norm(x["path"]): x["kind"] for x in found}
    got, homes = {}, {}
    for p, size in _bytes(folder):
        d = os.path.dirname(p)
        if d not in homes:                      # gehört der Ordner als Ganzes zu etwas?
            up = [d]
            while len(up[-1]) > len(folder):
                up.append(os.path.dirname(up[-1]))
            homes[d] = "remake" if any(REMAKE.search(x) for x in up) else next((kinds[k] for x in up if (k := _norm(x)) in kinds), None)
        k = _norm(p)
        kind = "remake" if homes[d] == "remake" else kinds.get(k) or homes[d] or ("done" if k in done else "rest")
        x = got.setdefault(kind, dict(kind=kind, size=0, n=0))
        x["size"] += size
        x["n"] += 1
    return dict(parts=[got[k] for k in ("done", "used", "remake", "old", "dvd", "free", "rest") if k in got], total=sum(x["size"] for x in got.values()), free=shutil.disk_usage(folder).free,
                cache=CA.size(), models=sum(s for _, s in _bytes(SP.models_dir())))


def _own_bin(path):
    """Papierkorb des Laufwerks auf dem Mac"""
    home = os.path.expanduser("~/.Trash")
    if os.stat(path).st_dev == os.stat(os.path.expanduser("~")).st_dev:
        return home
    top = os.path.abspath(path)
    while not os.path.ismount(top):
        top = os.path.dirname(top)
    return os.path.join(top, ".Trashes", str(os.getuid()))


def trash(path):
    """In den Papierkorb des Systems, nie endgültig löschen. CleanError, wenn es dort nicht geht"""
    path = os.path.abspath(path)
    if not os.path.exists(path):
        raise CleanError("Diese Datei gibt es nicht mehr.")
    try:
        if sys.platform == "darwin":
            if os.path.exists("/usr/bin/trash"):
                r = subprocess.run(["/usr/bin/trash", path], capture_output=True, text=True, timeout=120, check=False)
                if r.returncode == 0 and not os.path.exists(path):
                    return
            to = _own_bin(path)
            os.makedirs(to, exist_ok=True)
            stem, ext = os.path.splitext(os.path.basename(path))
            n, new = 1, os.path.join(to, stem + ext)
            while os.path.exists(new):
                n += 1
                new = os.path.join(to, f"{stem} {n}{ext}")
            os.rename(path, new)                    # nur innerhalb des Laufwerks: sonst gäbe es dort keinen Papierkorb
        elif os.name == "nt":
            import ctypes
            from ctypes import wintypes

            class Op(ctypes.Structure):
                _fields_ = [("hwnd", wintypes.HWND), ("func", wintypes.UINT), ("src", wintypes.LPCWSTR), ("dst", wintypes.LPCWSTR), ("flags", ctypes.c_ushort), ("aborted", wintypes.BOOL), ("names", ctypes.c_void_p), ("title", wintypes.LPCWSTR)]
            op = Op(None, 3, path + "\0\0", None, 0x40 | 0x10 | 0x4 | 0x400, False, None, None)      # rückgängig machbar, ohne Nachfrage und Fenster
            if ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op)) or op.aborted or os.path.exists(path):
                raise OSError("Windows hat abgelehnt")
        else:
            r = subprocess.run(["gio", "trash", path], capture_output=True, text=True, timeout=120, check=False)
            if r.returncode:
                raise OSError(r.stderr.strip() or "gio")
    except (OSError, subprocess.SubprocessError) as e:
        ff.dbg(f"[Papierkorb] {e}")
        raise CleanError(f"{os.path.basename(path)} ließ sich nicht in den Papierkorb legen. Auf Netzlaufwerken gibt es oft keinen.") from None


def drop(paths, found, busy=()):
    """Angekreuztes in den Papierkorb. found: Ergebnis von scan. Vor jeder Datei wird noch einmal nachgesehen, ob sie jemand braucht. Rückgabe: (Zahl, Bytes, [Fehler])"""
    may, n, size, bad = {x["path"]: x for x in found if x["kind"] != "used"}, 0, 0, []
    waits = {_norm(p) for p in busy if p}
    for p in paths:
        x = may.get(p)
        if x is None or SH.needed_by(p) or _norm(p) in waits:
            bad.append(f"{os.path.basename(p)} wird noch gebraucht und bleibt.")
            continue
        if x["kind"] == "old" and (not os.path.isfile(x["keep"]) or x["keep"] in paths):
            bad.append(f"{os.path.basename(p)} bleibt, denn die bessere Fassung ist nicht mehr da.")
            continue
        try:
            trash(p)
            for q in x.get("more") or ():               # Projekt, Bericht und Hörproben dieses Films
                try:
                    trash(q)
                except CleanError as e:
                    bad.append(str(e))
            n, size = n + 1, size + x["size"]
        except CleanError as e:
            bad.append(str(e))
    return n, size, bad


# ---------------------------------------------------------------------------- Ordner je Titel
def sort_plan(folder, busy=(), say=lambda f, t="": None):
    """Filme und Quellen, die noch nicht in einem Ordner „Titel (Jahr)“ liegen: [dict(path, name, to, id)]. id: Eintrag im Verlauf bei fertigen Filmen"""
    folder = os.path.abspath(os.path.expanduser(str(folder or "")))
    if not os.path.isdir(folder):
        raise CleanError("Diesen Ordner gibt es nicht.")
    films, _ = _walk(folder, say)
    own, waits, out = {_norm(e["output"]): e["id"] for e in ST.history() if e["there"]}, {_norm(p) for p in busy if p}, []
    for p in films:
        c = None
        from . import titles as TT
        c = TT.known(p)
        title, year = (c.title, c.year) if c else TT.label(os.path.basename(p))
        to = LI.folder_for(folder, f"{title} ({year})" if year else title, "film")
        if _norm(p) in waits or _norm(os.path.dirname(p)) != _norm(folder):       # was schon in einem Unterordner liegt, hat seinen Platz
            continue
        out.append(dict(path=p, name=os.path.basename(p), to=os.path.basename(to), id=own.get(_norm(p))))
    return out


def group(folder):
    """Projekt, Bericht und Hörproben fertiger Filme in den Unterordner räumen. Rückgabe: dict(n=verschobene, films=Filme)"""
    folder = os.path.abspath(os.path.expanduser(str(folder or "")))
    if not os.path.isdir(folder):
        raise CleanError("Diesen Ordner gibt es nicht.")
    try:
        done = PF.gather(folder)
    except OSError as e:
        raise CleanError(f"Das Verschieben ging nicht: {e.strerror or e}") from None
    return dict(n=len(done), films=len({PF.stem(b) if PF.is_project(b) else os.path.dirname(b) for _, b in done if PF.is_project(b)} or {os.path.dirname(b) for _, b in done}))


def sort_do(folder, rows, busy=(), say=lambda f, t="": None):
    """Einsortieren. Überschreibt nichts, Projekte finden ihre Quellen danach weiter. Rückgabe: (Zahl, [Fehler])"""
    folder, n, bad = os.path.abspath(os.path.expanduser(folder)), 0, []
    for k, x in enumerate(rows):
        say(k / max(1, len(rows)), "Filme werden einsortiert")
        to = os.path.join(folder, os.path.basename(x["to"]))
        try:
            os.makedirs(to, exist_ok=True)
            if x.get("id"):
                SH.move(x["id"], to)
            else:
                TN.move(x["path"], to, busy)
            n += 1
        except (ValueError, OSError, shutil.Error) as e:
            bad.append(f"{x['name']}: {e}")
            if os.path.isdir(to) and not os.listdir(to):
                os.rmdir(to)
    return n, bad
