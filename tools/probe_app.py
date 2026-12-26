"""Fertige App von außen prüfen: Seite abrufen, ffmpeg per Knopf laden, Selbsttest rechnen, beenden. Für die Bauten auf GitHub.

    python tools/probe_app.py PROGRAMM [DATEI]

Bei einer .bat wird für den Zugang der KI-Programme (MCP) das Python daneben gestartet, so wie es deren Eintrag tut."""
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
cmd = sys.argv[1:]
by_bat = cmd[0].lower().endswith(".bat")            # die Startdatei kehrt sofort zurück, DubSplice läuft daneben weiter
p = subprocess.Popen([*(["cmd", "/c"] if by_bat else []), *cmd, "--browser", "--no-open"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
found = []
for _ in range(120):
    found = [f for d in (data, os.path.dirname(os.path.abspath(sys.argv[1]))) for f in glob.glob(os.path.join(d, "**", "browser.json"), recursive=True)]
    if found:
        break
    if p.poll() is not None and not by_bat:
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
# Zugang für KI-Programme: Unter Windows hat die App keine Konsole, Ein- und Ausgabe müssen trotzdem ankommen
here = os.path.dirname(os.path.abspath(cmd[0]))
q = subprocess.Popen([*([os.path.join(here, "python", "python.exe"), os.path.join(here, "DubSplice.pyw")] if by_bat else cmd), "--mcp"], env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
try:
    out, _ = q.communicate(b'{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18"}}\n', timeout=120)
except subprocess.TimeoutExpired:
    q.kill()
    out = b""
talks = b'"dubsplice"' in out
print("--- MCP:", "antwortet" if talks else f"keine Antwort ({out[:200]!r})")
sys.exit(0 if ok and talks else 1)
