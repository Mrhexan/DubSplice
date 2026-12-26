"""Mehrteilige Quellen (CD1/CD2, Band 1/2): Teile finden und zu einer Datei verbinden, ohne neu zu kodieren.

Eine Überlappung oder Lücke am Wechsel stört nicht: Die Analyse findet dort einfach einen anderen Versatz, doppelter Ton bleibt ungenutzt."""
import os
import re
import tempfile

from . import ff

TOKEN = re.compile(r"(?i)(?<![a-z0-9])(cd|dvd|disc|disk|teil|part|pt|band|tape|reel)([ ._-]?)([1-9]|[ab])(?![a-z0-9])")


class PartError(RuntimeError):
    """Fehler, dessen Text der Benutzer sehen soll."""


def siblings(path):
    """Alle Teile der Aufnahme, zu der path gehört, der Reihe nach. Weniger als zwei: [] """
    d, name = os.path.split(os.path.abspath(path))
    stem, ext = os.path.splitext(name)
    ms = list(TOKEN.finditer(stem))
    if not ms:
        return []
    m = ms[-1]
    rows = "ab" if m[3].lower() in "ab" else "123456789"
    try:
        have = {n.lower(): n for n in os.listdir(d)}
    except OSError:
        return []
    out = []
    for x in rows:
        n = (stem[:m.start(3)] + x + stem[m.end(3):] + ext).lower()
        if n not in have:
            break
        out.append(os.path.join(d, have[n]))
    return out if len(out) >= 2 and os.path.normcase(os.path.abspath(path)) in map(os.path.normcase, out) else []


def target(paths):
    d, name = os.path.split(os.path.abspath(paths[0]))
    stem = os.path.splitext(name)[0]
    ms = list(TOKEN.finditer(stem))
    if ms:
        stem = (stem[:ms[-1].start()].rstrip(" ._-([") + stem[ms[-1].end():].lstrip(")]")).strip(" ._-") or stem
    return os.path.join(d if os.access(d, os.W_OK) else os.path.expanduser("~"), stem + " (alle Teile).mkv")


def _shape(i):
    v = i["video"][0] if i["video"] else {}
    return (v.get("codec"), v.get("width"), v.get("height")), [(a["codec"], a["channels"], a["sample_rate"]) for a in i["audio"]]


def join(paths, log=lambda m: None, progress=lambda f, t="": None, out=None):
    """Teile verbinden. Rückgabe: Pfad der MKV; eine schon vorhandene passende wird wiederverwendet."""
    if len(paths) < 2 or any(not os.path.isfile(p) for p in paths):
        raise PartError("Zum Verbinden braucht es mindestens zwei vorhandene Dateien.")
    infos = [ff.probe(p) for p in paths]
    if any(_shape(i) != _shape(infos[0]) for i in infos):
        raise PartError("Die Teile sind verschieden aufgebaut (Bildgröße, Bild- oder Tonformat) und lassen sich nicht ohne Neukodieren verbinden.")
    total, out = sum(i["duration"] for i in infos), out or target(paths)
    if os.path.isfile(out):
        if abs(ff.probe(out)["duration"] - total) < 3 and os.path.getmtime(out) >= max(os.path.getmtime(p) for p in paths):
            log(f"Die Teile sind schon verbunden: {os.path.basename(out)}")
            return out
        raise PartError(f"Es gibt schon eine andere Datei „{os.path.basename(out)}“. Bitte umbenennen oder verschieben.")
    with tempfile.TemporaryDirectory(prefix="dubsplice_") as td:
        lst, tmp = os.path.join(td, "teile.txt"), out + ".teil"
        with open(lst, "w", encoding="utf-8") as f:
            f.write("ffconcat version 1.0\n" + "".join("file '" + os.path.abspath(p).replace("\\", "/").replace("'", "'\\''") + "'\n" for p in paths))
        try:
            ff.run_progress([ff.FFMPEG, "-v", "error", "-y", "-nostdin", "-fflags", "+genpts", "-f", "concat", "-safe", "0", "-i", lst, "-map", "0:V?", "-map", "0:a", "-c", "copy", "-f", "matroska", tmp], total,
                            lambda f: progress(f, f"{len(paths)} Teile werden verbunden"))
            if abs(ff.probe(tmp)["duration"] - total) > max(3.0, 0.01 * total):
                raise PartError("Die verbundene Datei ist unvollständig. Vielleicht ist einer der Teile beschädigt.")
            os.replace(tmp, out)
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
    log(f"{len(paths)} Teile verbunden: {os.path.basename(out)}, {ff.fmt_time(total, ms=False)}")
    return out
