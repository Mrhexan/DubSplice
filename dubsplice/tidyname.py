"""Originaldateien auf Wunsch sauber benennen: „Di89Wo.avi“ wird „Timber Valley War (1989) GERMAN.avi“.

Umbenannt wird nur, was der Nutzer bestätigt, nie von selbst. Jede Umbenennung steht in einem Protokoll: Sie lässt sich zurücknehmen, und Projekte,
die noch den alten Namen kennen, finden die Datei weiter."""
import json
import os
import time

from . import branding as B, ff, namesearch as N
from .jobs import safe_name

FILMS = {".mkv", ".mp4", ".m4v", ".avi", ".mov", ".ts", ".m2ts", ".mpg", ".mpeg", ".vob", ".wmv", ".webm", ".mka", ".ac3", ".eac3", ".dts", ".flac", ".wav", ".mp3", ".m4a", ".aac"}
PICTURES = {".mkv", ".mp4", ".m4v", ".avi", ".mov", ".ts", ".m2ts", ".mpg", ".mpeg", ".wmv", ".webm"}
KEEP = 5000             # so viele Umbenennungen bleiben im Protokoll


class NameError_(ValueError):
    """Fehler, dessen Text der Nutzer sehen soll"""


def _log():
    return os.path.join(B.data_dir(), "umbenannt.json")


def entries():
    try:
        with open(_log(), encoding="utf-8") as f:
            return [x for x in json.load(f) if len(x.get("files") or []) > 0]
    except (OSError, ValueError, AttributeError, TypeError):
        return []


def _save(rows):
    os.makedirs(os.path.dirname(_log()), exist_ok=True)
    with open(_log() + ".neu", "w", encoding="utf-8") as f:
        json.dump(rows[-KEEP:], f, ensure_ascii=False)
    os.replace(_log() + ".neu", _log())


def can(path):
    """Eine einzelne Filmdatei, deren Ordner beschreibbar ist? DVD-Ordner und Abbilder bleiben, wie sie sind."""
    return os.path.isfile(path) and os.path.splitext(path)[1].lower() in FILMS and os.path.basename(os.path.dirname(path)).upper() != "VIDEO_TS" and os.access(os.path.dirname(os.path.abspath(path)), os.W_OK)


def proposal(path, title, year=None, lang="", tech=True, track=0, dots=True):
    """Neuer Dateiname mit Endung. Die Sprache gehört dazu, sonst hießen beide Fassungen gleich. tech: Auflösung, Ton und Codec aus der Datei
    selbst, dazu die Quelle (WEB-DL, BluRay …), falls der alte Name sie nennt. dots: Titel.Jahr.Angaben statt Titel (Jahr) Angaben. track: Tonspur, deren Format gilt."""
    from . import titles as TT
    marks = [N.LANG_TAGS[lang]] if lang in N.LANG_TAGS else []
    if tech:
        info = ff.probe(path)
        if info["audio"]:
            fmt, ch = TT.track_format("", info["audio"][min(track, len(info["audio"]) - 1)])
        else:
            fmt, ch = "", 0
        marks = TT.tags(path if info["video"] else "", N.parse_release(os.path.basename(path)), fmt, ch, lang)
    how = dict(sep=".", year_brackets=False) if dots else dict(sep=" ", umlauts=False)
    return N.build_name(title, year, "", "", marks, movie=True, **how) + os.path.splitext(path)[1].lower()


def _family(path):
    """Die Datei und was dazugehört: Untertitel, Infodatei, Projekt mit demselben Namen"""
    d, stem = os.path.dirname(os.path.abspath(path)), os.path.splitext(os.path.basename(path))[0]
    more = [n for n in sorted(os.listdir(d)) if n != os.path.basename(path) and n.startswith(stem + ".") and os.path.splitext(n)[1].lower() in {".srt", ".ass", ".ssa", ".sub", ".idx", ".sup", ".vtt", ".nfo"}]
    return d, stem, [os.path.basename(path), *more]


def rename(path, new, busy=(), film=None, batch=None):
    """Umbenennen, new: Dateiname ohne Ordner. busy: Dateien, die gerade gebraucht werden. film: dict(id=IMDb-Nummer, title, year), das merkt sich
    DubSplice zur Datei. batch: gemeinsame Kennung, wenn mehrere auf einmal drankommen. -> neuer Pfad"""
    path = os.path.abspath(path)
    if not can(path):
        raise NameError_("Umbenennen lassen sich nur einzelne Filmdateien in einem beschreibbaren Ordner.")
    if any(p and os.path.exists(p) and os.path.samefile(p, path) for p in busy):
        raise NameError_("Ein Auftrag benutzt diese Datei noch. Benenne sie um, wenn er fertig ist.")
    ext = os.path.splitext(path)[1]
    if os.path.splitext(new)[1].lower() != ext.lower():
        new += ext
    if os.path.basename(new) != new or safe_name(os.path.splitext(new)[0]) != os.path.splitext(new)[0] or len(os.path.splitext(new)[0].strip()) < 2 or len(new.encode()) > 240:
        raise NameError_("So kann die Datei nicht heißen. Erlaubt sind Buchstaben, Ziffern und die üblichen Satzzeichen, aber keine Schrägstriche und Doppelpunkte.")
    folder, stem, names = _family(path)
    pairs = [(n, os.path.splitext(new)[0] + n[len(stem):] if i else new) for i, n in enumerate(names)]
    if pairs[0][0] == new:
        return path
    for a, b in pairs:
        t = os.path.join(folder, b)
        if os.path.exists(t) and not os.path.samefile(t, os.path.join(folder, a)):
            raise NameError_(f"Es gibt dort schon eine Datei „{b}“.")
    done = []
    try:
        for a, b in pairs:
            os.rename(os.path.join(folder, a), os.path.join(folder, b))
            done.append((a, b))
    except OSError as e:
        for a, b in reversed(done):             # ganz oder gar nicht
            os.rename(os.path.join(folder, b), os.path.join(folder, a))
        raise NameError_(f"Umbenennen ging nicht: {e.strerror or e}") from None
    _save([*entries(), dict(time=int(time.time()), folder=folder, files=pairs, size=os.path.getsize(os.path.join(folder, new)), film=film or None, **(dict(batch=batch) if batch else {}))])
    ff.dbg(f"[Name] {len(pairs)} Datei(en) umbenannt")
    return os.path.join(folder, new)


def _place(r):
    """Ordner, in dem die Dateien eines Eintrags danach liegen"""
    return r.get("to") or r["folder"]


def move(path, folder, busy=(), batch=None):
    """Quelle samt Untertiteln in einen anderen Ordner desselben Laufwerks legen. Steht im selben Protokoll wie das Umbenennen: Projekte finden sie, und es lässt sich zurücknehmen."""
    path, folder = os.path.abspath(path), os.path.abspath(folder)
    if not can(path) or not os.path.isdir(folder):
        raise NameError_("Verschieben lassen sich nur einzelne Filmdateien in beschreibbaren Ordnern.")
    if any(p and os.path.exists(p) and os.path.samefile(p, path) for p in busy):
        raise NameError_("Ein Auftrag benutzt diese Datei noch. Verschiebe sie, wenn er fertig ist.")
    old, _, names = _family(path)
    if any(os.path.exists(os.path.join(folder, n)) for n in names):
        raise NameError_(f"Im Ordner „{os.path.basename(folder)}“ gibt es schon eine Datei mit diesem Namen.")
    done = []
    try:
        for n in names:
            os.rename(os.path.join(old, n), os.path.join(folder, n))
            done.append(n)
    except OSError as e:
        for n in done:                              # ganz oder gar nicht
            os.rename(os.path.join(folder, n), os.path.join(old, n))
        raise NameError_(f"Verschieben ging nicht: {e.strerror or e}") from None
    _save([*entries(), dict(time=int(time.time()), folder=old, to=folder, files=[(n, n) for n in names], size=os.path.getsize(os.path.join(folder, names[0])), film=film_of(path) or None, **(dict(batch=batch) if batch else {}))])
    return os.path.join(folder, names[0])


def undo(path, busy=()):
    """Die Umbenennung zurücknehmen, durch die path entstanden ist. -> alter Pfad"""
    path, rows = os.path.abspath(path), entries()
    x = next((r for r in reversed(rows) if os.path.join(_place(r), r["files"][0][1]) == path), None)
    if x is None or not os.path.isfile(path):
        raise NameError_("Zu dieser Datei gibt es keine Umbenennung, die sich zurücknehmen lässt.")
    if any(p and os.path.exists(p) and os.path.samefile(p, path) for p in busy):
        raise NameError_("Ein Auftrag benutzt diese Datei noch. Benenne sie um, wenn er fertig ist.")
    todo = [(os.path.join(_place(x), b), os.path.join(x["folder"], a)) for a, b in x["files"] if os.path.exists(os.path.join(_place(x), b))]
    if any(os.path.exists(b) and not os.path.samefile(a, b) for a, b in todo):
        raise NameError_("Unter dem alten Namen gibt es inzwischen eine andere Datei.")
    for a, b in todo:
        os.rename(a, b)
    _save([r for r in rows if r is not x])
    return os.path.join(x["folder"], x["files"][0][0])


def scan(folder, key="", say=lambda f, t: None, tech=True, dots=True, online=True, most=2000):
    """Vorschläge für alle Filmdateien eines Ordners samt Unterordnern, umbenannt wird hier nichts.
    -> [dict(path, old, new, film, source, why)]; new ist leer, wenn kein Film eindeutig passt. Was schon so heißt, fehlt."""
    from concurrent.futures import ThreadPoolExecutor
    from . import titles as TT
    files = []
    for d, subs, names in os.walk(folder):
        subs[:] = sorted(x for x in subs if not x.startswith((".", "_")) and x.upper() not in ("VIDEO_TS", "BDMV", "AUDIO_TS"))
        files += [os.path.join(d, n) for n in sorted(names) if not n.startswith(".") and can(os.path.join(d, n)) and os.path.splitext(n)[1].lower() in PICTURES]
        if len(files) > most:
            raise NameError_(f"In diesem Ordner liegen mehr als {most} Filme. Wähle einen Unterordner.")
    done = [0]

    def one(p):
        if ff.CANCEL.is_set():
            return None
        x = dict(path=p, old=os.path.basename(p), new="", film=None, source="", why="")
        try:
            secs = ff.probe(p)["duration"]
            c = TT.best(p, "", secs, key, online)
            if c is None:
                x["why"] = "Serienfolge, dafür gibt es die Suche beim Anpassen" if N.parse_release(x["old"])["code"] else "kein eindeutiger Film gefunden"
            else:
                x.update(new=proposal(p, c.title, c.year, _lang(p), tech, 0, dots), source=c.source, film=dict(id=c.ids["IMDB"], title=c.title, year=c.year) if c.ids.get("IMDB") else None)
        except (OSError, RuntimeError, ValueError, KeyError) as e:
            ff.dbg(f"[Name] {x['old']}: {e}")
            x["why"] = "nicht lesbar oder keine Antwort aus dem Netz"
        done[0] += 1
        say(done[0] / len(files), f"{done[0]} von {len(files)} Dateien nachgeschlagen")
        return x
    with ThreadPoolExecutor(4) as ex:
        out = list(ex.map(one, files))
    if ff.CANCEL.is_set():
        raise ff.Cancelled()
    taken = {}
    for x in out:                               # zwei Dateien mit demselben neuen Namen: beide zeigen, aber nicht vorschlagen
        if x["new"]:
            taken.setdefault((os.path.dirname(x["path"]), x["new"].lower()), []).append(x)
    for xs in taken.values():
        if len(xs) > 1:
            for x in xs:
                x["why"] = "mehrere Dateien bekämen denselben Namen"
    return [x for x in out if x["new"] != x["old"]]


def _lang(path):
    """Sprache der ersten Tonspur, falls die Datei sie nennt"""
    from . import translate as TR
    a = ff.probe(path)["audio"]
    return (TR.lang_from_tag(a[0]["lang"]) or "") if a else ""


def rename_all(rows, busy=()):
    """rows: [(Pfad, neuer Name, Film oder None)]. -> dict(batch, done=[(alt, neu)], failed=[(alt, Grund)])"""
    batch, done, failed = f"{time.time():.3f}", [], []
    for p, new, film in rows:
        try:
            q = rename(p, new, busy, film, batch)
            if q != os.path.abspath(p):
                done.append((os.path.basename(p), os.path.basename(q)))
        except NameError_ as e:
            failed.append((os.path.basename(p), str(e)))
    return dict(batch=batch, done=done, failed=failed)


def undo_all(batch, busy=()):
    """Alles aus einem Durchgang zurücknehmen. -> dict(done, failed)"""
    done, failed = 0, []
    for r in [r for r in reversed(entries()) if r.get("batch") == batch]:
        try:
            undo(os.path.join(_place(r), r["files"][0][1]), busy)
            done += 1
        except NameError_ as e:
            failed.append((r["files"][0][1], str(e)))
    return dict(done=done, failed=failed)


def film_of(path, size=None):
    """dict(id, title, year), wenn beim Umbenennen feststand, welcher Film das ist, sonst None. Auch nach dem Verschieben in einen anderen Ordner."""
    name = os.path.basename(path)
    for r in reversed(entries()):
        if r.get("film") and r["files"][0][1] == name and (size is None or r.get("size") == size):
            return r["film"]
    return None


def now(path):
    """Wie heißt die Datei heute? Für Projekte, die noch den alten Namen kennen."""
    if not path or os.path.exists(path):
        return path
    p = os.path.abspath(path)
    for r in entries():                         # der Reihe nach, eine Datei kann mehrmals umbenannt worden sein
        for a, b in r["files"]:
            if os.path.join(r["folder"], a) == p:
                p = os.path.join(_place(r), b)
                break
    return p if os.path.exists(p) else path
