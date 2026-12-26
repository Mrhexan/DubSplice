"""Messstand für das Tempo: Wie lange brauchen die Bausteine auf diesem Rechner? Alles an einem künstlichen Film, ohne eigene Dateien.

    .venv/bin/python tools/tempo.py                  messen
    .venv/bin/python tools/tempo.py --mit alt.json   mit einer früheren Messung vergleichen
    .venv/bin/python tools/tempo.py --json neu.json  Werte speichern
"""
import argparse
import json
import os
import platform
import sys
import tempfile
import time

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "tests")]
os.environ.setdefault("APPDATA", tempfile.mkdtemp(prefix="dubsplice_tempo_"))         # nicht den eigenen Zwischenspeicher benutzen
from hilfe import SR, film, job, movie, run, write              # noqa: E402
from dubsplice import analysis as A, control as CT, ff, scenes as SC, speech as SP, video as V   # noqa: E402


def clock(fn):
    t = time.perf_counter()
    r = fn()
    return time.perf_counter() - t, r


def measure():
    out = {}
    with tempfile.TemporaryDirectory(prefix="dubsplice_tempo_") as td:
        en, de = film(3)
        a, b = movie(os.path.join(td, "a.mkv"), en, 5), movie(os.path.join(td, "b.mkv"), np.concatenate([de[:60 * SR], de[64 * SR:]]), 5)
        long = write(os.path.join(td, "lang.flac"), np.tile(de, 8))                    # 20 Minuten
        out["Ton lesen (20 min)"], x = clock(lambda: ff.read_all_mono(long, 0, 8000))
        out["Tonmerkmale (20 min)"], _ = clock(lambda: A.features(x))
        out["Stimmen suchen (20 min)"], v = clock(lambda: CT.voice(x))
        out["Klang je Stelle (20 min)"], _ = clock(lambda: SC.measure(long, 0, v))
        i = ff.probe(a)
        out["Bilder lesen (2,5 min)"], _ = clock(lambda: V.fingerprints(a, i))
        if SP.whisper_available():
            try:
                m = SP.get_model("small", lambda s: None)
                y = SP.resample_to_16k(x[:8000 * 60], 8000)
                list(m.transcribe(y, language="de")[0])                               # aufwärmen
                out["Mitschreiben (1 min)"], _ = clock(lambda: list(m.transcribe(y, language="de", beam_size=5)[0]))
            except Exception as e:      # noqa: BLE001
                print("Mitschreiben nicht messbar:", e)
        out["Ganzer Auftrag (2,5 min mit Bild)"], _ = clock(lambda: run(job(a, b, td, mux_mkv=True, dialog_check=True, save_project=False)))
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Tempo messen")
    ap.add_argument("--json")
    ap.add_argument("--mit")
    a = ap.parse_args()
    old = json.load(open(a.mit, encoding="utf-8")) if a.mit else {}
    print(f"{platform.system()} {platform.machine()}, {os.cpu_count()} Kerne")
    got = measure()
    for k, s in got.items():
        print(f"{k:<36}{s:7.2f} s" + (f"   vorher {old[k]:.2f} s, {(s / old[k] - 1) * 100:+.0f} %" if k in old else ""))
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump(got, f, ensure_ascii=False, indent=1)
