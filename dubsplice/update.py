"""Neue Version einspielen: laden, Prüfsumme vergleichen, austauschen, neu starten. Nur für das fertige Programm, nur auf Knopfdruck.

Welche Fassung die neueste ist, steht samt Prüfsumme in version.json im Projekt, getrennt von den Dateien selbst. Ein laufendes Programm kann sich nicht
ersetzen: Das neue wird daneben ausgepackt, wartet, bis das alte beendet ist, und nimmt dann dessen Platz ein. Eigene Dateien (ffmpeg, Modelle, Einstellungen)
bleiben. Geht etwas schief, kommt das alte zurück."""
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
import zipfile

from . import branding as B, download as DL, ff, getff as GF, version as V

NEWS_URL = V.UPDATE_URL.rsplit("/", 1)[0] + "/dubsplice/web/news.json"
HOME = "https://github.com/Mrhexan/DubSplice/releases/download/"
OLD, NEW = ".DubSplice.alt", ".DubSplice.neu"
OWN = ("ffmpeg", "modelle", "cuda", "dubsplice-daten")          # gehört dem Benutzer, wird nie ersetzt, auch wenn ein Paket so einen Ordner enthielte
NOTE = "neue_version.json"                      # Ergebnis des Austauschs, für den nächsten Start


def build():
    """Angaben des fertigen Programms: dict(system, arch, commit, time), sonst None"""
    for d in (ff.app_dir(), os.path.join(os.path.dirname(os.path.abspath(__file__)), "res")):
        try:
            with open(os.path.join(d, "paket.json"), encoding="utf-8") as f:
                b = json.load(f)
            return b if isinstance(b, dict) and b.get("time") else None
        except (OSError, ValueError):
            continue
    return None


def _json(url):
    with DL.open_url(urllib.request.Request(url, headers={**DL.UA, "Cache-Control": "no-cache"}), timeout=10) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def news():
    """Mitgelieferte Neuigkeiten, neueste zuerst: [dict(time, de, en, in)]. in: Rubrik je Zeile, frühere Versionen übergehen sie"""
    try:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "web", "news.json"), encoding="utf-8") as f:
            return _clean(json.load(f))
    except (OSError, ValueError):
        return []


def _clean(xs):
    out = [dict(time=float(x["time"]), **{k: [str(t)[:300] for t in x.get(k) or []][:12] for k in ("de", "en", "in")}) for x in xs if isinstance(x, dict) and isinstance(x.get("time"), (int, float))]
    return sorted(out, key=lambda x: -x["time"])[:30]


def check():
    """Gibt es Neues? dict(new, mb, news, packaged). packaged: lässt sich gleich einspielen"""
    me, all_ = build(), _json(V.UPDATE_URL)
    b = (all_.get("builds") or {}).get(f"{me['system']}-{me['arch']}") if me else None
    if b and not (isinstance(b.get("url"), str) and b["url"].startswith(HOME) and len(str(b.get("sha256"))) == 64 and b.get("time")):
        b = None
    since = me["time"] if me else max((x["time"] for x in news()), default=0)
    new = bool(b and b["time"] > since) if me else any(x["time"] > since for x in _clean(_json(NEWS_URL)))
    if not new:
        return dict(new=False)
    fresh = [x for x in _clean(_json(NEWS_URL)) if x["time"] > since and (not b or x["time"] <= b["time"])]
    return dict(new=True, packaged=bool(b), mb=round(b["mb"]) if b else None, news=fresh, build=b)


def place():
    """Was ausgetauscht wird: der Programmordner unter Windows, das App-Paket auf dem Mac. RuntimeError, wenn es dort nicht geht."""
    p = ff.app_dir()
    if B.M.MAC:
        p = os.path.dirname(os.path.dirname(p))
        if "/AppTranslocation/" in p:
            raise RuntimeError("macOS führt DubSplice gerade aus einem gesperrten Ordner aus. Ziehe die App in den Ordner „Programme“, öffne sie dort und versuche es noch einmal.")
    home = os.path.dirname(p) if B.M.MAC else p
    if not os.access(home, os.W_OK):
        raise RuntimeError(f"In diesen Ordner darf DubSplice nicht schreiben: {home}")
    return p, home


def stage(b, say=lambda f, t="": None):
    """Laden, prüfen, daneben auspacken. Rückgabe: Pfad des neuen Programms"""
    _, home = place()
    if shutil.disk_usage(home).free < b["mb"] * 6e6:
        raise RuntimeError("Dafür ist zu wenig Platz auf dem Laufwerk.")
    to = os.path.join(home, NEW)
    shutil.rmtree(to, ignore_errors=True)
    os.makedirs(to)
    z = os.path.join(to, "neu.zip")
    try:
        try:
            DL.fetch(b["url"], z, "Neue Version", lambda d, t, speed, eta: say(min(0.85, 0.85 * d / (t or b["mb"] * 1e6)), DL.status_text("Neue Version", d, t, speed, eta)))
        except (OSError, RuntimeError) as e:
            raise RuntimeError(f"Die neue Version ließ sich nicht laden ({getattr(e, 'reason', None) or e}). Prüfe die Verbindung und versuche es noch einmal.") from None
        say(0.87, "Prüfsumme wird verglichen")
        if GF._sum(z) != b["sha256"]:
            raise RuntimeError("Die geladene Datei ist nicht die erwartete. Sie wurde verworfen und nicht gestartet.")
        say(0.9, "Wird ausgepackt")
        if B.M.MAC:                             # ditto erhält Verknüpfungen, Rechte und Unterschrift der App
            app = os.path.join(to, "DubSplice.app")
            subprocess.run(["/usr/bin/ditto", "-x", "-k", z, to], check=True, capture_output=True)
            subprocess.run(["/usr/bin/codesign", "--verify", "--deep", "--strict", app], check=True, capture_output=True)
        else:
            app = os.path.join(to, "DubSplice")
            with zipfile.ZipFile(z) as f:
                if any(n.startswith(("/", "\\")) or ".." in n.replace("\\", "/").split("/") or ":" in n for n in f.namelist()):
                    raise RuntimeError("Das geladene Archiv ist fehlerhaft.")
                f.extractall(to)
        os.remove(z)
        if not os.path.exists(program(app)[0]):
            raise RuntimeError("Das geladene Archiv ist fehlerhaft.")
    except BaseException as e:
        shutil.rmtree(to, ignore_errors=True)
        if isinstance(e, (subprocess.CalledProcessError, zipfile.BadZipFile)):
            raise RuntimeError("Das geladene Archiv ist fehlerhaft.") from None
        raise
    say(1.0, "Fertig")
    return app


def program(app):
    """Startbefehl eines Programmordners oder App-Pakets"""
    return [os.path.join(app, "Contents", "MacOS", "DubSplice")] if B.M.MAC else [os.path.join(app, "python", "pythonw.exe"), os.path.join(app, "DubSplice.pyw")]


_FREE = dict(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def hand_over():
    """Das ausgepackte neue Programm starten: Es wartet auf das Ende dieses Prozesses und tauscht dann aus."""
    old, home = place()
    app = os.path.join(home, NEW, "DubSplice.app" if B.M.MAC else "DubSplice")
    if not os.path.exists(program(app)[0]):
        raise RuntimeError("Die neue Version ist noch nicht geladen.")
    kw = dict(creationflags=0x00000008) if os.name == "nt" else dict(start_new_session=True)        # DETACHED_PROCESS: überlebt das Ende des alten
    subprocess.Popen([*program(app), "--swap", old, str(os.getpid())], cwd=home, **_FREE, **kw)


def _gone(pid, most=90):
    """Warten, bis der alte Prozess zu Ende ist"""
    if os.name == "nt":
        import ctypes
        k = ctypes.windll.kernel32
        k.OpenProcess.restype = ctypes.c_void_p
        h = k.OpenProcess(0x00100000, False, pid)               # SYNCHRONIZE
        if not h:
            return True
        done = k.WaitForSingleObject(ctypes.c_void_p(h), int(most * 1000)) == 0
        k.CloseHandle(ctypes.c_void_p(h))
        return done
    for _ in range(int(most * 5)):
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        time.sleep(0.2)
    return False


def _patient(fn, *a):
    """Virenschutz und Suche halten Dateien unter Windows kurz fest: ein paar Mal versuchen"""
    for n in range(20):
        try:
            return fn(*a)
        except OSError:
            if n == 19:
                raise
            time.sleep(0.5)


def exchange(new, old):
    """new an die Stelle von old setzen. Unter Windows nur, was zum neuen Paket gehört: Was sonst im Ordner liegt, bleibt. Bei einem Fehler kommt alles zurück."""
    home = os.path.dirname(old) if B.M.MAC else old
    aside = os.path.join(home, OLD)
    shutil.rmtree(aside, ignore_errors=True)
    os.makedirs(aside, exist_ok=True)
    pairs = [(new, old)] if B.M.MAC else [(os.path.join(new, n), os.path.join(old, n)) for n in sorted(os.listdir(new)) if n.lower() not in OWN]
    moved, made = [], []
    before = os.path.join(old, "dubsync")       # so hieß der Programmordner bis Ende 2026
    try:
        if not B.M.MAC and os.path.isdir(before) and os.path.isdir(os.path.join(new, "dubsplice")):
            _patient(os.rename, before, os.path.join(aside, "dubsync"))
            moved.append((os.path.join(aside, "dubsync"), before))
        for src, dst in pairs:
            if os.path.lexists(dst):
                keep = os.path.join(aside, os.path.basename(dst))
                _patient(os.rename, dst, keep)
                moved.append((keep, dst))
            made.append(dst)
            if B.M.MAC:
                os.rename(src, dst)
            else:                               # das neue läuft selbst von dort, deshalb kopieren
                shutil.copytree(src, dst) if os.path.isdir(src) else shutil.copy2(src, dst)
    except BaseException:
        for dst in made:
            shutil.rmtree(dst, ignore_errors=True) if os.path.isdir(dst) and not os.path.islink(dst) else os.path.lexists(dst) and os.remove(dst)
        for keep, dst in reversed(moved):
            os.rename(keep, dst)
        raise


def swap(old, pid):
    """Läuft im neuen Programm: warten, austauschen, neu starten"""
    new = os.path.dirname(os.path.dirname(ff.app_dir())) if B.M.MAC else ff.app_dir()
    note = {}
    try:
        if not _gone(int(pid)):
            raise RuntimeError("Das alte DubSplice ließ sich nicht beenden.")
        exchange(new, old)
    except (OSError, RuntimeError, ValueError) as e:
        note = dict(error=f"Die neue Version ließ sich nicht einspielen, die bisherige läuft weiter. {ff.anon(str(e))[:300]}")
    try:
        with open(os.path.join(B.data_dir(), NOTE), "w", encoding="utf-8") as f:
            json.dump(note, f)
    except OSError:
        pass
    own = ["--env", "APPDATA=" + os.environ["APPDATA"]] if os.environ.get("APPDATA") else []        # eigener Datenordner: „open“ reicht die Umgebung nicht weiter
    subprocess.Popen(["/usr/bin/open", "-n", *own, old] if B.M.MAC else program(old), cwd=os.path.dirname(old), **_FREE)


def after():
    """Beim Start: Reste wegräumen. Rückgabe: Fehlertext des letzten Austauschs oder None"""
    p, note = os.path.join(B.data_dir(), NOTE), None
    try:
        with open(p, encoding="utf-8") as f:
            note = json.load(f).get("error")
        os.remove(p)
    except (OSError, ValueError, AttributeError):
        pass
    if build():
        home = os.path.dirname(os.path.dirname(os.path.dirname(ff.app_dir()))) if B.M.MAC else ff.app_dir()
        for n in (OLD, NEW):
            shutil.rmtree(os.path.join(home, n), ignore_errors=True)
    return note
