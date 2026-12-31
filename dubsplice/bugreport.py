"""Fehlerbericht: Protokoll, Systeminfos und Berichte als ZIP (ohne Benutzernamen, Ordner und Filmnamen)."""
import json
import os
import platform
import re
import sys
import time
import zipfile

from . import branding as B, ff
from .version import VERSION


def system_info():
    lines = [f"DubSplice {VERSION}", f"Zeit: {time.strftime('%Y-%m-%d %H:%M:%S')}",
             f"System: {platform.platform()}", f"Python: {sys.version.split()[0]} ({platform.architecture()[0]})",
             f"Fertiges Programm: {B.packaged()}", f"CPU-Threads: {os.cpu_count()}"]
    try:
        import numpy
        lines.append(f"numpy: {numpy.__version__}")
    except Exception:
        lines.append("numpy: fehlt")
    try:
        p = ff.run([ff.FFMPEG, "-hide_banner", "-version"], check=False)
        lines.append("ffmpeg: " + (p.stdout.splitlines()[0] if p.stdout else "?"))
        lines.append(f"soxr: {ff.has_soxr()}")
    except Exception as e:
        lines.append(f"ffmpeg: nicht gefunden ({e})")
    try:
        import faster_whisper
        import ctranslate2
        lines.append(f"faster-whisper: {faster_whisper.__version__}, ctranslate2: {ctranslate2.__version__}")
    except Exception:
        lines.append("faster-whisper: nicht installiert")
    try:
        from . import speech
        lines.append("Grafik: " + speech.gpu_info()[1])
        from . import gputest
        lines.append("Grafiktest: " + (gputest.last() or "noch nicht gemacht"))
    except Exception as e:
        lines.append(f"Grafik: ? ({e})")
    return "\n".join(lines)


MEDIA = "mkv|mk3d|mks|qt|asf|mxf|divx|evo|rmvb|rm|dv|dvr-ms|mp4|m4v|avi|mov|ts|m2ts|mpg|mpeg|vob|webm|wmv|mka|mp3|m4a|aac|ac3|eac3|dts|flac|wav|ogg|opus|thd|srt|ass|sup|iso"


def film_names(paths, titles=()):
    """Alles, woran man die Filme eines Auftrags erkennt: Dateinamen, ihre Ordner und die Titel darin"""
    from . import titles as TT
    out = set(titles) | {TT.guess(t + ".mkv").get("title") or "" for t in titles if t}
    for p in filter(None, paths):
        stem, home = os.path.splitext(os.path.basename(str(p).rstrip("/\\")))[0], os.path.basename(os.path.dirname(str(p)))
        out |= {stem, TT.guess(str(p)).get("title") or "", *([home] if home.lower() not in PLAIN else [])}
    return {x.strip() for x in out if x and len(x.strip()) >= 4}


PLAIN = {"downloads", "desktop", "schreibtisch", "movies", "filme", "videos", "documents", "dokumente", "video_ts", "serien", "series", os.path.basename(os.path.expanduser("~")).lower()}


def _hider(names):
    """Funktion, die Filmnamen durch „Film 1“, „Film 2“ … ersetzt. Gleicher Name, gleiche Nummer: So bleibt der Bericht lesbar."""
    seen = {}

    def label(x):
        return f"Film {seen.setdefault(x.lower(), len(seen) + 1)}"
    known = [(re.compile(r"(?<!\w)" + r"[\s._-]+".join(map(re.escape, re.split(r"[\s._-]+", n))) + r"(?!\w)", re.I), n) for n in sorted(names, key=lambda n: (-len(n), n))]
    other = re.compile(r"(?<=[/\\\"„'])[^/\\\"“'\n]+(?=\.(?:" + MEDIA + r")\b)", re.I)

    def hide(text):
        for pat, n in known:
            text = pat.sub(label(n), text)
        return other.sub(lambda m: m[0] if re.fullmatch(r"Film \d+", m[0]) or re.match(r"(ton|tempo|video|subs|spur)[_\d.]", m[0]) else label(m[0]), text)
    return hide


def no_folders(x):
    """Aus allen Pfaden in Angaben wie einer Projektdatei nur den Dateinamen lassen: Im Ordner steht oft, wer da sitzt"""
    if isinstance(x, dict):
        return {k: "" if k == "out_dir" else no_folders(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [no_folders(v) for v in x]
    if isinstance(x, str) and re.match(r"(?:[A-Za-z]:[\\/]|[\\/]|~[\\/])", x) and "\n" not in x:
        return re.split(r"[\\/]", x.rstrip("\\/"))[-1]
    return x


def problem_zip(path, told, project, log_text, names=(), clips=()):
    """Meldung aus dem Editor: Beschreibung, Projekt mit den eigenen Änderungen und Protokoll. Ohne Ordner, Benutzername und Schlüssel, mit names auch ohne Filmnamen. clips: Ausschnitte, siehe sample.py"""
    hide = _hider(names) if names else (lambda t: t)
    with open(project, encoding="utf-8") as f:
        p = no_folders(json.load(f))
    p.get("job", {}).pop("deepl_key", None)
    folders = re.compile(r"(?:[A-Za-z]:)?(?:[\\/][^\\/\n\"„“:*?<>|]+)+[\\/](?=[^\\/\n]+)")          # im Protokoll: Ordner vor einem Dateinamen
    plain = lambda t: hide(ff.anon(t or ""))
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("meldung.txt", plain(told))
        z.writestr("projekt.dubsplice.json", plain(json.dumps(p, ensure_ascii=False, indent=1)))
        z.writestr("protokoll.txt", plain(folders.sub("", log_text or "")))
        z.writestr("system.txt", ff.anon(system_info()))
        for f in clips:
            z.write(f, "ausschnitt/" + os.path.basename(f), zipfile.ZIP_DEFLATED if f.endswith(".json") else zipfile.ZIP_STORED)
    return path


def make_zip(path, log_text, settings=None, files=(), names=()):
    """Erstellt die ZIP. Textdateien werden anonymisiert, Schlüssel und Filmnamen (names) entfernt."""
    hide = _hider(names)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("system.txt", ff.anon(system_info()))
        z.writestr("protokoll.txt", hide(ff.anon(log_text or "")))
        if settings:
            st = dict(settings)
            st.pop("deepl_key", None)
            st.pop("tmdb_key", None)
            st.pop("last_dirs", None)
            z.writestr("einstellungen.json", hide(ff.anon(json.dumps(st, ensure_ascii=False, indent=1))))
        for f in files:
            if f and os.path.isfile(f) and os.path.getsize(f) < 20e6:
                with open(f, "rb") as fh:
                    data = fh.read()
                try:
                    txt = data.decode("utf-8")
                    if f.endswith(".json"):
                        try:
                            j = json.loads(txt)
                            if isinstance(j, dict) and isinstance(j.get("job"), dict):
                                j["job"].pop("deepl_key", None)
                            txt = json.dumps(j, ensure_ascii=False, indent=1)
                        except Exception as e:      # noqa: BLE001
                            ff.dbg(f"[Hinweis] bugreport:64 ignoriert: {e}")
                    z.writestr(hide("/" + os.path.basename(f))[1:], hide(ff.anon(txt)))
                except UnicodeDecodeError:
                    pass
    return path
