"""Neue Version einspielen, von außen geprüft: Das fertige Programm startet, bekommt eine „neuere“ Kopie von sich hingelegt und muss sich damit ersetzen. Für die Bauten auf GitHub.

    python tools/probe_update.py ORDNER_ODER_APP [NEUE_FASSUNG]        (die erste wird verändert, also eine Kopie nehmen)

Mit NEUE_FASSUNG wird der echte Fall geprüft: von einer schon veröffentlichten Fassung auf diese. Einstellungen müssen dabei mitkommen."""
import atexit
import glob
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request as u

app = os.path.abspath(sys.argv[1])
fresh = os.path.abspath(sys.argv[2]) if len(sys.argv) > 2 else None
mac = sys.platform == "darwin"
home = os.path.dirname(app) if mac else app
data, room = (tempfile.mkdtemp(prefix="dubsplice_probe_") for _ in range(2))
for x in (data, room):
    atexit.register(shutil.rmtree, x, ignore_errors=True)               # sonst bleibt je Lauf ein halbes GB liegen
env = dict(os.environ, APPDATA=data)
cmd = [os.path.join(app, "Contents", "MacOS", "DubSplice")] if mac else [os.path.join(app, "python", "pythonw.exe"), os.path.join(app, "DubSplice.pyw")]


def stamp(p, new=None):
    """Zeitangabe in paket.json lesen oder setzen"""
    f = next(x for x in glob.glob(os.path.join(p, "**", "paket.json"), recursive=True) if not os.path.islink(x))
    with open(f, encoding="utf-8") as g:
        d = json.load(g)
    if new:
        with open(f, "w", encoding="utf-8") as g:
            json.dump(dict(d, time=new), g)
    return d["time"]


def info(old=0.0):
    """Zugang des laufenden Programms, sobald die Datei neuer ist als old. Der Schlüssel selbst bleibt über einen Neustart gleich."""
    for _ in range(180):
        for f in glob.glob(os.path.join(data, "**", "browser.json"), recursive=True):
            try:
                with open(f, encoding="utf-8") as g:
                    d = dict(json.load(g), since=os.path.getmtime(f))
            except (ValueError, OSError):
                continue
            if d["since"] > old:
                return d
        time.sleep(0.5)
    sys.exit("DubSplice ist nicht wieder da.")


def api(d, name, body=None):
    r = u.Request(f"http://127.0.0.1:{d['port']}/api/{name}", None if body is None else json.dumps(body).encode(), {"X-DubSplice": d["key"], "X-DubSync": d["key"], "Content-Type": "application/json"})
    with u.urlopen(r, timeout=60) as a:
        return json.load(a)


spare = os.path.join(room, os.path.basename(app))
shutil.copytree(fresh or app, spare, symlinks=True)
want = stamp(spare) if fresh else 2000000000
if not fresh:
    stamp(spare, want)
if mac and not fresh:
    subprocess.run(["codesign", "--force", "--deep", "-s", "-", spare], check=True, capture_output=True)
own = os.path.join(home, "modelle" if not mac else "eigen", "bleibt.txt")               # Dateien des Benutzers daneben
os.makedirs(os.path.dirname(own), exist_ok=True)
open(own, "w").close()
p = subprocess.Popen([*cmd, "--browser", "--no-open"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
threading.Thread(target=p.wait, daemon=True).start()
a = info()
time.sleep(2)
with open(glob.glob(os.path.join(data, "*", "browser.json"))[0].replace("browser.json", "gemerkt.txt"), "w") as f:        # was in den Einstellungen liegt, muss danach noch da sein
    f.write("x")
shutil.copytree(spare, os.path.join(home, ".DubSplice.neu", "DubSplice.app" if mac else "DubSplice"), symlinks=True)
t = time.time()
api(a, "update_restart", {})
b = info(a["since"])
time.sleep(2)
note, now = api(b, "config")["update_note"], stamp(app)
rest = [n for n in os.listdir(home) if n.startswith(".DubSplice")]
kept = glob.glob(os.path.join(data, "DubSplice", "gemerkt.txt"))
rest += [n for n in ("dubsync",) if not mac and os.path.isdir(os.path.join(app, n))]
print(f"--- Neue Version: {'eingespielt' if now == want else 'NICHT eingespielt'} in {time.time() - t:.0f} s, Fehler: {note}, Reste: {rest}, eigene Dateien: {os.path.exists(own)}, Einstellungen: {bool(kept)}")
api(b, "quit", {"force": True})
sys.exit(0 if now == want and not note and not rest and kept and os.path.exists(own) else 1)
