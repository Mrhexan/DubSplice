"""Klangvarianten zum Auswählen: dieselbe Stelle eines fertigen Films in mehreren Bearbeitungen, alle gleich laut.

Gleich laut ist wichtig: Von zwei Proben gefällt fast immer die lautere. Gerechnet wird nur der Ausschnitt, nicht der Film. Was dafür über den ganzen
Film gemessen werden müsste, wird aus der Umgebung der Stelle geschätzt; im fertigen Film kann es deshalb eine Spur anders klingen."""
import json
import os
import re
import subprocess
import wave
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from . import air as AI, control as CT, ff, match as MA, refill as RF, restore as RS, store as ST
from .jobs import de_pre, en_pre
from .loudness import integrated_loudness

SR, SECS, SIDE = 48000, 20.0, 25.0      # s: Länge der Probe und Umgebung zum Lernen des Rauschens
LOUD = -20.0                            # LUFS: so laut sind alle Proben
VARIANTS = (("raw", "Unbearbeitet", dict(restore="", clearer=False, air=False)),
            ("hum", "Nur Netzbrummen entfernt", dict(fix_hum=True)),
            ("clicks", "Nur Knackser entfernt", dict(fix_clicks=True)),
            ("balance", "Nur Balance gerade gerückt", dict(fix_balance=True)),
            ("light", "Vorsichtig aufgefrischt", dict(restore="light", clearer=False, air=False)),
            ("bright", "Aufgefrischt und aufgehellt", dict(restore="light", clearer=True, air=False)),
            ("clean", "Kräftig entrauscht", dict(restore="strong", clearer=False, air=False)),
            ("strong", "Kräftig entrauscht und aufgehellt", dict(restore="strong", clearer=True, air=False)),
            ("air", "Dazu Höhen vom Original", dict(restore="strong", clearer=True, air=True)))


class LabError(ValueError):
    """Fehler, dessen Text der Nutzer sehen soll"""


def changes(key):
    """Einstellungen zu einer Variante"""
    got = next((c for k, _, c in VARIANTS if k == key), None)
    if got is None:
        raise LabError("Diese Klangvariante gibt es nicht.")
    return dict(got)


def _read(path, rel, start, secs, pre=(), ch=2):
    """secs Sekunden ab start (Zeit der Datei), vorn mit Stille aufgefüllt, wenn start vor dem Anfang liegt"""
    cut = max(0.0, start)
    cmd = [ff.FFMPEG, "-v", "error", "-nostdin", "-ss", f"{cut:.4f}", "-t", f"{secs - (cut - start):.4f}", "-i", path, "-map", f"0:a:{rel}", *(["-af", ",".join(pre)] if pre else []),
           "-ac", str(ch), "-ar", str(SR), "-f", "f32le", "-"]
    x = np.frombuffer(subprocess.run(cmd, capture_output=True, check=False, **ff._POPEN_KW).stdout, np.float32).reshape(-1, ch).copy()
    return np.concatenate([np.zeros((int((cut - start) * SR), ch), np.float32), x]) if cut > start else x


def _same_loud(x):
    lu = integrated_loudness(x, SR)
    x = x * 10 ** ((LOUD - lu) / 20) if lu is not None else x
    top = float(np.abs(x).max(initial=0))
    return x / top * 0.98 if top > 0.98 else x


def _save(path, x):
    with wave.open(path, "wb") as w:
        w.setnchannels(x.shape[1])
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())
    return path


def make(film, at, folder, say=lambda f, t: None):
    """Proben ab der Zeit at (im fertigen Film) nach folder schreiben. -> [dict(key, name, path)], zuletzt das Original"""
    got = RF.project_of(film)
    if not got:
        raise LabError("Zu diesem Film gibt es keine Projektdatei mehr. Passe ihn neu an, dann lässt sich der Klang auswählen.")
    with open(got[0], encoding="utf-8") as f:
        d = json.load(f)
    job, segs, k = ST.job_from(d["job"]), d["segs"], d["ratio"][0] / d["ratio"][1]
    for p in (job.en_path, job.de_path):
        if not os.path.isfile(p):
            raise LabError("Diese Quelle ist nicht mehr da, wo sie war: " + os.path.basename(p))
    da, ea = ff.probe(job.de_path)["audio"][job.de_track], ff.probe(job.en_path)["audio"][job.en_track]
    at = min(max(0.0, float(at) + got[1]), max(0.0, d["E_dur"] - SECS))
    s = max((s for s in segs if s["src"] == "de" and not s.get("room") and not s.get("alt")), key=lambda s: min(s["b"], at + SECS) - max(s["a"], at), default=None)
    if s is None or min(s["b"], at + SECS) - max(s["a"], at) < 4:
        raise LabError("An dieser Stelle läuft kaum Ton der Synchronfassung. Wähle eine andere.")
    # Ein zusammenhängendes Stück mit einem Versatz: Hier geht es um den Klang, nicht um den Schnitt
    a = at if at + SECS <= s["b"] else max(s["a"], s["b"] - SECS)
    n, off = int(SECS * SR), s["d"]
    lo, whole = a - SIDE, SECS + 2 * SIDE
    from fractions import Fraction
    pre = de_pre(job, Fraction(*d["ratio"]), da)
    say(0.05, "Ausschnitte werden gelesen")
    places = [p for p in MA.spots(segs)][::3]
    with ThreadPoolExecutor(8) as ex:
        dub = ex.submit(_read, job.de_path, da["rel"], (lo + off) / k, whole / k, pre)
        ref = ex.submit(_read, job.en_path, ea["rel"], lo, whole, en_pre(job))
        D = {t: ex.submit(_read, job.de_path, da["rel"], (t + o) / k, MA.SECS / k + 0.05, pre) for t, o in places}
        E = {t: ex.submit(_read, job.en_path, ea["rel"], t, MA.SECS + 0.05, en_pre(job)) for t, _ in places}
        dub, ref = dub.result(), ref.result()
        D, E = ({t: x.result() for t, x in y.items()} for y in (D, E))
    size = int(whole * SR)
    fit = lambda x, m: np.pad(x[:m], ((0, max(0, m - len(x))), (0, 0)))
    dub, ref, m = fit(dub, size), fit(ref, size), int(MA.SECS * SR)
    say(0.4, "Klang wird verglichen")
    up = MA.clearer(lambda t, _: fit(E[t], m), lambda t, _: fit(D[t], m), places, SR) if len(places) >= 6 else None
    low = lambda x: x[:len(x) // 6 * 6].mean(1).reshape(-1, 6).mean(1).astype(np.float32)
    E8, D8 = low(ref), low(dub)
    here = [dict(src="de", a=0.0, b=whole, d=0.0)]
    try:
        high = AI.plan(lambda t, c: ref[int(t * SR):int(t * SR) + c].mean(1), lambda t, c: dub[int(t * SR):int(t * SR) + c].mean(1), E8, D8, here, CT.voice(E8), whole, whole, SR, ff.dbg)
    except (ValueError, IndexError, RuntimeError) as e:
        ff.dbg(f"[Klangproben] Höhen: {e}")
        high = None
    say(0.5, "Fehler der Tonspur werden gemessen")
    from . import soundfix as SX
    fixed = {}
    for want in ("hum", "clicks", "balance"):
        flt, _ = SX.plan(job.de_path, da["rel"], da, {want})
        if flt:                                     # im Tempo der Datei gemessen, hier läuft der Ton schon im Tempo der Referenz
            flt = [re.sub(r"bandreject=f=([\d.]+)", lambda m: f"bandreject=f={float(m[1]) / k:.3f}", x) for x in flt]
            p = subprocess.run([ff.FFMPEG, "-v", "error", "-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", "pipe:0", "-af", ",".join(flt), "-f", "f32le", "pipe:1"], input=dub.tobytes(), capture_output=True, check=False, **ff._POPEN_KW)
            fixed[want] = fit(np.frombuffer(p.stdout, np.float32).reshape(-1, 2), size)
    if "clicks" in fixed and np.abs(fixed["clicks"] - dub)[int(SIDE * SR):int((SIDE + SECS) * SR)].max(initial=0) < 0.01:
        del fixed["clicks"]                         # an dieser Stelle knackt nichts
    say(0.6, "Varianten werden gerechnet")
    os.makedirs(folder, exist_ok=True)
    i0 = int(SIDE * SR)
    clean = {"": dub}
    with ThreadPoolExecutor(2) as ex:
        clean.update(zip(("light", "strong"), ex.map(lambda lv: RS.denoise(dub, SR, lv), ("light", "strong"))))

    class Ref:
        """Das Original als Strom, wie ihn air.Air erwartet"""
        def read(self, i, c):
            x = np.zeros((c, 2), np.float32)
            u, w = max(0, i), min(len(ref), i + c)
            x[u - i:w - i] = ref[u:w]
            return x
    out = []
    for key, name, c in VARIANTS:
        if key in ("hum", "clicks", "balance"):
            if key in fixed:
                out.append(dict(key=key, name=name, path=_save(os.path.join(folder, key + ".wav"), _same_loud(fixed[key][i0:i0 + n]))))
            continue
        if c["clearer"] and up is None and not c["air"] or c["air"] and high is None or key == "clean" and up is not None:
            continue                                # hier gäbe es nichts zu hören, was sich unterscheidet
        x = clean[c["restore"]]
        x = up.shape(x[i0 - up.half:i0 + n + up.half], int(a * SR)) if c["clearer"] and up is not None else x[i0:i0 + n].copy()
        if c["air"]:
            h = high.take(Ref(), i0, n)
            x = x + h if h is not None else x
        out.append(dict(key=key, name=name, path=_save(os.path.join(folder, key + ".wav"), _same_loud(x))))
    out.append(dict(key="orig", name="Original zum Vergleich", path=_save(os.path.join(folder, "orig.wav"), _same_loud(ref[i0:i0 + n]))))
    say(1.0, "Fertig")
    return out
