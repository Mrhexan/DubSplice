"""Schnittliste: Übergänge in Sprechpausen legen, Pegel angleichen, prüfen, was ein Zuschauer bemerken würde.

Dazu Untertitel für eingefügte Stellen."""
import json
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction

import numpy as np

from . import cache as CA, checks as CK, control as CT, ff, losses as LS, speech as SP, steps as STP, transcript as TS, translate as TR
from .align import _quiet_cut, _video_verify, ENV_HZ, SOFT_MAX
from .jobs import AN, de_pre, en_pre, RN


def _loud_diffs(res):
    diffs = {}
    for (kind, key, side), (le, lg) in res.get("loud", {}).items():
        if le is not None and lg is not None:
            diffs.setdefault(key, []).append(lg - le)
    alld = [v for vs in diffs.values() for v in vs]
    return diffs, (float(np.median(alld)) if alld else 0.0)


GAIN_MAX = 24.0       # höchstens so viel wird ein eingefügtes Stück lauter/leiser gemacht
ACTIVE_DB = -55.0     # leiser zählt beim Pegelvergleich nicht (Stille, Rauschen)


def _env_pair(res, t0, t1, d):
    """Pegel beider Spuren (dB, je 0,1 s) in t0..t1 bei Versatz d, wo beide hörbar sind, oder None"""
    eE, eG = res.get("envE"), res.get("envG")
    if eE is None or eG is None or t1 - t0 < 0.2:
        return None
    i = np.arange(max(0, int(t0 * ENV_HZ)), int(t1 * ENV_HZ))
    j = i + int(round(d * ENV_HZ))
    ok = (i < len(eE)) & (j >= 0) & (j < len(eG))
    a, b = eE[i[ok]], eG[j[ok]]
    act = (a > ACTIVE_DB) & (b > ACTIVE_DB)
    return (a[act], b[act]) if act.any() else None


def _env_diff(res, t0, t1, d):
    """Pegelunterschied anzupassende − Referenz (dB) in t0..t1 bei Versatz d: Median über alle 0,1-s-Schritte, in
    denen beide Spuren hörbar sind. Robust gegen kurze Unterschiede in Musik/Effekten. -> (Wert, Anzahl) oder None"""
    eE, eG = res.get("envE"), res.get("envG")
    if eE is None or eG is None or t1 - t0 < 0.5:
        return None
    i = np.arange(max(0, int(t0 * ENV_HZ)), int(t1 * ENV_HZ))
    j = i + int(round(d * ENV_HZ))
    ok = (i < len(eE)) & (j >= 0) & (j < len(eG))
    i, j = i[ok], j[ok]
    if not len(i):
        return None
    a, b = eE[i], eG[j]
    act = (a > ACTIVE_DB) & (b > ACTIVE_DB)
    if act.sum() < 15:
        return None
    return float(np.median(b[act] - a[act])), int(act.sum())


def global_gain(res):
    """Grundunterschied der Lautstärke über den ganzen Film (alle übernommenen Abschnitte)."""
    if "gain_global" in res:
        return res["gain_global"]
    vals = []
    for s in res.get("base") or []:
        if s["src"] == "de" and s["b"] - s["a"] > 5:
            r = _env_diff(res, s["a"], s["b"], s["d"])
            if r:
                vals += [r[0]] * min(50, r[1] // 10)
    g = float(np.median(vals)) if vals else None
    if g is None:
        diffs, glob = _loud_diffs(res)
        g = glob
    res["gain_global"] = g
    ff.dbg(f"[Lautheit] Grundunterschied anzupassende − Referenz: {g:+.1f} dB")
    return g


AROUND, FEW = 30.0, 100      # s: so weit um ein Stück wird gemessen. Mit weniger als so vielen Messwerten (je 0,1 s) zieht der Grundunterschied des Films mit


def _side(res, segs, i, step):
    """Pegelunterschied (Wert, Anzahl) auf einer Seite von Stück i (step -1: davor, +1: danach), über alle Stücke der anzupassenden Fassung bis 30 s weit.
    Neben vielen kurzen Einsätzen stünden sonst nur ein, zwei Sekunden zum Vergleich."""
    lo, hi = (segs[i]["a"] - AROUND, segs[i]["a"]) if step < 0 else (segs[i]["b"], segs[i]["b"] + AROUND)
    e, g, k = [], [], i + step
    while 0 <= k < len(segs) and segs[k]["b"] > lo and segs[k]["a"] < hi:
        s = segs[k]
        if s["src"] == "de":
            x = _env_pair(res, max(lo, s["a"]), min(hi, s["b"]), s["d"])
            if x:
                e.append(x[0])
                g.append(x[1])
        k += step
    if not e:
        return None
    e, g = np.concatenate(e), np.concatenate(g)
    if len(e) < 15:
        return None
    if res.get("takes"):                        # andere Aufnahmen: Satz und Pause liegen nicht aufeinander, vergleichbar ist nur, wie laut beide insgesamt sind
        return float(np.mean([np.percentile(g, p) - np.percentile(e, p) for p in (50, 65, 80, 90)])), len(e)
    return float(np.median(g - e)), len(e)


def seg_gain(res, segs, i):
    """Pegel für ein eingefügtes Referenz-Stück: so laut wie die anzupassende Spur davor und danach (je bis 30 s, Median über hörbare Stellen).
    Ohne Messung: Grundunterschied des Films."""
    s = segs[i]
    vals = [x for x in (_side(res, segs, i, -1), _side(res, segs, i, 1)) if x]
    gg = global_gain(res)
    if len(vals) == 2 and abs(vals[0][0] - vals[1][0]) > 6 and gg is not None:
        # vor und nach der Stelle sehr verschieden (andere Abmischung auf einer Seite): die Seite nehmen, die zum Grundunterschied des Films passt
        vals = [min(vals, key=lambda v: abs(v[0] - gg))]
    if not vals:
        return max(-GAIN_MAX, min(GAIN_MAX, gg if gg is not None else 0.0))
    n = sum(k for _, k in vals)
    g = float(np.average([v for v, _ in vals], weights=[k for _, k in vals]))
    # Unplausibel weit weg vom ganzen Film – aber nur, wenn wenig gemessen wurde: Die Lautstärke alter Aufnahmen
    # schwankt über den Film stark, und Einschübe müssen zu ihrer direkten Umgebung passen
    if gg is not None and n < FEW:
        g = gg if abs(g - gg) > 10 else (n * g + (FEW - n) * gg) / FEW
    return max(-GAIN_MAX, min(GAIN_MAX, g))


def _finalize(segs, res, SR, xfade_ms, extra_gain, use_loud):
    """Samplegenau machen, zu kurze Stücke zusammenlegen, Pegel festlegen."""
    diffs, glob = _loud_diffs(res)
    xmin = xfade_ms / 1000
    for s in segs:
        s.setdefault("xf", xmin)
        s["n0"] = int(round(s["a"] * SR))
        s["n1"] = int(round(s["b"] * SR))
    out = []
    for s in segs:
        minlen = int((s["xf"] + 0.03) * SR) + 2
        if s["n1"] - s["n0"] < minlen and out and not s.get("keep_short") and not out[-1].get("keep_short"):
            out[-1]["n1"] = s["n1"]
            out[-1]["b"] = s["b"]
        else:
            out.append(s)
    if len(out) > 1 and out[0]["n1"] - out[0]["n0"] < int(0.05 * SR):
        out[1]["n0"], out[1]["a"] = 0, 0.0
        out.pop(0)
    # Überblendung darf nicht länger als die halbe Länge der Nachbarn sein
    for i, s in enumerate(out):
        if i == 0:
            s["xf"] = 0.0
            continue
        lim = min(out[i - 1]["n1"] - out[i - 1]["n0"], s["n1"] - s["n0"]) / SR
        s["xf"] = max(0.0, min(s["xf"], lim * 0.9))
    for i, s in enumerate(out):
        if s["src"] == "sil":
            s["src0"], s["gain"] = s["n0"], 0.0
            ff.dbg(f"[Schnittliste] STILLE {ff.fmt_time(s['a'])}–{ff.fmt_time(s['b'])} (Empfangsfehler übernommen)")
            continue
        if s["src"] == "de":
            s["src0"] = int(round((s["a"] + s["d"]) * SR))
            s["gain"] = 0.0
            ff.dbg(f"[Schnittliste] DE {ff.fmt_time(s['a'])}–{ff.fmt_time(s['b'])}  Samples {s['n0']}–{s['n1']}  "
                   f"Quelle ab {s['src0']} (Versatz {s['d'] * 1000:+.3f} ms)  Überblendung {s['xf'] * 1000:.0f} ms")
        else:
            s["src0"] = s["n0"]
            g = 0.0
            if use_loud:
                g = seg_gain(res, out, i)
            s["gain"] = g + extra_gain
            ff.dbg(f"[Schnittliste] EN {ff.fmt_time(s['a'])}–{ff.fmt_time(s['b'])}  Samples {s['n0']}–{s['n1']}  "
                   f"Pegel {s['gain']:+.2f} dB  Überblendung {s['xf'] * 1000:.0f} ms"
                   + ("  (Brücke)" if s.get("bridge") else ""))
    return out


def _clear(iv, t):
    """Abstand von t zur nächsten Sprache (0 = mitten in Sprache)."""
    d = 10.0
    for s, e in iv:
        if s <= t <= e:
            return 0.0
        d = min(d, abs(t - s), abs(t - e))
    return d


def _best_cut(lo, hi, t0, ivG, ivE):
    """Bester Schnittpunkt in [lo, hi] – möglichst in einer Pause beider Sprachen, nah an t0."""
    if hi < lo:
        lo = hi = t0
    grid = np.unique(np.concatenate([np.arange(lo, hi + 1e-9, 0.01), [t0]]))
    best = None
    for t in grid:
        cg, ce = _clear(ivG, t), _clear(ivE, t)
        c = (10 if cg == 0 else 0) + (5 if ce == 0 else 0) + 0.5 * abs(t - t0) \
            - min(cg, 0.15) - 0.5 * min(ce, 0.15)
        if best is None or c < best[1]:
            best = (float(t), c, cg, ce)
    return best


def _xf_for(cg, ce, xmin):
    cl = min(cg, ce)
    if cg == 0:
        return 0.2                     # mitten in deutscher Sprache: weich überblenden
    return float(np.clip(1.6 * cl, xmin, 0.12))


class _NoTracker:
    def begin(self, *a, **k):
        pass

    def update(self, *a, **k):
        pass

    def part(self, *a, **k):
        return lambda *x: None


def _merge_windows(win, ids):
    """Fenster derselben Spur mit gleichem Versatz, die sich überschneiden, zusammen erkennen (spart Zeit)."""
    order = sorted(ids, key=lambda k: (win[k]["which"], round(win[k].get("d", 0.0), 3), win[k]["t0"]))
    groups = []
    for k in order:
        w = win[k]
        if groups:
            g0 = win[groups[-1][0]]
            end = max(win[x]["t1"] for x in groups[-1])
            if g0["which"] == w["which"] and abs(g0.get("d", 0.0) - w.get("d", 0.0)) < 1e-3 and \
                    w["t0"] <= end and "audio" in w and all("audio" in win[x] for x in groups[-1]):
                groups[-1].append(k)
                continue
        groups.append([k])
    return groups


def _group_audio(win, grp):
    """Ton einer Fenstergruppe (16 kHz) lückenlos zusammensetzen."""
    if len(grp) == 1:
        w = win[grp[0]]
        return w["audio"], w["t0"], w["t1"]
    t0 = min(win[k]["t0"] for k in grp)
    t1 = max(win[k]["t1"] for k in grp)
    out = np.zeros(int(round((t1 - t0) * SP.SR16)) + 1, np.float32)
    for k in grp:
        w = win[k]
        i0 = int(round((w["t0"] - t0) * SP.SR16))
        a = w["audio"][: max(0, len(out) - i0)]
        out[i0:i0 + len(a)] = a
    return out, t0, t1


def _speech_masks(job, res, log, T, warns):
    """Spracherkennung in den Fenstern um die Übergänge (einmal; Ergebnis in res["masks"])."""
    T.begin("speech", "Spracherkennung wird vorbereitet")
    win = res.get("speech_win", {})
    model = None
    use_w = SP.whisper_available()
    if use_w:
        try:
            T.update(0.0, "Whisper-Modell wird geladen (beim ersten Mal Download)")
            model = SP.get_model(job.whisper_model, log, job.whisper_device,
                                  progress=lambda f, t: T.update(0.3 * f, t))
        except ff.Cancelled:
            raise
        except Exception as e:
            warns.append(f"Whisper-Modell konnte nicht geladen werden ({e}) – nur einfache Pausenerkennung.")
    else:
        warns.append("Spracherkennung (faster-whisper) ist nicht installiert – nur einfache Pausenerkennung.")
    masks = {}
    ids = [w for w in win if w[0] != "sa"]
    groups = _merge_windows(win, ids)
    n_skip = 0
    for n, grp in enumerate(groups):
        w = win[grp[0]]
        which = w["which"]
        T.update(0.3 + 0.7 * n / max(1, len(groups)), f"Übergang {n + 1} von {len(groups)}: "
                                       f"{AN(job) if which == 'de' else RN(job)} wird erkannt")
        audio, t0, t1 = _group_audio(win, grp)
        lang = job.adj_lang if which == "de" else job.ref_lang
        if model is not None and not SP.has_speech(audio):
            iv, words = [], []                       # still: Whisper würde hier nur Sätze erfinden
            n_skip += 1
        else:
            iv, words = SP.speech_mask(audio, lang, model)
        ff.dbg(f"[Sprache] Fenster {', '.join(str(g) for g in grp)} ({which}) {ff.fmt_time(t0)}–{ff.fmt_time(t1)}: "
               + (" ".join(t for s_, e_, t, p_ in words).strip()[:300] if words else "(still)" if not iv else ""))
        for wid in grp:
            masks[wid] = [(s + t0, e + t0) for s, e in iv]
            win[wid]["words"] = [(s + t0, e + t0, t) for s, e, t, p in words]
    if groups:
        ff.dbg(f"[Sprache] {len(ids)} Fenster in {len(groups)} Durchgängen erkannt, {n_skip} still übersprungen")
    res["masks"] = masks
    T.update(1.0)


HOLD_MAX = 0.6          # s: so viel darf fehlen, damit eine Pause in der eigenen Fassung genügt
HOLD_FAR = 2.5          # s: so weit vom Schnitt darf sie liegen, denn bis dorthin läuft der Ton um das fehlende Stück versetzt


def _hold(prev, s, nxt, ivA, ivB, full):
    """Fehlt der Fassung nur ein Augenblick, wandert die Lücke in ihre nächste Sprechpause: Der Satz läuft durch, statt dass sekundenlang die Referenz zu hören ist.
    In vier Projekten von Testern war das die Stelle, an der sie den Vorschlag am häufigsten änderten. full: So lang würde das Referenz-Stück sonst.
    -> neuer Beginn der Lücke oder None"""
    g = s["b"] - s["a"]
    if not 0.05 < g <= HOLD_MAX or full < max(1.2, 2.5 * g) or abs(nxt["d"] - prev["d"] + g) > 0.12 or ivA is None or ivB is None:
        return None
    best = None
    for k in np.arange(-HOLD_FAR, HOLD_FAR + 1e-9, 0.02):
        t = s["a"] + k
        if t < prev["a"] + 0.5 or t + g > nxt["b"] - 0.5:
            continue
        free = _clear(ivA, t) if k <= 0 else _clear(ivB, t + g)          # nach dem Schnitt läuft derselbe Ton wie im nächsten Stück, nur g später
        if free >= 0.04 and (best is None or abs(k) - min(free, 0.15) < best[0]):
            best = abs(k) - min(free, 0.15), float(t)
    return best and best[1]


def _speech_transitions(job, res, segs, log, T, warns):
    """Verschiebt die Grenzen der englischen Stellen in Sprechpausen (Spracherkennung nur beim ersten Mal)."""
    T = T or _NoTracker()
    if res.get("masks") is None:
        _speech_masks(job, res, log, T, warns)
    masks = res["masks"]
    ext = max(0.0, float(job.speech_ext_s))
    xmin = job.xfade_ms / 1000
    info, held = [], 0
    segs = list(segs)
    i = 0
    while i < len(segs):
        s = segs[i]
        prev = segs[i - 1] if i > 0 else None
        nxt = segs[i + 1] if i + 1 < len(segs) else None
        if s["src"] == "en" and (not s.get("glitch") or (res.get("edit_mode") and s["b"] - s["a"] > 0.25)):
            # ohne TV-Aufnahme auch echte Lücken (fehlende Stücke) in Sprechpausen legen – nie mitten im Satz
            key = s.get("key")                  # ohne Kennung gibt es kein Hörfenster dazu, dann bleibt die Grenze, wo sie ist
            if prev is not None and nxt is not None and prev["src"] == nxt["src"] == "de" and not s.get("check"):
                A_, B_ = masks.get(("deA", key)), masks.get(("deB", key))
                full = s["b"] - s["a"]
                if A_ is not None and B_ is not None and full <= HOLD_MAX:
                    lo = _best_cut(max(prev["a"] + 0.5, s["a"] - ext), s["a"], s["a"], A_, masks.get(("enA", key)) or [])[0]
                    hi = _best_cut(s["b"], min(nxt["b"] - 0.5, s["b"] + ext), s["b"], B_, masks.get(("enB", key)) or [])[0]
                    t = _hold(prev, s, nxt, A_, B_, hi - lo)
                    if t is not None:
                        g = full
                        ff.dbg(f"[Übergang] {ff.fmt_time(s['a'])}: es fehlen nur {g:.2f} s, Pause bei {ff.fmt_time(t)} statt {hi - lo:.1f} s {RN(job)}")
                        prev["b"] = s["a"] = t
                        s["b"] = nxt["a"] = t + g
                        s["xf"] = nxt["xf"] = 0.03
                        s["held"], held = True, held + 1
                        i += 1
                        continue
            if prev is not None and prev["src"] == "de":
                ivG, ivE = masks.get(("deA", key)), masks.get(("enA", key))
                if ivG is not None or ivE is not None:
                    t, c, cg, ce = _best_cut(max(prev["a"] + 0.5, s["a"] - ext), s["a"], s["a"], ivG or [], ivE or [])
                    info.append(dict(at=t, moved=t - s["a"], de_speech=cg == 0, en_speech=ce == 0, kind="Start"))
                    ff.dbg(f"[Übergang] Start Englisch: {ff.fmt_time(s['a'])} → {ff.fmt_time(t)} "
                           f"(Kosten {c:.2f}, Abstand dt. Sprache {cg * 1000:.0f} ms, engl. {ce * 1000:.0f} ms)")
                    prev["b"] = s["a"] = t
                    s["xf"] = _xf_for(cg, ce, xmin)
                    s["moved_in"] = info[-1]
            if nxt is not None and nxt["src"] == "de":
                ivG, ivE = masks.get(("deB", key)), masks.get(("enB", key))
                if ivG is not None or ivE is not None:
                    t, c, cg, ce = _best_cut(s["b"], min(nxt["b"] - 0.5, s["b"] + ext), s["b"], ivG or [], ivE or [])
                    info.append(dict(at=t, moved=t - s["b"], de_speech=cg == 0, en_speech=ce == 0, kind="Ende"))
                    ff.dbg(f"[Übergang] Ende Englisch: {ff.fmt_time(s['b'])} → {ff.fmt_time(t)} "
                           f"(Kosten {c:.2f}, Abstand dt. Sprache {cg * 1000:.0f} ms, engl. {ce * 1000:.0f} ms)")
                    s["b"] = nxt["a"] = t
                    nxt["xf"] = _xf_for(cg, ce, xmin)
                    s["moved_out"] = info[-1]
        elif s["src"] == "de" and nxt is not None and nxt["src"] == "de" \
                and (nxt.get("soft_in") or abs(nxt["d"] - s["d"]) <= SOFT_MAX):
            # nur ein kleiner Ton-Sprung: nie eine Brücke mit Referenz-Ton (sekundenlang für ein paar Millisekunden)
            nxt["xf"] = max(nxt.get("xf", xmin), 0.03)
        elif s["src"] == "de" and nxt is not None and nxt["src"] == "de" and abs(nxt["a"] - s["b"]) < 1e-6 \
                and s.get("bid") is not None:
            # deutsche Szene entfernt: Schnitt Deutsch -> Deutsch
            k = s["bid"]
            c0 = s["b"]
            ivA, ivB = masks.get(("deA", k)), masks.get(("deB", k))
            ivE = (masks.get(("enA", k)) or []) + (masks.get(("enB", k)) or [])
            if res.get("vE") is not None:
                # Der Schnitt sitzt am Bild; Referenz-Ton würde hier nur vorhandenen Ton überdecken
                nxt["xf"] = max(nxt.get("xf", xmin), 0.08)
            elif ivA is not None and ivB is not None:
                inA, inB = _clear(ivA, c0 - 0.02) == 0, _clear(ivB, c0 + 0.02) == 0
                if inA or inB:
                    t1, c1, g1, e1 = _best_cut(max(s["a"] + 0.5, c0 - ext), c0, c0, ivA, ivE)
                    t2, c2, g2, e2 = _best_cut(c0, min(nxt["b"] - 0.5, c0 + ext), c0, ivB, ivE)
                    if c1 + c2 < 9 and t2 - t1 > 0.05:
                        br = dict(src="en", a=t1, b=t2, key=k, bridge=True, xf=_xf_for(g1, e1, xmin))
                        s["b"] = t1
                        nxt["a"] = t2
                        nxt["xf"] = _xf_for(g2, e2, xmin)
                        segs.insert(i + 1, br)
                        info.append(dict(at=t1, moved=t1 - c0, de_speech=g1 == 0, en_speech=e1 == 0,
                                         kind="Brücke"))
                        log(f"  Schnitt bei {ff.fmt_time(c0)} lag mitten in Sprache ({AN(job)}) – Brücke ({RN(job)}) "
                            f"{ff.fmt_time(t1)} – {ff.fmt_time(t2)} eingesetzt.")
                        i += 2
                        continue
                    nxt["xf"] = 0.2
                else:
                    nxt["xf"] = _xf_for(min(_clear(ivA, c0), _clear(ivB, c0)), 10, xmin)
        i += 1
    if held:
        log(f"An {held} Stelle(n) fehlt nur ein Augenblick: Dort bekommt die Fassung {AN(job)} eine kurze Pause, statt dass sekundenlang {RN(job)} läuft.")
    moved = [x for x in info if abs(x["moved"]) > 0.005]
    bad = [x for x in info if x["de_speech"]]
    log(f"Übergänge: {len(info)} geprüft, {len(moved)} in eine Sprechpause verschoben"
        + (f", {len(bad)} liegen weiter mitten in Sprache ({AN(job)}, weich überblendet)." if bad else "."))
    for x in bad:
        warns.append(f"Übergang bei {ff.fmt_time(x['at'])} liegt mitten in Sprache ({AN(job)}) "
                     f"(keine Pause innerhalb ±{ext:.1f} s gefunden) – bitte anhören.")
    res["transitions"] = info
    return segs


def _gather_en(win, a, b):
    """Englischen Ton (16 kHz) für [a, b] aus den gelesenen Ausschnitten zusammensetzen."""
    n = int((b - a) * SP.SR16)
    out = np.zeros(n, np.float32)
    cov = np.zeros(n, bool)
    for wid, w in win.items():
        if w["which"] != "en" or "audio" not in w:
            continue
        s0 = int(round((w["t0"] - a) * SP.SR16))
        lo, hi = max(0, s0), min(n, s0 + len(w["audio"]))
        if hi > lo:
            out[lo:hi] = w["audio"][lo - s0:hi - s0]
            cov[lo:hi] = True
    return out, (cov.mean() if n else 0.0)


def _wrap(text, width=42):
    words = text.split()
    if len(text) <= width:
        return text
    best = None
    for k in range(1, len(words)):
        l1, l2 = " ".join(words[:k]), " ".join(words[k:])
        sc = max(len(l1), len(l2))
        if best is None or sc < best[0]:
            best = (sc, l1 + "\n" + l2)
    return best[1] if best else text


def _make_cues(words):
    cues, cur = [], []
    for w in words:
        if cur:
            text = "".join(x[2] for x in cur).strip()
            gap = w[0] - cur[-1][1]
            if len(text) + len(w[2]) > 84 or w[1] - cur[0][0] > 6.0 or gap > 0.7 or \
                    (text[-1:] in ".?!" and len(text) > 25):
                cues.append(cur)
                cur = []
        cur.append(w)
    if cur:
        cues.append(cur)
    out = []
    for i, c in enumerate(cues):
        a, b = c[0][0], c[-1][1] + 0.3
        nxt = cues[i + 1][0][0] if i + 1 < len(cues) else None
        b = max(b, a + 1.0)
        if nxt is not None:
            b = min(b, nxt - 0.05)
        out.append([a, max(b, a + 0.3), "".join(x[2] for x in c).strip()])
    return out


def _auto_subs(job, res, segs, log, T, warns):
    """Liefert {sprachcode: [(start, ende, text)]} in Zeit der englischen Spur."""
    T.begin("subs", "Spracherkennung wird vorbereitet")
    if not SP.whisper_available():
        warns.append("Untertitel konnten nicht erstellt werden: faster-whisper ist nicht installiert.")
        return {}
    T.update(0.0, "Whisper-Modell wird geladen (beim ersten Mal Download)")
    model = SP.get_model(job.whisper_model, log, job.whisper_device,
                         progress=lambda f, t: T.update(0.2 * f, t))
    win = res.get("speech_win", {})
    ins = [s for s in segs if s["src"] == "en"]
    cues = []
    for n, s in enumerate(ins):
        T.update(0.2 + 0.55 * n / max(1, len(ins)), f"Eingefügte Stelle {n + 1} von {len(ins)} wird erkannt")
        a0, a1 = max(0.0, s["a"] - 1.0), s["b"] + 1.0
        audio, cov = _gather_en(win, a0, a1)
        if cov * (a1 - a0) < 0.9 * (min(a1, res["E_dur"]) - a0):         # am Filmende gibt es dahinter nichts mehr
            warns.append(f"Untertitel: Referenz-Ton bei {ff.fmt_time(s['a'])} nicht vollständig verfügbar.")
        words = SP.transcribe_words(model, audio, job.ref_lang,
                                    progress=lambda f, n=n: T.update(0.2 + 0.55 * (n + f) / max(1, len(ins))))
        words = [(a0 + ws, a0 + we, w) for ws, we, w, p in words if s["a"] - 0.05 <= a0 + (ws + we) / 2 <= s["b"]]
        rows = _make_cues(words)
        try:                                # Dialog unter Musik und Lärm überhört der erste Durchgang oft
            rows += [list(c) for c in TS.missed(lambda a, b: _gather_en(win, a, b)[0], job.ref_lang, rows, s["a"], s["b"], job.whisper_model, log)]
        except (RuntimeError, OSError, ValueError, AttributeError) as e:
            ff.dbg(f"[Untertitel] nachlesen nicht möglich: {e}")
        cues += sorted(rows)
    log(f"Spracherkennung: {len(cues)} Untertitel-Zeilen für die eingefügten Stellen ({RN(job)}).")
    for c in cues:
        ff.dbg(f"[Untertitel] {ff.fmt_time(c[0])} → {ff.fmt_time(c[1])}: {c[2]}")
    result = {}
    langs = list(job.subs_langs) or [job.adj_lang]
    if cues and any(x != job.ref_lang for x in langs):
        res["said"] = [(a, b, _wrap(t)) for a, b, t in cues]                # der Originaltext kommt als eigene SRT neben den Film
    for n, lang in enumerate(langs):
        T.update(0.75 + 0.25 * n / len(langs), f"Übersetzung nach {TR.lang_name(lang)}")
        try:
            texts, service = TR.translate([c[2] for c in cues], lang, job.deepl_key, log, source=job.ref_lang,
                                          progress=lambda t, n=n: T.update(0.75 + 0.25 * n / len(langs), t))
            result[lang] = [(c[0], c[1], _wrap(t)) for c, t in zip(cues, texts)]
            for c, t in zip(cues, texts):
                ff.dbg(f"[Übersetzung {lang}] {c[2]}  ⇒  {t}")
            log(f"Untertitel {TR.lang_name(lang)}: {len(texts)} Zeilen ({service}).")
            same = sum(1 for c, t in zip(cues, texts) if t.strip().lower() == c[2].strip().lower())
            if service == "Original" and lang != job.ref_lang:
                pass
            elif service == "Original" and lang == job.ref_lang and lang == job.adj_lang:
                msg = (f"Untertitel bleiben unübersetzt: Die Sprache der Referenz ist auf {TR.lang_name(lang)} "
                       "eingestellt bzw. wurde so erkannt. Bitte unter „4. Sprachen und Untertitel“ die Sprache der "
                       "Referenz (z. B. Englisch) richtig einstellen.")
                warns.append(msg)
                log("WARNUNG: " + msg)
            elif texts and service != "Original" and same >= 0.5 * len(texts):
                msg = (f"Übersetzung nach {TR.lang_name(lang)} hat fast nichts geändert ({same} von {len(texts)} "
                       "Zeilen unverändert) – Untertitel bitte prüfen.")
                warns.append(msg)
                log("WARNUNG: " + msg)
        except ff.Cancelled:
            raise
        except Exception as e:
            hint = ("Tipp: Python 3.12 verwenden (im DubSplice-Ordner „.venv“ löschen und neu starten) oder einen "
                    "kostenlosen DeepL-API-Schlüssel eintragen.")
            msg = f"Übersetzung nach {TR.lang_name(lang)} nicht möglich – die Untertitel bleiben in der Originalsprache. " \
                  f"Grund: {e}. {hint}"
            warns.append(msg)
            log("WARNUNG: " + msg)
    T.update(1.0)
    return result


PREFER = dict(   # je Empfindlichkeit: kurze Lücken ohne Beweis schließen, Schwellen für Bild/Ton
    normal=dict(short=0.25, video=0.60, audio=0.35),
    tolerant=dict(short=1.00, video=0.50, audio=0.20))


def _prefer_de(job, res, segs, log):
    """Referenz-Ton zwischen zwei deutschen Abschnitten nur behalten, wenn wirklich etwas fehlt.
    Gilt auch für TV-Aufnahmen: Sonst wächst eine Lücke von ein paar Millisekunden beim Verschieben in die nächste
    Sprechpause auf mehrere Sekunden Referenz-Ton an. Dort bleiben nur die Empfangsfehler selbst („glitch“) bei der
    gewählten Fehler-Behandlung.
    Zeigt das Bild (oder deutlich der Ton), dass die Szene in der deutschen Fassung vorhanden ist, bleibt der
    deutsche Ton – der Sprung im Versatz wird in eine leise Stelle gelegt. Sehr kurze Lücken (z. B. durch
    schwankende Geschwindigkeit) werden immer so geschlossen."""
    if len(segs) < 3:
        return segs
    cfg = PREFER.get(job.sensitivity, PREFER["normal"])
    ctx = CK.Ctx(res)
    ext = max(0.3, float(job.speech_ext_s))
    out = [dict(x) for x in segs]
    rescued, kept = [], 0
    i = 1
    while i < len(out) - 1:
        p_, s_, n_ = out[i - 1], out[i], out[i + 1]
        if s_["src"] != "en" or p_["src"] != "de" or n_["src"] != "de" or s_.get("check") is not None \
                or (s_.get("glitch") and not res.get("edit_mode")):
            i += 1
            continue
        a, b = s_["a"], s_["b"]
        L = b - a
        cands = []
        for side, nb in (("l", p_), ("r", n_)):
            # Gegenprobe: Fehlt das Stück wirklich, zeigt die deutsche Spur bei diesem Versatz das, was in der
            # Referenz direkt danach (links) bzw. davor (rechts) kommt. Beweis nur, wenn „vorhanden“ klar besser passt.
            ga, gb, gd = (b, b + L, nb["d"] - L) if side == "l" else (a - L, a, nb["d"] + L)
            vm = vm0 = am = am0 = None
            if ctx.video:
                vm, vm0 = ctx.video_sim(a, b, nb["d"]), ctx.video_sim(ga, gb, gd)
            am, am0 = ctx.audio_sim(a, b, nb["d"]), ctx.audio_sim(ga, gb, gd)
            raw = (vm, vm0, am, am0)               # echte Messwerte (für die Lern-Daten)
            if vm is not None and vm0 is not None and vm < vm0 + 0.10:
                vm = None if vm >= cfg["video"] else vm        # kein Beweis (Bild davor/danach zu ähnlich)
                vm = -1.0 if vm is None else vm
            if am is not None and am0 is not None and am < am0 + 0.10:
                am = -1.0
            cands.append((side, nb, vm, am, raw))
        why, pick = None, None
        if L <= cfg["short"]:
            why, pick = f"kurze Lücke ({L * 1000:.0f} ms)", max(cands, key=lambda c: (c[2] or -1, c[3] or -1))
        else:
            vs = [c for c in cands if c[2] is not None and c[2] >= cfg["video"]]
            if vs:
                pick = max(vs, key=lambda c: c[2])
                why = f"Szene im Bild vorhanden ({pick[2] * 100:.0f} %)"
            elif not any(c[2] is not None for c in cands):      # kein Bild: nur bei deutlichem Ton (mit Gegenprobe)
                as_ = [c for c in cands if c[3] is not None and c[3] >= cfg["audio"]]
                if as_ and (job.sensitivity == "tolerant" or L <= 3.0):
                    pick = max(as_, key=lambda c: c[3])
                    why = f"Ton passt ({pick[3] * 100:.0f} %)"
        ff.dbg(f"[Beweis] Referenz {ff.fmt_time(a)}–{ff.fmt_time(b)} ({L:.2f} s): " +
               "; ".join(f"{c[0]} Bild {c[2] if c[2] is None else round(c[2], 2)} Ton "
                         f"{c[3] if c[3] is None else round(c[3], 2)}" for c in cands) +
               (f" → Deutsch ({why})" if pick else " → Referenz bleibt"))
        rd = lambda v: None if v is None else round(float(v), 3)      # noqa: E731
        ev = dict(L=round(L, 3))
        for c in cands:      # Bild/Ton bei diesem Versatz und bei der Gegenprobe („fehlt wirklich“)
            ev.update({f"v{c[0]}": rd(c[4][0]), f"v{c[0]}_gegen": rd(c[4][1]),
                       f"a{c[0]}": rd(c[4][2]), f"a{c[0]}_gegen": rd(c[4][3])})
        if pick is None:
            s_["ev"] = ev                    # Messwerte merken (für die Lern-Daten)
            kept += 1
            i += 1
            continue
        # links bzw. rechts weiterlaufen lassen; der Sprung zum anderen Versatz kommt an eine leise Stelle
        lo, hi = max(p_["a"] + 0.3, a - ext), min(n_["b"] - 0.3, b + ext)
        t = _quiet_cut(res, lo, hi, p_["d"], n_["d"], b if pick[0] == "l" else a)
        p_["b"] = t
        n_["a"] = t
        n_["xf"] = 0.06
        n_.pop("kind_in", None)
        n_["soft_in"] = True             # der deutsche Ton läuft weiter: später keine Brücke darüberlegen
        n_["rescue_at"] = t              # nur zur Anzeige in der Kontrolle
        if s_.get("err"):
            s_["err"]["action"] = "deutscher Ton behalten (" + why + ")"
        del out[i]
        rescued.append((a, b, why))
        n_["rescue_ev"] = dict(ev, at=round(t, 3))
    if rescued:
        tot = sum(b - a for a, b, _ in rescued)
        log(f"Referenz-Ton vermieden: {len(rescued)} Stelle(n), zusammen {tot:.1f} s – der deutsche Ton ist dort "
            f"vorhanden (Empfindlichkeit: {job.sensitivity}).")
        for a, b, why in rescued[:20]:
            log(f"  {ff.fmt_time(a)} ({(b - a) * 1000:.0f} ms): {why}")
        if len(rescued) > 20:
            log(f"  … und {len(rescued) - 20} weitere")
    res["rescued"] = [dict(a=a, b=b, why=w) for a, b, w in rescued]
    return out


TC_MAX = 10.0      # so weit (s) wird an jedem Übergang geprüft
TC_STEP = 0.4      # Schrittweite
_CTX_CACHE = {}


def _tc_ctx(res):
    k = id(res)
    if k not in _CTX_CACHE:
        _CTX_CACHE.clear()
        _CTX_CACHE[k] = CK.Ctx(res)
    return _CTX_CACHE[k]


def _tc_proof(res, t0, t1, d, d_other):
    """Läuft in t0..t1 die Szene in der anzupassenden Fassung (Versatz d) weiter?
    Gegenprobe: Fehlt das Stück wirklich, zeigt die anzupassende Fassung dort, was in der Referenz bei
    Versatz d_other liegt. -> True (weiter), False (fehlt), None (unklar)"""
    vE, vG = res.get("vE"), res.get("vG")
    if vE is not None and vG is not None:
        ts = np.arange(t0, t1, 0.2)
        if len(ts) < 2:
            return None
        s1 = vE.sim(vG, ts, ts + d)
        s0 = vE.sim(vG, ts + d - d_other, ts + d)
        ok = np.isfinite(s1) & np.isfinite(s0)
        if ok.sum() < 2:
            return None
        m1, m0 = float(np.median(s1[ok])), float(np.median(s0[ok]))
        if m1 >= 0.6 and m1 >= m0 + 0.1:
            return True
        if m1 < 0.45 or m0 >= m1 + 0.1:
            return False
        return None
    ctx = _tc_ctx(res)                       # kein Bild: mit dem Ton prüfen (1-s-Fenster)
    a = ctx.audio_sim(t0 - 0.3, t1 + 0.3, d)
    a0 = ctx.audio_sim(t0 - 0.3 + d - d_other, t1 + 0.3 + d - d_other, d_other)
    if a is None:
        return None
    if a >= 0.35 and (a0 is None or a >= a0 + 0.1):
        return True
    if a < 0.1:
        return False
    return None


def _tc_scan(res, t, lim, d, d_other, forward):
    """Von t aus (vorwärts oder rückwärts) prüfen, wie weit die Szene in der anzupassenden Fassung weiterläuft.
    -> (sicher bis e_true, erste klar andere Szene e_false oder None, Anfangsbefund)"""
    e, e_true, e_false, first = 0.0, 0.0, None, "leer"
    while e + TC_STEP <= lim + 1e-9:
        a, b = (t + e, t + e + TC_STEP) if forward else (t - e - TC_STEP, t - e)
        r = _tc_proof(res, a, b, d, d_other)
        if first == "leer":
            first = r
        if r is False:
            e_false = e
            break
        e += TC_STEP
        if r is True:
            e_true = e
    return e_true, e_false, first


def _tc_cut(res, lo, hi, forward):
    """Bildschnitt im Bereich lo..hi – vorwärts der früheste, rückwärts der späteste."""
    vE = res.get("vE")
    cuts = getattr(vE, "cuts", None) if vE is not None else None
    if cuts is None or not len(cuts):
        return None
    c = [float(x) for x in cuts if lo <= x <= hi]
    if not c:
        return None
    return min(c) if forward else max(c)


def _transition_check(job, res, segs, log, dyn):
    """Jeden Wechsel anzupassende Fassung ↔ Referenz gründlich prüfen: Läuft die Szene in der anzupassenden
    Fassung über den Wechsel hinaus weiter, bleibt ihr Ton, bis das Bild das Ende zeigt (bis zu 10 s)."""
    out = [dict(x) for x in segs]
    moved, unsure, total = [], [], 0
    i = 1
    while i < len(out):
        L, R = out[i - 1], out[i]
        pair = (L["src"], R["src"])
        en_ = R if pair == ("de", "en") else L
        if pair not in (("de", "en"), ("en", "de")) or L.get("check") is not None or R.get("check") is not None \
                or en_.get("glitch") or en_.get("bridge") or en_.get("err") or en_["b"] - en_["a"] < 1.0:
            # nur eingefügte Szenen prüfen – Fehler-Füllstücke und Brücken sind bewusst so gesetzt
            i += 1
            continue
        total += 1
        t = R["a"]
        if pair == ("de", "en"):                 # Deutsch → Referenz: läuft Deutsch nach t weiter?
            de, en, fw = L, R, True
            other = next((x for x in out[i + 1:] if x["src"] == "de"), None)
            lim = min(TC_MAX, en["b"] - t)
        else:                                     # Referenz → Deutsch: begann Deutsch schon vor t?
            en, de, fw = L, R, False
            other = next((x for x in reversed(out[:i - 1]) if x["src"] == "de"), None)
            lim = min(TC_MAX, t - en["a"])
        d_other = other["d"] if other is not None else de["d"]
        e_true, e_false, first = _tc_scan(res, t, lim, de["d"], d_other, fw)
        sg = 1 if fw else -1
        if e_true == 0.0:
            if first is None and _lev_at(res, t - (0 if fw else 0.5), de["d"]) > -35:
                unsure.append(t)
                en["tc_unsure"] = True
        else:
            sure = t + sg * e_true                         # bis hier sicher dieselbe Szene
            stop = t + sg * (e_false if e_false is not None else lim)
            reach = sure + sg * 3.0                       # unklare Strecke höchstens 3 s mitnehmen
            far = min(stop, reach) if fw else max(stop, reach)
            whole = (en["b"] - 0.3) if fw else (en["a"] + 0.3)
            cut = _tc_cut(res, min(sure, far), max(sure, far), fw)
            if cut is not None:
                nt, how = cut, "Bildschnitt"
            else:
                nt = _quiet_cut(res, min(sure, sure - sg * 0.3), max(sure, sure - sg * 0.3), de["d"], de["d"], sure)
                how = "leise Stelle"
            if (fw and nt >= whole) or (not fw and nt <= whole):
                nt, how = (en["b"], "ganzes Stück") if fw else (en["a"], "ganzes Stück")
            r0, r1 = min(t, nt), max(t, nt)
            de_sp = _speech_in(res, "de", r0, r1, de["d"])
            en_sp = _speech_in(res, "en", r0, r1)
            if de_sp is False and en_sp is True:
                # dort spricht nur die Referenz (z. B. Satz läuft über den Bildschnitt) – Satz nicht abschneiden
                ff.dbg(f"[Übergang] {ff.fmt_time(t)}: Szene vorhanden, aber dort spricht nur die Referenz – "
                       "Wechsel bleibt (Satz wird nicht abgeschnitten)")
            elif abs(nt - t) > 0.05 and (nt > t) == fw:
                if fw:
                    de["b"] = en["a"] = nt
                else:
                    en["b"] = de["a"] = nt
                de["tc_moved"] = round(nt - t, 2)
                moved.append((t, nt - t, how))
        out = [x for x in out if x["b"] - x["a"] > 1e-6]      # nur durch die Prüfung leer gewordene Stücke
        i += 1
    # gleiche Nachbarn zusammenfassen (Referenz-Stück ganz verschwunden)
    merged = []
    for x in out:
        if merged and merged[-1]["src"] == x["src"] == "de" and abs(merged[-1]["d"] - x["d"]) < 1e-6:
            merged[-1]["b"] = x["b"]
            continue
        merged.append(x)
    for t, dt, how in moved:
        ff.dbg(f"[Übergang] {ff.fmt_time(t)}: Szene läuft in der anzupassenden Fassung weiter – Wechsel um "
               f"{dt:+.2f} s verlegt ({how})")
    for t in unsure:
        ff.dbg(f"[Übergang] {ff.fmt_time(t)}: unklar – anzupassende Spur ist hier hörbar, Bild nicht eindeutig")
    if total:
        log(f"Übergangsprüfung: {total} Übergänge geprüft, {len(moved)} verlegt "
            f"(zusammen {sum(abs(d) for _, d, _ in moved):.1f} s mehr {AN(job)})"
            + (f", {len(unsure)} unklar – in der Kontrolle markiert" if unsure else "") + ".")
    if unsure:
        dyn.append(f"{len(unsure)} Übergang/Übergänge unklar (Bild nicht eindeutig, {AN(job)} hörbar) – bitte im "
                   "Kontrollfenster anhören.")
    return merged


def _speech_in(res, which, t0, t1, d=None):
    """Wird in t0..t1 gesprochen? (Spracherkennung um die Übergänge) -> True/False, None = nicht untersucht."""
    win, masks = res.get("speech_win") or {}, res.get("masks") or {}
    covered = False
    for wid, w in win.items():
        if w.get("which") != which or wid not in masks:
            continue
        if d is not None and "d" in w and abs(w["d"] - d) > 0.05:
            continue
        if w["t0"] > t0 + 0.05 or w["t1"] < t1 - 0.05:
            continue
        covered = True
        if any(s_ < t1 and e_ > t0 for s_, e_ in masks[wid]):
            return True
    return False if covered else None


def _lev_at(res, t, d):
    eG = res.get("envG")
    if eG is None or not len(eG):
        return -120.0
    i = int((t + d) * ENV_HZ)
    return float(np.max(eG[max(0, i - 3):i + 4])) if 0 <= i < len(eG) else -120.0


LAST_FAR = 0.045        # s: ab hier fällt ein Versatz auf


def _virtual(segs, E, G, sr):
    """Die neue Spur, wie sie nach dieser Schnittliste klänge (Mono, klein). Stellen im Original bleiben leer."""
    out = np.zeros(len(E), np.float32)
    for s in segs:
        if s["src"] == "de" and not s.get("alt"):
            i, j = int(s["a"] * sr), min(len(E), int(s["b"] * sr))
            u = int(round((s["a"] + s["d"]) * sr))
            lo = max(0, -u)
            part = G[u + lo:u + j - i]
            out[i + lo:i + lo + len(part)] = part
    return out


def _last_look(res, segs, log):
    """Letzte Kontrolle vor dem Schreiben, mit derselben unabhängigen Messung wie am fertigen Film: gemeinsamer Ton über anderthalb Minuten. Wo er einen
    anderen Versatz zeigt, wird berichtigt und nachgemessen; nur was dadurch besser passt, bleibt. Rückgabe: die Schnittliste"""
    from . import doctor as DO, track as TK
    if res.get("sound8") is None or res.get("edit_mode"):
        return segs
    E, G = res["sound8"]
    dur = min(len(E) / TK.SR, res["E_dur"])
    look = lambda xs: DO._over_minutes(_virtual(xs, E, G, TK.SR), E, dur, [])
    off = lambda got: sum((w - u) * abs(o) for u, w, o, _ in got if abs(o) >= LAST_FAR)
    got, moved = look(segs), []
    for _ in range(3):
        far = [(u, w, o) for u, w, o, _ in got if LAST_FAR <= abs(o) < 0.55]
        if not far:
            break
        new = []
        for s in segs:
            hit = next(((u, w, o) for u, w, o in far if s["src"] == "de" and not any(s.get(k) for k in ("alt", "edited_src", "anchor", "room")) and min(w, s["b"]) - max(u, s["a"]) > 0.5 * min(w - u, s["b"] - s["a"])), None)
            if hit is None:
                new.append(s)
                continue
            u, w, o = hit
            cut = [s["a"]]                                          # ein langes Stück nur dort ändern, wo gemessen wurde
            for x in (u + 15, w - 15):
                if cut[-1] + 20 < x < s["b"] - 20:
                    cut.append(_quiet_cut(res, x - 2, x + 2, s["d"], s["d"] + o, x))
            cut.append(s["b"])
            for a, b in zip(cut, cut[1:]):
                part = dict(s, a=a, b=b)
                if min(w, b) - max(u, a) > 0.5 * (b - a):
                    part["d"] = s["d"] + o
                if a > s["a"]:
                    part.update(xf=0.03, soft_in=True, reorder=False)
                new.append(part)
        again = look(new)
        if off(again) > 0.6 * off(got):                             # hat nichts gebracht: so lassen
            break
        moved += [o for *_, o in far]
        segs, got = new, again
    if moved:
        log(f"Vor dem Schreiben nachgemessen: {len(moved)} Bereich(e) lagen bis zu {max(map(abs, moved)) * 1000:.0f} ms daneben und wurden berichtigt.")
    return segs


def build_segments(job, res, SR, log):
    """Grund-Schnittliste + Prüfpunkte -> fertige Schnittliste. Gibt (segs, wechselnde Hinweise) zurück."""
    dyn = []
    segs = CK.apply_checks(res["base"], res.get("checks", []))
    if res.get("masks") is not None:
        segs = _speech_transitions(job, res, segs, log, None, dyn)
    if res.get("lost") is None and res.get("sound8") is not None:         # bei AVI-Verlusten stehen die Lücken schon fest
        sp = LS.dropouts(*res["sound8"], segs)
        if sp:
            v = res.get("voices")
            res["lost"] = dict(steps=len(sp), total=sum(b - a for a, b in sp), spans=sp, level=LS._loudness(res["sound8"][1]), hop=1 / CT.HZ, voice=v[0] if v else None, short=True)
            log(f"Kurze Aussetzer: {len(sp)} Stelle(n), zusammen {sum(b - a for a, b in sp) * 1000:.0f} ms, an denen der Ton der Fassung {AN(job)} abreißt. Sie werden gefüllt.")
    lost = res.get("lost") or {}
    if not lost.get("traced") and not res.get("takes"):      # sonst liegen die Übergänge genau dort, wo der Ton springt: nichts verschieben
        segs = _transition_check(job, res, segs, log, dyn)
    if lost.get("spans"):
        segs, errs = LS.fill_holes(segs, lost, SOFT_MAX, res["sound8"][1] if res.get("sound8") is not None else None)
        LS.room_tone(segs, lost)
        res["errors"] = sorted([e for e in res.get("errors", []) if not e.get("hole")] + errs, key=lambda e: e["at"])
    if res.get("voices") and not lost.get("traced") and not res.get("takes"):     # sonst sitzt der Sprung genau dort, wo die Aufnahme springt
        n = CT.whole_words(segs, res["voices"][1])
        if n:
            log(f"{n} Schnitt(e) in eine Sprechpause verlegt, damit kein Wort doppelt oder halb zu hören ist.")
    if not lost.get("traced") and not res.get("takes") and (not res.get("lost") or res["lost"].get("short")):
        segs = _last_look(res, segs, log)
    if not lost.get("traced"):
        n = LS.bridge(segs, res)
        if n:
            log(f"Sehr kurze Einsätze: {n} Stelle(n) mit ruhigem Ton der eigenen Aufnahme gefüllt, statt für einen Augenblick auf {RN(job)} zu wechseln.")
    _soft_cuts(res, segs)
    segs = _finalize(segs, res, SR, job.xfade_ms, job.extra_gain_db, job.loudness)
    if not res.get("takes"):              # die Bilder können hier nicht übereinstimmen
        _video_verify(res, segs, dyn, log)
    if job.loudness:
        CK.level_fix(res, segs, log)         # Pegelsprünge an den Übergängen ausgleichen
        CK.loud_guard(res, segs, log)
        if CK.level_move(res, segs, log):    # was bleibt, liegt oft nur an einer ungünstigen Stelle
            from .project import _to_samples
            _to_samples(segs, SR)            # geschrieben wird nach Samples: ohne das bliebe der Schnitt in der Datei, wo er war
    CK.level_jumps(res, segs, dyn)
    if getattr(job, "calm_inserts", 0):
        from .edits import calm_small
        segs, n = calm_small(segs, job.calm_inserts)
        log(f"Original ohne Stimme: {n} eingesetzte Stelle(n) unter {job.calm_inserts:g} s behalten nur Musik und Geräusche.")
    return segs, dyn


def no_double(job, res, segs, SR, log):
    """Doppelte Sätze an Rücksprüngen vermeiden (control.no_repeat). Das kommt ganz am Schluss: Nachmessen und Verlegen lassen manche Sprünge erst entstehen"""
    if not res.get("voices") or (res.get("lost") or {}).get("traced") or res.get("takes"):
        return segs
    from . import stems as SM
    again = CT.no_repeat(segs, *res["voices"], hush=SM.have())
    if not again:
        return segs
    for i, s in enumerate(segs):
        if s.get("norepeat") and "gain" not in s:
            s["gain"] = (seg_gain(res, segs, i) if job.loudness else 0.0) + job.extra_gain_db
    quiet = sum(bool(s.get("norepeat") and s.get("calm")) for s in segs)
    log(f"Doppelte Sätze vermieden: {len(again)} Stelle(n), an denen der Ton zurückspringt, laufen für {sum(b - a for a, b in again):.1f} s mit {RN(job)} – "
        + ", ".join(ff.fmt_time(a, ms=False) for a, _ in again[:8]) + (f". An {quiet} davon spricht auch das Original, dort läuft es ohne Stimme." if quiet else ". Dort spricht im Original niemand."))
    from .project import _to_samples
    return _to_samples(segs, SR)


def _both(job, ea, da, res):
    """Beide Tonspuren, mono und klein, im selben Tempo"""
    from . import track as TK
    def one(path, rel, pre, patched):
        x = CA.sound(path, rel, pre, TK.SR, patched)
        if x is None:
            x = ff.read_all_mono(path, rel, TK.SR, pre)
            CA.keep_sound(x, path, rel, pre, TK.SR, patched)
        return x
    with ThreadPoolExecutor(2) as ex:
        return tuple(ex.map(lambda q: one(*q), ((job.en_path, ea["rel"], en_pre(job), False), (job.de_path, da["rel"], de_pre(job, res["ratio"], da), getattr(job, "_patched", False)))))


def keep_sound(job, ea, da, res, sound):
    """Den Prüfton einer Analyse aufheben, damit sich der Film später sofort öffnet"""
    from . import track as TK
    for x, *q in ((sound[0], job.en_path, ea["rel"], en_pre(job), TK.SR, False), (sound[1], job.de_path, da["rel"], de_pre(job, res["ratio"], da), TK.SR, getattr(job, "_patched", False))):
        CA.keep_sound(x, *q)


def _only_sound(job, ea, da, res, sound):
    """Wie _control, prüft aber nichts: Ist die Dialogprüfung aus oder gescheitert, hat der Editor so trotzdem seine Zeitleiste"""
    def run(segs, res=res):
        res.setdefault("dialog", []), res.setdefault("silent", []), res.setdefault("chopped", []), res.setdefault("why", [])
    try:
        run.sound, run.voices = sound or _both(job, ea, da, res), None
    except ff.Cancelled:
        raise
    except Exception as e:      # noqa: BLE001 – dann bleibt die Liste ohne Zeitleiste
        ff.dbg(f"[Editor] kein Ton für die Zeitleiste: {e}")
        return None
    return run


def _control(job, ea, da, res, sound, T, log):
    """Kontrolle aus Sicht des Zuschauers (control.py). Gibt eine Funktion zurück, die eine Schnittliste prüft und das
    Ergebnis in res ablegt – nach jeder Änderung in der Kontrolle schnell wiederholbar."""
    try:
        sound = sound or _both(job, ea, da, res)
        pE, pG = res.get("voices") or CT.voices(*sound)
    except ff.Cancelled:
        raise
    except Exception as e:      # noqa: BLE001 – eine Zusatzkontrolle darf den Auftrag nicht scheitern lassen
        ff.dbg(f"[Dialoge] Kontrolle nicht möglich: {e}")
        return None

    levels, mark = [], []           # Lautstärke beider Spuren und ihre Kennung, einmal gemessen

    def known(what, segs, make):
        """Ergebnisse, die nur an Ton und Schnittliste hängen, vom letzten Mal"""
        if not mark:
            mark.append(CT.mark(*sound))
        return CA.worked_out(CT.mark_of(mark[0], [(s["src"], s["a"], s["b"], s.get("d"), s.get("alt")) for s in segs]), what, make)

    def heard(segs, memo):
        """Geräusch-Belege je Stück (evidence.sounds): Was vom letzten Mal bekannt ist, kommt nach memo, das übrige wird gemessen"""
        from . import evidence as EV
        if not mark:
            mark.append(CT.mark(*sound))
        key = CT.mark_of(mark[0], "belege")
        old = CA.by_key(key, "belege")
        seen = {tuple(k): v for k, v in json.loads(str(old["json"]))} if old is not None and "json" in old else {}
        for s in EV.pieces(segs):
            k = EV._key(s)
            if k in seen:
                memo.setdefault(k, seen[k])
        EV.sounds(segs, sound, memo)
        now = {EV._key(s): memo[EV._key(s)] for s in EV.pieces(segs) if EV._key(s) in memo}
        if set(now) - set(seen):
            CA.keep_key(key, "belege", json=np.array(json.dumps([[list(k), v] for k, v in now.items()])))

    def run(segs, res=res):
        ok = pE is not None and pG is not None
        res["dialog"] = CT.dialogs(pE, pG, segs, sound) if ok else []
        if ok and "songs" not in res:
            res["songs"] = [tuple(x) for x in known("lieder", segs, lambda: [(float(a), float(b)) for a, b in CT.shared(pE, segs, sound)])]
            if res["songs"]:
                log(f"In beiden Fassungen gleich gesungen oder gesprochen, meist Lieder: {len(res['songs'])} Stelle(n), zusammen {sum(b - a for a, b in res['songs']):.0f} s – "
                    + ", ".join(ff.fmt_time(a, ms=False) for a, _ in res["songs"][:8]) + ". Dort wird nicht gefragt.")
        song = lambda a, b: sum(max(0.0, min(b, y) - max(a, x)) for x, y in res.get("songs") or []) >= 0.5 * (b - a)
        res["dialog"] = [x for x in res["dialog"] if not song(x["a"], x["b"])]
        res["silent"] = [x for x in CT.missing(pE, pG, segs, sound) if not song(*x)] if ok else []
        res["chopped"] = CT.chopped(segs, pG) if ok and not (res.get("lost") or {}).get("traced") else []
        res["why"] = CT.reasons(res, segs, sound, pE if ok else None, pG, AN(job))
        if not levels:
            levels.extend(STP.levels(x) for x in sound)
        res["steps"] = [] if res.get("takes") else STP.find(*levels, segs)
        if ok:
            log("Sätze nachgeprüft: " + (f"An {len(res['silent'])} Stelle(n) fehlen Stimmen – " + ", ".join(ff.fmt_time(a, ms=False) for a, _ in res["silent"][:8])
                                         if res["silent"] else "keiner fehlt.") +
                (f" {len(res['chopped'])} Schnitt(e) liegen mitten im Wort." if res["chopped"] else ""))
        n = len(res["dialog"])
        log("Dialoge nachgeprüft: " + (f"{n} Stelle(n) wirken versetzt – " + ", ".join(
            ff.fmt_time(x["a"], ms=False) for x in res["dialog"][:8]) if n else "alle passen zum Original.") if ok else
            "Dialoge nicht nachgeprüft: Dafür wird die Spracherkennung (faster-whisper) gebraucht.")
    run.heard = heard
    run.sound, run.voices = sound, (pE, pG) if pE is not None and pG is not None else None      # für Ankerpunkte
    return run


def _foreign_ends(segs, dur, least=60.0):
    """Bereich der Referenz, den es auch in der anderen Fassung gibt: (von, bis). Kurze Logos und Abspänne bleiben dran."""
    own = [s for s in segs if s["src"] == "de" and not s.get("room") or s.get("alt")]
    if not own:
        return 0.0, float(dur)
    a, b = min(s["a"] for s in own), max(s["b"] for s in own)
    for s in segs:                              # das Logo direkt davor bzw. der Abspann direkt danach gehört zum Film
        if s["src"] == "en" and s.get("check") and s["b"] - s["a"] < least:
            a, b = s["a"] if abs(s["b"] - a) < 0.05 else a, s["b"] if abs(s["a"] - b) < 0.05 else b
    return (float(a) if a >= least else 0.0), (float(b) if dur - b >= least else float(dur))


def _better_tempo(ratio, slope):
    """Genauerer Tempofaktor für eine gemessene Restabweichung, oder None, wenn sich eine zweite Analyse nicht lohnt. Der Nenner bleibt klein: Er
    bestimmt, über welche Abtastrate ffmpeg umrechnet, und mit 350 kHz dauerte das ein Vielfaches."""
    if abs(slope) <= 15e-6:                     # auch in zwei Stunden höchstens 0,1 s, und der Feinabgleich zieht das nach
        return None
    want = float(ratio) / (1 + slope)
    r = Fraction(want).limit_denominator(20000)
    return r if abs(float(r) / want - 1) < 0.5 * abs(slope) else None


def _loose(plan):
    """Bereiche ohne sichere Messung: [(von, bis)]. Hat ein gemessener Nachbar denselben Versatz, läuft die Fassung einfach weiter."""
    out = []
    for i, p in enumerate(plan):
        if p["n_anchor"] or p.get("by_picture"):
            continue
        near = [q for q in (plan[i - 1] if i else None, plan[i + 1] if i + 1 < len(plan) else None) if q and (q["n_anchor"] or q.get("by_picture"))]
        if not any(abs(q["d_fine"] - p["d_fine"]) < 0.08 for q in near):
            out.append((float(p["start"]), float(p["end"])))
    return out


def _soft_cuts(res, segs):
    """Überblendung nach dem Klang: Springt der Hintergrund am Schnitt, wird in einer Sprechpause länger überblendet (bis 0,4 s)."""
    eE, eG, v = res.get("envE"), res.get("envG"), res.get("voices")
    if eE is None or eG is None or not v:
        return

    def talk(s, t):
        """Spricht zur Zeit t jemand in diesem Stück? Am Rand der Aufnahme ist das unbekannt und zählt als ja."""
        p, i = (v[1], int((t + s["d"]) * CT.HZ)) if s["src"] == "de" else (v[0], int(t * CT.HZ))
        return not 0 <= i < len(p) - 40 or p[i] > 0.35
    side = lambda s, a, b: (CK._lev(eG, a + s["d"], b + s["d"]) if s["src"] == "de" else CK._lev(eE, a, b))
    for L, R in zip(segs, segs[1:]):
        t = R["a"]
        if L.get("keep_short") or R.get("keep_short") or "sil" in (L["src"], R["src"]) or CK.goes_on(L, R) or min(L["b"] - L["a"], R["b"] - R["a"]) < 1.5:
            continue
        a, b, x, y = side(L, t - 0.8, t - 0.05), side(R, t + 0.05, t + 0.8), CK._lev(eE, t - 0.8, t - 0.05), CK._lev(eE, t + 0.05, t + 0.8)
        if None in (a, b, x, y) or abs((b - a) - (y - x)) < 6:
            continue
        # so weit reicht die Pause beider Stücke nach beiden Seiten
        quiet = 0.0
        for k in range(1, 9):
            w = k * 0.03
            if any(talk(s, t + o) for s in (L, R) for o in (-w, w)):
                break
            quiet = w
        if 2 * quiet > R.get("xf", 0.0):
            R["xf"] = min(0.4, 2 * quiet)


def _by_meaning(job, res, segs, sound, voices, log, T):
    """Dialoge, die versetzt wirken, nach ihrer Bedeutung gegenprüfen: Manche Übersetzung setzt nur früher oder später ein, manche liegt falsch."""
    todo = (res.get("dialog") or [])[:8]
    if not todo or sound is None or not SP.whisper_available():
        return
    from . import meaning as MN
    keep = []
    for n, x in enumerate(todo):
        T.update(0.97, f"Dialog {n + 1} von {len(todo)} wird nach der Bedeutung geprüft")
        mid = (x["a"] + x["b"]) / 2
        s = next((s for s in segs if s["src"] == "de" and s["a"] <= mid < s["b"]), None)
        got = MN.find(*sound, 8000, mid - 4, mid + 4, s["d"], job.ref_lang, job.adj_lang, reach=6.0, voices=voices, hz=CT.HZ, model=job.whisper_model, log=log) if s else []
        if not MN.sure(got):
            keep.append(x)
            continue
        off = got[0][0] - s["d"]                    # > 0: der Ton kommt zu spät, wie bei control.dialogs
        ff.dbg(f"[Bedeutung] {ff.fmt_time(mid)}: vermutet {x['lag']:+.2f} s, nach der Bedeutung {off:+.2f} s ({got[0][2]} Sätze)")
        if abs(off) >= 0.35:
            keep.append(dict(x, lag=round(off, 2), sure=True, meant=got[0][2], at=round(s["d"], 4)))
    if len(keep) < len(todo):
        log(f"Nach der Bedeutung geprüft: {len(todo) - len(keep)} von {len(todo)} Dialogstellen liegen doch richtig.")
    res["dialog"] = keep + (res.get("dialog") or [])[8:]


def _control_words(res):
    out = []
    if res.get("dialog"):
        out.append(f"{len(res['dialog'])} Dialogstelle(n) wirken versetzt")
    if res.get("silent"):
        out.append(f"{len(res['silent'])} Stelle(n) ohne Stimmen, wo im Original gesprochen wird")
    if res.get("chopped"):
        out.append(f"{len(res['chopped'])} Schnitt(e) mitten im Wort")
    n = sum(1 for x in res.get("why") or [] if x["open"])
    if n:
        out.append(f"{n} eingefügte Stelle(n), zu denen es vielleicht doch passenden Ton gibt")
    return out
