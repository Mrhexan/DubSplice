"""Browser-Oberfläche: kleiner Server nur für den eigenen Rechner, gerechnet wird wie in der Desktop-App.

Schutz: Der Server ist nur unter 127.0.0.1 erreichbar. Jede Anfrage an /api braucht einen zufälligen Schlüssel im
Kopfteil „X-DubSync“. Er steht in der Startadresse hinter dem „#“ – diesen Teil schickt der Browser nie mit. Andere
Webseiten können DubSync deshalb nicht bedienen. Zusätzlich wird der Host geprüft (gegen DNS-Tricks)."""
import dataclasses
import hmac
import json
import os
import secrets
import string
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import unicodedata
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from . import branding as B, dvd as D, ff, mac as M, output as O, translate as TR
from .pipeline import Job, default_name, guess_tv, render_at, run_job, safe_name
from .version import VERSION

PORT = 8765
WEB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")
STATIC = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
          "/app.css": ("app.css", "text/css"), "/icon.png": (B.res("icon_256.png"), "image/png")}
MEDIA = set(".mkv .mp4 .m4v .avi .mov .ts .m2ts .mts .vob .mpg .mpeg .wmv .webm .flv .ogm .ogv .3gp .ac3 .eac3 .ec3 "
            ".dts .dtshd .thd .truehd .mlp .mka .mp3 .mp2 .aac .m4a .flac .wav .w64 .opus .ogg .wma .aiff .aif .ape "
            ".wv .tta .mpa".split())
# Vom Browser einstellbar: Feld -> erlaubte Werte bzw. Typ. Alles andere behält die Vorgabe von Job.
CHOICES = {"channels": ("auto", "stereo", "5.1", "7.1", "mono"), "sensitivity": ("normal", "tolerant"),
           "subs_mode": ("none", "auto"), "track_names": ("", "german", "native"), "boost": ("", "max", "3", "6", "9"),
           "fmt": tuple(O.FORMAT_NAMES),
           "ref_lang": tuple(TR.BY_CODE), "adj_lang": tuple(TR.BY_CODE)}
SWITCHES = ("mux_mkv", "keep_orig", "loudness", "speech_cuts", "video_match", "tv_recording", "review")
KEEP = tuple(CHOICES) + tuple(s for s in SWITCHES if s != "tv_recording")
MAX_LOG = 5000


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
    tmp = path + ".neu"
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(tmp, path)


def _seg_view(segs):
    return [dict(src=s["src"], a=round(s["a"], 3), b=round(s["b"], 3)) for s in segs]


def _coarse(res):
    """Stücke der anzupassenden Spur ohne gültige Feinmessung (weder am Ton noch am Bild): (Anzahl, von)."""
    plan = [p for p in res.get("plan") or [] if not p.get("extra")]
    return [sum(1 for p in plan if not p.get("n_anchor") and not p.get("by_picture")), len(plan)]


# ---------------------------------------------------------------------------- Dateien
def places():
    home = os.path.expanduser("~")
    out = [("Benutzerordner", home)]
    for label, names in (("Filme", ("Movies", "Videos")), ("Downloads", ("Downloads",)),
                         ("Schreibtisch", ("Desktop",))):
        p = next((os.path.join(home, n) for n in names if os.path.isdir(os.path.join(home, n))), None)
        if p:
            out.append((label, p))
    if os.name == "nt":
        out += [(f"Laufwerk {c}:", f"{c}:\\") for c in string.ascii_uppercase if os.path.exists(f"{c}:\\")]
    elif M.MAC:
        try:
            out += [(n, os.path.join("/Volumes", n)) for n in sorted(os.listdir("/Volumes"))
                    if not n.startswith(".") and not os.path.islink(os.path.join("/Volumes", n))]
        except OSError:
            pass
    else:
        out.append(("Computer", "/"))
    return [dict(label=a, path=b) for a, b in out]


def browse(path):
    path = os.path.abspath(os.path.expanduser(path or "~"))
    if os.path.isfile(path):
        path = os.path.dirname(path)
    dirs, files = [], []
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
                except OSError:
                    continue
    except PermissionError:
        raise Problem("Auf diesen Ordner darf DubSync nicht zugreifen. Erlaube den Zugriff in den "
                      "Systemeinstellungen oder wähle einen anderen Ordner.") from None
    except OSError:
        raise Problem("Diesen Ordner gibt es nicht (mehr).") from None
    up = os.path.dirname(path)
    # Nur der geöffnete Ordner wird geprüft: In alle Unterordner zu schauen löst auf dem Mac Rückfragen aus
    return dict(path=path, up=up if up != path else None, places=places(), dvd=D.is_dvd(path),
                dirs=[dict(name=n, path=os.path.join(path, n)) for n in sorted(dirs, key=str.lower)],
                files=[dict(f, path=os.path.join(path, f["name"])) for f in
                       sorted(files, key=lambda f: f["name"].lower())])


PACKAGES = (".app", ".photoslibrary", ".musiclibrary", ".tvlibrary", ".fcpbundle", ".bundle", ".framework")


def _plain(s):
    """Vergleichsform: Groß/klein und die Mac-Schreibweise von Umlauten spielen keine Rolle."""
    return unicodedata.normalize("NFC", s).casefold()


def search(path, text, only_dirs=False, limit=200, secs=6.0):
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
                elif hit and not only_dirs and os.path.splitext(e.name)[1].lower() in MEDIA:
                    files.append(dict(item, size=e.stat().st_size))
            except OSError:
                continue
    more = more or len(dirs) + len(files) > limit
    dirs = dirs[:limit]
    return dict(dirs=dirs, files=files[:limit - len(dirs)], more=more)


def inspect(path):
    path = os.path.abspath(os.path.expanduser((path or "").strip().strip('"')))
    if not os.path.isfile(path):
        raise Problem("Diese Datei gibt es nicht.")
    try:
        info = ff.probe(path)
    except (RuntimeError, ValueError, KeyError):
        raise Problem("Diese Datei kann nicht gelesen werden. Ist sie vollständig und ein Film oder eine Tonspur?") \
            from None
    if not info["audio"]:
        raise Problem("Diese Datei enthält keine Tonspur.")
    tv, why = guess_tv(path)
    v = info["video"][0] if info["video"] else None
    return dict(path=path, name=os.path.basename(path), dir=os.path.dirname(path), duration=info["duration"],
                video=f"{v['codec'].upper()}, {v['width']} × {v['height']}" if v else None, tv=tv, tv_why=why,
                audio=[dict(rel=a["rel"], text=ff.describe_audio(a), lang=TR.lang_from_tag(a["lang"]))
                       for a in info["audio"]])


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
class Queue:
    def __init__(self):
        self.lock = threading.RLock()
        self.jobs = []
        self.log = []               # [(Nummer, Text)]
        self.n_log = 0
        self.next_id = 1
        self.worker = None
        self.pending = None         # wartet auf den Benutzer: dict(id, kind, …)
        self.review = None          # Daten der laufenden Kontrolle
        self.review_lock = threading.Lock()
        self.dvd_worker = None
        self.dvd = None             # laufendes oder letztes Auslesen: dict(running, progress, path, error)

    # ---- Sicht für den Browser
    def state(self, since=0):
        with self.lock:
            p = self.pending
            return dict(jobs=[self._view(j) for j in self.jobs], busy=self.busy(),
                        pending={k: v for k, v in p.items() if not k.startswith("_")} if p else None,
                        log=[t for n, t in self.log if n > since], log_no=self.n_log)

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
    def add(self, d):
        job = make_job(d)
        with self.lock:
            if self.dvd and self.dvd["running"]:
                raise Problem("Es wird gerade eine DVD ausgelesen. Bitte warte, bis sie fertig ist.")
            j = dict(id=self.next_id, name=safe_name(job.out_name) or default_name(job.en_path, job.adj_lang, job.de_path),
                     ref=os.path.basename(job.en_path), adj=os.path.basename(job.de_path), ref_name=TR.lang_name(job.ref_lang),
                     adj_name=TR.lang_name(job.adj_lang), status="wartet", progress=None, error=None, result=None, _job=job)
            target = os.path.normcase(os.path.join(job.out_dir, j["name"]))
            for o in self.jobs:
                if o["status"] in ("wartet", "läuft") and \
                        os.path.normcase(os.path.join(o["_job"].out_dir, o["name"])) == target:
                    raise Problem("Ein wartender Auftrag schreibt schon in dieselbe Datei. Bitte einen anderen Namen wählen.")
            self.next_id += 1
            self.jobs.append(j)
        self.start()
        return j["id"]

    def start(self):
        with self.lock:
            if self.busy() or not any(j["status"] == "wartet" for j in self.jobs):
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
            pj = os.path.join(job.out_dir, j["name"] + ".dubsync.json")
            # Analyse war schon fertig (z. B. Fehler erst beim MKV): nicht noch einmal rechnen
            if os.path.isfile(pj) and os.path.getmtime(pj) >= j.get("_started", float("inf")):
                job.project_file = pj
            j.update(status="wartet", error=None, progress=None)
        self.start()

    def answer(self, pid, value):
        with self.lock:
            p = self.pending
            if not p or p["id"] != pid or p["kind"] != "ask":
                raise Problem("Diese Frage ist schon beantwortet.")
            p["_answer"] = bool(value)
            p["_event"].set()

    # ---- DVD auslesen (nie gleichzeitig mit einem Auftrag: beide teilen sich den Abbruch-Schalter)
    def dvd_start(self, path):
        path = os.path.abspath(os.path.expanduser(str(path or "").strip().strip('"')))
        if not D.is_dvd(path):
            raise Problem("In diesem Ordner ist keine DVD.")
        with self.lock:
            if self.busy():
                raise Problem("Es läuft noch ein Auftrag. Die DVD kann danach ausgelesen werden.")
            if self.dvd and self.dvd["running"]:
                raise Problem("Es wird schon eine DVD ausgelesen.")
            ff.CANCEL.clear()
            self.dvd = st = dict(running=True, progress=0.0, path=None, error=None)
        self.dvd_worker = threading.Thread(target=self._dvd, args=(path, st), daemon=True)
        self.dvd_worker.start()

    def _dvd(self, path, st):
        end = {}
        try:
            end["path"] = D.convert(path, self.say, lambda f: st.update(progress=f))
        except ff.Cancelled:
            end["error"] = "Abgebrochen."
        except D.DvdError as e:
            end["error"] = str(e)
        except Exception as e:      # noqa: BLE001
            self.say(f"FEHLER: {e}\n{traceback.format_exc()}")
            end["error"] = f"Die DVD konnte nicht ausgelesen werden: {ff.anon(str(e))[:300]}"
        with self.lock:
            st.update(end, running=False)

    def dvd_state(self):
        with self.lock:
            return dict(self.dvd or dict(running=False, progress=0.0, path=None, error="Es wird keine DVD ausgelesen."))

    def dvd_stop(self):
        with self.lock:
            if self.dvd and self.dvd["running"]:
                ff.CANCEL.set()

    # ---- Arbeits-Thread
    def _wait(self, **p):
        ev = threading.Event()
        with self.lock:
            if ff.CANCEL.is_set():
                raise ff.Cancelled()
            self.pending = dict(p, id=secrets.token_hex(4), _event=ev, _answer=None)
            cur = self.pending
        ev.wait()
        with self.lock:
            self.pending = None
        if ff.CANCEL.is_set():
            raise ff.Cancelled()
        return cur["_answer"]

    def _work(self):
        while True:
            with self.lock:
                j = next((j for j in self.jobs if j["status"] == "wartet"), None)
                if j is None:
                    self.worker = None      # unter der Sperre: ein neuer Auftrag startet sicher einen neuen Thread
                    return
                ff.CANCEL.clear()
                j["status"], j["_started"] = "läuft", time.time()
            self._run(j)

    def _run(self, j):
        self.say(f"\n=== {j['name']} ===")

        def progress(d):
            with self.lock:
                j["progress"] = d
        upd = {}
        try:
            r = run_job(j["_job"], self.say, progress, ask=lambda q: self._wait(kind="ask", job=j["id"], text=q),
                        review=lambda data: self._review(j, data))
            res = r["res"]
            col, why = r.get("ampel") or ("gelb", "")
            upd = dict(status="fertig", result=dict(
                output=os.path.basename(r["output"]), folder=os.path.dirname(r["output"]), light=col, why=why,
                warnings=list(r["warnings"]), dur=res["E_dur"], segs=_seg_view(r["segments"]), coarse=_coarse(res)),
                _output=r["output"], _report=r["report"])
        except ff.Cancelled:
            self.say("Abgebrochen.")
            upd = dict(status="abgebrochen")
        except Exception as e:      # noqa: BLE001 – jeder Fehler gehört zum Auftrag, die Warteschlange läuft weiter
            self.say(f"FEHLER: {e}\n{traceback.format_exc()}")
            upd = dict(status="Fehler", error=ff.anon(str(e)).strip()[:1500])
        finally:
            with self.lock:
                self.review = self.pending = None
                j.update(upd, progress=None)

    # ---- Kontrolle vor dem Schreiben
    def _review(self, j, data):
        with tempfile.TemporaryDirectory(prefix="dubsync_") as td:
            data["_dir"] = td
            with self.review_lock:
                self.review = data
            try:
                ok = self._wait(kind="review", job=j["id"], view=self._review_view(data))
            finally:
                with self.review_lock:
                    self.review = None
        if not ok:
            raise ff.Cancelled()
        return [{k: v for k, v in s.items() if k != "orig_a"} for s in data["segs"]]

    @staticmethod
    def _review_view(d):
        segs, spots = d["segs"], []
        for i in range(1, len(segs)):
            L, R = segs[i - 1], segs[i]
            why = []
            m = R.get("moved_in") or L.get("moved_out")
            if m and m.get("de_speech"):
                why.append("Der Wechsel liegt mitten in Sprache")
            if R.get("level_jump") is not None:
                why.append(f"Die Lautstärke springt um {abs(R['level_jump']):.0f} dB")
            if R.get("video_bad") or L.get("video_bad"):
                why.append("Das Bild passt nicht zur Referenz")
            if why:
                spots.append(dict(t=R["a"], why=". ".join(why) + "."))
        col, why = d.get("ampel") or ("gelb", "")
        return dict(dur=d["res"]["E_dur"], segs=_seg_view(segs), spots=spots, light=col, why=why,
                    ref_name=d["rn"], adj_name=d["an"], coarse=_coarse(d["res"]), editable=d.get("rebuild") is not None,
                    frames=dict(ref=bool(d["frames"].get("en_video")), adj=bool(d["frames"].get("de_video"))),
                    checks=[dict(id=c["id"], title=c["title"], detail=c["detail"], a=c["a"], b=c["b"], choice=c["choice"],
                                 default=c["default"], opts=[dict(key=o["key"], label=o["label"]) for o in c["opts"]])
                            for c in d.get("checks") or []])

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
            old, c["choice"] = c["choice"], key
            try:
                d["segs"] = d["rebuild"]()
            except Exception as e:      # noqa: BLE001
                c["choice"] = old
                raise Problem(f"Änderung nicht möglich: {e}") from e
            view = self._review_view(d)
            with self.lock:
                if self.pending and self.pending["kind"] == "review":
                    self.pending["view"] = view
            return view

    def accept(self):
        with self.review_lock, self.lock:
            self._cur_review()
            self.pending["_answer"] = True
            self.pending["_event"].set()

    def _time(self, d, t):
        try:
            t = float(t)
        except (TypeError, ValueError):
            raise Problem("Ungültige Zeitangabe.") from None
        if not 0 <= t <= d["res"]["E_dur"]:
            raise Problem("Ungültige Zeitangabe.")
        return t

    def sound(self, t):
        with self.review_lock:
            d = self._cur_review()
            t = self._time(d, t)
            p = os.path.join(d["_dir"], "stelle.wav")
            render_at(d["res"], d["segs"], t, p)
            with open(p, "rb") as f:
                return f.read()

    def frame(self, t, side):
        with self.review_lock:
            d = self._cur_review()
            t, fi = self._time(d, t), d["frames"]
            if side == "ref":
                path, at = fi.get("en_video"), t + fi.get("en_off", 0.0)
            else:
                # Zeigt, was die anzupassende Fassung hier hätte – auch wenn gerade der Ton der Referenz gewählt ist
                pool = [s for s in list(d["segs"]) + list(d["res"].get("base") or []) if s["src"] == "de"]
                s = next((s for s in pool if s["a"] <= t < s["b"]), None) or \
                    min(pool, key=lambda s: min(abs(s["a"] - t), abs(s["b"] - t)), default=None)
                path = fi.get("de_video") if s else None
                at = (t + s["d"]) / (fi.get("ratio") or 1.0) + fi.get("de_off", 0.0) if s else 0.0
        if not path or at < 0:
            raise Problem("An dieser Stelle gibt es kein Bild.")
        p = subprocess.run([ff.FFMPEG, "-v", "error", "-nostdin", "-ss", f"{at:.3f}", "-i", path, "-map", "0:V:0",
                            "-frames:v", "1", "-vf", "scale=480:-2", "-f", "image2pipe", "-c:v", "mjpeg", "-q:v", "4",
                            "pipe:1"], capture_output=True, check=False, timeout=60, **ff._POPEN_KW)
        if not p.stdout:
            raise Problem("An dieser Stelle gibt es kein Bild.")
        return p.stdout


def make_job(d):
    kw = {}
    for k, allowed in CHOICES.items():
        if k in d:
            if d[k] not in allowed:
                raise Problem(f"Ungültige Einstellung: {k}")
            kw[k] = d[k]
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
    out = os.path.abspath(os.path.expanduser(str(d.get("out_dir") or en["dir"])))
    if not os.path.isdir(out):
        raise Problem("Den Zielordner gibt es nicht.")
    name = str(d.get("out_name") or "")
    if name.strip() and not safe_name(name):
        raise Problem("Der Dateiname ist ungültig.")
    if kw.get("mux_mkv", True) and not en["video"]:
        kw["mux_mkv"] = False           # Referenz ist nur eine Tonspur
    data = _read_json(_data_file("browser_einstellungen.json"))
    data.update({k: kw[k] for k in KEEP if k in kw and k in d}, last_dir=en["dir"])
    if "mux_mkv" in d:
        data["mux_mkv"] = bool(d["mux_mkv"])
    _write_json(_data_file("browser_einstellungen.json"), data)
    return Job(en_path=en["path"], en_track=te, de_path=de["path"], de_track=td, out_dir=out, out_name=name, **kw)


def config():
    saved = _read_json(_data_file("browser_einstellungen.json"))
    dflt = {f.name: f.default for f in dataclasses.fields(Job)}
    st = {k: saved.get(k, dflt[k]) for k in KEEP}
    for k, allowed in CHOICES.items():
        if st[k] not in allowed:
            st[k] = dflt[k]
    try:
        ff.check_tools()
        problem = None
    except RuntimeError as e:
        problem = str(e)
    return dict(version=VERSION, settings=st, last_dir=saved.get("last_dir", ""), formats=O.FORMAT_NAMES,
                langs=[[l[1], l[0]] for l in TR.LANGS], problem=problem)


# ---------------------------------------------------------------------------- Server
class Handler(BaseHTTPRequestHandler):
    server_version, sys_version = "DubSync", ""
    protocol_version = "HTTP/1.1"
    timeout = 60

    def log_message(self, *a):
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
            self.close_connection = True
            self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)

    def _handle(self, method):
        srv = self.server
        u = urlsplit(self.path)
        if self.headers.get("Host", "") not in (f"127.0.0.1:{srv.server_port}", f"localhost:{srv.server_port}"):
            return self._send(403, dict(error="Unbekannte Adresse."))
        if method == "GET" and u.path in STATIC:
            name, ctype = STATIC[u.path]
            with open(os.path.join(WEB, name), "rb") as f:
                return self._send(200, f.read(), ctype)
        if not u.path.startswith("/api/"):
            return self._send(404, dict(error="Nicht gefunden."))
        key = self.headers.get("X-DubSync", "").encode("utf-8", "replace")
        if not hmac.compare_digest(key, srv.key.encode()):
            return self._send(403, dict(error="Kein Zugriff. Bitte DubSync über die Startdatei öffnen."))
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        fn = ROUTES.get((method, u.path[5:]))
        if fn is None:
            return self._send(404, dict(error="Nicht gefunden."))
        try:
            if method == "POST":
                n = int(self.headers.get("Content-Length") or 0)
                if not 0 <= n <= 1 << 16:
                    return self._send(413, dict(error="Anfrage zu groß."))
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
        self._guard("POST")


def _open(srv, q):
    j = srv.queue.get(q["job"])
    if j["status"] != "fertig":
        raise Problem("Der Auftrag ist noch nicht fertig.")
    what = q["what"]
    open_path(j["_report"] if what == "report" else j["_output"], reveal=what == "folder")


def _quit(srv, q):
    if srv.queue.busy() and not q.get("force"):
        raise Problem("Es läuft noch ein Auftrag.")
    ff.CANCEL.set()
    threading.Timer(0.3, srv.shutdown).start()


ROUTES = {
    ("GET", "config"): lambda s, q: config(),
    ("GET", "state"): lambda s, q: s.queue.state(int(q.get("since", 0))),
    ("GET", "browse"): lambda s, q: browse(q.get("path")),
    ("GET", "search"): lambda s, q: search(q.get("path"), q.get("q"), q.get("kind") == "dir"),
    ("GET", "inspect"): lambda s, q: inspect(q.get("path")),
    ("GET", "name"): lambda s, q: dict(name=default_name(q["en"], q["lang"], q["de"])),
    ("GET", "sound"): lambda s, q: (s.queue.sound(q.get("t")), "audio/wav"),
    ("GET", "frame"): lambda s, q: (s.queue.frame(q.get("t"), q.get("side")), "image/jpeg"),
    ("GET", "dvd"): lambda s, q: s.queue.dvd_state(),
    ("POST", "dvd"): lambda s, q: s.queue.dvd_start(q.get("path")),
    ("POST", "dvd_stop"): lambda s, q: s.queue.dvd_stop(),
    ("POST", "add"): lambda s, q: dict(id=s.queue.add(q)),
    ("POST", "remove"): lambda s, q: s.queue.remove(q["job"]),
    ("POST", "cancel"): lambda s, q: s.queue.cancel(q["job"]),
    ("POST", "retry"): lambda s, q: s.queue.retry(q["job"]),
    ("POST", "answer"): lambda s, q: s.queue.answer(q["id"], q["value"]),
    ("POST", "choose"): lambda s, q: s.queue.choose(q["check"], q["key"]),
    ("POST", "accept"): lambda s, q: s.queue.accept(),
    ("POST", "open"): _open,
    ("POST", "quit"): _quit,
}


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = os.name != "nt"       # unter Windows hieße das: Port mit anderen teilen

    def __init__(self, port):
        super().__init__(("127.0.0.1", port), Handler)
        self.key = secrets.token_urlsafe(24)
        self.queue = Queue()

    @property
    def url(self):
        return f"http://127.0.0.1:{self.server_port}/#{self.key}"


def make_server(port=PORT):
    for p in [*range(port, port + 20), 0]:      # belegt -> nächster, notfalls irgendein freier Port
        try:
            return Server(p)
        except OSError:
            continue
    raise RuntimeError("Kein freier Port gefunden.")


def _running():
    """Läuft die Browser-Version schon? Dann deren Adresse, sonst None."""
    d = _read_json(_data_file("browser.json"))
    try:
        port, key = int(d["port"]), str(d["key"])
        rq = urllib.request.Request(f"http://127.0.0.1:{port}/api/config", headers={"X-DubSync": key})
        # ohne Proxy: es geht nur um den eigenen Rechner
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(rq, timeout=2) as r:
            return f"http://127.0.0.1:{port}/#{key}" if r.status == 200 else None
    except (KeyError, ValueError, OSError):
        return None


def main(argv=()):
    show = "--no-open" not in argv
    B.enable_crash_log()
    url = _running()
    if url:
        print("DubSync läuft schon und wird im Browser geöffnet.")
        if show:
            webbrowser.open(url)
        return
    srv = make_server()
    path = _data_file("browser.json")
    _write_json(path, dict(port=srv.server_port, key=srv.key))
    print(f"DubSync läuft im Browser:\n  {srv.url}\n\nZum Beenden dieses Fenster schließen oder Strg+C drücken.", flush=True)
    if show:
        webbrowser.open(srv.url)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        ff.CANCEL.set()
        w = srv.queue.worker
        if w is not None:
            for j in srv.queue.jobs:
                srv.queue.cancel(j["id"])
            w.join(10)                          # Zwischendateien aufräumen lassen
        if srv.queue.dvd_worker is not None:
            srv.queue.dvd_worker.join(10)
        srv.server_close()
        if _read_json(path).get("key") == srv.key:
            os.remove(path)


if __name__ == "__main__":
    main(sys.argv[1:])
