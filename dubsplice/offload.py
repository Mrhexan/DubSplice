"""Quellen fertiger Filme auf eine andere Platte auslagern. Projekte und Verlauf finden sie dort weiter, solange die Platte angeschlossen ist.

Gelöscht wird eine Quelle erst, wenn ihre Kopie von der anderen Platte zurückgelesen und gleich ist und der neue Platz im Protokoll steht."""
import errno
import hashlib
import os
import shutil
import time

from . import ff, tidyname as TN

CHUNK = 8 << 20
LITTER = {".ds_store", "thumbs.db", "desktop.ini"}            # damit gilt ein Ordner noch als leer
SPARE = 200_000_000             # Bytes, die auf dem Ziel frei bleiben


class OffloadError(ValueError):
    """Fehler, dessen Text der Nutzer sehen soll"""


def _disk(path):
    return os.stat(path).st_dev


def _uncached(f):
    """Beim Nachlesen soll die Platte antworten und nicht der Arbeitsspeicher. Unter Windows geht das nicht so einfach"""
    try:
        if hasattr(os, "posix_fadvise"):
            os.posix_fadvise(f.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
        else:
            import fcntl
            fcntl.fcntl(f.fileno(), fcntl.F_NOCACHE, 1)
    except (ImportError, AttributeError, OSError):
        pass


def _read(path, step, out=None, fresh=False):
    """Prüfsumme einer Datei, und nebenher nach out kopieren"""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        if fresh:
            _uncached(f)
        while b := f.read(CHUNK):
            if ff.CANCEL.is_set():
                raise ff.Cancelled()
            h.update(b)
            if out:
                out.write(b)
            step(len(b))
    return h.digest()


def _copy(src, dst, step):
    """src nach dst, geprüft. True, wenn dst neu entstand. Liegt dort schon genau diese Datei, genügt das"""
    size = os.path.getsize(src)
    if os.path.exists(dst):
        if os.path.isfile(dst) and os.path.getsize(dst) == size and _read(src, step) == _read(dst, step, fresh=True):
            return False
        raise OffloadError(f"Am Ziel gibt es schon eine andere Datei „{os.path.basename(dst)}“.")
    part = dst + ".teil"
    try:
        with open(part, "wb") as f:
            want = _read(src, step, f)
            f.flush()
            os.fsync(f.fileno())
        if _read(part, step, fresh=True) != want:
            raise OffloadError(f"Die Kopie von „{os.path.basename(src)}“ ist nicht gleich wie das Original. Das Original bleibt, prüfe die Zielplatte.")
        st = os.stat(src)
        os.utime(part, ns=(st.st_atime_ns, st.st_mtime_ns))         # am Datum erkennt DubSplice gemerkte Messungen wieder
        os.rename(part, dst)
        return True
    finally:
        if os.path.exists(part):
            os.remove(part)


def _tidy(d, top):
    """Leer gewordene Ordner weg, höchstens bis unter den gewählten"""
    while len(d) > len(top) and d.startswith(top):
        try:
            names = os.listdir(d)
            if any(n.lower() not in LITTER for n in names):
                return
            for n in names:
                os.remove(os.path.join(d, n))
            os.rmdir(d)
        except OSError:
            return
        d = os.path.dirname(d)


def _why(e):
    if e.errno == errno.ENOSPC:
        return "Auf der Zielplatte ist kein Platz mehr."
    if e.errno == errno.EFBIG:
        return "Die Datei ist zu groß für die Zielplatte. Mit FAT32 gehen nur 4 GB je Datei, formatiere sie als exFAT."
    return e.strerror or str(e)


def _one(src, top, to, busy, step):
    """Eine Quelle samt Untertiteln. Ganz oder gar nicht"""
    old, _, names = TN._family(src)
    new = os.path.join(to, os.path.relpath(old, top)) if old != top else to
    was, made = {n: os.stat(os.path.join(old, n)) for n in names}, []
    fresh = []                          # neu angelegte Ordner
    d = new
    while not os.path.isdir(d):
        fresh.append(d)
        d = os.path.dirname(d)
    os.makedirs(new, exist_ok=True)
    rows = None
    try:
        for n in names:
            if _copy(os.path.join(old, n), os.path.join(new, n), step):
                made.append(os.path.join(new, n))
        if any(p and os.path.exists(p) and os.path.samefile(p, src) for p in busy()):
            raise OffloadError("Ein Auftrag benutzt diese Datei inzwischen.")
        if any((s.st_size, s.st_mtime_ns) != (was[n].st_size, was[n].st_mtime_ns) for n in names for s in [os.stat(os.path.join(old, n))]):
            raise OffloadError("Die Datei hat sich während des Kopierens verändert.")
        rows = TN.entries()
        TN._save([*rows, dict(time=int(time.time()), folder=old, to=new, files=[(n, n) for n in names], size=was[names[0]].st_size, film=TN.film_of(src) or None, disk=True)])
        os.remove(src)
    except BaseException:
        if rows is not None:
            TN._save(rows)
        for p in made:
            os.remove(p)
        for d in fresh:
            if os.path.isdir(d) and not os.listdir(d):
                os.rmdir(d)
        raise
    for n in names[1:]:
        try:
            os.remove(os.path.join(old, n))
        except OSError as e:
            ff.dbg(f"[Auslagern] {n}: {e}")
    _tidy(old, top)


def run(folder, to, paths, found, busy=lambda: (), say=lambda f, t="": None):
    """Diese Quellen nach to verschieben, die Ordner darunter bleiben dieselben. found: Ergebnis von cleanup.scan, busy: Dateien, die gerade gebraucht werden.
    Rückgabe: dict(n, bytes, bad=[Fehler], stopped)"""
    folder = os.path.abspath(os.path.expanduser(str(folder or "")))
    if not str(to or "").strip():
        raise OffloadError("Wähle zuerst, wohin die Quellen sollen.")
    to = os.path.abspath(os.path.expanduser(str(to)))
    if not os.path.isdir(folder) or not os.path.isdir(to):
        raise OffloadError("Diesen Ordner gibt es nicht.")
    may = {x["path"]: x["size"] for x in found if x.get("move")}
    todo, bad = [p for p in dict.fromkeys(paths) if p in may and os.path.isfile(p)], []
    bad += [f"{os.path.basename(p)} lässt sich nicht auslagern." for p in dict.fromkeys(paths) if p not in todo]
    if not todo:
        raise OffloadError("Kreuze mindestens eine Datei an.")
    if any(_disk(p) == _disk(to) for p in todo):
        raise OffloadError("Das Ziel liegt auf derselben Platte. Platz wird so keiner frei.")
    if not os.access(to, os.W_OK):
        raise OffloadError("In diesen Ordner lässt sich nicht schreiben.")
    total = sum(may[p] for p in todo)
    if shutil.disk_usage(to).free < total + SPARE:
        raise OffloadError(f"Auf der Zielplatte fehlt Platz: Gebraucht werden {total / 1e9:.1f} GB, frei sind {shutil.disk_usage(to).free / 1e9:.1f} GB.")
    n, size, ready, stopped, began = 0, 0, 0, False, time.time()
    for k, p in enumerate(todo):
        done = [ready]

        def step(b):
            done[0] += b
            f = min(1.0, done[0] / (2 * total))
            left = (time.time() - began) * (1 - f) / f if f > .01 else 0
            say(f, f"{k + 1} von {len(todo)}: {os.path.basename(p)}" + (f", noch etwa {max(1, round(left / 60))} min" if left else ""))
        try:
            _one(p, folder, to, busy, step)
            n, size = n + 1, size + may[p]
        except ff.Cancelled:
            stopped = True
            break
        except (OSError, ValueError) as e:
            why = _why(e) if isinstance(e, OSError) else str(e)
            bad.append(f"{os.path.basename(p)} bleibt, wo sie ist. {why}")
            if isinstance(e, OSError) and not os.path.isdir(to):
                bad.append("Die Zielplatte ist nicht mehr da.")
                break
        ready += 2 * may[p]
    return dict(n=n, bytes=size, bad=bad, stopped=stopped)
