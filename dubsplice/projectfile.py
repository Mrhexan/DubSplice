"""Was zu einem fertigen Film gehört, aber nicht abgespielt wird: Projektdatei, Bericht, Hörproben. Es liegt im Unterordner „DubSplice“ neben dem Film.

Bis Anfang 2027 lag alles direkt neben dem Film, und bis Ende 2026 endete die Projektdatei anders. Beides geht weiter auf."""
import os
import shutil

END = ".dubsplice.json"
OLD = ".dubsync.json"
SUB = "DubSplice"
FILMS = (".mkv", ".mp4")
MORE = (END, OLD, "_Bericht.html", "_Bericht_Report.html", "_Report.html", "_Doctor.html", "_Hoerproben", ".manifest.json", "_Schnittbericht.html", "_Debug.log")           # das gehört in den Unterordner


def is_project(name):
    return name.lower().endswith((END, OLD))


def up(base):
    """Aus dem Unterordner zum Platz des Films. Heißt der Filmordner selbst so, bleibt es dabei"""
    d, n = os.path.split(base)
    if os.path.basename(d) != SUB or any(os.path.isfile(base + e) for e in FILMS):
        return base
    return os.path.join(os.path.dirname(d), n)


def stem(path):
    """Der Pfad des Films ohne Endung, zu dem diese Projektdatei gehört"""
    return up(next((path[:-len(e)] for e in (END, OLD) if path.lower().endswith(e)), path))


def home(path):
    """Der Ordner des Films zu dieser Projektdatei"""
    return os.path.dirname(stem(os.path.abspath(path)))


def _inside(base, suffix):
    d, n = os.path.split(base)
    return os.path.join(d, SUB, n + suffix)


def find(base, suffix):
    """Datei oder Ordner zu diesem Film: im Unterordner, sonst daneben wie früher, sonst der Platz der neuen"""
    return next((p for p in (_inside(base, suffix), base + suffix) if os.path.exists(p)), _inside(base, suffix))


def place(base, suffix):
    """Wohin Neues geschrieben wird. Legt den Unterordner an"""
    p = _inside(base, suffix)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    return p


def beside(base):
    """Die Projektdatei zu diesem Namen: die vorhandene, auch am alten Platz und mit alter Endung, sonst der Pfad der neuen"""
    return next((p for e in (END, OLD) for p in (_inside(base, e), base + e) if os.path.isfile(p)), _inside(base, END))


def near(folder):
    """Namen aller Projektdateien zu Filmen in diesem Ordner"""
    out = []
    for d in (folder, os.path.join(folder, SUB)):
        try:
            out += [n for n in os.listdir(d) if is_project(n)]
        except OSError:
            pass
    return out


def written(path):
    """Nach dem Schreiben der neuen: Die am alten Platz und die mit alter Endung sind damit überholt"""
    base = stem(path)
    for p in (_inside(base, OLD), base + OLD, base + END):
        if os.path.isfile(path) and os.path.isfile(p) and not os.path.samefile(p, path):
            os.remove(p)


def now(path):
    """Eine gemerkte Datei, die inzwischen in den Unterordner gezogen ist oder von dort zurück"""
    if not path or os.path.exists(path):
        return path
    d, n = os.path.split(path)
    other = os.path.join(os.path.dirname(d), n) if os.path.basename(d) == SUB else os.path.join(d, SUB, n)
    return other if os.path.exists(other) else path


def outdated(base, suffix):
    """Dasselbe am alten Platz weg, nachdem es im Unterordner neu entstanden ist"""
    p = base + suffix
    if os.path.isdir(p) and not os.path.islink(p):
        shutil.rmtree(p, ignore_errors=True)
    elif os.path.isfile(p):
        os.remove(p)


def emptied(folder):
    """Den Unterordner weg, wenn nichts mehr darin liegt"""
    d = os.path.join(folder, SUB)
    if os.path.isdir(d) and not os.listdir(d):
        os.rmdir(d)


def gather(folder):
    """Alles, was nach alter Art neben den Filmen liegt, in die Unterordner räumen: [(alt, neu)]. Überschreibt nichts. Verlauf und Warteschlange finden sie mit now()"""
    done = []
    for d, dirs, names in os.walk(folder):
        dirs[:] = sorted(x for x in dirs if not x.startswith((".", "_", "$")) and x != SUB and not x.endswith("_Hoerproben"))
        for n in sorted(names):
            base = os.path.splitext(os.path.join(d, n))[0] if n.lower().endswith(FILMS) else next((os.path.join(d, n[:-len(e)]) for e in (END, OLD) if n.lower().endswith(e)), None)
            for e in MORE if base else ():
                old = base + e
                new = _inside(base, e)
                if os.path.exists(old) and not os.path.exists(new):
                    os.makedirs(os.path.dirname(new), exist_ok=True)
                    os.rename(old, new)
                    done.append((old, new))
    return done


def memo(folder, name):
    """Merkzettel in einem Ordner von Filmen. Einer mit altem Namen wird umbenannt."""
    new, old = os.path.join(folder, name), os.path.join(folder, name.replace("dubsplice-", "dubsync-", 1))
    if os.path.isfile(old) and not os.path.exists(new):
        try:
            os.rename(old, new)
        except OSError:
            return old
    return new
