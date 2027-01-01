"""Spuren vieler Filmdateien auf einmal ordnen: unerwünschte Sprachen weglassen, Sprachen und Namen einheitlich setzen, die bevorzugte Sprache nach vorn.

Erst entsteht ein Plan, den man ansehen kann. Geschrieben wird immer eine neue Datei, Bild und Ton werden nur kopiert. Soll sie das Original ersetzen, kommt
dieses in den Papierkorb, und zwar erst, wenn die neue Datei nachgeprüft ist. Ohne Ton bleibt nie eine Datei: Passt keine Tonspur zur Auswahl, bleiben alle."""
import json
import os
import re

from . import cleanup as CU, ff, mkvhead as MH, translate as TR

FILES = (".mkv", ".mp4", ".m4v")
DEFAULTS = dict(audio=[], subs=[], subs_mode="all", first="", unknown="", video="", names=True, comments=True, doubles=True, clean=False, nodefault=False)
ADDED = " - Spuren"
SDH = re.compile(r"\b(sdh|cc|hoh|hörgeschädigt\w*|hearing impaired)\b", re.I)
TALK = re.compile(r"\b(kommentar\w*|commentary|audiokommentar\w*)\b", re.I)
HEARD = re.compile(r"\b(hörfilm\w*|audiodeskription|audio description|descriptive)\b", re.I)
FORCED = re.compile(r"\b(forced|erzwungen\w*)\b", re.I)


class SortError(ValueError):
    """Fehler, dessen Text der Nutzer sehen soll"""


def options(q):
    """Angaben prüfen. audio und subs: Kürzel, leer für alle Sprachen"""
    o = dict(DEFAULTS)
    known = {x[1] for x in TR.LANGS} | {"und"}
    for k in ("audio", "subs"):
        v = q.get(k) or []
        v = [x for x in re.split(r"[\s,;]+", v) if x] if isinstance(v, str) else list(v)
        if set(v) - known:
            raise SortError(f"Diese Sprache kennt DubSplice nicht: {sorted(set(v) - known)[0]}")
        o[k] = v
    for k in ("first", "unknown", "video"):
        o[k] = str(q.get(k) or "")
        if o[k] and o[k] not in known:
            raise SortError(f"Diese Sprache kennt DubSplice nicht: {o[k]}")
    o["subs_mode"] = q.get("subs_mode") if q.get("subs_mode") in ("all", "forced", "none") else "all"
    for k in ("names", "comments", "doubles", "clean", "nodefault"):
        o[k] = bool(q.get(k, DEFAULTS[k]))
    return o


def kind(a):
    """Tonformat, wie es auf der Hülle steht"""
    p, c = str(a.get("profile") or ""), a["codec"]
    if "Atmos" in p:
        return "Dolby Atmos"
    if "DTS:X" in p:
        return "DTS:X"
    if c == "dts":
        return "DTS-HD MA" if "MA" in p else "DTS-HD" if "HD" in p or "HRA" in p else "DTS"
    return {"ac3": "Dolby Digital", "eac3": "Dolby Digital Plus", "truehd": "Dolby TrueHD", "aac": "AAC", "flac": "FLAC", "mp3": "MP3", "mp2": "MP2", "opus": "Opus", "vorbis": "Vorbis"}.get(c, "PCM" if c.startswith("pcm") else c.upper())


def places(a):
    return {1: "Mono", 2: "Stereo", 3: "2.1", 6: "5.1", 7: "6.1", 8: "7.1"}.get(a["channels"], f"{a['channels']} Kanäle")


def _counts(path):
    """Zahl der Untertitel je Spur, soweit die Datei sie nennt (mkvmerge schreibt sie hinein)"""
    r = json.loads(ff.run([ff.FFPROBE, "-v", "error", "-select_streams", "s", "-show_entries", "stream_tags", "-of", "json", path]).stdout or "{}")
    out = []
    for s in r.get("streams", []):
        n = next((v for k, v in (s.get("tags") or {}).items() if k.upper().startswith("NUMBER_OF_FRAMES")), "")
        out.append(int(n) if str(n).isdigit() else None)
    return out


def _own_title(path, title):
    """Ist das schlicht der Filmtitel, wie er auch im Dateinamen steht? Dann ist es kein Werbetext"""
    from . import titles as TT
    flat = lambda x: re.sub(r"\W+", " ", re.sub(r"\(?\b(19|20)\d\d\b\)?", " ", x or "")).strip().lower()
    return flat(title) == flat(TT.guess(path).get("title") or "") != ""


def plan(path, o):
    """dict(path, name, rows=[dict(kind, i, was, name, lang, keep, why, default, forced)], notes, same = es gibt nichts zu tun)"""
    info = ff.probe(path)
    if not info["video"]:
        raise SortError("Die Datei hat kein Bild.")
    notes, rows = [], []
    lang = lambda x: TR.lang_from_tag(x["lang"]) or (o["unknown"] if o["unknown"] and o["unknown"] != "und" else "und")
    say = lambda c: TR.lang_name(c) if c != "und" else ""
    A = []
    for a in info["audio"]:
        role = "Hörfassung" if "visual_impaired" in a["flags"] or HEARD.search(a["title"]) else "Kommentar" if "comment" in a["flags"] or TALK.search(a["title"]) else ""
        A.append(dict(kind="audio", i=a["rel"], was=a["title"], lang=lang(a), tag=a["lang"], role=role, keep=True, why="", old_default=a["default"], flags=a["flags"], form=f"{kind(a)} {places(a)}", key=(a["codec"], a["channels"], a["bit_rate"], a["sample_rate"], round(a["duration"], 1))))
    if o["audio"] and any(x["lang"] in o["audio"] and not x["role"] for x in A):
        for x in A:
            if x["lang"] not in o["audio"]:
                x.update(keep=False, why="Sprache nicht gewählt")
    elif o["audio"] and A:
        notes.append("Keine Tonspur in den gewählten Sprachen, deshalb bleiben alle.")
    if not o["comments"] and any(x["keep"] and not x["role"] for x in A):
        for x in A:
            if x["role"] and x["keep"]:
                x.update(keep=False, why=x["role"])
    if o["doubles"]:
        seen = []
        for x in A:
            y = next((y for y in seen if (y["lang"], y["role"], y["key"], y["was"]) == (x["lang"], x["role"], x["key"], x["was"])), None) if x["keep"] else None
            if y and _identical(path, y["i"], x["i"]):
                x.update(keep=False, why="Doppelt vorhanden")
            elif x["keep"]:
                seen.append(x)
    S, n = [], _counts(path) if info["subs"] else []
    for s in info["subs"]:
        c = n[s["rel"]] if s["rel"] < len(n) else None
        S.append(dict(kind="sub", i=s["rel"], was=s["title"], lang=lang(s), tag=s["lang"], count=c, forced=s["forced"] or bool(FORCED.search(s["title"])), old_forced=s["forced"], old_default=s["default"], flags=s["flags"], keep=True, why="",
                      role="Kommentar" if "comment" in s["flags"] or TALK.search(s["title"]) else "SDH" if "hearing_impaired" in s["flags"] or SDH.search(s["title"]) else "", codec=s["codec"]))
    for s in S:                                 # ohne Kennzeichen: viel weniger Zeilen als die volle Spur derselben Sprache
        full = max((t["count"] or 0 for t in S if t["lang"] == s["lang"] and not t["role"]), default=0)
        if not s["forced"] and not s["role"] and s["count"] is not None and full >= 300 and s["count"] < 0.2 * full:
            s["forced"], s["guess"] = True, True
    for s in S:
        if o["subs_mode"] == "none":
            s.update(keep=False, why="Untertitel nicht gewünscht")
        elif o["subs_mode"] == "forced" and not s["forced"]:
            s.update(keep=False, why="Kein Forced-Untertitel")
        elif o["subs"] and s["lang"] not in o["subs"]:
            s.update(keep=False, why="Sprache nicht gewählt")
        elif not o["comments"] and s["role"] == "Kommentar":
            s.update(keep=False, why="Kommentar")
    order = lambda x: (x["lang"] != o["first"] or bool(x["role"])) if o["first"] else 0
    A.sort(key=order), S.sort(key=lambda x: x["lang"] != o["first"] if o["first"] else 0)
    heard = [x for x in A if x["keep"]]
    lead = next((x for x in heard if o["first"] and x["lang"] == o["first"] and not x["role"]), None) or next((x for x in heard if x["old_default"] and not x["role"]), None) or next((x for x in heard if not x["role"]), None) or (heard[0] if heard else None)
    for x in A:
        x["default"] = x is lead and not o["nodefault"]
        x["name"] = " ".join(filter(None, (say(x["lang"]), x["role"], x["form"]))) if o["names"] else x["was"]
    shown = next((s for s in S if s["keep"] and s["forced"] and lead and s["lang"] == lead["lang"]), None)
    for s in S:
        s["default"] = False if o["nodefault"] else s is shown if o["first"] or shown else s["old_default"]
        s["name"] = " ".join(filter(None, (say(s["lang"]), "Forced" if s["forced"] else "", s["role"]))) or s["was"] if o["names"] else s["was"]
        if s.get("guess") and s["keep"]:
            notes.append(f"„{s['was'] or say(s['lang']) or 'Untertitel ' + str(s['i'] + 1)}“ hat nur {s['count']} Zeilen und gilt deshalb als Forced.")
    if info["covers"]:
        notes.append("Das eingebettete Cover fällt weg.")
    rows = A + S
    v = o["video"] and TR.lang_from_tag(info["video"][0]["lang"]) != o["video"]
    dirt = [k for k in info["tags"] if k in ("TITLE", "COMMENT", "DESCRIPTION", "COPYRIGHT", "URL") and not (k == "TITLE" and _own_title(path, info["tags"][k]))] if o["clean"] else []
    if dirt:
        notes.append("Titel und Bemerkungen in der Datei werden geleert: " + "; ".join(str(info["tags"][k])[:60] for k in dirt))
    ks = [(x["kind"], x["i"]) for x in rows]
    same = not v and not dirt and not info["covers"] and ks == sorted(ks) and all(x["keep"] and x["name"] == x["was"] and x["default"] == x["old_default"] and (TR.lang_from_tag(x["tag"]) or "und") == x["lang"] and x.get("forced") == x.get("old_forced") for x in rows)
    gone = [k for k in rows if not k["keep"]]
    return dict(path=path, name=os.path.basename(path), rows=[{k: x.get(k) for k in ("kind", "i", "was", "name", "lang", "keep", "why", "default", "forced", "role", "codec", "flags")} for x in rows], notes=notes, same=same, gone=len(gone), video=o["video"], clean=[k.lower() for k in dirt], size=info["size"], dur=info["duration"])


def _identical(path, a, b):
    """Stecken in beiden Spuren dieselben Daten? Verglichen wird eine Minute aus der Mitte"""
    def mark(k):
        dur = ff.probe(path)["duration"]
        return ff.run([ff.FFMPEG, "-v", "error", "-nostdin", *(["-ss", f"{dur / 2:.1f}"] if dur > 180 else []), "-i", path, "-t", "60", "-map", f"0:a:{k}", "-c", "copy", "-f", "md5", "-"]).stdout
    return mark(a) == mark(b)


def find(folder):
    """Dateien in einem Ordner samt Unterordnern, ohne Verstecktes und schon Geschriebenes"""
    folder = os.path.abspath(os.path.expanduser(str(folder or "")))
    if os.path.isfile(folder):
        return [folder]
    if not os.path.isdir(folder):
        raise SortError("Diesen Ordner gibt es nicht.")
    out = []
    for d, dirs, names in os.walk(folder):
        dirs[:] = sorted(x for x in dirs if not x.startswith((".", "_", "$")))
        out += [os.path.join(d, n) for n in sorted(names) if n.lower().endswith(FILES) and not n.startswith((".", "_")) and not os.path.splitext(n)[0].endswith(ADDED)]
    return out


def scan(folder, o, say=lambda f, t="": None):
    out = []
    for n, p in enumerate(files := find(folder)):
        if ff.CANCEL.is_set():
            raise ff.Cancelled()
        say(n / len(files), os.path.basename(p))
        try:
            out.append(plan(p, o))
        except (SortError, RuntimeError, ValueError, KeyError, OSError) as e:
            out.append(dict(path=p, name=os.path.basename(p), rows=[], notes=[], same=False, gone=0, error=str(e).splitlines()[0][:200]))
    return out


def _flags(x):
    return [f for f, on in (("default", x["default"]), ("forced", x["forced"]), ("comment", x["role"] == "Kommentar"), ("original", "original" in (x.get("flags") or ())), ("visual_impaired", x["role"] == "Hörfassung"), ("hearing_impaired", x["role"] == "SDH")) if on]


def _in_place(p):
    """Ändern sich nur Namen, Sprachen und Kennzeichen, genügt der Kopf der Datei: Das dauert einen Augenblick statt Minuten"""
    ks = [(x["kind"], x["i"]) for x in p["rows"]]
    if not p["path"].lower().endswith(".mkv") or p["gone"] or p["video"] or p["clean"] or ks != sorted(ks) or ff.probe(p["path"])["covers"]:
        return False
    try:
        MH.change(p["path"], {(x["kind"], x["i"]): dict(name=x["name"], lang=x["lang"], flags=_flags(x)) for x in p["rows"]})
        return True
    except (MH.NoRoom, OSError, RuntimeError) as e:
        ff.dbg(f"[Spuren] Kopf nicht direkt änderbar, die Datei wird neu geschrieben: {e}")
        return False


def write(p, replace=False, say=lambda f, t="": None):
    """Einen Plan ausführen. Rückgabe: Pfad der neuen Datei"""
    src = p["path"]
    base = os.path.splitext(src)[0]
    out, part = base + (ADDED if not replace else "") + ".mkv", base + ADDED + ".neu.mkv"
    if not replace and os.path.exists(out):
        raise SortError("Die geordnete Datei gibt es schon.")
    if replace and os.path.normcase(out) != os.path.normcase(src) and os.path.exists(out):
        raise SortError("Daneben liegt schon eine MKV mit diesem Namen.")
    A, S = ([x for x in p["rows"] if x["kind"] == k and x["keep"]] for k in ("audio", "sub"))
    cmd = [ff.FFMPEG, "-v", "error", "-nostdin", "-y", "-i", src, "-map", "0:V?"]
    for k, xs in (("a", A), ("s", S)):
        for x in xs:
            cmd += ["-map", f"0:{k}:{x['i']}"]
    cmd += ["-map", "0:t?", "-map_chapters", "0", "-c", "copy"]
    if p["video"]:
        cmd += ["-metadata:s:v:0", f"language={TR.iso3(p['video'])}"]
    if p["clean"]:
        cmd += [z for k in p["clean"] for z in ("-metadata", k + "=")]
    for k, xs in (("a", A), ("s", S)):
        for n, x in enumerate(xs):
            flags = _flags(x)
            cmd += [f"-metadata:s:{k}:{n}", f"language={TR.iso3(x['lang'])}", f"-metadata:s:{k}:{n}", f"title={x['name']}", f"-disposition:{k}:{n}", "+".join(flags) or "0"]
            if x["codec"] == "mov_text":
                cmd += [f"-c:s:{n}", "srt"]
    try:
        ff.run_progress(cmd + ["-default_mode", "passthrough", part], p["dur"], lambda f: say(f, p["name"]))
        was, new = ff.probe(src), ff.probe(part)
        if (len(new["audio"]), len(new["subs"]), len(new["video"])) != (len(A), len(S), len(was["video"])) or abs(new["duration"] - was["duration"]) > 2:
            raise SortError("Die neue Datei stimmt nicht mit dem Plan überein und wurde verworfen. Das Original ist unverändert.")
        if replace:
            CU.trash(src)
        os.replace(part, out)
    finally:
        if os.path.exists(part):
            os.remove(part)
    return out


def run(plans, replace=False, say=lambda f, t="": None):
    """Rückgabe: dict(done=[Pfade], bad=[Sätze], direct=so viele davon nur im Kopf geändert)"""
    done, bad, direct = [], [], 0
    todo = [p for p in plans if not p.get("error") and not p["same"]]
    for n, p in enumerate(todo):
        if ff.CANCEL.is_set():
            raise ff.Cancelled()
        try:
            if replace and _in_place(p):
                direct += 1
                done.append(p["path"])
                continue
            done.append(write(p, replace, lambda f, t="", n=n: say((n + f) / len(todo), t)))
        except (ValueError, RuntimeError, OSError) as e:
            bad.append(f"{p['name']}: {str(e).splitlines()[0][:200]}")
    say(1.0, "Fertig")
    from . import filetools as FT
    for p in done if not replace else ():
        FT.remember("Spuren ordnen", p, [p])
    return dict(done=done, bad=bad, direct=direct)


def told(p):
    """Plan als Text"""
    if p.get("error"):
        return [f"{p['name']}: {p['error']}"]
    if p["same"]:
        return [f"{p['name']}: nichts zu tun"]
    out = [p["name"]]
    for x in p["rows"]:
        k = "Ton" if x["kind"] == "audio" else "Untertitel"
        out.append(f"  {k} {x['i'] + 1}: " + (f"fällt weg ({x['why']})  [{x['was'] or x['lang']}]" if not x["keep"] else f"{x['name'] or x['lang']}" + (", Standard" if x["default"] else "") + (f"  [bisher: {x['was']}]" if x["was"] != x["name"] else "")))
    return out + ["  " + t for t in p["notes"]]
