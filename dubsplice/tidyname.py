"""Originaldateien auf Wunsch sauber benennen: „Di89Wo.avi“ wird „Timber Valley War (1989) GERMAN.avi“.

Umbenannt wird nur, was der Nutzer bestätigt, nie von selbst. Jede Umbenennung steht in einem Protokoll: Sie lässt sich zurücknehmen, und Projekte,
die noch den alten Namen kennen, finden die Datei weiter."""
import json
import os
import re
import threading
import time

from . import branding as B, ff, namesearch as N
from .jobs import safe_name

FILMS = {".mkv", ".mk3d", ".divx", ".evo", ".rmvb", ".rm", ".dv", ".dvr-ms", ".mp4", ".m4v", ".avi", ".asf", ".mxf", ".mov", ".qt", ".ts", ".m2ts", ".trp", ".tp", ".rec", ".mpg", ".mpeg", ".vob", ".wmv", ".webm", ".mka", ".ac3", ".eac3", ".dts", ".flac", ".wav", ".mp3", ".m4a", ".aac"}
PICTURES = {".mkv", ".mk3d", ".divx", ".evo", ".rmvb", ".rm", ".dv", ".dvr-ms", ".asf", ".mxf", ".qt", ".mp4", ".m4v", ".avi", ".mov", ".ts", ".m2ts", ".trp", ".tp", ".rec", ".mpg", ".mpeg", ".wmv", ".webm"}
SOUND = {"ac3": "AC3", "eac3": "E-AC3", "aac": "AAC", "mp3": "MP3", "flac": "FLAC", "opus": "OPUS", "dts": "DTS"}         # andere stehen nicht im Namen
KEEP = 5000             # so viele Umbenennungen bleiben im Protokoll
NO_CUT = {"REPACK", "PROPER", "iNTERNAL", "READNFO", "FS", "WS", "COMPLETE"}           # keine Schnittfassungen
FIELDS = ("title", "original", "year", "edition", "language", "resolution", "source", "audio", "codec", "minutes", "group")        # Felder der eigenen Vorlage
PARTS = ("edition", "language", "resolution", "source", "audio", "codec", "group")               # was sich einzeln an- und abwählen lässt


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


def check_template(t):
    """Eigene Vorlage prüfen. Leer: die übliche Form."""
    t = str(t or "").strip()
    if not t:
        return ""
    if [f for f in re.findall(r"{(\w+)}", t) if f not in FIELDS] or not {"title", "original"} & set(re.findall(r"{(\w+)}", t)) or re.search(r'[<>:"/\\|?*{}]', re.sub(r"{\w+}", "", t)):
        raise NameError_("Die Vorlage braucht {title} oder {original} und darf sonst nur diese Felder enthalten: " + ", ".join("{%s}" % f for f in FIELDS))
    return t


def _fill(t, parts):
    """Vorlage ausfüllen. Leere Felder nehmen ihre Klammern und Trennzeichen mit."""
    s = re.sub(r"{(\w+)}", lambda m: str(parts.get(m[1]) or "\0"), t)
    s = re.sub(r"[(\[]\s*\0(?:[ ._-]*\0)*\s*[)\]]", "\0", s)
    s = re.sub(r"[ ._-]*\0", "", s)
    s = re.sub(r"([(\[])[ ._-]+", r"\1", s)
    return re.sub(r" {2,}", " ", re.sub(r"\.{2,}", ".", s)).strip(" .-_")


def check_parts(x):
    """Auswahl der Angaben im Namen. None: die übliche Form, also alles außer dem Gruppennamen"""
    if x is None:
        return None
    x = [t.strip() for t in x.split(",") if t.strip()] if isinstance(x, str) else list(x)
    if set(x) - set(PARTS):
        raise NameError_("Diese Angaben gibt es: " + ", ".join(PARTS))
    return frozenset(x)


def _kind(tag, groups):
    """Zu welcher Angabe gehört dieses Kennzeichen?"""
    if tag in groups.get("Video", ()):
        return "resolution" if tag in N.RES_TAGS or tag in N.HDR_TAGS else "codec"
    return next((k for k, names in (("edition", ("Edition",)), ("language", ("Sprache",)), ("audio", ("Ton",)), ("source", ("Quelle", "Streaming"))) if any(tag in groups.get(n, ()) for n in names)), "")


def proposal(path, title, year=None, lang="", tech=True, track=0, dots=True, template="", original="", minutes=0, parts=None):
    """Neuer Dateiname mit Endung. Die Sprache gehört dazu, sonst hießen beide Fassungen gleich. tech: Auflösung, Ton und Codec aus der Datei
    selbst, dazu die Quelle (WEB-DL, BluRay …), falls der alte Name sie nennt. dots: Titel.Jahr.Angaben statt Titel (Jahr) Angaben. track: Tonspur, deren Format gilt.
    parts: nur diese Angaben (siehe PARTS), None: die übliche Form. „group“ behält den Gruppennamen vom Ende des alten Namens.
    template: eigener Aufbau, geht vor. minutes: Laufzeit in den Namen, wenn sich zwei Fassungen sonst gleichen."""
    from . import titles as TT
    old = N.parse_release(os.path.basename(path))
    old["group"] = old["group"] or N.parse_release(re.sub(r"\s*\[[^\]]*\]$", "", os.path.splitext(os.path.basename(path))[0]))["group"]          # „…-GRP[seite]“
    year = year or old["year"]
    groups = N.all_tags()
    marks = [t for t in old["tags"] if t in groups["Edition"] and t not in NO_CUT] + ([N.LANG_TAGS[lang]] if lang in N.LANG_TAGS else [])
    ext = os.path.splitext(path)[1].lower()
    if parts is not None:
        tech = bool(parts & {"resolution", "source", "audio", "codec"})
    if tech or template:
        info = ff.probe(path)
        if info["audio"]:
            x = info["audio"][min(track, len(info["audio"]) - 1)]
            fmt, ch = SOUND.get(x["codec"]) or ("WAV" if x["codec"].startswith("pcm") else ""), x["channels"]
        else:
            fmt, ch = "", 0
        marks = TT.tags(path if info["video"] else "", old, fmt, ch, lang)
    if template:
        def of(*names, only=None):
            return " ".join(t for t in marks if t not in NO_CUT and any(t in groups.get(n, ()) for n in names) and (only is None or only(t)))
        res = lambda t: t in N.RES_TAGS or t in N.HDR_TAGS
        sep = " " if " " in template else "."
        fields = dict(title=N.clean_part(title, sep, sep == "."), original=N.clean_part(original or title, sep, sep == "."), year=year, edition=of("Edition"), language=of("Sprache"), resolution=of("Video", only=res),
                     codec=of("Video", only=lambda t: not res(t)), audio=of("Ton"), source=of("Quelle", "Streaming"), minutes=f"{round(info['duration'] / 60)}min", group=old["group"])
        out = _fill(template, {k: str(v).replace(" ", sep) if v and k not in ("title", "original") else v for k, v in fields.items()})
        return out + (f"{sep}{minutes}min" if minutes and "{minutes}" not in template else "") + ext
    if parts is not None:
        marks = [t for t in marks if (_kind(t, groups) or "edition") in parts]
    how = dict(sep=".", year_brackets=False) if dots else dict(sep=" ", umlauts=False)
    return N.build_name(title, year, "", "", marks, movie=True, **how) + (f"{how['sep']}{minutes}min" if minutes else "") + (f"-{old['group']}" if parts and "group" in parts and old["group"] else "") + ext


def length_note(secs, mins):
    """Weicht die Laufzeit deutlich von der bekannten ab? 25 Bilder je Sekunde laufen 4 % kürzer, das zählt nicht."""
    if not secs or not mins:
        return ""
    have = secs / 60
    if have < 0.93 * mins / 1.0427 and mins / 1.0427 - have >= 3:
        return f"{round(mins / 1.0427 - have)} Minuten kürzer als bekannt ({mins} Minuten), vielleicht eine gekürzte Fassung"
    if have > 1.05 * mins and have - mins >= 4:
        return f"{round(have - mins)} Minuten länger als bekannt ({mins} Minuten), vielleicht eine längere Fassung"
    return ""


def heard(path, listen=None):
    """Welche Sprache spricht die erste Tonspur, und passt das zu Kennzeichnung und Dateiname? -> (Kürzel, Hinweis, widerspricht es?)"""
    from . import quality as QL, translate as TR
    said, tags = _lang(path), N.parse_release(os.path.basename(path))["tags"]
    named = next((k for k, v in N.LANG_TAGS.items() if v in tags), "") if not {"DL", "ML", "MULTi"} & set(tags) else ""
    got = (listen or QL.language)(path)
    if not got or got[1] < 0.8:
        return said, "", False
    for want, who in ((said, "Die Datei nennt"), (named, "Der Name nennt")):
        if want and QL.other_language(got, want):
            return got[0], f"{who} {TR.lang_name(want)}, gesprochen wird {TR.lang_name(got[0])}", True
    return (said, "", False) if said else (got[0], f"Sprache am Ton erkannt: {TR.lang_name(got[0])}", False)


def _family(path):
    """Die Datei und was dazugehört: Untertitel, Infodatei, Projekt mit demselben Namen"""
    d, stem = os.path.dirname(os.path.abspath(path)), os.path.splitext(os.path.basename(path))[0]
    more = [n for n in sorted(os.listdir(d)) if n != os.path.basename(path) and n.startswith(stem + ".") and os.path.splitext(n)[1].lower() in {".srt", ".ass", ".ssa", ".sub", ".idx", ".sup", ".vtt", ".nfo"}]
    return d, stem, [os.path.basename(path), *more]


def _finished(path):
    """Der Eintrag im Verlauf, wenn das ein fertiger Film ist: Dann wandern Projekt, Bericht und Hörproben mit"""
    from . import store as ST
    return next((e for e in ST.history() if e["there"] and not e["clip"] and os.path.normcase(e["output"]) == os.path.normcase(path)), None)


def _follow(old, new, pairs):
    """Verlauf auf die neuen Namen umschreiben"""
    from . import store as ST
    at = {os.path.normcase(os.path.join(old, a)): os.path.join(new, b) for a, b in pairs}
    xs = ST._read("verlauf.json")
    hit = [(x, k) for x in xs for k in ("output", "report", "project") if os.path.normcase(x.get(k) or "") in at]
    for x, k in hit:
        x[k] = at[os.path.normcase(x[k])]
    if hit:
        ST._write("verlauf.json", xs)


def _shift(pairs):
    """[(alt, neu)] umbenennen, ganz oder gar nicht. OSError, wenn es nicht geht"""
    done = []
    try:
        for a, b in pairs:
            os.makedirs(os.path.dirname(b), exist_ok=True)
            os.rename(a, b)
            done.append((a, b))
    except OSError:
        for a, b in reversed(done):
            os.rename(b, a)
        raise


def _swept(d, keep):
    """Leer gewordene Ordner weg, höchstens drei Ebenen und nie einen, in dem keep liegt"""
    for _ in range(3):
        if not os.path.isdir(d) or os.listdir(d) or (os.path.abspath(keep) + os.sep).startswith(os.path.abspath(d) + os.sep):
            return
        os.rmdir(d)
        d = os.path.dirname(d)


def rename(path, new, busy=(), film=None, batch=None, to=None):
    """Umbenennen, new: Dateiname ohne Ordner. busy: Dateien, die gerade gebraucht werden. film: dict(id=IMDb-Nummer, title, year), das merkt sich
    DubSplice zur Datei. batch: gemeinsame Kennung, wenn mehrere auf einmal drankommen. to: zugleich in diesen Ordner desselben Laufwerks legen. -> neuer Pfad"""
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
    if _finished(path):
        from . import shelf as SH
        names = [os.path.basename(path), *(os.path.relpath(p, folder) for p in SH.family(path) if os.path.basename(p) != os.path.basename(path))]
    to = os.path.abspath(to) if to else folder
    pairs = [(n, os.path.join(os.path.dirname(n), os.path.splitext(new)[0] + os.path.basename(n)[len(stem):]) if i else new) for i, n in enumerate(names)]
    if pairs[0][0] == new and to == folder:
        return path
    for a, b in pairs:
        t = os.path.join(to, b)
        if os.path.exists(t) and not os.path.samefile(t, os.path.join(folder, a)):
            raise NameError_(f"Es gibt dort schon eine Datei „{b}“.")
    try:
        _shift([(os.path.join(folder, a), os.path.join(to, b)) for a, b in pairs])
    except OSError as e:
        raise NameError_(f"Umbenennen ging nicht: {e.strerror or e}") from None
    _save([*entries(), dict(time=int(time.time()), folder=folder, files=pairs, size=os.path.getsize(os.path.join(to, new)), film=film or None, **(dict(to=to) if to != folder else {}), **(dict(batch=batch) if batch else {}))])
    _follow(folder, to, pairs)
    for d in {os.path.join(folder, os.path.dirname(a)) for a, _ in pairs if os.path.dirname(a)} | ({folder} if to != folder else set()):
        _swept(d, to) if d != folder else os.listdir(d) or os.rmdir(d)
    ff.dbg(f"[Name] {len(pairs)} Datei(en) umbenannt")
    return os.path.join(to, new)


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
    if x.get("disk"):
        raise NameError_("Diese Quelle wurde auf eine andere Platte ausgelagert. Zurück kommt sie auf demselben Weg, unter „Aufräumen“.")
    todo = [(os.path.join(_place(x), b), os.path.join(x["folder"], a)) for a, b in x["files"] if os.path.exists(os.path.join(_place(x), b))]
    if any(os.path.exists(b) and not os.path.samefile(a, b) for a, b in todo):
        raise NameError_("Unter dem alten Namen gibt es inzwischen eine andere Datei.")
    try:
        _shift(todo)
    except OSError as e:
        raise NameError_(f"Umbenennen ging nicht: {e.strerror or e}") from None
    _save([r for r in rows if r is not x])
    _follow(_place(x), x["folder"], [(b, a) for a, b in x["files"]])
    for d in sorted({os.path.dirname(a) for a, _ in todo}, key=len, reverse=True):
        if os.path.normcase(d) != os.path.normcase(x["folder"]):
            _swept(d, x["folder"])
    return os.path.join(x["folder"], x["files"][0][0])


def _episode(x, p, top, shows, how, seasons):
    """Vorschlag für eine Folge in x eintragen. shows: {Serie: (Candidate oder None, Grund)}. how: (tech, dots, parts)"""
    from . import seriesname as SN, titles as TT
    path, (tech, dots, parts) = x["path"], how
    show, why = shows[SN.key(p)]
    if show is None or SN.title_of(show, p) is None:
        x["why"] = why or f"die Folge {N.ep_code('S', p['season'], p['episode'])} steht nicht in der Folgenliste"
        return
    lang, info, groups = _lang(path), ff.probe(path), N.all_tags()
    p["group"] = p["group"] or N.parse_release(x["old"])["group"]
    marks = [N.LANG_TAGS[lang]] if lang in N.LANG_TAGS else []
    if tech if parts is None else parts & {"resolution", "source", "audio", "codec"}:
        a = info["audio"][0] if info["audio"] else None
        marks = TT.tags(path if info["video"] else "", p, (SOUND.get(a["codec"]) or "") if a else "", a["channels"] if a else 0, lang)
    if parts is not None:
        marks = [t for t in marks if (_kind(t, groups) or "edition") in parts]
    x.update(new=SN.build(show, p, marks, dots, p["group"] if parts and "group" in parts else "", os.path.splitext(path)[1].lower()), source=show.source, secs=info["duration"])
    if seasons:
        to = SN.home(top, path, show, p["season"])
        if os.path.normcase(to) != os.path.normcase(os.path.dirname(os.path.abspath(path))):
            x.update(to=to, where=os.path.relpath(to, os.path.abspath(top)))


def _shows(files, top, key, online, say):
    """{Datei: zerlegter Name} aller Folgen und die Serien dazu. Je Serie wird einmal nachgeschlagen"""
    from . import seriesname as SN
    eps = {f: p for f in files if (p := SN.of(f, top))}
    codes, shows = {}, {}
    for p in eps.values():
        codes.setdefault(SN.key(p), (p, set()))[1].add((p["season"], p["episode"]))
    for k, (p, have) in codes.items():
        if ff.CANCEL.is_set():
            raise ff.Cancelled()
        say(0.0, f"Folgen von {p['title']} werden nachgeschlagen")
        shows[k] = SN.find(p["title"], p["year"], have, key) if online else (None, "Serienfolge, Folgentitel gibt es nur aus dem Internet")
    return eps, shows


def scan(folder, key="", say=lambda f, t: None, tech=True, dots=True, online=True, most=2000, template="", listen=False, parts=None, seasons=False):
    """Vorschläge für alle Filmdateien eines Ordners samt Unterordnern, umbenannt wird hier nichts.
    -> [dict(path, old, new, film, source, why, note)]; new ist leer, wenn kein Film eindeutig passt. Was schon so heißt, fehlt.
    listen: in jede Datei kurz hineinhören, ob die genannte Sprache stimmt. seasons: Folgen in „Serie (Jahr)/Season 01“ legen (to und where im Ergebnis)."""
    template, parts = check_template(template), check_parts(parts)
    from concurrent.futures import ThreadPoolExecutor
    from . import titles as TT
    files = []
    for d, subs, names in os.walk(folder):
        subs[:] = sorted(x for x in subs if not x.startswith((".", "_")) and x.upper() not in ("VIDEO_TS", "BDMV", "AUDIO_TS"))
        files += [os.path.join(d, n) for n in sorted(names) if not n.startswith(".") and can(os.path.join(d, n)) and os.path.splitext(n)[1].lower() in PICTURES]
        if len(files) > most:
            raise NameError_(f"In diesem Ordner liegen mehr als {most} Filme. Wähle einen Unterordner.")
    eps, shows = _shows(files, folder, key, online, say)
    done, how, one_at_a_time = [0], {}, threading.Lock()

    def one(p):
        if ff.CANCEL.is_set():
            return None
        x = dict(path=p, old=os.path.basename(p), new="", film=None, source="", why="", note="")
        try:
            secs = ff.probe(p)["duration"]
            c = None if p in eps else TT.best(p, "", secs, key, online)
            if p in eps:
                _episode(x, eps[p], folder, shows, (tech, dots, parts), seasons)
            elif c is None:
                x["why"] = "kein eindeutiger Film gefunden"
            else:
                lang, note, wrong = _lang(p), "", False
                if listen:
                    with one_at_a_time:                     # die Spracherkennung läuft nur einmal zugleich
                        lang, note, wrong = heard(p)
                how[p] = lambda minutes=0: proposal(p, c.title, c.year, lang, tech, 0, dots, template, c.extra.get("orig") or "", minutes, parts)
                x.update(new=how[p](), source=c.source, film=dict(id=c.ids["IMDB"], title=c.title, year=c.year) if c.ids.get("IMDB") else None, secs=secs,
                         why=note if wrong else "", note=". ".join(t for t in ("" if wrong else note, length_note(secs, c.extra.get("mins"))) if t))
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
    def same():
        taken = {}
        for x in out:
            if x["new"]:
                taken.setdefault((x.get("to") or os.path.dirname(x["path"]), x["new"].lower()), []).append(x)
        return taken
    for xs in same().values():                  # verschieden lange Fassungen desselben Films: die Laufzeit unterscheidet sie
        if len(xs) > 1 and all(x["path"] in how for x in xs) and len({round(x["secs"] / 60) for x in xs}) == len(xs):
            for x in xs:
                x["new"] = how[x["path"]](round(x["secs"] / 60))
                x["note"] = ". ".join(t for t in (x["note"], "Mehrere Fassungen, deshalb steht die Laufzeit im Namen") if t)
    taken = same()                              # zwei Dateien mit demselben neuen Namen: beide zeigen, aber nicht vorschlagen
    for xs in taken.values():
        if len(xs) > 1:
            for x in xs:
                x["why"] = "mehrere Dateien bekämen denselben Namen"
    return [x for x in out if x["new"] != x["old"] or x.get("to")]


def _lang(path):
    """Sprache der ersten Tonspur, falls die Datei sie nennt"""
    from . import translate as TR
    a = ff.probe(path)["audio"]
    return (TR.lang_from_tag(a[0]["lang"]) or "") if a else ""


def rename_all(rows, busy=()):
    """rows: [(Pfad, neuer Name, Film oder None[, Ordner])]. -> dict(batch, done=[(alt, neu)], failed=[(alt, Grund)])"""
    batch, done, failed = f"{time.time():.3f}", [], []
    for p, new, film, *to in rows:
        try:
            q = rename(p, new, busy, film, batch, *to)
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


def _found():
    """Wiedergefundene Quellen: {alter Pfad: neuer Pfad}"""
    try:
        with open(os.path.join(B.data_dir(), "quellen_gefunden.json"), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def found(old, new):
    """Merken, wo eine Quelle jetzt liegt. Projekte und Verlauf bleiben, wie sie sind"""
    d, p = _found(), os.path.join(B.data_dir(), "quellen_gefunden.json")
    d[os.path.abspath(old)] = os.path.abspath(new)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p + ".neu", "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False)
    os.replace(p + ".neu", p)


def drive(path):
    """Name des Laufwerks, wenn die Datei auf einem liegt, das gerade nicht angeschlossen ist, sonst None"""
    p = str(path or "")
    if m := re.match(r"/(?:Volumes|media/[^/]+|run/media/[^/]+|mnt)/([^/]+)", p):
        return None if os.path.ismount(m[0]) or os.path.isdir(m[0]) and os.listdir(m[0]) else m[1]
    if os.name == "nt" and (m := re.match(r"([A-Za-z]:)[\\/]", p)):
        return None if os.path.exists(m[1] + "\\") else m[1]
    return None


def gone(path):
    """Warum eine Quelle fehlt, als Satz"""
    path = last(path)
    d = drive(path)
    return f"Das Laufwerk „{d}“ ist nicht angeschlossen, darauf liegt {os.path.basename(path)}." if d else f"Diese Quelle ist nicht mehr da, wo sie war: {os.path.basename(path)}. „Filme und Quellen wiederfinden“ sucht sie."


def now(path):
    """Wie heißt die Datei heute, und wo liegt sie? Für Projekte, die noch den alten Namen kennen."""
    if not path or os.path.exists(path):
        return path
    p = last(path)
    return p if os.path.exists(p) else path


def last(path):
    """Der letzte bekannte Platz, auch wenn die Platte gerade nicht angeschlossen ist"""
    if not path or os.path.exists(path):
        return path
    p = os.path.abspath(path)
    there, rows, ends = _found().get(p), entries(), []
    for q in (there, p):
        if not q:
            continue
        for r in rows:                          # der Reihe nach, eine Datei kann mehrmals umbenannt worden sein
            if os.path.exists(q) and q != p:
                break
            for a, b in r["files"]:
                if os.path.join(r["folder"], a) == q:
                    q = os.path.join(_place(r), b)
                    break
        if os.path.exists(q):
            return q
        ends.append(q)
    return next((q for q in ends if q not in (p, there)), there or path)
