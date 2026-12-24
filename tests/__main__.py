"""Alle Tests, die Dateien gleichzeitig:  .venv/bin/python tests   (einzeln: … python tests spuren sync)"""
import glob
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))


def one(f):
    t = time.time()
    p = subprocess.run([sys.executable, "-W", "ignore::ResourceWarning", f], capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=HERE, check=False)
    return f, p.returncode, p.stderr, time.time() - t


files = sorted(glob.glob(os.path.join(HERE, "test_*.py")))
if sys.argv[1:]:
    files = [f for f in files if os.path.basename(f)[5:-3] in sys.argv[1:]]
bad = not files
with ThreadPoolExecutor(3) as ex:
    for f, rc, err, dt in ex.map(one, files):
        last = err.strip().splitlines()[-1] if err.strip() else ""
        print(f"{'✓' if rc == 0 else '✗'} {os.path.basename(f):22} {dt:5.0f} s   {last}", flush=True)
        if rc:
            bad = True
            print(err)
sys.exit(bad)
