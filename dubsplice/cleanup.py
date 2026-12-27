"""Aufräumen: welche Quellen kein fertiger Film mehr braucht, ausgelesene DVD-Ordner, und alles in Ordner je Titel einsortieren.

Hier wird nur vorgeschlagen. In den Papierkorb kommt ausschließlich, was der Nutzer selbst ankreuzt, und nie eine Datei, die ein fertiger Film oder ein
wartender Auftrag noch braucht."""
import os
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


def scan(folder, busy=(), say=lambda f, t="": None):
    """Was wird in diesem Ordner noch gebraucht? [dict(path, size, kind, why)], kind: free (kein fertiger Film braucht es), dvd (vollständig ausgelesen) oder used"""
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
    out = []
    for n, p in enumerate([*films, *dvds]):
        say((n + 1) / (len(films) + len(dvds) + 1), "Es wird nachgesehen, was noch gebraucht wird")
        k = _norm(p)
        if k in done:
            continue
        x = dict(path=p, name=os.path.relpath(p, folder), size=SH._size(p))
        mkv = _ripped(p) if p in dvds else None
        rip = _norm(_target(p)) if p in dvds and not mkv and _target(p) else None          # ausgelesene MKV schon gelöscht: Dann ist der DVD-Ordner selbst die Quelle
        if k in waits:
            out.append(dict(x, kind="used", why="Ein Auftrag wartet darauf."))
        elif k in used:
            out.append(dict(x, kind="used", why="Quelle von: " + ", ".join(dict.fromkeys(used[k]))))
        elif rip in used:
            out.append(dict(x, kind="used", why="Quelle von: " + ", ".join(dict.fromkeys(used[rip])) + ". Die ausgelesene Datei ist nicht mehr da."))
        elif os.path.dirname(k) in homes or any(n.endswith(PF.END) and os.path.splitext(os.path.basename(p))[0].startswith(PF.stem(n)) for n in os.listdir(os.path.dirname(p))):
            out.append(dict(x, kind="used", why="Liegt bei einem fertigen Film, zum Beispiel als weitere Fassung."))
        elif not mkv and (home := _finished_beside(os.path.dirname(p), shelves)):
            out.append(dict(x, kind="used", why=f"Zu diesem Film gibt es schon einen fertigen im Ordner „{os.path.basename(home)}“. Vermutlich ist das seine Quelle."))
        elif mkv:
            out.append(dict(x, kind="dvd", why=f"Vollständig ausgelesen in {os.path.basename(mkv)}"))
        else:
            out.append(dict(x, kind="free", why="Aus dieser Datei ist noch kein fertiger Film entstanden, oder er steht nicht mehr in der Liste."))
    return sorted(out, key=lambda x: ({"dvd": 0, "free": 1, "used": 2}[x["kind"]], -x["size"]))


# ---------------------------------------------------------------------------- Papierkorb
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
        try:
            trash(p)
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
