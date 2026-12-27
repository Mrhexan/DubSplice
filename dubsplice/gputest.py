"""Rechnet die Grafikkarte wirklich? Dieselbe Arbeit der Spracherkennung auf Karte und Prozessor: Zeiten vergleichen und ob dasselbe herauskommt.

Dass die Bibliotheken da sind, beweist noch nichts. Erst ein Rechenergebnis tut es. Das letzte Ergebnis steht auch im Fehlerbericht."""
import shutil
import sys
import time

import numpy as np

from . import ff, getgpu as GG, mac as M, speech as SP, store as ST

_FILE = "grafiktest.json"
ROUNDS = 4                      # so viele Abschnitte zu 30 Sekunden Ton
SAME = 0.9                      # so ähnlich müssen die Ergebnisse sein. Die Rechenarten runden verschieden, ganz gleich sind sie nie


def possible():
    """Gibt es hier eine Grafikeinheit, die sich so prüfen lässt? Schnell beantwortet, ohne etwas zu laden"""
    if not SP.whisper_available():
        return False
    return bool(M.MAC and M.chip()) or (GG._card() if sys.platform == "win32" else bool(shutil.which("nvidia-smi")))


def _run(path, device, kinds, x):
    """(Sekunden, Ergebnis, Rechenart) oder RuntimeError mit dem Grund"""
    from faster_whisper import WhisperModel
    import ctranslate2
    why = None
    for kind in kinds:
        try:
            m = WhisperModel(path, device=device, compute_type=kind, cpu_threads=ff.cores())
            f = m.feature_extractor(x)[..., :3000]
            m.encode(f)                             # Anlaufen zählt nicht mit
            t = time.perf_counter()
            for _ in range(ROUNDS):
                if ff.CANCEL.is_set():
                    raise ff.Cancelled()
                got = m.encode(f)
            took = time.perf_counter() - t
            list(m.transcribe(x[:SP.SR16], language="en")[0])      # auch das Ausformulieren muss dort laufen
            return took, np.asarray(got.to_device(ctranslate2.Device.cpu)).astype(np.float32).ravel(), kind
        except (RuntimeError, ValueError, OSError) as e:
            why = e
            ff.dbg(f"[Grafiktest] {device} {kind}: {e}")
    raise RuntimeError(str(why).strip().splitlines()[0][:300] if why else "unbekannter Grund")


def _seconds(s):
    return f"{s:.1f} s".replace(".", ",")


def run(model="small", say=lambda f, t="": None):
    """dict(ok, text, gpu, cpu, model). ok: Die Karte rechnet, und sie rechnet richtig"""
    model = model if model in SP.FW_REPOS else "small"
    device, name = ("mps", M.chip() or "Apple-Chip") if M.MAC else ("cuda", next((g for g in SP.list_gpus() if "NVIDIA" in g.upper()), "NVIDIA-Grafikkarte"))
    out = dict(ok=False, gpu=None, cpu=None, model=model, time=int(time.time()))

    def done(text, **k):
        out.update(k, text=text)
        ST._write(_FILE, [out])
        say(1.0, "Fertig")
        return out
    if device == "cuda":
        SP.setup_cuda_dlls()
        ok, miss = SP.cuda_libs_ok()
        if not ok:
            return done(f"{name}: Die NVIDIA-Unterstützung fehlt noch ({miss}). Lade sie hier und teste dann noch einmal.")
    say(0.02, "Modell wird bereitgelegt")
    path = SP._fw_path(model, lambda f, t="": say(0.02 + 0.5 * f, t))
    x = np.random.default_rng(1).normal(0, 0.1, SP.SR16 * 30).astype(np.float32)
    say(0.55, "Grafikkarte rechnet")
    try:
        g, a, kind = _run(path, device, ("float16", "int8_float16"), x)
    except RuntimeError as e:
        return done(f"{name} rechnet nicht: {ff.anon(str(e))}. Meist hilft ein neuer Treiber. Solange nimmt DubSplice den Prozessor.")
    say(0.75, "Prozessor rechnet zum Vergleich")
    c, b, _ = _run(path, "cpu", ("int8",), x)
    like = float((a * b).sum() / np.sqrt((a * a).sum() * (b * b).sum() + 1e-9)) if len(a) == len(b) else 0.0
    if not np.isfinite(like) or like < SAME:
        return done(f"{name} rechnet, aber falsch: Das Ergebnis weicht vom Prozessor ab. Stelle die Spracherkennung auf „Prozessor (CPU)“ und erneuere den Treiber.", gpu=g, cpu=c)
    times = c / max(g, 1e-6)
    how = f"{times:.0f}-mal so schnell wie der Prozessor" if times >= 1.5 else "nicht schneller als der Prozessor"
    return done(f"{name} rechnet richtig und ist {how}: {_seconds(g)} statt {_seconds(c)} für {ROUNDS * 30 // 60} Minuten Ton (Modell {model}, {kind}).", ok=True, gpu=g, cpu=c)


def last():
    """Letztes Ergebnis als Zeile für den Fehlerbericht, sonst None"""
    d = next((x for x in ST._read(_FILE) if isinstance(x, dict) and x.get("text")), None)
    return f"{time.strftime('%d.%m.%Y %H:%M', time.localtime(d.get('time') or 0))}: {d['text']}" if d else None
