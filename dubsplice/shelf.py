"""Verlauf pflegen: fertige Filme verschieben und wiederfinden, welche Quelle wird noch gebraucht, was fällt an einem neuen Auftrag auf."""
import json
import os
import re
import shutil
import time

from . import ff, issues as IS, projectfile as PF, store as ST, tidyname as TN

ENDS = (".", "_")                   # so geht der Name bei Bericht, Projekt, Hörproben und Untertiteln weiter


def _same(a, b):
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def sources(e):
    """Quelldateien eines Eintrags: [dict(path, size, mtime)]. Ältere Einträge verraten sie nur in ihrer Projektdatei."""
    if e.get("sources"):
        return [dict(x, path=TN.now(x["path"])) for x in e["sources"]]
    try:
        with open(e.get("project") or "", encoding="utf-8") as f:
            return [dict(x, path=TN.now(x["path"])) for x in json.load(f)["sources"].values() if x.get("path")]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return []


def needed_by(path):
    """Fertige Filme, die aus dieser Datei entstanden sind: [Eintrag]"""
    return [e for e in ST.history() if any(_same(x["path"], path) for x in sources(e))]


def changed(e):
    """Quelldateien, die seit dem Rechnen ersetzt oder verändert wurden: [Pfad]"""
    out = []
    for x in sources(e):
        try:
            if x.get("size") and os.path.getsize(x["path"]) != x["size"]:
                out.append(x["path"])
        except OSError:
            pass                    # fehlt: Das ist keine Änderung, vielleicht ist nur das Laufwerk nicht da
    return out


def earlier(*paths):
    """Fertige Filme aus genau diesen Quellen: [Eintrag]"""
    out = []
    for e in ST.history():
        s = [] if e["clip"] else sources(e)
        if s and all(any(_same(x["path"], p) for x in s) for p in paths):
            out.append(e)
    return out


def last_time(*paths):
    """Note und Befunde der jüngsten fertigen Fassung aus diesen Quellen, für den Vergleich im Bericht. None ohne Vorgänger"""
    e = max(earlier(*paths), key=lambda x: x["time"], default=None)
    return dict(total=(e.get("grade") or {}).get("total"), titles=[x["title"] for x in e.get("diag") or [] if x.get("level")], time=time.strftime("%d.%m.%Y, %H:%M", time.localtime(e["time"]))) if e else None


def family(output):
    """Der Film und alles, was zu ihm gehört: Bericht, Projekt, Hörproben, Untertitel. Andere Fassungen („Film - Lange Fassung“) bleiben."""
    folder, stem = os.path.dirname(output), os.path.splitext(os.path.basename(output))[0]
    out = []
    for d in (folder, os.path.join(folder, PF.SUB)):
        try:
            names = os.listdir(d)
        except OSError:
            continue
        out += [os.path.join(d, n) for n in sorted(names) if d == folder and n == os.path.basename(output) or n.startswith(stem) and n[len(stem):].startswith(ENDS)]
    return out


def _size(p):
    return sum(os.path.getsize(os.path.join(d, f)) for d, _, fs in os.walk(p) for f in fs) if os.path.isdir(p) else os.path.getsize(p)


def _repoint(hid, folder):
    """Eintrag auf den neuen Ordner umschreiben"""
    xs = ST._read("verlauf.json")
    for x in xs:
        if x.get("id") != hid:
            continue
        old = os.path.dirname(x["output"])
        for k in ("report", "project", "output"):
            if x.get(k) and any(_same(os.path.dirname(x[k]), d) for d in (old, os.path.join(old, PF.SUB))):
                new = PF.now(os.path.join(folder, os.path.relpath(x[k], old)))
                if k == "output" or os.path.exists(new):
                    x[k] = new
    ST._write("verlauf.json", xs)


def move(hid, folder):
    """Fertigen Film samt allem, was dazugehört, in einen anderen Ordner verschieben. Überschreibt nichts. Rückgabe: [neue Pfade]"""
    e = next((x for x in ST.history() if x["id"] == hid), None)
    if e is None or not e["there"]:
        raise ValueError("Diese Datei gibt es nicht mehr.")
    if not folder or not os.path.isdir(os.path.expanduser(str(folder))):
        raise ValueError("Diesen Ordner gibt es nicht.")
    folder = os.path.abspath(os.path.expanduser(str(folder)))
    old, files = os.path.dirname(e["output"]), family(e["output"])
    if _same(old, folder):
        raise ValueError("Der Film liegt schon in diesem Ordner.")
    new = [os.path.join(folder, os.path.relpath(p, old)) for p in files]
    there = [os.path.basename(p) for p in new if os.path.exists(p)]
    if there:
        raise ValueError("Im Zielordner gibt es schon: " + ", ".join(there[:3]))
    if os.stat(folder).st_dev != os.stat(old).st_dev and shutil.disk_usage(folder).free < 1.02 * sum(map(_size, files)):
        raise ValueError("Auf dem Ziel ist nicht genug Platz.")
    done = []
    try:
        for p, q in zip(files, new):
            os.makedirs(os.path.dirname(q), exist_ok=True)
            shutil.move(p, q)
            done.append((p, q))
    except OSError as x:
        for p, q in done:                               # lieber alles am alten Platz als halb und halb
            shutil.move(q, p)
        raise ValueError(f"Das Verschieben ging nicht: {x.strerror or x}") from None
    PF.emptied(old)
    _repoint(hid, folder)                               # Notizen hängen an Name und Größe, sie wandern von selbst mit
    return new


AGAIN = re.compile(r" \(ergänzt\)(?: \d+)?$")


def before(output):
    """Der Film, aus dem diese ergänzte Fassung entstanden ist, sofern er noch daneben liegt. Sonst None"""
    stem, ext = os.path.splitext(output)
    old = AGAIN.sub("", stem)
    while AGAIN.search(old):                    # aus einer schon ergänzten noch einmal ergänzt
        old = AGAIN.sub("", old)
    p = old + ext
    return p if old != stem and os.path.isfile(p) else None


def take_over(hid):
    """Die ergänzte Fassung ersetzt die bisherige: Diese kommt samt Bericht und Projekt in den Papierkorb, die neue bekommt ihren Namen. -> neuer Pfad"""
    from . import cleanup as CU
    e = next((x for x in ST.history() if x["id"] == hid), None)
    if e is None or not e["there"]:
        raise ValueError("Diese Datei gibt es nicht mehr.")
    new = e["output"]
    old = before(new)
    if not old:
        raise ValueError("Zu diesem Film liegt keine frühere Fassung daneben.")
    a, b = ff.probe(old), ff.probe(new)
    if abs(a["duration"] - b["duration"]) > 3 or not b["audio"] or bool(a["video"]) != bool(b["video"]):
        raise ValueError("Die beiden Fassungen sind verschieden lang. Ersetzt wird nur eine, die denselben Film vollständig enthält.")
    olds, news = family(old), family(new)
    was, now = os.path.splitext(os.path.basename(new))[0], os.path.splitext(os.path.basename(old))[0]
    for p in olds:
        CU.trash(p)
    folder, done = os.path.dirname(new), []
    try:
        for p in news:
            q = os.path.join(os.path.dirname(p), now + os.path.basename(p)[len(was):])
            os.rename(p, q)
            done.append((p, q))
    except OSError as x:
        for p, q in done:
            os.rename(q, p)
        raise ValueError(f"Umbenennen ging nicht: {x.strerror or x}. Die frühere Fassung liegt im Papierkorb.") from None
    names, xs = {os.path.normcase(p): q for p, q in done}, ST._read("verlauf.json")
    xs = [x for x in xs if x.get("id") == hid or not _same(x.get("output") or "", old)]
    for x in xs:
        if x.get("id") == hid:
            for k in ("output", "report", "project"):
                x[k] = names.get(os.path.normcase(x.get(k) or ""), x.get(k))
    ST._write("verlauf.json", xs)
    return old


def relocate(folder, say=lambda f, t="": None):
    """Filme aus dem Verlauf, die nicht mehr an ihrem Platz liegen, in einem Ordner suchen: gleicher Name, gleiche Größe oder Länge. Rückgabe: [(Name, neuer Ordner)]"""
    lost = {os.path.normcase(os.path.basename(e["output"])): e for e in reversed(ST.history()) if not e["there"]}
    out = []
    if not lost:
        return out
    for n, (d, dirs, files) in enumerate(os.walk(folder)):
        dirs[:] = [x for x in dirs if not x.startswith(".")]
        if ff.CANCEL.is_set():
            raise ff.Cancelled()
        if n % 20 == 0:
            say(0.0, d)
        for f in files:
            e = lost.get(os.path.normcase(f))
            if not e:
                continue
            p = os.path.join(d, f)
            try:
                ok = os.path.getsize(p) == e["bytes"] if e.get("bytes") else abs(ff.probe(p)["duration"] - (e.get("dur") or 0)) < 3
            except (OSError, RuntimeError, ValueError):
                continue
            if ok:
                _repoint(e["id"], d)
                out.append((f, d))
                del lost[os.path.normcase(f)]
    return out


def missing():
    """Quellen fertiger Filme, die nicht da sind: [dict(path, size, dur, films, drive)]"""
    out = {}
    for e in ST.history():
        if e["clip"] or not e["has_project"]:
            continue
        try:
            with open(e["project"], encoding="utf-8") as f:
                d = json.load(f)
            for n, long in (("en", d.get("E_dur")), ("de", None)):
                x = d["sources"][n]
                if x.get("path") and x.get("size") and not os.path.exists(TN.now(x["path"])):
                    r = out.setdefault(os.path.normcase(x["path"]), dict(path=x["path"], size=x["size"], dur=long, films=[], drive=TN.drive(TN.last(x["path"]))))
                    r["films"].append(os.path.splitext(os.path.basename(e["output"]))[0])
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
    return sorted(out.values(), key=lambda r: (r["drive"] or "", r["path"]))


def refind(folder, say=lambda f, t="": None):
    """Fehlende Quellen in einem Ordner suchen, auch umbenannte: Die Größe muss auf das Byte stimmen, und bei der Referenz die Länge. -> [(alter Name, neuer Pfad)]"""
    want = {}
    for r in missing():
        want.setdefault(r["size"], []).append(r)
    out = []
    for n, (d, dirs, files) in enumerate(os.walk(folder)):
        if not want:
            break
        dirs[:] = [x for x in dirs if not x.startswith((".", "$"))]
        if ff.CANCEL.is_set():
            raise ff.Cancelled()
        if n % 20 == 0:
            say(0.0, d)
        for f in files:
            p = os.path.join(d, f)
            try:
                size = os.path.getsize(p)
                if size not in want or os.path.islink(p):
                    continue
                i = ff.probe(p)
                r = next((r for r in want[size] if i["audio"] and (r["dur"] is None or abs(i["duration"] - r["dur"]) < 3)), None)
            except (OSError, RuntimeError, ValueError, KeyError):
                continue
            if r:
                TN.found(r["path"], p)
                out.append((os.path.basename(r["path"]), p))
                want[size].remove(r)
                if not want[size]:
                    del want[size]
    return out


def odd(job):
    """Was an einem neuen Auftrag auffällt, in ganzen Sätzen. Nichts davon ist verboten."""
    out = []
    en, de = ff.probe(job.en_path), ff.probe(job.de_path)
    da = de["audio"][min(job.de_track, len(de["audio"]) - 1)]
    if da["channels"] > 2 and not job.extra_tracks and any(x["channels"] == 2 for x in ff.twins(de, da["rel"])):
        out.append("Die Datei hat dieselbe Sprache auch in Stereo. Bei alten Filmen ist 5.1 oft nachträglich erzeugt und klingt dann blechern. Unter der Tonspur lassen sich beide anhören.")
    for e in earlier(job.en_path, job.de_path)[:1]:
        t = (e.get("grade") or {}).get("total")
        out.append(f"Diese beiden Dateien hast du am {time.strftime('%d.%m.%Y', time.localtime(e['time']))} schon angepasst" + (f" ({t} Punkte)." if t is not None else "."))
        if changed(e):
            out.append("Seitdem wurde eine der beiden Dateien verändert.")
    far = abs(en["duration"] - de["duration"])
    if job.no_cuts and far > 90 and min(abs(en["duration"] / de["duration"] - r) for r in (25 / 23.976, 23.976 / 25)) > 0.01:
        out.append(f"„Keine Schnitte“ ist gewählt, die Fassungen sind aber {ff.fmt_time(far, ms=False)} verschieden lang.")
    if {"5.1": 6, "7.1": 8}.get(job.channels, 0) > da["channels"]:
        have = "nur einen Kanal" if da["channels"] == 1 else f"nur {da['channels']} Kanäle"
        out.append(f"Der Ton hat {have}, geschrieben würde {job.channels}. Echter Raumklang entsteht so nicht, nur eine größere Datei.")
    if job.container == "mp4" and any(not s["text"] for s in en["subs"]):
        out.append("MP4 nimmt die Bild-Untertitel der Referenz nicht auf. Mit MKV bleiben sie erhalten.")
    if not job.dialog_check and not job.video_match:
        out.append("Bildvergleich und Nachprüfen der Dialoge sind beide ausgeschaltet. Fehler fallen dann erst beim Ansehen auf.")
    if job.ref_lang == job.adj_lang:
        out.append("Beide Fassungen haben dieselbe Sprache. Stimmt das?")
    return out
