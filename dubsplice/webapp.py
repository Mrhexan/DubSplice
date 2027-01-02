"""Browser-Oberfläche: kleiner Server nur für den eigenen Rechner, gerechnet wird mit pipeline.run_job wie in der Kommandozeile.

Schutz: Der Server ist nur unter 127.0.0.1 erreichbar. Jede Anfrage an /api braucht einen zufälligen Schlüssel im
Kopfteil „X-DubSplice“. Er steht in der Startadresse hinter dem „#“ – diesen Teil schickt der Browser nie mit. Andere
Webseiten können DubSplice deshalb nicht bedienen. Zusätzlich wird der Host geprüft (gegen DNS-Tricks)."""
import atexit
import dataclasses
import functools
import hashlib
import hmac
import io
import json
import os
import re
import secrets
import shutil
import base64
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import unicodedata
import urllib.request
import webbrowser
import zipfile
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

import numpy as np

from . import adjsubs as AS, advice as AD, anchor as AN, apart as APA, archive as AR, aspect as AP, branding as B, bugreport as BR, cache as CA, captions as CAP, checks as CK, cleanup as CU, clearsound as CS, clip as CL, compare as CP, control as CT, cutout as CO, cutreport as CR, diagnose as DG, discread as DR, doctor as DO, dvd as D, dynamics as DY, edits as ED, english as EN, evidence as EV, ff, filetools as FT, flows as FW, filmcard as FC, filmfacts as FF, flutter as FL, gapsubs as GS, getff as GF, getgpu as GG, handoff as HO, imdb as IM, issues as IS, library as LI, longcut as LC, longproject as LP, mac as M, markers as MK, moretools as MT, namesearch as N, offload as OFF, ocr as OC, output as O, ownclips as OWN, ownsubs as OSU, packets as PK, parts as PA, plans as PN, poster as PO, power as PW, practice as PRA, projectfile as PF, proofset as PS, quality as QL, refill as RF, refresh as RSH, release as RL, repair as RP, resultlist as RL2, restore as RS, saidwhere as SW, sample as SMP, series as SER, sharing as SC, sharper as SHP, shelf as SH, wording as WO, oldreport as OR, overview as OV, report as RE, reportsend as SEND, studio as SD, signs as SG, soundlab as SL, spectrum as SX, speech as SP, spot as SPOT, stems as SM, stock as SO, store as ST, subcheck as SK, subsync as SS, surround as SU, techinfo as TI, tidyname as TN, tips as TP, titles as TT, transcript as TS, translate as TR, tracksort as TSO, twin as TW, warp as WP
from .cutlist import seg_gain
from .jobs import channel_filter
from .assemble import shifted
from .project import save_project
from .pipeline import Job, _bw_find, check_pair, default_name, guess_tv, render_at, run_job, safe_name
from .version import VERSION

PORT = 8765
IDLE_END = 7200     # s: Ohne offene Seite und ohne Arbeit beendet sich ein unsichtbar gestartetes DubSplice
WEB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")
STATIC = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"), "/lang.js": ("lang.js", "text/javascript"), "/theme.js": ("theme.js", "text/javascript"),
          "/app.css": ("app.css", "text/css"), "/icon.png": (B.res("icon_256.png"), "image/png"), "/icon.svg": (B.res("icon.svg"), "image/svg+xml")}
MEDIA = set(".mkv .mk3d .mp4 .m4v .avi .asf .mxf .mov .qt .divx .evo .rm .rmvb .dv .dvr-ms .ts .m2ts .mts .m2t .trp .tp .rec .vob .mpg .mpeg .wmv .webm .flv .ogm .ogv .3gp .ac3 .eac3 .ec3 "
            ".dts .dtshd .thd .truehd .mlp .mka .mp3 .mp2 .aac .m4a .flac .wav .w64 .opus .ogg .wma .aiff .aif .ape "
            ".wv .tta .mpa .iso .img".split())
# Vom Browser einstellbar: Feld -> erlaubte Werte bzw. Typ. Alles andere behält die Vorgabe von Job.
CHOICES = {"channels": ("auto", "stereo", "5.1", "7.1", "mono"), "sensitivity": ("normal", "tolerant"),
           "subs_mode": ("none", "auto", "track", "file"), "bitrate": ("", *dict.fromkeys(b for f in O.FORMATS.values() for b in f.get("choices") or ())),
           "sample_rate": (0, 44100, 48000, 96000), "err_mode": ("keep", "bridge", "smooth"), "whisper_model": tuple(SP.MODELS.values()), "whisper_device": tuple(SP.DEVICES.values()),
           "track_names": ("", "german", "native"), "boost": ("", "ref", "lufs-23", "max", "3", "6", "9"),
           "restore": ("", "light", "strong"), "dynamics": ("", "speech", "night"),
           "cutter": ("", *SD.PROGRAMS), "fmt": tuple(O.FORMAT_NAMES), "container": ("mkv", "mp4"),
           "ref_lang": tuple(TR.BY_CODE), "adj_lang": tuple(TR.BY_CODE)}
SWITCHES = ("no_cuts", "follow_picture", "grade", "keep_better", "mux_mkv", "keep_orig", "no_default", "plain_subs", "loudness", "match_sound", "speech_cuts", "video_match", "tv_recording", "review", "dialog_check", "declip", "fix_hum", "fix_clicks", "fix_balance", "clearer", "air", "de2_better", "film_folder", "checksum", "manifest", "media_files", "trim", "gentle", "dub_subs", "subs_text", "azimuth",
            "tempo_auto", "keep_pitch", "allow_reorder", "detect_errors", "video_hw", "chapters", "previews", "debug")
NUMBERS = {"xfade_ms": (0, 200), "maxshift_min": (2, 120), "speech_ext_s": (0, 15), "extra_gain_db": (-12, 12), "calm_inserts": (0, 600), "min_insert_s": (0, 30)}       # erlaubter Bereich
KEEP = tuple(CHOICES) + tuple(NUMBERS) + tuple(s for s in SWITCHES if s not in ("tv_recording", "no_cuts", "follow_picture"))
MAX_LOG = 5000
MOVE = 4.0              # s: so weit lässt sich ein Schnitt im Browser verschieben (mehr Ton ist nicht geladen)


class Problem(Exception):
    """Fehler, dessen Text der Benutzer sehen soll."""


def _data_file(name):
    return os.path.join(B.data_dir(), name)


def _read_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_json(path, data):
    """Nur für den eigenen Benutzer lesbar (enthält bei „browser.json“ den Schlüssel)."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.{os.getpid()}.{threading.get_ident()}.neu"
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(tmp, path)


def _seg_view(segs):
    return [dict(src="alt" if s.get("alt") else s["src"], a=round(s["a"], 3), b=round(s["b"], 3)) for s in segs]


def _coarse(res):
    """Stücke der anzupassenden Spur ohne gültige Feinmessung (weder am Ton noch am Bild): (Anzahl, von)."""
    plan = [p for p in res.get("plan") or [] if not p.get("extra")]
    return [sum(1 for p in plan if not p.get("n_anchor") and not p.get("by_picture")), len(plan)]


def _trust(plan, s):
    """Woher die Lage eines Stücks stammt: sound (am Ton gemessen), sentence (Satz zugeordnet), picture (am Bild), near (von Nachbarn übernommen oder geschätzt), own, room"""
    if s["src"] != "de" or s.get("alt"):
        return None
    if s.get("room"):
        return "room"
    if s.get("anchor") or s.get("manual") or s.get("edited_src"):
        return "own"
    hit = [(min(s["b"], p["end"]) - max(s["a"], p["start"]), p) for p in plan if p["end"] > s["a"] and p["start"] < s["b"] and abs((p.get("d_fine") or p["d"]) - s["d"]) < 0.06]
    if not hit:
        return "near"
    p = max(hit, key=lambda x: x[0])[1]
    return "sentence" if p.get("by_sentence") else "sound" if p.get("n_anchor") else "near" if p.get("by_near") or not p.get("by_picture") else "picture"


def _follow(plan, segs, a, b, old, new, far=120.0):
    """Von Hand verschoben wurde a..b von old auf new. Welche ungemessenen Stücke daneben rücken mit? [(von, bis, Versatz)]
    Es geht nach beiden Seiten weiter, bis ein gemessenes Stück, ein großer Sprung oder ein längerer Einsatz der Referenz kommt."""
    out, by = [], new - old
    if abs(by) < 0.005 or abs(by) > 3:              # so weit weg ist es eine andere Stelle, keine Korrektur
        return out
    for left, ss in ((True, [s for s in reversed(segs) if s["a"] < a]), (False, [s for s in segs if s["b"] > b])):
        last = old
        for s in ss:
            lo, hi = (s["a"], min(s["b"], a)) if left else (max(s["a"], b), s["b"])
            if s["src"] != "de":
                if s["b"] - s["a"] > 2:
                    break
                continue
            if s.get("room"):
                continue
            if _trust(plan, s) not in ("near", "picture") or abs(s["d"] - last) > 0.6 or max(a - hi, lo - b) > far:
                break
            last = s["d"]
            if hi - lo >= 0.3:
                out.append((round(lo, 3), round(hi, 3), round(s["d"] + by, 4)))
    return sorted(out)


# ---------------------------------------------------------------------------- Dateien
def _stamp(path):
    st = os.stat(path)
    return st.st_size, st.st_mtime_ns


def _hours(v):
    """[von, bis] geprüft oder None"""
    try:
        a, b = int(v[0]), int(v[1])
    except (TypeError, ValueError, IndexError, KeyError):
        return None
    return (a, b) if a != b and 0 <= a < 24 and 0 <= b < 24 else None


def _drives():
    """Vergebene Laufwerke unter Windows, ohne sie anzusprechen: ["C:\\\\", …]"""
    try:
        return os.listdrives()
    except AttributeError:                                  # Python vor 3.12
        import ctypes
        import string
        bits = ctypes.windll.kernel32.GetLogicalDrives()
        return [f"{c}:\\" for k, c in enumerate(string.ascii_uppercase) if bits >> k & 1]
    except OSError:
        return []


def places():
    home = os.path.expanduser("~")
    out = [("Benutzerordner", home)]
    for label, names in (("Filme", ("Movies", "Videos")), ("Downloads", ("Downloads",)),
                         ("Schreibtisch", ("Desktop",))):
        p = next((os.path.join(home, n) for n in names if os.path.isdir(os.path.join(home, n))), None)
        if p:
            out.append((label, p))
    if os.name == "nt":
        # Nur nachsehen, welche Buchstaben vergeben sind. Jedes Laufwerk anzusprechen weckt schlafende Platten und wartet auf getrennte Netzlaufwerke, und das bei jedem Ordner
        out += [(f"Laufwerk {d[0]}:", d) for d in _drives()]
    elif M.MAC:
        try:
            out += [(n, os.path.join("/Volumes", n)) for n in sorted(os.listdir("/Volumes"))
                    if not n.startswith(".") and not os.path.islink(os.path.join("/Volumes", n))]
        except OSError:
            pass
    else:
        out.append(("Computer", "/"))
    return [dict(label=a, path=b) for a, b in out]


def _dvd_titles(path):
    if not D.is_dvd(path):
        return None
    try:
        return D.describe(path)
    except (OSError, ValueError):
        return None


def _dvd_still(q):
    """Ein Bild aus einem Titel, damit man bei mehreren Filmen auf einer DVD den richtigen erkennt"""
    n = str(q.get("title") or "")
    got = D.still(str(q.get("path") or ""), int(n)) if n.isdigit() else None
    if not got:
        raise Problem("Von diesem Titel gibt es kein Bild.")
    return got


def _dvd_clip(q):
    """Ein paar Sekunden aus einem Titel, damit man vor dem Auslesen weiß, was es ist"""
    n, a = str(q.get("title") or ""), str(q.get("audio") or "0")
    got = D.clip(str(q.get("path") or ""), int(n), _number(q.get("part"), 0, 1), int(a)) if n.isdigit() and a.isdigit() else None
    if not got:
        raise Problem("Dieser Titel lässt sich hier nicht abspielen.")
    return got


def is_project(name):
    return PF.is_project(name)


def browse(path):
    path = os.path.abspath(os.path.expanduser(path or "~"))
    if os.path.isfile(path) and path.lower().endswith((".iso", ".img")):          # ein Abbild öffnet sich wie ein DVD-Ordner
        t = _dvd_titles(path)
        if t is None:
            raise Problem("In diesem Abbild ist keine lesbare DVD oder Blu-ray.")
        return dict(path=path, up=os.path.dirname(path), places=places(), dvd=t, dirs=[], files=[], projects=[], texts=[], subs=[], images=[])
    if os.path.isfile(path):
        path = os.path.dirname(path)
    dirs, files, projects, texts, subs, images = [], [], [], [], [], []
    try:
        with os.scandir(path) as it:
            for e in it:
                if e.name.startswith((".", "$")):
                    continue
                try:
                    if e.is_dir():
                        dirs.append(e.name)
                    elif os.path.splitext(e.name)[1].lower() in MEDIA:
                        files.append(dict(name=e.name, size=e.stat().st_size))
                    elif e.name.lower().endswith(".srt"):
                        texts.append(dict(name=e.name, size=e.stat().st_size))
                        subs.append(texts[-1])
                    elif e.name.lower().endswith((".jpg", ".jpeg", ".png")):
                        images.append(dict(name=e.name, size=e.stat().st_size))
                    elif e.name.lower().endswith(AS.ENDS):
                        subs.append(dict(name=e.name, size=e.stat().st_size))
                    elif is_project(e.name):
                        projects.append(dict(name=e.name, size=e.stat().st_size))
                except OSError:
                    continue
    except PermissionError:
        raise Problem("Auf diesen Ordner darf DubSplice nicht zugreifen. Erlaube den Zugriff in den "
                      "Systemeinstellungen oder wähle einen anderen Ordner.") from None
    except OSError:
        raise Problem("Diesen Ordner gibt es nicht (mehr).") from None
    up = os.path.dirname(path)
    # Nur der geöffnete Ordner wird geprüft: In alle Unterordner zu schauen löst auf dem Mac Rückfragen aus
    return dict(path=path, up=up if up != path else None, places=places(), dvd=_dvd_titles(path),
                dirs=[dict(name=n, path=os.path.join(path, n)) for n in sorted(dirs, key=str.lower)],
                **{k: [dict(f, path=os.path.join(path, f["name"])) for f in sorted(x, key=lambda f: f["name"].lower())]
                   for k, x in (("files", files), ("projects", projects), ("texts", texts), ("subs", subs), ("images", images))})


PACKAGES = (".app", ".photoslibrary", ".musiclibrary", ".tvlibrary", ".fcpbundle", ".bundle", ".framework")


def _plain(s):
    """Vergleichsform: Groß/klein und die Mac-Schreibweise von Umlauten spielen keine Rolle."""
    return unicodedata.normalize("NFC", s).casefold()


def search(path, text, kind="file", limit=200, secs=6.0):
    """Ordner und Mediendateien, deren Name alle Suchwörter enthält – im Ordner und allen Unterordnern, nahe zuerst."""
    path = os.path.abspath(os.path.expanduser(path or "~"))
    words = _plain(str(text or "")).split()
    if not os.path.isdir(path):
        raise Problem("Diesen Ordner gibt es nicht (mehr).")
    if not words:
        raise Problem("Gib einen Suchbegriff ein.")
    skip = os.path.expanduser("~/Library") if M.MAC else None
    end, todo, dirs, files, more = time.monotonic() + secs, [path], [], [], False
    for d in todo:                  # wächst beim Durchlaufen: Ebene für Ebene
        if time.monotonic() > end or len(dirs) + len(files) >= limit:
            more = True
            break
        try:
            with os.scandir(d) as it:
                entries = sorted(it, key=lambda e: e.name.lower())
        except OSError:
            continue                # kein Zugriff auf diesen Unterordner
        for e in entries:
            if e.name.startswith((".", "$")):
                continue
            try:
                hit = all(w in _plain(e.name) for w in words)
                item = dict(name=e.name, path=e.path, where=os.path.relpath(d, path) if d != path else "")
                if e.is_dir():
                    if hit:
                        dirs.append(item)
                    # Verknüpfungen nicht folgen (Kreise), Programme und Mediatheken sind keine Ordner für den Benutzer
                    if not e.is_symlink() and e.path != skip and not e.name.lower().endswith(PACKAGES):
                        todo.append(e.path)
                elif hit and (is_project(e.name) if kind == "project" else e.name.lower().endswith(AS.ENDS) if kind == "subs" else e.name.lower().endswith((".jpg", ".jpeg", ".png")) if kind == "image" else kind in ("file", "any") and os.path.splitext(e.name)[1].lower() in MEDIA):
                    files.append(dict(item, size=e.stat().st_size))
            except OSError:
                continue
    more = more or len(dirs) + len(files) > limit
    dirs = dirs[:limit]
    return dict(dirs=dirs, files=files[:limit - len(dirs)], more=more)


def inspect(path, sound=True):
    path = os.path.abspath(os.path.expanduser((path or "").strip().strip('"')))
    if not os.path.isfile(path):
        raise Problem("Diese Datei gibt es nicht.")
    try:
        info = ff.probe(path)
    except (RuntimeError, ValueError, KeyError) as e:
        if ff.locked(path):
            raise Problem(str(e)) from None
        raise Problem("Diese Datei kann nicht gelesen werden. Ist sie vollständig und ein Film oder eine Tonspur?") \
            from None
    if not info["audio"] and sound:
        raise Problem("Diese Datei enthält keine Tonspur.")
    tv, why = guess_tv(path)
    v = info["video"][0] if info["video"] else None
    return dict(parts=[os.path.basename(p) for p in PA.siblings(path)], path=path, name=os.path.basename(path), dir=os.path.dirname(path), duration=info["duration"],
                video=f"{v['codec'].upper()}, {v['width']} × {v['height']}" if v else None, tv=tv, tv_why=why,
                audio=[dict(rel=a["rel"], text=ff.describe_audio(a), lang=TR.lang_from_tag(a["lang"]))
                       for a in info["audio"]], tracks=O.track_list(info) if v else [])


def _roles(q):
    """Beide Dateien wurden zusammen hineingezogen: Wer ist Referenz, wer wird angepasst?"""
    ps = [str(q.get(k) or "") for k in ("a", "b")]
    fs = [inspect(p, sound=False) for p in ps]
    from .techinfo import roles
    side = lambda f: dict(langs=[a["lang"] for a in f["audio"]], lines=int(f["video"].rsplit("×", 1)[1]) if f["video"] else 0, tv=f["tv"])
    n, why, sure = roles(side(fs[0]), side(fs[1]), str(q.get("adj") or "de"))
    return dict(en_path=fs[n]["path"], de_path=fs[1 - n]["path"], why=why, sure=sure)


_stills = threading.Semaphore(4)


def still(path, t):
    """Kleines Bild aus einem Film für den Filmstreifen."""
    path = os.path.abspath(os.path.expanduser(str(path or "")))
    try:
        t = float(t)
    except (TypeError, ValueError):
        raise Problem("Ungültige Zeitangabe.") from None
    if not os.path.isfile(path) or not 0 <= t < 1e6:
        raise Problem("An dieser Stelle gibt es kein Bild.")
    with _stills:
        p = subprocess.run([ff.FFMPEG, "-v", "error", "-nostdin", "-ss", f"{t:.1f}", "-i", path, "-map", "0:V:0", "-frames:v", "1", "-vf",
                            "scale=w='trunc(180*dar/2)*2':h=180", "-f", "image2pipe", "-c:v", "mjpeg", "-q:v", "5", "pipe:1"],
                           capture_output=True, check=False, timeout=60, **ff._POPEN_KW)
    if not p.stdout:
        raise Problem("An dieser Stelle gibt es kein Bild.")
    return p.stdout


def levels(path, track, n=120):
    """Hüllkurve einer Tonspur aus Stichproben: n-mal eine Sekunde, gleichmäßig verteilt, 0 (still) bis 1 (laut). Den ganzen Ton zu lesen würde zu lange dauern."""
    path = os.path.abspath(os.path.expanduser(str(path or "")))
    if not os.path.isfile(path) or not str(track or "0").isdigit():
        raise Problem("Diese Tonspur gibt es nicht.")
    dur = ff.probe(path)["duration"]

    def one(i):
        with _stills:
            r = subprocess.run([ff.FFMPEG, "-v", "error", "-nostdin", "-ss", f"{dur * (i + 0.5) / n:.1f}", "-t", "1", "-i", path, "-map", f"0:a:{int(track or 0)}", "-vn", "-ac", "1", "-ar", "8000",
                                "-f", "f32le", "pipe:1"], capture_output=True, check=False, timeout=60, **ff._POPEN_KW).stdout
        x = np.frombuffer(r[:len(r) // 4 * 4], np.float32)
        return 20 * np.log10(np.sqrt(np.mean(x * x)) + 1e-6) if len(x) else -120.0
    with ThreadPoolExecutor(4) as p:
        db = np.array(list(p.map(one, range(n))))
    lo, top = np.percentile(db, 4), max(-50.0, float(np.percentile(db, 98)))
    return dict(loud=round(float(np.percentile(db, 90)), 1), levels=[round(float(x), 2) for x in np.clip((db - lo) / max(12.0, top - lo), 0, 1) ** 1.3 * 0.93 + 0.05])


def project(path):
    """Angaben eines gespeicherten Projekts für das Formular."""
    path = os.path.abspath(os.path.expanduser(str(path or "").strip().strip('"')))
    d = _read_json(path)
    j = d.get("job")
    if not isinstance(j, dict) or not d.get("segs"):
        raise Problem("Das ist kein DubSplice-Projekt.")
    for k, who in (("en_path", "Referenz"), ("de_path", "anzupassende Fassung")):
        j[k] = TN.now(j.get(k))                   # inzwischen umbenannt oder verschoben?
        if not os.path.isfile(j.get(k) or ""):
            raise Problem(f"Die {who} dieses Projekts liegt nicht mehr am alten Ort: {j.get(k)}")
    return dict(path=path, name=os.path.basename(path), created=d.get("created", ""), out_dir=PF.home(path),
                out_name=PF.stem(os.path.basename(path)),
                **{k: j.get(k) for k in ("en_path", "de_path", "en_track", "de_track", "ref_lang", "adj_lang", "tv_recording")})


def open_path(path, reveal=False):
    if not os.path.exists(path):
        raise Problem("Diese Datei gibt es nicht mehr.")
    if M.MAC:
        subprocess.run(["/usr/bin/open", *(["-R"] if reveal else []), path], check=False)
    elif os.name == "nt":
        if reveal:
            subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
        else:
            os.startfile(path)      # noqa
    else:
        subprocess.Popen(["xdg-open", os.path.dirname(path) if reveal else path])


# ---------------------------------------------------------------------------- Aufträge
def _took(s):
    return f"{s:.0f} s" if s < 90 else f"{s / 60:.0f} min"


CUES = ("cues", "cue", "uncue")         # Änderungen an den eigenen Untertiteln, siehe ownsubs


class Queue:
    def __init__(self):
        self.lock = threading.RLock()
        self.jobs = []
        self.log = []               # [(Nummer, Text)]
        self.n_log = 0
        self.next_id = 1
        self.closing = False        # beim Beenden bleibt ein laufender Auftrag gemerkt
        self.worker = None
        self.pending = None         # wartet auf den Benutzer: dict(id, kind, …)
        self.review = None          # Daten der laufenden Kontrolle
        self.review_lock = threading.Lock()
        self.touched = 0.0          # zuletzt etwas im Browser angeklickt: So lange beginnt nichts von selbst
        self.side = None            # laufende oder letzte Nebenaufgabe: dict(what, running, progress, text, result, error)
        self.side_worker, self.caption_lock = None, threading.Lock()
        self.sample = None          # zuletzt gerechnete Hörprobe „auffrischen“: (Schlüssel, {vorher, nachher})
        self.sample_lock = threading.Lock()
        self.hours = _hours(_read_json(_data_file("browser_einstellungen.json")).get("hours"))
        self.limit = float(_read_json(_data_file("browser_einstellungen.json")).get("limit") or 0)
        self.mains = bool(_read_json(_data_file("browser_einstellungen.json")).get("mains"))       # nur am Strom rechnen
        self.unplugged, self.anyway = False, False
        self.alarm = None
        self.watch = ST.load_watch()
        self._watch_start()
        for job in ST.load_queue("browser", deepl_key=_translator()):        # vom letzten Mal; startet erst auf Wunsch
            self.jobs.append(dict(self._entry(job, "gemerkt"), aside=bool(job.project_file)))          # fertig analysiert, geht gleich im Editor auf

    def _entry(self, job, status):
        self.next_id += 1
        return dict(id=self.next_id - 1, name=safe_name(job.out_name) or default_name(job.en_path, job.adj_lang, job.de_path),
                    ref=os.path.basename(job.en_path), adj=os.path.basename(job.de_path), ref_name=TR.lang_name(job.ref_lang),
                    adj_name=TR.lang_name(job.adj_lang), status=status, progress=None, error=None, result=None, _job=job)

    def _keep(self):
        """Unfertige Aufträge merken (bei jeder Änderung, damit auch ein Absturz nichts kostet)."""
        with self.lock:
            ST.save_queue("browser", [(j["_job"], j.get("_started")) for j in self.jobs if j["status"] in ("wartet", "läuft", "gemerkt")])

    def resume(self, jid=None):
        with self.lock:
            for j in self.jobs:
                if j["status"] == "gemerkt" and jid in (None, j["id"]):
                    if jid is not None and j.get("aside"):          # öffnet sofort und kommt deshalb vor alles, was erst rechnen muss
                        first = next((k for k, x in enumerate(self.jobs) if x["status"] == "wartet"), None)
                        if first is not None and first < self.jobs.index(j):
                            self.jobs.remove(j)
                            self.jobs.insert(first, j)
                    j.update(status="wartet", aside=False)
                    if jid is not None:
                        break
        self.start()

    # ---- Sicht für den Browser
    def state(self, since=0):
        with self.lock:
            p = self.pending
            return dict(jobs=[self._view(j) for j in self.jobs], ends=self._ends(), busy=self.busy(), paused=ff.CANCEL.paused, watch=self.watch_view(), hours=self.hours, resting=not self.in_hours(), unplugged=self.unplugged or self.mains and not self.anyway and any(j["status"] == "wartet" for j in self.jobs) and PW.on_battery(),
                        pending={k: v for k, v in p.items() if not k.startswith("_")} if p else None,
                        log=[t for n, t in self.log if n > since], log_no=self.n_log, tips=len(TP.pending()),
                        side=dict(what=self.side["what"], progress=self.side["progress"]) if self.side and self.side["running"] else None)

    def _ends(self):
        """Geschätzte Fertig-Zeit der laufenden und wartenden Aufträge: {Nummer: Unixzeit}. Nur mit Erfahrung und solange nichts auf den Benutzer wartet."""
        pace, t, out = ST.pace(), time.time(), {}
        if not pace or self.pending or ff.CANCEL.paused or self.hours:
            return out
        for j in self.jobs:
            if j["status"] == "läuft":
                e = (j["progress"] or {}).get("eta_total")
                if e is None:
                    return {}
                t += e
            elif j["status"] == "wartet":
                t += pace * j.get("_dur", 5400)
            else:
                continue
            out[j["id"]] = round(t / 60) * 60
        return out

    @staticmethod
    def _view(j):
        return {k: v for k, v in j.items() if not k.startswith("_")}

    def busy(self):
        return self.worker is not None and self.worker.is_alive()

    def say(self, text):
        with self.lock:
            self.n_log += 1
            self.log.append((self.n_log, ff.anon(text)))
            del self.log[:-MAX_LOG]

    def get(self, jid):
        j = next((j for j in self.jobs if j["id"] == jid), None)
        if j is None:
            raise Problem("Diesen Auftrag gibt es nicht mehr.")
        return j

    # ---- Bedienung
    def add(self, d, job=None):
        job = job or make_job(d, keep=d.get("once") is not True)          # once: nur eine Vergleichsprobe, die eigenen Einstellungen bleiben
        self._make_room()
        with self.lock:
            if self.side and self.side["running"]:
                raise Problem(f"Es läuft noch etwas anderes ({self.side['what']}). Bitte warte, bis es fertig ist.")
            j = self._entry(job, "wartet")
            j["_langs"] = _more_langs((d or {}).get("then"), job)
            try:
                j["_dur"] = ff.probe(job.en_path)["duration"]
            except (RuntimeError, OSError, ValueError):
                pass
            target = os.path.normcase(os.path.join(job.out_dir, j["name"]))
            for o in self.jobs:
                if o["status"] in ("wartet", "läuft", "gemerkt") and \
                        os.path.normcase(os.path.join(o["_job"].out_dir, o["name"])) == target:
                    raise Problem("Ein wartender Auftrag schreibt schon in dieselbe Datei. Bitte einen anderen Namen wählen.")
            self.jobs.append(j)
        self._keep()
        self.start()
        return j["id"]

    def in_hours(self, now=None):
        """Darf jetzt gerechnet werden? hours = (von, bis) in vollen Stunden, auch über Mitternacht, oder None."""
        if self.mains and not self.anyway and PW.on_battery():
            return False
        if not self.hours:
            return True
        a, b = self.hours
        h = time.localtime(now).tm_hour
        return a <= h < b if a < b else h >= a or h < b

    def set_hours(self, q):
        h = _hours([q.get("from"), q.get("to")]) if q.get("on") else None
        if q.get("on") and h is None:
            raise Problem("Gib zwei verschiedene volle Stunden an, zum Beispiel 23 und 7.")
        self.hours = h
        _change(hours=list(h) if h else None)
        self.start()

    def start(self):
        with self.lock:
            if self.busy() or not any(j["status"] == "wartet" for j in self.jobs):
                return
            if not self.in_hours():                 # später noch einmal nachsehen
                if not self.closing and not (self.alarm and self.alarm.is_alive() and self.alarm is not threading.current_thread()):
                    self.alarm = threading.Timer(30, self.start)
                    self.alarm.daemon = True
                    self.alarm.start()
                return
            ff.CANCEL.clear()
            self.worker = threading.Thread(target=self._work, daemon=True)
            self.worker.start()

    def remove(self, jid):
        with self.lock:
            j = self.get(jid)
            if j["status"] == "läuft":
                raise Problem("Der Auftrag läuft gerade. Bitte zuerst abbrechen.")
            self.jobs.remove(j)
        self._keep()

    def forget(self, ids):
        """Fertige Filme aus der Liste nehmen, samt ihrem Auftrag und dem Protokoll. Dateien bleiben"""
        if not ids or not isinstance(ids, (str, list)):
            raise Problem("Kein Film gewählt.")
        gone = ST.drop_history(ids)
        out = {os.path.normcase(x.get("output") or "") for x in gone}
        with self.lock:
            self.jobs[:] = [j for j in self.jobs if not (j["status"] == "fertig" and os.path.normcase(j.get("_output") or "-") in out)]
            quiet = bool(gone) and not any(j["status"] in ("läuft", "fertig", "Fehler", "abgebrochen") for j in self.jobs)
            if quiet:                       # im Protokoll steht nur noch, was gerade vergessen wurde
                self.log.clear()
        return dict(n=len(gone), quiet=quiet)

    def use_profile(self, name):
        """Ein Profil auf alle wartenden Aufträge anwenden. Dateien, Sprachen, Name und Zielordner bleiben."""
        p = ST.offers().get(str(name or ""))
        if p is None:
            raise Problem("Dieses Profil gibt es nicht.")
        n = 0
        with self.lock:
            for j in self.jobs:
                if j["status"] in ("wartet", "gemerkt"):
                    j["_job"] = dataclasses.replace(j["_job"], **{k: v for k, v in p.items() if hasattr(j["_job"], k) and k not in ("ref_lang", "adj_lang", "release")})
                    n += 1
        self._keep()
        return dict(n=n)

    def set_limit(self, q):
        """Höchstdauer je Auftrag in Stunden, 0 schaltet sie ab. Wartezeit auf den Benutzer und Pausen zählen nicht."""
        self.limit = _number(q.get("hours") or 0, 0, 48)
        _change(limit=self.limit)

    def set_spot(self, q):
        """Fertige Filme einmal am Tag stichprobenartig prüfen, wenn nichts anderes läuft"""
        _change(spot=bool(q.get("on")))

    def flow_start(self, i, files):
        self._side_start("Ablauf", lambda P: FW.run_many(i, files, P))

    def flow_due(self, now=None):
        """Neue Dateien in überwachten Ordnern durch ihren Ablauf schicken, wenn sonst nichts läuft"""
        if self.busy() or self.side and self.side["running"] or not FW.watched():
            return False
        todo = FW.due()
        if not todo:
            return False
        i = todo[0][0]

        def run(P):
            r = {}
            for k in dict.fromkeys(x for x, _ in todo):
                r = FW.run_many(k, [p for x, p in todo if x == k], P)
                for t in r["lines"]:
                    self.say("Überwachter Ordner: " + t.strip())
            return dict(text=r["text"], out=None)
        self._side_start("Ablauf", run)
        return bool(i)

    def flow_watch(self, every=60):
        while not self.closing:
            time.sleep(every)
            try:
                self.flow_due()
            except (Problem, ValueError, OSError) as e:
                ff.dbg(f"[Ablauf] {e}")

    def newcomers_due(self, now=None):
        """Neue Filme der Sammlung anhören, wenn eingeschaltet und sonst nichts läuft"""
        from . import newcomers as NC
        if not _read_json(_data_file("browser_einstellungen.json")).get("newcomers") or self.busy() or self.side and self.side["running"] or any(j["status"] == "wartet" for j in self.jobs):
            return False
        if self.hours and not self.in_hours(now) or not self._alone() or not NC.due(now):
            return False

        def run(P):
            r = NC.look(P)
            for x in r["weak"]:
                self.say(f"Neu in der Sammlung, mit auffälligem Ton: {x['name']} ({x['points']} Punkte)")
            if r["weak"]:
                ST.tell_phone(f"Neu in der Sammlung, mit auffälligem Ton: {', '.join(x['name'] for x in r['weak'])}", self.say)
            return dict(text=f"{r['new']} neue Filme")
        self._side_start("Neue Filme", run, auto=True)
        return True

    def spot_due(self, now=None):
        """Ist die tägliche Stichprobe fällig? Startet sie. Nur wenn DubSplice gerade nichts zu tun hat."""
        p, now = _data_file("browser_einstellungen.json"), now or time.time()
        d = _read_json(p)
        if not d.get("spot") or not self._alone() or now - float(d.get("spot_last") or 0) < 86400 or self.busy() or self.side and self.side["running"] or any(j["status"] == "wartet" for j in self.jobs):
            return False
        _change(spot_last=now)

        def run(P):
            got = AD.spot_check(3, P)
            bad = [f"{os.path.basename(x['path'])}: {x['bad']}" for x in got if x["bad"]]
            _change(spot_bad=bad)
            for t in bad:
                self.say("Stichprobe: " + t)
            return dict(kind="check", lines=[dict(text=f"{os.path.basename(x['path'])}: {x['bad'] or 'in Ordnung'}") for x in got])
        self._side_start("Stichprobe", run, auto=True)
        return True

    def proof_run(self, xs, auto=False):
        """Filme des Prüfsatzes nachrechnen und Verschlechterungen melden"""
        def run(P):
            got = []
            for n, x in enumerate(xs):
                got.append(PS.check(x, lambda f, t="", n=n, x=x: P((n + f) / len(xs), f"{x['name']}: {t}" if t else x["name"])))
                if PS.bad(got[-1]):
                    self.say("Prüfsatz: " + PS.tell(got[-1]))
                    ST.tell_phone("Prüfsatz: " + PS.tell(got[-1]), self.say)
            return dict(kind="proof", lines=[dict(text=PS.tell(x)) for x in got])
        self._side_start("Prüfsatz", run, auto)

    def proof_due(self, now=None):
        """Nachts, wenn nichts anderes läuft: einen Film des Prüfsatzes nachrechnen. Gilt eine eigene Rechenzeit, dann in dieser."""
        if self.busy() or self.side and self.side["running"] or any(j["status"] == "wartet" for j in self.jobs):
            return False
        if not (self.in_hours(now) if self.hours else time.localtime(now).tm_hour < 6):
            return False
        x = PS.due(now) if self._alone() and _read_json(_data_file("browser_einstellungen.json")).get("proof_auto", True) is not False else None
        if x is None:
            return False
        self.proof_run([x], auto=True)
        return True

    def spot_watch(self, every=600):
        while not self.closing:
            time.sleep(every)
            try:
                ST.tell_held(self.say)
                self.power_check()
                _update_due()
                self.spot_due() or self.imdb_due() or self.proof_due() or self.newcomers_due()
            except Problem:
                pass                        # gerade beschäftigt, beim nächsten Mal wieder

    def _guard(self, j, stop, every=5.0):
        """Notbremse: zählt nur, was wirklich gerechnet wird"""
        used, last, told = 0.0, time.time(), 0.25
        while not stop.wait(every):
            now, p = time.time(), j.get("progress") or {}
            if self.mains:
                self.power_check()
            if used > 300 and (p.get("overall") or 0) >= told:                 # kurze Aufträge brauchen keinen Zwischenstand
                told = 0.25 * (int(p["overall"] / 0.25) + 1)
                if p["overall"] < 0.97:
                    ST.tell_progress(j["name"], p["overall"], p.get("eta_total"), self.say)
            if not self.pending and not ff.CANCEL.paused:
                used += now - last
                j["_used"] = used
            last = now
            if self.limit and used > self.limit * 3600:
                self.say("Angehalten: Der Auftrag rechnet länger als die eingestellte Höchstdauer.")
                j["_late"] = True
                ff.CANCEL.set()
                return

    def shift(self, jid, by, before=None):
        """Wartenden Auftrag nach vorn (-1) oder hinten (+1) schieben, oder vor den Auftrag before setzen (-1: ans Ende)."""
        if before is not None:
            with self.lock:
                j = self.get(jid)
                if j["status"] not in ("wartet", "gemerkt"):
                    raise Problem("Nur wartende Aufträge lassen sich verschieben.")
                k = next((o for o in self.jobs if o["id"] == before and o["status"] in ("wartet", "gemerkt")), None)
                if k is not j:
                    self.jobs.remove(j)
                    self.jobs.insert(self.jobs.index(k) if k else len(self.jobs), j)
            return self._keep()
        with self.lock:
            w = [j for j in self.jobs if j["status"] in ("wartet", "gemerkt")]
            j = self.get(jid)
            if j not in w:
                raise Problem("Nur wartende Aufträge lassen sich verschieben.")
            k = w.index(j) + (1 if by > 0 else -1)
            if 0 <= k < len(w):
                a, b = self.jobs.index(j), self.jobs.index(w[k])
                self.jobs[a], self.jobs[b] = self.jobs[b], self.jobs[a]
        self._keep()

    def pause(self, on):
        if on and not self.busy():
            raise Problem("Gerade läuft kein Auftrag.")
        self.unplugged = False
        ff.CANCEL.pause(bool(on))

    def set_mains(self, q):
        """on: nur am Strom rechnen. anyway: diesmal trotzdem weiter, bis der Rechner wieder am Strom war"""
        if "on" in q:
            _change(mains=bool(q["on"]))
            self.mains = bool(q["on"])
        self.anyway = bool(q.get("anyway"))
        self.power_check()

    def power_check(self):
        """Ohne Strom anhalten, mit Strom von selbst weiter"""
        off = self.mains and PW.on_battery()
        if not off:
            self.anyway = False
        if off and not self.anyway and self.busy() and not ff.CANCEL.paused and not self.pending:
            self.say("Der Rechner läuft auf Akku. Es geht weiter, sobald er am Strom hängt.")
            ff.CANCEL.pause(True)
            self.unplugged = True
        elif self.unplugged and (not off or self.anyway):
            self.unplugged = False
            ff.CANCEL.pause(False)
        if not off or self.anyway:
            self.start()

    # ---- Filmordner
    def pairs_start(self, ref, adj):
        a, b = (os.path.abspath(os.path.expanduser(str(x or ""))) for x in (ref, adj))
        if not ref or not adj or not all(os.path.isdir(x) for x in (a, b)):
            raise Problem("Wähle zwei Ordner.")

        def run(P):
            fa, fb = LI.films(a), LI.films(b)
            if os.path.normcase(a) == os.path.normcase(b):
                raise ValueError("Beide Fassungen müssen in verschiedenen Ordnern liegen.")
            if not fa or not fb:
                raise ValueError("In mindestens einem der Ordner liegen keine Filme.")
            pairs, ra, rb = LI.pair(fa, fb, _same_film, progress=P)
            name = os.path.basename
            return dict(pairs=[dict(p, ref_name=name(p["ref"]), adj_name=name(p["adj"])) for p in pairs], left=[name(x) for x in ra + rb])
        self._side_start("Filme zuordnen", run)

    def pairs_add(self, pairs, out_dir, settings):
        """Gefundene Paare mit den aktuellen Einstellungen einreihen. Rückgabe: (Zahl, Fehler)"""
        n, bad = 0, []
        for p in pairs:
            try:
                job = auto_job(p["ref"], p["adj"], p.get("out") or out_dir, settings)
                self.add(None, job=dataclasses.replace(job, out_name=p.get("name") or default_name(job.en_path, job.adj_lang)) if p.get("season") else job)         # der Name der ausgelesenen Folge nennt nur die Scheibe
                n += 1
            except Problem as e:
                bad.append(f"{os.path.basename(p['adj'])}: {e}")
        return n, bad

    def discs_start(self, q):
        """Mehrere DVDs. what: list (Titel aller Scheiben in places zeigen) oder read (picks=[[Pfad, Nummer, Nummern der Tonspuren und der Untertitel, die wegbleiben]] nach out auslesen)"""
        if q.get("what") == "list":
            def run(P):
                xs, notes = DR.scan(q.get("places") or [], P)
                self.discs = xs
                return dict(discs=xs, notes=notes)
            return self._side_start("DVDs ansehen", self._told(run))
        if q.get("what") != "read" or not getattr(self, "discs", None):
            raise Problem("Zeige zuerst die Titel an.")

        def read(P):
            r = DR.read(q.get("picks") or [], self.discs, q.get("out"), self.say, P, small=bool(q.get("small")))
            FT.remember("DVDs auslesen", os.path.dirname(r["files"][0]) if r["files"] else "", r["files"])
            return r
        self._side_start("DVDs auslesen", self._told(read))

    def season_start(self, q):
        """Ganze Staffel. what: plan (Folgen zuordnen) oder read (die angekreuzten auslesen und danach einreihen)"""
        folder, out, st = str(q.get("folder") or ""), str(q.get("out") or "").strip(), q.get("settings") or {}
        if q.get("what") == "plan":
            def run(P):
                r = SER.plan(folder, [str(x) for x in q.get("refs") or []], st.get("ref_lang") or "en", st.get("adj_lang") or "de", P)
                for x in r["rows"]:
                    old = SH.needed_by(x["ref"])
                    x.update(ref_name=os.path.basename(x["ref"]), done=os.path.basename(old[0]["output"]) if old else "")
                if q.get("names"):
                    P(0.95, "Folgentitel werden nachgeschlagen")
                    r["notes"] += SER.named(r["rows"], _keys().get("tmdb", ""))
                self.season = (r["folder"], r["rows"])
                return dict(r, rows=[{k: v for k, v in x.items() if k != "show"} for x in r["rows"]])
            return self._side_start("Folgen zuordnen", self._told(run))
        if q.get("what") != "read" or not getattr(self, "season", None):
            raise Problem("Ordne zuerst die Folgen zu.")
        out = os.path.abspath(os.path.expanduser(out)) if out else ""
        if not os.path.isdir(out):
            raise Problem("Wähle, wohin die fertigen Folgen sollen.")
        rows = [x for x in self.season[1] if x["code"] in set(q.get("codes") or [])]
        if not rows:
            raise Problem("Kreuze mindestens eine Folge an.")

        def read(P):
            r = SER.read(self.season[0], rows, out, self.say, P)

            def add(tries=20):                  # erst, wenn die Nebenaufgabe zu Ende ist
                if self.side and self.side["running"] and tries:
                    return threading.Timer(0.5, add, (tries - 1,)).start()
                for t in self.pairs_add([dict(ref=p["ref"], adj=p["adj"], season=True, **(dict(name=p["row"]["name_new"], out=SER.home(p["row"], out)) if p["row"].get("show") else {})) for p in r["pairs"]], out, st)[1]:
                    self.say("Staffel: " + t)
            if r["pairs"] and not self.closing:
                threading.Timer(0.5, add).start()
            return dict(n=len(r["pairs"]), bad=r["bad"], stopped=r["stopped"])
        self._side_start("Folgen auslesen", self._told(read))

    @staticmethod
    def _told(fn):
        """Fehler, deren Text der Nutzer sehen soll, unverändert weitergeben"""
        def run(P):
            try:
                return fn(P)
            except ValueError as x:
                raise D.DvdError(str(x)) from None
        return run

    def watch_view(self):
        w = self.watch
        return dict(on=True, ref=w["ref"], adj=w["adj"], out=w["out"], text=w.get("text", "")) if w else dict(on=False)

    def watch_set(self, d):
        """Überwachung einschalten (ref, adj, out) oder ausschalten."""
        if not d.get("on"):
            self.watch = None
            ST.save_watch(None)
            return
        ref, adj, out = (os.path.abspath(os.path.expanduser(str(d.get(k) or ""))) for k in ("ref", "adj", "out"))
        if not all(d.get(k) and os.path.isdir(x) for k, x in (("ref", ref), ("adj", adj), ("out", out))):
            raise Problem("Für das Überwachen braucht es drei vorhandene Ordner: Referenz, anzupassende Fassung und Ziel.")
        if len({os.path.normcase(x) for x in (ref, adj)}) < 2:
            raise Problem("Beide Fassungen müssen in verschiedenen Ordnern liegen.")
        old = ST.load_watch() or {}
        self.watch = dict(ref=ref, adj=adj, out=out, done=old.get("done") or [], settings={k: d["settings"][k] for k in KEEP if k in (d.get("settings") or {})})
        ST.save_watch(self.watch)
        self._watch_start()

    def _watch_start(self):
        w = self.watch
        if w:
            threading.Thread(target=self._watch_loop, args=(w,), daemon=True).start()

    def _watch_loop(self, w, every=30.0):
        """Alle halbe Minute nachsehen. Zugeordnet wird nur, wenn sonst nichts läuft: Der Schnelltest teilt sich den Abbruch-Schalter."""
        eye, due = LI.Watch(w["ref"], w["adj"]), False
        while self.watch is w and not self.closing:
            a, b, fresh = eye.look()
            due |= fresh
            a, b = ([p for p in x if p not in w["done"]] for x in (a, b))
            w["text"] = f"{len(a)} und {len(b)} neue Filme warten auf ihr Gegenstück" if a or b else "Keine neuen Filme"
            if due and a and b and not self.busy() and not (self.side and self.side["running"]):
                try:
                    self._side_start("Überwachung", lambda P, a=a, b=b: self._watch_pair(w, a, b, P))
                    due = False
                except Problem:
                    pass
            time.sleep(every)

    def _watch_pair(self, w, a, b, P):
        pairs, *_ = LI.pair(a, b, _same_film, progress=P)
        sure = [p for p in pairs if p["sure"]]
        for p in sure:
            w["done"] += [p["ref"], p["adj"]]
        ST.save_watch(w)
        threading.Timer(1.0, lambda: self._watch_add(w, sure)).start()        # erst, wenn die Nebenaufgabe zu Ende ist
        return dict(found=len(sure))

    def _watch_add(self, w, pairs):
        n, bad = self.pairs_add(pairs, w["out"], w["settings"])
        for x in bad:
            self.say("Überwachung: " + x)
        if n:
            self.say(f"Überwachung: {n} neue(r) Film(e) eingereiht.")

    def cancel(self, jid):
        with self.lock:
            if self.get(jid)["status"] == "läuft":
                ff.CANCEL.set()
                if self.pending:
                    self.pending["_answer"] = None
                    self.pending["_event"].set()

    def retry(self, jid):
        with self.lock:
            j = self.get(jid)
            if j["status"] not in ("Fehler", "abgebrochen"):
                return
            job = j["_job"]
            pj = PF.beside(os.path.join(job.out_dir, j["name"]))
            # Analyse war schon fertig (z. B. Fehler erst beim MKV): nicht noch einmal rechnen
            if os.path.isfile(pj) and os.path.getmtime(pj) >= j.get("_started", float("inf")):
                job.project_file = pj
            j.update(status="wartet", error=None, why=None, progress=None)
        self._keep()
        self.start()

    def answer(self, pid, value):
        with self.lock:
            p = self.pending
            if not p or p["id"] != pid or p["kind"] != "ask":
                raise Problem("Diese Frage ist schon beantwortet.")
            p["_answer"] = bool(value)
            p["_event"].set()

    # ---- Nebenaufgaben (nie gleichzeitig mit einem Auftrag: beide teilen sich den Abbruch-Schalter)
    def _make_room(self):
        """Läuft gerade etwas, das DubSplice von selbst begonnen hat (Prüfsatz, Stichprobe, neue Filme), macht es Platz. Es kommt später wieder dran"""
        with self.lock:
            st, t = self.side, self.side_worker
            if not st or not st["running"] or not (st.get("auto") or st.get("yields")):
                return
            ff.CANCEL.set()
        self.touched = time.time()
        if t is not threading.current_thread():
            t.join(30)
        self.say(f"{st['what']} unterbrochen, weil du etwas anderes gestartet hast." + (" Das wird später nachgeholt." if st.get("auto") and not st.get("yields") else ""))

    def _alone(self, now=None):
        """Sitzt niemand davor? Erst eine halbe Stunde nach dem letzten Klick beginnt etwas von selbst"""
        return time.time() - self.touched > 1800

    def _side_start(self, what, fn, auto=False, yields=False):
        """fn(Fortschritt) im Hintergrund; der Browser fragt side_state ab. auto: von selbst begonnen, weicht allem, was jemand anklickt. yields: weicht auch, wenn jemand es selbst begonnen hat"""
        if not auto:
            self._make_room()
        with self.lock:
            if self.busy():
                raise Problem("Es läuft noch ein Auftrag. Das geht erst danach.")
            if self.side and self.side["running"]:
                raise Problem(f"Es läuft schon etwas anderes ({self.side['what']}).")
            ff.CANCEL.clear()
            self.side = st = dict(what=what, auto=auto, yields=yields, running=True, progress=0.0, text="", result=None, error=None)
            self.side_worker = threading.Thread(target=self._side, args=(fn, st), daemon=True)
            self.side_worker.start()

    def _side(self, fn, st):
        end = {}
        try:
            end["result"] = fn(lambda f, text="": st.update(progress=f, text=text))
        except ff.Cancelled:
            end["error"] = "Abgebrochen."
        except (D.DvdError, CP.CompareError, DO.DoctorError) as e:
            end["error"] = str(e)
        except Exception as e:      # noqa: BLE001
            self.say(f"FEHLER: {e}\n{traceback.format_exc()}")
            end["error"] = f"Das hat nicht geklappt: {ff.anon(str(e))[:300]}"
        with self.lock:
            st.update(end, running=False)

    def side_state(self):
        with self.lock:
            return dict(self.side or dict(what="", running=False, progress=0.0, text="", result=None, error="Es läuft nichts."))

    def side_stop(self):
        with self.lock:
            if self.side and self.side["running"]:
                ff.CANCEL.set()

    def dvd_start(self, path, title=None):
        path = os.path.abspath(os.path.expanduser(str(path or "").strip().strip('"')))
        if not D.is_dvd(path):
            raise Problem("Hier ist keine DVD.")
        title = int(title) if title else None
        self._side_start("DVD auslesen", lambda P: D.convert(path, self.say, P, title=title))

    def cuts_start(self, q):
        """Schnittbericht mit Standbildern zu einem fertigen Film."""
        e = _past(q)
        if not e["has_project"]:
            raise Problem("Zu diesem Film gibt es keine Projektdatei mehr.")

        def run(P):
            longer = getattr(self, "longer", None)
            r = CR.build(e["project"], progress=P, find_texts=bool(q.get("texts")), film=(lambda t: ST.file_time(e, t)) if e.get("gone") or e.get("start") else None, inserted=longer[1] if q.get("long") and longer and longer[0] == e["id"] else None)
            open_path(_in_english(r["report"]) if q.get("english") else r["report"])
            return dict(name=os.path.basename(r["report"]), missing=len(r["missing"]), extra=len(r["extra"]), texts=len(r["texts"]))
        self._side_start("Schnittbericht", run)

    def long_start(self, q):
        """Lange Fassung: Szenen aus der anderen Fassung samt Bild und Ton einsetzen."""
        e = _past(q)
        if not e["has_project"]:
            raise Problem("Zu diesem Film gibt es keine Projektdatei mehr.")

        def run(P):
            try:
                if q.get("what") == "ads":
                    return dict(ads=LC.ads(e["project"], P))
                if q.get("what") == "look":
                    return LC.preview(e["project"], P)
                if q.get("what") == "titlelist":                # zu jeder Stelle beide Bilder
                    rows = LC.title_list(e["project"], lambda f, t="": P(0.85 * f, t))
                    p = LC.load(e["project"])
                    with ThreadPoolExecutor(6) as ex:
                        for k, (x, one, two) in enumerate(zip(rows, ex.map(lambda x: CR._still(p["ref"], x["shot"]), rows), ex.map(lambda x: CR._still(p["adj"], x["other"]), rows))):
                            x.update(pic=one, pic2=two)
                            P(0.85 + 0.15 * (k + 1) / len(rows), "Standbilder werden geholt")
                    return dict(scenes=rows)
                if q.get("what") in ("list", "shortlist", "adlist"):
                    brief = q["what"] != "list"
                    rows = LC.ad_list(e["project"], lambda f, t="": P(0.8 * f, t)) if q["what"] == "adlist" else LC.short_list(e["project"]) if brief else LC.listed(e["project"], lambda f, t="": P(0.8 * f, t))
                    with open(e["project"], encoding="utf-8") as f:
                        de = e["output"] if brief else json.load(f)["job"]["de_path"]
                    with ThreadPoolExecutor(6) as ex:
                        for k, (x, pic) in enumerate(zip(rows, ex.map(lambda x: CR._still(de, x["a"] + min(2.0, (x["b"] - x["a"]) / 2)), rows))):
                            x["pic"] = pic
                            P(0.8 + 0.2 * (k + 1) / len(rows), "Standbilder werden geholt")
                    return dict(scenes=rows)
                spans = [(float(a), float(b)) for a, b in q.get("spans") or []]
                trim = {int(k): [int(_number(n, -100000, 100000)) for n in v][:3] for k, v in (q.get("trim") or {}).items()}          # von Hand nachgestellte Übergänge
                if q.get("what") == "project":                  # nichts fertig schneiden, sondern alles fürs Schnittprogramm vorbereiten
                    r = LP.build(e["project"], [int(k) for k in q["pick"]] if isinstance(q.get("pick"), list) else None, trim, None, P)
                    open_path(os.path.join(r["folder"], "Liesmich.txt"), reveal=True)
                    return dict(name="", text=r["text"], where=[])
                r = LC.shorten(e["project"], say=P, spans=spans or None, whole=bool(q.get("whole")), trim=trim, pick=[int(k) for k in q["pick"]] if isinstance(q.get("pick"), list) else None) if q.get("what") in ("short", "noads") else LC.mend(e["project"], say=P) if q.get("what") == "mend" else LC.titles(e["project"], spans, P) if q.get("what") == "titles" else LC.build(e["project"], sure=bool(q.get("sure")), say=P, around=2.0 if q.get("scenes") else None, fit=q.get("fit") if q.get("fit") in LC.FITS else "auto", whole=bool(q.get("whole")), trim=trim, pick=[int(k) for k in q["pick"]] if isinstance(q.get("pick"), list) else None)
            except ValueError as x:
                raise D.DvdError(str(x)) from None
            self.made = r["out"]
            if r.get("where") and not r.get("reel"):
                self.longer = (e["id"], r["where"])                # der Schnittbericht nennt damit die Zeiten im neuen Film
            return dict(name=os.path.basename(r["out"]), text=LC.told(r), where=[{k: w[k] for k in ("id", "at", "secs")} for w in r.get("where") or [] if "id" in w])
        self._side_start("Langfassung", run)

    @staticmethod
    def dub_used(q):
        """Wie viel der Synchronfassung steckt im fertigen Film?"""
        e = _past(q)
        if not e["has_project"]:
            raise Problem("Zu diesem Film gibt es keine Projektdatei mehr.")
        with open(e["project"], encoding="utf-8") as f:
            data = json.load(f)
        got = CR.used(data) or {}
        got["absent"] = [x for x in data.get("absent") or [] if isinstance(x, list) and len(x) == 2]
        try:
            got["words"] = GS.wanted(data, e["output"])          # laufen Szenen im Original, für die es noch keine Untertitel gibt?
        except (RuntimeError, OSError, KeyError, ValueError) as x:
            ff.dbg(f"[Untertitel] nicht feststellbar: {x}")
        return got

    @staticmethod
    def long_seam(q):
        """Ein Übergang der Lang- oder Kurzfassung, von Hand nachgestellt: als Bilder, mit play als kleines Video"""
        e = _past(q)
        if not e["has_project"]:
            raise Problem("Zu diesem Film gibt es keine Projektdatei mehr.")
        by = [int(_number(q.get(k), -100000, 100000)) for k in ("s", "e", "p")]
        brief = q.get("what") in ("short", "ads")
        spans = [(_number(q.get("a"), 0, 1e6), _number(q.get("b"), 0, 1e6))] if q.get("what") == "ads" else None
        try:
            return (LC.seam_clip if q.get("play") else LC.seam_look)(e["project"], 1 if spans else int(_number(q.get("scene"), 1, 1e6)), "end" if q.get("edge") == "end" else "start", by, spans, brief)
        except ValueError as x:
            raise Problem(str(x)) from None

    @staticmethod
    def long_clip(q):
        """Eine Szene der anderen Fassung ansehen, bevor sie in die lange Fassung kommt"""
        e = _past(q)
        if not e["has_project"]:
            raise Problem("Zu diesem Film gibt es keine Projektdatei mehr.")
        try:
            return LC.clip(e["project"], _number(q.get("a"), 0, 1e6), _number(q.get("b"), 0, 1e6), film=bool(q.get("film")))
        except ValueError as x:
            raise Problem(str(x)) from None

    def made_open(self):
        """Die zuletzt neben einen fertigen Film gelegte Datei abspielen"""
        p = getattr(self, "made", None)
        if not p or not os.path.isfile(p):
            raise Problem("Diese Datei gibt es nicht mehr.")
        open_path(p)
        return {}

    def recut_start(self, q):
        """Bild nach dem Schnitt der Synchronfassung. check: nur nachsehen, wie viel aus der Referenz käme"""
        from . import recut as RC
        e = _past(q)
        if not e["has_project"]:
            raise Problem("Zu diesem Film gibt es keine Projektdatei mehr.")
        try:
            keep = RC.spans([x for x in str(q.get("keep") or "").replace(";", " ").split() if x])
        except ValueError as x:
            raise Problem(str(x)) from None

        def run(P):
            try:
                r = RC.plan(e["project"], keep, P) if q.get("check") else RC.build(e["project"], None, keep, P)
            except ValueError as x:
                raise D.DvdError(str(x)) from None
            return dict(text=RC.told(r), share=round(r["share"], 3), worth=r["share"] >= RC.LEAST, name=os.path.basename(r.get("out") or ""))
        self._side_start("Neuer Bildschnitt", run)

    def times_start(self, q):
        """Fremde Zuordnung (nur Zeiten) auf die beiden gewählten Dateien anwenden"""
        en, de = inspect(q.get("en_path")), inspect(q.get("de_path"))
        folder = os.path.abspath(os.path.expanduser(str(q.get("out_dir") or os.path.dirname(en["path"]))))
        if not os.path.isdir(folder):
            raise Problem("Den Zielordner gibt es nicht.")
        ks = []
        for x, k in ((en, "en_track"), (de, "de_track")):
            ks.append(int(q.get(k) or 0))
            if not 0 <= ks[-1] < len(x["audio"]):
                raise Problem("Diese Tonspur gibt es nicht.")

        def run(P):
            try:
                return SC.use(str(q.get("data") or ""), en["path"], ks[0], de["path"], ks[1], folder, str(q.get("out_name") or ""), P)
            except SC.ShareError as x:
                raise D.DvdError(str(x)) from None
        self._side_start("Zuordnung übernehmen", run)

    def studio_start(self, q):
        """Paket fürs Tonstudio: Bild, Spuren und ein Projekt für Schnittprogramme"""
        e = _past(q)
        if not e["has_project"]:
            raise Problem("Zu diesem Film gibt es keine Projektdatei mehr.")
        out = os.path.abspath(os.path.expanduser(str(q["folder"]))) if q.get("folder") else None
        if out and not os.path.isdir(out):
            raise Problem("Den Zielordner gibt es nicht.")

        def run(P):
            try:
                r = SD.build(e["project"], e["output"], out, e.get("diag") or [], IS.pins(e["output"]), float(e.get("start") or 0), P)
            except SD.StudioError as x:
                raise D.DvdError(str(x)) from None
            open_path(os.path.join(r["folder"], "Liesmich.txt"), reveal=True)
            return dict(text=r["text"])
        self._side_start("Paket fürs Tonstudio", run)

    def practice_start(self):
        """Übungsfilm zeichnen und vertonen, beim ersten Mal ein paar Sekunden"""
        def run(P):
            en, de = PRA.build(os.path.join(B.data_dir(), "uebung"), P)
            return dict(en=en, de=de)
        self._side_start("Übungsfilm", run)

    def absent_start(self, q):
        """Liste: Wo fehlt im fertigen Film die Synchronfassung, und wird dort gesprochen?"""
        e = _past(q)

        def run(P):
            try:
                r = RL2.missing(RL2.project_of(e["project"] if e["has_project"] else e["output"]), P)
            except RL2.ResultError as x:
                raise D.DvdError(str(x)) from None
            return dict(r, text=RL2.missing_text(r).split("\n")[0], full=RL2.missing_text(r))
        self._side_start("Fehlende Stellen", run)

    def surround_start(self, q):
        """5.1-Spur aus Original und Stereo-Synchronfassung, zu einem fertigen Film."""
        e = _past(q)

        def run(P):
            try:
                return dict(text=SU.told(SU.build(e["output"], e.get("adj_lang") or "de", say=P, voices=_number(q.get("voices") or 0, -6, 10))))
            except ValueError as x:
                raise D.DvdError(str(x)) from None
        self._side_start("Raumklang", run)

    def level_start(self, q):
        """Neue Spur so laut wie das Original, zu einem fertigen Film"""
        e = _past(q)
        if not e["has_project"]:
            raise Problem("Zu diesem Film gibt es keine Projektdatei mehr.")

        def run(P):
            from . import moretools as MT
            try:
                r = MT.level(e["project"], P)
            except ValueError as x:
                raise D.DvdError(str(x)) from None
            self.made = r["out"]
            return dict(text=MT.told_level(r), name=os.path.basename(r["out"]))
        self._side_start("Lautstärke angleichen", run)

    def gapsubs_start(self, q):
        """Untertitel für Stellen im Original, zu einem fertigen Film."""
        e = _past(q)
        if not e["has_project"]:
            raise Problem("Zu diesem Film gibt es keine Projektdatei mehr.")

        def run(P):
            try:
                r = GS.build(e["project"], None, _translator(), P, self.say)
                return dict(text=GS.told(r), look=r["look"])
            except (ValueError, LookupError) as x:
                raise D.DvdError(str(x)) from None
        self._side_start("Untertitel", run)

    def refresh_start(self, q):
        """Eine Tonspur auffrischen, ohne Anpassen. Ergebnis mit Hörprobe: neue Spur gegen bisherige"""
        f = inspect(q.get("path"))
        want = {k for k in RSH.KINDS if q.get(k)}
        level, rel = q.get("noise") if q.get("noise") in ("light", "strong") else "", int(_number(q.get("track") or 0, 0, 99))
        try:
            tones, spans = RSH.tones(q.get("tones")), RSH.spans(q.get("spans"))
        except ValueError as x:
            raise Problem(str(x)) from None

        def trial(P):
            """Hörprobe: Gemessen wird nur einmal, solange sich an den Angaben nichts ändert"""
            key = (f["path"], rel, tuple(sorted(want - {"clip"})), tuple(tones), tuple(spans))
            old = getattr(self, "fresh", None) or {}
            if not old.get("dir") or not os.path.isdir(old["dir"]):
                old["dir"] = tempfile.mkdtemp(prefix="dubsplice_")
                atexit.register(shutil.rmtree, old["dir"], True)
            try:
                r = RSH.sample(f["path"], rel, want, level, float(q.get("t") or 0), old["dir"], tones, spans=spans, say=P, known=old.get("known") if old.get("key") == key and not spans else None)
            except ValueError as x:
                raise D.DvdError(str(x)) from None
            self.fresh = dict(dir=old["dir"], key=key, known=r["known"])
            return dict(told=r["told"], louder=r["louder"])
        if q.get("trial"):
            return self._side_start("Hörprobe", trial)

        def run(P):
            try:
                r = RSH.build(f["path"], rel, want, level, say=P, tones=tones, spans=spans)
                FT.remember("Tonspur auffrischen", f["path"], [r["out"]])
                return dict(text=RSH.text(r), out=r["out"], was=r["was"], dur=f["duration"], name=os.path.basename(f["path"]), told=r["told"])
            except ValueError as x:
                raise D.DvdError(str(x)) from None
        self._side_start("Tonspur auffrischen", run)

    def fresh_wav(self, q):
        d, n = (getattr(self, "fresh", None) or {}).get("dir"), q.get("which")
        p = os.path.join(d, n + ".wav") if d and n in ("vorher", "nachher", "entfernt") else ""
        if not p or not os.path.isfile(p):
            raise Problem("Diese Hörprobe gibt es nicht mehr. Rechne sie noch einmal.")
        with open(p, "rb") as f:
            return f.read()

    def fresh_png(self, q):
        """Die Hörprobe als Bild: Zeit nach rechts, Tonhöhe nach oben. Brummen und Pfeifen stehen darin als waagrechte Linien"""
        d, n = (getattr(self, "fresh", None) or {}).get("dir"), q.get("which")
        p = os.path.join(d, n + ".wav") if d and n in ("vorher", "nachher", "entfernt") else ""
        if not p or not os.path.isfile(p):
            raise Problem("Diese Hörprobe gibt es nicht mehr. Rechne sie noch einmal.")
        return SX.png(p, 0, 0.0, 12.0, 700, 180)

    def film_subs_start(self, q):
        """Untertitel für Stellen im Original, zu irgendeinem fertigen Film mit beiden Tonspuren"""
        p = inspect(q.get("path"))["path"]

        def run(P):
            try:
                r = GS.from_film(p, None, _translator(), P, self.say)
                return dict(text=GS.told(r), look=r["look"])
            except (ValueError, LookupError) as x:
                raise D.DvdError(str(x)) from None
        self._side_start("Untertitel", run)

    def join_start(self, path):
        """Alle Teile einer mehrteiligen Aufnahme (CD1, CD2 …) verbinden. Ergebnis: Pfad der neuen Datei."""
        ps = PA.siblings(os.path.abspath(str(path or "")))
        if not ps:
            raise Problem("Zu dieser Datei wurde kein zweiter Teil gefunden.")

        def run(P):
            try:
                return PA.join(ps, self.say, P)
            except PA.PartError as e:
                raise D.DvdError(str(e)) from None
        self._side_start("Teile verbinden", run)

    def compare_start(self, a, b, own=False):
        a, b = inspect(a)["path"], inspect(b)["path"]
        if os.path.normcase(a) == os.path.normcase(b):
            raise Problem("Das ist zweimal dieselbe Datei.")

        def run(P):
            r = CP.compare(a, b, self.say, P, own=own)
            self.report = r["report"]
            self.versus = dict(a=(a, r["tracks"][0], 0.0), b=(b, r["tracks"][1], r["offset"]), dur=r["dur"])
            if own and r["rows"]:
                MT.learn(r["names"], r["rows"], r["dur"])
            return dict(summary=r["summary"], better=r["better"], names=r["names"], n=len(r["rows"]), dur=r["dur"], own=own, habits=MT.habits() if own else [],
                        rows=[dict(a=x["a"], b=x["b"], why=x["why"], better=x["better"]) for x in r["rows"][:200]])
        self._side_start("Vergleich", run)

    def compare_clip(self, q):
        """Dieselbe Stelle aus Fassung a oder b, beide gleich laut"""
        v, t = getattr(self, "versus", None), float(q.get("t") or 0)
        if not v or q.get("which") not in ("a", "b") or not 0 <= t <= v["dur"]:
            raise Problem("Diese Stelle gibt es nicht.")
        p, rel, off = v[q["which"]]
        try:
            return DO.clip(p, rel, max(0.0, t + off), min(20.0, max(4.0, float(q.get("n") or 8))), even=True)
        except DO.DoctorError as e:
            raise Problem(str(e)) from None

    def pair_start(self, q):
        en, de = inspect(q.get("en_path")), inspect(q.get("de_path"))
        te, td = int(q.get("en_track") or 0), int(q.get("de_track") or 0)
        if not (0 <= te < len(en["audio"]) and 0 <= td < len(de["audio"])):
            raise Problem("Diese Tonspur gibt es nicht.")
        self._side_start("Schnelltest", lambda P: check_pair(en["path"], te, de["path"], td, P), yields=True)

    def picture_pair_start(self, q):
        """Dieselben Bilder beider Fassungen suchen und vergleichen"""
        en, de = inspect(q.get("en_path"), sound=False), inspect(q.get("de_path"), sound=False)

        def run(P):
            r = SHP.compare(ff.probe(en["path"]), ff.probe(de["path"]), progress=P)
            return dict(pairs=r["pairs"][:6], notes=r["notes"])
        self._side_start("Bildvergleich", run)

    def straighten_start(self, q):
        """Aufnahme mit schwankendem Tempo begradigen. Ergebnis: path der neuen Datei oder None, wenn das Tempo gleichmäßig ist."""
        en, de = inspect(q.get("en_path")), inspect(q.get("de_path"))
        te, td = int(q.get("en_track") or 0), int(q.get("de_track") or 0)
        if not (0 <= te < len(en["audio"]) and 0 <= td < len(de["audio"])):
            raise Problem("Diese Tonspur gibt es nicht.")

        def run(P):
            try:
                r = WP.straighten(en["path"], te, de["path"], td, say=P)
            except ValueError as x:
                raise D.DvdError(str(x)) from None
            return dict(text=WP.told(r), path=r["out"], line=r["line"], dur=r["dur"])
        self._side_start("Tempo begradigen", run)

    def even_start(self, q):
        """Aufnahme begradigen und den Film damit neu anpassen. id: fertiger Film, oder job: geschlossener Auftrag aus dem Editor, er wird durch den neuen ersetzt"""
        if q.get("id"):
            e = _past(q)
            if not e["has_project"]:
                raise Problem("Zu diesem Film gibt es keine Projektdatei mehr.")
            with open(e["project"], encoding="utf-8") as f:
                old, jid = ST.job_from(json.load(f)["job"], out_dir=PF.home(e["project"]), out_name=os.path.basename(PF.stem(e["project"])), film_folder=False), None
        else:
            with self.lock:
                j = self.get(q.get("job"))
                if j["status"] != "gemerkt":
                    raise Problem("Schließe den Film zuerst im Editor.")
                old, jid = j["_job"], j["id"]
        for p in (old.en_path, old.de_path):
            if not os.path.isfile(p):
                raise Problem(TN.gone(p))

        def run(P):
            out = WP.ready(old.de_path)
            if out is None:
                r = WP.straighten(old.en_path, old.en_track, old.de_path, old.de_track, say=P)
                out = r["out"]
                if out is None:
                    return dict(text=WP.told(r), started=False)
            job = dataclasses.replace(old, de_path=out, de_track=0, project_file="", carry="", tempo_auto=True)

            def swap(tries=20):                 # erst, wenn die Nebenaufgabe zu Ende ist
                if self.side and self.side["running"] and tries:
                    return threading.Timer(0.5, swap, (tries - 1,)).start()
                try:
                    if jid is not None:
                        self.remove(jid)
                    self.add(None, job=job)
                except Problem as x:
                    self.say(f"Begradigen: {x}")
            if not self.closing:
                threading.Timer(0.5, swap).start()
            return dict(text="Begradigt. Der Film wird jetzt neu angepasst.", started=True)
        self._side_start("Tempo begradigen", self._told(run))

    def doctor_start(self, path, picture=False, source=None, own=False):
        p, src = inspect(path)["path"], inspect(source)["path"] if source else None

        def run(P):
            g = getattr(self, "graded", None)
            known = g["full"] if g and not picture and not src and os.path.normcase(g["path"]) == os.path.normcase(p) and g["stamp"] == _stamp(p) else None
            r = self.checked = dict(known or DO.check(p, progress=P, log=self.say, picture=picture, source=src), own=own)
            r["changes"] = IS.changes(p, r["items"], r["total"])
            r = dict(DO.without(r, _wrong(p, r["items"])), changes=r["changes"])
            plan = RF.project_of(p)              # gibt es den Schnittplan noch? Dann führt jeder Befund in den Editor
            return dict({k: r[k] for k in ("path", "changes", "name", "dub_name", "orig_name", "dur", "total", "grade", "parts", "notes", "scenes", "tracks", "dub", "own")}, sides=DO.two_sides({x["name"]: x["points"] for x in r["parts"]}), project=plan[0] if plan else None, start=float(plan[1]) if plan else 0.0, whistle=any(x["title"].startswith("Dauernder Pfeifton") for x in r["items"]), can_repair=bool(r["orig"] is not None and RP.fixable(r["items"])), can_fill=bool(r["orig"] is not None and RF.project_of(p)),
                        items=[dict(level=DG.NAMES[x["level"]], title=x["title"], cause=x["cause"], advice=x["advice"], places=x["places"], **{k: x[k] for k in ("id", "state", "note")}) for x in IS.annotate(p, r["items"])])
        self._side_start("Dub Doctor", run)

    def set_titles(self, q):
        """what: imdb (Liste laden und aktuell halten) oder auto (Titel zu Kürzeln von selbst nachschlagen)"""
        what, on, p = q.get("what"), bool(q.get("on")), _data_file("browser_einstellungen.json")
        if what not in ("imdb", "auto", "poster"):
            raise Problem("Diese Einstellung gibt es nicht.")
        _change(**{f"titles_{what}": on})
        if what == "imdb" and on and not IM.ready():
            self.imdb_start()
            return dict(started=True, **IM.state())
        return dict(started=False, **IM.state())

    def imdb_start(self):
        def run(P):
            try:
                return dict(text=f"{IM.update(P)} Filme übernommen.", bad=[])
            except (ValueError, RuntimeError) as e:
                raise D.DvdError(str(e)) from None
        self._side_start("Filmtitel", run)

    def imdb_due(self, now=None):
        """Einmal im Monat auffrischen, wenn eingeschaltet und gerade nichts zu tun ist"""
        d, s = _read_json(_data_file("browser_einstellungen.json")), IM.state()
        if not d.get("titles_imdb") or self.busy() or self.side and self.side["running"] or any(j["status"] == "wartet" for j in self.jobs):
            return False
        if s["ready"] and (now or time.time()) - s["time"] < IM.OLD or (now or time.time()) - float(d.get("titles_try") or 0) < 86400:
            return False
        _change(titles_try=now or time.time())       # höchstens ein Versuch am Tag
        self.imdb_start()
        return True

    def _used(self):
        """Dateien, die ein Auftrag noch braucht"""
        with self.lock:
            return [p for j in self.jobs if j["status"] in ("wartet", "läuft", "gemerkt") for p in (j["_job"].en_path, j["_job"].de_path, j["_job"].video_path) if p]

    def name_auto(self, q):
        """Zu einem Kürzel im Dateinamen den Filmtitel nennen. Nachgeschlagen wird nur, wenn der Nutzer das eingeschaltet hat."""
        en, de = str(q.get("en_path") or ""), str(q.get("de_path") or "")
        code = next((os.path.basename(p) for p in (de, en) if p and N.code_name(p)), None)
        if not code:
            return dict(code=None)
        if not _read_json(_data_file("browser_einstellungen.json")).get("titles_auto"):
            return dict(code=code)
        try:
            c = TT.which(en, de, inspect(en)["duration"], _keys().get("tmdb", ""))
        except (OSError, ValueError) as e:
            ff.dbg(f"[Name] {e}")
            c = None
        if c is None:
            return dict(code=code, tried=True)
        self.titles = dict(hits=[c], parsed=TT.guess(en, de))
        return dict(self.name_pick(dict(q, i=0)), code=code, label=c.label(), source=c.source)

    def rename_plan(self, q):
        """Vorschläge für die Originaldateien zum gewählten Titel"""
        c, _ = self._title(q)
        out = []
        for key in ("de", "en"):
            p = str(q.get(key + "_path") or "")
            if TN.can(p):
                out.append(dict(key=key, path=p, old=os.path.basename(p), new=TN.proposal(p, c.title, c.year, q.get(key + "_lang") or "", q.get("tech") != "false", int(q.get(key + "_track") or 0), q.get("dots") != "false", _read_json(_data_file("browser_einstellungen.json")).get("tidy_template") or "", c.extra.get("orig") or "")))
        return dict(files=[x for x in out if x["old"] != x["new"]])

    def filetool_start(self, q):
        """Ein kleines Werkzeug aus filetools.py. fill: nur den Vorschlag für ein Textfeld holen"""
        tool, path = str(q.get("tool") or ""), str(q.get("path") or "")
        out = {os.path.normcase(p) for p in self._busy_files() if p}
        if tool == "join" and os.path.normcase(path) in out:
            raise Problem("Auf eine dieser Dateien wartet noch ein Auftrag.")

        def run(P):
            try:
                if q.get("fill"):
                    P(0.1, "Kapitel werden gesucht")
                    return dict(value=FT.chapters_read(inspect(path, sound=False)["path"], str(q["fill"])))
                r = FT.run(tool, path, {k: v for k, v in q.items() if k not in ("tool", "path")}, P)
                if r.get("open"):
                    open_path(r["out"])
                return r
            except (ValueError, KeyError) as x:
                raise D.DvdError(str(x) if isinstance(x, ValueError) else "Bitte alle Felder ausfüllen.") from None
        self._side_start(FT.TOOLS[tool]["name"] if tool in FT.TOOLS else "Werkzeug", run)

    def tracks_start(self, q):
        """Spuren vieler Dateien ordnen. what: plan (nur ansehen) oder do (die angekreuzten aus dem letzten Plan schreiben)"""
        what = q.get("what")
        if what == "do":
            known, want = getattr(self, "trackplan", None) or {}, set(q.get("paths") or [])
            rows, waits = [known[p] for p in want if p in known], {os.path.normcase(p) for p in self._busy_files() if p}
            if not rows:
                raise Problem("Kreuze mindestens eine Datei an.")
            if any(os.path.normcase(x["path"]) in waits for x in rows):
                raise Problem("Auf eine dieser Dateien wartet noch ein Auftrag.")
        else:
            try:
                o = TSO.options(q)
            except TSO.SortError as e:
                raise Problem(str(e)) from None

        def run(P):
            try:
                if what == "do":
                    return TSO.run(sorted(rows, key=lambda x: x["path"]), bool(q.get("replace")), P)
                self.trackplan = {x["path"]: x for x in TSO.scan(q.get("folder"), o, P)}
                return dict(files=list(self.trackplan.values())[:2000])
            except TSO.SortError as e:
                raise D.DvdError(str(e)) from None
        self._side_start("Spuren ordnen", run)

    def tidy_start(self, q):
        """Einen Ordner durchsehen und Namen vorschlagen. Gefragt wird im Netz nur, wenn der Nutzer das hier ankreuzt."""
        folder = os.path.abspath(os.path.expanduser(str(q.get("folder") or "").strip()))
        if not str(q.get("folder") or "").strip() or not os.path.isdir(folder):
            raise Problem("Wähle zuerst einen Ordner.")
        if not q.get("online") and not IM.ready():
            raise Problem("Ohne Internet braucht DubSplice die Filmliste von IMDb. Sie lässt sich unter „Einstellungen“ laden.")
        try:
            form, parts = TN.check_template(q.get("template")), TN.check_parts(q.get("parts"))
        except TN.NameError_ as e:
            raise Problem(str(e)) from None
        if q.get("listen") and not SP.whisper_available():
            raise Problem("Zum Hineinhören braucht DubSplice die Spracherkennung. Sie lässt sich unter „Einstellungen“ laden.")
        _change(tidy_template=form)

        def run(P):
            try:
                self.tidy = {x["path"]: x for x in TN.scan(folder, _keys().get("tmdb", ""), P, bool(q.get("tech", True)), bool(q.get("dots", True)), bool(q.get("online")), template=form, listen=bool(q.get("listen")), parts=parts, seasons=bool(q.get("seasons")))}
            except TN.NameError_ as e:
                raise D.DvdError(str(e)) from None
            return dict(files=list(self.tidy.values()))
        self._side_start("Namen vorschlagen", run)

    def tidy_do(self, q):
        """Die angekreuzten umbenennen, oder einen ganzen Durchgang zurücknehmen"""
        if q.get("undo"):
            return TN.undo_all(str(q["undo"]), self._used())
        known = getattr(self, "tidy", None) or {}
        rows = [(str(x.get("path")), str(x.get("new") or ""), known[x["path"]]["film"], known[x["path"]].get("to")) for x in q.get("files") or [] if x.get("path") in known]
        if not rows:
            raise Problem("Kreuze mindestens eine Datei an.")
        return TN.rename_all(rows, self._used())

    def rename(self, q):
        film = None
        if not q.get("undo"):
            c, _ = self._title(q)
            film = dict(id=c.ids.get("IMDB"), title=c.title, year=c.year) if c.ids.get("IMDB") else None
        try:
            p = TN.undo(q.get("path"), self._used()) if q.get("undo") else TN.rename(str(q.get("path") or ""), str(q.get("new") or ""), self._used(), film)
        except (TN.NameError_, TypeError) as e:
            raise Problem(str(e)) from None
        if not q.get("undo"):
            TT.remember(c, p)           # wer umbenennt, hat sich entschieden
        return inspect(p)

    def name_find(self, q):
        """Titel suchen. Die Treffer bleiben hier, der Browser bekommt nur ihre Nummern."""
        p = TT.guess(q.get("en_path"), q.get("de_path"))
        text, year = str(q.get("q") or p["title"] or "").strip(), str(q.get("year") if q.get("q") else p["year"] or "")
        kind = q.get("kind") if q.get("kind") in ("movie", "tv") else None if q.get("q") else "tv" if p["code"] else "movie"
        if not text:
            raise Problem("Gib einen Titel ein.")
        y = int(year) if year.isdigit() else None
        code = bool(N.code_name(text))
        here = TT.offline(q.get("en_path"), q.get("de_path"), query="" if code else text, year=y) if kind != "tv" else []
        hits, notes = ([], []) if code else TT.search(text, y, kind, _keys().get("tmdb", ""))
        if code and not here:
            notes = ["„" + text + "“ ist ein Kürzel. Gib den Titel ein" + ("." if IM.ready() else ", oder lade unter „Einstellungen“ die Filmtitel von IMDb, dann findet DubSplice ihn oft auch so.")]
        hits = here + hits
        self.titles = dict(hits=hits, parsed=p)
        return dict(q=text, year=year, kind=kind or "", notes=notes, hits=[dict(label=c.label(), source=c.source, kind=c.kind) for c in hits[:24]])

    def name_read(self, q):
        """Titel aus Vor- und Abspann lesen, erst im Film mit dem guten Bild, dann in der anderen Fassung"""
        from . import credits as CR, ocr
        if not ocr.engine():
            raise Problem("Auf diesem Rechner gibt es keine Texterkennung. Installiere tesseract mit der passenden Sprache, dann klappt es.")
        paths, key = [p for p in (str(q.get("en_path") or ""), str(q.get("de_path") or "")) if p], _keys().get("tmdb", "")

        def go(P):
            seen = []
            for k, p in enumerate(paths):
                r = CR.identify(inspect(p)["path"], key, lambda f, t="": P((k + f) / len(paths), t)) if inspect(p)["video"] else None
                if r:
                    seen = seen or r["people"]
                if seen and not key:            # nachschlagen geht ohnehin nicht
                    break
                if r and r["hits"]:
                    self.titles = dict(hits=[c for c, _ in r["hits"]], parsed=TT.guess(*paths))
                    return dict(hits=[dict(label=c.label(), source=c.source, kind=c.kind, why=", ".join(x.title() for x in n[:4])) for c, n in r["hits"]], people=seen)
            return dict(hits=[], people=seen, key=bool(key))
        self._side_start("Titel lesen", go)

    def _title(self, q):
        t = getattr(self, "titles", None)
        try:
            return t["hits"][int(q.get("i"))], t["parsed"]
        except (TypeError, ValueError, IndexError):
            raise Problem("Bitte suche den Titel noch einmal.") from None

    def name_episodes(self, q):
        c, p = self._title(q)
        try:
            eps, best = TT.episodes(c, p, _keys().get("tmdb", ""))
        except Exception as e:      # noqa: BLE001 – Netz oder unerwartete Antwort
            ff.dbg(f"[Name] Folgen: {e}")
            raise Problem("Die Folgenliste lässt sich gerade nicht laden.") from None
        return dict(best=best, episodes=[f"{e.code()} {e.title or e.title_orig}" for e in eps])

    def name_keep(self, q):
        """„Übernehmen“: Ab jetzt gelten beide Dateien überall als dieser Film. Nur nachsehen merkt nichts."""
        c, _ = self._title(q)
        TT.remember(c, inspect(q.get("en_path"))["path"], inspect(q.get("de_path"))["path"])
        return dict(ok=True)

    def name_pick(self, q):
        """Beide Schreibweisen für den gewählten Titel. Merkt sich nichts, das macht name_keep."""
        c, p = self._title(q)
        try:
            ep = c.episodes[int(q["ep"])] if str(q.get("ep", "")) != "" else None
        except (TypeError, ValueError, IndexError):
            raise Problem("Diese Folge gibt es nicht.") from None
        en, de = ff.probe(inspect(q.get("en_path"))["path"]), ff.probe(inspect(q.get("de_path"))["path"])
        stream = de["audio"][min(int(q.get("de_track") or 0), len(de["audio"]) - 1)]
        fmt, ch = TT.track_format(q.get("fmt"), stream)
        marks = TT.tags(en["path"] if en["video"] else "", p, fmt, {"stereo": 2, "5.1": 6, "7.1": 8, "mono": 1}.get(q.get("channels"), ch), q.get("adj_lang") or "de",
                        [TR.lang_from_tag(a["lang"]) for a in en["audio"]] if q.get("keep_orig") == "true" else ())
        names = {s: TT.name(c.title, c.year, ep, s, marks) for s in TT.STYLES}
        return dict(names=[names[s][0] for s in TT.STYLES], title=names["plain"][1], ids=TT.ids(c, _keys().get("tmdb", "")))

    def file_start(self, path, repair):
        """Eine fertige MKV auf Verzahnung, Zeitstempel und Coverbilder prüfen, auf Wunsch mit reparierter Kopie daneben"""
        from . import filecheck
        p = inspect(path)["path"]

        def run(P):
            r = filecheck.check_file(p, self.say, P, ask_repair=lambda text: bool(repair))
            return dict(ok=r["ok"], problems=list(r["problems"]), repaired=os.path.basename(r["repaired"]) if r["repaired"] else "")
        self._side_start("Datei prüfen", run)

    def update_start(self):
        """Neue Version laden und daneben auspacken. Ausgetauscht wird erst beim Neustart."""
        from . import update as UP
        try:
            u = UP.check()
        except Exception as e:      # noqa: BLE001
            ff.dbg(f"[Update] {e}")
            raise Problem("Die Projektseite ist gerade nicht erreichbar.") from None
        if not u["new"] or not u["packaged"]:
            raise Problem("Hier gibt es nichts einzuspielen.")
        self._side_start("Neue Version", lambda P: dict(ready=bool(UP.stage(u["build"], P))))

    def cuda_start(self):
        """NVIDIA-Bibliotheken laden, auf ausdrücklichen Wunsch"""
        if not GG.offer():
            raise Problem("Die NVIDIA-Unterstützung ist schon da, oder es gibt hier keine passende Grafikkarte.")
        self._side_start("NVIDIA-Unterstützung", lambda P: dict(folder=GG.install(P)))

    def gpu_test_start(self):
        """Grafikkarte und Prozessor dasselbe rechnen lassen. Das Ergebnis steht danach auch im Protokoll"""
        from . import gputest as GT
        if not GT.possible():
            raise Problem("Hier gibt es keine Grafikkarte, die sich so prüfen lässt.")

        def run(P):
            r = GT.run(str(_read_json(_data_file("browser_einstellungen.json")).get("whisper_model") or "small"), P)
            self.say("Grafikkarte getestet: " + r["text"])
            return dict(ok=r["ok"], text=r["text"])
        self._side_start("Grafikkarte testen", run)

    def ffmpeg_start(self):
        """ffmpeg laden, auf ausdrücklichen Wunsch"""
        if not GF.offer():
            raise Problem("ffmpeg ist schon da." if ff.FFMPEG and ff.FFPROBE else "Für dieses System gibt es keine fertige Fassung. Installiere ffmpeg mit der Paketverwaltung.")

        def run(P):
            try:
                GF.install(P)
            except RuntimeError as x:
                raise D.DvdError(str(x)) from None
            return dict(ok=True)
        self._side_start("ffmpeg laden", run)

    def sample_start(self):
        """Beispielfilm für den Einstieg erzeugen"""
        from . import selftest

        def run(P):
            en, de = selftest.sample(_data_file("Beispiel"), P)
            return dict(en=en, de=de)
        self._side_start("Beispielfilm", run)

    def selftest_start(self):
        from . import selftest

        def run(P):
            ok, lines = selftest.run(self.say, progress=P)
            return dict(ok=ok, lines=lines)
        self._side_start("Selbsttest", run)

    @staticmethod
    def _traces(job):
        """Protokoll, Bericht und Projekt eines Auftrags, soweit es sie gibt"""
        stem = os.path.join(job.out_dir, safe_name(job.out_name) or default_name(job.en_path, job.adj_lang, job.de_path))
        return [PF.find(stem, "_Debug.log"), PF.find(stem, "_Bericht.html"), PF.beside(stem)]

    def _remember_log(self, j):
        """Protokoll des letzten Auftrags aufheben, damit ein Fehlerbericht auch nach einem Neustart noch etwas aussagt"""
        try:
            with self.lock:
                log = "\n".join(t for _, t in self.log)[-400000:]
            job = j["_job"]
            _write_json(_data_file("letzter_auftrag.json"), dict(log=log, name=job.out_name, paths=[p for p in (job.en_path, job.de_path, job.video_path) if p], files=self._traces(job)))
        except (OSError, ValueError, TypeError) as e:
            ff.dbg(f"[Protokoll] nicht aufgehoben: {e}")

    PROBLEMS = {"early": "Ton kommt zu früh", "late": "Ton kommt zu spät", "wrong": "Falscher Satz oder falsche Szene", "gone": "Hier fehlt etwas", "bad": "Klingt schlecht", "tool": "Der Editor macht nicht, was er soll", "wish": "Vorschlag oder Wunsch"}

    def problem(self, q):
        """„Problem melden“ im Editor: Stelle, Art und Notiz mit dem Projekt samt eigenen Änderungen in einer ZIP. Verschickt wird nichts"""
        with self.review_lock:
            d = self._cur_review()
            job, segs, res = d.get("job"), d["segs"], d["res"]
            if job is None:
                raise Problem("Für diesen Film gibt es noch kein Projekt.")
            t, kind, note = self._time(d, q.get("t") or 0), self.PROBLEMS.get(q.get("kind")), str(q.get("note") or "").strip()[:3000]
            if not kind:
                raise Problem("Wähle, was nicht stimmt.")
            at = lambda x: ff.fmt_time(x, ms=False)
            word = lambda s: {"de": d["an"], "en": d["rn"], "sil": "Stille"}[s["src"]] + (f", Versatz {s['d']:+.3f} s" if s["src"] == "de" else "")
            near = [f"  {ff.fmt_time(s['a'])} bis {ff.fmt_time(s['b'])}: {word(s)}" for s in segs if s["b"] > t - 30 and s["a"] < t + 30]
            marks = [f"  {at(float(x))}" for x in q.get("marks") or [] if isinstance(x, (int, float))][:200]
            notes = [f"  {at(n['t'])}: {n['text']}" for n in _notes(q.get("notes"))]
            told = "\n".join([f"Film: {job.out_name or os.path.basename(job.en_path)}", f"Stelle: {at(t)}", f"Was: {kind}", "", note or "(keine Beschreibung)", "", "Schnitte in der Nähe:", *near,
                              *(["", "Lesezeichen:", *marks] if marks else []), *(["", "Notizen:", *notes] if notes else []), "", "Eigene Änderungen:", *([f"  {x['text']}" for x in self._mine(d)] or ["  keine"])]) + "\n"
            names = [] if q.get("names") else BR.film_names([job.en_path, job.de_path, job.video_path], [job.out_name])
            tmp = tempfile.mkdtemp(prefix="dubsplice_")
            p = os.path.join(tmp, "p.json")
            save_project(p, job, dict(res, notes=_notes(q.get("notes"))), shifted(segs, -job.shift_ms), [])
        try:                                                # ab hier ohne Sperre: Der Ausschnitt braucht ein paar Sekunden
            try:
                clips = SMP.cut(p, t, tmp) if q.get("clip") else []
            except (ValueError, RuntimeError, OSError) as e:
                raise Problem(f"Der Ausschnitt ließ sich nicht schneiden. {str(e).splitlines()[0][:200]}") from None
            with self.lock:
                log = "\n".join(x for _, x in self.log)[-300000:]
            return _bytes(BR.problem_zip(os.path.join(tmp, "x.zip"), told, p, log, names, clips))
        finally:
            ff.remove_tree(tmp)

    def bugreport(self, job=None):
        """ZIP mit Protokoll, Technik und den Berichten eines Auftrags (sonst des letzten), ohne Benutzername, Ordner, Filmnamen und Schlüssel"""
        from . import learn
        with self.lock:
            j = next((j for j in reversed(self.jobs) if j["status"] in ("fertig", "Fehler", "abgebrochen") and job in (None, str(j["id"]))), None)
            names = BR.film_names([p for x in self.jobs for p in (x["_job"].en_path, x["_job"].de_path, x["_job"].video_path)], [x["_job"].out_name for x in self.jobs])
            log = "\n".join(t for _, t in self.log)
            now = [f"Läuft noch{self._where(x)}." for x in self.jobs if x["status"] == "läuft"]
            if self.pending:
                now.append("Die Kontrolle ist offen." if self.pending.get("kind") == "review" else f"Offene Frage: {self.pending.get('text')}")
            log = "\n".join([log, *now])
        files = []
        if j:
            files = self._traces(j["_job"])
        elif last := _read_json(_data_file("letzter_auftrag.json")):         # nach einem Neustart: Der Auftrag davor ist meist der, um den es geht
            files = [str(p) for p in last.get("files") or []]
            names |= BR.film_names([str(p) for p in last.get("paths") or []], [str(last.get("name") or "")])
            log = "\n".join(["(vor dem letzten Neustart)", last.get("log") or "", "(seitdem)", log])
        st = {k: v for k, v in _read_json(_data_file("browser_einstellungen.json")).items() if k not in ("keys", "last_dir", "release", "report_who")}
        with tempfile.TemporaryDirectory() as tmp:
            p = BR.make_zip(os.path.join(tmp, "bericht.zip"), log, st, files + learn.recent(5) + B.crash_logs(), names)
            with open(p, "rb") as f:
                return f.read()

    def history_find(self, q):
        """Verschobene Filme aus dem Verlauf in einem Ordner wiederfinden."""
        d = os.path.abspath(os.path.expanduser(str(q.get("folder") or "")))
        if not q.get("folder") or not os.path.isdir(d):
            raise Problem("Wähle den Ordner, in dem die Filme jetzt liegen.")
        self._side_start("Filme wiederfinden", lambda P: dict(found=[dict(name=n, folder=f) for n, f in SH.relocate(d, P)], sources=[dict(name=n, path=p) for n, p in SH.refind(d, P)], left=[dict(name=os.path.basename(r["path"]), drive=r["drive"]) for r in SH.missing()][:20]))

    def refill(self, q):
        """Im zuletzt geprüften Film an diesen Stellen den Originalton nehmen und ihn neu schreiben."""
        r = self._checked()
        ps = [(float(a), float(b)) for a, b in q.get("places") or [] if 0 <= float(a) < float(b) <= r["dur"] + 1]
        try:
            job = RF.job(r["path"], ps)
        except ValueError as e:
            raise Problem(str(e)) from None
        return dict(id=self.add(None, job=job), name=job.out_name)

    def history_fix(self, q):
        """Vorgemerkte Korrekturen eines fertigen Films zusammen einbauen, ohne neue Analyse: places = hier Originalton, shifts = [(Zeit, ms später)]"""
        e = _past(q)
        ps = [(_number(a, 0, e["dur"] + 1), _number(b, 0, e["dur"] + 1)) for a, b in (q.get("places") or [])[:200]]
        sh = [(_number(t, 0, e["dur"] + 1), _number(ms, -2000, 2000) / 1000) for t, ms in (q.get("shifts") or [])[:200]]
        try:
            job = RF.job(e["output"], [(a, b) for a, b in ps if b > a], None, [x for x in sh if x[1]])
        except ValueError as x:
            raise Problem(str(x)) from None
        return dict(id=self.add(None, job=job), name=job.out_name)

    def history_lines(self, q):
        """Was wird in den zehn Sekunden um t gesagt, in der neuen Spur und im Original?"""
        e = _past(q)
        t, info, out = ST.file_time(e, float(q.get("t") or 0)), ff.probe(e["output"]), {}
        for key, rel, lang in zip(("dub", "orig"), DO.tracks(info), (e.get("adj_lang") or "de", e.get("ref_lang") or "en")):
            if rel is None:
                continue
            p = subprocess.run([ff.FFMPEG, "-v", "error", "-nostdin", "-ss", f"{max(0.0, t - 3):.2f}", "-t", "10", "-i", e["output"], "-map", f"0:a:{rel}", "-ac", "1", "-ar", str(AN.TK.SR), "-f", "f32le", "pipe:1"], capture_output=True, check=False, **ff._POPEN_KW)
            try:
                out[key] = AN.spoken(AN.np.frombuffer(p.stdout, AN.np.float32), 0.0, 10.0, lang)
            except RuntimeError as x:
                raise Problem(str(x)) from None
        return out

    def lab_start(self, q):
        """Klangvarianten einer Stelle eines fertigen Films rechnen"""
        e, t = _past(q), float(q.get("t") or 0)

        def run(P):
            folder = tempfile.mkdtemp(prefix="dubsplice_klang_")
            old, self.lab = getattr(self, "lab", None), None
            if old:
                ff.remove_tree(old["folder"])
            try:
                got = SL.make(e["output"], t, folder, P)
            except (SL.LabError, RuntimeError) as x:
                ff.remove_tree(folder)
                raise D.DvdError(str(x)) from None
            self.lab = dict(id=e["id"], folder=folder, files={x["key"]: x["path"] for x in got})
            return dict(items=[dict(key=x["key"], name=x["name"]) for x in got])
        self._side_start("Klangproben", run)

    def lab_wav(self, q):
        p = (getattr(self, "lab", None) or dict(files={}))["files"].get(q.get("key"))
        if not p or not os.path.isfile(p):
            raise Problem("Diese Hörprobe gibt es nicht mehr. Rechne sie noch einmal.")
        with open(p, "rb") as f:
            return f.read()

    def lab_take(self, q):
        """Den Film mit der gewählten Variante neu schreiben, als eigene Datei daneben"""
        e = _past(q)
        try:
            job = RF.job(e["output"], [], SL.changes(q.get("key")))
        except ValueError as x:
            raise Problem(str(x)) from None
        return dict(id=self.add(None, job=job), name=job.out_name)

    def plan_take(self, q):
        """Film mit einem früheren Schnittplan neu schreiben"""
        e = _past(q)
        try:
            job = PN.job(e["output"], e["project"], str(q.get("plan") or ""))
        except (PN.PlanError, OSError) as x:
            raise Problem(str(x)) from None
        return dict(id=self.add(None, job=job), name=job.out_name)

    def tip(self, q):
        """Vorschlag eines KI-Programms annehmen (on) oder ablehnen"""
        out = {}
        if q.get("on"):
            job = _shelf(lambda: TP.job(q.get("id")))
            out = dict(id=self.add(None, job=job), name=job.out_name)
        TP.drop(q.get("id"))
        return out

    def repair(self):
        """Den zuletzt geprüften Film als Auftrag zum Reparieren einreihen."""
        r = self._checked()
        try:
            job = RP.job(r["path"], r["items"], r["dub"], r["orig"], review=True)
        except (RuntimeError, ValueError) as e:
            raise Problem(str(e)) from None
        return dict(id=self.add(None, job=job), name=job.out_name)

    def collection_start(self, q):
        """Werkzeuge für ganze Ordner: Bestand prüfen, Klang prüfen, Doppelte, Zuordnung, Satz suchen."""
        what, a = q.get("what"), os.path.abspath(os.path.expanduser(str(q.get("folder") or "")))
        if not q.get("folder") or not os.path.isdir(a):
            raise Problem("Wähle zuerst einen Ordner.")
        if what == "catalog":
            try:
                return dict(lines=AR.catalog(a, str(q.get("text") or "")))
            except ValueError:
                raise Problem("Dieser Ordner wurde noch nicht geprüft. Wähle zuerst „Bestand prüfen“.") from None
        b = os.path.abspath(os.path.expanduser(str(q.get("folder2") or "")))
        text = str(q.get("text") or "").strip()
        langs = [x for x in text.replace(" ", "").split(",") if x]
        if what == "archive" and any(x not in TR.BY_CODE for x in langs):
            raise Problem("Sprachen bitte als Kürzel mit Komma, zum Beispiel de,en.")
        if what == "matrix" and (not q.get("folder2") or not os.path.isdir(b)):
            raise Problem("Wähle auch den Ordner mit den Tonquellen.")
        if what == "find" and len(text) < 3:
            raise Problem("Gib den Satz ein, den du suchst.")

        def run(P):
            def say(t):                              # „[3/12] Name“
                m = re.match(r"\[(\d+)/(\d+)\] (.*)", t)
                if m:
                    P((int(m[1]) - 1) / max(1, int(m[2])), f"{m[1]} von {m[2]}: {m[3]}")
            pair = lambda r, s: check_pair(r, 0, s, 0)
            if what == "archive":
                return AR.inspect(a, say, langs)
            if what == "doctor":
                return DO.many(a, lambda n, k, name: say(f"[{n}/{k}] {name}"))
            if what == "same":
                return AR.duplicates(a, pair, say)
            if what == "matrix":
                return AR.matrix(AR.media(a), AR.media(b), pair, say)
            hits, fs = [], LI.films(a)
            for n, f in enumerate(fs, 1):
                say(f"[{n}/{len(fs)}] {os.path.basename(f)}")
                hits += TS.search([f], text)
            return [dict(text=f"{ff.fmt_time(t, ms=False)}  {os.path.relpath(p, a)}, Tonspur {k + 1} ({s * 100:.0f} %): {line}", path=p, track=k, t=t) for s, p, k, t, line in sorted(hits, reverse=True)[:50]] or ["Nichts gefunden."]
        if what not in ("archive", "doctor", "same", "matrix", "find"):
            raise Problem("Dieses Werkzeug gibt es nicht.")
        self._side_start("Sammlung", lambda P: dict(lines=run(P)))
        return dict(started=True)

    def _busy_files(self):
        """Dateien wartender und laufender Aufträge"""
        with self.lock:
            return [p for j in self.jobs if j["status"] in ("wartet", "läuft", "gemerkt") for p in (j["_job"].en_path, j["_job"].de_path, j["_job"].de2_path, *(x[0] for x in j["_job"].de_more or ()))]

    def clean_start(self, q):
        """what: scan (was wird noch gebraucht?), plan (Ordner je Titel vorschlagen) sort (einsortieren) group (Projekt, Bericht und Hörproben je Film in den Unterordner)
        oder offload (gebrauchte Quellen nach to auf eine andere Platte)"""
        what, folder = q.get("what"), str(q.get("folder") or "")

        def run(P):
            try:
                if what == "scan":
                    self.found, self.found_in = CU.scan(folder, self._busy_files(), P), folder
                    return dict(rows=self.found[:1000], space=CU.space(folder, self.found))
                if what == "plan":
                    self.sorting = (folder, CU.sort_plan(folder, self._busy_files(), P))
                    return dict(rows=self.sorting[1][:1000])
                if what == "group":
                    return CU.group(folder)
                if what == "offload":
                    return OFF.run(getattr(self, "found_in", ""), q.get("to"), [str(p) for p in q.get("paths") or []], getattr(self, "found", []), lambda: [*self._busy_files(), *self._used()], P)
                if what == "sort":
                    want = set(q.get("paths") or [])
                    n, bad = CU.sort_do(self.sorting[0], [x for x in self.sorting[1] if x["path"] in want], self._busy_files(), P)
                    return dict(n=n, bad=bad[:50])
            except ValueError as x:
                raise D.DvdError(str(x)) from None
            raise D.DvdError("Das gibt es nicht.")
        self._side_start("Aufräumen", run)

    def clean_drop(self, q):
        """Angekreuztes in den Papierkorb, nur was die letzte Suche als frei gemeldet hat"""
        n, size, bad = CU.drop([str(p) for p in q.get("paths") or []], getattr(self, "found", []), self._busy_files())
        return dict(n=n, bytes=size, bad=bad[:50])

    def stock_start(self, q):
        """Filmbestand: einlesen, Paare vorschlagen."""
        what, folder, lang = q.get("what"), str(q.get("folder") or "").strip(), str(q.get("lang") or "de")
        if what == "read":
            todo = [os.path.abspath(os.path.expanduser(folder))] if folder else [p["path"] for p in SO.places() if p["here"]]
            if not todo or any(not os.path.isdir(p) for p in todo):
                raise Problem("Wähle zuerst einen Ordner oder eine Festplatte.")

            def run(P):
                r = SO.read(todo, P)
                return dict(text=SO.told(r), bad=[f"{n}: {w}" for n, w in r["bad"]][:200])
            return self._side_start("Filmbestand", run)
        if what == "imdb":
            if not folder or not os.path.isdir(os.path.expanduser(folder)):
                raise Problem("Wähle den Ordner, in dem die beiden IMDb-Dateien liegen.")

            def titles(P):
                try:
                    return dict(text=f"{IM.load(os.path.expanduser(folder), P)} Filme übernommen. Der Bestand nennt jetzt Originaltitel und deutschen Titel.", bad=[])
                except ValueError as e:
                    raise D.DvdError(str(e)) from None
            return self._side_start("Filmbestand", titles)
        if what == "versions":
            return self._side_start("Filmbestand", lambda P: dict(versions=SO.versions(P)))
        if what == "advice":
            kind = str(q.get("kind") or "")
            if kind not in ("missing", "series", "sagas", "second", "again", "recut", "patterns", "check") or lang not in TR.BY_CODE:
                raise Problem("Diese Auswertung gibt es nicht.")
            return self._side_start("Auswertung", lambda P: dict(kind=kind, lines=AD.lines(kind, lang, P)[:500]))
        if what not in ("pairs", "news") or lang not in TR.BY_CODE:
            raise Problem("Das gibt es nicht.")
        if what == "news":
            return self._side_start("Filmbestand", lambda P: dict(news=True, pairs=[dict(p, disc=os.path.isdir(p["ref"]) or os.path.isdir(p["adj"])) for p in SO.news(lang, P)]))
        self._side_start("Filmbestand", lambda P: dict(pairs=[dict(p, disc=os.path.isdir(p["ref"]) or os.path.isdir(p["adj"])) for p in SO.pairs(lang, P, bool(q.get("eye")))]))

    def subs_start(self, film, paths):
        """Untertitel-Dateien an einem Film ausrichten und prüfen."""
        f = inspect(film)
        ps = [os.path.abspath(os.path.expanduser(str(x))) for x in dict.fromkeys(paths if isinstance(paths, list) else [])]
        if not ps or len(ps) > 20 or any(not os.path.isfile(x) or not x.lower().endswith(".srt") for x in ps):
            raise Problem("Wähle einen Film und mindestens eine Untertitel-Datei (SRT).")

        def run(P):
            return [dict(name=r["name"], text=r["text"], out=os.path.basename(r["out"]), score=r["score"],
                         items=[dict(level=DG.NAMES[x["level"]], title=x["title"], cause=x["cause"], where=DG.where(x["places"], 6)) for x in r["items"]]) for r in SK.fit_files(f["path"], ps, 0, P)]
        self._side_start("Untertitel", run)

    def read_subs_start(self, q):
        """Bild-Untertitel eines Films in Text umwandeln. Ergebnis: path der neuen SRT-Datei"""
        f, rel = inspect(q.get("film")), int(q.get("track") or 0)

        def run(P):
            try:
                r = OC.convert(f["path"], rel, say=P)
            except ValueError as x:
                raise D.DvdError(str(x)) from None
            self.ocr = r
            return dict(text=OC.told(r), path=r["out"])
        self._side_start("Untertitel lesen", run)

    def ocr_list(self, q, page=20):
        """Umgewandelte Untertitel zum Nachbessern, die unsichersten zuerst"""
        r = getattr(self, "ocr", None)
        if not r:
            raise Problem("Wandle zuerst Bild-Untertitel um.")
        order = sorted(range(len(r["cues"])), key=lambda i: (r["shots"][i][1], i))
        a = max(0, int(q.get("at") or 0))
        return dict(total=len(order), at=a, rows=[dict(i=i, a=r["cues"][i][0], text=r["cues"][i][2], sure=round(float(r["shots"][i][1]), 2)) for i in order[a:a + page]])

    def ocr_pic(self, i):
        from PIL import Image
        r, i = getattr(self, "ocr", None), int(i)
        if not r or not 0 <= i < len(r["shots"]) or r["shots"][i][0] is None:
            raise Problem("Dieses Bild gibt es nicht mehr.")
        b = io.BytesIO()
        Image.fromarray(r["shots"][i][0]).save(b, "PNG")
        return b.getvalue()

    def ocr_fix(self, q):
        """Einen Untertitel berichtigen und die Datei neu schreiben. Leerer Text entfernt ihn."""
        r, i = getattr(self, "ocr", None), int(q.get("i") or 0)
        if not r or not 0 <= i < len(r["cues"]):
            raise Problem("Diesen Untertitel gibt es nicht mehr.")
        a, b, _ = r["cues"][i]
        r["cues"][i] = (a, b, str(q.get("text") or "").strip()[:500])
        O.write_srt([c for c in r["cues"] if c[2]], r["out"])

    def aspect_start(self, q):
        """Seitenverhältnis eines fertigen Films berichtigen"""
        e, shape = _past(q), str(q.get("shape") or "")
        if shape not in AP.SHAPES:
            raise Problem("Dieses Bildformat kennt DubSplice nicht.")

        def run(P):
            try:
                return dict(text=f"Geschrieben: {os.path.basename(AP.fix(e['output'], shape, progress=lambda f: P(f, 'Das Bildformat wird berichtigt')))}.")
            except ValueError as x:
                raise D.DvdError(str(x)) from None
        self._side_start("Bildformat", run)

    def steady_start(self, q):
        """Leiernden Ton eines fertigen Films glätten"""
        e = _past(q)

        def run(P):
            try:
                return dict(text=FL.told(FL.steady(e["output"], e.get("adj_lang") or "de", say=P)))
            except ValueError as x:
                raise D.DvdError(str(x)) from None
        self._side_start("Leiern glätten", run)

    def packets(self):
        """Der zuletzt geprüfte Film von innen: Datenrate, Bilddauer, Verpackung"""
        r = self._checked()
        x = PK.read(r["path"])
        return dict(lines=PK.told(x), rates=(x["video"] or {}).get("rates") or [], dur=x["dur"])

    def signs_start(self, q):
        """Übersetzte Schilder der Synchronfassung ablesen, zu einem fertigen Film"""
        e = _past(q)
        if not e["has_project"]:
            raise Problem("Zu diesem Film gibt es keine Projektdatei mehr.")

        def run(P):
            try:
                return dict(text=SG.told(SG.build(e["project"], say=P)))
            except ValueError as x:
                raise D.DvdError(str(x)) from None
        self._side_start("Schilder ablesen", run)

    def demo_start(self, q):
        """Kurzer Clip: dieselbe Stelle erst in der Quelle der Synchronfassung, dann im fertigen Film"""
        e = _past(q)
        t = float(q.get("t") or e["dur"] / 3)
        if not e["has_project"]:
            raise Problem("Zu diesem Film gibt es keine Projektdatei mehr.")

        def run(P):
            with tempfile.TemporaryDirectory(prefix="dubsplice_") as td:
                ps = []
                for k, x in enumerate((_other_clip(e, t, _ear({})), DO.clip(e["output"], DO.tracks(ff.probe(e["output"]))[0], t - float(e.get("start") or 0)))):
                    ps.append(os.path.join(td, f"{k}.mp4"))
                    with open(ps[-1], "wb") as f:
                        f.write(x)
                    P(0.3 + 0.3 * k, "Ausschnitte werden geholt")
                out = os.path.splitext(e["output"])[0] + " - Vorher-Nachher.mp4"
                one = "scale=960:540:force_original_aspect_ratio=decrease,pad=960:540:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=25,format=yuv420p"
                ff.run([ff.FFMPEG, "-v", "error", "-nostdin", "-y", "-i", ps[0], "-i", ps[1], "-filter_complex", ";".join(f"[{k}:v]{one}[v{k}];[{k}:a]aresample=48000,aformat=channel_layouts=stereo[a{k}]" for k in (0, 1)) + ";[v0][a0][v1][a1]concat=n=2:v=1:a=1[v][a]",
                        "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", out])
                return dict(text=f"Gespeichert: {os.path.basename(out)}. Zuerst die Quelle, danach der fertige Film.")
        self._side_start("Vorher und nachher", run)

    def with_ref(self, q):
        """Fertigen Film mit einer anderen Referenz neu aufbauen, eigene Änderungen wandern mit"""
        e = _past(q)
        if not e["has_project"]:
            raise Problem("Zu diesem Film gibt es keine Projektdatei mehr.")
        ref = inspect(q.get("ref"))["path"]
        try:
            job = RF.with_ref(e["project"], ref)
        except (ValueError, RuntimeError) as x:
            raise Problem(str(x)) from None
        return dict(id=self.add(None, job=job), name=job.out_name)

    def stand(self, q):
        """Antworten, Zurückgestelltes und Lesezeichen einer Kontrolle merken, sie gelten auch nach dem Neuladen und in einem zweiten Fenster"""
        with self.review_lock, self.lock:
            d = self._cur_review()
            if not self.pending or self.pending["kind"] != "review" or self.pending["id"] != q.get("id"):
                raise Problem("Die Kontrolle ist schon abgeschlossen.")
            if not all(isinstance(q.get(k), list) and len(q[k]) <= 5000 for k in ("said", "later", "marks")):
                raise Problem("Ungültige Anfrage.")
            d["_stand"] = dict({k: q[k] for k in ("said", "later", "marks")}, notes=_notes(q.get("notes")))
            d["_no"] = d.get("_no", 0) + 1
            self._keep_work(d)
            self.pending["view"] = dict(self.pending["view"], no=d["_no"], stand=d["_stand"])
            return dict(no=d["_no"])

    def aside(self, said=None, notes=None):
        """Film im Editor schließen: Der Stand kommt ins Projekt, ein wartender Auftrag beginnt. „Weiter bearbeiten“ öffnet ihn wieder."""
        with self.review_lock, self.lock:
            d = self._cur_review()
            d["res"]["answers"], d["res"]["notes"] = _answers(said), _notes(notes)
            self.pending["_answer"] = "aside"
            self.pending["_event"].set()

    def handoff_start(self, q):
        """Paket zum Weitergeben, aus dem Verlauf (id) oder vom Dub Doctor."""
        if q.get("id"):
            e = _past(q)
            a = (e["output"], ST.filed(e, e.get("diag") or []) if e.get("gone") else e.get("diag") or [], e["report"] if e["has_report"] else "", e["project"] if e["has_project"] else "", 0.0 if e.get("gone") else float(e.get("start") or 0))
        else:
            r = self._checked()
            a = (r["path"], [{k: x[k] for k in ("level", "title", "cause", "advice", "places")} for x in r["items"]])
        self._side_start("Weitergabe", lambda P: dict(name=os.path.basename(HO.pack(*a, progress=P, sources=bool(q.get("sources"))))))

    def proof_start(self, q):
        """Belege für einen fertigen Film messen"""
        e = _past(q)
        if not e["has_project"]:
            raise Problem("Zu diesem Film gibt es keine Projektdatei.")

        def run(P):
            try:
                return dict(text=EV.told(EV.of_project(e["project"], P)))
            except (FileNotFoundError, ValueError) as x:
                raise D.DvdError(str(x)) from None
        self._side_start("Belege", run)

    def bundle_start(self, q):
        """Sammelbericht für Leute, die beim Testen helfen"""
        e = _past(q)
        if not e["has_project"]:
            raise Problem("Zu diesem Film gibt es keine Projektdatei.")
        out = FT.fresh(os.path.join(os.path.dirname(e["output"]), "DubSplice-Sammelbericht.zip"))
        self._side_start("Sammelbericht", lambda P: dict(name=os.path.basename(SC.bundle(e["project"], out, e["output"], e.get("diag") or [], IS.memo(e["output"])))))

    def _checked(self):
        r = getattr(self, "checked", None)
        if not r:
            raise Problem("Prüfe zuerst einen Film.")
        return r

    def doctor_clip(self, q):
        r = self._checked()
        t = float(q.get("t") or 0)
        if not 0 <= t <= r["dur"] + 1:
            raise Problem("Diese Stelle gibt es nicht.")
        try:
            rel = int(q.get("which") or r["dub"])
            if rel not in [k for k, _ in r["tracks"]]:
                raise Problem("Diese Tonspur gibt es nicht.")
            return DO.clip(r["path"], rel, t, **_ear(q))
        except DO.DoctorError as e:
            raise Problem(str(e)) from None

    def doctor_report(self, english=False):
        p = DO.write_report(self._checked())
        open_path(_in_english(p) if english else p)

    def rate_start(self, paths):
        """Alle Tonspuren der gewählten Dateien bewerten."""
        files = [inspect(p) for p in dict.fromkeys(paths if isinstance(paths, list) else [])]
        items = [(f["path"], k) for f in files for k in range(len(f["audio"]))]
        if not items:
            raise Problem("Wähle zuerst eine Datei mit Ton.")
        if len(items) > 16:
            raise Problem(f"Das sind {len(items)} Tonspuren, auf einmal gehen 16.")
        count = {f["path"]: len(f["audio"]) for f in files}

        def run(P):
            return [dict(path=r["path"], name=os.path.basename(r["path"]), rel=r["rel"], tracks=count[r["path"]], points=r["points"], grade=r["grade"],
                         minus=[m[1:] for m in r["minus"]], notes=r["notes"], heard=TR.lang_name(r["heard"][0]) if r["heard"] else "",
                         lang=TR.lang_name(r["lang"]) if r["lang"] else "", wrong=bool(r["lang"] and QL.other_language(r["heard"], r["lang"])))
                    for r in QL.rate(items, P, log=self.say)]
        self._side_start("Bewertung", run)

    def compare_open(self, english=False):
        if not getattr(self, "report", None):
            raise Problem("Es gibt noch keinen Vergleich.")
        open_path(_in_english(self.report) if english else self.report)

    def restore_sample(self, q):
        """Hörprobe vor und nach dem Auffrischen."""
        f = inspect(q.get("path"))
        rel, level = int(q.get("track") or 0), q.get("level")
        if level not in RS.LEVELS or q.get("which") not in ("vorher", "nachher") or not 0 <= rel < len(f["audio"]):
            raise Problem("Ungültige Einstellung.")
        t = float(q.get("t") or 0) or f["duration"] * 0.3
        key = (f["path"], rel, level, round(t))
        with self.sample_lock:
            if self.sample is None or self.sample[0] != key:
                with tempfile.TemporaryDirectory(prefix="dubsplice_") as td:
                    try:
                        ps = RS.sample(f["path"], rel, ff.probe(f["path"])["audio"][rel], level, t, td)
                    except RuntimeError as e:
                        raise Problem(str(e)) from None
                    self.sample = (key, {})
                    for p in ps:
                        with open(p, "rb") as h:
                            self.sample[1][os.path.splitext(os.path.basename(p))[0]] = h.read()
            return self.sample[1][q["which"]]

    # ---- Arbeits-Thread
    def _wait(self, **p):
        ev = threading.Event()
        with self.lock:
            if ff.CANCEL.is_set():
                raise ff.Cancelled()
            self.pending = dict(p, id=secrets.token_hex(4), _event=ev, _answer=None)
            cur = self.pending
        name = next((j["name"] for j in self.jobs if j["id"] == p.get("job")), "Ein Film")
        call = threading.Timer(60, lambda: None if ev.is_set() else ST.tell_waiting(name, self.say))       # wer davorsitzt, braucht keine Nachricht
        call.daemon = True
        call.start()
        ev.wait()
        call.cancel()
        with self.lock:
            self.pending = None
        if ff.CANCEL.is_set():
            raise ff.Cancelled()
        return cur["_answer"]

    def _work(self):
        while True:
            with self.lock:
                j = next((j for j in self.jobs if j["status"] == "wartet"), None)
                if j is None or not self.in_hours():
                    self.worker = None      # unter der Sperre: ein neuer Auftrag startet sicher einen neuen Thread
                    if j is not None:
                        self.start()        # außerhalb der Rechenzeit: Wecker stellen
                    return
                ff.CANCEL.clear()
                j["status"], j["_started"], j["_used"] = "läuft", time.time(), 0
            self._keep()
            self._run(j)
            if not self.closing:
                self._keep()

    def _next_language(self, j, r):
        """Mehrere Sprachen in einem Durchgang: Der fertige Film ist die Referenz für die nächste."""
        todo = list(j.get("_langs") or [])
        if not todo or j["_job"].clip:
            return
        path, rel, lang = todo.pop(0)
        info = ff.probe(r["output"])
        k = next((a["rel"] for a in info["audio"][1:] if TR.lang_from_tag(a["lang"]) == j["_job"].ref_lang), None)
        if k is None:
            self.say("Die nächste Sprache entfällt: Im fertigen Film fehlt die Originalspur.")
            return
        base = re.sub(r" \+ [^+]+$", "", os.path.splitext(os.path.basename(r["output"]))[0]) if j.get("_chained") else os.path.splitext(os.path.basename(r["output"]))[0]
        tail = (j.get("_tail") or []) + [TR.lang_name(lang)]
        job = dataclasses.replace(j["_job"], en_path=r["output"], en_track=k, de_path=path, de_track=rel, adj_lang=lang, out_dir=os.path.dirname(r["output"]), out_name=safe_name(f"{base} + {' und '.join(tail)}"), project_file="", carry="", tracks=(), de2_path="", de_more=(),
                                  extra_tracks=(), film_folder=False, video_path="", mkv_title="", track_title="", keep_orig=True, adj_subs_mode="none", adj_subs_more=(), subs_mode="none", release=None, default_audio=0, tv_recording=guess_tv(path)[0] is True)
        with self.lock:
            n = dict(self._entry(job, "wartet"), _langs=todo, _chained=True, _tail=tail, _dur=info["duration"])
            self.jobs.insert(self.jobs.index(j) + 1, n)
        self.say(f"Als Nächstes kommt {TR.lang_name(lang)} dazu.")

    @staticmethod
    def _where(j):
        """An welchem Schritt ein Auftrag gerade steht, für das Protokoll"""
        p = j.get("progress") or {}
        return f", bei „{p['step']}“ ({p.get('overall', 0) * 100:.0f} %)" if p.get("step") else ", noch vor dem ersten Schritt"

    def _run(self, j):
        self.say(f"\n=== {j['name']} ===\n{time.strftime('%d.%m.%Y %H:%M:%S')}")
        begun = time.monotonic()

        def progress(d):
            with self.lock:
                j["progress"] = d
        upd, stop = {}, threading.Event()
        threading.Thread(target=self._guard, args=(j, stop), daemon=True).start()
        try:
            j["_job"].deepl_key = _translator()             # der jetzt gewählte Dienst, auch für nachbearbeitete Filme: Im Projekt steht kein Schlüssel
            self._opened(j)
            j["_job"]._season = ST.season_ratio(j["_job"])
            r = run_job(j["_job"], self.say, progress, ask=lambda q: self._wait(kind="ask", job=j["id"], text=q),
                        review=lambda data: self._review(j, data))
            res = r["res"]
            for p in (j.get("_open"), j.pop("_open2", "")):        # geschrieben: Ab jetzt gilt das Projekt neben dem Film
                if p and os.path.isfile(p):
                    os.remove(p)
            col, why = r.get("ampel") or ("gelb", "")
            upd = dict(status="fertig", result=dict(
                output=os.path.basename(r["output"]), folder=os.path.dirname(r["output"]), light=col, why=why,
                warnings=list(r["warnings"]), dur=res["E_dur"], segs=_seg_view(r["segments"]), coarse=_coarse(res)),
                _output=r["output"], _report=r["report"])
            ST.add_history(j["_job"], r, min(time.time() - j["_started"], j.get("_used", 0) + 5))          # eine Stunde offene Kontrolle ist keine Rechenzeit
            if not j["_job"].cutter:
                self._next_language(j, r)
            if not j["_job"].clip and not j["_job"].cutter:
                try:
                    SO.add(r["output"])             # der Filmbestand kennt fertige Filme sofort
                except Exception as e:      # noqa: BLE001 – Zugabe
                    ff.dbg(f"[Bestand] {e}")
            if r.get("grade"):              # „Doctor fragen“ zeigt dieselbe Prüfung, ohne noch einmal zu rechnen
                self.graded = dict(path=r["output"], stamp=_stamp(r["output"]), full=r["grade"]["full"])
            if not j["_job"].clip and not j["_job"].cutter:
                ST.tell_servers(r["output"], col, why, time.time() - j["_started"], self.say)
        except Aside as a:
            self.say("Geschlossen. Der Stand ist gespeichert.")
            j["_job"] = dataclasses.replace(j["_job"], project_file=a.path)
            upd = dict(status="gemerkt", aside=True)
        except ff.Cancelled:
            self.say(f"Abgebrochen nach {_took(time.monotonic() - begun)}{self._where(j)}.")
            upd = dict(status="abgebrochen", late=bool(j.pop("_late", False)))
        except Exception as e:      # noqa: BLE001 – jeder Fehler gehört zum Auftrag, die Warteschlange läuft weiter
            self.say(f"FEHLER: {e}\n{traceback.format_exc()}")
            why = DG.explain(str(e))
            if LI.transient(str(e)) and not j.get("_again"):          # Netzlaufwerk kurz weg: einmal von selbst wiederholen
                j["_again"] = True
                self.say("Das klingt nach einer kurzen Störung. Der Auftrag wird in 30 Sekunden noch einmal versucht.")
                ff.CANCEL.wait(30)
                upd = dict(status="wartet")
            else:
                upd = dict(status="Fehler", why=why, error=ff.anon(str(e)).strip()[:1500])
                ST.tell_error(j["name"], why if isinstance(why, str) else "", self.say)
        finally:
            stop.set()
            with self.lock:
                self.review = self.pending = None
                j.update(upd, progress=None)
            self._remember_log(j)

    def _opened(self, j):
        """Ist dieser Film schon analysiert und nur noch nicht geschrieben, geht es dort weiter. Was die Analyse an den Einstellungen geändert hat, gilt mit"""
        job = j["_job"]
        job._open = j["_open"] = ""
        if not job.review or job.project_file or job.clip or job.cutter:
            return
        try:
            j["_open"] = p = ST.open_path(job)
            if not os.path.isfile(p):
                return
            old = _read_json(p).get("job") or {}
            new = dataclasses.asdict(ST.job_from(old)) if old else {}
            for k in ("keep_pitch", "no_cuts", "video_match", "allow_reorder", "adj_lang", "ref_lang", "tempo_auto"):
                if k in new:
                    setattr(job, k, new[k])
            job._open = p
            self.say("Diesen Film hat DubSplice schon analysiert, es geht direkt im Editor weiter. Neu analysieren: Auftrag abbrechen und eine Einstellung ändern.")
        except (OSError, ValueError, TypeError, AttributeError) as e:
            ff.dbg(f"[Offen] {e}")
            job._open = ""

    @staticmethod
    def _keep_open(j, data):
        """Die fertige Analyse sofort ablegen: Nach Abbruch, Absturz oder Neustart geht der Film gleich wieder im Editor auf"""
        p, job = j.get("_open"), j["_job"]
        if not p or getattr(job, "_open", "") or data.get("res") is None:
            return
        try:
            os.makedirs(os.path.dirname(p), exist_ok=True)
            save_project(p + ".neu", job, data["res"], shifted(data["segs"], -job.shift_ms), [])
            os.replace(p + ".neu", p)
            q = ST.open_path(job)                       # hat die Analyse eine Einstellung berichtigt, findet sie auch der so gespeicherte Auftrag wieder
            if q != p:
                shutil.copyfile(p, q)
                j["_open2"] = q
            ST.open_trim()
        except Exception as e:      # noqa: BLE001 – eine Zugabe, der Film entsteht auch so
            ff.dbg(f"[Offen] nicht gespeichert: {e}")

    # ---- Kontrolle vor dem Schreiben
    def _review(self, j, data):
        self._keep_open(j, data)
        with tempfile.TemporaryDirectory(prefix="dubsplice_") as td:
            data["_dir"] = td
            with self.review_lock:
                self.review = data
                self._resume(data)
            try:
                ok = self._wait(kind="review", job=j["id"], view=self._review_view(data))
            finally:
                with self.review_lock:
                    self.review = None
        if ok == "aside":
            job, a = j["_job"], Aside()
            a.path = PF.place(os.path.join(job.out_dir, j["name"]), PF.END)
            save_project(a.path, job, data["res"], shifted(data["segs"], -job.shift_ms), [])
            PF.written(a.path)
            self._leave(a.path, data)
            raise a
        if not ok:
            raise ff.Cancelled()
        ST.drop_work(data.get("_key"))
        return [{k: v for k, v in s.items() if k != "orig_a"} for s in data["segs"]]

    # ---- Die Handarbeit liegt nach jeder Änderung auf der Platte: Geht der Browser, das Programm oder der Rechner aus, ist sie beim nächsten Mal wieder da
    @staticmethod
    def _work_key(d):
        """Gilt nur für dieselben Dateien und denselben Vorschlag. Namen stehen nicht darin"""
        job, base = d.get("job"), d.get("_plain") or d["segs"]
        if job is None:
            return None
        files = [(os.path.basename(p), os.path.getsize(p)) for p in (job.en_path, job.de_path) if p and os.path.isfile(p)]
        return hashlib.sha256(repr((files, job.en_track, job.de_track, [(round(s["a"], 2), s["src"], round(s.get("d") or 0.0, 2)) for s in base], [c["id"] for c in d.get("checks") or []])).encode()).hexdigest()[:32]

    @staticmethod
    def _keep_work(d):
        if d.get("_key"):
            ST.keep_work(d["_key"], dict({k: v for k, v in Queue._stage(d).items() if k != "_plain"} if "_plain" in d else {}, stand=d.get("_stand")))

    ZERO = ("_fades0", "_clips0", "_gone0", "_subs0")          # Ausgangswerte, auf die Queue._edits_again die eigenen Änderungen legt

    @staticmethod
    def _leave(path, d):
        """Beim Schließen kommt alles ins Projekt, was sonst nur der offene Editor weiß: jede Änderung einzeln, Lesezeichen, Antworten"""
        if getattr(d.get("job"), "shift_ms", 0):
            return
        x = dict(stand=d.get("_stand"))
        if "_plain" in d and (d.get("_edits") or d["res"].get("own_curve")):
            x.update({k: v for k, v in Queue._stage(d).items() if k != "choices"}, zero={k: d.get(k) for k in Queue.ZERO if k in d})
        try:
            with open(path, encoding="utf-8") as f:
                pj = json.load(f)
            pj["left"] = json.loads(json.dumps(x, default=lambda o: float(o) if hasattr(o, "__float__") else str(o)))
            _write_json(path, pj)
        except (OSError, ValueError, TypeError) as e:           # der Film selbst ist gespeichert, nur nicht mehr Schritt für Schritt zurückzunehmen
            ff.dbg(f"[Schließen] Einzelne Schritte nicht gespeichert: {e}")

    def _back(self, d):
        """Geschlossener Film wird wieder geöffnet: Änderungen, Lesezeichen und Rückgängig wie vorher. True, wenn es etwas gab"""
        p = getattr(d.get("job"), "project_file", "")
        x = _read_json(p).get("left") if p and os.path.isfile(p) else None
        if not isinstance(x, dict):
            return False
        d["_stand"] = x.get("stand")
        if not x.get("_plain"):
            return False
        d["_plain"] = x["_plain"]
        d.update({k: x["zero"][k] for k in self.ZERO if k in (x.get("zero") or {})})
        d["_key"] = self._work_key(d)
        later = ST.work(d["_key"]) or {}
        if later.get("time", 0) > os.path.getmtime(p) and later.get("_edits"):          # danach ging es weiter, und das Programm endete ohne Schließen
            x, d["_stand"] = later, later.get("stand") or d["_stand"]
        edits, curve = [tuple(e) for e in x.get("_edits") or []], x.get("curve") or []
        d["_undo"] = [dict(choices=[c["choice"] for c in d.get("checks") or []], _plain=d["_plain"], _edits=edits[:n], _anchors=[e[1:4] for e in edits[:n] if e[0] == "anchor"], curve=[]) for n in range(max(0, len(edits) - 100), len(edits))]
        d["_edits"], d["_anchors"], d["res"]["own_curve"] = edits, [tuple(e) for e in x.get("_anchors") or []], curve
        self._redo(d)
        return True

    def _resume(self, d):
        try:
            was = dict(d, res=dict(d["res"]))
            try:
                if self._back(d):
                    return
            except Exception as e:      # noqa: BLE001 – dann gilt der gespeicherte Film ohne die einzelnen Schritte
                ff.dbg(f"[Schließen] Einzelne Schritte nicht lesbar: {e}")
                res = d["res"]
                d.clear()
                d.update(was, res=res)
                res.clear()
                res.update(was["res"])
            d["_key"] = self._work_key(d)
            x = ST.work(d["_key"]) if d["_key"] else None
            if not x:
                return
            d["_stand"] = x.get("stand") or d.get("_stand")
            checks = d.get("checks") or []
            edits, anchors, curve = [tuple(e) for e in x.get("_edits") or []], [tuple(e) for e in x.get("_anchors") or []], x.get("curve") or []
            choices = x.get("choices") or [c["choice"] for c in checks]
            changed = [c["choice"] for c in checks] != choices and d.get("rebuild") is not None and len(choices) == len(checks)
            if not (edits or anchors or curve or changed):
                return
            self._remember(d)
            if changed:
                before = d["rebuild"]()
                for c, k in zip(checks, choices):
                    c["choice"] = k if k in [o["key"] for o in c["opts"]] else c["choice"]
                d["_plain"] = ED.only_there(d["_plain"], before, d["rebuild"]())
            d["_edits"], d["_anchors"], d["res"]["own_curve"], d["resumed"] = edits, anchors, curve, len(edits) + bool(curve) + bool(changed)
            self._redo(d)
        except Exception as e:      # noqa: BLE001 – dann beginnt die Kontrolle eben von vorn
            ff.dbg(f"[Kontrolle] Stand nicht übernommen: {e}")
            if d.get("_undo"):
                s = d["_undo"].pop()
                for c, k in zip(d.get("checks") or [], s["choices"]):
                    c["choice"] = k
                d["_plain"], d["_edits"], d["_anchors"], d["res"]["own_curve"] = s["_plain"], [], [], []
                self._redo(d)

    @staticmethod
    def _harmless(d, segs, heard, spots):
        """Prüfpunkte „Doppelt verwendet“, nach denen niemand fragen muss: Es läuft nur Musik oder Geräusch doppelt, oder die Stelle steht als doppelter Satz schon da"""
        out = set()
        for c in d.get("checks") or []:
            if c.get("kind") != "dup" or not heard or c["choice"] != c["default"]:
                continue
            if any(x.get("fix") and c["a"] - 1 <= x["t"] <= c["b"] + 1 for x in spots) or CT.said_twice(segs, heard[1], c["a"], c["b"]) < 1.0:
                out.add(c["id"])
        return out

    @staticmethod
    def _review_view(d):
        segs, spots = d["segs"], []
        for x in d["res"].get("dialog") or []:
            spots.append(dict(t=round((x["a"] + x["b"]) / 2, 1), why=CT.text(x, d["an"]) + ".", w=40 + 10 * min(3, abs(x["lag"])) + 20 * bool(x["sure"] or x.get("meant")), minor=not (x["sure"] or x.get("meant")),
                              sure="Ziemlich sicher: Geräusche oder Bedeutung bestätigen es." if x["sure"] or x.get("meant") else "Unsicher: Es spricht nur der Sprechrhythmus dafür."))
        for a, b in d["res"].get("silent") or []:
            spots.append(dict(t=round((a + b) / 2, 1), why="Im Original wird hier gesprochen, in der neuen Spur nicht.", w=20 + 5 * min(12, b - a), minor=b - a < 4,
                              sure=f"Ziemlich sicher: Das Original spricht dort {b - a:.0f} s lang." if b - a >= 4 else "Unsicher: Es geht nur um einen kurzen Satz oder Ausruf."))
        for t in d["res"].get("chopped") or []:
            spots.append(dict(t=round(t, 1), why="Am Schnitt wird gerade gesprochen, ein Wort kann abgeschnitten sein.", w=25, minor=True, sure="Unsicher: Oft ist nichts zu hören."))
        ends = {x["b"] for x in d["res"].get("steps") or []}
        for x in d["res"].get("steps") or []:
            if x["t"] not in ends:                              # Wo es nur zurückspringt, ist die Frage mit dem Anfang beantwortet
                spots.append(dict(t=x["t"], why=f"Die neue Spur wird hier plötzlich {abs(x['db']):.0f} dB {'lauter' if x['db'] > 0 else 'leiser'}, das Original nicht.", w=15 + abs(x["db"]), minor=abs(x["db"]) < 12,
                                  sure="Ob es ein Fehler der Aufnahme ist oder so gemischt, entscheidet das Ohr.", **(dict(fix=dict(a=x["t"], b=x["b"], db=-round(x["db"]))) if x["b"] else {})))
        heard = getattr(d.get("control"), "voices", None)
        for first, again, said, end in CT.twice(segs, heard[1]) if heard else []:
            still = not (heard[0][int(again * CT.HZ):int(end * CT.HZ)] > 0.5).any()
            spots.append(dict(fix=dict(a=round(again, 3), b=round(end, 3), still=still), t=round(again + min(1.0, said / 2), 1), why="Hier läuft derselbe Satz ein zweites Mal.", w=45 + 5 * min(6, said), sure=f"Schon zu hören bei {ff.fmt_time(first, ms=False)}. Nimm hier das Original oder such eine andere Stelle."))
        for x in d["res"].get("why") or []:
            if x["open"]:
                spots.append(dict(t=x["a"], why=x["why"] + ".", w=35, sure=""))
        for s in segs:
            if s.get("guess") and s["src"] == "de":
                spots.append(dict(t=round((s["a"] + s["b"]) / 2, 1), why=f"Hier läuft {d['an']} nur nach Länge und Sprechrhythmus.", w=30, minor=s["guess"] >= 0.7,
                                  sure="Geräusche und Bild sagen hier nichts. Sieh auf die Lippen."))
        cuts = []
        for i in range(1, len(segs)):
            L, R = segs[i - 1], segs[i]
            lo, hi, org = Queue._span(d, i)
            least, most, _ = Queue._span(d, i, wide=True)
            cuts.append(dict(i=i, t=round(R["a"], 3), org=round(org, 3), lo=round(lo, 3), hi=round(hi, 3), least=round(least, 3), most=round(most, 3), left=L["src"], right=R["src"], step=round(abs(R["d"] - L["d"]) * 1000) if L["src"] == R["src"] == "de" else None,
                             moved=abs(org - R["a"]) > 0.0015, glue=ED.fits(L, R), jump=Queue._loud(d["res"], segs, i),
                             why=next((w["why"] for w in d["res"].get("why") or [] if abs(w["a"] - R["a"]) < 0.05), "")
                             if R["src"] == "en" else ""))
            # Springt die Lautstärke zwischen zwei langen Stücken derselben Tonspur, ist sie so abgemischt. Geändert haben Tester nur, wo ein kurzes Stück am falschen Platz lag
            why = []                    # In Projekten von Testern blieb der Wechsel in Sprache 43 von 43 Mal, wie er war. Gefragt wird, wenn auch die Prüfung der Wörter dort etwas findet
            m = R.get("moved_in") or L.get("moved_out")
            if m and m.get("de_speech"):
                why.append("Der Wechsel liegt mitten in Sprache")
            jump = R.get("level_jump")
            if jump is not None and cuts[-1]["jump"] is not None:                # nach einer Änderung an der Lautstärke zählt, was jetzt zu hören ist
                jump = cuts[-1]["jump"] if abs(cuts[-1]["jump"]) >= CK.LEVEL_JUMP_DB else None
            if jump is not None:
                why.append(f"Die Lautstärke springt um {abs(jump):.0f} dB")
            if R.get("video_bad") or L.get("video_bad"):
                why.append("Das Bild passt nicht zur Referenz")
            if why:
                spots.append(dict(t=R["a"], cut=True, pic=len(why) == 1 and bool(R.get("video_bad") or L.get("video_bad")), why=". ".join(why) + ".", w=30 + 10 * len(why), minor=why == ["Der Wechsel liegt mitten in Sprache"] and all(abs(t - R["a"]) > 0.5 for t in d["res"].get("chopped") or [])
                                  or len(why) == 1 and R.get("level_jump") is not None and L["src"] == R["src"] == "de" and not (L.get("alt") or R.get("alt")) and min(L["b"] - L["a"], R["b"] - R["a"]) >= 5,
                                  sure="Gemessen, ob es stört, entscheidet das Ohr."))
        col, why = d.get("ampel") or ("gelb", "")
        hold = d.get("control")
        for x in spots:
            h = ST.habit(f"stelle:{x['why'].rstrip('.')[:80]}")
            if h:
                x["habit"] = {"ok": f"Solche Stellen hast du bisher {h[1]} von {h[2]} Mal so gelassen.", "en": f"Bei solchen Stellen hast du bisher {h[1]} von {h[2]} Mal {d['rn']} genommen."}.get(h[0], "")
                x["w"] = x.get("w", 0) * (0.5 if h[0] == "ok" else 1.5)
        quiet = Queue._harmless(d, segs, heard, spots)
        # Belege: Was Geräusche oder Bild auf beiden Seiten bestätigen, muss niemand anhören. Dafür kommen lange Stellen dazu, die nichts bestätigt
        ev = d["res"].get("proof")
        if ev and segs:
            for x in spots:
                if x.get("cut") and EV.around(ev["good"], segs, x["t"]):
                    x["minor"] = True
            for c in d.get("checks") or []:
                if c["kind"] in ("uncertain", "far", "dup") and c["choice"] == c["default"] == "base" and any(a < c["b"] and b > c["a"] for a, b, _ in ev["good"]) and not any(a < c["b"] and b > c["a"] for a, b in ev["open"]):
                    quiet.add(c["id"])
            for a, b in ev["open"]:
                spots.append(dict(t=a, b=b, why="Hier bestätigt lange nichts, dass der Ton richtig liegt.", w=20 + min(30, b - a) / 2, minor=b - a < 45, sure=f"{b - a:.0f} s Dialog ohne gemeinsame Geräusche und ohne eindeutige Bewegung im Bild. Falsch muss das nicht sein."))
        spots = CT.fewer(spots, d.get("checks") or [])
        for x in spots:
            if x.get("n"):
                x["sure"] = f"{x['n']} Stellen dicht hintereinander, bis {ff.fmt_time(x['b'], ms=False)}. " + (x.get("sure") or "")
        d["_no"] = d.get("_no", 0) + 1            # daran erkennt ein zweites Gerät, dass sich etwas geändert hat
        return dict(fps=Queue._fps(d), no=d["_no"], due=bool(d.get("_due")), resumed=d.get("resumed", 0), stand=d.get("_stand"), mine=Queue._mine(d), chapters=d.get("chapters") or [], songs=[[round(a, 1), round(b, 1)] for a, b in d["res"].get("songs") or []], said=d["res"].get("answers") or [], notes=d["res"].get("notes") or [], curve=d["res"].get("own_curve") or [], picture=[f"{x['title']}. {x['cause']}" for x in d["res"].get("picture") or [] if x["level"]], can_lane=bool(getattr(hold, "sound", None)),
                    anchors=[dict(a=a, b=b, d=x) for a, b, x in d.get("_anchors") or []],
                    can_anchor=bool(getattr(hold, "sound", None) and d["frames"].get("en_video")),
                    splits=Queue._loose_ends(segs, d.get("_splits") or []), fades=d["res"].get("own_fades") or [], clips=d["res"].get("own_clips") or [], gone=d["res"].get("own_gone") or [], subs=d["res"].get("own_subs"),
                    pace=d["res"].get("pace"), apart=[dict(a=x["a"], b=x["b"], sound=x["sound"], picture=x["picture"], heard=bool(x.get("heard"))) for x in d["res"].get("apart") or []],
                    pieces=[dict(trust=_trust(d["res"].get("plan") or [], s), src="alt" if s.get("alt") else s["src"], a=round(s["a"], 2), b=round(s["b"], 2), d=round(s["d"], 3) if s["src"] == "de" else None, gain=round(s.get("gain", 0.0), 1), own=bool(s.get("manual")), calm=bool(s.get("calm")))
                            for s in ED.with_splits(segs, d.get("_splits") or [])], undo=len(d.get("_undo") or []), again=len(d.get("_again") or []), small=[round(s["b"] - s["a"], 2) for i, s in enumerate(segs) if ED.is_small(segs, i, 30.0, d["res"].get("G_dur"))],
                    dur=d["res"]["E_dur"], segs=_seg_view(segs), spots=sorted((x for x in spots if not CO.inside(d["res"].get("own_gone"), x["t"])), key=lambda s: s["t"]), light=col, why=why, cuts=cuts,
                    second=bool(d.get("second")), calm=SM.have(),
                    ref_name=d["rn"], adj_name=d["an"], coarse=_coarse(d["res"]), editable=d.get("rebuild") is not None,
                    frames=dict(ref=bool(d["frames"].get("en_video")), adj=bool(d["frames"].get("de_video"))),
                    checks=[dict(id=c["id"], title=c["title"], detail=c["detail"], a=c["a"], b=c["b"], choice=c["choice"],
                                 default=c["default"], minor=c["id"] in quiet, like=c.get("like"), opts=[dict(key=o["key"], label=o["label"]) for o in c["opts"]])
                            for c in d.get("checks") or []])

    @staticmethod
    def _loose_ends(segs, splits):
        """Teilungen, die bisher nur auf der Zeitleiste stehen: [dict(t, least, most, src)]. least, most: so weit lässt sich eine verschieben"""
        ts = sorted({s["a"] for s in segs} | {segs[-1]["b"]} | set(splits)) if segs else []
        out = []
        for t in splits:
            s = next((s for s in segs if s["a"] + 0.02 < t < s["b"] - 0.02), None)
            if s:
                i = ts.index(t)
                out.append(dict(t=t, least=round(ts[i - 1] + 0.1, 3), most=round(ts[i + 1] - 0.1, 3), src=s["src"]))
        return out

    @staticmethod
    def _fps(d):
        """Bilder je Sekunde der Referenz, 25, wenn sie sich nicht lesen lassen"""
        if d.get("_fps") is None:
            try:
                a, b = (ff.probe(d["frames"]["en_video"])["video"][0].get("fps") or "25/1").split("/")
                x = float(a) / float(b)
            except (KeyError, IndexError, TypeError, ValueError, ZeroDivisionError, OSError, RuntimeError):
                x = 25.0
            d["_fps"] = round(x, 6) if 5 <= x <= 240 else 25.0
        return d["_fps"]

    @staticmethod
    def _loud(res, segs, i):
        """Pegelsprung am Übergang vor Stück i in dB, gemessen gegen die Referenz. None: nicht messbar"""
        try:
            x = CK._jump_at(res, segs, i)
        except (KeyError, IndexError, TypeError, ValueError):
            x = None
        if x is None and res.get("envE") is None and segs[i].get("level_jump") is not None and "sil" not in (segs[i - 1]["src"], segs[i]["src"]):
            x = segs[i]["level_jump"] + segs[i].get("_db", 0.0) - segs[i - 1].get("_db", 0.0)          # aus einem Projekt: Der Sprung ist gespeichert, die Pegel dazu nicht. Was von Hand geändert ist, kommt dazu
        return None if x is None or x != x else round(float(x), 1)

    def _cur_review(self):
        if self.review is None:
            raise Problem("Die Kontrolle ist schon abgeschlossen.")
        return self.review

    def choose(self, cid, key):
        with self.review_lock:
            d = self._cur_review()
            c = next((c for c in d["checks"] if c["id"] == cid), None)
            if c is None or key not in [o["key"] for o in c["opts"]]:
                raise Problem("Diese Auswahl gibt es nicht.")
            if d.get("rebuild") is None:
                raise Problem("Bei diesem geladenen Projekt lassen sich die Stellen nicht ändern.")
            self._remember(d)
            before, old = d["rebuild"](), c["choice"]
            c["choice"] = key
            try:
                d["_plain"] = ED.only_there(d["_plain"], before, d["rebuild"]())             # nur diese Stelle, der übrige Plan bleibt
                self._redo(d)
            except Exception as e:      # noqa: BLE001
                c["choice"] = old
                raise Problem(f"Änderung nicht möglich: {e}") from e
            return self._show(d)

    # ---- Schnitte verschieben
    @staticmethod
    def _org(d, t):
        """Wo lag der Schnitt, der jetzt bei t liegt, vor der ersten eigenen Verschiebung?"""
        for kind, *x in reversed(d.get("_edits") or []):
            if kind == "cut" and abs(x[1] - t) < 0.0015:
                t = x[0]
        return t

    @staticmethod
    def _span(d, i, wide=False):
        """(kleinste, größte Zeit, ursprüngliche Zeit) für den Schnitt vor Stück i. wide: so weit der Ton reicht, auch über kurze Nachbarn hinweg"""
        segs, res = d["segs"], d["res"]
        L, R = segs[i - 1], segs[i]
        t = R["a"]
        org = Queue._org(d, t)
        lo, hi = (0.1, res["E_dur"] - 0.1) if wide else (max(org - MOVE, L["a"] + 0.1), min(org + MOVE, R["b"] - 0.1))
        if L["src"] == "de":                    # so weit reicht der Ton dieser Fassung
            hi = min(hi, res["G_dur"] - L["d"])
        if R["src"] == "de":
            lo = max(lo, -R["d"])
        return min(lo, t), max(hi, t), org

    def _redo(self, d, check=True):
        """Schnittliste aus dem Vorschlag und den eigenen Änderungen neu zusammensetzen. check=False: Sätze und Dialoge erst nachher prüfen, siehe recheck"""
        d["segs"] = [dict(s) for s in d["_plain"]]
        self._edits_again(d)
        d["_state"], d["_due"] = d.get("_state", 0) + 1, bool(d.get("control"))
        if check:
            self._check_now(d)

    @staticmethod
    def _check_now(d):
        if d.get("_due"):
            Queue._meant(d)
            d["control"](d["segs"])
            d["res"]["dialog"] = Queue._meant(d, d["segs"], d["res"].get("dialog"))
            d["_due"] = False

    @staticmethod
    def _meant(d, segs=(), found=None):
        """Die Prüfung nach einer Änderung kennt nur Rhythmus und Geräusche. Was die Bedeutung ergab, gilt weiter, solange der Ton dort liegt wie zuvor"""
        known = d.setdefault("_said", [x for x in d["res"].get("dialog") or [] if x.get("meant") and "at" in x])
        here = [x for x in known if any(s["src"] == "de" and s["a"] <= (x["a"] + x["b"]) / 2 < s["b"] and abs(s["d"] - x["at"]) < 0.01 for s in segs)]
        return sorted([y for y in found or [] if not any(y["a"] < x["b"] and y["b"] > x["a"] for x in here)] + here, key=lambda x: x["a"])

    def recheck(self):
        """Nach schnellen Änderungen: Sätze und Dialoge neu prüfen. Dabei bleibt alles bedienbar. Kommt inzwischen eine weitere Änderung, zählt das Ergebnis nicht"""
        with self.review_lock:
            d = self._cur_review()
            if not d.get("_due"):
                return dict(view=None)
            segs, res, state = [dict(s) for s in d["segs"]], dict(d["res"]), d["_state"]
            self._meant(d)
        d["control"](segs, res)
        res["dialog"] = self._meant(d, segs, res.get("dialog"))
        with self.review_lock:
            if self.review is not d or d["_state"] != state:
                return dict(view=None)
            d["res"].update({k: res[k] for k in ("dialog", "songs", "silent", "chopped", "why", "steps") if k in res})
            d["_due"] = False
            return dict(view=self._show(d))

    # ---- Bereiche ändern, Rückgängig
    @staticmethod
    def _remember(d):
        """Stand vor einer Änderung merken. Ohne eigene Änderungen gilt der Vorschlag."""
        d.setdefault("_plain", [dict(s) for s in d["segs"]])
        now = Queue._stage(d)
        d["_again"] = []                        # nach einer neuen Änderung gibt es nichts mehr zu wiederholen
        u = d.setdefault("_undo", [])
        if not u or u[-1] != now:
            u.append(now)
            del u[:-100]

    @staticmethod
    def _stage(d):
        """Alles, woraus die Schnittliste entsteht"""
        return dict(choices=[c["choice"] for c in d.get("checks") or []], _plain=d["_plain"], _anchors=list(d.get("_anchors") or []), _edits=list(d.get("_edits") or []), curve=[list(x) for x in d["res"].get("own_curve") or []])

    def strike(self, q):
        """Ein deutliches Geräusch in einem Stück, bei dem sich Ton und Bild widersprechen, und die Bilder beider Dateien um genau diesen Moment"""
        with self.review_lock:
            d = self._cur_review()
            x, fi = APA.at(d["res"].get("apart"), self._time(d, q.get("t"))), d["frames"]
            snd = getattr(d.get("control"), "sound", None)
            if x is None or snd is None or not fi.get("en_video") or not fi.get("de_video"):
                raise Problem("Dafür brauchen beide Fassungen ein Bild.")
        found = APA.strikes(snd, x["a"], x["b"], x["sound"])
        if not found:
            raise Problem("In diesem Stück gibt es keinen deutlichen Schlag. Achte beim Abspielen auf die Lippen.")
        t, far = found[int(_number(q.get("n") or 0, 0, 1e6)) % len(found)], abs(x["picture"] - x["sound"])
        step, side = 0.08 if far <= 0.45 else 0.12, 6

        def row(path, at):
            p = subprocess.run([ff.FFMPEG, "-v", "error", "-nostdin", "-ss", f"{max(0.0, at - side * step):.3f}", "-i", path, "-map", "0:V:0", "-an", "-sn", "-t", f"{(2 * side + 2) * step:.3f}",
                                "-vf", f"yadif=deint=interlaced,fps=1/{step}:start_time=0:round=near,scale=-2:96,tile={2 * side + 1}x1", "-frames:v", "1", "-q:v", "4", "-f", "mjpeg", "pipe:1"], capture_output=True, check=False, **ff._POPEN_KW)
            return base64.b64encode(p.stdout).decode()
        with ThreadPoolExecutor(2) as ex:
            ref, adj = ex.map(lambda z: row(*z), ((fi["en_video"], t + fi.get("en_off", 0.0)), (fi["de_video"], (t + x["sound"]) / float(fi.get("ratio") or 1.0) + fi.get("de_off", 0.0))))
        if not ref or not adj:
            raise Problem("Die Bilder ließen sich nicht lesen.")
        return dict(t=t, n=len(found), ref=ref, adj=adj, frames=2 * side + 1, step=step)

    @staticmethod
    def _place(e):
        """Wo im Film wirkt diese Änderung? (von, bis) oder None, wenn sie den ganzen Film betrifft"""
        kind, *x = e
        if kind in ("slip", "src", "gain", "anchor", "gone", "back"):
            return x[0], x[1]
        if kind == "move":
            return min(x[0], x[0] + x[2]), max(x[1], x[1] + x[2])
        if kind == "cut":
            return min(x[:2]) - 1, max(x[:2]) + 1
        if kind in ("split", "join", "fade"):
            return x[0] - 1, x[0] + 1
        return (x[0]["a"], x[0]["b"]) if kind == "clip" else None

    @staticmethod
    def _before(d):
        """Der Stand vor der letzten Änderung, zum Vergleichen. Wer ein Stück in mehreren Schritten zurechtrückt, hört den Stand vor dem ersten davon"""
        old = d.get("_undo") or []
        if not old:
            raise Problem("Noch ist nichts geändert, es gibt kein Vorher.")
        now, k = list(d.get("_edits") or []), len(old) - 1
        fresh = lambda a, b: b[len(a):] if b[:len(a)] == a else [("anders",)]
        last = [Queue._place(e) for e in fresh(old[k]["_edits"], now)]
        while k > 0 and last and all(last):
            more = [Queue._place(e) for e in fresh(old[k - 1]["_edits"], old[k]["_edits"])]
            if not more or not all(more) or not all(any(a < w and b > u for u, w in last) for a, b in more):
                break
            last += more
            k -= 1
        s = old[k]
        x = dict(d, res={n: list(w) if isinstance(w, list) else w for n, w in d["res"].items()}, segs=[dict(q) for q in s["_plain"]], _edits=list(s["_edits"]), _anchors=list(s["_anchors"]))
        x["res"]["own_curve"] = s["curve"]
        Queue._edits_again(x)
        return x

    def undo(self, again=False, fast=False):
        """Letzte Änderung zurücknehmen, again: die zuletzt zurückgenommene wieder anbringen"""
        with self.review_lock:
            d = self._cur_review()
            take, put = ("_again", "_undo") if again else ("_undo", "_again")
            if not d.get(take):
                raise Problem("Es gibt nichts zu wiederholen." if again else "Es gibt nichts zurückzunehmen.")
            s = d[take].pop()
            d.setdefault(put, []).append(self._stage(d))
            for c, x in zip(d.get("checks") or [], s["choices"]):
                c["choice"] = x
            d.update({k: s[k] for k in ("_plain", "_anchors", "_edits")})
            d["res"]["own_curve"] = s["curve"]
            return self._anchor_done(d, fast)

    def set_curve(self, points):
        """Eigene Lautstärkekurve: [[Sekunden, dB]]"""
        with self.review_lock:
            d = self._cur_review()
            self._remember(d)
            d["res"]["own_curve"] = DY.clean_points(points)
            return self._anchor_done(d)

    @staticmethod
    def _edits_again(d):
        """Eigene Änderungen in ihrer Reihenfolge anbringen, die spätere gilt. Die Lautstärke gehört zum Stück und wandert mit seinen Grenzen mit"""
        job, res, G, segs = d["job"], d["res"], d["res"].get("G_dur"), d["segs"]

        def matched():                              # von Hand eingesetztes Original so laut wie seine Umgebung, dazu die eigenen dB
            for i, s in enumerate(segs):
                if job.loudness and s["src"] == "en" and s.get("edited_src") and not s.get("_even"):
                    s["gain"] = seg_gain(res, segs, i) + job.extra_gain_db + s.get("_db", 0.0)

        def as_loud(old, new, a, b):                # was hier schon lauter oder leiser gestellt war, bleibt es
            for s in old:
                if s.get("_db") and min(b, s["b"]) - max(a, s["a"]) > ED.MIN_S:
                    new = ED.add_gain(new, max(a, s["a"]), min(b, s["b"]), s["_db"])
            return new
        splits, fades = [], {(side, t): (n, *b) for t, side, n, *b in d.setdefault("_fades0", [list(f) for f in res.get("own_fades") or []])}
        near = lambda t, u: abs(t - u) < 0.02
        clips = {c["id"]: dict(c) for c in d.setdefault("_clips0", OWN.clean(res.get("own_clips"), res["E_dur"]))}
        gone, E = d.setdefault("_gone0", CO.clean(res.get("own_gone"), res["E_dur"])), res["E_dur"]
        for kind, *x in d.get("_edits") or []:
            if kind == "split":
                splits = [t for t in splits if not near(t, x[0])] + [x[0]]
            elif kind == "join":
                if any(near(t, x[0]) for t in splits):
                    splits = [t for t in splits if not near(t, x[0])]
                    if all(not near(s["a"], x[0]) for s in segs):
                        continue
                segs = ED.join(segs, x[0])
                fades = {k: n for k, n in fades.items() if not near(k[1], x[0])}
            elif kind == "fade":
                fades = {k: n for k, n in fades.items() if not (k[0] == x[1] and near(k[1], x[0]))} | ({(x[1], x[0]): tuple(x[2:])} if x[2] > 0 else {})
            elif kind == "clip":
                clips[x[0]["id"]] = dict(x[0])
            elif kind == "reclip" and x[0] in clips:
                clips[x[0]].update(x[1])
            elif kind == "unclip":
                clips.pop(x[0], None)
            elif kind == "gone":
                gone = CO.clean([*gone, x], E)
            elif kind in CUES:
                continue                            # siehe _cues_again
            elif kind == "back":
                gone = CO.without(gone, *x, E)
            elif kind == "src":
                segs = ED.set_range(segs, *x, G_dur=G)
            elif kind == "anchor":
                segs = as_loud(segs, AN.apply(segs, *x), x[0], x[1])
            elif kind == "cut":
                segs = ED.tidy(ED.roll(segs, *x))
                fades = {(side, x[1] if near(t, x[0]) else t): n for (side, t), n in fades.items()}          # die Blende gehört zum Rand und wandert mit
            elif kind == "slip":
                segs = ED.tidy(ED.slip(segs, *x, G_dur=G))
            elif kind == "move":                        # Block als Ganzes: wo er lag, bleibt es still, was am Ziel lief, weicht
                a, b, by, off = x
                was, segs = segs, AN.apply(ED.set_range(segs, a, b, "sil"), a + by, b + by, off - by)
                for s in was:
                    if s.get("_db") and s["src"] == "de" and min(b, s["b"]) - max(a, s["a"]) > ED.MIN_S:
                        segs = ED.add_gain(segs, max(a, s["a"]) + by, min(b, s["b"]) + by, s["_db"])
                splits = [t for t in splits if not (a - 0.02 < t < b + 0.02 or a + by - 0.02 < t < b + by + 0.02)]
                fades = {k: n for k, n in fades.items() if not (k[0] == "in" and near(k[1], a) or k[0] == "out" and near(k[1], b))} | {(k[0], round(k[1] + by, 3)): n for k, n in fades.items() if k[0] == "in" and near(k[1], a) or k[0] == "out" and near(k[1], b)}
            elif kind == "calm":
                segs = ED.calm_small(segs, x[0])[0]
            elif kind == "small":
                segs = ED.small_refs_to_de(segs, x[0], G)[0]
            elif kind == "straight":
                segs = as_loud(segs, ED.stretch_only(segs, G)[0], 0.0, res["E_dur"])
            elif kind == "gain":
                segs = ED.add_gain(segs, *x)
            elif kind == "levels":
                matched()
                Queue._even(res, segs)
                for s in segs:
                    s["_even"] = True
        matched()
        res["own_gone"] = gone
        Queue._cues_again(d)
        res["own_clips"] = OWN.clean(list(clips.values()), res["E_dur"])
        segs, d["_splits"], res["own_fades"] = ED.tidy(segs), sorted(splits), sorted(([t, side, *n] for (side, t), n in fades.items()), key=lambda f: f[:2])
        for s in segs:
            if any(near(t, s["a"]) for t, *_ in res["own_fades"]):
                s["xf"] = 0.004                     # hier blendet jemand selbst, eine zweite Überblendung wäre als Tick zu hören
        d["segs"] = segs

    @staticmethod
    def _cues_again(d):
        """Untertitel aus ihrem ersten Stand und den eigenen Änderungen"""
        d["res"]["own_subs"] = OSU.again(d.setdefault("_subs0", d["res"].get("own_subs")), [e for e in d.get("_edits") or [] if e[0] in CUES], d["res"]["E_dur"])

    def _own_subs(self, d, what, q):
        """Untertitel ändern. cues: neu beginnen (start: said, film, file, empty oder off), cue: Zeile ändern oder anlegen, uncue: Zeile entfernen, uncut: Zeile bei t teilen"""
        res, dur, job = d["res"], d["res"]["E_dur"], d.get("job")
        have = res.get("own_subs")
        if what == "cues":
            start = q.get("start")
            if start == "off":
                return [("cues", None)]
            off = d["frames"].get("en_off", 0.0)
            if start == "said":
                memo, all_ = d.get("_captions") or {}, CAP.parts(d["segs"])
                if any(x not in memo for x in all_):
                    raise Problem("Die Texte werden noch erstellt. Schalte „Zeigen, was gesagt wird“ ein und warte, bis sie fertig sind.")
                s = OSU.of_cues([(r["a"], r["b"], r["text"], r["was"]) for x in all_ for r in memo[x]], job.adj_lang, dur, only=True)
            elif start == "film":
                lang = self._ref_subs(d, job)
                if not d["_subs"]:
                    raise Problem("Der Film enthält keine Untertitel als Text.")
                s = OSU.of_cues(d["_subs"], lang or job.ref_lang, dur, off)
            elif start == "file":
                path = _srt(q.get("path"))
                s = OSU.of_cues(O.parse_srt(O.read_text_file(path)), job.adj_lang, dur, off)
                if not s or not s["rows"]:
                    raise Problem("In dieser Datei stehen keine Untertitel.")
            elif start == "empty":
                s = dict(lang=job.adj_lang, only=False, rows=[])
            else:
                raise Problem("Unbekannte Änderung.")
            return [("cues", s)]
        if have is None:
            raise Problem("Es gibt noch keine Untertitel zum Bearbeiten.")
        old = next((r for r in have["rows"] if r["id"] == q.get("id")), None)
        if what != "cue" and old is None or what == "cue" and q.get("id") and old is None:
            raise Problem("Diese Zeile gibt es nicht mehr.")
        if what == "uncue":
            return [("uncue", old["id"])]
        fresh = 1 + max([r["id"] for r in have["rows"]] + [e[1]["id"] for e in d.get("_edits") or [] if e[0] == "cue"], default=0)
        if what == "uncut":
            t, words = self._time(d, q.get("t")), old["text"].split()
            if not old["a"] + OSU.SHORT < t < old["b"] - OSU.SHORT:
                raise Problem("Zum Teilen muss die Abspielstelle in der Zeile stehen.")
            k = max(1, min(len(words) - 1, round(len(words) * (t - old["a"]) / (old["b"] - old["a"])))) if len(words) > 1 else 1
            return [("cue", dict(old, b=round(t, 3), text=" ".join(words[:k]))), ("cue", dict(old, id=fresh, a=round(t, 3), text=" ".join(words[k:])))]
        new = OSU.row(dict(old or dict(id=fresh, text="", was=""), **{k: q[k] for k in ("a", "b", "text") if k in q}), dur)
        if new is None:
            raise Problem("So lang oder so kurz geht es nicht.")
        if old is None and len(have["rows"]) >= OSU.MOST:
            raise Problem("Mehr Zeilen passen nicht in einen Film.")
        return [("cue", new)]

    def subs_text(self):
        """Die bearbeiteten Untertitel als SRT, in der Zeit der Videodatei"""
        with self.review_lock:
            d = self._cur_review()
            s, off = d["res"].get("own_subs"), d["frames"].get("en_off", 0.0)
            return dict(text=O.srt_text([(a + off, b + off, t) for a, b, t in OSU.cues(s)]), lang=(s or {}).get("lang") or "")

    @staticmethod
    def _even(res, segs):
        """Eingesetzte Stücke an ihre Umgebung angleichen. Rückgabe: Anzahl"""
        old = [s.get("gain", 0.0) for s in segs]
        n = CK.level_fix(res, segs)
        for s, g in zip(segs, old):
            if s.get("gain", 0.0) != g:
                s["gain_manual"] = True             # sonst wird der Pegel beim Schreiben neu bestimmt
        return n

    def edit(self, q):
        """what: levels (Pegel angleichen) | src (Bereich a..b auf de, en, sil) | slip (Ton in a..b um by Sekunden später) | gain (a..b um db) | small (Einfügungen unter limit s zurücknehmen) | straight (keine Schnitte). fast: Die Prüfung der Sätze kommt nachher mit recheck"""
        with self.review_lock:
            d = self._cur_review()
            what, a, b = q.get("what"), None, None
            spans, told = [], {}
            if what in ("src", "gain", "slip", "gone", "back"):
                many = q.get("spans") if isinstance(q.get("spans"), list) else [[q.get("a"), q.get("b")]]
                if not 0 < len(many) <= 500 or any(not isinstance(x, (list, tuple)) or len(x) != 2 for x in many):
                    raise Problem("Kein Bereich gewählt.")
                end = d["res"]["E_dur"]
                spans = [(round(self._time(d, x), 3), round(self._time(d, y), 3)) for x, y in many]
                spans = [(x, max(y, end) if end - y < 0.15 else y) for x, y in spans]             # kein hörbarer Rest am Filmende
                least = 0.2 if what in ("gone", "back") else ED.MIN_S - 0.002           # aus dem Bild lassen sich so kurze Stellen nicht schneiden, beim Ton geht es bis zu einem Bild herunter
                if any(y - x < least for x, y in spans):
                    raise Problem("So kurze Stellen lassen sich nicht aus dem Film schneiden, nötig sind 0,2 Sekunden. „Ton löschen“ geht." if least == 0.2 else "Der Bereich ist zu kurz, nötig ist ein Bild (0,04 Sekunden).")
                a, b = spans[0]
            if what == "src" and q.get("src") in ("de", "en", "sil", "calm"):
                if q["src"] == "calm" and not SM.have():
                    raise Problem("Für das Original ohne Stimme fehlt noch das Modell.")
                new = [("src", x, y, q["src"]) for x, y in spans]
            elif what == "slip":
                new = [("slip", x, y, round(_number(q.get("by"), -600, 600), 4)) for x, y in spans]
            elif what == "follow":                          # wo sich Ton und Bild widersprechen: nach wem richten? Ohne spans gilt es für alle Stellen
                if q.get("to") not in ("sound", "picture"):
                    raise Problem("Unbekannte Änderung.")
                every = [[0.0, d["res"]["E_dur"]]]
                spans = [(self._time(d, x), self._time(d, y)) for x, y in (q["spans"] if isinstance(q.get("spans"), list) else every)][:500]
                new = [("slip", *x) for x in APA.moves(d["res"].get("apart"), d["segs"], spans, q["to"])]
                if not new:
                    raise Problem("Hier liegt schon alles so.")
            elif what == "move":
                ts = [self._time(d, x) for x in q["at"]][:500] if isinstance(q.get("at"), list) else [self._time(d, q.get("t"))]          # at: in jedem gewählten Block eine Zeit
                by, all_ = round(_number(q.get("by"), -36000, 36000), 3), ED.with_splits(d["segs"], d.get("_splits") or [])
                blocks = [next((s for s in all_ if s["a"] <= t < s["b"]), None) for t in sorted(ts)]
                if not blocks or any(s is None or s["src"] != "de" or s.get("alt") for s in blocks):
                    raise Problem(f"Verschieben lassen sich nur Blöcke mit {d['an']}. {d['rn']} passt schon zum Bild.")
                by = round(min(max(by, -blocks[0]["a"]), d["res"]["E_dur"] - blocks[-1]["b"]), 3)
                if abs(by) < 0.02:
                    raise Problem("Hier geht es nicht weiter.")
                # der vorderste in Zugrichtung zuerst: Keiner landet auf einem, der noch an seinem alten Platz liegt
                new = [("move", round(s["a"], 3), round(s["b"], 3), by, s["d"]) for s in (blocks[::-1] if by > 0 else blocks)]
            elif what == "gain":
                new = [("gain", x, y, _number(q.get("db"), -24, 24)) for x, y in spans]
            elif what == "back":
                new = [("back", x, y) for x, y in spans]
            elif what == "gone":
                new, told = self._take_out(d, spans, bool(q.get("after")))
            elif what in ("split", "join", "fade"):
                t = round(self._time(d, q.get("t")), 3)
                if what == "split" and not ED.split_free(d["segs"], d.get("_splits") or [], t):
                    raise Problem("Hier ist schon ein Schnitt. Bis zum nächsten muss mindestens ein Bild Platz sein.")
                if what == "fade" and q.get("side") not in ("in", "out"):
                    raise Problem("Unbekannte Änderung.")
                new = ("fade", t, q["side"], round(_number(q.get("secs"), 0, 60), 2), *([list(b)] if (b := DY.bend(q.get("bend"))) else [])) if what == "fade" else (what, t)
            elif what == "calm":
                if not SM.have():
                    raise Problem("Für das Original ohne Stimme fehlt noch das Modell.")
                new = ("calm", _number(q.get("limit"), 0.1, 60))
            elif what == "small":
                new = ("small", _number(q.get("limit"), 0.1, 30))
            elif what == "straight":
                new = ("straight",)
            elif what == "levels":
                if d["res"].get("envE") is None:
                    raise Problem("In diesem geladenen Projekt fehlen die Messwerte dafür. Ändere die Lautstärke für einen Bereich in der Zeitleiste, oder lass den Film neu analysieren.")
                if not self._even(d["res"], [dict(s) for s in d["segs"]]):
                    raise Problem("Es gibt keine Pegelsprünge, die sich angleichen lassen.")
                new = ("levels",)
            elif what in ("clip", "stretch", "extend", "hush", "reclip", "unclip"):
                new = self._own_clip(d, what, q)
            elif what in ("cues", "cue", "uncue", "uncut"):         # am Ton ändert sich nichts, also ohne neue Prüfung
                new = self._own_subs(d, what, q)
                self._remember(d)
                d["_edits"] = list(d.get("_edits") or []) + new
                self._cues_again(d)
                return self._show(d)
            else:
                raise Problem("Unbekannte Änderung.")
            self._remember(d)
            old = list(d.get("_edits") or [])
            d["_edits"] = old + (new if isinstance(new, list) else [new])
            try:
                return dict(self._anchor_done(d, q.get("fast")), **told)
            except ValueError as e:
                d["_edits"] = old
                d["_undo"].pop()
                self._redo(d)
                raise Problem(str(e)) from None

    @staticmethod
    def _take_out(d, spans, after=False):
        """Bereiche ganz aus dem Film nehmen. Das Ende rückt auf ein Bild, an dem es ohne Neukodieren weitergeht. -> (Änderungen, Auskunft für den Browser)"""
        fi, job, E = d["frames"], d.get("job"), d["res"]["E_dur"]
        if not fi.get("en_video") or job is not None and not job.mux_mkv:
            raise Problem("Herausschneiden geht nur, wenn DubSplice den ganzen Film mit Bild schreibt.")
        out, late = [], fi.get("en_off", 0.0)
        for x, y in CO.clean([list(s) for s in spans], E):          # Blöcke, die aneinanderstoßen, sind eine Stelle
            try:
                out.append(CO.snap(fi["en_video"], x, y, E, late, after))
            except CO.CutError as e:
                raise Problem(str(e)) from None
            except (OSError, RuntimeError):
                raise Problem("Das Bild der Referenz lässt sich gerade nicht lesen.") from None
        if E - CO.seconds(CO.clean([*(d["res"].get("own_gone") or []), *map(list, out)], E)) < CO.LEFT:
            raise Problem("Von diesem Film bliebe nichts übrig.")
        (_, y), (a, b) = spans[-1], out[-1]
        return [("gone", *s) for s in out], dict(took=dict(a=a, b=b, short=round(max(s[1] for s in spans) - b, 2)))

    def _own_clip(self, d, what, q):
        """Änderungen für eigene Tonstücke, siehe ownclips. stretch und extend: Kante des Stücks bei t0 nach t ziehen, side sagt, zu welchem Stück sie gehört (left: seine rechte
        Kante). clip: Stück a..b kopieren und bei at einsetzen. hush: ruhigen Ton aus der Nähe unter a..b legen"""
        res, dur, have = d["res"], d["res"]["E_dur"], d["res"].get("own_clips") or []
        base = dict(id=1 + max([c["id"] for c in have] + [e[1]["id"] for e in d.get("_edits") or [] if e[0] == "clip"], default=0), db=0.0, under=False, fi=0.0, fo=0.0)

        def source(s, t):
            return ("de", t + s["d"]) if s["src"] == "de" else ("en", t)

        def usable(s):
            if s["src"] == "sil" or s.get("alt"):
                raise Problem("Hier läuft Stille oder eine zweite Fassung, davon gibt es keinen Ton zum Mitnehmen.")
            return s
        if what in ("reclip", "unclip"):
            old = next((c for c in have if c["id"] == q.get("id")), None)
            if old is None:
                raise Problem("Dieses Tonstück gibt es nicht mehr.")
            if what == "unclip":
                return "unclip", old["id"]
            new = {k: float(_number(q[k], *lim)) for k, lim in dict(a=(0, dur), b=(0, dur), db=(-40, 24), fi=(0, 60), fo=(0, 60)).items() if k in q}
            if "under" in q:
                new["under"] = bool(q["under"])
            if not OWN.clean([dict(old, **new)], dur):
                raise Problem("So lang oder so kurz geht es nicht.")
            return "reclip", old["id"], new
        if what in ("stretch", "extend"):
            t0, t = self._time(d, q.get("t0")), self._time(d, q.get("t"))
            i = next((i for i in range(1, len(d["segs"])) if abs(d["segs"][i]["a"] - t0) < 0.02), None)
            if i is None:
                raise Problem("Diesen Schnitt gibt es nicht mehr.")
            left = q.get("side") != "right"
            s = usable(d["segs"][i - 1 if left else i])
            (src, x), (_, y) = source(s, s["a"]), source(s, s["b"])
            x = max(0.0, x)                                     # am Filmanfang liegt der Ton der anderen Fassung oft knapp vor null
            gain = dict(db=round(s.get("gain", 0.0), 1))
            if what == "stretch":
                a, b = (s["a"], t) if left else (t, s["b"])
                if y - x > OWN.LONGEST:
                    raise Problem(f"Dehnen lassen sich Stücke bis {OWN.LONGEST:.0f} Sekunden. Teile es vorher mit der Schere.")
                c = dict(base, **gain, a=a, b=b, src=src, x=x, y=y, how="stretch")
                if not OWN.clean([c], dur):
                    raise Problem("Dehnen geht höchstens auf das Doppelte, stauchen auf die Hälfte.")
                inside = t < t0 if left else t > t0             # gestaucht: Der Nachbar füllt, was frei wird
                old = [("unclip", k["id"]) for k in have if k["how"] == "stretch" and k["src"] == src and abs(k["x"] - x) < 0.02 and abs(k["y"] - y) < 0.02]
                return old + ([("cut", round(t0, 3), round(t, 3))] if inside else []) + [("clip", OWN.clean([c], dur)[0])]
            a, b = (t0, t) if left else (t, t0)
            if b - a < OWN.SHORT:
                raise Problem("Zum Verlängern über die Kante hinausziehen.")
            n = min(s["b"] - s["a"], 10.0)                      # wiederholt wird das ganze Stück, bei langen das Ende neben der Kante
            u = (max(0.0, y - n), y) if left else (x, x + n)
            c = OWN.clean([dict(base, **gain, a=a, b=b, src=src, x=u[0], y=u[1], how="loop" if b - a > n else "once")], dur)
            if not c:
                raise Problem("So lang oder so kurz geht es nicht.")
            if c[0]["how"] == "once":                           # kürzer als die Vorlage: ihr Anfang, damit kein Wort doppelt endet
                c[0]["y"] = round(c[0]["x"] + b - a, 3)
            return "clip", c[0]
        a, b = self._time(d, q.get("a")), self._time(d, q.get("b"))
        if what == "hush":
            snd = getattr(d.get("control"), "sound", None)
            if not snd:
                raise Problem("Dafür braucht DubSplice die Einstellung „Dialoge und eingefügte Stellen einzeln nachprüfen“.")
            s = next((s for s in d["segs"] if s["a"] <= (a + b) / 2 < s["b"]), d["segs"][-1])
            if s["src"] == "sil" or s.get("alt"):               # für eine stille Stelle klingt der Raum davor
                s = next((x for x in reversed(d["segs"]) if x["b"] <= a + 0.01 and x["src"] in ("de", "en") and not x.get("alt")), None) or usable(s)
            src, m = source(s, (a + b) / 2)
            x = snd[0 if src == "en" else 1]
            spot = OWN.quiet_place(x, 8000, m - 60, m + 60, m)
            if not spot:
                raise Problem("In der Nähe ist keine ruhige Stelle ohne Stimmen und Musik.")
            c = dict(base, a=a, b=b, src=src, x=spot[0], y=spot[1], how="loop", under=True, db=round(s.get("gain", 0.0), 1), fi=min(0.3, (b - a) / 4), fo=min(0.3, (b - a) / 4))
        else:
            at = self._time(d, q.get("at"))
            s = usable(next((s for s in d["segs"] if s["a"] <= (a + b) / 2 < s["b"]), d["segs"][-1]))
            a, b = max(a, s["a"]), min(b, s["b"])
            (src, x), (_, y) = source(s, a), source(s, b)
            if y - x > OWN.LONGEST:
                raise Problem(f"Kopieren lassen sich Stücke bis {OWN.LONGEST:.0f} Sekunden. Teile es vorher mit der Schere.")
            lead = max(0.0, -x)                                 # so viel gibt es am Filmanfang gar nicht: Der Rest behält seinen Platz
            if y - x - lead < OWN.SHORT:
                raise Problem("Hier hat diese Fassung noch keinen Ton.")
            if dur - at - lead < OWN.SHORT:
                raise Problem("Hier ist der Film zu Ende.")
            c = dict(base, a=at + lead, b=min(dur, at + b - a), src=src, x=x + lead, y=y, how="once", under=bool(q.get("under")), db=round(s.get("gain", 0.0), 1))
        c = OWN.clean([c], dur)
        if not c:
            raise Problem("So lang oder so kurz geht es nicht.")
        if sum(k["y"] - k["x"] for k in have + c) > OWN.TOTAL:
            raise Problem("Mehr eigene Tonstücke passen nicht in einen Film. Nimm zuerst andere weg.")
        return "clip", c[0]

    # ---- Ankerpunkte
    def _anchor_data(self, q=None, most=AN.LONGEST):
        d = self._cur_review()
        hold, fi = d.get("control"), d["frames"]
        if not getattr(hold, "sound", None) or not fi.get("en_video"):
            raise Problem("Dafür braucht DubSplice das Bild der Referenz und die Einstellung „Dialoge und eingefügte Stellen einzeln nachprüfen“.")
        if d.get("_src") is None:
            d["_src"] = (AN.Source(fi["en_video"], fi.get("en_off", 0.0)),
                         AN.Source(fi["de_video"], fi.get("de_off", 0.0), fi.get("ratio") or 1.0) if fi.get("de_video") else None)
        if q is None:
            return d, hold
        a, b = self._time(d, q.get("a")), self._time(d, q.get("b"))
        if not 0.3 <= b - a <= most:
            raise Problem(f"Die Stelle muss zwischen 0,3 und {most:.0f} Sekunden lang sein.")
        return d, hold, round(a, 3), round(b, 3)

    @staticmethod
    def _offset_at(segs, t):
        s = min((s for s in segs if s["src"] == "de"), key=lambda s: max(s["a"] - t, t - s["b"], 0), default=None)
        return s["d"] if s else 0.0

    def anchor_at(self, t):
        """Satz um die Zeit t."""
        with self.review_lock:
            d, hold = self._anchor_data()
            t = self._time(d, t)
            a, b = AN.sentence(hold.voices[0], t, d["res"]["E_dur"]) if hold.voices else (max(0.0, t - 1.5), min(d["res"]["E_dur"], t + 1.5))
            return dict(a=round(a, 2), b=round(min(b, a + AN.LONGEST), 2))

    def sentences(self, q, page=20):
        """Eine Seite der Satzliste. odd: nur auffällige, text: mit Mitschrift beider Fassungen"""
        with self.review_lock:
            d, hold = self._anchor_data()
            if not hold.voices:
                raise Problem("Dafür fehlt die Spracherkennung (faster-whisper).")
            rows = AN.sentences(hold.voices, d["segs"])
            job, sound = d.get("job"), hold.sound
        if q.get("odd"):
            rows = [r for r in rows if r["state"] in ("early", "late", "missing")]
        first = min(max(0, int(q.get("at") or 0)), max(0, len(rows) - 1)) // page * page
        some = [dict(r) for r in rows[first:first + page]]
        if q.get("text") and job:
            memo = d.setdefault("_said", {})
            for r in some:
                for key, x, off, lang in (("ref", sound[0], 0.0, job.ref_lang), ("adj", sound[1], r["d"], job.adj_lang)):
                    k = (key, round(r["a"] + off, 1), round(r["b"] + off, 1))
                    if k not in memo:
                        memo[k] = AN.spoken(x, r["a"] + off, r["b"] + off, lang)
                    r[key] = memo[k]
        return dict(rows=some, first=first, total=len(rows))

    def proof(self, q=None, budget=1.5):
        """Wo bestätigen gemeinsame Geräusche oder das Bild, dass die Synchronfassung richtig liegt? Je Aufruf ein Stück weiter, gemerkt je Stück der Schnittliste: Nach einer
        Änderung wird nur das Geänderte neu gemessen. -> dict(done, good=[(von, bis)], open=[(von, bis)] länger ohne Beleg, obwohl gesprochen wird)"""
        with self.review_lock:
            d = self._cur_review()
            hold = d.get("control")
            if not getattr(hold, "sound", None):
                raise Problem("Dafür braucht DubSplice die Einstellung „Dialoge und eingefügte Stellen einzeln nachprüfen“.")
            segs, voices, sound = [dict(s) for s in d["segs"]], hold.voices, hold.sound
            memo, shown = d["res"].setdefault("_proof_memo", {}), [tuple(x) for x in (d["res"].get("proof") or {}).get("shown") or []]
        EV.sounds(segs, sound, memo, budget)
        r, all_ = EV.gather(segs, memo, shown, voices), EV.pieces(segs)
        return dict(done=round(sum(s["b"] - s["a"] for s in all_ if EV._key(s) in memo) / max(1e-6, sum(s["b"] - s["a"] for s in all_)), 3), good=r["good"], open=r["open"], share=r["share"])

    def captions(self, q):
        """Was wird an den Stellen gesagt, die im Original laufen? Je Aufruf ein Stück weiter, die Stelle at zuerst. -> dict(done, rows, spans)"""
        with self.review_lock:
            d = self._cur_review()
            hold, job, at = d.get("control"), d.get("job"), self._time(d, q.get("at") or 0)
            if not getattr(hold, "sound", None) or not job:
                raise Problem("Dafür braucht DubSplice die Einstellung „Dialoge und eingefügte Stellen einzeln nachprüfen“.")
            segs, memo, off = [dict(s) for s in d["segs"]], d.setdefault("_captions", {}), d["frames"].get("en_off", 0.0)
            lang = self._ref_subs(d, job)
            cues = d["_subs"]
        with self.caption_lock:
            if not cues and not SP.whisper_available():
                raise Problem("Dafür fehlt die Spracherkennung (faster-whisper).")
            source = (lambda a, b: CAP.from_subs(cues, off, a, b)) if cues else (lambda a, b: CAP.heard(hold.sound[0], AN.TK.SR, a, b, job.ref_lang, SP.get_model(job.whisper_model, self.say, job.whisper_device)))
            try:
                return CAP.step(segs, memo, at, source, CAP.translator(lang if cues and lang else job.ref_lang, job.adj_lang, _translator(), self.say))
            except (RuntimeError, OSError, LookupError, ValueError, ImportError) as e:
                raise Problem(f"Die Texte lassen sich gerade nicht erzeugen: {ff.anon(str(e))[:200]}") from e

    def anchor_find(self, q):
        with self.review_lock:
            d, hold, a, b = self._anchor_data(q)
            now = self._offset_at(d["segs"], (a + b) / 2)
            job, off = d.get("job"), d["frames"].get("en_off", 0.0)
            cues = [(x - off, y - off, t) for x, y, t in d["_subs"]] if job and self._ref_subs(d, job) == "en" else None
            r = AN.suggest(*d["_src"], hold.voices, hold.sound, a, b, now, d["res"]["G_dur"], (d["job"].ref_lang, d["job"].adj_lang) if d.get("job") else None,
                           AN.beside(d["segs"], (a + b) / 2, now), AN.FAR if q.get("far") else AN.REACH, cues)
            src = next((s["src"] for s in d["segs"] if s["a"] <= (a + b) / 2 < s["b"]), "de")
            return dict(items=r, now_src=src)

    def anchor_say(self, q):
        """Wo sagt die anzupassende Fassung ein Wort? Vorschläge wie anchor_find, jeder mit dem Ende des Wortes. Beim ersten Mal wird der Ton mitgeschrieben"""
        with self.review_lock:
            d, hold, a, b = self._anchor_data(q)
            job, res, sound, now = d.get("job"), d["res"], hold.sound[1], self._offset_at(d["segs"], (a + b) / 2)
        text = str(q.get("text") or "").strip()[:200]
        if not SW.words(text):
            raise Problem("Gib ein Wort oder einen Satz ein.")
        if not job or not SP.whisper_available():
            raise Problem("Dafür fehlt die Spracherkennung (faster-whisper).")
        da, r = ff.probe(job.de_path)["audio"][job.de_track], float(res["ratio"])
        lines = [(u * r, v * r, t) for u, v, t in TS.write(job.de_path, da["rel"], job.adj_lang, job.whisper_model, self.say)]
        model = SP.get_model(job.whisper_model, self.say, job.whisper_device)

        def hear(u, v):
            u = max(0.0, u)
            x = SP.resample_to_16k(sound[int(u * AN.TK.SR):int(v * AN.TK.SR)], AN.TK.SR)
            return [(u + p, u + q_, w) for p, q_, w, _ in SP.transcribe_words(model, x, job.adj_lang)]
        found = [x for x in SW.find(lines, text, hear) if a + (x["b"] - x["a"]) <= res["E_dur"]]
        return dict(now=round(now, 3), items=[dict(d=round(x["a"] - a, 4), b=round(a + max(0.3, x["b"] - x["a"]), 3), why="said", score=None, text=x["text"], at=x["a"]) for x in found])

    def spot_find(self, q):
        """Hier stimmt's nicht: Was passt an der Stelle t besser? Mit a und b gilt genau dieser Bereich"""
        with self.review_lock:
            d, hold = self._anchor_data()
            t, res = self._time(d, q.get("t")), d["res"]
            span = None
            if q.get("a") is not None:
                *_, a, b = self._anchor_data(q, SPOT.WIDE)
                span, t = (a, b), min(max(t, a), b)
            segs, voices, src = [dict(s) for s in d["segs"]], hold.voices, d["_src"]
        r = SPOT.look(segs, t, hold.sound, voices, res["E_dur"], res["G_dur"], *src, span=span, far=bool(q.get("far")))
        here = next((s for s in segs if s["a"] <= t < s["b"]), segs[-1])
        return dict(t=round(t, 3), d=r["d"], fits=r["fits"], items=r["rows"], now_src=here["src"], piece=[here["a"], here["b"]])

    def _anchor_offset(self, d, a, b, x):
        try:
            x = float(x)
        except (TypeError, ValueError):
            raise Problem("Ungültiger Versatz.") from None
        if not (a + x >= 0 and b + x <= d["res"]["G_dur"]):
            raise Problem("Dort hat die andere Fassung keinen Ton mehr.")
        return round(x, 4)

    def anchor_clip(self, q):
        with self.review_lock:
            d, hold, a, b = self._anchor_data(q, SPOT.WIDE if q.get("at") is not None else AN.LONGEST)
            x = None if q.get("d") is None else self._anchor_offset(d, a, b, q["d"])            # ohne Versatz: wie es jetzt ist
            en, segs = d["_src"][0], [dict(s) for s in d["segs"]]
            if q.get("at") is not None:                 # langer Bereich: nur um die Stelle herum, die Schnittliste enthält den Vorschlag schon
                t = self._time(d, q["at"])
                segs, a, b, x = AN.apply(segs, a, b, x) if x is not None else segs, max(0.0, t - 4), min(d["res"]["E_dur"], t + 7), None
            fine = lambda s, u, v, p: self._heard(d, s, u, v, p)
            return AN.clip(en, hold.sound, segs, a, b, x, fine=fine)

    def anchor_set(self, q):
        with self.review_lock:
            d, hold, a, b = self._anchor_data(q, SPOT.WIDE)
            x = self._anchor_offset(d, a, b, q.get("d"))
            more = []
            if q.get("around"):
                more = [(u, w, y) for u, w, y in _follow(d["res"].get("plan") or [], d["segs"], a, b, self._offset_at(d["segs"], (a + b) / 2), x) if u + y >= 0 and w + y <= d["res"]["G_dur"]]
            self._remember(d)
            for a, b, x in [(a, b, x), *more]:
                # Überschneidet sich die neue Zuordnung mit einer früheren, gilt dort die neue
                d["_anchors"] = [k for k in d.get("_anchors") or [] if k[1] <= a or k[0] >= b] + [(a, b, x)]
                d["_edits"] = (d.get("_edits") or []) + [("anchor", a, b, x)]
                self._anchor_audio(d, hold.sound[1], a, b, x)
            return self._anchor_done(d)

    def lane(self, q):
        """Lautstärke beider Fassungen im Bereich a bis b, die anzupassende dort, wo die Schnittliste sie hinlegt: je n (üblich 500) Werte von 0 bis 1. Beide
        bleiben stehen, wenn sich anderswo etwas ändert: Die Höhe gilt für den ganzen Film, und wo die Fassung nicht läuft, liegt sie wie nach der Analyse"""
        with self.review_lock:
            d = self._cur_review()
            snd = getattr(d.get("control"), "sound", None)
            a, b = self._time(d, q.get("a")), self._time(d, q.get("b"))
            if not snd or b - a < 0.5:
                raise Problem("Dafür braucht DubSplice die Einstellung „Dialoge und eingefügte Stellen einzeln nachprüfen“.")
            segs, base = [dict(s) for s in d["segs"]], [dict(s) for s in d["res"].get("base") or d["segs"]]
            if d.get("_full", (None,))[0] is not snd:
                d["_full"] = snd, [max(0.02, float(AN.np.percentile(AN.np.abs(x[::7]), 99.95))) if len(x) else 1.0 for x in snd]
            full, clips = d["_full"][1], [dict(c) for c in d["res"].get("own_clips") or [] if not c.get("under") and c["b"] > a and c["a"] < b]
        SR, n, np = AN.TK.SR, int(_number(q.get("n") or 500, 50, 1600)), AN.np
        t = a + (b - a) * np.arange(n + 1) / n
        off = np.zeros(n) if q.get("d") is None else np.full(n, _number(q["d"], -1e5, 1e5))       # mit d: die ganze Fassung mit diesem Versatz
        if q.get("d") is not None:
            segs = base = clips = []
        last = next((s["d"] for s in base if s["src"] == "de"), 0.0)
        for s in base:
            last = s["d"] if s["src"] == "de" else last
            off[(t[:-1] >= s["a"]) & (t[:-1] < s["b"])] = last
        for s in segs:
            if s["src"] == "de":
                off[(t[:-1] >= s["a"]) & (t[:-1] < s["b"])] = s["d"]

        def peaks(x, o, top):
            i, j = ((t[:-1] + o) * SR).astype(int), ((t[1:] + o) * SR).astype(int)
            step = max(1, int((b - a) * SR / n) // 400)
            v = np.array([float(np.abs(x[max(0, u):max(0, w):step]).max()) if w > 0 and u < len(x) and w > max(0, u) else 0.0 for u, w in zip(i, j)])
            return [round(float(z), 3) for z in np.sqrt(np.minimum(v / top, 1.0))]
        out = dict(a=a, b=b, ref=peaks(snd[0], 0.0, full[0]), adj=peaks(snd[1], off, full[1]))
        for c in clips:                                         # eigene Stücke, wie sie zu hören sind: gedehnt, wiederholt oder von anderswo
            own = out.setdefault("own", [None] * n)
            k = np.flatnonzero((t[:-1] >= c["a"]) & (t[:-1] < c["b"]))
            u, long = t[k] - c["a"], c["y"] - c["x"]
            at = c["x"] + (u * long / (c["b"] - c["a"]) if c["how"] == "stretch" else u % long if c["how"] == "loop" else u)
            o = np.zeros(n)
            o[k] = at - t[k]
            wave = peaks(snd[c["src"] == "de"], o, full[c["src"] == "de"])
            for i in k:
                own[i] = wave[i]
        return out

    def anchor_drop(self, a):
        with self.review_lock:
            d = self._cur_review()
            a = self._time(d, a)
            self._remember(d)
            d["_anchors"] = [k for k in d.get("_anchors") or [] if abs(k[0] - a) > 0.002]
            d["_edits"] = [k for k in d.get("_edits") or [] if k[0] != "anchor" or abs(k[1] - a) > 0.002]
            return self._anchor_done(d)

    def _anchor_done(self, d, fast=False):
        self._redo(d, not fast)
        return self._show(d)

    def _show(self, d):
        self._keep_work(d)
        view = self._review_view(d)
        with self.lock:
            if self.pending and self.pending["kind"] == "review":
                self.pending["view"] = view
        return view

    @staticmethod
    def _anchor_audio(d, G, a, b, x):
        """Ton um die neue Stelle für „Anhören“ bereitlegen (dort liegt sonst nur der vorher geladene)."""
        SR = AN.TK.SR
        t0 = max(0.0, a - 8.0, -x)
        w = G[int(round((t0 + x) * SR)):int(round((b + 8.0 + x) * SR))]
        d["res"].setdefault("bw2", []).append(dict(which="de", d=x, t0=t0, audio=AN.np.repeat(w, 2)))

    def _cut(self, d, i):
        try:
            i = int(i)
        except (TypeError, ValueError):
            raise Problem("Diesen Schnitt gibt es nicht.") from None
        if not 1 <= i < len(d["segs"]):
            raise Problem("Diesen Schnitt gibt es nicht.")
        return i

    def pauses(self, i):
        """Wo um den Schnitt i herum niemand spricht, weder am Ende des einen noch am Anfang des anderen Stücks: [[von, bis]]"""
        with self.review_lock:
            d = self._cur_review()
            v, i = getattr(d.get("control"), "voices", None), self._cut(d, i)
            if not v:
                return dict(spans=[])
            lo, hi, _ = self._span(d, i)
            return dict(spans=CT.calm_spots(d["segs"][i - 1], d["segs"][i], v[0], v[1], lo, hi))

    def move(self, i, t, fast=False, at=None):
        """Schnitt i auf die Zeit t legen; t = None: zurück auf den Vorschlag. fast: auch weit weg, über kurze Nachbarn hinweg, geprüft wird nachher mit recheck"""
        with self.review_lock:
            d = self._cur_review()
            i = self._cut(d, i)
            if at is not None and abs(d["segs"][i]["a"] - self._time(d, at)) > 0.002:            # inzwischen hat sich die Liste geändert: Es zählt, wo der Schnitt lag
                i = min(range(1, len(d["segs"])), key=lambda n: abs(d["segs"][n]["a"] - float(at)))
                if abs(d["segs"][i]["a"] - float(at)) > 0.002:
                    raise Problem("Diesen Schnitt gibt es nicht mehr.")
            lo, hi, org = self._span(d, i, wide=fast)
            at, t = round(d["segs"][i]["a"], 3), round(min(hi, max(lo, org if t is None else self._time(d, t))), 3)
            if abs(t - at) < 0.0015:
                return self._show(d)
            self._remember(d)
            old = list(d.get("_edits") or [])
            # Mehrmals nacheinander am selben Schnitt gezogen: Das ist eine Änderung, zurück am Anfang keine mehr
            if old and old[-1][0] == "cut" and abs(old[-1][2] - at) < 0.0015:
                at = old.pop()[1]
            d["_edits"] = old + ([("cut", at, t)] if abs(t - at) > 0.0015 else [])
            return self._anchor_done(d, fast)

    def wave(self, i):
        """Lautstärkeverlauf beider Seiten rund um den Schnitt: links und rechts je 400 Werte von 0 bis 1."""
        with self.review_lock:
            d = self._cur_review()
            i = self._cut(d, i)
            _, _, org = self._span(d, i)
            a, b, n, out = org - MOVE, org + MOVE, 400, []
            for s in (d["segs"][i - 1], d["segs"][i]):
                w = _bw_find(d["res"], s["src"], s.get("d", 0.0), a, b) if s["src"] != "sil" else None
                pk = [0.0] * n
                if w is not None:
                    x = w["audio"]
                    for k in range(n):
                        j0 = int((a + (b - a) * k / n - w["t0"]) * 16000)
                        j1 = j0 + int((b - a) / n * 16000)
                        if j1 > 0 and j0 < len(x):
                            pk[k] = float(abs(x[max(0, j0):j1]).max())
                top = max(max(pk), 0.02)
                out.append([round(v / top, 3) for v in pk])
            return dict(a=round(a, 3), b=round(b, 3), left=out[0], right=out[1])

    def accept(self, said=None, chapters=None, notes=None):
        with self.review_lock, self.lock:
            d = self._cur_review()
            self._check_now(d)
            d["res"]["answers"], d["res"]["notes"] = _answers(said), _notes(notes)            # kommen ins Projekt
            ST.learn_answers(d["res"]["answers"], d.get("checks"))
            if chapters is not None:
                d["res"]["own_chapters"] = _chapters(chapters, d["res"]["E_dur"])
            self.pending["_answer"] = True
            self.pending["_event"].set()

    def _time(self, d, t):
        try:
            t = float(t)
        except (TypeError, ValueError):
            raise Problem("Ungültige Zeitangabe.") from None
        end = d["res"]["E_dur"]
        if not 0 <= t <= end + 0.01:             # der Browser kennt die Zeiten auf Tausendstel gerundet, das Filmende kann damit knapp dahinter liegen
            raise Problem("Ungültige Zeitangabe.")
        return min(t, end)

    def _heard(self, d, segs, a, b, path, new=True):
        """Neue Tonspur zwischen a und b in voller Güte. False, wenn der grobe Ton dafür fehlt oder eine zweite Fassung mitspielt"""
        snd, job = getattr(d.get("control"), "sound", None), d.get("job")
        if not snd or not job or not d["res"].get("ratio") or any(s.get("alt") and s["b"] > a and s["a"] < b for s in segs):
            return False
        if d.get("_clear") is None:
            d["_clear"] = CS.Clear(job, d["res"]["ratio"], snd)
        d["_clear"].drawn, d["_clear"].own = DY.points(d["res"]) if new else [], CS.own_layer(d["_clear"], d["res"].get("own_clips")) if new else None
        CS.render(d["_clear"], segs, a, b, path)
        return True

    def sound(self, t, which="new", cut=None, at=None):
        """Hörprobe um t. which: new (wie es wird), ref, adj (eine Fassung allein) oder both (Original links, neue Spur rechts). cut, at: so, als läge dieser Schnitt bei at"""
        with self.review_lock:
            d = self._cur_review()
            t = self._time(d, t)
            if which == "old":                              # wie vor der letzten Änderung
                d, which = self._before(d), "new"
            segs = [dict(s) for s in d["segs"]]
            if cut is not None:
                i = self._cut(d, cut)
                lo, hi, org = self._span(d, i)
                segs = ED.roll(segs, segs[i]["a"], min(hi, max(lo, org if at in (None, "") else self._time(d, at))))
            dur = d["res"]["E_dur"]
            one = dict(ref=[dict(src="en", a=0.0, b=dur)], adj=[dict(src="de", a=0.0, b=dur, d=self._offset_at(d["segs"], t))])
            out = []
            for k, x in enumerate([one["ref"], segs] if which == "both" else [one.get(which, segs)]):
                p = os.path.join(d["_dir"], f"stelle{k}.wav")
                if which != "both" and self._heard(d, x, t - 3, t + 3, p, which not in one):
                    out.append(p)
                    continue
                self._have_sound(d, t, segs=x)
                p = os.path.join(d["_dir"], f"stelle{k}.wav")
                render_at(d["res"], x, t, p)
                out.append(p)
            return _side_by_side(*out) if which == "both" else _bytes(out[0])

    @staticmethod
    def _ref_subs(d, job):
        """Text-Untertitel der Referenz einmal lesen. -> ihre Sprache"""
        if "_subs" not in d:
            d["_subs"], d["_subs_lang"] = [], None
            try:
                subs = [s for s in ff.probe(job.en_path)["subs"] if s["text"] and not s["forced"]]
                subs.sort(key=lambda s: TR.lang_from_tag(s["lang"]) != job.ref_lang)
                if subs:
                    d["_subs"], d["_subs_lang"] = O.extract_sub_track(job.en_path, subs[0]["rel"], d["_dir"]), TR.lang_from_tag(subs[0]["lang"])
            except (RuntimeError, OSError, ValueError):
                pass
        return d["_subs_lang"]

    def lines(self, t):
        """Was wird um t gesagt? Untertitel der Referenz, falls vorhanden, und eine Mitschrift beider Fassungen."""
        with self.review_lock:
            d, hold = self._anchor_data()
            t = self._time(d, t)
            job, x = d["job"], self._offset_at(d["segs"], t)
            a, b = AN.sentence(hold.voices[0], t, d["res"]["E_dur"]) if hold.voices else (max(0.0, t - 2), min(d["res"]["E_dur"], t + 2))
            b, sound, off = min(b, a + 20), hold.sound, d["frames"].get("en_off", 0.0)
            self._ref_subs(d, job)
            subs = " ".join(re.sub(r"<[^>]+>|\{[^}]+\}", "", c[2]).replace("\n", " ") for c in d["_subs"] if c[0] - off < b and c[1] - off > a)
            memo = d.setdefault("_said", {})
        got = {}
        for key, y, o, lang in (("ref", sound[0], 0.0, job.ref_lang), ("adj", sound[1], x, job.adj_lang)):
            k = (key, round(a + o, 1), round(b + o, 1))
            if k not in memo:
                try:
                    memo[k] = AN.spoken(y, max(0.0, a + o), b + o, lang) if hold.voices else ""
                except RuntimeError:
                    memo[k] = ""
            got[key] = memo[k]
        return dict(a=round(a, 2), b=round(b, 2), subs=subs, **got)

    PLAY = 180.0            # s: so viel liefert eine Anfrage, danach holt der Browser das nächste Stück

    SPLITS = 6              # so viele Sprünge der anderen Fassung stecken höchstens in einer Anfrage, jeder öffnet die Datei noch einmal

    def _split_box(self, d):
        if "_box" not in d:
            try:
                d["_box"] = CS.split_box(ff.probe(d["frames"]["en_video"])["video"][0].get("dar"))
            except (RuntimeError, OSError, LookupError):
                d["_box"] = CS.split_box(None)
        return d["_box"]

    def play(self, t, which="new", big=False, split=False):
        """Ab t fortlaufend abspielen: Strom aus Bild der Referenz und Ton. which: new (neue Tonspur), ref oder adj (eine Fassung ganz, die andere so gelegt wie bei t). big: größeres Bild für das eigene Fenster. split: daneben das Bild der anderen Fassung"""
        with self.review_lock:
            d = self._cur_review()
            if which == "old":                              # wie vor der letzten Änderung
                d, which = self._before(d), "new"
            t, fi = self._time(d, t), d["frames"]
            snd, job = getattr(d.get("control"), "sound", None), d.get("job")
            if not fi.get("en_video") or not snd or not job or not d["res"].get("ratio"):
                raise Problem("Dafür braucht DubSplice das Bild der Referenz und die Einstellung „Dialoge und eingefügte Stellen einzeln nachprüfen“.")
            dur = d["res"]["E_dur"]
            segs = [dict(src="en", a=0.0, b=dur)] if which == "ref" else [dict(src="de", a=0.0, b=dur, d=self._offset_at(d["segs"], t))] if which == "adj" else [dict(s) for s in d["segs"]]
            if any(s.get("alt") for s in segs):
                raise Problem("Mit einer zweiten Fassung geht das fortlaufende Abspielen noch nicht. Einzelne Stellen lassen sich anhören.")
            secs = min(self.PLAY, d["res"]["E_dur"] - t)
            if secs < 0.5:
                raise Problem("Hier ist der Film zu Ende.")
            beside = None
            if split:
                if not fi.get("de_video"):
                    raise Problem("Dafür brauchen beide Fassungen ein Bild.")
                parts = self._beside(segs if which == "adj" else d["segs"], t, secs)
                k = next((k for k in range(self.SPLITS, len(parts)) if parts[k][0] - t >= 4), len(parts))
                parts, secs = parts[:k], parts[k][0] - t if k < len(parts) else secs
                beside = dict(path=fi["de_video"], off=fi.get("de_off", 0.0), ratio=float(fi.get("ratio") or 1.0), parts=parts, box=self._split_box(d))
            own = [dict(c) for c in d["res"].get("own_clips") or []] if which == "new" else []
            clear, drawn = CS.Clear(job, d["res"]["ratio"], snd), DY.points(d["res"]) if which == "new" else []               # eigener Vorrat: Das Abspielen läuft neben allem anderen
        clear.drawn, clear.own = drawn, CS.own_layer(clear, own)
        return CS.play(clear, segs, (fi["en_video"], 0), fi.get("en_off", 0.0), t, secs, big, beside)

    @staticmethod
    def _beside(segs, t0, n):
        """Womit das Bild der anderen Fassung zu jedem Augenblick passt: [(von, bis, Versatz)]. Springt der Ton an einem Schnitt, muss das Bild mitspringen"""
        out = []
        for s in segs:
            a, b = max(t0, s["a"]), min(t0 + n, s["b"])
            if b - a < 1e-3:
                continue
            d = s["d"] if s["src"] == "de" and not s.get("alt") and not s.get("room") and not s.get("eased") else out[-1][2] if out else Queue._offset_at(segs, a)
            if out and abs(d - out[-1][2]) < 0.02:
                out[-1][1] = b
            else:
                out.append([a, b, d])
        # Winzige Stücke sind als Bild nur ein Zucken
        keep = []
        for x in out:
            if keep and x[1] - x[0] < 0.2:
                keep[-1][1] = x[1]
            else:
                keep.append(x)
        return [tuple(x) for x in keep] or [(t0, t0 + n, Queue._offset_at(segs, t0))]

    def both(self, t):
        """Beide Bilder nebeneinander, sechs Sekunden um t, mit der neuen Tonspur (MP4)"""
        with self.review_lock:
            d = self._cur_review()
            t = self._time(d, t)
            fi, t0 = d["frames"], max(0.0, t - 3)
            if not fi.get("en_video") or not fi.get("de_video"):
                raise Problem("Dafür brauchen beide Fassungen ein Bild.")
            segs = [dict(s) for s in d["segs"]]
            wav, out = os.path.join(d["_dir"], "beide.wav"), os.path.join(d["_dir"], "beide.mp4")
            if not self._heard(d, segs, t - 3, t + 3, wav):
                self._have_sound(d, t)
                render_at(d["res"], segs, t, wav)
            r = float(fi.get("ratio") or 1.0)
            skip = ["-ss", f"{t0 - (t - 3):.3f}"] if t < 3 else []
            half = "yadif=deint=interlaced,scale=480:360:force_original_aspect_ratio=decrease,pad=480:360:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=25"
            parts = self._beside(segs, t0, 6.0)
            inputs = [x for a, b, d_ in parts for x in ("-ss", f"{max(0.0, (a + d_) / r + fi.get('de_off', 0.0)):.3f}", "-t", f"{(b - a) / r + 0.5:.3f}", "-i", fi["de_video"])]
            right = "".join(f"[{k + 1}:V:0]setpts=(PTS-STARTPTS)*{r:.6f},{half},tpad=stop_mode=clone:stop_duration=1,trim=duration={b - a:.3f},setpts=PTS-STARTPTS[p{k}];" for k, (a, b, _) in enumerate(parts))
            right += "".join(f"[p{k}]" for k in range(len(parts))) + f"concat=n={len(parts)}:v=1[r];"
            ff.run([ff.FFMPEG, "-v", "error", "-nostdin", "-y", "-ss", f"{t0 + fi.get('en_off', 0.0):.3f}", "-t", "6", "-i", fi["en_video"], *inputs, *skip, "-i", wav,
                    "-filter_complex", f"[0:V:0]setpts=PTS-STARTPTS,{half}[l];{right}[l][r]hstack[v]", "-map", "[v]", "-map", f"{len(parts) + 1}:a", "-t", "6", "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-ar", "48000", "-b:a", "192k", "-movflags", "+faststart", out])
            return _bytes(out)

    @staticmethod
    def _mine(d):
        """Eigene Änderungen, jede einzeln zurücknehmbar: [dict(id, text)]"""
        c, out = (lambda t: ff.fmt_time(t, ms=False)), []
        name = dict(de=d["an"], en=d["rn"], sil="Stille", calm=f"{d['rn']} ohne Stimme")
        for i, (kind, *x) in enumerate(d.get("_edits") or []):
            if kind in CUES:                    # stehen in der Liste „Untertitel“, einzeln wären es zu viele
                continue
            out.append(dict(id=f"e{i}", text=dict(src=lambda: f"{c(x[0])} bis {c(x[1])}: {name[x[2]]}", gain=lambda: f"{c(x[0])} bis {c(x[1])}: {abs(x[2]):g} dB {'lauter' if x[2] > 0 else 'leiser'}".replace(".", ","),
                                                  anchor=lambda: f"{c(x[0])} bis {c(x[1])}: andere Stelle zugeordnet", cut=lambda: f"Schnitt bei {c(x[0])} um {abs(x[1] - x[0]):.2f} s {'später' if x[1] > x[0] else 'früher'}".replace(".", ","),
                                                  slip=lambda: f"{c(x[0])} bis {c(x[1])}: Ton um {abs(x[2]):.2f} s {'später' if x[2] > 0 else 'früher'}".replace(".", ","), move=lambda: f"{c(x[0])} bis {c(x[1])}: Block um {abs(x[2]):.2f} s nach {'rechts' if x[2] > 0 else 'links'} verschoben".replace(".", ","), small=lambda: f"Einfügungen unter {x[0]:g} s zurückgenommen".replace(".", ","),
                                                  calm=lambda: f"Einfügungen unter {x[0]:g} s ohne Stimme".replace(".", ","), split=lambda: f"Geteilt bei {c(x[0])}", join=lambda: f"Verbunden bei {c(x[0])}", fade=lambda: f"{c(x[0])}: {'Einblenden' if x[1] == 'in' else 'Ausblenden'} " + (f"{x[2]:g} s".replace(".", ",") if x[2] else "entfernt"),
                                                  straight=lambda: "Ganze Spur ohne Schnitte", gone=lambda: f"{c(x[0])} bis {c(x[1])}: herausgeschnitten", back=lambda: f"{c(x[0])} bis {c(x[1])}: zurückgeholt", levels=lambda: "Lautstärke angeglichen", clip=lambda: Queue._clip_text(x[0], c, name),
                                                  reclip=lambda: "Eigenes Tonstück geändert", unclip=lambda: "Eigenes Tonstück entfernt")[kind]()))
        return out

    @staticmethod
    def _clip_text(x, c, name):
        n = f"{(x['b'] - x['a']) / (x['y'] - x['x']) * 100:.0f} %"
        return f"{c(x['a'])} bis {c(x['b'])}: " + (f"{name[x['src']]} auf {n} gedehnt" if x["how"] == "stretch" and x["b"] - x["a"] > x["y"] - x["x"] else f"{name[x['src']]} auf {n} gestaucht" if x["how"] == "stretch" else
                                                   f"{name[x['src']]} dazugemischt" if x["under"] else f"{name[x['src']]} wiederholt" if x["how"] == "loop" else f"{name[x['src']]} eingefügt")

    def drop_edit(self, key):
        with self.review_lock:
            d = self._cur_review()
            if str(key) not in [x["id"] for x in self._mine(d)]:
                raise Problem("Diese Änderung gibt es nicht mehr.")
            self._remember(d)
            old = list(d["_edits"])
            gone = old.pop(int(key[1:]))
            if gone[0] == "cut":                        # wer denselben Schnitt später noch einmal verschoben hat, behält das
                n = next((n for n in range(int(key[1:]), len(old)) if old[n][0] == "cut" and abs(old[n][1] - gone[2]) < 0.0015), None)
                if n is not None:
                    old[n] = ("cut", gone[1], old[n][2])
            d["_edits"] = old
            if gone[0] == "anchor":
                d["_anchors"] = [k for k in d.get("_anchors") or [] if tuple(k) != tuple(gone[1:])]
            try:
                return self._anchor_done(d)
            except ValueError as e:                     # eine spätere Änderung baut darauf auf
                self.undo()
                raise Problem(str(e)) from None

    @staticmethod
    def _have_sound(d, t, span=3.0, segs=None):
        """Geladen ist nur der Ton um die Schnitte. Für andere Stellen reicht der gröbere aus der Kontrolle."""
        snd = getattr(d.get("control"), "sound", None)
        if not snd:
            return
        SR = AN.TK.SR
        for s in segs or d["segs"]:
            a, b = max(s["a"], t - span, 0.0), min(s["b"], t + span)
            if b <= a or s["src"] == "sil":
                continue
            x = s.get("d", 0.0) if s["src"] == "de" else 0.0
            w = _bw_find(d["res"], s["src"], x, a, b)
            if w is not None and w["t0"] <= a + 0.05 and w["t0"] + len(w["audio"]) / 16000 >= b - 0.05:
                continue
            t0 = max(0.0, a - 0.5, -x)
            y = snd[1 if s["src"] == "de" else 0][int(round((t0 + x) * SR)):int(round((b + 0.5 + x) * SR))]
            d["res"].setdefault("bw2", []).append(dict(which=s["src"], d=x, t0=t0, audio=AN.np.repeat(y, 2)))

    def frame(self, t, side, big=False):
        with self.review_lock:
            d = self._cur_review()
            t, fi = self._time(d, t), d["frames"]
            if side == "pair" and fi.get("en_video") and fi.get("de_video"):
                right = (t + self._beside(d["segs"], t, 0.05)[0][2]) / float(fi.get("ratio") or 1.0) + fi.get("de_off", 0.0)
                pair = (fi["en_video"], t + fi.get("en_off", 0.0)), (fi["de_video"], right), self._split_box(d)
            elif side == "ref":
                pair, path, at = None, fi.get("en_video"), t + fi.get("en_off", 0.0)
            else:
                pair = None
                # Zeigt, was die anzupassende Fassung hier hätte – auch wenn gerade der Ton der Referenz gewählt ist
                pool = [s for s in list(d["segs"]) + list(d["res"].get("base") or []) if s["src"] == "de"]
                s = next((s for s in pool if s["a"] <= t < s["b"]), None) or \
                    min(pool, key=lambda s: min(abs(s["a"] - t), abs(s["b"] - t)), default=None)
                path = fi.get("de_video") if s else None
                at = (t + s["d"]) / (fi.get("ratio") or 1.0) + fi.get("de_off", 0.0) if s else 0.0
        if pair:
            got = CS.split_still(*pair)
            if not got:
                raise Problem("An dieser Stelle gibt es kein Bild.")
            return got
        if not path or at < 0:
            raise Problem("An dieser Stelle gibt es kein Bild.")
        p = subprocess.run([ff.FFMPEG, "-v", "error", "-nostdin", "-ss", f"{at:.3f}", "-i", path, "-map", "0:V:0",
                            "-frames:v", "1", "-vf", "scale='min(1280,iw)':-2" if big else "scale=480:-2", "-f", "image2pipe", "-c:v", "mjpeg", "-q:v", "4",
                            "pipe:1"], capture_output=True, check=False, timeout=60, **ff._POPEN_KW)
        if not p.stdout:
            raise Problem("An dieser Stelle gibt es kein Bild.")
        return p.stdout


def _same_film(a, b):
    """Schnelltest am Ton für zwei Dateien, jeweils mit der ersten Tonspur."""
    return check_pair(a, 0, b, 0)["verdict"]


def auto_job(ref, adj, out_dir, settings):
    """Auftrag ohne Rückfragen: Tonspuren nach Sprache, TV-Aufnahme nach Einschätzung, keine Kontrolle vor dem Schreiben."""
    d = {k: v for k, v in (settings or {}).items() if k in KEEP}
    if d.get("subs_mode") in ("track", "file"):
        d["subs_mode"] = "none"
    a, b = inspect(ref), inspect(adj)
    pick = lambda x, code: next((t["rel"] for t in ff.probe(x["path"])["audio"] if TR.lang_from_tag(t["lang"]) == code), 0)
    d.update(en_path=a["path"], de_path=b["path"], en_track=pick(a, d.get("ref_lang", "en")), de_track=pick(b, d.get("adj_lang", "de")), out_dir=out_dir or a["dir"],
             review=False, tv_recording=guess_tv(b["path"])[0] is True)
    return make_job(d, keep=False)


def suggest_name(d):
    """Vorschlag für den Dateinamen, auf Wunsch nach den Release-Regeln."""
    en, de = str(d.get("en_path") or ""), str(d.get("de_path") or "")
    plain = dict(name=default_name(en, d.get("adj_lang") or "de", de), missing=[], video_source="", audio_source="")
    if d.get("release") is None:
        return plain
    info = ff.probe(inspect(en)["path"])
    if not info["video"]:
        return plain
    try:
        s = RL.suggest(en, de, info, d["release"], ref_track=int(d.get("en_track") or 0), ref_lang=d.get("ref_lang") or "en",
                       adj_lang=d.get("adj_lang") or "de", keep_orig=bool(d.get("keep_orig", True)), mux=bool(d.get("mux_mkv", True)),
                       tracks=O.clean_tracks(d.get("tracks"), info))
    except ValueError as e:
        raise Problem(str(e)) from None
    return dict(name=s["name"], missing=s["missing"], video_source=RL.video_source(en, info),
                audio_source=RL.audio_source(de, ff.probe(de)) if os.path.isfile(de) else "")


def tech(q):
    """Technischer Vergleich der beiden gewählten Dateien."""
    a, b = inspect(q.get("en_path")), inspect(q.get("de_path"))
    return TI.compare(TI.read(a["path"]), TI.read(b["path"]), int(q.get("en_track") or 0), int(q.get("de_track") or 0))


@functools.lru_cache(maxsize=64)
def _origin(path, mtime):
    from . import origin as OG
    return OG.guess(path)


@functools.lru_cache(maxsize=64)
def _better_track(path, rel, mtime):
    return QL.better_track(path, rel)


def better_track(q):
    """Gibt es in der anzupassenden Datei eine deutlich bessere Spur derselben Sprache?"""
    p = inspect(q.get("path"))["path"]
    return _better_track(p, int(q.get("track") or 0), os.path.getmtime(p)) or {}


def origin(q):
    """Vermutete Quelle beider Dateien nach dem Bild: {en, de: dict(source, why)}"""
    out = {}
    for k in ("en", "de"):
        p = inspect(q.get(k + "_path"))["path"]
        src, why = _origin(p, os.path.getmtime(p))
        out[k] = dict(source=src, why=why)
    return out


def _told(fn, *a):
    """Aufruf, dessen Fehlertext für den Benutzer gedacht ist"""
    try:
        return fn(*a)
    except ValueError as e:
        raise Problem(str(e)) from None


def _number(v, lo, hi):
    try:
        x = float(str(v).replace(",", "."))
    except ValueError:
        x = None
    if x is None or not lo <= x <= hi:
        raise Problem(f"Bitte eine Zahl zwischen {lo} und {hi} angeben, nicht „{v}“.")
    return x


def _ref_subs(d, kw, en):
    """Untertitel für die eingefügten Stellen: Spur der Referenz, eigene Datei oder automatisch in mehreren Sprachen"""
    mode = kw.get("subs_mode")
    if mode == "track":
        subs, n = ff.probe(kw.get("video_path") or en["path"])["subs"], str(d.get("subs_track") or "0")
        if not n.isdigit() or int(n) >= len(subs) or not subs[int(n)]["text"]:
            raise Problem("Diese Untertitel lassen sich nicht für die eingefügten Stellen verwenden.")
        kw["subs_track"] = int(n)
    elif mode == "file":
        kw["subs_file"] = _srt(d.get("subs_file"))
    elif mode == "auto":
        kw["subs_langs"] = _codes(d.get("subs_langs"))


def _adj_subs(xs, de_path):
    """Untertitel, die mit angepasst werden: aus der anzupassenden Datei (ohne Pfad) oder eigene Dateien"""
    out, own = [], None
    for x in (xs if isinstance(xs, list) else [])[:AS.MOST]:
        rel, lang, kind = str(x.get("rel") or 0), str(x.get("lang") or ""), str(x.get("kind") or "")
        if not rel.isdigit() or lang and lang not in TR.BY_CODE or kind not in AS.KINDS:
            raise Problem("Diese Untertitel lassen sich nicht übernehmen.")
        if x.get("path"):
            try:
                got = AS.look(x["path"])
            except ValueError as e:
                raise Problem(str(e)) from None
        else:
            own = got = own if own is not None else [dict(path="", rel=s["rel"]) for s in ff.probe(de_path)["subs"] if s["text"] or s["codec"] in SS.IMAGE]
        hit = next((g for g in got if g["rel"] == int(rel)), None)
        if not hit:
            raise Problem("Diese Untertitel lassen sich nicht übernehmen.")
        out.append((hit["path"], int(rel), lang, kind))
    return tuple(dict.fromkeys(out))


def _track_clip(q):
    """Zehn Sekunden einer Tonspur vor dem Start, alle Spuren gleich laut"""
    f = inspect(q.get("path"))
    rel, t = int(q.get("track") or 0), float(q.get("t") or 0)
    if not 0 <= rel < len(f["audio"]) or not 0 <= t <= f["duration"]:
        raise Problem("Diese Stelle gibt es nicht.")
    try:
        return DO.clip(f["path"], rel, t, 10.0, even=True)
    except DO.DoctorError as e:
        raise Problem(str(e)) from None


def adj_look(path):
    try:
        got = AS.look(path)
    except ValueError as e:
        raise Problem(str(e)) from None
    return dict(items=got, beside=[dict(path=p, name=os.path.basename(p)) for p in AS.beside(got[0]["path"])])


def _srt(path):
    p = os.path.abspath(os.path.expanduser(str(path or "")))
    if not path or not os.path.isfile(p) or not p.lower().endswith(".srt"):
        raise Problem("Die Untertitel-Datei gibt es nicht, oder sie ist keine SRT-Datei.")
    return p


def _codes(text):
    """Sprachkürzel mit Komma, geprüft"""
    out = tuple(x for x in str(text or "").replace(" ", "").lower().split(",") if x)
    bad = [x for x in out if x not in TR.BY_CODE]
    if bad:
        raise Problem(f"Diese Sprachkürzel kennt DubSplice nicht: {', '.join(bad)}. Beispiel: de,en")
    return out


def make_job(d, keep=True):
    """Auftrag aus den Angaben des Browsers. keep: Einstellungen für das nächste Mal merken."""
    kw = {}
    for k, allowed in CHOICES.items():
        if k in d:
            if d[k] not in allowed:
                raise Problem(f"Ungültige Einstellung: {k}")
            kw[k] = d[k]
    for k, (lo, hi) in NUMBERS.items():
        if k in d:
            kw[k] = _number(d[k], lo, hi)
    fm = kw.get("fmt")
    if kw.get("bitrate") and kw["bitrate"] not in (O.FORMATS.get(fm, {}).get("choices") or ()):
        kw["bitrate"] = ""              # passt nicht zum gewählten Format
    for k in SWITCHES:
        if k in d:
            kw[k] = bool(d[k])
    en, de = inspect(d.get("en_path")), inspect(d.get("de_path"))
    try:
        te, td = int(d.get("en_track") or 0), int(d.get("de_track") or 0)
    except (TypeError, ValueError):
        raise Problem("Ungültige Tonspur.") from None
    if not (0 <= te < len(en["audio"]) and 0 <= td < len(de["audio"])):
        raise Problem("Diese Tonspur gibt es nicht.")
    if os.path.normcase(en["path"]) == os.path.normcase(de["path"]) and te == td:
        raise Problem("Referenz und anzupassende Fassung sind dieselbe Tonspur.")
    if d.get("de2_path"):
        d2 = inspect(d["de2_path"])
        t2 = int(d.get("de2_track") or 0)
        if not 0 <= t2 < len(d2["audio"]):
            raise Problem("Diese Tonspur gibt es nicht.")
        if (os.path.normcase(d2["path"]), t2) in ((os.path.normcase(de["path"]), td), (os.path.normcase(en["path"]), te)):
            raise Problem("Die zweite Fassung ist dieselbe Tonspur wie eine der anderen.")
        kw["de2_path"], kw["de2_track"] = d2["path"], t2
        more = []
        for x in (d.get("de_more") or [])[:6]:
            m = inspect(x.get("path"))
            t = int(x.get("track") or 0)
            if not 0 <= t < len(m["audio"]) or (os.path.normcase(m["path"]), t) in [(os.path.normcase(p), k) for p, k in [(de["path"], td), (en["path"], te), (d2["path"], t2), *more]]:
                raise Problem(f"Diese weitere Fassung ist schon dabei oder hat diese Tonspur nicht: {m['name']}")
            more.append((m["path"], t))
        kw["de_more"] = tuple(more)
    out = os.path.abspath(os.path.expanduser(str(d.get("out_dir") or en["dir"])))
    if not os.path.isdir(out):
        raise Problem("Den Zielordner gibt es nicht.")
    name = str(d.get("out_name") or "")
    if name.strip() and not safe_name(name):
        raise Problem("Der Dateiname ist ungültig.")
    if kw.get("mux_mkv", True) and not en["video"]:
        kw["mux_mkv"] = False           # Referenz ist nur eine Tonspur
    if d.get("tracks") and kw.get("mux_mkv", True):
        try:
            kw["tracks"] = O.clean_tracks(d["tracks"], ff.probe(en["path"]))
        except (ValueError, TypeError, AttributeError) as e:
            raise Problem(f"Spuren der neuen Datei: {e}") from None
    if d.get("project_file"):
        p = project(d["project_file"])
        if [os.path.normcase(p[k]) for k in ("en_path", "de_path")] != [os.path.normcase(x["path"]) for x in (en, de)] or \
                (p["en_track"], p["de_track"]) != (te, td):
            raise Problem("Das Projekt gehört zu anderen Dateien oder Tonspuren. Wähle es neu oder starte ohne Projekt.")
        kw["project_file"] = p["path"]
    kw["keep_langs"] = ",".join(_codes(d.get("keep_langs")))
    if d.get("video_path"):
        v = inspect(d["video_path"], sound=False)
        if not v["video"]:
            raise Problem("Die Datei für das Bild hat kein Bild.")
        if en["duration"] and abs(v["duration"] - en["duration"]) > 2:
            raise Problem("Die Datei für das Bild muss genauso lang sein wie die Referenz, sonst passt der Ton nicht dazu.")
        kw["video_path"] = v["path"]
    for k in ("track_title", "mkv_title"):
        kw[k] = str(d.get(k) or "").strip()[:200]
    kw["mkv_ids"] = _ids(d.get("mkv_ids"))
    kw["deepl_key"] = _translator()
    _ref_subs(d, kw, en)
    if d.get("aspect"):
        try:
            AP.value(d["aspect"])
        except ValueError as e:
            raise Problem(str(e)) from None
        kw["aspect"] = str(d["aspect"])
    kw["adj_subs_more"] = _adj_subs(d.get("adj_more"), de["path"])
    if d.get("adj_srt"):
        kw["adj_subs_mode"], kw["adj_subs_file"] = "file", _srt(d["adj_srt"])
    elif str(d.get("adj_subs") or "") != "":
        n = int(d["adj_subs"])
        subs = ff.probe(de["path"])["subs"]
        if not 0 <= n < len(subs) or not (subs[n]["text"] or subs[n]["codec"] in SS.IMAGE):
            raise Problem("Diese Untertitel lassen sich nicht übernehmen.")
        kw["adj_subs_mode"], kw["adj_subs_track"] = "track", n
    if d.get("shift_ms"):
        try:
            kw["shift_ms"] = float(d["shift_ms"])
        except (TypeError, ValueError):
            raise Problem("Der Versatz muss eine Zahl sein.") from None
        if not abs(kw["shift_ms"]) <= 2000:
            raise Problem("Der Versatz der ganzen Spur darf höchstens 2000 ms betragen.")
    xs = [int(x) for x in d.get("extra_tracks") or [] if str(x).isdigit()]
    if any(not 0 <= x < len(de["audio"]) for x in xs):
        raise Problem("Diese Tonspur gibt es nicht.")
    kw["extra_tracks"] = tuple(dict.fromkeys(x for x in xs if x != td))
    if d.get("channel_map"):
        kw["channel_map"] = str(d["channel_map"])
        try:
            channel_filter(kw["channel_map"], ff.probe(de["path"])["audio"][td])
        except ValueError as e:
            raise Problem(str(e)) from None
    data = _read_json(_data_file("browser_einstellungen.json"))
    if d.get("release") is not None:
        try:
            kw["release"] = RL.check(d["release"])
        except (ValueError, AttributeError) as e:
            raise Problem(str(e)) from None
        data["release"] = {k: kw["release"][k] for k in ("group", "template")}
    data["release_on"] = d.get("release") is not None
    data.update({k: kw[k] for k in KEEP if k in kw and k in d}, last_dir=en["dir"])
    if data.get("subs_mode") in ("track", "file"):
        data["subs_mode"] = "none"              # gilt nur für diesen Film
    if "mux_mkv" in d:
        data["mux_mkv"] = bool(d["mux_mkv"])
    if keep and os.path.normcase(en["dir"]) != os.path.normcase(_data_file("Beispiel")):        # der Beispielfilm soll keine Vorlieben ändern
        _change(**{k: v for k, v in data.items() if (k in KEEP or k in ("last_dir", "release", "release_on")) and not (k == "cutter" and d.get("project_file"))})          # ein geöffnetes Projekt ändert den gewohnten Weg nicht
    job = Job(en_path=en["path"], en_track=te, de_path=de["path"], de_track=td, out_dir=out, out_name=name, **kw)
    if d.get("clip") is not None:
        if not en["video"]:
            raise Problem("Für einen Testclip braucht die Referenz ein Bild.")
        try:
            at = CL.parse(d["clip"])
        except ValueError as e:
            raise Problem(str(e)) from None
        if at is not None and en["duration"] and at >= en["duration"] - 1:
            raise Problem(f"Der Film ist nur {ff.fmt_time(en['duration'], ms=False)} lang. Bitte eine frühere Stelle wählen.")
        job = CL.make(job, safe_name(name) or default_name(job.en_path, job.adj_lang, job.de_path), at)
    return job


def _profiles():
    """Profile mit Werten, die diese Oberfläche kennt (andere, etwa freie dB-Werte aus der Kommandozeile, bleiben weg)."""
    return {n: {k: x for k, x in v.items() if k not in CHOICES or x in CHOICES[k]} for n, v in ST.offers().items()}


def _profile_save(q):
    try:
        name = ST.save_profile(q.get("name"), q.get("values") or {})
    except (ValueError, AttributeError) as e:
        raise Problem(str(e)) from None
    return dict(name=name, profiles=_profiles())


def _profile_drop(q):
    ST.drop_profile(q.get("name"))
    return dict(profiles=_profiles())


def _profile_import(q):
    try:
        names = ST.import_profiles(q.get("data"))
    except (ValueError, AttributeError) as e:
        raise Problem(str(e)) from None
    return dict(names=names, profiles=_profiles())


SETTINGS = "browser_einstellungen.json"
_SAVING = threading.RLock()


def _change(**new):
    """Einzelne Einstellungen ändern. Lesen und Schreiben gehören zusammen, sonst geht bei zwei schnellen Klicks einer verloren."""
    with _SAVING:
        p = _data_file(SETTINGS)
        _write_json(p, dict(_read_json(p), **new))


def _keys():
    """Schlüssel für DeepL (Übersetzung) und TMDB (Namenssuche). Sie bleiben auf diesem Rechner, auch der Browser bekommt sie nie zurück."""
    d = _read_json(_data_file("browser_einstellungen.json")).get("keys")
    if d is None:                   # noch nie gespeichert: was im früheren Programmfenster eingetragen war, gilt weiter
        old = _read_json(_data_file("einstellungen.json"))
        d = {"deepl": old.get("deepl_key"), "tmdb": old.get("tmdb_key")}
    return {k: v for k, v in d.items() if k in ("deepl", "deepseek", "tmdb", "report") and isinstance(v, str) and v} if isinstance(d, dict) else {}


def _translator():
    """Schlüssel des Dienstes, der übersetzt: der gewählte, sonst der einzige vorhandene. Leer: auf dem eigenen Rechner"""
    k, want = _keys(), _read_json(_data_file("browser_einstellungen.json")).get("translate_with")
    if k.get("deepseek") and (want == "deepseek" or not k.get("deepl")):
        return TR.DEEPSEEK + k["deepseek"]
    return k.get("deepl", "")


def _translates():
    """Name des Dienstes für die Anzeige, "" für den eigenen Rechner"""
    t = _translator()
    return "deepseek" if t.startswith(TR.DEEPSEEK) else "deepl" if t else ""


def _translate_with(q):
    if q.get("kind") not in _keys() or q.get("kind") not in ("deepl", "deepseek"):
        raise Problem("Es ist kein Schlüssel gespeichert.")
    _change(translate_with=q["kind"])
    return dict(translates=_translates())


def _keys_save(q):
    k, v = q.get("kind"), str(q.get("value") or "").strip()
    if k not in ("deepl", "deepseek", "tmdb", "report"):
        raise Problem("Unbekannter Schlüssel.")
    if k == "report" and v:
        try:
            SEND.parse(v)
        except SEND.SendError as e:
            raise Problem(str(e)) from None
    _change(keys={x: y for x, y in {**_keys(), k: v}.items() if y}, **({"translate_with": k} if v and k in ("deepl", "deepseek") else {}))         # wer einen Dienst einträgt, will ihn nutzen
    return dict(keys=sorted(_keys()), translates=_translates())


def _report_send(s, q):
    """Den zuletzt gezeigten Bericht an den Empfänger des Zugangscodes schicken"""
    data = getattr(s.queue, "to_send", None)
    if not data:
        raise Problem("Sieh dir den Bericht zuerst an.")
    try:
        r = SEND.send(_keys().get("report", ""), data, q.get("note"), q.get("who"), "Stelle" if q.get("spot") else "Bericht")
    except SEND.SendError as e:
        raise Problem(str(e)) from None
    s.queue.to_send = None
    _change(report_who=str(q.get("who") or "")[:60])
    return r


def _wish(q):
    """Wunsch an den Empfänger des Zugangscodes schicken"""
    try:
        r = SEND.wish(_keys().get("report", ""), q.get("title"), q.get("text"), q.get("who"))
    except SEND.SendError as e:
        raise Problem(str(e)) from None
    _change(report_who=str(q.get("who") or "")[:60])
    return r


def _report_look(s, q):
    """Bericht zum Senden zusammenstellen und zeigen, was darin steht. Mit id und t: nur eine Stelle eines fertigen Films"""
    if q.get("id"):
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("stelle.json", json.dumps(_spot(q), ensure_ascii=False, indent=1))
        data = out.getvalue()
    else:
        data = s.queue.bugreport(q.get("job"))
    try:
        s.queue.to_send, left = SEND.shrink(data)
    except SEND.SendError as e:
        raise Problem(str(e)) from None
    return dict(files=SEND.contents(s.queue.to_send), left=left, who=_read_json(_data_file("browser_einstellungen.json")).get("report_who") or "")


def _film_facts(q):
    """Hinweise zu Originalsprache und Laufzeit. Gefragt wird im Netz nur, wenn der Nutzer das Nachschlagen eingeschaltet hat."""
    en, de = (ff.probe(inspect(q.get(k))["path"]) for k in ("en_path", "de_path"))
    on = bool(_read_json(_data_file("browser_einstellungen.json")).get("titles_auto"))
    if not on and not IM.ready():
        return dict(film=None, notes=[])
    try:
        x = FF.about(en["path"], de["path"], en["duration"], _keys().get("tmdb", ""), on)
    except (OSError, ValueError, KeyError) as e:
        ff.dbg(f"[Filmdaten] {type(e).__name__}: {e}")
        x = None
    title, year = (x["title"], x["year"]) if x else TT.clean(en["path"], de["path"])
    return dict(guess=dict(title=title, year=year), film=dict(x, language=TR.lang_name(x["lang"]) if x.get("lang") in TR.BY_CODE else "") if x else None, notes=FF.notes(x, en, de, int(q.get("en_track") or 0), q.get("ref_lang") or "en") if x else [])


def _key_test(kind):
    """Funktioniert der gespeicherte Schlüssel? Fragt den Dienst einmal, ohne etwas zu suchen oder zu übersetzen. -> dict(ok, text)"""
    import urllib.error
    key = _keys().get(kind)
    if kind not in ("deepl", "deepseek", "tmdb", "report") or not key:
        raise Problem("Es ist kein Schlüssel gespeichert.")
    if kind == "report":
        try:
            SEND.test(key)
            return dict(ok=True, text="Der Empfänger ist zu erreichen.")
        except SEND.SendError as e:
            return dict(ok=False, text=str(e))
    name = {"deepl": "DeepL", "deepseek": "DeepSeek", "tmdb": "TMDB"}[kind]
    try:
        if kind == "tmdb":
            N._tmdb(key, "/configuration")
            return dict(ok=True, text="Der Schlüssel funktioniert.")
        if kind == "deepseek":
            u = N._get_json("https://api.deepseek.com/user/balance", {"Authorization": f"Bearer {key}"})
            return dict(ok=bool(u.get("is_available")), text="Der Schlüssel funktioniert." if u.get("is_available") else "Der Schlüssel stimmt, aber das Guthaben bei DeepSeek ist aufgebraucht.")
        u = N._get_json(f"https://api{'-free' if key.endswith(':fx') else ''}.deepl.com/v2/usage", {"Authorization": f"DeepL-Auth-Key {key}"})
        left = max(0, int(u.get("character_limit") or 0) - int(u.get("character_count") or 0))
        free = f"{left:,}".replace(",", ".")
        return dict(ok=True, text=f"Der Schlüssel funktioniert, diesen Monat sind noch {free} Zeichen frei." if u.get("character_limit") else "Der Schlüssel funktioniert.")
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            return dict(ok=False, text=f"{name} lehnt diesen Schlüssel ab. Prüfe, ob er vollständig kopiert ist.")
        return dict(ok=False, text=f"{name} antwortet gerade nicht richtig (Fehler {e.code}). Versuche es später noch einmal.")
    except (OSError, ValueError):
        return dict(ok=False, text=f"{name} ist gerade nicht erreichbar. Der Schlüssel bleibt gespeichert.")


def _update():
    from . import update as UP
    try:
        u = UP.check()
    except Exception as e:      # noqa: BLE001
        ff.dbg(f"[Update] {e}")
        raise Problem("Die Projektseite ist gerade nicht erreichbar.") from None
    return {k: v for k, v in u.items() if k != "build"}


def _update_due(now=None):
    """Einmal in der Woche von selbst nach einer neuen Version sehen, nur wenn eingeschaltet. Merkt sich das Ergebnis für den Punkt an „Einstellungen“"""
    p, now = _data_file("browser_einstellungen.json"), now or time.time()
    d = _read_json(p)
    if not d.get("update_auto") or now - float(d.get("update_time") or 0) < 7 * 86400:
        return False
    try:
        new = bool(_update()["new"])
    except Problem:
        return False
    _change(update_time=now, update_new=new)
    return True


def _update_auto(q):
    _change(update_auto=bool(q.get("on")), update_time=0, update_new=False)
    _update_due()
    return dict(new=bool(_read_json(_data_file(SETTINGS)).get("update_new")))


def _tell_rules(q):
    """Wofür und wann Nachrichten aufs Handy kommen"""
    quiet = _hours([q.get("from"), q.get("to")]) if q.get("quiet") else None
    if q.get("quiet") and quiet is None:
        raise Problem("Gib zwei verschiedene volle Stunden an, zum Beispiel 23 und 7.")
    _change(tell=dict({k: bool(q.get(k)) for k in ST.TELL}, quiet=list(quiet) if quiet else None))
    return ST.tell_rules()


def _news_seen():
    _change(news_seen=time.time())


def _news(saved):
    """Was ist neu? Alles seit dem letzten Mal, beim allerersten Start nichts"""
    from . import update as UP
    xs, seen = UP.news(), saved.get("news_seen")
    if seen is None and not ST.history():
        _news_seen()
        seen = time.time()
    return dict(all=xs[:8], new=[x for x in xs if x["time"] > seen] if seen is not None else xs[:1])


def _setup(q=None):
    from . import firstsetup as FS
    try:
        return FS.now() if q is None else FS.save(q)
    except ValueError as e:
        raise Problem(str(e)) from None


def _home():
    from . import firstsetup as FS
    return FS.home()


def _restart(srv):
    """Neue Version einspielen: Das neue Programm wartet daneben, dieses beendet sich"""
    from . import update as UP
    if srv.queue.busy():
        raise Problem("Es läuft noch ein Auftrag.")
    try:
        UP.hand_over()
    except (RuntimeError, OSError) as e:
        raise Problem(str(e)) from None
    _quit(srv, {})


def _ids(v):
    """Kennungen (IMDb, TMDB, TVDB) aus der Namenssuche, geprüft"""
    out = []
    for x in v if isinstance(v, list) else []:
        if isinstance(x, (list, tuple)) and len(x) == 2 and x[0] in ("IMDB", "TMDB", "TVDB") and re.fullmatch(r"[a-z0-9/]{1,30}", str(x[1])):
            out.append((x[0], str(x[1])))
    return tuple(out)


def config():
    saved = _read_json(_data_file("browser_einstellungen.json"))
    dflt = {f.name: f.default for f in dataclasses.fields(Job)}
    st = {k: saved.get(k, dflt[k]) for k in KEEP}
    for k, allowed in CHOICES.items():
        if st[k] not in allowed:
            st[k] = dflt[k]
    for k, (lo, hi) in NUMBERS.items():
        if not isinstance(st[k], (int, float)) or not lo <= st[k] <= hi:
            st[k] = dflt[k]
    try:
        ff.check_tools()
        problem = None
    except RuntimeError as e:
        problem = str(e)
    from . import gputest as GT, rightclick as RC
    return dict(cutters=[[k, v[0]] for k, v in SD.PROGRAMS.items()], version=VERSION, translates=_translates(), gpu_test=GT.possible(), rightclick=RC.state() if RC.possible() else None, usual={k: dflt[k] for k in KEEP}, settings=st, last_dir=saved.get("last_dir", ""), formats=O.FORMAT_NAMES, bitrates={k: v.get("choices") or [] for k, v in O.FORMATS.items()}, models=list(SP.MODELS.items()), devices=list(SP.DEVICES.items()), keys=sorted(_keys()),
                langs=[[l[1], l[0]] for l in TR.LANGS], calm=SM.have(), flags=O.FLAG_NAMES, profiles=_profiles(),
                hours=_hours(saved.get("hours")), proof_auto=saved.get("proof_auto", True) is not False, marks=DO.limits(), sync_limits=DO.tolerance(), links=_own_links(), film_info_off=[k for k in saved.get("film_info_off") or [] if k in FILM_INFO], limit=saved.get("limit") or 0, titles=dict(IM.state(), imdb=bool(saved.get("titles_imdb")), auto=bool(saved.get("titles_auto")), poster=bool(saved.get("titles_poster"))), spot=bool(saved.get("spot")), newcomers=bool(saved.get("newcomers")), spot_bad=saved.get("spot_bad") or [], pace=ST.pace(), pace_quick=ST.pace(True), servers=[dict(kind=x["kind"], url=x["url"]) for x in ST.servers()], release=dict(on=bool(saved.get("release_on")), template=RL.TEMPLATE, saved=saved.get("release") or {}, video=RL.VIDEO_SOURCES,
                             audio=RL.AUDIO_SOURCES, dub=RL.DUB_TYPES), problem=problem, get_ffmpeg=GF.offer(), get_cuda=GG.offer(), news=_news(saved), update_note=UPDATE_NOTE[0], fresh=not ST.history(), home=_home(), tell=ST.tell_rules(), mains=bool(saved.get("mains")), update_auto=bool(saved.get("update_auto")), update_new=bool(saved.get("update_new")), tidy_template=saved.get("tidy_template") or "", report_who=saved.get("report_who") or "")


# ---------------------------------------------------------------------------- Server
class Handler(BaseHTTPRequestHandler):
    server_version, sys_version = "DubSplice", ""
    protocol_version = "HTTP/1.1"
    timeout = 60

    def log_message(self, *a):
        pass

    _left = 0                       # so viele Bytes der Anfrage sind noch ungelesen

    def _drain(self):
        """Den Rest der Anfrage lesen, bevor die Verbindung zugeht. Windows bricht sie sonst ab, und statt der Ablehnung kommt beim Anfragenden ein Verbindungsfehler an"""
        n, self._left = self._left, 0
        if not 0 < n <= 1 << 18:
            return
        try:
            self.connection.settimeout(2)
            self.rfile.read(n)
        except OSError:
            pass

    def _send(self, code, body, ctype="application/json"):
        if not isinstance(body, bytes):
            body = json.dumps(body, ensure_ascii=False, default=float).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype + ("; charset=utf-8" if ctype.startswith(("text/", "application/")) else ""))
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'self'; style-src 'self'; "
                         "img-src 'self' blob:; media-src blob:; connect-src 'self'; form-action 'none'; "
                         "base-uri 'none'; frame-ancestors 'none'")
        if code >= 400:
            self._drain()
            self.close_connection = True
            self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)

    def _stream(self, parts, ctype):
        """Nach und nach senden, das Ende ist das Ende der Verbindung"""
        self.close_connection = True
        self.send_response(200)
        for k, v in (("Content-Type", ctype), ("Cache-Control", "no-store"), ("X-Content-Type-Options", "nosniff"), ("Connection", "close")):
            self.send_header(k, v)
        self.end_headers()
        try:
            for x in parts:
                self.wfile.write(x)
        finally:
            parts.close()

    def _handle(self, method):
        srv = self.server
        length = self.headers.get("Content-Length") or ""
        self._left = int(length) if method == "POST" and length.isdigit() else 0
        u = urlsplit(self.path)
        host = self.headers.get("Host", "").lower()
        if host not in [f"{x}:{srv.server_port}" for x in srv.names] and re.sub(r":\d+$", "", host) not in srv.known_as:
            return self._send(403, dict(error="Unbekannte Adresse."))
        if method == "GET" and u.path in STATIC:
            name, ctype = STATIC[u.path]
            with open(os.path.join(WEB, name), "rb") as f:
                return self._send(200, f.read(), ctype)
        if not u.path.startswith("/api/"):
            return self._send(404, dict(error="Nicht gefunden."))
        key = self.headers.get("X-DubSplice", "").encode("utf-8", "replace")
        if not hmac.compare_digest(key, srv.key.encode()):
            return self._send(403, dict(error="Kein Zugriff. Bitte DubSplice über die Startdatei öffnen."))
        srv.asked = time.monotonic()
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        fn = ROUTES.get((method, u.path[5:]))
        if fn is None:
            return self._send(404, dict(error="Nicht gefunden."))
        try:
            if method == "POST":
                n = int(self.headers.get("Content-Length") or 0)
                if not 0 <= n <= 1 << 18:
                    return self._send(413, dict(error="Anfrage zu groß."))
                self._left = 0
                q = json.loads(self.rfile.read(n) or b"{}")
                if not isinstance(q, dict):
                    raise ValueError
            r = fn(srv, q)
        except Problem as e:
            return self._send(400, dict(error=str(e)))
        except (ValueError, KeyError, TypeError):
            return self._send(400, dict(error="Ungültige Anfrage."))
        except Exception as e:      # noqa: BLE001
            srv.queue.say(f"FEHLER: {e}\n{traceback.format_exc()}")
            return self._send(500, dict(error=f"Unerwarteter Fehler: {ff.anon(str(e))[:300]}"))
        if isinstance(r, tuple) and not isinstance(r[0], (bytes, str, dict, list)):
            return self._stream(*r)
        if isinstance(r, tuple):
            return self._send(200, r[0], r[1])
        return self._send(200, r if r is not None else dict(ok=True))

    def _guard(self, method):
        try:
            self._handle(method)
        except (BrokenPipeError, ConnectionResetError):     # Tab geschlossen
            self.close_connection = True

    def do_GET(self):
        self._guard("GET")

    def do_POST(self):
        if getattr(self.server, "queue", None):
            self.server.queue.touched = time.time()
        self._guard("POST")


def _open(srv, q):
    j = srv.queue.get(q["job"])
    if j["status"] != "fertig":
        raise Problem("Der Auftrag ist noch nicht fertig.")
    what = q["what"]
    if what == "report":
        return open_path(_in_english(j["_report"]) if q.get("english") else j["_report"])
    open_path(j["_output"], reveal=what == "folder")


def _flow(srv, q):
    """Abläufe: what = save, drop, run (files oder folder), watch, unwatch"""
    what = q.get("what")
    try:
        if what == "save":
            FW.save(q)
        elif what == "drop":
            FW.drop(str(q.get("id")))
        elif what == "watch":
            FW.watch(q.get("folder"), str(q.get("id")))
        elif what == "unwatch":
            FW.unwatch(str(q.get("folder")))
        elif what == "run":
            files = [os.path.abspath(p) for p in q.get("files") or []] or TSO.find(q.get("folder"))
            if not files:
                raise Problem("Hier liegen keine Filme.")
            srv.queue.flow_start(str(q.get("id")), files)
        return _flows()
    except ValueError as e:
        raise Problem(str(e)) from None


def _flows():
    return dict(flows=FW.listed(), steps=FW.steps(), watched=[dict(folder=w["folder"], flow=w["flow"]) for w in FW.watched()])


def _cover_find(q):
    """Film und Plakate zu einer Datei. Gefragt wird TMDB nur, weil der Nutzer auf „Film suchen“ geklickt hat; hinaus geht nur der Titel"""
    try:
        return FT.cover_find(inspect(q.get("path"), sound=False)["path"], str(q.get("title") or "").strip(), _keys().get("tmdb", ""))
    except ValueError as e:
        raise Problem(str(e)) from None
    except (OSError, KeyError):
        raise Problem("TMDB ist gerade nicht erreichbar.") from None


def _toolundo(q):
    try:
        return dict(n=FT.undo(str(q.get("id"))))
    except ValueError as e:
        raise Problem(str(e)) from None


def _proof():
    return dict(items=[dict(id=x["id"], text=PS.tell(x), bad=PS.bad(x), time=x.get("time")) for x in PS.members()])


def _none_yet():
    raise Problem("Im Prüfsatz ist noch kein Film.")


def _history_open(q):
    e = next((x for x in ST.history() if x["id"] == q.get("id")), None)
    if e is None:
        raise Problem("Diesen Eintrag gibt es nicht mehr.")
    what = q.get("what")
    if what == "report":
        OR.refresh(e)
        RE.pins(e["report"], IS.pins(e["output"]))
        return open_path(_in_english(e["report"]) if q.get("english") else e["report"])
    if what == "list":                      # Prüfliste neben dem Projekt für das Schnittprogramm
        return open_path(os.path.join(os.path.dirname(e["output"]), "Prüfliste.html"))
    open_path(e["output"], reveal=what == "folder")


def _in_english(path):
    """Bericht auf Englisch, daneben gespeichert. Geht das nicht, bleibt es beim deutschen."""
    try:
        return WO.report(path)
    except (OSError, UnicodeError) as x:
        ff.dbg(f"[Bericht] nicht übersetzt: {x}")
        return path


def _brief(e):
    """Genre und Jahr zum Ordnen, nur was schon auf dem Rechner liegt"""
    x = FC.of(e)
    return dict(genres=x["genres"], year=x["year"]) if x else None


def _findings(e):
    """Befunde für die Liste. Die Note selbst ist keine Aufgabe, sie steht schon daneben."""
    # Ältere Befunde nennen die Rubrik „Verbessern“ noch beim alten Namen
    old = [{k: v.replace("„Wenn du möchtest“", "„Verbessern“") if isinstance(v, str) else v for k, v in i.items()} for i in e.get("diag") or []]
    return [dict(i, level=DG.INFO) if re.search(r"bekommt nur \d+ von", i["title"]) else i for i in IS.annotate(e["output"], DG.merge(old))]


@functools.lru_cache(256)
def _in_project(project, stamp):
    """Was beim fertigen Film aus dem Projekt gezeigt wird: (Anpassung und Quelle, Belege)"""
    try:
        with open(project, encoding="utf-8") as f:
            d = json.load(f)
        p = d.get("proof")
        return DO.two_sides((d.get("grade") or {}).get("parts") or {}), dict(share=p["share"], open=p["open"][:200]) if p and p.get("share") is not None else None
    except (OSError, ValueError, AttributeError, TypeError, KeyError):
        return {}, None


def _seen_in(e):
    try:
        return _in_project(e["project"], os.path.getmtime(e["project"])) if e.get("has_project") else ({}, None)
    except OSError:
        return {}, None


def _graded(e):
    return dict(e["grade"], **_seen_in(e)[0]) if e.get("grade") else e.get("grade")


def _season(x):
    """Zu welcher Staffel ein fertiger Film gehört: dict(key, show, season, no, code, title) oder None. Zusammen gehört, was im selben Ordner liegt und gleich heißt"""
    from . import imdb, seriesname as SN
    p = None if x["clip"] or x.get("cutter") else SN.of(x["output"])
    return dict(key="|".join((os.path.normcase(os.path.dirname(x["output"])), imdb.norm(p["title"]), str(p["season"]))), show=p["title"], season=p["season"], no=p["episode"],
                code=SN.code(p), title=p["ep_title"]) if p else None


def _history():
    tips = {}
    for x in TP.pending():
        tips.setdefault(x["film"], []).append(dict(id=x["id"], what=TP.tell(x), reason=x["reason"], places=x["places"]))
    return dict(items=[dict({k: x[k] for k in ("id", "time", "secs", "light", "why", "ref", "adj", "dur", "segs", "there", "has_report", "has_project", "clip",
                                               "project", "editable")}, gone=x.get("gone") or [], cutter=x.get("cutter") or "", long=x["dur"] - CO.seconds(x.get("gone")), name=os.path.basename(x["output"]), label=TT.label(os.path.basename(os.path.dirname(x["output"])).rsplit(" - ", 1)[0] if x.get("cutter") else os.path.basename(x["output"])), before=os.path.basename(SH.before(x["output"]) or "") if x["there"] else "", bytes=x.get("bytes") or 0, path=x["output"], folder=os.path.dirname(x["output"]),
                            season=_season(x), since=x.get("since"), proof=_seen_in(x)[1], grade=_graded(x), tips=tips.get(x["id"], []), hints=x.get("hints") or [], verdict=DG.summary(_findings(x)) if x.get("diag") else "",
                            diag=[dict(level=DG.NAMES[i["level"]], title=i["title"], cause=i["cause"], advice=i["advice"], where=DG.where(i["places"], 12), places=i["places"][:60],
                                       **{k: i[k] for k in ("id", "state", "note")}) for i in _findings(x)],
                            memo=IS.memo(x["output"]) if x["there"] else "", seen=IS.seen(x["output"]) if x["there"] else 0, pins=IS.pins(x["output"]) if x["there"] else [], card=_brief(x), program=x.get("program") or "", changed=[os.path.basename(p) for p in SH.changed(x)] if x["there"] else [],
                            ref_name=TR.lang_name(x["ref_lang"]), adj_name=TR.lang_name(x["adj_lang"])) for x in ST.history()])


def _more_langs(xs, job):
    """Weitere Sprachen für denselben Film: [(Pfad, Spur, Sprache)]"""
    out = []
    for x in xs if isinstance(xs, list) else []:
        f, lang = inspect(x.get("path")), x.get("lang")
        if lang not in TR.BY_CODE or lang in (job.ref_lang, job.adj_lang, *(y[2] for y in out)):
            raise Problem("Jede weitere Sprache darf nur einmal vorkommen und muss eine andere sein als die bisherigen.")
        out.append((f["path"], next((a["rel"] for a in f["audio"] if a["lang"] == lang), 0), lang))
    if out and not (job.mux_mkv and job.keep_orig):
        raise Problem("Für mehrere Sprachen muss der Film als MKV mit dem Originalton geschrieben werden.")
    return out


def _marks(q):
    """Ab wann ist eine Note gut, ab wann schwach?"""
    good, weak = int(_number(q.get("good"), 2, 99)), int(_number(q.get("weak"), 1, 98))
    if weak >= good:
        raise Problem("„Schwach“ muss unter „gut“ liegen.")
    _change(marks=[good, weak])
    return dict(marks=[good, weak])


def _peek(q):
    """Zehn Sekunden aus einem Film, zum Nachsehen eines Suchtreffers"""
    f, rel, t = inspect(q.get("path")), int(q.get("track") or 0), float(q.get("t") or 0)
    if not 0 <= rel < len(f["audio"]) or not 0 <= t <= f["duration"]:
        raise Problem("Diese Stelle gibt es nicht.")
    try:
        return DO.clip(f["path"], rel, max(0.0, t))
    except DO.DoctorError as e:
        raise Problem(str(e)) from None


def _shelf(fn):
    try:
        return fn()
    except ValueError as e:
        raise Problem(str(e)) from None


def _english():
    """Wörter für die englische Oberfläche: feste Texte aus en.json, Befunde aus english.py"""
    with open(os.path.join(WEB, "en.json"), encoding="utf-8") as f:
        return dict(words=json.load(f), rules=[[p, e] for p, e in EN.RULES])


def _sample_drop():
    """Den Beispielfilm samt Ergebnis wieder entfernen, auch aus dem Verlauf"""
    d = _data_file("Beispiel")
    for e in ST.history():
        if os.path.normcase(os.path.dirname(e["output"])) == os.path.normcase(d):
            ST.drop_history(e["id"])
    if os.path.isdir(d):
        ff.remove_tree(d)


def _odd(q):
    """Hinweise vor dem Start, ohne etwas zu merken"""
    job = make_job(q, keep=False)
    notes = SH.odd(job)
    try:
        notes += AD.better(job)
    except (RuntimeError, OSError, ValueError) as e:       # der Bestand ist eine Zugabe
        ff.dbg(f"[Hinweise] {e}")
    return dict(notes=notes)


def _target(q):
    """Vor dem Start: Liegt am Ziel schon etwas unter diesem Namen, und reicht der Platz? -> dict(there: None | "film" | "source", free, need)"""
    from .pipeline import room
    en, de = inspect(q.get("en_path"), sound=False), inspect(q.get("de_path"), sound=False)
    folder, name, on = os.path.abspath(os.path.expanduser(str(q.get("out_dir") or en["dir"]))), safe_name(str(q.get("out_name") or "")), lambda k: q.get(k) == "true"
    if name and on("film_folder"):
        folder = LI.folder_for(folder, name, "film")
    there, p = None, os.path.join(folder, name + "." + ("mp4" if q.get("container") == "mp4" else "mkv"))
    if name and on("mux_mkv") and os.path.isfile(p):
        there = "source" if any(os.path.samefile(p, x["path"]) for x in (en, de)) else "film"
    while not os.path.isdir(folder) and os.path.dirname(folder) != folder:
        folder = os.path.dirname(folder)
    track = lambda f, k: next(iter(ff.probe(f["path"])["audio"][int(q.get(k) or 0):]), None)
    try:
        free = shutil.disk_usage(folder).free
    except OSError:
        free = None
    # Der neue Ton ist selten größer als FLAC in Stereo. Genau gerechnet wird beim Start
    return dict(there=there, free=free, need=room(187_000 * en["duration"], en["duration"], (track(en, "en_track"), track(de, "de_track")), en["path"] if on("mux_mkv") else ""))


def _needed(path):
    return dict(films=[dict(id=e["id"], name=os.path.basename(e["output"]), there=e["there"]) for e in SH.needed_by(inspect(path, sound=False)["path"])])


def _newcomers(q):
    """Schalter (on) oder eine Meldung weglegen (drop). Rückgabe: was noch gemeldet ist"""
    from . import newcomers as NC
    if "on" in q:
        _change(newcomers=bool(q["on"]))
    if q.get("drop"):
        NC.drop(str(q["drop"]))
    return dict(weak=NC.weak())


def _gentle(q):
    """Einstellung merken; sie gilt ab dem nächsten Auftrag."""
    _change(gentle=bool(q.get("on")))


def _cache_clear():
    n = CA.tidy(0)
    return dict(removed=n)


def _server(q):
    """Medienserver speichern, löschen (leere Adresse) oder nur ausprobieren."""
    old = next((x for x in ST.servers() if x["kind"] == q.get("kind")), None)
    if old and not q.get("token") and str(q.get("url") or "").strip():
        q = dict(q, token=old["token"])                 # der Schlüssel wird nie zurück in den Browser geschickt
    try:
        if str(q.get("url") or "").strip():
            c = LI.check_server(q)
            err = LI.notify(c, dict(event="note", program="DubSplice", summary="Testmeldung: Die Verbindung klappt.") if c["kind"] == "ntfy" else LI.facts("Test", "grün", "Verbindungstest", 0))
            if err:
                raise Problem(err)
        ST.save_server(q)
    except ValueError as e:
        raise Problem(str(e)) from None
    return dict(servers=[dict(kind=x["kind"], url=x["url"]) for x in ST.servers()])


def _ear(q):
    """Zusätze beim Abspielen: shift = Ton um ms verschieben, ch = nur ein Kanal."""
    s = float(q.get("shift") or 0)
    if not abs(s) <= 2000:
        raise Problem("Der Versatz darf höchstens 2000 ms betragen.")
    c = str(q.get("ch") or "")
    return dict(shift=s / 1000, even=q.get("even") == "1", ch=int(c) if c.isdigit() else None, length=min(40.0, max(2.0, float(q.get("n") or 10))))


def _bytes(path):
    with open(path, "rb") as f:
        return f.read()


def _side_by_side(left, right):
    """Zwei Mono-WAV als eine Stereo-Datei: links und rechts"""
    import wave
    x = []
    for p in (left, right):
        with wave.open(p) as f:
            sr = f.getframerate()
            x.append(AN.np.frombuffer(f.readframes(f.getnframes()), "<i2"))
    n = min(len(y) for y in x)
    out = io.BytesIO()
    with wave.open(out, "wb") as f:
        f.setnchannels(2)
        f.setsampwidth(2)
        f.setframerate(sr)
        f.writeframes(AN.np.stack([y[:n] for y in x], 1).tobytes())
    return out.getvalue()


class Aside(ff.Cancelled):
    """Die Kontrolle wurde beiseitegelegt. path: Projekt mit dem Stand"""


def _chapters(text, dur):
    """Eigene Kapitel aus Zeilen wie „0:12:30 Die Flucht“: [(Zeit, Name)]"""
    out = []
    for n, x in enumerate(str(text or "").splitlines(), 1):
        x = x.strip()
        if not x:
            continue
        m = re.match(r"(\d+(?::\d{1,2}){1,2}(?:[.,]\d+)?)(?![:\d])\s*(.*)", x)
        t = sum(float(p.replace(",", ".")) * 60 ** k for k, p in enumerate(reversed(m[1].split(":")))) if m else -1
        if not 0 <= t < dur:
            raise Problem(f"Kapitel, Zeile {n}: Bitte Zeit und Name angeben, zum Beispiel 0:12:30 Die Flucht.")
        out.append((t, m[2].strip()[:120] or f"Kapitel {len(out) + 1}"))
    return sorted(out)


def _notes(notes):
    """Notizen aus der Kontrolle prüfen: [dict(t, text)]"""
    return [dict(t=round(float(n["t"]), 1), text=n["text"].strip()[:500]) for n in (notes if isinstance(notes, list) else [])[:300]
            if isinstance(n, dict) and isinstance(n.get("t"), (int, float)) and isinstance(n.get("text"), str) and n["text"].strip()]


def _answers(said):
    """Antworten aus der Kontrolle prüfen: [[Schlüssel, dict(kind, t, title, …)]]"""
    out = []
    for x in said if isinstance(said, list) else []:
        if isinstance(x, list) and len(x) == 2 and isinstance(x[0], str) and isinstance(x[1], dict) and x[1].get("kind") in ("ok", "en", "de", "calm", "sil", "anchor", "check", "part", "moved"):
            out.append([x[0][:80], {k: v for k, v in x[1].items() if k in ("kind", "t", "title", "a", "b", "was") and (isinstance(v, (int, float)) or isinstance(v, str) and len(v) < 300)}])
    return out[:500]


def _picture(q):
    e, d = _past(q), _read_json(_data_file("browser_einstellungen.json"))
    with _stills:
        x = PO.picture(e, _keys().get("tmdb", ""), bool(d.get("titles_poster")), bool(d.get("titles_auto")))
    if not x:
        raise Problem("Zu diesem Film gibt es kein Bild.")
    return x


def _film_entry(q):
    """Film aus dem Verlauf (id), aus dem Bestand (path) oder gerade unter „Neuer Film“ gewählt (path, cover=1)"""
    if q.get("id"):
        return _past(q)
    if q.get("cover") == "1":
        i = inspect(q.get("path"))
        return dict(output=i["path"], dur=i["duration"])
    x = SO.film(str(q.get("path") or ""))
    if not x or not os.path.isfile(x["path"]):
        raise Problem("Zu diesem Film gibt es kein Bild.")
    return dict(output=x["path"], dur=x["dur"])


def _film_ask():
    d = _read_json(_data_file("browser_einstellungen.json"))
    return _keys().get("tmdb", ""), bool(d.get("titles_poster")), bool(d.get("titles_auto"))


def _film_picture(q):
    """Bild zu einem Film. Unter „Neuer Film“ nur ein echtes Cover, kein Standbild."""
    with _stills:
        got = PO.picture(_film_entry(q), *_film_ask(), q.get("cover") != "1")
    if not got:
        raise Problem("Zu diesem Film gibt es kein Bild.")
    return got


def _film_card(q):
    """Kurzinfos zu einem Film: Regie, Darsteller, Genre, Inhalt"""
    key, poster, auto = _film_ask()
    return dict(card=FC.of(_film_entry(q), key, poster or auto, auto))


def _film_posters(q):
    """Alle Plakate zur Auswahl"""
    key, poster, auto = _film_ask()
    x = FC.of(_film_entry(q), key, poster or auto, auto)
    if not key or not x:
        raise Problem("Zu diesem Film sind bei TMDB keine Plakate zu finden. Dafür braucht es den TMDB-Schlüssel und einen erkannten Film.")
    try:
        return dict(posters=FC.posters(x["tmdb"], key))
    except (OSError, ValueError, KeyError):
        raise Problem("TMDB ist gerade nicht erreichbar.") from None


def _film_poster(q, choose=False):
    try:
        return FC.choose(_film_entry(q)["output"], q.get("path")) if choose else FC.thumb(q.get("path"))
    except (OSError, ValueError) as e:
        raise Problem(str(e) if isinstance(e, ValueError) else "TMDB ist gerade nicht erreichbar.") from None


def _film_pages(q):
    key, poster, auto = _film_ask()
    e = _film_entry(q)
    out = PO.pages(e, key, poster or auto, auto, _own_links())
    if "imdb" not in out:                       # über den Titel bei TMDB gefunden: dort steht auch die IMDb-Nummer
        c = FC.of(e, key, poster or auto, auto)
        if c and c.get("imdb"):
            out["imdb"] = f"https://www.imdb.com/title/{c['imdb']}/"
    return out


def _own_links():
    try:
        return PO.check_links(_read_json(_data_file("browser_einstellungen.json")).get("links") or [])
    except ValueError:
        return []


def _tolerance(q):
    """Ab wann der Dub Doctor einen Versatz meldet: [zu früh ab ms, zu spät ab ms]"""
    a, b = (int(_number(q.get(k), 10, 500)) for k in ("early", "late"))
    _change(sync_limits=[a, b])
    return dict(sync_limits=[a, b])


FILM_INFO = ("grade", "facts", "data", "dubs", "cuts", "discs", "own")         # was bei einem Film stehen kann: Angaben und die Gruppen der Links


def _film_info(q):
    """Merken, was der Benutzer bei den Filmen nicht sehen will"""
    off = [k for k in FILM_INFO if k in (q.get("off") if isinstance(q.get("off"), list) else [])]
    _change(film_info_off=off)
    return dict(off=off)


# Was man sich in der Oberfläche einrichtet. Der Browser merkt es sich je Adresse, hier gilt es in jedem Browser und auf jedem Port
LOOK_LOCK = threading.Lock()
LOOK = ("keys", "lanes", "nobar", "split", "novu", "editorplay", "captions", "review", "theme", "look", "ui", "view", "past", "favtools", "trackorder", "dots", "tidy")


def _look(q=None):
    """Eigene Tasten und Ansicht. q: {Name: Text oder null}, null heißt gelöscht und bleibt gemerkt, sonst brächte ein anderer Browser das Alte zurück"""
    with LOOK_LOCK:
        have = _read_json(_data_file("browser_einstellungen.json")).get("look")
        have = {k: v for k, v in have.items() if k in LOOK and (v is None or isinstance(v, str))} if isinstance(have, dict) else {}
        if q is None:
            return dict(look=have)
        for k, v in q.items():
            if k not in LOOK or not (v is None or isinstance(v, str) and len(v) <= 20000):
                raise Problem("Diese Einstellung gibt es nicht.")
            have[k] = v
        _change(look=have)
        return dict(look=have)


def _links(q):
    """Eigene Links zu Filmseiten speichern"""
    try:
        rows = PO.check_links(q.get("links"))
    except ValueError as e:
        raise Problem(str(e)) from None
    _change(links=rows)
    return dict(links=rows)


def _adopt(q):
    d = os.path.abspath(os.path.expanduser(str(q.get("folder") or "")))
    if not q.get("folder") or not os.path.isdir(d):
        raise Problem("Diesen Ordner gibt es nicht.")
    return dict(names=ST.adopt(d))


def _plans(q):
    e = _past(q)
    try:
        return dict(items=PN.listing(e["project"]))
    except PN.PlanError as x:
        raise Problem(str(x)) from None


def _past(q):
    e = next((x for x in ST.history() if x["id"] == q.get("id")), None)
    if e is None or not e["there"]:
        raise Problem("Diese Datei gibt es nicht mehr.")
    return e


def _results_like(q):
    """Andere fertige Ergebnisse aus denselben zwei Dateien: [dict(id, name, time)]"""
    e = _past(q)
    try:
        want = RL2.load(e["project"])["job"]
    except RL2.ResultError as x:
        raise Problem(str(x)) from None
    base, out = lambda p: os.path.basename(str(p).replace("\\", "/")), []
    for x in ST.history():
        if x["id"] == e["id"] or not x["there"] or not x["has_project"]:
            continue
        try:
            job = RL2.load(x["project"])["job"]
        except RL2.ResultError:
            continue
        if all(base(job.get(k)) == base(want.get(k)) for k in ("en_path", "de_path")):
            out.append(dict(id=x["id"], name=os.path.basename(x["output"]), time=x.get("time")))
    return dict(items=out[:20])


def _result_diff(q):
    """Zwei Ergebnisse desselben Films, id: dieses, other: das andere. Als vorher gilt das ältere"""
    a, b = _past(dict(id=q.get("other"))), _past(q)
    if (a.get("time") or 0) > (b.get("time") or 0):
        a, b = b, a
    try:
        r = RL2.compare(a["project"], b["project"])
    except RL2.ResultError as x:
        raise Problem(str(x)) from None
    return dict(r, rows=[dict(x, text=RL2.told(x, r["ref"], r["adj"])) for x in r["rows"]], old=a["id"], new=b["id"], text=RL2.compare_text(r).split("\n")[0], full=RL2.compare_text(r))


def _gap_look(q):
    """Untertitel für Originalstellen durchsehen (id oder path), mit out und cues verbessert speichern"""
    film = _past(q)["output"] if q.get("id") else inspect(q.get("path"))["path"]
    try:
        return dict(lines=GS.save(film, q.get("out"), q["cues"])) if q.get("cues") else GS.look(film)
    except (ValueError, KeyError, TypeError, OSError) as x:
        raise Problem(str(x) if isinstance(x, ValueError) else "Das ließ sich nicht speichern.") from None


def _times(q):
    """Zuordnung eines fertigen Films ohne Namen, Ordner und Ton. whole=1: das ganze Projekt, ebenso ohne Namen"""
    e = _past(q)
    if not e["has_project"]:
        raise Problem("Zu diesem Film gibt es keine Projektdatei mehr.")
    try:
        return SC.clean(e["project"]) if str(q.get("whole") or "") == "1" else SC.pack(e["project"])
    except SC.ShareError as x:
        raise Problem(str(x)) from None


STILL = threading.Semaphore(2)          # wer schnell über die Leiste fährt, soll nicht zwanzig ffmpeg starten


def _film_still(q):
    """Kleines Bild eines fertigen Films an der Stelle t, für die Zeitleiste"""
    e = _past(q)
    t = _number(q.get("t") or 0, 0, e["dur"] + 1)
    with STILL:
        b = CR.still(e["output"], max(0.0, ST.file_time(e, t)), 240)
    if not b:
        raise Problem("Zu dieser Stelle gibt es kein Bild.")
    return b


def _pins(q):
    """Lesezeichen eines Films setzen"""
    e = _past(q)
    try:
        return dict(pins=IS.pins(e["output"], [dict(t=_number(x.get("t"), 0, e["dur"] + 1), note=x.get("note")) for x in q.get("pins") or []]))
    except (ValueError, TypeError, AttributeError) as x:
        raise Problem(str(x)) from None


def _overview(q):
    """Alle fertigen Filme als eine Seite schreiben und öffnen"""
    try:
        r = OV.write(_data_file("Meine Filme.html"))
    except ValueError as x:
        raise Problem(str(x)) from None
    open_path(_in_english(r["report"]) if q.get("english") else r["report"])
    return dict(films=r["films"], open=r["open"])


def _spot(q):
    """Eine Stelle eines fertigen Films als Zahlen für einen Fehlerbericht"""
    e = _past(q)
    if not e["has_project"]:
        raise Problem("Zu diesem Film gibt es keine Projektdatei mehr.")
    try:
        return SC.spot(e["project"], _number(q.get("t") or 0, 0, e["dur"] + 1) + float(e.get("start") or 0), q.get("note") or "")
    except (SC.ShareError, RuntimeError) as x:
        raise Problem(str(x)) from None


def _take_over(s, q):
    """Ergänzte Fassung an die Stelle der bisherigen setzen"""
    e = _past(q)
    old = SH.before(e["output"])
    used = {os.path.normcase(os.path.abspath(p)) for p in s.queue._used() if p}
    if any(p and os.path.normcase(os.path.abspath(p)) in used for p in (old, e["output"])):
        raise Problem("Ein Auftrag benutzt diese Datei noch.")
    try:
        return dict(name=os.path.basename(SH.take_over(e["id"])))
    except (ValueError, OSError) as x:
        raise Problem(str(x)) from None


def _other_clip(e, t, ear):
    """Dieselbe Stelle in der anderen Fassung, mit ihrem eigenen Bild und Ton"""
    if not e["has_project"]:
        raise Problem("Zu diesem Film gibt es keine Projektdatei mehr.")
    with open(e["project"], encoding="utf-8") as f:
        d = json.load(f)
    p, k = d["job"]["de_path"], int(d["job"]["de_track"])
    if not os.path.isfile(p):
        raise Problem("Die andere Fassung liegt nicht mehr dort.")
    s = next((s for s in d["segs"] if s["src"] == "de" and s["a"] <= t < s["b"]), None)
    if s is None:
        raise Problem("Diese Stelle gibt es in der anderen Fassung nicht.")
    i = ff.probe(p)
    ear = {k_: v for k_, v in ear.items() if k_ != "ch"}
    try:
        return DO.clip(p, k, (t + s["d"]) * d["ratio"][1] / d["ratio"][0] + i["audio"][k]["start_time"] - i["start_time"], **ear)
    except (DO.DoctorError, IndexError) as x:
        raise Problem(str(x)) from None


def _pair_clip(e, t):
    """Fertiger Film links, andere Fassung rechts, zehn Sekunden um t und auf dasselbe Bild gelegt. Der Ton steckt in einer Datei: links die neue Spur,
    rechts der Ton der anderen Fassung. So schaltet der Browser um, ohne dass das Bild springt. Fehlt die Stelle dort, zeigt sie, was ihr am nächsten liegt."""
    if not e["has_project"]:
        raise Problem("Zu diesem Film gibt es keine Projektdatei mehr.")
    with open(e["project"], encoding="utf-8") as f:
        d = json.load(f)
    p, k, r = d["job"]["de_path"], int(d["job"]["de_track"]), d["ratio"][0] / d["ratio"][1]
    if not os.path.isfile(p):
        raise Problem("Die andere Fassung liegt nicht mehr dort.")
    if d.get("lost"):
        raise Problem("Nebeneinander geht mit dieser Aufnahme nicht: Ihr fehlen laufend Tonstücke, Bild und Ton passen dort selbst nicht zusammen.")
    have = [s for s in d["segs"] if s["src"] == "de"]
    if not have:
        raise Problem("Diese Stelle gibt es in der anderen Fassung nicht.")
    s = min(have, key=lambda s: max(s["a"] - t, t - s["b"], 0))
    i, own = ff.probe(p), ff.probe(e["output"])
    if not i["video"] or not own["video"]:
        raise Problem("Dafür brauchen beide Fassungen ein Bild.")
    dub, start = DO.tracks(own)[0], float(e.get("start") or 0)
    late = i["audio"][k]["start_time"] - i["start_time"]
    lead = max(0.0, min(3.0, t - start, t + s["d"] + late * r))
    here, there = t - start - lead, (t - lead + s["d"]) / r + late
    if there >= i["duration"]:
        raise Problem("Diese Stelle gibt es in der anderen Fassung nicht.")
    pic = "yadif=deint=interlaced,scale=640:480:force_original_aspect_ratio=decrease:force_divisible_by=2,pad=640:480:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=25"
    pic = pic.replace("scale=640", "scale=iw*sar:ih,scale=640", 1)
    said = ff.sound_at(p, max(0.0, there), 10 / r + 0.5)
    p_ = subprocess.run([ff.FFMPEG, "-v", "error", "-nostdin", "-ss", f"{here:.3f}", "-t", "10", "-i", e["output"], "-ss", f"{max(0.0, there):.3f}", "-t", f"{10 / r + 0.5:.3f}", "-i", p, *said, "-filter_complex",
                         f"[0:V:0]setpts=PTS-STARTPTS,{pic}[l];[1:V:0]setpts=(PTS-STARTPTS)*{r:.6f},{pic}[r];[l][r]hstack=shortest=1,format=yuv420p[v];"
                         f"[0:a:{dub}]aresample=48000,aformat=channel_layouts=mono[a];[2:a:{k}]aresample=48000,atempo={1 / r:.6f},aformat=channel_layouts=mono,apad=whole_dur=10[b];[a][b]join=inputs=2:channel_layout=stereo[s]",
                         "-map", "[v]", "-map", "[s]", "-t", "10", "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-c:a", "aac", "-b:a", "192k", "-movflags", "frag_keyframe+empty_moov", "-f", "mp4", "pipe:1"],
                        capture_output=True, check=False, timeout=90, **ff._POPEN_KW)
    if not p_.stdout:
        raise Problem("Diese Stelle lässt sich nicht abspielen.")
    return p_.stdout


def _history_clip(q):
    """Eine Stelle eines fertigen Films als kurzes Video, mit der neuen oder der Originalspur."""
    e = _past(q)
    t = ST.file_time(e, float(q.get("t") or 0))
    if not 0 <= t <= e["dur"] + 1:
        raise Problem("Diese Stelle gehört nicht mehr zur fertigen Datei.")
    if q.get("which") == "pair":
        return _pair_clip(e, float(q.get("t") or 0))
    if q.get("which") == "other":
        return _other_clip(e, float(q.get("t") or 0), _ear(q))
    try:
        dub, orig = DO.tracks(ff.probe(e["output"]))
        return DO.clip(e["output"], orig if q.get("which") == "orig" and orig is not None else dub, t, **_ear(q))
    except DO.DoctorError as x:
        raise Problem(str(x)) from None


def _spectrum(srv, q):
    """Spektrogramm der Stelle, die gerade gespielt wird (Verlauf oder Dub Doctor)."""
    if q.get("id"):
        e = _past(q)
        dub, orig = DO.tracks(ff.probe(e["output"]))
        path, rel, t = e["output"], orig if q.get("which") == "orig" and orig is not None else dub, ST.file_time(e, float(q["t"]))
    else:
        r = srv.queue._checked()
        path, rel, t = r["path"], int(q["which"]), float(q["t"])
        if rel not in [k for k, _ in r["tracks"]]:
            raise Problem("Diese Tonspur gibt es nicht.")
    return SX.png(path, rel, max(0.0, t - 3.0))


def _wrong(path, items):
    """Titel der Befunde, die als „kein Fehler“ abgehakt sind"""
    return {x["title"] for x in IS.annotate(path, items) if x["state"] == "wrong"}


def _issue(srv, q):
    """Stand oder Notiz eines Befunds merken."""
    r = None if q.get("id") else srv.queue._checked()
    path = r["path"] if r else _past(q)["output"]
    try:
        m = IS.mark(path, q.get("issue"), q.get("state"), q.get("note"), str(q.get("title") or ""))
        now = DO.without(r, _wrong(path, r["items"])) if r else None
        return dict(m, total=now["total"], grade=now["grade"], parts=now["parts"], sides=DO.two_sides({p["name"]: p["points"] for p in now["parts"]})) if now else m
    except ValueError as e:
        raise Problem(str(e)) from None


def _markers(srv, q):
    """Befunde als Marker-Datei neben den Film legen, aus dem Verlauf (id) oder vom Dub Doctor."""
    if q.get("kind") not in MK.KINDS:
        raise Problem("Unbekanntes Format.")
    if q.get("id"):
        e = _past(q)
        path, start = e["output"], float(e.get("start") or 0)
        at = lambda t: ST.file_time(e, t)
        pts = MK.points(ST.filed(e, [x for x in _findings(e) if x["state"] in ("open", "later")]), 0.0)         # Abgehaktes bleibt weg
        if q["kind"] == "llc":                  # dort sind es Abschnitte: dazu die Szenen im Originalton und die eigenen Lesezeichen
            pts = sorted([*pts, *((at(s["a"]), at(s["b"]), "Originalton", 0) for s in e.get("segs") or [] if s["src"] == "en" and s["b"] - s["a"] >= 1 and s["a"] >= start), *((x["t"], x["t"] + 1.0, "Lesezeichen" + (f": {x['note']}" if x["note"] else ""), 0) for x in IS.pins(path))])
    else:
        r = srv.queue._checked()
        path, pts = r["path"], MK.points(r["items"])
    if not pts:
        raise Problem("Es gibt keine Stellen, die sich markieren lassen.")
    v = ff.probe(path)["video"]
    num, den = ((v[0]["fps"] or "25/1").split("/") + ["1"])[:2] if v else ("25", "1")
    out = MK.save(path, pts, q["kind"], float(num) / float(den or 1) or 25.0)
    return dict(name=os.path.basename(out), n=len(pts))


UPDATE_NOTE = [None]            # Fehlertext, wenn das Einspielen einer neuen Version misslang


def _quit(srv, q):
    if srv.queue.busy() and not q.get("force"):
        raise Problem("Es läuft noch ein Auftrag.")
    srv.queue.closing = True
    ff.CANCEL.set()
    threading.Timer(0.3, srv.shutdown).start()


ROUTES = {
    ("GET", "look"): lambda s, q: _look(),
    ("POST", "look"): lambda s, q: _look(q),
    ("GET", "config"): lambda s, q: dict(config(), want=_take_want()),
    ("POST", "want"): lambda s, q: _want(q.get("path")),
    ("POST", "rightclick"): lambda s, q: _rightclick(q),
    ("GET", "state"): lambda s, q: s.queue.state(int(q.get("since", 0))),
    ("GET", "browse"): lambda s, q: browse(q.get("path")),
    ("GET", "search"): lambda s, q: search(q.get("path"), q.get("q"), q.get("kind") or "file"),
    ("GET", "inspect"): lambda s, q: inspect(q.get("path")),
    ("GET", "track_clip"): lambda s, q: (_track_clip(q), "video/mp4"),
    ("GET", "subs_look"): lambda s, q: adj_look(q.get("path")),
    ("GET", "tech"): lambda s, q: tech(q),
    ("GET", "roles"): lambda s, q: _roles(q),
    ("GET", "origin"): lambda s, q: origin(q),
    ("GET", "better_track"): lambda s, q: better_track(q),
    ("GET", "levels"): lambda s, q: levels(q.get("path"), q.get("track")),
    ("GET", "still"): lambda s, q: (still(q.get("path"), q.get("t")), "image/jpeg"),
    ("POST", "name"): lambda s, q: suggest_name(q),
    ("POST", "pair"): lambda s, q: s.queue.pair_start(q),
    ("POST", "picture_pair"): lambda s, q: s.queue.picture_pair_start(q),
    ("GET", "frame_at"): lambda s, q: (SHP.picture(inspect(q.get("path"), sound=False)["path"], float(q.get("t") or 0), 900), "image/jpeg"),
    ("GET", "strike"): lambda s, q: s.queue.strike(q),
    ("GET", "sound"): lambda s, q: (s.queue.sound(q.get("t"), q.get("which") or "new", q.get("cut"), q.get("at")), "audio/wav"),
    ("GET", "lines"): lambda s, q: s.queue.lines(q.get("t")),
    ("GET", "both"): lambda s, q: (s.queue.both(q.get("t")), "video/mp4"),
    ("POST", "drop_edit"): lambda s, q: s.queue.drop_edit(q.get("id")),
    ("GET", "frame"): lambda s, q: (s.queue.frame(q.get("t"), q.get("side"), q.get("big") == "1"), "image/jpeg"),
    ("GET", "with_picture"): lambda s, q: dict(found=TW.find(str(q.get("path") or ""), int(q["track"]) if str(q.get("track") or "").isdigit() else 0)),
    ("GET", "dvd_still"): lambda s, q: (_dvd_still(q), "image/jpeg"),
    ("GET", "dvd_clip"): lambda s, q: (_dvd_clip(q), "video/mp4"),
    ("GET", "side"): lambda s, q: s.queue.side_state(),
    ("POST", "side_stop"): lambda s, q: s.queue.side_stop(),
    ("POST", "dvd"): lambda s, q: s.queue.dvd_start(q.get("path"), q.get("title")),
    ("POST", "compare"): lambda s, q: s.queue.compare_start(q.get("a"), q.get("b"), bool(q.get("own"))),
    ("GET", "compare_clip"): lambda s, q: (s.queue.compare_clip(q), "video/mp4"),
    ("POST", "doctor"): lambda s, q: s.queue.doctor_start(q.get("path"), bool(q.get("picture")), q.get("source"), bool(q.get("own"))),
    ("GET", "doctor_clip"): lambda s, q: (s.queue.doctor_clip(q), "video/mp4"),
    ("POST", "doctor_report"): lambda s, q: s.queue.doctor_report(bool(q.get("english"))),
    ("POST", "rate"): lambda s, q: s.queue.rate_start(q.get("paths")),
    ("POST", "compare_open"): lambda s, q: s.queue.compare_open(bool(q.get("english"))),
    ("GET", "restore"): lambda s, q: (s.queue.restore_sample(q), "audio/wav"),
    ("GET", "wave"): lambda s, q: s.queue.wave(q.get("cut")),
    ("GET", "sentences"): lambda s, q: s.queue.sentences(q),
    ("GET", "anchor_at"): lambda s, q: s.queue.anchor_at(q.get("t")),
    ("GET", "anchor_find"): lambda s, q: s.queue.anchor_find(q),
    ("GET", "anchor_say"): lambda s, q: s.queue.anchor_say(q),
    ("GET", "spot_find"): lambda s, q: s.queue.spot_find(q),
    ("GET", "anchor_clip"): lambda s, q: (s.queue.anchor_clip(q), "video/mp4"),
    ("POST", "anchor_set"): lambda s, q: s.queue.anchor_set(q),
    ("POST", "edit"): lambda s, q: s.queue.edit(q),
    ("POST", "undo"): lambda s, q: s.queue.undo(bool(q.get("again")), q.get("fast")),
    ("GET", "pauses"): lambda s, q: s.queue.pauses(q["cut"]),
    ("GET", "lane"): lambda s, q: s.queue.lane(q),
    ("POST", "issue"): lambda s, q: _issue(s, q),
    ("POST", "handoff"): lambda s, q: s.queue.handoff_start(q),
    ("POST", "proof_film"): lambda s, q: s.queue.proof_start(q),
    ("POST", "made_open"): lambda s, q: s.queue.made_open(),
    ("POST", "translate_with"): lambda s, q: _translate_with(q),
    ("POST", "bundle"): lambda s, q: s.queue.bundle_start(q),
    ("POST", "repair"): lambda s, q: s.queue.repair(),
    ("GET", "play"): lambda s, q: (s.queue.play(q.get("t"), q.get("which"), q.get("big") == "1", q.get("split") == "1"), "video/mp4"),
    ("GET", "stock"): lambda s, q: dict(places=SO.places()),
    ("POST", "stock"): lambda s, q: s.queue.stock_start(q),
    ("POST", "clean"): lambda s, q: s.queue.clean_start(q),
    ("POST", "clean_drop"): lambda s, q: s.queue.clean_drop(q),
    ("GET", "wishlist"): lambda s, q: (AD.wishlist(str(q.get("lang") or "de")).encode(), "text/csv"),
    ("POST", "stock_find"): lambda s, q: dict(films=SO.search(str(q.get("text") or ""))[:300]),
    ("POST", "stock_forget"): lambda s, q: dict(n=_told(SO.forget, str(q.get("folder") or ""))),
    ("POST", "collection"): lambda s, q: s.queue.collection_start(q),
    ("POST", "subs"): lambda s, q: s.queue.subs_start(q.get("film"), q.get("paths")),
    ("POST", "anchor_drop"): lambda s, q: s.queue.anchor_drop(q.get("a")),
    ("POST", "calm_load"): lambda s, q: dict(ok=bool(SM.load())),
    ("POST", "move"): lambda s, q: s.queue.move(q["cut"], q.get("t"), q.get("fast"), q.get("at")),
    ("POST", "recheck"): lambda s, q: s.queue.recheck(),
    ("POST", "add"): lambda s, q: dict(id=s.queue.add(q)),
    ("POST", "remove"): lambda s, q: s.queue.remove(q["job"]),
    ("POST", "cancel"): lambda s, q: s.queue.cancel(q["job"]),
    ("POST", "profile_save"): lambda s, q: _profile_save(q),
    ("POST", "profile_drop"): lambda s, q: _profile_drop(q),
    ("GET", "profile_export"): lambda s, q: ST.export_profiles(),
    ("POST", "profile_import"): lambda s, q: _profile_import(q),
    ("POST", "resume"): lambda s, q: s.queue.resume(q.get("job")),
    ("GET", "history"): lambda s, q: _history(),
    ("GET", "film_facts"): lambda s, q: _film_facts(q),
    ("POST", "key_test"): lambda s, q: _key_test(q.get("kind")),
    ("GET", "history_still"): lambda s, q: (_film_still(q), "image/jpeg"),
    ("GET", "picture"): lambda s, q: (_picture(q), "image/jpeg"),
    ("GET", "plans"): lambda s, q: _plans(q),
    ("POST", "plan_take"): lambda s, q: s.queue.plan_take(q),
    ("POST", "lab"): lambda s, q: s.queue.lab_start(q),
    ("GET", "lab_wav"): lambda s, q: (s.queue.lab_wav(q), "audio/wav"),
    ("POST", "lab_take"): lambda s, q: s.queue.lab_take(q),
    ("GET", "dub_used"): lambda s, q: s.queue.dub_used(q),
    ("GET", "long_seam"): lambda s, q: (s.queue.long_seam(q), "video/mp4") if q.get("play") else s.queue.long_seam(q),
    ("GET", "long_clip"): lambda s, q: (s.queue.long_clip(q), "video/mp4"),
    ("GET", "history_clip"): lambda s, q: (_history_clip(q), "video/mp4"),
    ("GET", "spectrum"): lambda s, q: (_spectrum(s, q), "image/png"),
    ("POST", "markers"): lambda s, q: _markers(s, q),
    ("POST", "history_open"): lambda s, q: _history_open(q),
    ("POST", "history_drop"): lambda s, q: s.queue.forget(q.get("ids") or q.get("id")),
    ("GET", "project"): lambda s, q: project(q.get("path")),
    ("POST", "shift"): lambda s, q: s.queue.shift(q["job"], int(q.get("by") or 0), q.get("before")),
    ("POST", "pause"): lambda s, q: s.queue.pause(q.get("on")),
    ("POST", "pairs"): lambda s, q: s.queue.pairs_start(q.get("ref"), q.get("adj")),
    ("POST", "discs"): lambda s, q: s.queue.discs_start(q),
    ("POST", "season"): lambda s, q: s.queue.season_start(q),
    ("POST", "pairs_add"): lambda s, q: dict(zip(("added", "errors"), s.queue.pairs_add(q["pairs"], q.get("out"), q.get("settings")))),
    ("POST", "watch"): lambda s, q: s.queue.watch_set(q),
    ("POST", "server"): lambda s, q: _server(q),
    ("POST", "hours"): lambda s, q: s.queue.set_hours(q),
    ("POST", "gpu_test"): lambda s, q: s.queue.gpu_test_start(),
    ("POST", "get_cuda"): lambda s, q: s.queue.cuda_start(),
    ("POST", "get_ffmpeg"): lambda s, q: s.queue.ffmpeg_start(),
    ("POST", "sample"): lambda s, q: s.queue.sample_start(),
    ("POST", "sample_drop"): lambda s, q: _sample_drop(),
    ("POST", "odd"): lambda s, q: _odd(q),
    ("GET", "target"): lambda s, q: _target(q),
    ("POST", "stock_hide"): lambda s, q: _shelf(lambda: AD.hide(str(q.get("path") or ""), str(q.get("state") or ""))) or {},
    ("POST", "spot"): lambda s, q: s.queue.set_spot(q),
    ("POST", "tip"): lambda s, q: s.queue.tip(q),
    ("POST", "proof_auto"): lambda s, q: _change(proof_auto=bool(q.get("on"))),
    ("GET", "proof"): lambda s, q: _proof(),
    ("POST", "proof"): lambda s, q: _shelf(lambda: (PS.add if q.get("on") else PS.drop)(str(q.get("id") or ""))) or _proof(),
    ("POST", "proof_now"): lambda s, q: s.queue.proof_run(PS.members()) if PS.members() else _none_yet(),
    ("GET", "english"): lambda s, q: _english(),
    ("GET", "needed"): lambda s, q: _needed(q.get("path")),
    ("POST", "seen"): lambda s, q: dict(seen=IS.seen(_past(q)["output"], _number(q.get("t") or 0, 0, 86400))),
    ("POST", "pins"): lambda s, q: _pins(q),
    ("POST", "memo"): lambda s, q: dict(memo=IS.memo(_past(q)["output"], str(q.get("text") or ""))),
    ("POST", "history_move"): lambda s, q: dict(paths=_shelf(lambda: SH.move(q.get("id"), q.get("folder")))),
    ("POST", "history_adopt"): lambda s, q: _adopt(q),
    ("GET", "film_card"): lambda s, q: _film_card(q),
    ("GET", "film_posters"): lambda s, q: _film_posters(q),
    ("GET", "film_poster"): lambda s, q: (_film_poster(q), "image/jpeg"),
    ("POST", "film_poster"): lambda s, q: _film_poster(q, True) or {},
    ("GET", "film_pages"): lambda s, q: _film_pages(q),
    ("GET", "film_picture"): lambda s, q: (_film_picture(q), "image/jpeg"),
    ("POST", "history_fix"): lambda s, q: s.queue.history_fix(q),
    ("GET", "history_lines"): lambda s, q: s.queue.history_lines(q),
    ("POST", "history_find"): lambda s, q: s.queue.history_find(q),
    ("POST", "use_profile"): lambda s, q: s.queue.use_profile(q.get("name")),
    ("POST", "limit"): lambda s, q: s.queue.set_limit(q),
    ("GET", "ocr_list"): lambda s, q: s.queue.ocr_list(q),
    ("GET", "ocr_pic"): lambda s, q: (s.queue.ocr_pic(q.get("i")), "image/png"),
    ("POST", "ocr_fix"): lambda s, q: s.queue.ocr_fix(q),
    ("GET", "peek"): lambda s, q: (_peek(q), "video/mp4"),
    ("GET", "doctor_english"): lambda s, q: dict(text="\n".join(EN.lines(s.queue._checked()))),
    ("GET", "packets"): lambda s, q: s.queue.packets(),
    ("POST", "aspect"): lambda s, q: s.queue.aspect_start(q),
    ("POST", "steady"): lambda s, q: s.queue.steady_start(q),
    ("POST", "signs"): lambda s, q: s.queue.signs_start(q),
    ("POST", "demo"): lambda s, q: s.queue.demo_start(q),
    ("POST", "even"): lambda s, q: s.queue.even_start(q),
    ("POST", "with_ref"): lambda s, q: s.queue.with_ref(q),
    ("POST", "stand"): lambda s, q: s.queue.stand(q),
    ("POST", "problem"): lambda s, q: (s.queue.problem(q), "application/zip"),
    ("POST", "aside"): lambda s, q: s.queue.aside(q.get("said"), q.get("notes")),
    ("POST", "tolerance"): lambda s, q: _tolerance(q),
    ("POST", "film_info"): lambda s, q: _film_info(q),
    ("POST", "links"): lambda s, q: _links(q),
    ("POST", "marks"): lambda s, q: _marks(q),
    ("POST", "refill"): lambda s, q: s.queue.refill(q),
    ("POST", "read_subs"): lambda s, q: s.queue.read_subs_start(q),
    ("POST", "straighten"): lambda s, q: s.queue.straighten_start(q),
    ("POST", "practice"): lambda s, q: s.queue.practice_start(),
    ("POST", "curve"): lambda s, q: s.queue.set_curve(q.get("points")),
    ("POST", "absent"): lambda s, q: s.queue.absent_start(q),
    ("GET", "results_like"): lambda s, q: _results_like(q),
    ("GET", "captions"): lambda s, q: s.queue.captions(q),
    ("GET", "own_subs"): lambda s, q: s.queue.subs_text(),
    ("GET", "evidence"): lambda s, q: s.queue.proof(q),
    ("GET", "result_diff"): lambda s, q: _result_diff(q),
    ("POST", "surround"): lambda s, q: s.queue.surround_start(q),
    ("POST", "level"): lambda s, q: s.queue.level_start(q),
    ("POST", "gapsubs"): lambda s, q: s.queue.gapsubs_start(q),
    ("POST", "film_subs"): lambda s, q: s.queue.film_subs_start(q),
    ("POST", "refresh"): lambda s, q: s.queue.refresh_start(q),
    ("POST", "tracks"): lambda s, q: s.queue.tracks_start(q),
    ("GET", "filetools"): lambda s, q: dict(tools=FT.spec()),
    ("POST", "filetool"): lambda s, q: s.queue.filetool_start(q),
    ("GET", "toolog"): lambda s, q: dict(items=FT.recent()),
    ("GET", "cover_find"): lambda s, q: _cover_find(q),
    ("GET", "peaks"): lambda s, q: dict(v=FT.peaks(inspect(q.get("path"), sound=False)["path"], _number(q.get("a") or 0, 0, 1e6), _number(q.get("b") or 0, 0, 1e6), int(_number(q.get("n") or 600, 10, 2000)))),
    ("GET", "landing"): lambda s, q: dict(t=FT.landing(inspect(q.get("path"), sound=False)["path"], _number(q.get("t") or 0, 0, 1e6))),
    ("GET", "flows"): lambda s, q: _flows(),
    ("POST", "flow"): lambda s, q: _flow(s, q),
    ("POST", "toolundo"): lambda s, q: _toolundo(q),
    ("GET", "fresh_png"): lambda s, q: (s.queue.fresh_png(q), "image/png"),
    ("GET", "fresh_wav"): lambda s, q: (s.queue.fresh_wav(q), "audio/wav"),
    ("POST", "recut"): lambda s, q: s.queue.recut_start(q),
    ("GET", "history_times"): lambda s, q: _times(q),
    ("GET", "gapsubs_look"): lambda s, q: _gap_look({k: q.get(k) for k in ("id", "path")}),
    ("POST", "gapsubs_save"): lambda s, q: _gap_look(q),
    ("GET", "history_spot"): lambda s, q: _spot(q),
    ("POST", "overview"): lambda s, q: _overview(q),
    ("POST", "studio"): lambda s, q: s.queue.studio_start(q),
    ("POST", "times"): lambda s, q: s.queue.times_start(q),
    ("POST", "history_take"): lambda s, q: _take_over(s, q),
    ("POST", "long"): lambda s, q: s.queue.long_start(q),
    ("POST", "cuts"): lambda s, q: s.queue.cuts_start(q),
    ("POST", "join"): lambda s, q: s.queue.join_start(q.get("path")),
    ("GET", "newcomers"): lambda s, q: _newcomers({}),
    ("POST", "newcomers"): lambda s, q: _newcomers(q),
    ("POST", "gentle"): lambda s, q: _gentle(q),
    ("GET", "cache"): lambda s, q: dict(bytes=CA.size()),
    ("POST", "cache_clear"): lambda s, q: _cache_clear(),
    ("POST", "retry"): lambda s, q: s.queue.retry(q["job"]),
    ("POST", "answer"): lambda s, q: s.queue.answer(q["id"], q["value"]),
    ("POST", "choose"): lambda s, q: s.queue.choose(q["check"], q["key"]),
    ("POST", "accept"): lambda s, q: s.queue.accept(q.get("said"), q.get("chapters"), q.get("notes")),
    ("POST", "open"): _open,
    ("GET", "name_auto"): lambda s, q: s.queue.name_auto(q),
    ("GET", "rename_plan"): lambda s, q: s.queue.rename_plan(q),
    ("POST", "tidy"): lambda s, q: s.queue.tidy_start(q),
    ("POST", "tidy_do"): lambda s, q: s.queue.tidy_do(q),
    ("POST", "name_keep"): lambda s, q: s.queue.name_keep(q),
    ("POST", "rename"): lambda s, q: s.queue.rename(q),
    ("POST", "titles"): lambda s, q: s.queue.set_titles(q),
    ("POST", "name_read"): lambda s, q: s.queue.name_read(q),
    ("GET", "name_find"): lambda s, q: s.queue.name_find(q),
    ("GET", "name_episodes"): lambda s, q: s.queue.name_episodes(q),
    ("GET", "name_pick"): lambda s, q: s.queue.name_pick(q),
    ("GET", "update"): lambda s, q: _update(),
    ("POST", "update_load"): lambda s, q: s.queue.update_start(),
    ("POST", "update_restart"): lambda s, q: _restart(s),
    ("POST", "news_seen"): lambda s, q: _news_seen(),
    ("GET", "bugreport"): lambda s, q: (s.queue.bugreport(q.get("job")), "application/zip"),
    ("POST", "file"): lambda s, q: s.queue.file_start(q.get("path"), q.get("repair")),
    ("POST", "selftest"): lambda s, q: s.queue.selftest_start(),
    ("POST", "tell"): lambda s, q: _tell_rules(q),
    ("POST", "mains"): lambda s, q: s.queue.set_mains(q),
    ("POST", "update_auto"): lambda s, q: _update_auto(q),
    ("GET", "report_look"): lambda s, q: _report_look(s, q),
    ("POST", "wish"): lambda s, q: _wish(q),
    ("POST", "report_send"): lambda s, q: _report_send(s, q),
    ("POST", "key"): lambda s, q: _keys_save(q),
    ("GET", "setup"): lambda s, q: _setup(),
    ("POST", "setup"): lambda s, q: _setup(q),
    ("POST", "quit"): _quit,
}


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = os.name != "nt"       # unter Windows hieße das: Port mit anderen teilen

    names = ("127.0.0.1", "localhost")
    known_as = ()                               # unter diesen Namen ist ein Server im Netz erreichbar, der Port davor kann ein anderer sein

    def __init__(self, port, bind="127.0.0.1"):
        super().__init__((bind, port), Handler)
        self.key = secrets.token_urlsafe(24)
        self.queue = Queue()
        self.queue.touched = time.time()          # gerade geöffnet: Da sitzt jemand davor
        self.asked = time.monotonic()           # letzte Anfrage der Seite

    def forgotten(self, after):
        """Ist die Seite seit after Sekunden zu und nichts mehr zu tun?"""
        q = self.queue
        side = q.side_worker is not None and q.side_worker.is_alive()
        waiting = any(j["status"] == "wartet" for j in q.jobs) and not q.in_hours()
        return time.monotonic() - self.asked > after and not (q.busy() or side or q.watch or waiting)

    def end_when_forgotten(self, after=IDLE_END, every=60):
        while not self.queue.closing:
            time.sleep(every)
            if self.forgotten(after):
                self.shutdown()
                return

    @property
    def url(self):
        return f"http://127.0.0.1:{self.server_port}/#{self.key}"


def net_server(argv):
    """Für einen Rechner ohne Bildschirm: --listen ADRESSE und --name NAME (oder DUBSPLICE_NAME). Nur unter diesem Namen antwortet er, das hält fremde
    Webseiten draußen. Ohne --listen: None"""
    if "--listen" not in argv[:-1]:
        return None
    names = [argv[i + 1] for i, a in enumerate(argv[:-1]) if a == "--name"] or os.environ.get("DUBSPLICE_NAME", "").split(",")
    names = [re.sub(r":\d+$", "", n.strip().lower()) for n in names if n.strip()]
    if not names:
        raise Problem("Unter welchem Namen oder welcher Adresse öffnest du DubSplice? Zum Beispiel: --name nas.local")
    srv = Server(PORT, argv[argv.index("--listen") + 1])
    srv.known_as = tuple(names) + ("127.0.0.1", "localhost")
    return srv


def make_server(port=PORT):
    for p in [*range(port, port + 20), 0]:      # belegt -> nächster, notfalls irgendein freier Port
        try:
            return Server(p)
        except OSError:
            continue
    raise RuntimeError("Kein freier Port gefunden.")


def _access(now=None):
    """Zugangsschlüssel des Browsers. Er übersteht einen Neustart, damit offene Seiten weiter gelten, und wird nach drei Monaten erneuert."""
    p, now = _data_file("zugang.json"), now or time.time()
    d = _read_json(p)
    if not (isinstance(d.get("key"), str) and len(d["key"]) >= 32 and 0 <= now - float(d.get("time") or 0) < 90 * 86400):
        d = dict(key=secrets.token_urlsafe(24), time=now)
        _write_json(p, d)
    return d["key"]


def _running():
    """Läuft die Browser-Version schon? Dann deren Adresse, sonst None."""
    d = _read_json(_data_file("browser.json"))
    try:
        port, key = int(d["port"]), str(d["key"])
        rq = urllib.request.Request(f"http://127.0.0.1:{port}/api/config", headers={"X-DubSplice": key, "X-DubSync": key})        # der zweite Name: eine noch laufende ältere Fassung
        # ohne Proxy: es geht nur um den eigenen Rechner
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(rq, timeout=2) as r:
            return f"http://127.0.0.1:{port}/#{key}" if r.status == 200 else None
    except (KeyError, ValueError, OSError):
        return None


WANT = [None]                   # Film aus dem Rechtsklick-Menü, den die nächste geöffnete Seite prüft


def _want(path):
    if not (isinstance(path, str) and os.path.isfile(path)):
        raise Problem("Diese Datei gibt es nicht.")
    WANT[0] = os.path.abspath(path)


def _take_want():
    WANT[0], p = None, WANT[0]
    return p


def _rightclick(q):
    from . import rightclick as RC
    try:
        RC.set_to(bool(q.get("on")))
    except OSError as e:
        raise Problem(f"Der Eintrag ließ sich nicht ändern: {e}") from e
    return dict(on=RC.state())


def main(argv=()):
    show = "--no-open" not in argv
    B.enable_crash_log()
    url = _running()
    film = argv[argv.index("--check") + 1] if "--check" in argv[:-1] else None
    if film and url:                            # läuft schon: dorthin weitergeben
        base, key = url.split("/#")
        rq = urllib.request.Request(base + "/api/want", data=json.dumps(dict(path=os.path.abspath(film))).encode(), headers={"X-DubSplice": key})
        try:
            urllib.request.build_opener(urllib.request.ProxyHandler({})).open(rq, timeout=5).close()
        except OSError as e:
            print(f"Die Datei ließ sich nicht übergeben: {e}")
    elif film and os.path.isfile(film):
        _want(film)
    if url:
        print("DubSplice läuft schon und wird im Browser geöffnet.")
        if show:
            webbrowser.open(url)
        return
    from . import rightclick as RC, update as UP
    RC.refresh()
    UPDATE_NOTE[0] = UP.after()
    try:
        srv = net_server(argv) or make_server()
    except (Problem, OSError) as e:
        return print(e)
    srv.key = _access()
    path = _data_file("browser.json")
    _write_json(path, dict(port=srv.server_port, key=srv.key))
    print(f"DubSplice läuft im Browser:\n  {srv.url}\n\nZum Beenden dieses Fenster schließen oder Strg+C drücken.", flush=True)
    if srv.known_as:
        print(f"Im Netz:\n  http://{srv.known_as[0]}:{PORT}/#{srv.key}\nWer diese Adresse kennt, kann alles bedienen. Die Verbindung ist nicht verschlüsselt: nur im eigenen Netz verwenden.", flush=True)
    if show:
        webbrowser.open(srv.url)
    if "--idle-end" in argv:
        threading.Thread(target=srv.end_when_forgotten, daemon=True).start()
    threading.Thread(target=ff.sweep, daemon=True).start()
    threading.Thread(target=srv.queue.spot_watch, daemon=True).start()
    threading.Thread(target=srv.queue.flow_watch, daemon=True).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.queue.closing = True
        ff.CANCEL.set()
        w = srv.queue.worker
        if w is not None:
            for j in srv.queue.jobs:
                srv.queue.cancel(j["id"])
            w.join(10)                          # Zwischendateien aufräumen lassen
        if srv.queue.side_worker is not None:
            srv.queue.side_worker.join(10)
        srv.server_close()
        if _read_json(path).get("key") == srv.key:
            os.remove(path)


if __name__ == "__main__":
    main(sys.argv[1:])
