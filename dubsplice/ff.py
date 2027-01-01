"""Hilfsfunktionen rund um ffmpeg/ffprobe: Programme finden, Dateien untersuchen,
Ton sequentiell als float32-PCM lesen."""
import atexit
import contextlib
import functools
import gc
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from fractions import Fraction

import numpy as np

from . import mac as M


class Cancelled(Exception):
    pass


class _Cancel(threading.Event):
    """Abbruch-Schalter, den jede lange Schleife ohnehin abfragt. Ist pausiert, wartet sie genau dort: ffmpeg steht dann von selbst still,
    weil niemand seine Daten abholt."""

    def __init__(self):
        super().__init__()
        self._go = threading.Event()
        self._go.set()

    def pause(self, on):
        (self._go.clear if on else self._go.set)()

    @property
    def paused(self):
        return not self._go.is_set()

    def is_set(self):
        while not self._go.wait(0.5):
            if super().is_set():
                break
        return super().is_set()

    def set(self):
        super().set()
        self._go.set()


CANCEL = _Cancel()

# Debug-Ausgabe: wird von run_job gesetzt (Funktion msg -> None)
_DBG = None


def set_debug(fn):
    global _DBG
    _DBG = fn


def dbg(msg):
    if _DBG:
        try:
            _DBG(msg)
        except Exception:
            pass


def anon(text):
    """Benutzerordner und Benutzernamen aus Texten entfernen (für Logs/Berichte zum Weitergeben)."""
    if not text:
        return text
    home = os.path.expanduser("~")
    user = os.environ.get("USERNAME") or os.environ.get("USER") or ""
    for h in {home, home.replace("\\", "/"), home.replace("/", "\\")}:
        if len(h) > 3:
            text = text.replace(h, "%USERPROFILE%")
    if len(user) >= 3:
        import re
        text = re.sub(r"(?i)(?<![A-Za-z0-9])" + re.escape(user) + r"(?![A-Za-z0-9])", "<Benutzer>", text)
    return text


def cmd_str(cmd):
    return " ".join(f'"{c}"' if (" " in str(c) or not str(c)) else str(c) for c in cmd)


def data_root():
    """Ordner für große Downloads (ffmpeg, modelle): neben dem Programm. Nur bei der fertigen Mac-App nicht –
    Änderungen im App-Paket zerstören die Signatur und wären beim nächsten Update weg."""
    from . import branding
    if branding.portable_dir() or M.MAC and getattr(sys, "frozen", False):
        return branding.data_dir()
    return app_dir()


def app_dir():
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def behind(path):
    """Chocolatey und Scoop legen vor jedes Programm ein kleines Zwischenprogramm. Wird das beendet, läuft das echte manchmal weiter und hält
    seine Dateien fest. Deshalb gleich das echte nehmen. Ist path keines davon oder unklar, bleibt es dabei."""
    folder, exe = os.path.split(path)
    try:
        with open(os.path.splitext(path)[0] + ".shim", encoding="utf-8-sig") as f:                      # Scoop schreibt den Weg daneben
            m = re.search(r'^\s*path\s*=\s*"?([^"\r\n]+?)"?\s*$', f.read(), re.M)
        if m and os.path.isfile(m[1]):
            return m[1]
    except (OSError, ValueError):
        pass
    root = os.path.dirname(folder)
    if os.path.basename(folder).lower() == "bin" and os.path.basename(root).lower() == "chocolatey":
        found = [os.path.join(d, exe) for pack in glob.glob(os.path.join(glob.escape(root), "lib", "ffmpeg*", "tools")) for d, _, fs in os.walk(pack) if exe.lower() in [f.lower() for f in fs]]
        if len(found) == 1:
            return found[0]
    return path


def _find_tool(name):
    exe = name + (".exe" if os.name == "nt" else "")
    base = data_root()
    for cand in (os.path.join(base, "ffmpeg", "bin", exe), os.path.join(base, "ffmpeg", exe),
                 os.path.join(base, exe)):
        if os.path.isfile(cand):
            return cand
    if os.name == "nt" and (p := shutil.which(name)):
        return behind(p)
    return shutil.which(name) or next((p for d in M.TOOL_DIRS if os.path.isfile(p := os.path.join(d, name))), None)


FFMPEG = _find_tool("ffmpeg")
FFPROBE = _find_tool("ffprobe")


def find_again():
    """Nach dem Laden von ffmpeg: neu suchen, ohne das Programm neu zu starten"""
    global FFMPEG, FFPROBE, _SOXR
    FFMPEG, FFPROBE, _SOXR = _find_tool("ffmpeg"), _find_tool("ffprobe"), None


_POPEN_KW = {}
GENTLE = False


def set_gentle(on):
    """Andere Programme vorlassen: niedrige Priorität und nur die halbe Zahl der Kerne. Auf Mac und Linux gilt die niedrige Priorität, bis
    DubSplice beendet wird (das System lässt sie nicht wieder anheben)."""
    global GENTLE
    GENTLE = bool(on)
    try:
        if os.name == "nt":
            import ctypes
            ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), 0x4000 if on else 0x20)
        elif on and os.getpriority(os.PRIO_PROCESS, 0) < 10:
            os.setpriority(os.PRIO_PROCESS, 0, 10)
    except (OSError, AttributeError) as e:
        dbg(f"[Rücksicht] Priorität nicht geändert: {e}")


class awake:
    """Solange ein Auftrag läuft, geht der Rechner nicht in den Ruhezustand. Der Bildschirm darf ausgehen."""

    def __enter__(self):
        self.p = None
        try:
            if os.name == "nt":
                import ctypes
                ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)
            else:
                cmd = ["/usr/bin/caffeinate", "-i", "-w", str(os.getpid())] if sys.platform == "darwin" else ["systemd-inhibit", "--what=sleep", "--who=DubSplice", "--why=Auftrag", "sleep", "infinity"]
                if shutil.which(cmd[0]):
                    self.p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except (OSError, AttributeError) as e:
            dbg(f"[Wach halten] nicht möglich: {e}")
        return self

    def __exit__(self, *a):
        if self.p:
            self.p.terminate()
            self.p.wait()
        elif os.name == "nt":
            import ctypes
            ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)


def cores():
    """So viele Kerne darf DubSplice benutzen."""
    n = os.cpu_count() or 4
    return max(1, n // 2 if GENTLE else n)
if os.name == "nt":
    _POPEN_KW["creationflags"] = 0x08000000  # CREATE_NO_WINDOW


def check_tools():
    if not FFMPEG or not FFPROBE:
        from . import branding, getff
        if branding.packaged():
            if getff.offer():
                raise RuntimeError("ffmpeg fehlt noch. Oben auf der Seite lässt es sich mit einem Klick laden.")
            raise RuntimeError(f"ffmpeg fehlt, und für dieses System kennt DubSplice keine fertige Fassung. Lege ffmpeg und ffprobe selbst in diesen Ordner: {getff.folder()}")
        raise RuntimeError(M.t("ffmpeg/ffprobe wurde nicht gefunden. Bitte DubSplice_starten.bat ausführen "
                               "(lädt ffmpeg automatisch) oder ffmpeg in den Ordner 'ffmpeg' legen."))


_SOXR = None


def has_soxr():
    global _SOXR
    if _SOXR is None:
        try:
            out = subprocess.run([FFMPEG, "-hide_banner", "-buildconf"], capture_output=True,
                                 text=True, check=False, **_POPEN_KW).stdout
            _SOXR = "libsoxr" in out
        except Exception:
            _SOXR = False
    return _SOXR


def resample_filter(sr):
    if has_soxr():
        return f"aresample={sr}:resampler=soxr:precision=28"
    return f"aresample={sr}:filter_size=64:phase_shift=10:cutoff=0.97"


def kill(p):
    """Programm sofort beenden. Chocolatey und Scoop starten ffmpeg über ein Zwischenprogramm: Unter Windows muss deshalb alles mit weg, was
    daraus entstanden ist, sonst läuft das echte ffmpeg weiter und hält seine Dateien fest."""
    if sys.platform == "win32" and p.poll() is None:
        try:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True, check=False, timeout=10, **_POPEN_KW)
        except (OSError, subprocess.SubprocessError) as e:
            dbg(f"[Beenden] taskkill: {e}")
    if p.poll() is None:
        p.kill()


_CHILDREN = []                  # gestartete Programme, die noch laufen könnten


def popen(cmd, **kw):
    """Wie subprocess.Popen, aber gemerkt: Bricht etwas mittendrin ab, wartet ffmpeg sonst ewig auf einen Leser und hält seine Dateien fest."""
    p = subprocess.Popen(cmd, **kw)
    _CHILDREN[:] = [x for x in _CHILDREN if x.poll() is None] + [p]
    return p


def children(path):
    """Programme, die noch mit etwas aus dem Ordner path arbeiten"""
    return [p for p in list(_CHILDREN) if p.poll() is None and any(path in str(a) for a in p.args)]


def _let_go():
    """Offene Dateien aus der gerade laufenden Fehlerkette freigeben. Sie hängen dort in den verlassenen Funktionen, bis der Fehler ganz behandelt ist"""
    e, seen = sys.exc_info()[1], set()
    while e is not None and id(e) not in seen:
        seen.add(id(e))
        traceback.clear_frames(e.__traceback__)
        e = e.__cause__ or e.__context__
    gc.collect()


def remove_tree(path):
    """Zwischenordner löschen. Windows gibt eine Datei manchmal erst kurz nach dem Ende eines Programms frei (auch der Virenscanner schaut hinein)."""
    _let_go()
    for p in children(path):
        dbg(f"[Aufräumen] läuft noch und wird beendet: {cmd_str(p.args)[:200]}")
        kill(p)
        p.wait()
    for wait in (0, 0.2, 0.5, 1, 2, 4):
        time.sleep(wait)
        shutil.rmtree(path, ignore_errors=True)
        if not os.path.isdir(path) or sys.platform != "win32":
            return
    dbg(f"[Aufräumen] nicht gelöscht: {path} ({', '.join(f for _, _, fs in os.walk(path) for f in fs)})")


def swap_in(new, path):
    """Fertig geschriebene Datei an ihren Platz legen. Unter Windows geht das nicht, solange jemand die alte gerade liest: kurz warten, noch einmal"""
    for wait in (0.02, 0.05, 0.1, 0.2, 0.5, 1, None):
        try:
            return os.replace(new, path)
        except PermissionError:
            if wait is None or sys.platform != "win32":
                raise
            time.sleep(wait)


@contextlib.contextmanager
def workdir(prefix, folder):
    """Zwischenordner in folder, der am Ende auch unter Windows sicher verschwindet"""
    td = tempfile.mkdtemp(prefix=prefix, dir=folder)
    try:
        yield td
    finally:
        remove_tree(td)


def sweep(days=7):
    """Zwischendateien wegräumen, die nach einem Absturz oder harten Beenden liegen blieben. Nur eigene, und nur wenn sich seit Tagen nichts mehr daran getan hat. -> Anzahl"""
    n, root, old = 0, tempfile.gettempdir(), time.time() - days * 86400
    with contextlib.suppress(OSError):
        for e in os.scandir(root):
            if not e.name.startswith("dubsplice_") or e.is_symlink():
                continue
            try:
                new = max([e.stat().st_mtime, *(os.path.getmtime(os.path.join(d, x)) for d, ds, fs in os.walk(e.path) for x in ds + fs)])
                if new < old:
                    shutil.rmtree(e.path) if e.is_dir() else os.remove(e.path)
                    n += 1
            except OSError:
                pass
    return n


def run(cmd, check=True):
    import time as _t
    t0 = _t.time()
    dbg(f"[ffmpeg] {cmd_str(cmd)}")
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       check=False, **_POPEN_KW)
    dbg(f"[ffmpeg] fertig, Rückgabe {p.returncode}, {_t.time() - t0:.2f} s"
        + (f"\n{p.stderr.strip()[-800:]}" if p.stderr.strip() else ""))
    if check and p.returncode != 0:
        raise RuntimeError("ffmpeg-Fehler:\n" + " ".join(cmd) + "\n" + p.stderr[-3000:])
    return p


def run_progress(cmd, duration, progress):
    """ffmpeg mit Fortschrittsanzeige (-progress) ausführen."""
    import time as _t
    full = cmd[:1] + ["-progress", "pipe:1", "-nostats"] + cmd[1:]
    dbg(f"[ffmpeg] {cmd_str(full)}")
    t0 = _t.time()
    p = popen(full, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **_POPEN_KW)
    err = []
    threading.Thread(target=lambda: err.extend(l.decode("utf-8", "replace") for l in p.stderr),
                     daemon=True).start()
    for line in p.stdout:
        if CANCEL.is_set():
            kill(p)
            p.wait()                # erst danach ist die unfertige Datei frei und lässt sich löschen
            raise Cancelled()
        line = line.decode("utf-8", "replace").strip()
        if line.startswith("out_time_us=") or line.startswith("out_time_ms="):
            try:
                t = int(line.split("=")[1]) / 1e6
                if duration:
                    progress(min(1.0, t / duration))
            except ValueError:
                pass
    p.wait()
    dbg(f"[ffmpeg] fertig, Rückgabe {p.returncode}, {_t.time() - t0:.2f} s")
    if p.returncode != 0:
        raise RuntimeError("ffmpeg-Fehler:\n" + cmd_str(full) + "\n" + "".join(err)[-3000:])


# ---------------------------------------------------------------------------
# Untersuchen
# ---------------------------------------------------------------------------
TEXT_SUBS = {"subrip", "srt", "ass", "ssa", "mov_text", "webvtt", "text"}


def _dur_from_tags(tags):
    for k, v in (tags or {}).items():
        if k.upper().startswith("DURATION"):
            try:
                h, m, s = v.split(":")
                return int(h) * 3600 + int(m) * 60 + float(s)
            except Exception:
                pass
    return None


def fmt_time(t, ms=True):
    if t is None:
        return "?"
    neg = t < 0
    t = abs(t)
    h = int(t // 3600)
    m = int(t % 3600 // 60)
    s = t % 60
    txt = f"{h}:{m:02d}:{s:06.3f}" if ms else f"{h}:{m:02d}:{int(s):02d}"
    return ("-" if neg else "") + txt


def attached(path):
    """Namen der angehängten Dateien, meist Schriften, in ihrer Reihenfolge"""
    r = run([FFPROBE, "-v", "error", "-select_streams", "t", "-show_entries", "stream=index:stream_tags=filename", "-of", "json", path], check=False)
    try:
        return [(s.get("tags") or {}).get("filename") or f"#{s['index']}" for s in json.loads(r.stdout).get("streams", [])]
    except ValueError:
        return []


def _ratio(txt):
    """„16:9“ -> 1.777…; ungültig/„0:1“ -> None."""
    try:
        a, b = (float(x) for x in str(txt).split(":"))
        return a / b if a > 0 and b > 0 else None
    except (ValueError, TypeError):
        return None


AIR = (".ts", ".m2ts", ".mts", ".m2t", ".trp", ".tp", ".rec")            # Aufnahmen vom Receiver, meist ein Transportstrom


def locked(path):
    """Ist eine Receiver-Aufnahme verschlüsselt gespeichert? Stichprobe aus der Mitte: Jedes Paket sagt das in seinem Kopf"""
    if os.path.splitext(str(path))[1].lower() not in AIR:
        return False
    try:
        with open(path, "rb") as f:
            f.seek(os.path.getsize(path) // 2)
            x = np.frombuffer(f.read(188 * 4000), np.uint8)
    except OSError:
        return False
    for size in (188, 192):                     # 192: mit Zeitstempel, wie auf Blu-ray und bei manchen Receivern
        n = len(x) // size
        if n < 200:
            continue
        hits = (x[:n * size].reshape(n, size) == 0x47).mean(0)
        k = int(hits.argmax())
        if hits[k] > 0.95 and k + 3 < size:
            return bool((x[:n * size].reshape(n, size)[:, k + 3] >= 128).mean() > 0.5)
    return False


def probe(path):
    if locked(path):
        raise RuntimeError("Diese Aufnahme ist verschlüsselt gespeichert, Bild und Ton lassen sich deshalb nicht lesen. Hier hilft nur eine unverschlüsselte Aufnahme.")
    p = run([FFPROBE, "-v", "error", "-print_format", "json", "-show_format", "-show_streams",
             "-show_chapters", path])
    data = json.loads(p.stdout)
    fmt = data.get("format", {})
    fdur = float(fmt.get("duration", 0) or 0)
    fstart = float(fmt.get("start_time", 0) or 0)
    info = {"path": path, "duration": fdur, "start_time": fstart, "audio": [], "subs": [],
            "format_name": fmt.get("format_name", ""), "size": int(fmt.get("size", 0) or 0),
            "video": [], "chapters": [], "covers": 0, "tags": {k.upper(): v for k, v in (fmt.get("tags") or {}).items()}}
    for s in data.get("streams", []):
        tags = s.get("tags", {}) or {}
        lang = tags.get("language", "und")
        title = tags.get("title", "")
        dur = s.get("duration")
        dur = float(dur) if dur not in (None, "N/A") else (_dur_from_tags(tags) or fdur)
        st = s.get("start_time")
        st = float(st) if st not in (None, "N/A") else fstart
        kind = s.get("codec_type")
        base = {"index": s["index"], "codec": s.get("codec_name", "?"), "lang": lang, "title": title,
                "duration": dur, "start_time": st, "default": bool((s.get("disposition") or {}).get("default")),
                "flags": [k for k, v in (s.get("disposition") or {}).items() if v]}
        if kind == "audio":
            base.update(channels=int(s.get("channels", 2) or 2),
                        layout=s.get("channel_layout", ""),
                        sample_rate=int(s.get("sample_rate", 48000) or 48000),
                        bit_rate=int(s["bit_rate"]) if str(s.get("bit_rate", "")).isdigit() else None,
                        profile=s.get("profile", ""),
                        rel=len(info["audio"]))
            info["audio"].append(base)
        elif kind == "subtitle":
            base.update(rel=len(info["subs"]), text=s.get("codec_name") in TEXT_SUBS or s.get("codec_name") == "dvb_teletext" and "mpegts" in info["format_name"],
                        forced=bool((s.get("disposition") or {}).get("forced")))
            info["subs"].append(base)
        elif kind == "video" and (s.get("disposition") or {}).get("attached_pic"):
            info["covers"] += 1          # Coverbild (kein echtes Video)
        elif kind == "video":
            base.update(rel=len(info["video"]), width=s.get("width"), height=s.get("height"),
                        fps=s.get("r_frame_rate"), dar=_ratio(s.get("display_aspect_ratio")))
            if not base["dar"] and s.get("width") and s.get("height"):
                sar = _ratio(s.get("sample_aspect_ratio")) or 1.0
                base["dar"] = s["width"] / s["height"] * sar
            info["video"].append(base)
    for c in data.get("chapters", []):
        info["chapters"].append({"start": float(c["start_time"]), "end": float(c["end_time"]),
                                 "title": (c.get("tags") or {}).get("title", "")})
    return info


def first_kept(info):
    """Zeit des ersten Bildes, das beim Kopieren übrig bleibt (beim Dekodieren füllt ffmpeg den Anfang mit dem ersten Bild auf, dort gilt der angegebene Beginn). Aufnahmen vom Receiver beginnen oft mitten in einer Bildgruppe: Alles vor dem ersten
    Schlüsselbild fällt weg, der Film beginnt dann bis zu einer halben Sekunde später, als die Datei angibt."""
    v = info["video"][0]
    if "mpeg" not in info["format_name"]:
        return v["start_time"]
    p = run([FFPROBE, "-v", "error", "-select_streams", "V:0", "-read_intervals", "%+15", "-show_entries", "packet=pts_time,flags", "-of", "csv=p=0", info["path"]], check=False)
    got = [x.split(",") for x in (p.stdout or "").split() if x[:1].isdigit() and "," in x]
    if not got or "K" in got[0][1]:
        return v["start_time"]
    return next((float(t) for t, f, *_ in got if "K" in f), v["start_time"])


def ahead(info, audio=()):
    """Um wie viele Sekunden zieht ffmpeg diese Aufnahme beim Kopieren von Bild und diesen Tonspuren nach vorn? In einem Transportstrom gilt je nach ffmpeg als Anfang
    die ganze Datei oder nur, was mitgenommen wird. Beginnen Untertitel oder Videotext früher als Bild und Ton, läge alles Neue sonst um den Unterschied daneben. Gemessen, nicht angenommen."""
    if "mpeg" not in info["format_name"] or not info["video"]:
        return 0.0
    p = run([FFMPEG, "-v", "error", "-nostdin", "-i", info["path"], "-map", "0:V:0", *(x for k in audio for x in ("-map", f"0:a:{k}")), "-c", "copy", "-t", "16", "-f", "framecrc", "-"], check=False)
    tb, first = None, None
    for ln in (p.stdout or "").splitlines():
        if ln.startswith("#tb 0:"):
            tb = Fraction(ln.split(":")[1].strip())
        elif tb and ln.startswith("0,"):
            first = int(ln.split(",")[2]) * tb
            break
    if first is None:
        return 0.0
    late = first_kept(info) - info["start_time"] - float(first)
    return late if 0.001 < late < 60 else 0.0


def twins(info, rel):
    """Weitere Tonspuren derselben Sprache, ohne Kommentare: Auf DVDs liegt neben einer nachträglich erzeugten 5.1-Spur oft die bessere in Stereo"""
    me = info["audio"][rel]
    return [a for a in info["audio"] if a["rel"] != rel and a["lang"] == me["lang"] != "und" and not {"comment", "visual_impaired", "hearing_impaired"} & set(a.get("flags") or ()) and not re.search(r"(?i)comment|kommentar|audiodes", a.get("title") or "")]


def describe_audio(a):
    ch = {1: "Mono", 2: "Stereo", 6: "5.1", 8: "7.1"}.get(a["channels"], f"{a['channels']} Kan.")
    name = a["codec"].upper()
    if a.get("profile") and a["codec"] in ("dts", "truehd", "eac3", "aac"):
        name += f" ({a['profile']})"
    t = f"#{a['rel']}: {a['lang']} – {name} {ch}, {a['sample_rate']} Hz"
    if a.get("title"):
        t += f" – „{a['title']}“"
    return t + (f" – {fmt_time(a['duration'], ms=False)}" if a["duration"] else " – Länge unbekannt")


# ---------------------------------------------------------------------------
# Sequentielles Lesen
# ---------------------------------------------------------------------------
# Kopien der Tonspuren in kleinen Zwischendateien: (Pfad, Spur) -> Zwischendatei.
# Die großen Videodateien werden so nur einmal gelesen; alle weiteren Durchgänge lesen die kleine Kopie.
class _Copies(dict):
    """Bekommt eine Spur eine neue Kopie, gilt auch ihre fertig umgerechnete Fassung (READY) nicht mehr."""

    def __setitem__(self, k, v):
        super().__setitem__(k, v)
        for x in [x for x in READY if x[0] == k]:
            del READY[x]

    def clear(self):
        super().clear()
        READY.clear()


READY = {}          # (Spur, Filter) -> Datei: dieselbe Spur, schon im Tempo der Referenz und mit der Abtastrate des Auftrags
AUDIO_CACHE = _Copies()
# Was beim Lesen einer Tonspur auffiel: (Pfad, Spur) -> dict(n=Fehlermeldungen, sample=Beispiel, missing=fehlende Sekunden)
READ_NOTES = {}
# Tonspuren mit Paketen, die sich nicht lesen lassen: ffmpeg lässt sie ersatzlos weg, danach läge der ganze übrige Ton zu früh gegen das Bild.
# (Pfad, Spur) -> Sekunden, die beim Lesen nach den Zeitstempeln mit Stille gefüllt werden
GAPS = {}
FILL = "aresample=async=1:min_hard_comp=0.005"


def read_note(path, a_rel):
    """Lesefehler einer Tonspur als Satz oder None."""
    r = READ_NOTES.get(_cache_key(path, a_rel))
    if not r:
        return None
    out = []
    if r.get("filled"):
        out.append(f"{r['filled']:.1f} s Ton sind nicht lesbar und wurden durch Stille ersetzt, damit alles dahinter richtig liegt")
    if r["missing"]:
        out.append(f"am Ende fehlen {fmt_time(r['missing'], ms=False)} gegenüber der angegebenen Länge, die Datei ist vermutlich unvollständig")
    if r["n"]:
        n = f"mindestens {r['n']}" if r["n"] >= 200 else str(r["n"])
        out.append(f"{n} beschädigte Stelle(n) beim Lesen des Tons (ffmpeg: „{r['sample']}“)")
    return " und ".join(out)


LATER = {}          # (Pfad, Spur) -> Auftrag, der diese Spur gerade herrichtet: Wer sie liest, wartet darauf


def damaged(path, a_rel):
    """Fiel beim Lesen dieser Spur etwas auf?"""
    k = _cache_key(path, a_rel)
    return k in GAPS or k in READ_NOTES


def _settled(path, a_rel):
    """Warten, bis eine Spur hergerichtet ist. Wer sie herrichtet, wartet nicht auf sich selbst"""
    job = LATER.get(_cache_key(path, a_rel))
    if job is None or getattr(_MINE, "on", False):
        return
    while not job.done():
        if CANCEL.is_set():
            raise Cancelled()
        time.sleep(0.02)
    job.result()


_MINE = threading.local()


@contextlib.contextmanager
def settling(quit=None):
    """In diesem Faden wird eine Spur hergerichtet. quit: Ereignis, das ihn abbricht"""
    _MINE.on, _MINE.quit = True, quit
    try:
        yield
    finally:
        _MINE.on, _MINE.quit = False, None


def stopped():
    """Soll dieser Faden aufhören?"""
    q = getattr(_MINE, "quit", None)
    return CANCEL.is_set() or q is not None and q.is_set()


def _cache_key(path, a_rel):
    return (os.path.normcase(os.path.abspath(path)), int(a_rel))


def gap_filter(path, a_rel, pre=()):
    """Filter gegen weggefallene Pakete, falls diese Spur welche hat und pre ihn nicht schon enthält."""
    return [FILL] if _cache_key(path, a_rel) in GAPS and FILL not in pre else []


def _holes(copy):
    """Fehlen in dieser Tonspur mitten im Lauf Pakete (Sprung der Zeitstempel über 0,25 s)?"""
    r = run([FFPROBE, "-v", "error", "-show_entries", "packet=pts_time,duration_time", "-of", "csv=p=0", copy], check=False)
    try:
        x = np.array([[float(v) for v in ln.split(",")[:2]] for ln in r.stdout.split()])
        return len(x) > 1 and bool((x[1:, 0] - x[:-1].sum(1) > 0.25).any())
    except ValueError:
        return False


@functools.lru_cache(64)
def aac_in_ts(path, a_rel):
    """AAC in einer TV-Aufnahme braucht beim Kopieren einen Umbau. Ohne ihn scheitert ffmpeg, wenn die Aufnahme mitten in einem Tonpaket beginnt."""
    if os.path.splitext(path)[1].lower() not in AIR:
        return False
    r = run([FFPROBE, "-v", "error", "-select_streams", f"a:{a_rel}", "-show_entries", "stream=codec_name", "-of", "csv=p=0", path], check=False)
    return "aac" in r.stdout


def cached_audio(path, a_rel):
    """(Pfad, Spur) der kleinen Kopie, falls vorhanden – sonst das Original."""
    _settled(path, a_rel)
    c = AUDIO_CACHE.get(_cache_key(path, a_rel))
    if c and os.path.exists(c):
        return c, 0
    return path, a_rel


_INDEX, _INDEX_LOCK = {}, threading.Lock()


def _reaches(path, *opts):
    """Bis zu welcher Sekunde kommt man, wenn man die Datei von vorn bis hinten liest? Nur auspacken, nichts dekodieren"""
    p = subprocess.run([FFMPEG, "-v", "error", "-nostdin", *opts, "-i", path, "-map", "0:a:0?", "-map", "0:V:0?", "-c", "copy", "-f", "null", "-progress", "pipe:1", "-"], capture_output=True, text=True, errors="replace", check=False, **_POPEN_KW)
    got = re.findall(r"out_time_us=(\d+)", p.stdout)
    return int(got[-1]) / 1e6 if got else 0.0


def inp(path):
    """Eingabe für ffmpeg, wenn eine Datei ganz durchgelesen wird. Alte AVI-Dateien haben manchmal ein kaputtes Verzeichnis: Springen geht, aber beim Durchlesen
    hört der Ton nach einigen Minuten auf. Ohne den erweiterten Teil des Verzeichnisses kommt dann alles."""
    path = str(path)
    if not path.lower().endswith((".avi", ".divx")):
        return ["-i", path]
    try:
        st = os.stat(path)
        key = (path, st.st_size, int(st.st_mtime))
    except OSError:
        return ["-i", path]
    with _INDEX_LOCK:
        if key not in _INDEX:
            _INDEX[key] = ()
            try:
                dur, got = probe(path)["duration"], _reaches(path)
                if got < 0.95 * dur - 5 and _reaches(path, "-use_odml", "0") > got + 30:
                    _INDEX[key] = ("-use_odml", "0")
                    dbg(f"[Lesen] {os.path.basename(path)}: Das Verzeichnis der AVI ist kaputt, das Lesen endete bei {got:.0f} von {dur:.0f} s. Es wird jetzt übergangen.")
            except (RuntimeError, OSError, ValueError, KeyError):
                pass
    return [*_INDEX[key], "-i", path]


_COPIES, _COPY_LOCK = {}, threading.Lock()


def _sound_copy(path):
    """Alle Tonspuren einer AVI unverändert in einer eigenen kleinen Datei, für die Dauer des Programms. Höchstens drei, die älteste weicht."""
    st = os.stat(path)
    key = (path, st.st_size, int(st.st_mtime))
    with _COPY_LOCK:
        if key not in _COPIES or not os.path.exists(_COPIES[key]):
            fd, to = tempfile.mkstemp(prefix="dubsplice_ton_", suffix=".mka")
            os.close(fd)
            atexit.register(lambda: os.path.exists(to) and os.remove(to))
            run([FFMPEG, "-v", "error", "-nostdin", "-y", *inp(path), "-map", "0:a", "-c", "copy", "-f", "matroska", to])
            _COPIES[key] = to
            while len(_COPIES) > 3:
                old = _COPIES.pop(next(iter(_COPIES)))
                with contextlib.suppress(OSError):
                    os.remove(old)
        return _COPIES[key]


def sound_at(path, t, length):
    """Eingabe für ffmpeg: nur der Ton ab t, length Sekunden lang. In AVI-Dateien führt Vorspulen beim Ton oft an eine falsche Stelle, weil sie nur Pakete
    zählen. Dort hilft eine Kopie der Tonspuren mit richtigen Zeiten: Beim ersten Mal dauert das einige Sekunden, danach nichts mehr."""
    if str(path).lower().endswith((".avi", ".divx")):
        path = _sound_copy(str(path))
    return ["-ss", f"{t:.3f}", "-t", f"{length:.3f}", "-i", str(path)]


def decode_cmd(path, a_rel, sr, layout=None, mono=False, pre_filters=(), copy_to=None):
    """ffmpeg-Befehl zum Dekodieren. copy_to: im selben Durchgang die Tonspur unverändert in diese
    (kleine) Datei kopieren – danach liest DubSplice nur noch die Kopie."""
    if copy_to is None:
        _settled(path, a_rel)
    pre = gap_filter(path, a_rel, pre_filters) + list(pre_filters)
    adts = copy_to is not None and aac_in_ts(path, a_rel)
    if copy_to is None:
        ready = READY.get((_cache_key(path, a_rel), tuple(pre_filters))) if pre else None
        if ready and os.path.exists(ready):
            path, a_rel, pre = ready, 0, ["volume=2"]
        else:
            path, a_rel = cached_audio(path, a_rel)
    k = next((i for i in range(len(pre) - 1) if pre[i + 1].startswith("asetrate")), None)
    if mono and k is not None:                  # erst mischen, dann umrechnen: gleiches Ergebnis in der halben Zeit
        pre.insert(k, "aformat=sample_fmts=flt:channel_layouts=mono")
    filters = pre + [resample_filter(sr)]
    if mono:
        filters.append("aformat=sample_fmts=flt:channel_layouts=mono")
    elif layout:
        filters.append(f"aformat=sample_fmts=flt:channel_layouts={layout}")
    else:
        filters.append("aformat=sample_fmts=flt")
    cmd = [FFMPEG, "-v", "error", "-nostdin", *inp(path)]
    if copy_to is not None:
        cmd += ["-y", "-map", f"0:a:{a_rel}", "-vn", "-sn", "-dn", "-c:a", "copy", *(["-bsf:a", "aac_adtstoasc"] if adts else []), "-f", "matroska", copy_to]
    return cmd + ["-map", f"0:a:{a_rel}", "-vn", "-sn", "-dn", "-af", ",".join(filters), "-f", "f32le", "pipe:1"]


def prepare(path, a_rel, pre_filters, sr, out, later=False, quit=None):
    """Die Tempo-Umrechnung kostet je Durchgang bis zu einer Minute und wird für jeden Arbeitsschritt gebraucht. Hier läuft sie einmal, danach
    lesen alle die fertige Datei (FLAC, 24 Bit, mit 6 dB Abstand, damit nichts übersteuert). later: noch nicht freigeben, nur schreiben. Sonst hinge es vom
    Zufall ab, ob ein Schritt, der gerade liest, schon die fertige Datei bekommt. quit: Ereignis, das abbricht. Rückgabe: gab es etwas zu schreiben, und hat es geklappt?"""
    pre = list(pre_filters)
    if not any(f.startswith(("asetrate", "atempo")) for f in pre):
        return False
    if os.path.exists(READY.get((_cache_key(path, a_rel), tuple(pre))) or ""):
        return False
    try:
        if shutil.disk_usage(os.path.dirname(out)).free < 6e9:
            return False
        src, rel = cached_audio(path, a_rel)
        p = popen([FFMPEG, "-v", "error", "-nostdin", "-y", *inp(src), "-map", f"0:a:{rel}", "-vn", "-sn", "-dn", "-af", ",".join(gap_filter(path, a_rel, pre) + pre + [resample_filter(sr), "volume=0.5:precision=double", "aformat=sample_fmts=s32"]),
             "-c:a", "flac", "-compression_level", "0", out], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **_POPEN_KW)
        while p.poll() is None:
            if CANCEL.is_set() or quit is not None and quit.is_set():
                kill(p)
                p.wait()
                return False
            time.sleep(0.05)
        if p.returncode:
            raise RuntimeError(f"ffmpeg endete mit {p.returncode}")
        if not later:
            release(path, a_rel, pre, out)
        return True
    except (OSError, RuntimeError) as e:
        dbg(f"[Tempo] Zwischendatei nicht angelegt: {e}")
        return False


def release(path, a_rel, pre_filters, out):
    """Die fertige Datei von prepare ab jetzt benutzen"""
    READY[(_cache_key(path, a_rel), tuple(pre_filters))] = out


class PCMStream:
    """Liest einen ffmpeg-PCM-Strom nur vorwärts, mit Ringpuffer für kleine Rücksprünge."""

    def __init__(self, cmd, channels, ring_samples):
        self.C = channels
        self.ring = ring_samples
        dbg(f"[Strom] {channels} Kanäle, Puffer {ring_samples} Samples: {cmd_str(cmd)}")
        self.p = popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                       bufsize=1 << 20, **_POPEN_KW)
        self.buf = np.zeros((0, channels), np.float32)
        self.buf_start = 0
        self.pos = 0
        self.eof = False
        self._err = []
        threading.Thread(target=self._drain_err, daemon=True).start()

    def _drain_err(self):
        for line in self.p.stderr:
            if len(self._err) < 200:
                self._err.append(line.decode("utf-8", "replace"))

    def errors(self):
        return "".join(self._err)

    def _pull(self, n):
        if self.eof or n <= 0:
            return np.zeros((0, self.C), np.float32)
        want = n * self.C * 4
        chunks = []
        got = 0
        while got < want:
            if CANCEL.is_set():
                self.close()
                raise Cancelled()
            b = self.p.stdout.read(min(want - got, 1 << 22))
            if not b:
                self.eof = True
                break
            chunks.append(b)
            got += len(b)
        raw = b"".join(chunks)
        usable = len(raw) // (self.C * 4) * self.C * 4
        arr = np.frombuffer(raw[:usable], np.float32).reshape(-1, self.C)
        self.pos += len(arr)
        return arr

    def _append(self, arr):
        if len(arr) == 0:
            return
        if len(arr) >= self.ring:
            self.buf = arr[-self.ring:].copy()
        else:
            keep = max(0, self.ring - len(arr))
            self.buf = np.concatenate([self.buf[-keep:] if keep else self.buf[:0], arr])
        self.buf_start = self.pos - len(self.buf)

    def read(self, start, n):
        """Liefert n Samples ab Sample-Position start (Nullen außerhalb)."""
        out = np.zeros((n, self.C), np.float32)
        if n <= 0:
            return out
        end = start + n
        # vorwärts springen
        while self.pos < start and not self.eof:
            step = min(start - self.pos, 1 << 18)
            self._append(self._pull(step))
        while self.pos < end and not self.eof:
            self._append(self._pull(min(end - self.pos, 1 << 18)))
        lo = max(start, self.buf_start)
        hi = min(end, self.pos)
        if start < self.buf_start and start >= 0 and self.buf_start > 0:
            raise RuntimeError("Interner Fehler: Rücksprung größer als Puffer")
        if hi > lo:
            out[lo - start:hi - start] = self.buf[lo - self.buf_start:hi - self.buf_start]
        return out

    def read_rest(self):
        """Liest bis zum Ende und gibt die Gesamtlänge zurück."""
        while not self.eof:
            self._append(self._pull(1 << 18))
        return self.pos

    def close(self):
        try:
            kill(self.p)
        except Exception:
            pass
        try:
            self.p.wait(timeout=5)
        except Exception:
            pass


class SeekStream:
    """Wie PCMStream, darf aber beliebig zurückspringen: dann wird neu dekodiert und vorgespult
    (exakt dieselbe Sample-Zählung wie beim ersten Durchgang)."""

    def __init__(self, cmd, channels, ring_samples, label=""):
        self.cmd, self.C, self.ring, self.label = cmd, channels, ring_samples, label
        self.s = PCMStream(cmd, channels, ring_samples)
        self.reopens = 0

    def read(self, start, n):
        if start < self.s.buf_start and self.s.buf_start > 0:
            self.reopens += 1
            dbg(f"[Strom] {self.label}: Rücksprung zu Sample {start} (Puffer ab {self.s.buf_start}) – "
                f"neu öffnen und vorspulen (#{self.reopens})")
            self.s.close()
            self.s = PCMStream(self.cmd, self.C, self.ring)
        return self.s.read(start, n)

    def close(self):
        self.s.close()


def _copy_is_exact(path, a_rel, copy, secs=10):
    """Liefert die Kopie Sample für Sample denselben Ton wie das Original? (Bei MP3/AAC kann beim Kopieren
    die Encoder-Verzögerung verloren gehen – dann wird die Kopie nicht benutzt.)"""
    def head(p, rel):
        cmd = [FFMPEG, "-v", "error", "-nostdin", *inp(p), "-map", f"0:a:{rel}", "-vn", "-sn", "-dn",
               "-t", str(secs), "-f", "f32le", "pipe:1"]
        r = subprocess.run(cmd, capture_output=True, check=False, **_POPEN_KW)
        return np.frombuffer(r.stdout, np.float32) if r.returncode == 0 else None
    try:
        a, b = head(path, a_rel), head(copy, 0)
        ok = a is not None and b is not None and len(a) > 0 and len(a) == len(b) and np.array_equal(a, b)
    except Exception as e:      # noqa: BLE001
        dbg(f"[Lesen] Vergleich Kopie/Original nicht möglich: {e}")
        ok = False
    if not ok:
        dbg(f"[Lesen] Kopie von {os.path.basename(path)} a:{a_rel} weicht am Anfang ab (z. B. MP3/AAC-Verzögerung) "
            "– weitere Durchgänge lesen das Original")
        try:
            os.remove(copy)
        except OSError:
            pass
    return ok


def read_all_mono(path, a_rel, sr, pre_filters=(), expected_dur=None, progress=None, copy_to=None):
    """Ganze Spur als Mono lesen. copy_to: dabei eine Kopie der Tonspur anlegen (siehe AUDIO_CACHE)."""
    if copy_to is not None and cached_audio(path, a_rel)[0] != path:
        copy_to = None                       # Kopie gibt es schon
    key = _cache_key(path, a_rel)

    def read(copy):
        st = PCMStream(decode_cmd(path, a_rel, sr, mono=True, pre_filters=pre_filters, copy_to=copy), 1, 1)
        parts, total = [], 0
        try:
            while not st.eof:
                arr = st._pull(sr * 60)
                if len(arr):
                    parts.append(arr[:, 0].copy())
                    total += len(arr)
                if progress and expected_dur:
                    progress(min(1.0, total / sr / expected_dur))
        finally:
            err = st.errors()
            st.close()
        # Zeitstempel, die beim Schreiben um ein Sample rückwärts laufen, sind kein Schaden an der Quelle
        return parts, total, "\n".join(x for x in err.splitlines() if "non monotonically increasing dts" not in x)
    parts, total, err = read(copy_to)
    if copy_to is not None and err.strip() and total / sr < 0.5 * (expected_dur or 0):
        dbg(f"[Lesen] Beim Kopieren abgebrochen, es wird ohne Kopie gelesen: {anon(err.strip())[:300]}")
        copy_to = None                       # scheitert das Kopieren, bricht ffmpeg auch das Lesen ab
        parts, total, err = read(None)
    first = cached_audio(path, a_rel)[0] == path
    if first and key not in GAPS and FILL not in pre_filters and (err.strip() or copy_to is not None and os.path.exists(copy_to) and _holes(copy_to)):
        GAPS[key] = 0.0
        p2, t2, _ = read(None)
        if t2 - total > 0.02 * sr:
            GAPS[key] = (t2 - total) / sr
            dbg(f"[Lesen] {os.path.basename(path)} a:{a_rel}: unlesbare Pakete, {GAPS[key]:.3f} s nach den Zeitstempeln mit Stille gefüllt")
            parts, total = p2, t2
        else:
            del GAPS[key]
    # Meldungen über das Bild gehören nicht zum Ton: Manche Aufnahme meldet beim Öffnen ein unfertiges Bild
    lines = [x.strip() for x in err.splitlines() if x.strip() and not re.match(r"\s*\[(mpeg2video|mpeg1video|h264|hevc|vc1|mpeg4)\b|\s*Last message repeated", x)]
    miss = (expected_dur or 0) - total / sr
    miss = miss if miss > max(5.0, 0.005 * (expected_dur or 0)) else 0.0
    if first:                                # eine Kopie hat ihre Fehler schon gemeldet
        if lines or miss:
            READ_NOTES[key] = dict(filled=GAPS.get(key, 0.0), n=len(lines), missing=miss, sample=re.sub(r" @ 0x[0-9a-f]+", "", anon(lines[0]))[:120] if lines else "")
        else:
            READ_NOTES.pop(key, None)
    if total == 0 or (expected_dur or 0) > 300 and total / sr < 0.02 * expected_dur:
        raise RuntimeError(f"Konnte keine Tondaten aus {os.path.basename(path)} lesen"
                           + (f" (nur {total / sr:.1f} s von {fmt_time(expected_dur, ms=False)})" if total else "") + f".\n{err}")
    dbg(f"[Lesen] {os.path.basename(path)} Spur a:{a_rel}: {total} Samples @ {sr} Hz = {total / sr:.3f} s"
        + (f" (Filter: {', '.join(pre_filters)})" if pre_filters else ""))
    if copy_to is not None:
        if os.path.exists(copy_to) and os.path.getsize(copy_to) > 0 and _copy_is_exact(path, a_rel, copy_to):
            AUDIO_CACHE[_cache_key(path, a_rel)] = copy_to
            dbg(f"[Lesen] Kopie der Tonspur für weitere Durchgänge: {os.path.basename(copy_to)} "
                f"({os.path.getsize(copy_to) / 1e6:.0f} MB)")
        else:
            dbg("[Lesen] Kopie der Tonspur fehlt – weitere Durchgänge lesen das Original")
    return np.concatenate(parts)
