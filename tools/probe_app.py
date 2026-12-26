"""Fertige App von außen prüfen: Seite abrufen, ffmpeg per Knopf laden, Selbsttest rechnen, beenden. Für die Bauten auf GitHub.

    python tools/probe_app.py PROGRAMM"""
import glob
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request as u

data = tempfile.mkdtemp(prefix="dubsync_probe_")
env = dict(os.environ, APPDATA=data)
p = subprocess.Popen([sys.argv[1], "--browser", "--no-open"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
found = []
for _ in range(120):
    found = [f for d in (data, os.path.dirname(os.path.abspath(sys.argv[1]))) for f in glob.glob(os.path.join(d, "**", "browser.json"), recursive=True)]
    if found:
        break
    if p.poll() is not None:
        sys.exit(f"Das Programm endete sofort (Code {p.returncode}).")
    time.sleep(1)
else:
    sys.exit("Das Programm ist nach zwei Minuten nicht bereit.")
with open(found[0], encoding="utf-8") as f:
    d = json.load(f)


def api(name, body=None):
    r = u.Request(f"http://127.0.0.1:{d['port']}/api/{name}", None if body is None else json.dumps(body).encode(), {"X-DubSync": d["key"], "Content-Type": "application/json"})
    with u.urlopen(r, timeout=60) as a:
        return json.load(a)


def work(name):
    """Nebenaufgabe starten und abwarten"""
    api(name, {})
    while (s := api("side"))["running"]:
        time.sleep(1)
    print(f"--- {name}: {s['error'] or 'ohne Fehler'}")
    return s


ok = False
try:
    with u.urlopen(f"http://127.0.0.1:{d['port']}/", timeout=30) as a:
        assert b"DubSplice" in a.read()
    c = api("config")
    print("ffmpeg fehlt, Angebot:", c["get_ffmpeg"])
    if c["get_ffmpeg"]:
        assert not work("get_ffmpeg")["error"]
        assert api("config")["get_ffmpeg"] is None
    s = work("selftest")
    print("\n".join(str(x) for x in (s["result"] or {}).get("lines", [])))
    ok = bool(s["result"] and s["result"]["ok"])
finally:
    try:
        api("quit", {"force": True})
    except OSError:
        pass
sys.exit(0 if ok else 1)
