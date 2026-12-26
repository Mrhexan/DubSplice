"""Neue Version einspielen, von außen geprüft: Das fertige Programm startet, bekommt eine „neuere“ Kopie von sich hingelegt und muss sich damit ersetzen. Für die Bauten auf GitHub.

    python tools/probe_update.py ORDNER_ODER_APP        (wird verändert, also eine Kopie nehmen)"""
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
mac = sys.platform == "darwin"
home = os.path.dirname(app) if mac else app
data = tempfile.mkdtemp(prefix="dubsplice_probe_")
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


def info(old=None):
    for _ in range(180):
        for f in glob.glob(os.path.join(data, "**", "browser.json"), recursive=True):
            try:
                with open(f, encoding="utf-8") as g:
                    d = json.load(g)
            except (ValueError, OSError):
                continue
            if d["key"] != old:
                return d
        time.sleep(0.5)
    sys.exit("DubSplice ist nicht wieder da.")


def api(d, name, body=None):
    r = u.Request(f"http://127.0.0.1:{d['port']}/api/{name}", None if body is None else json.dumps(body).encode(), {"X-DubSplice": d["key"], "Content-Type": "application/json"})
    with u.urlopen(r, timeout=60) as a:
        return json.load(a)


spare = os.path.join(tempfile.mkdtemp(prefix="dubsplice_probe_"), os.path.basename(app))
shutil.copytree(app, spare, symlinks=True)
stamp(spare, 2000000000)
if mac:
    subprocess.run(["codesign", "--force", "--deep", "-s", "-", spare], check=True, capture_output=True)
own = os.path.join(home, "modelle" if not mac else "eigen", "bleibt.txt")               # Dateien des Benutzers daneben
os.makedirs(os.path.dirname(own), exist_ok=True)
open(own, "w").close()
p = subprocess.Popen([*cmd, "--browser", "--no-open"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
threading.Thread(target=p.wait, daemon=True).start()
a = info()
time.sleep(2)
shutil.copytree(spare, os.path.join(home, ".DubSplice.neu", "DubSplice.app" if mac else "DubSplice"), symlinks=True)
t = time.time()
api(a, "update_restart", {})
b = info(a["key"])
time.sleep(2)
note, now = api(b, "config")["update_note"], stamp(app)
rest = [n for n in os.listdir(home) if n.startswith(".DubSplice")]
print(f"--- Neue Version: {'eingespielt' if now == 2000000000 else 'NICHT eingespielt'} in {time.time() - t:.0f} s, Fehler: {note}, Reste: {rest}, eigene Dateien: {os.path.exists(own)}")
api(b, "quit", {"force": True})
sys.exit(0 if now == 2000000000 and not note and not rest and os.path.exists(own) else 1)
