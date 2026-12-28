"""Hörproben und Vorschau für die Kontrolle vor dem Schreiben."""
import wave

import numpy as np

from . import speech as SP
from .align import _add_long, _snippet_pass
from .cutlist import _gather_en, _loud_diffs
from .jobs import de_pre, en_pre
from .refine import ref_quiet


def _collect(job, ea, da, res, en_req, de_req, store, SR, layout, C, P_en, P_de):
    def handler(key, data):
        store.setdefault(key[1], {})[key[2]] = SP.resample_to_16k(data.mean(1), SR)
    _snippet_pass(job.en_path, ea["rel"], en_pre(job), SR, layout, C, en_req, handler, P_en)
    _snippet_pass(job.de_path, da["rel"], de_pre(job, res["ratio"], da), SR, layout, C, de_req, handler, P_de)


def _fetch_boundary_audio(job, ea, da, res, segs, SR, layout, C, T):
    """Ton (16 kHz, mono) um jede Grenze und um jeden Prüfpunkt (für alle Möglichkeiten) – für das Anhören
    in der Kontrolle. Ein Lesedurchgang je Datei; danach werden keine Daten mehr nachgeladen."""
    W = 4.0 + max(1.0, float(job.speech_ext_s))
    want = {}

    def need(which, d, t):
        t0, t1 = max(0.0, t - W), min(res["E_dur"], t + W)
        if t1 - t0 < 0.5:
            return
        k = (which, round(float(d), 3) if which == "de" else 0.0, round(t0, 1))
        want.setdefault(k, (t0, t1, float(d)))
    for i in range(1, len(segs)):
        t = segs[i]["a"]
        need("en", 0.0, t)
        for sg in (segs[i - 1], segs[i]):
            if sg["src"] == "de":
                need("de", sg["d"], t)
    base, sh = res.get("base") or [], job.shift_ms / 1000
    for t in [(x["a"] + x["b"]) / 2 for x in res.get("dialog") or []] + [(a + b) / 2 for a, b in res.get("silent") or []]:
        need("en", 0.0, t)
        for sg in segs:
            if sg["src"] == "de" and sg["a"] - 3 < t < sg["b"] + 3:
                need("de", sg["d"], t)
    for c in res.get("checks", []):
        for t in (c["a"], c["b"]):
            need("en", 0.0, t)
            for o in c["opts"]:
                if o["src"] == "de":
                    need("de", o["d"] - sh, t)
            for sg in base:
                if sg["src"] == "de" and sg["a"] - W <= t <= sg["b"] + W:
                    need("de", sg["d"] - sh, t)
    en_req, de_req, keys = [], [], list(want.items())
    for n, (k, (t0, t1, d)) in enumerate(keys):
        lst = en_req if k[0] == "en" else de_req
        _add_long(lst, int(round((t0 + (d if k[0] == "de" else 0.0)) * SR)), int((t1 - t0) * SR), ("bw", n), SR)
    store = {}
    _collect(job, ea, da, res, en_req, de_req, store, SR, layout, C,
             T.part(0, 0.5, "Referenz: Ton an den Übergängen"), T.part(0.5, 1, "Anzupassen: Ton an den Übergängen"))
    res["bw2"] = [dict(which=k[0], d=d, t0=t0, audio=np.concatenate([store[n][j] for j in sorted(store[n])]))
                  for n, (k, (t0, t1, d)) in enumerate(keys) if n in store]
    res["bw_W"] = W


def _bw_find(res, which, d, a0, a1):
    """Passendes vorab gelesenes Tonstück für [a0, a1] (Zeit der Referenz) – oder None."""
    best, cov = None, 0.0
    for w in res.get("bw2", []):
        if w["which"] != which or (which == "de" and abs(w["d"] - d) > 0.002):
            continue
        c = min(a1, w["t0"] + len(w["audio"]) / SP.SR16) - max(a0, w["t0"])
        if c > cov:
            best, cov = w, c
    snd = res.get("mono8")
    if best is None and snd:                                # grober Ton aus der Kontrolle, auf 16 kHz gebracht
        x = snd[1 if which == "de" else 0]
        off = d if which == "de" else 0.0
        t0 = max(0.0, a0, -off)
        y = x[int(round((t0 + off) * 8000)):max(0, int(round((a1 + off) * 8000)))]
        if len(y):
            best = dict(which=which, d=d, t0=t0, audio=np.repeat(y, 2))
    return best


def _fetch_insert_audio(job, ea, res, segs, SR, layout, C, T):
    """Referenz-Ton der eingefügten Stellen für die Untertitel nachlesen, soweit er nicht schon aus der Analyse da ist: Nach dem Feinabgleich
    kommen noch Stellen dazu, vor allem bei Fassungen aus anderen Aufnahmen. -> Anzahl nachgelesener Stellen"""
    en_req, store, win = [], {}, res.get("speech_win") or {}
    for n, s_ in enumerate(x for x in segs if x["src"] == "en"):
        if _gather_en(win, max(0.0, s_["a"] - 1.0), min(res["E_dur"], s_["b"] + 1.0))[1] > 0.99:
            continue
        t0, t1 = max(0.0, s_["a"] - 1.5), min(res["E_dur"], s_["b"] + 1.5)
        _add_long(en_req, int(round(t0 * SR)), int((t1 - t0) * SR), ("sp", ("nach", n)), SR)
        res.setdefault("speech_win", {})[("nach", n)] = dict(which="en", t0=t0, t1=t1)

    if not en_req:
        return 0

    def handler(key, data):
        store.setdefault(key[1], {})[key[2]] = SP.resample_to_16k(data.mean(1), SR)
    _snippet_pass(job.en_path, ea["rel"], en_pre(job), SR, layout, C, en_req, handler,
                  T.part(0, 0.2, "Referenz-Ton der eingefügten Stellen"))
    for k, v in store.items():
        res["speech_win"][k]["audio"] = np.concatenate([v[j] for j in sorted(v)])
    return len(store)


def render_at(res, segs, t, path, span=3.0):
    """Hörprobe (16 kHz) um den Zeitpunkt t mit der aktuellen Schnittliste als WAV schreiben.
    Übergänge werden wie in der fertigen Spur überblendet. Gibt (Pfad, fehlende Teile) zurück."""
    sr = SP.SR16
    a0 = t - span
    n = int(2 * span * sr)
    out = np.zeros(n, np.float32)
    tt = a0 + np.arange(n) / sr
    missing = 0
    for i, sg in enumerate(segs):
        if sg["b"] <= a0 or sg["a"] >= a0 + 2 * span or sg["src"] == "sil":
            continue
        xin = max(0.005, sg.get("xf", 0.02)) if i else 0.0
        xout = max(0.005, segs[i + 1].get("xf", 0.02)) if i + 1 < len(segs) else 0.0
        lo, hi = max(a0, sg["a"] - xin / 2), min(a0 + 2 * span, sg["b"] + xout / 2)
        w = _bw_find(res, sg["src"], sg.get("d", 0.0), lo, hi)
        if w is None:
            missing += 1
            continue
        i0, i1 = max(0, int((lo - a0) * sr)), min(n, int(np.ceil((hi - a0) * sr)))
        if i1 <= i0:
            continue
        src0 = int(round((a0 - w["t0"]) * sr)) + i0
        buf = np.zeros(i1 - i0, np.float32)
        s0, s1 = max(0, src0), min(len(w["audio"]), src0 + (i1 - i0))
        if s1 > s0:
            buf[s0 - src0:s1 - src0] = w["audio"][s0:s1]
        x = tt[i0:i1]
        wgt = np.ones(i1 - i0, np.float32)
        if xin:
            k = np.clip((x - (sg["a"] - xin / 2)) / xin, 0, 1)
            wgt *= np.sin(np.pi / 2 * k)
        if xout:
            k = np.clip((x - (sg["b"] - xout / 2)) / xout, 0, 1)
            wgt *= np.cos(np.pi / 2 * k)
        out[i0:i1] += buf * wgt * (10 ** (sg.get("gain", 0.0) / 20))
    peak = float(np.abs(out).max()) or 1.0
    out = out / max(peak, 0.3) * 0.9
    with wave.open(path, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes((np.clip(out, -1, 1) * 32767).astype("<i2").tobytes())
    return path, missing


def set_error_action(segs, err, action, res):
    """Behandlung eines einzelnen Empfangsfehlers in der Kontrolle ändern: keep | bridge."""
    for i, sg in enumerate(segs):
        if sg.get("err") is err or (sg.get("err") and sg["err"].get("at") == err.get("at")
                                    and sg["err"].get("type") == err.get("type")):
            if err["type"] == "loss":           # Lücke: Referenz-Ton (Stille nur, wenn die Referenz still ist)
                quiet = action == "keep" and ref_quiet(res, sg["a"], sg["b"])
                sg["src"] = "sil" if quiet else "en"
                sg["glitch"] = sg["src"] == "en"
                sg["gain"] = 0.0 if quiet else max(-20.0, min(20.0, _loud_diffs(res)[1]))
                err["action"] = ("übernommen (Referenz ist hier auch still)" if quiet else
                                 "übernommen, Lücke mit Referenz-Ton gefüllt (keine Stille)" if action == "keep"
                                 else "Referenz eingesetzt")
                return segs
            if action == "keep" and sg.get("glitch") and 0 < i < len(segs) - 1:
                L, R = segs[i - 1], segs[i + 1]   # Flicken entfernen, Nachbarn wieder verbinden
                L["b"] = R["b"]
                segs[i:i + 2] = []
                err["action"] = "übernommen"
                return segs
            return segs
    if action == "bridge" and err["type"] in ("dropout", "click"):
        a, b = err["at"] - 0.02, err["end"] + 0.02
        for i, sg in enumerate(segs):
            if sg["src"] == "de" and sg["a"] + 0.05 < a and b < sg["b"] - 0.05:
                left, right = dict(sg, b=a), dict(sg, a=b)
                patch = dict(src="en", a=a, b=b, key=sg.get("bid"), glitch=True, keep_short=True, err=err,
                             xf=0.01, gain=next((x["gain"] for x in segs if x["src"] == "en" and
                                                 not x.get("glitch")), 0.0))
                right["xf"] = 0.01
                segs[i:i + 1] = [left, patch, right]
                err["action"] = "Referenz eingesetzt"
                break
    return segs
