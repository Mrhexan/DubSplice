"""Alle Tests, die Dateien gleichzeitig:  .venv/bin/python tests   (einzeln: … python tests spuren sync; verteilt auf zwei Rechner: … python tests 1/2)"""
import glob
import os
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))


PARTS = {"sync": 4, "auftrag": 4, "dynamik": 3, "begutachten": 3, "quellen": 3, "lesen": 2, "bild": 2}        # lange Dateien laufen in Stücken nebeneinander


def cut(f):
    """[(Datei, [Tests])]; ohne Tests: die ganze Datei. Jeder Test kommt genau einmal vor."""
    n = PARTS.get(os.path.basename(f)[5:-3], 1)
    names, cls = [], ""
    with open(f, encoding="utf-8") as g:
        for m in re.finditer(r"^class (\w+)|^    def (test_\w+)", g.read(), re.M):
            cls = m[1] or cls
            if m[2]:
                names.append(f"{cls}.{m[2]}")
    return [(f, names[k::n]) for k in range(n)] if n > 1 else [(f, [])]


def one(x):
    f, names = x
    t = time.time()
    p = subprocess.run([sys.executable, "-W", "ignore::ResourceWarning", f, *names], capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=HERE, check=False)
    return f, p.returncode, p.stderr, time.time() - t


files = sorted(glob.glob(os.path.join(HERE, "test_*.py")))
share = next((tuple(map(int, x.split("/"))) for x in sys.argv[1:] if re.fullmatch(r"\d+/\d+", x)), (1, 1))
names = [x for x in sys.argv[1:] if "/" not in x]
if names:
    files = [f for f in files if os.path.basename(f)[5:-3] in names]
bad = not files
jobs = sorted((x for f in files for x in cut(f)), key=lambda x: -PARTS.get(os.path.basename(x[0])[5:-3], 1))           # die langen zuerst
jobs = jobs[share[0] - 1::share[1]]
got = {}
with ThreadPoolExecutor(6 if (os.cpu_count() or 1) >= 12 else 4 if (os.cpu_count() or 1) >= 8 else 3) as ex:
    for f, rc, err, dt in ex.map(one, jobs):
        got.setdefault(f, []).append((rc, err, dt))
        if len(got[f]) < sum(x[0] == f for x in jobs):
            continue
        n = sum(int(m) for _, e, _ in got[f] for m in re.findall(r"^Ran (\d+) test", e, re.M))
        fail = [e for r, e, _ in got[f] if r]
        print(f"{'✗' if fail else '✓'} {os.path.basename(f):22} {max(d for *_, d in got[f]):5.0f} s   {n} Tests", flush=True)
        if fail:
            bad = True
            print("\n".join(fail))
print(f"{sum(int(m) for v in got.values() for _, e, _ in v for m in re.findall(r'^Ran (\d+) test', e, re.M))} Tests, {'mit Fehlern' if bad else 'alle bestanden'}")
sys.exit(bad)
