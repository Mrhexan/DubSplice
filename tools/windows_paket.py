"""Fertiges Programm für Windows zusammenstellen: das offizielle Python zum Mitliefern, die Zusatzpakete und unser lesbarer Quelltext. Läuft unter Windows.

    python tools/windows_paket.py ZIELORDNER

Eine eigene EXE gibt es nicht. Ausgeführt wird python.org-Python, signiert von der Python Software Foundation. Der Virenschutz kennt es, und jeder kann nachlesen, was DubSplice tut."""
import io
import json
import os
import platform
import shutil
import subprocess
import sys
import urllib.request
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PYTHON = "3.12.10"                  # die letzte 3.12 mit fertigen Dateien für Windows
START = """@echo off
rem Startet DubSplice im Browser. Ausgefuehrt wird das beigelegte Python (signiert von der Python Software Foundation) mit dem Quelltext in diesem Ordner.
cd /d "%~dp0"
start "" "%~dp0python\\pythonw.exe" "%~dp0DubSplice.pyw" %*
"""

to = os.path.abspath(sys.argv[1])
arch = {"amd64": "amd64", "arm64": "arm64"}[platform.machine().lower()]
if sys.version_info[:2] != (3, 12):
    sys.exit("Die Pakete müssen zum beigelegten Python passen, nötig ist Python 3.12.")
if os.path.exists(to):
    sys.exit("Den Zielordner gibt es schon.")
py = os.path.join(to, "python")
with urllib.request.urlopen(f"https://www.python.org/ftp/python/{PYTHON}/python-{PYTHON}-embed-{arch}.zip") as r, zipfile.ZipFile(io.BytesIO(r.read())) as z:
    z.extractall(py)
# Dieses Python sucht nur, was hier steht: nichts, was sonst auf dem Rechner liegt, mischt sich ein
with open(os.path.join(py, "python312._pth"), "w", encoding="ascii") as f:
    f.write("python312.zip\n.\nLib\\site-packages\n..\nimport site\n")
subprocess.run([sys.executable, "-m", "pip", "install", "-q", "--only-binary", ":all:", "--no-compile", "--target", os.path.join(py, "Lib", "site-packages"),
                "-r", os.path.join(ROOT, "requirements.txt"), "-r", os.path.join(ROOT, "requirements-sprache.txt")], check=True)
shutil.rmtree(os.path.join(py, "Lib", "site-packages", "bin"), ignore_errors=True)          # Startdateien von pip: unsignierte EXE, die niemand braucht
shutil.copytree(os.path.join(ROOT, "dubsplice"), os.path.join(to, "dubsplice"), ignore=shutil.ignore_patterns("__pycache__"))
for n in ("DubSplice.pyw", "LIESMICH.txt", "DRITTANBIETER.txt", "LICENSE", "requirements.txt", "requirements-sprache.txt"):
    shutil.copy2(os.path.join(ROOT, n), to)
with open(os.path.join(to, "DubSplice.bat"), "w", encoding="ascii", newline="\r\n") as f:
    f.write(START)
commit = subprocess.run(["git", "-C", ROOT, "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
with open(os.path.join(to, "paket.json"), "w", encoding="utf-8") as f:
    json.dump(dict(system="windows", arch=arch, python=PYTHON, commit=commit, time=int(subprocess.run(["git", "-C", ROOT, "log", "-1", "--format=%ct"], capture_output=True, text=True, check=True).stdout)), f, indent=1)
exe = [os.path.relpath(os.path.join(d, n), to) for d, _, ns in os.walk(to) for n in ns if n.lower().endswith(".exe")]
size = sum(os.path.getsize(os.path.join(d, n)) for d, _, ns in os.walk(to) for n in ns)
print(f"{to}: {size / 1e6:.0f} MB, {arch}. Programme darin: {', '.join(exe)}")
