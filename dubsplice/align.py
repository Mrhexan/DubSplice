"""Zuordnen, erster Teil: beide Fassungen einlesen, grob übereinanderlegen, auf die Millisekunde fein abgleichen."""
import os
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction

import numpy as np

from . import ahead as AH, analysis as A, ff, ownsync as OS, speech as SP, video as VID
from .loudness import integrated_loudness
from .jobs import _fps_ratio, AN, de_pre, en_pre, RN


def _other_film(job, hit, n, log):
    msg = (f"Diese beiden Dateien scheinen nicht derselbe Film zu sein: Von {n} geprüften Stellen passt "
           f"{'keine' if not hit else 'nur eine'} zusammen.")
    log("Achtung: " + msg)
    ask = getattr(job, "_ask", None)
    if ask is not None and not ask(msg + "\nHäufig ist es der falsche Titel einer DVD oder eine Verwechslung der Dateien.\n\nTrotzdem weitermachen? Das Ergebnis wäre vermutlich unbrauchbar."):
        raise ff.Cancelled()
    job._doubt = True


def _tempo_by_picture(fpE, fpG, job, E_dur, G_raw, now, hint=None):
    """Derselbe Film, und in welchem Tempo? Für Fassungen, deren Ton nichts Gemeinsames hat. Rückgabe: (Faktor, Treffer, geprüft) oder None."""
    E = A.norm_rows(VID.VideoTrack(fpE, job._ea_off, 1).coarse(int(E_dur * A.FPS), A.FPS, A.FRAME_T0))
    got = []
    for r in [now] + ([c for c, _ in A.TEMPO_CANDIDATES if c != now] if job.tempo_auto else []):
        d = G_raw * float(r)
        G = A.norm_rows(VID.VideoTrack(fpG, job._da_off, r).coarse(int(d * A.FPS), A.FPS, A.FRAME_T0))
        hit, n = A.pair_score(E, G, int(max(job.maxshift_min * 60, abs(E_dur - d) + 120) * A.FPS))
        ff.dbg(f"[Tempo] am Bild, Faktor {float(r):.6f}: {hit} von {n} Stellen bestätigt")
        got.append((hit, r, n))
    got.sort(key=lambda x: -x[0])
    hit, r, n = got[0]
    # 24 und 23,976 Bilder/s liegen so nah beieinander, dass beide ein wenig passen können
    rest = max((x[0] for x in got if abs(float(x[1] / r) - 1) > 0.002), default=0)
    # … und welches von beiden stimmt, sagt die Bildrate der Dateien: Falsch gewählt liefe der Ton über den Film um sechs Sekunden davon
    near = [x for x in got if hint and x[1] != 1 and abs(float(x[1] / r) - 1) <= 0.002 and abs(float(x[1]) / float(hint) - 1) < 0.0005]
    if near and near[0][0] >= max(2, hit / 3):
        r = near[0][1]
    return (r, hit, n) if hit >= 3 and hit >= 3 * rest and A.pair_verdict(hit, n) == "same" else None


def _faster(r):
    """So viel schneller oder langsamer läuft die anzupassende Fassung, in Worten"""
    return f"{abs(float(r) - 1) * 100:.1f} % {'schneller' if r > 1 else 'langsamer'}".replace(".", ",")


def _odd_tempo(fpE, fpG, job, E_dur, G_raw):
    """Kein bekanntes Tempo passt: am Bild messen und mit derselben Probe bestätigen. Rückgabe wie _tempo_by_picture"""
    from . import oddtempo as OT
    got = OT.find(fpE, fpG)
    if got is None:
        return None
    r, d = got[0], G_raw * float(got[0])
    E, G = (A.norm_rows(VID.VideoTrack(f, o, q).coarse(int(x * A.FPS), A.FPS, A.FRAME_T0)) for f, o, q, x in ((fpE, job._ea_off, 1, E_dur), (fpG, job._da_off, r, d)))
    hit, n = A.pair_score(E, G, int(max(job.maxshift_min * 60, abs(E_dur - d) + 120) * A.FPS))
    ff.dbg(f"[Tempo] am Bild gemessen, Faktor {float(r):.6f}: {hit} von {n} Stellen bestätigt")
    return (r, hit, n) if A.pair_verdict(hit, n) == "same" else None


def _read_pictures(job):
    return VID.Reading([(job._vref_path, job._vref_info), (job.de_path, job._de_info)], job.video_hw)


def _read_ref(job, ea, tell):
    tmp = getattr(job, "_tmp", None)
    return ff.read_all_mono(job.en_path, ea["rel"], A.AN_SR, pre_filters=en_pre(job), expected_dur=ea["duration"], progress=tell, copy_to=os.path.join(tmp, "ton_referenz.mka") if tmp else None)


def _read_dub(job, ea, da, r, tell):
    tmp = getattr(job, "_tmp", None)
    return ff.read_all_mono(job.de_path, da["rel"], A.AN_SR, pre_filters=de_pre(job, r, da), expected_dur=(da["duration"] or ea["duration"]) * float(r), progress=tell, copy_to=os.path.join(tmp, "ton_anzupassen.mka") if tmp else None)


def _analyze(job, ea, da, log, T, forced_ratio=None):
    if getattr(job, "_vid_ok", False) and getattr(job, "_vfp", None) is None and not getattr(job, "_reading", None) and not job.gentle:
        job._reading = _read_pictures(job)              # nebenher, der Ton braucht kaum Rechenleistung
    T.begin("en", "Ton wird dekodiert und analysiert")
    r = Fraction(forced_ratio) if forced_ratio else Fraction(1)
    known = getattr(job, "_season", None) if forced_ratio is None and job.tempo_auto else None
    if known and Fraction(known) != 1:                      # frühere Folgen liefen so: gleich so lesen, aber gegenprüfen
        r = Fraction(known)
    soon = AH.of(job)
    if soon:                                                # beide Spuren nebeneinander, die Referenz ist meist schon unterwegs
        soon.start("ref", lambda tell: _read_ref(job, ea, tell))
        soon.start(f"dub {r}", lambda tell, r=r: _read_dub(job, ea, da, r, tell))
    xe = soon.take("ref", T.part(0, 0.9)) if soon else _read_ref(job, ea, T.part(0, 0.9))
    E_dur = len(xe) / A.AN_SR
    envE = _envelope(xe)
    FE = A.features(xe)
    del xe
    FE16 = FE.astype(np.float16)
    CE, FEf = A.coarse_feat(FE), A.fine_feat(FE)
    del FE

    feats = {}

    def load_de(r, P2):
        xg = soon.take(f"dub {r}", P2) if soon and f"dub {r}" in soon else _read_dub(job, ea, da, r, P2)
        G_dur = len(xg) / A.AN_SR
        feats["envG"] = _envelope(xg)
        FG = A.features(xg)
        del xg
        feats["FG16"] = FG.astype(np.float16)
        return A.coarse_feat(FG), A.fine_feat(FG), G_dur

    tname = "manuell verfeinert" if forced_ratio else "keine"
    T.begin("de", "Ton wird dekodiert und analysiert")
    if known and Fraction(known) != 1:
        CG, FGf, G_dur = load_de(r, T.part(0, 1, "Spur wird im Tempo der übrigen Folgen gelesen"))
        maxshift = int(max(job.maxshift_min * 60, abs(E_dur - G_dur) + 120) * A.FPS)
        if A.pair_verdict(*A.pair_score(CE, CG, maxshift)) == "same":
            tname = "wie die übrigen Folgen"
            log(f"Tempo wie bei den übrigen Folgen (Faktor {float(r):.6f}), am Ton bestätigt.")
        else:
            log("Diese Folge läuft anders als die übrigen, das Tempo wird neu bestimmt.")
            known, r = None, Fraction(1)
    else:
        known = None
    if not known:
        CG, FGf, G_dur = load_de(r, T.part(0, 0.5))
        maxshift = int(max(job.maxshift_min * 60, abs(E_dur - G_dur) + 120) * A.FPS)
    if forced_ratio is None and job.tempo_auto and not known:
        T.update(0.5, "Tempo (PAL) wird geprüft")
        r, tname = A.detect_tempo(CE, CG, maxshift, log, hint=getattr(job, "_fps_hint", None))
        if r != 1:
            CG, FGf, G_dur = load_de(r, T.part(0.55, 1, "Spur wird mit Tempokorrektur neu gelesen"))
            maxshift = int(max(job.maxshift_min * 60, abs(E_dur - G_dur) + 120) * A.FPS)
    by_eye = None
    if forced_ratio is None and not getattr(job, "_pair_ok", False):
        hit, n_ = A.pair_score(CE, CG, maxshift)
        verdict = A.pair_verdict(hit, n_)
        ff.dbg(f"[Gleicher Film?] {hit} von {n_} Stellen bestätigt: {verdict}")
        if verdict == "same":
            job._same_film = True
            log("Schnelltest: Beide Dateien enthalten denselben Film.")
        elif getattr(job, "_vid_ok", False):
            by_eye = f"{'keine' if not hit else 'nur eine' if hit == 1 else f'nur {hit}'} von {n_} Stellen"      # das Bild entscheidet, sobald es gelesen ist
        elif verdict == "different":
            _other_film(job, hit, n_, log)
        job._pair_ok = True
    vE = vG = None
    CEu, CGu = CE, CG
    if getattr(job, "_soon", None):
        job._soon(r)
    if getattr(job, "_vid_ok", False):
        try:
            if getattr(job, "_vfp", None) is None:
                T.begin("vid", "Beide Videos werden gelesen")
                # meist liest es schon, seit die Tonspuren dran waren
                fpE, fpG = (getattr(job, "_reading", None) or _read_pictures(job)).wait(T.part(0, 1, "Beide Videos werden gelesen"))
                job._reading = None
                fpG, job._turned = VID.unmirror(fpE, fpG)
                if job._turned:
                    log(f"{len(job._turned)} Einstellungen sind in der anzupassenden Fassung spiegelverkehrt, zusammen {sum(b - a for a, b in job._turned):.0f} s. Für den Bildvergleich werden sie umgedreht.")
                job._vfp = (fpE, fpG)
            fpE, fpG = job._vfp

            def build_video(r_):
                vE_ = VID.VideoTrack(fpE, job._ea_off, 1)
                vG_ = VID.VideoTrack(fpG, job._da_off, r_)
                CEu_ = np.vstack([CE, A.norm_rows(vE_.coarse(CE.shape[1], A.FPS, A.FRAME_T0))])
                CGu_ = np.vstack([CG, A.norm_rows(vG_.coarse(CG.shape[1], A.FPS, A.FRAME_T0))])
                return vE_, vG_, CEu_, CGu_
            if by_eye:
                T.begin("vid", "Tempo wird am Bild geprüft")
                seen = _tempo_by_picture(fpE, fpG, job, E_dur, G_dur / float(r), r, getattr(job, "_fps_hint", None))
                if job.tempo_auto:                      # Bilder ändern sich langsam: Auch bei 0,7 % falschem Tempo passte ein Fünftel der Stellen. Es gilt, was mehr davon bestätigt
                    odd = _odd_tempo(fpE, fpG, job, E_dur, G_dur / float(r))
                    if odd and (seen is None or abs(float(odd[0] / seen[0]) - 1) > 0.002 and odd[1] > 1.3 * seen[1]):
                        seen = odd
                if seen is None:
                    if verdict == "different":
                        _other_film(job, hit, n_, log)
                else:
                    job._same_film = True
                    log(f"Am Ton passen {by_eye} zusammen, am Bild {seen[1]} von {seen[2]}: Es ist derselbe Film.")
                    if seen[0] != r and job.tempo_auto:
                        r, tname = seen[0], next((n for c, n in A.TEMPO_CANDIDATES if c == seen[0]), "ungewöhnlich, " + _faster(seen[0])) + ", am Bild erkannt"
                        log(f"Tempo am Bild erkannt: {tname} (Faktor {float(r):.6f})")
                        CG, FGf, G_dur = load_de(r, T.part(0.5, 1, "Spur wird mit Tempokorrektur neu gelesen"))
                        maxshift = int(max(job.maxshift_min * 60, abs(E_dur - G_dur) + 120) * A.FPS)
                    # Auch im richtigen Tempo nichts Gemeinsames zu hören? Dann spart sich die Nachsuche am Ton (sie dauert sonst sehr lange)
                    job._deaf = A.pair_verdict(*A.pair_score(CE, CG, maxshift)) == "different"
            vE, vG, CEu, CGu = build_video(r)
            if not getattr(job, "_own_done", False):            # einmal je Auftrag: Das berichtigte Bild bleibt in job._vfp
                job._own_done = True
                fpG, job._own = OS.straighten(fpG, anchors(CE, CG, maxshift), vE, vG)
                if job._own:
                    job._vfp = (fpE, fpG)
                    log(OS.told(job._own, AN(job)))
                    vE, vG, CEu, CGu = build_video(r)
            log(f"Bildabgleich aktiv: {len(vE.cuts)} / {len(vG.cuts)} Kameraschnitte erkannt.")
        except ff.Cancelled:
            raise
        except Exception as e:
            log(f"Hinweis: Bildabgleich nicht möglich ({e}) – es wird nur der Ton verglichen.")
            vE = vG = None
            CEu, CGu = CE, CG
    T.begin("offs", "Versatzkurve wird berechnet")
    chunks = A.coarse_offsets(CEu, CGu, maxshift, T.part(0, 0.75), job.allow_reorder)
    if vE is not None:
        # Plausibel? Passen die Bilder an den gefundenen Stellen zusammen? Sonst nur Ton verwenden
        # (z. B. völlig anderer Bildausschnitt, anderes Video in der Datei).
        tt, dd = [], []
        for e, d, c in chunks:
            if d is not None and c > 0.5:
                t0 = e / A.FPS + 5.0
                tt.append(t0)
                dd.append(d / A.FPS)
        med = None
        if len(tt) >= 5:
            sv = vE.sim(vG, np.array(tt), np.array(tt) + np.array(dd))
            sv = sv[np.isfinite(sv)]
            med = float(np.median(sv)) if len(sv) >= 5 else None
        ff.dbg(f"[Bild] Übereinstimmung an den Ton-Treffern: {med}")
        if med is not None and med < 0.3:
            log("Hinweis: Die Bilder der beiden Dateien passen kaum zusammen (anderer Bildausschnitt?) – "
                "Bildabgleich wird nicht verwendet.")
            vE = vG = None
            CEu, CGu = CE, CG
            chunks = A.coarse_offsets(CE, CG, maxshift, T.part(0.5, 0.75), job.allow_reorder)
    if job.tempo_auto and not getattr(job, "_tempo_fixed", False):          # sonst hebt der Mittelwert über die Rücksprünge die Korrektur wieder auf
        drift, npairs = A.estimate_drift(chunks)
        ff.dbg(f"[Tempo] Drift aus Versatzkurve: {drift * 1e6:+.1f} ppm ({npairs} Paare)")
        # Die Kurve hat ein Raster von 10 ms: Bei kurzen Clips täuscht das eine Drift vor. Kleineres misst der Feinabgleich genauer
        if abs(drift) > max(5e-5, 0.03 / E_dur):
            r = Fraction(float(r) / (1 + drift)).limit_denominator(20000)
            tname = f"{tname}, nachjustiert"
            log(f"Tempo nachjustiert: Faktor {float(r):.6f} (Drift {drift * 1e6:+.0f} ppm)")
            CG, FGf, G_dur = load_de(r, T.part(0.75, 0.85, "Tempo nachjustiert – neu lesen"))
            CEu, CGu = CE, CG
            if vE is not None:
                vE, vG, CEu, CGu = build_video(r)
            chunks = A.coarse_offsets(CEu, CGu, maxshift, T.part(0.85, 0.97, "Versatzkurve wird neu berechnet"),
                                      job.allow_reorder)
    runs = A.build_runs(chunks, job.allow_reorder)
    if runs and vE is not None:
        runs = _unify_runs(runs, FEf, FGf, vE, vG, log)
        if len(runs) == 1:
            log("Bild: keine Schnittunterschiede gefunden – die Spur wird nur im Tempo angepasst und verschoben; "
                "kleine Ton-Aussetzer der Datei werden ohne Referenz-Ton überbrückt.")
    if not runs:
        raise RuntimeError("Keine Übereinstimmung zwischen den Spuren gefunden. Sind es wirklich "
                           "zwei Fassungen desselben Films?")
    T.update(0.98, "Schnittstellen werden bestimmt")
    good = sum(1 for c in chunks if c[1] is not None and c[2] >= A.THR)
    log(f"{good} von {len(chunks)} Abschnitten zugeordnet, {len(runs)} zusammenhängende Bereiche.")
    if getattr(job, "_doubt", False) and vE is None and good < 0.2 * len(chunks):      # So viel passt auch bei zwei fremden Filmen zufällig. Die Prüfrunde rechnete daran über eine Stunde
        raise RuntimeError("Das sind zwei verschiedene Filme: Weder Ton noch Bild passen zusammen. Bitte prüfe beide Dateien. Bei einer DVD mit mehreren Filmen wähle den anderen Titel.")

    def _vsim(x0, x1, d):
        tE = np.arange(x0, x1) / A.FPS + A.FRAME_T0
        return vE.sim(vG, tE, tE + d / A.FPS)
    vsim = _vsim if vE is not None else None
    plan = []
    for R in runs:
        plan.append(dict(start=None, end=None, d=R.d / A.FPS, chunks=R.chunks, cut_in=None,
                         cut_out=None, pure_in=False, kind_in=None, reorder=getattr(R, "reorder", False)))
        if getattr(R, "unified", False):     # Versatz aus Bild+Ton-Abgleich: Feinmessung breiter suchen lassen,
            plan[-1]["m"], plan[-1]["tol"] = 0.26, 0.24     # damit Sprünge bis 0,2 s im Bereich gefunden werden
    plan[0]["start"] = max(0.0, -plan[0]["d"])
    plan[-1]["end"] = min(E_dur, G_dur - plan[-1]["d"])
    # Filmanfang und -ende: wo passt die anzupassende Spur wirklich? (Studio-Logo, Abspann)
    # Nichts automatisch ändern – die Prüfrunde macht daraus einen Prüfpunkt.
    edge = {}
    h = A.edge_trim(FEf, FGf, runs[0], True, vsim=vsim) / A.FPS + A.FRAME_T0 - 0.5 / A.FPS
    if h > plan[0]["start"] + 0.5:
        ff.dbg(f"[Rand] Anfang: anzupassende Spur passt erst ab {h:.2f} s")
        edge["head"] = float(h)
    e = A.edge_trim(FEf, FGf, runs[-1], False, vsim=vsim) / A.FPS + A.FRAME_T0 - 0.5 / A.FPS
    if e < plan[-1]["end"] - 0.5:
        ff.dbg(f"[Rand] Ende: anzupassende Spur passt nur bis {e:.2f} s")
        edge["tail"] = float(e)
    for k in range(len(runs) - 1):
        RA, RB = runs[k], runs[k + 1]
        L0 = max(0, RA.d - RB.d)
        gap = RB.e0 - RA.e1
        # Sprung zurück, der nicht durch eine Lücke in der Referenz erklärbar ist = umgestellte Szene
        jump = L0 > gap + 2 * A.CHUNK
        if jump:
            L0 = 0
        c1, c2, conf = A.find_cut(FEf, FGf, RA, RB, L0=L0, vsim=vsim)
        pure = abs((c2 - c1) - L0) <= 50   # reine Einfügung bzw. reine Entfernung / Sprung
        kind = "jump" if jump else ("insert" if L0 > 0 else "remove") if pure else "replace"
        ff.dbg(f"[Schnitt] Bereich {k}→{k + 1}: Art {kind}, Versatz {RA.d / A.FPS:+.2f} → {RB.d / A.FPS:+.2f} s")
        plan[k + 1]["kind_in"] = kind
        if pure:
            c2 = c1 + L0
        plan[k]["end"] = c1 / A.FPS + A.FRAME_T0 - 0.5 / A.FPS
        plan[k + 1]["start"] = c2 / A.FPS + A.FRAME_T0 - 0.5 / A.FPS
        plan[k]["cut_out"] = plan[k + 1]["cut_in"] = conf
        plan[k + 1]["pure_in"] = pure
    for p in plan:
        p["start"] = max(p["start"], -p["d"], 0.0)
        p["end"] = min(p["end"], G_dur - p["d"], E_dur)
        p["ncc"] = float(np.mean([c[2] for c in p["chunks"]]))
    plan = [p for p in plan if p["end"] - p["start"] > 0.05]
    for i, p in enumerate(plan):
        p["pid"] = i            # feste Kennung (bleibt beim Aufteilen erhalten)
        p["bid_out"] = i        # Kennung der Grenze nach diesem Bereich
    valid = sum(1 for c in chunks if c[1] is not None or c[2] > 0) or 1
    return dict(plan=plan, ratio=r, tempo_name=tname, E_dur=E_dur, G_dur=G_dur, chunks=chunks,
                match_frac=good / valid, vE=vE, vG=vG, envE=envE, envG=feats.get("envG"), edge=edge,
                FE16=FE16, FG16=feats.get("FG16"))


UNIFY_MAX = 0.6     # s: nur so kleine Versatzunterschiede zwischen Nachbarbereichen werden geprüft
UNIFY_CAND = 30     # Suchrand in Frames (±0,3 s) für den Ton-/Bild-Versatz eines Bereichs


def anchors(CE, CG, maxshift, step=8.0):
    """Schnelle Übersicht über den ganzen Film: [(Zeit, Versatz)] in s, nur wo zwei benachbarte Stücke denselben Versatz bestätigen"""
    n, W = CE.shape[1], A.CHUNK
    pos = np.arange(0, max(1, n - W), int(step * A.FPS))

    def one(p):
        c = A._chunk(CE, int(p))
        r = A.ncc_search(c, CG, int(p) - maxshift, int(p) + maxshift) if c is not None else None
        return (p, r[0] - p, r[1]) if r else None
    with ThreadPoolExecutor(A._workers()) as ex:
        got = [x for x in ex.map(one, pos) if x and x[2] >= A.THR]
    out = []
    for i, (p, d, _) in enumerate(got):
        near = [q for q in got[max(0, i - 3):i + 4] if q[0] != p and abs(q[0] - p) <= 3.1 * step * A.FPS]
        if any(abs(q[1] - d) <= A.TOL + 2 for q in near):
            out.append(((p + W / 2) / A.FPS, d / A.FPS))
    return out


WHOLE_SEEN, STEADY = 0.6, 0.2   # für so viel des Films muss es belegt sein, und so viel (s) darf der Versatz höchstens schwanken


def _one_shift(d):
    """Der eine Versatz des ganzen Films oder None, wenn er in kleinen Schritten wandert"""
    lo, mid, hi = np.quantile(d, (0.05, 0.5, 0.95))
    return float(mid) if hi - lo <= STEADY else None


def forecast(points, E_dur, G_dur):
    """Prognose aus den Versatzsprüngen: Springt der Versatz zurück, hat die Referenz dort mehr, und das bleibt im Original.
    Rückgabe: dict(orig = Sekunden im Original, extra = nicht gebrauchte Sekunden, cuts = Zahl der Wechsel, seen = Anteil des Films, für den das belegt ist, worth) oder None"""
    if len(points) < 8:
        return None
    runs = []                                       # Stücke mit gleichem Versatz: [Versatz, Punkte]
    for t, d in points:
        if runs and abs(d - runs[-1][0]) < 0.5:
            runs[-1][1].append(t)
            runs[-1][0] = d
        else:
            runs.append([d, [t]])
    k = 1
    while k < len(runs) - 1:                        # kurz hin und wieder zurück: wiederkehrende Musik, kein anderer Schnitt
        a, b, c = runs[k - 1:k + 2]
        if len(b[1]) <= 5 and abs(a[0] - c[0]) < 0.6 * min(abs(b[0] - a[0]), abs(b[0] - c[0])):
            del runs[k]
            if abs(a[0] - c[0]) < 0.5:
                a[1] += c[1]
                a[0] = c[0]
                del runs[k]
            k = max(1, k - 1)
        else:
            k += 1
    for end in (0, -1):                             # ein einzelner Ausreißer ganz am Rand
        while len(runs) > 2 and len(runs[end][1]) <= 2 and abs(runs[end][0] - runs[1 if end == 0 else -2][0]) > 60:
            del runs[end]
    t, d = np.array([(x, r[0]) for r in runs for x in r[1]]).T
    orig = min(t[0], max(0.0, -d[0])) + min(E_dur - t[-1], max(0.0, E_dur + d[-1] - G_dur))
    extra = max(0.0, d[0]) + max(0.0, G_dur - E_dur - d[-1])
    cuts = 0
    for a, b, u, v in zip(d, d[1:], t, t[1:]):
        if abs(b - a) < 0.5:
            continue
        cuts += 1
        orig += min(v - u, max(0.0, a - b))         # umgestellte Szenen springen weit zurück, ohne dass etwas fehlt
        extra += max(0.0, b - a)
    orig = min(orig, E_dur)
    seen = len({int(x // 60) for x in t}) / max(1, int(np.ceil(E_dur / 60)))
    share = orig / E_dur
    worth = "gut" if share < 0.05 else "mittel" if share < 0.2 else "schlecht"
    return dict(orig=float(orig), extra=float(extra), cuts=cuts, seen=float(seen), share=float(share), worth=worth, shift=_one_shift([x for _, x in points]) if not cuts and seen >= WHOLE_SEEN else None)


def fits(f):
    """Beide gleich geschnitten? Das ist die häufigste Frage überhaupt, und die Antwort soll niemand aus Zahlen herauslesen müssen"""
    x = f and f.get("shift")
    if x is None:
        return ""
    return "Passt ohne Schnitt und ohne Versatz." if abs(x) < 0.04 else f"Passt ohne Schnitt, der Ton liegt {abs(x):.2f} s {'später' if x > 0 else 'früher'}.".replace(".", ",", 1)


VAGUE, UNSEEN = 0.45, 0.35      # unter diesem belegten Anteil ist die Prognose unsicher; so viel vom Rest kann im schlechten Fall im Original bleiben
# Gemessen: doppelt gedrehter Film, 28 % belegt, vorhergesagt 7 %, geworden sind es 25 %


WORTH = {"gut": "Das lohnt sich.", "mittel": "Das geht, einige Szenen bleiben aber im Original.", "schlecht": "Überlege dir das: Ein großer Teil bleibt im Original, der Ton wechselt oft."}


def forecast_text(f, other="der anzupassenden Fassung"):
    if f is None:
        return "Wie viel davon in der neuen Sprache läuft, lässt sich vorab nicht sagen: Beide Fassungen haben zu wenig gemeinsame Geräusche."
    if f["seen"] < VAGUE:                              # für den größten Teil des Films fehlt der Beleg: keine genaue Zahl vortäuschen
        lo, hi = 100 * f["share"], 100 * min(0.9, f["share"] + UNSEEN * (1 - f["seen"]))
        return (f"Prognose unsicher: Zwischen {lo:.0f} und {5 * round(hi / 5):.0f} % bleiben im Original. Beide Fassungen haben nur in {100 * f['seen']:.0f} % des Films gemeinsame Geräusche, "
                "den Rest muss das Bild zuordnen. Genau zeigt es sich erst beim Rechnen.")
    word = WORTH[f["worth"]]
    return (f"Prognose: Etwa {ff.fmt_time(f['orig'], ms=False)} bleiben im Original ({100 * f['share']:.0f} %), {f['cuts']} Schnitte sind anders" +
            (f", {ff.fmt_time(f['extra'], ms=False)} gibt es nur in {other}" if f["extra"] >= 20 else "") + f". {word}")


SOUND_WEAK = ("Der Ton der beiden Fassungen hat wenig gemeinsam, wahrscheinlich wurde er neu gemischt. Dann entscheidet vor allem das Bild: "
              "Es dauert länger, und Sätze können etwas danebenliegen. Hör dir das Ergebnis in der Kontrolle an.")
SOUND_ALONE = ("Der Ton der beiden Fassungen hat wenig gemeinsam, und einer Datei fehlt das Bild. Damit bleibt kaum etwas zum Vergleichen: "
               "Nimm wenn möglich eine Fassung mit Bild.")


def sound_weak(hit, n):
    """Zu wenig gemeinsamer Ton, um sich darauf zu verlassen. Mit 18 % bestätigten Stellen gelang ein ganzer Film auf 40 ms genau"""
    return n >= 8 and hit / n < 0.12


def check_pair(en_path, en_track, de_path, de_track, progress=None, maxshift_min=15.0):
    """Schnelltest vor dem Auftrag, etwa 20 s: Sind das zwei Fassungen desselben Films?
    Rückgabe: dict(verdict="same"|"different"|"unsure", hit, n, text, tempo)."""
    P = progress or (lambda f, t="": None)
    a, b = ff.probe(en_path), ff.probe(de_path)
    P(0.02, "Beide Tonspuren werden gelesen")
    done, raw = [0.0, 0.0], [None, None]

    def rd(i, path, rel, dur):
        def pg(f):
            done[i] = f
            P(0.02 + 0.68 * min(done), "Beide Tonspuren werden gelesen")
        raw[i] = ff.read_all_mono(path, rel, A.AN_SR, expected_dur=dur, progress=pg)
        return A.coarse_feat(A.features(raw[i]))
    with ThreadPoolExecutor(2) as ex:
        fs = [ex.submit(rd, i, p, r, x["audio"][r]["duration"]) for i, (p, r, x) in enumerate(((en_path, en_track, a), (de_path, de_track, b)))]
        CE, CG = fs[0].result(), fs[1].result()
    hint = _fps_ratio(a, b)
    pal = float(A.TEMPO_CANDIDATES[1][0])
    cands = sorted((1.0, pal, 1 / pal), key=lambda r: abs(r - float(hint)) if hint else abs(r - 1))
    best = (0, 0, 1.0)
    for k, r in enumerate(cands):
        P(0.7 + 0.1 * k, "Stellen werden verglichen")
        G = CG if r == 1 else A._resample_feat(CG, r)
        ms = int(max(maxshift_min * 60, abs(CE.shape[1] - G.shape[1]) / A.FPS + 120) * A.FPS)
        hit, n = A.pair_score(CE, G, ms)
        if hit > best[0] or not best[1]:
            best = (hit, n, r)
        if n and hit / n >= 0.15:
            break
    hit, n, r = best
    v, odd, got = A.pair_verdict(hit, n), False, None
    if v != "same" and a["video"] and b["video"]:       # Der Ton sagt nichts oder läuft in einem Tempo, das hier nicht dabei war: Das Bild weiß mehr
        from . import oddtempo as OT
        P(0.88, "Das Bild wird verglichen, das dauert etwas länger")
        try:
            got = OT.find(*VID.Reading([(en_path, a), (de_path, b)]).wait(lambda f: P(0.88 + 0.03 * f, "Das Bild wird verglichen, das dauert etwas länger")))
        except ff.Cancelled:
            raise
        except Exception as e:      # noqa: BLE001 – ohne Bild bleibt es beim Urteil des Tons
            ff.dbg(f"[Schnelltest] Bild nicht vergleichbar: {e}")
            got = None
        if got:
            v, r = "same", float(got[0])
            odd = all(abs(r - c) > 0.002 for c in cands)
            G = CG if r == 1 else A._resample_feat(CG, r)
            hit, n = A.pair_score(CE, G, int(max(maxshift_min * 60, abs(CE.shape[1] - G.shape[1]) / A.FPS + 120) * A.FPS))
    head = {"same": "Das ist derselbe Film.", "different": "Das scheinen zwei verschiedene Filme zu sein.", "unsure": "Das lässt sich im Schnelltest nicht sicher sagen."}[v]
    text, notes = head + f" {hit} von {n} geprüften Stellen passen zusammen.", []           # notes: was der Nutzer wissen oder tun sollte, einzeln für die Seite
    if v == "same" and r != 1:
        text += f" Die Fassungen laufen verschieden schnell ({_faster(r)}), das gleicht DubSplice aus." if odd else " Die Fassungen laufen verschieden schnell (PAL), das gleicht DubSplice aus."
    # Schon wenige bestätigte Stellen genügen: Mit 18 % gelang ein ganzer Film auf 40 ms genau
    sound = 100 * (1 - np.exp(-(hit / n) / 0.15)) if n else 0.0
    da_, db_ = a["audio"][en_track]["duration"] or a["duration"], (b["audio"][de_track]["duration"] or b["duration"]) * r
    length = 100 * max(0.0, 1 - abs(da_ - db_) / max(da_, db_, 1.0) / 0.4)
    fit = dict(ton=int(round(sound)), länge=int(round(length)), gesamt=int(round((0.75 * sound + 0.25 * length) if v != "different" else 0.3 * sound)))
    if v != "different":
        text += f" Passung {fit['gesamt']} % (Ton {fit['ton']} %, Länge {fit['länge']} %)."
    weak = v != "different" and sound_weak(hit, n)
    if weak:
        notes.append(SOUND_WEAK if a["video"] and b["video"] else SOUND_ALONE)
        text += " " + notes[-1]
    look = None
    if v == "same":
        P(0.92, "Prognose wird berechnet")
        G = CG if r == 1 else A._resample_feat(CG, r)
        spots = anchors(CE, G, int(max(maxshift_min * 60, abs(CE.shape[1] - G.shape[1]) / A.FPS + 120) * A.FPS))
        look = forecast(spots, CE.shape[1] / A.FPS, G.shape[1] / A.FPS)
        text += " " + " ".join(x for x in (fits(look), forecast_text(look)) if x)
        notes += [forecast_text(look)] if look is None or look["seen"] < VAGUE else []
    # Hat das Original mehrere Tonspuren, passt eine andere vielleicht viel besser: Bei manchen Filmen wurde jede Sprache mit eigenen Geräuschen gemischt
    track = None
    more = [x for x in a["audio"] if x["rel"] != en_track and x["channels"] and not re.search(r"komment|comment|descri|beschreib", x["title"] or "", re.I) and "comment" not in x["flags"]][:3]
    if more and v != "different" and hit / max(1, n) < 0.8:
        P(0.93, "Weitere Tonspuren der Referenz werden verglichen")
        G = CG if r == 1 else A._resample_feat(CG, r)
        with ThreadPoolExecutor(2) as ex:
            feats = list(ex.map(lambda x: A.coarse_feat(A.features(ff.read_all_mono(en_path, x["rel"], A.AN_SR, expected_dur=x["duration"]))), more))
        got = []
        for x, C in zip(more, feats):
            h2, n2 = A.pair_score(C, G, int(max(maxshift_min * 60, abs(C.shape[1] - G.shape[1]) / A.FPS + 120) * A.FPS))
            got.append((h2 / max(1, n2), h2, n2, x))
        s2, h2, n2, x = max(got, key=lambda z: z[0])
        if s2 >= 1.25 * hit / max(1, n) and h2 >= hit + 4:
            from .translate import lang_from_tag, lang_name
            code = lang_from_tag(x["lang"])
            track = dict(rel=x["rel"], lang=code or "", name=f"Spur {x['rel'] + 1}" + (f" ({lang_name(code)})" if code else ""), hit=h2, n=n2)
            notes.append(f"Zum Vergleichen passt eine andere Tonspur der Referenz besser: {track['name']} stimmt an {h2} von {n2} Stellen überein, die gewählte an {hit}.")
            text += " " + notes[-1]
    if look and look["orig"] >= 480 and look["extra"] >= 300 and look["seen"] >= VAGUE:
        notes.append("Beide Fassungen wählen verschiedene Szenen aus. Bleibt danach viel im Original, hilft beim fertigen Film „Synchronton ohne Lücke“: Dann richtet sich das Bild nach dem Schnitt der Synchronfassung.")
        text += " " + notes[-1]
    if v == "same" and a["video"] and b["video"] and look:
        P(0.94, "Passen Bild und Ton in beiden Dateien zusammen?")
        from . import apart as APA
        try:
            x = raw[1] if r == 1 else np.interp(np.arange(int(len(raw[1]) * r)) / r, np.arange(len(raw[1])), raw[1]).astype(np.float32)
            bad, seen, far = APA.glance(a, en_track, b, de_track, r, spots, (raw[0], x))
            if bad >= 3 and bad >= 0.2 * seen:
                notes.append(f"Achtung: An {bad} von {seen} geprüften Stellen widersprechen sich Ton und Bild, um bis zu {far:.1f} s. ".replace(f"{far:.1f}", f"{far:.1f}".replace(".", ",")) +
                             "In einer der beiden Dateien passt der Ton nicht zu ihrem eigenen Bild. Hast du eine andere Quelle, versuch lieber die. Sonst entscheidest du im Editor je Stelle.")
                text += " " + notes[-1]
        except ff.Cancelled:
            raise
        except Exception as e:      # noqa: BLE001 – nur eine zusätzliche Warnung
            ff.dbg(f"[Schnelltest] Ton gegen Bild nicht messbar: {e}")
    P(0.95, "Schwankt das Tempo?")
    from . import warp
    sway = None if got else warp.glance(CE, CG)         # am Bild gemessen, überall gleich schnell
    if sway:
        notes.append("Achtung: Das Tempo der Aufnahme schwankt (" + " bis ".join(f"{100 * x:.1f}" for x in sway).replace(".", ",") + " % der Referenz). Lass sie zuerst mit „Schwankt das Tempo?“ begradigen.")
        text += " " + notes[-1]
    P(1.0, "Fertig")
    sure = look and look["seen"] >= VAGUE
    return dict(verdict=v, hit=hit, n=n, text=text, head=head, advice=(fits(look) or WORTH[look["worth"]]) if sure else "", sure=bool(sure), notes=notes, tempo=round(r, 6), odd=_faster(r) if odd else "", fit=fit, length=fit["länge"], forecast=look, sway=sway, track=track, weak=weak)


def _run_curves(R, FEf, FGf, vE, vG, cand):
    """Ton- und Bild-Übereinstimmung eines Bereichs für jeden Kandidaten-Versatz (Frames)."""
    x0, x1 = R.e0, min(R.e1, FEf.shape[1])
    W = 200
    nwin = int(max(1, min(40, (x1 - x0) // 250)))
    starts = np.linspace(x0, max(x0, x1 - W), nwin).astype(int)
    aud = np.array([float(np.mean([A._sim(FEf, FGf, st, st + W, int(d)).mean() for st in starts]))
                    for d in cand])
    vid = None
    if vE is not None:
        tE = np.concatenate([np.arange(st, st + W, 4) for st in starts]) / A.FPS + A.FRAME_T0
        vid = []
        for d in cand:
            v = vE.sim(vG, tE, tE + d / A.FPS)
            v = v[np.isfinite(v)]
            vid.append(float(v.mean()) if len(v) > 10 else np.nan)
        vid = np.array(vid)
        if not np.isfinite(vid).any():
            vid = None
    return aud, vid


def _unify_runs(runs, FEf, FGf, vE, vG, log):
    """Schein-Sprünge entfernen: Ton und Bild können um einen festen Betrag gegeneinander versetzt sein
    (z. B. AVI-Aufnahmen: Ton liegt in der Datei 0,1 s hinter dem Bild). Die gemeinsame Grobsuche nimmt dann
    abschnittsweise mal den Bild-, mal den Ton-Wert – daraus würden lauter kleine „Schnitte“.

    - Für jeden Bereich wird der Versatz getrennt per Ton und per Bild bestimmt.
    - Der Ton-Bild-Versatz der anzupassenden Datei = Median (Ton − Bild) über die eindeutigen Bereiche.
    - Wo der Ton nicht eindeutig ist (z. B. nur Sprecher, andere Stimmen), gilt Bild + Ton-Bild-Versatz.
    - Ein Schnitt bleibt nur, wenn auch das Bild ihn zeigt. Sonst werden die Bereiche zusammengelegt;
      ein kleiner Ton-Sprung bis 0,2 s (Aussetzer in der Datei) wird in der Feinstufe als Versatzsprung
      gefunden und wie jeder andere behandelt.
    Rückgabe: die zusammengelegten Bereiche."""
    if len(runs) < 2 or vE is None:
        return runs
    info = []
    for R in runs:
        cand = np.arange(R.d - UNIFY_CAND, R.d + UNIFY_CAND + 1, 1)
        aud, vid = _run_curves(R, FEf, FGf, vE, vG, cand)
        ia = int(np.argmax(aud))
        a_clear = aud[ia] >= 0.12 and aud[ia] - float(np.median(aud)) >= 0.05
        iv = int(np.nanargmax(vid)) if vid is not None else None
        info.append(dict(cand=cand, aud=aud, vid=vid, d_aud=int(cand[ia]), a_clear=a_clear,
                         d_vid=int(cand[iv]) if iv is not None else None,
                         v_peak=float(vid[iv]) if iv is not None else None))
    diffs = [x["d_aud"] - x["d_vid"] for x in info if x["a_clear"] and x["d_vid"] is not None]
    av = int(np.median(diffs)) if len(diffs) >= 2 else (diffs[0] if diffs else 0)

    def vid_at(x, d):
        if x["vid"] is None:
            return None
        j = int(np.clip(d - x["cand"][0], 0, len(x["cand"]) - 1))
        return float(x["vid"][j])

    def same_picture(i, j):
        """Zeigt das Bild KEINEN Schnitt zwischen Bereich i und j? Jede Seite muss den Bild-Versatz der
        anderen fast genauso gut finden wie den eigenen."""
        a, b = info[i], info[j]
        if a["d_vid"] is None or b["d_vid"] is None:
            return False
        va, vb = vid_at(a, b["d_vid"]), vid_at(b, a["d_vid"])
        return (va is not None and vb is not None and a["v_peak"] - va <= 0.012 and b["v_peak"] - vb <= 0.012
                and abs(a["d_vid"] - b["d_vid"]) <= 6)

    for R, x in zip(runs, info):
        tgt = x["d_aud"] if x["a_clear"] else (x["d_vid"] + av if x["d_vid"] is not None else R.d)
        x["tgt"] = int(tgt)
        ff.dbg(f"[Abgleich] EN {R.e0 / A.FPS:7.1f}–{R.e1 / A.FPS:7.1f} s: grob {R.d / A.FPS:+.3f} s, "
               f"Ton {x['d_aud'] / A.FPS:+.3f} s ({'eindeutig' if x['a_clear'] else 'unklar'}, "
               f"Gipfel {float(np.max(x['aud'])):.2f}), Bild "
               f"{(x['d_vid'] / A.FPS) if x['d_vid'] is not None else float('nan'):+.3f} s "
               f"→ {tgt / A.FPS:+.3f} s")
    out = []
    n_phantom = 0
    for i, R in enumerate(runs):
        x = info[i]
        if out:
            P, px = out[-1]
            cont = (not getattr(R, "reorder", False) and not getattr(P, "reorder", False)
                    and abs(x["tgt"] - px["tgt"]) <= UNIFY_MAX * A.FPS and abs(R.d - P.d) <= UNIFY_MAX * A.FPS
                    and same_picture(px["idx"], i))
            if cont and abs(x["tgt"] - px["tgt"]) <= SOFT_MAX * A.FPS:
                # gleicher Versatz oder kleiner Ton-Sprung (bis 0,2 s) ohne Bild-Schnitt: ein Bereich. Den Sprung
                # findet die Feinstufe als Versatzsprung; er wird dann wie jeder andere behandelt (keine TV-Aufnahme:
                # mit der deutschen Spur überbrückt; TV-Aufnahme: nach der gewählten Fehler-Behandlung).
                P.chunks.extend(R.chunks)
                P.unified = True
                n_phantom += 1
                continue
        if R._d is None and x["tgt"] != R.d:
            R.unified = True
        R._d = x["tgt"]
        out.append((R, dict(x, idx=i)))
    runs2 = [R for R, _ in out]
    vG.shift(av / A.FPS)            # ab hier gilt überall: Versatz des Tons = Versatz des Bildes
    if n_phantom or av:
        log(f"Bild und Ton abgeglichen: Ton der anzupassenden Datei liegt {av * 1000 / A.FPS:+.0f} ms gegen "
            f"das eigene Bild" + (f"; {n_phantom} Schein-Sprung/-Sprünge ohne Bild-Schnitt entfernt"
                                  if n_phantom else "") + ".")
    return runs2


def _inserts_from_plan(plan, E_dur):
    """Englische Lücken: (key, start, end, run_before, run_after)."""
    ins = []
    t = 0.0
    for k, p in enumerate(plan):
        if p["start"] > t + 1e-4:
            ins.append(("pre" if k == 0 else k - 1, t, p["start"], k - 1 if k else None, k))
        t = max(t, p["end"])
    if t < E_dur - 1e-4:
        ins.append(("post", t, E_dur, len(plan) - 1, None))
    return ins


M = 0.08   # Suchrand für GCC in Sekunden
M_WIDE = 0.35      # zweiter Versuch, wenn im engen Fenster nichts zu finden ist: Der Ton springt in alten Aufnahmen
                   # auch innerhalb eines Bereichs, ohne dass das Bild einen Schnitt zeigt
ANCHOR = 2.0
ANCHOR_EVERY = 20.0   # ein Messpunkt alle 20 s (findet auch kleine Versatzsprünge)
CW = 0.35  # halbe Fensterbreite der Schnitt-Feinsuche (s)
CM = 0.06  # Rand für Versatzkorrektur (s)


def _snippet_pass(path, rel, filters, SR, layout, C, reqs, handler, P):
    """Liest alle angeforderten Ausschnitte (start, länge, schlüssel) in einem Durchgang."""
    reqs = sorted(reqs, key=lambda r: r[0])
    if not reqs:
        return
    st = ff.PCMStream(ff.decode_cmd(path, rel, SR, layout=layout, pre_filters=filters), C,
                      ring_samples=SR * 36)
    try:
        for i, (s, n, key) in enumerate(reqs):
            handler(key, st.read(s, n))
            P(i / len(reqs))
    finally:
        st.close()


def _add_long(lst, s0, n, key, SR, maxlen=20):
    """Lange Ausschnitte in Stücke ≤ maxlen Sekunden teilen (Ringpuffer)."""
    step = int(maxlen * SR)
    i = 0
    while i < n:
        lst.append((s0 + i, min(step, n - i), key + (i,)))
        i += step


def _speech_windows(plan, E_dur, ext):
    """Fenster (Ausgabe-Zeit) für die Sprecherkennung an jedem Übergang."""
    w = []
    for k in range(len(plan) - 1):
        a, b = plan[k]["end"], plan[k + 1]["start"]
        dA, dB = plan[k]["d"], plan[k + 1]["d"]
        w += [(("enA", k), "en", a - ext - 2, a + 2, 0.0), (("enB", k), "en", b - 2, b + ext + 2, 0.0),
              (("deA", k), "de", a - ext - 2, a + 1, dA), (("deB", k), "de", b - 1, b + ext + 2, dB)]
    if plan[0]["start"] > 0.05:
        b, d = plan[0]["start"], plan[0]["d"]
        w += [(("enB", "pre"), "en", b - 2, b + ext + 2, 0.0), (("deB", "pre"), "de", b - 1, b + ext + 2, d)]
    if plan[-1]["end"] < E_dur - 0.05:
        a, d = plan[-1]["end"], plan[-1]["d"]
        w += [(("enA", "post"), "en", a - ext - 2, a + 2, 0.0), (("deA", "post"), "de", a - ext - 2, a + 1, d)]
    return [x for x in w if x[3] > x[2]]


def _fine(job, ea, da, res, SR, layout, C, log, T, want_speech=False, want_subs=False):
    T.begin("fine", "Messpunkte werden gelesen")
    plan = res["plan"]
    r = res["ratio"]
    de_flt = de_pre(job, r, da)
    en_req, de_req = [], []
    for k, p in enumerate(plan):
        p["anchors"] = []
        lo, hi = p["start"] + 0.3, p["end"] - ANCHOR - 0.3
        if hi <= lo:
            continue
        cands = [(e / A.FPS + 4.0, c) for e, d, c in p["chunks"]]
        cands = [x for x in cands if lo <= x[0] <= hi]
        if not cands:
            cands = [((lo + hi) / 2, 0.0)]
        nb = max(8, int((hi - lo) / ANCHOR_EVERY))
        edges = np.linspace(lo, hi + 1e-6, nb + 1)
        chosen = []
        for i in range(nb):
            inb = [x for x in cands if edges[i] <= x[0] < edges[i + 1]]
            if inb:
                chosen.append(max(inb, key=lambda x: x[1])[0])
        for i, t in enumerate(chosen):
            en_req.append((int(round(t * SR)), int(ANCHOR * SR), ("xc", k, i)))
            de_req.append((int(round((t + p["d"] - M_WIDE) * SR)), int((ANCHOR + 2 * M_WIDE) * SR), ("xc", k, i)))
            p["anchors"].append([t, None, None])
    # Schnittstellen-Feinsuche: Ausschnitte um jede reine Einfügung/Entfernung
    cut_req = {}
    nreq = int((2 * CW + 2 * CM) * SR)
    for k in range(len(plan) - 1):
        Ap, Bp = plan[k], plan[k + 1]
        if not Bp.get("pure_in"):
            continue
        L = Ap["d"] - Bp["d"] if Bp.get("kind_in") == "insert" else 0.0
        c = Ap["end"]
        if L > 0:   # Englisch hat mehr: deutsche Spur läuft durch
            spec = {"x": ("de", c + Ap["d"]), "a": ("en", c), "b": ("en", c + L)}
        else:       # Deutsch hat mehr: englische Spur läuft durch
            spec = {"x": ("en", c), "a": ("de", c + Ap["d"]), "b": ("de", c + Bp["d"])}
        cut_req[k] = (L, spec)
        for role, (which, t) in spec.items():
            s0 = int(round((t - CW - CM) * SR))
            (en_req if which == "en" else de_req).append((s0, nreq, ("cut", k, role)))
            spec[role] = (which, t, s0)

    if job.loudness:
        for key, a, b, kb, ka in _inserts_from_plan(plan, res["E_dur"]):
            for side, kk in (("vor", kb), ("nach", ka)):
                if kk is None:
                    continue
                p = plan[kk]
                s, e = (max(p["start"], a - 30), a) if side == "vor" else (b, min(p["end"], b + 30))
                if e - s < 3:
                    continue
                en_req.append((int(s * SR), int((e - s) * SR), ("ld", key, side)))
                de_req.append((int((s + p["d"]) * SR), int((e - s) * SR), ("ld", key, side)))
    ext = max(0.0, float(job.speech_ext_s))
    res["speech_win"] = {}
    if want_speech or want_subs:
        for wid, which, t0, t1, d in _speech_windows(plan, res["E_dur"], ext):
            t0 = max(t0, -d, 0.0)
            if t1 <= t0 + 0.3:
                continue
            res["speech_win"][wid] = dict(which=which, t0=t0, t1=t1, d=d, parts={})
            _add_long(en_req if which == "en" else de_req, int(round((t0 + d) * SR)), int((t1 - t0) * SR),
                      ("sp", wid), SR)
    if want_subs:
        for key, a, b, kb, ka in _inserts_from_plan(plan, res["E_dur"]):
            t0, t1 = max(0.0, a - ext - 1.5), min(res["E_dur"], b + ext + 1.5)
            res["speech_win"][("sa", key)] = dict(which="en", t0=t0, t1=t1, parts={})
            _add_long(en_req, int(round(t0 * SR)), int((t1 - t0) * SR), ("sp", ("sa", key)), SR)
    store = {"en": {}, "de": {}}

    def handler_for(which):
        def h(key, data):
            if key[0] == "sp":
                res["speech_win"][key[1]]["parts"][key[2]] = SP.resample_to_16k(data.mean(1), SR)
                return
            if key[0] == "xc":
                store[which][key] = data.mean(1).copy()
            elif key[0] == "cut":
                store[which][key] = data.copy()
            else:
                store[which][key] = integrated_loudness(data, SR)
        return h

    _snippet_pass(job.en_path, ea["rel"], en_pre(job), SR, layout, C, en_req, handler_for("en"),
                  T.part(0, 0.5, f"Referenz ({RN(job)}): Messpunkte"))
    _snippet_pass(job.de_path, da["rel"], de_flt, SR, layout, C, de_req, handler_for("de"),
                  T.part(0.5, 1, f"Anzupassende Spur ({AN(job)}): Messpunkte"))
    for wid, w in res["speech_win"].items():  # Teilstücke zusammensetzen
        w["audio"] = np.concatenate([w["parts"][k] for k in sorted(w["parts"])]) if w["parts"] \
            else np.zeros(0, np.float32)
        del w["parts"]

    # Versatz je Bereich
    pts = []
    for k, p in enumerate(plan):
        vals, wide = [], []
        tol_ = p.get("tol", 0.045)
        cut = int(round((M_WIDE - p.get("m", M)) * SR))
        for i, an in enumerate(p["anchors"]):
            e = store["en"].get(("xc", k, i))
            g = store["de"].get(("xc", k, i))
            if e is None or g is None or np.abs(e).max() < 1e-5:
                continue

            def look(g_, m_):
                lag, q = A.gcc_lag(e, g_, SR)
                if lag < 2 or lag > len(g_) - len(e) - 2:      # Treffer am Rand = ungültig
                    q = 0.0
                return p["d"] - m_ + lag / SR, q
            df, q = look(g[cut:len(g) - cut], M_WIDE - cut / SR)
            if not (q > 7 and abs(df - p["d"]) < tol_):
                df2, q2 = look(g, M_WIDE)
                if q2 > 7:
                    df, q = df2, q2
                    wide.append(i)
            an[1], an[2] = df, q
        # Ein einzelner schwacher Treffer darf den Bildabgleich nicht überstimmen: Bei sehr verschiedenen Aufnahmen
        # (andere Sprecher, altes Band) entstehen Zufallstreffer mit Güte 7–9 irgendwo im Suchbereich, und zwei davon
        # sähen wie ein Sprung aus. Allein zählt nur ein deutlicher Treffer nahe am Erwarteten oder ein überragender.
        A_ = p["anchors"]
        hit = [an[1] is not None and an[2] > 7 for an in A_]

        def sure(i):
            near = abs(A_[i][1] - p["d"]) < 0.045
            return A_[i][2] > (9 if near else 20) or any(
                0 <= n < len(A_) and hit[n] and abs(A_[n][1] - A_[i][1]) < 0.02 for n in (i - 1, i + 1))
        keep = [h and sure(i) for i, h in enumerate(hit)]
        for i, an in enumerate(A_):
            if hit[i] and not keep[i]:
                an[2] = min(an[2], 7.0)
            elif i in wide and keep[i]:
                p["tol"] = tol_ = M_WIDE       # gilt auch für die Suche nach Versatzsprüngen (_find_steps)
        for i, an in enumerate(p["anchors"]):
            if an[1] is None:
                continue
            good = an[2] > 7 and abs(an[1] - p["d"]) < tol_
            ff.dbg(f"[Fein] Bereich {k}: Messpunkt {an[0]:.1f} s → Versatz {an[1] * 1000:+.3f} ms, Güte {an[2]:.1f}"
                   + (" (breit gesucht)" if i in wide else "") + ("" if good else " (verworfen)"))
            if good:
                vals.append(an[1])
                pts.append((k, an[0], an[1]))
        if vals:
            p["d_fine"] = float(np.median(vals))
            p["d_spread_ms"] = float(np.median(np.abs(np.array(vals) - p["d_fine"])) * 1000)
            p["n_anchor"] = len(vals)
        else:
            p["d_fine"] = p["d"]
            p["d_spread_ms"] = None
            p["n_anchor"] = 0
    # Schnittstellen auf die Millisekunde
    for k, (L, spec) in cut_req.items():
        Ap, Bp = plan[k], plan[k + 1]
        dfA, dfB = Ap["d_fine"], Bp["d_fine"]
        sig = {}
        for role, (which, t, s0) in spec.items():
            data = store[which].get(("cut", k, role))
            if data is None:
                break
            # exakte Position mit Fein-Versatz (statt grobem Versatz)
            if L > 0:
                t2 = {"x": t - Ap["d"] + dfA, "a": t, "b": t - (Ap["d"] - Bp["d"]) + (dfA - dfB)}[role]
            else:
                t2 = {"x": t, "a": t - Ap["d"] + dfA, "b": t - Bp["d"] + dfB}[role]
            off = int(round((t2 - CW) * SR)) - s0
            n = int(2 * CW * SR)
            if off < 0 or off + n > len(data):
                break
            sig[role] = data[off:off + n]
        strength = 0.0
        if len(sig) == 3:
            pos, strength = A.refine_cut(sig["x"], sig["a"], sig["b"], SR,
                                         use_side=ea["channels"] >= 6 and da["channels"] >= 6)
            if strength > 0:
                shift = pos / SR - CW
                ff.dbg(f"[Fein] Schnitt {k}: um {shift * 1000:+.1f} ms korrigiert (Stärke {strength:.1f})")
                Ap["end"] = Ap["end"] + shift
                Ap["cut_refined_ms"] = shift * 1000
                Bp["start"] = Ap["end"] + (max(0.0, dfA - dfB) if L > 0 else 0.0)
        Ap["cut_strength"] = float(strength)
        _video_cut(res, k, Ap, Bp, L, dfA, dfB, strength)
    # Drift (Tempo minimal falsch?) – aus aufeinanderfolgenden Messpunkten, Versatzsprünge ausgenommen
    slope = 0.0
    num = den = 0.0
    for k in set(x[0] for x in pts):
        seq = sorted((x[1], x[2]) for x in pts if x[0] == k)
        for (t1, d1), (t2, d2) in zip(seq, seq[1:]):
            if t2 > t1 and abs(d2 - d1) < min(3e-3, STEP_THR + 80e-6 * (t2 - t1)):
                num += d2 - d1
                den += t2 - t1
    if den > 300:
        slope = num / den
    hidden = _hidden_tempo(pts)
    if hidden:
        ff.dbg(f"[Fein] Gleichmäßiger Anstieg zwischen Rücksprüngen: {hidden * 1e6:+.0f} ppm statt {slope * 1e6:+.0f} ppm")
        slope = hidden
    res["slope"] = slope
    ff.dbg(f"[Fein] Restdrift {slope * 1e6:+.2f} ppm")
    for k_, v_ in store["en"].items():
        if k_[0] == "ld":
            ff.dbg(f"[Lautheit] {k_[1]} {k_[2]}: Englisch {v_} LUFS, Deutsch {store['de'].get(k_)} LUFS")
    res["loud"] = {k: (store["en"].get(k), store["de"].get(k)) for k in store["en"] if k[0] == "ld"}
    return slope


def _hidden_tempo(pts, least=150e-6):
    """Tempofehler, den Rücksprünge verdecken: Der Versatz steigt überall gleich schnell an und springt alle paar Minuten zurück, im Mittel stimmt das Tempo.
    Ohne Korrektur braucht es dafür über hundert winzige Schnitte. pts: [(Bereich, Zeit, Versatz)] -> Abweichung oder None. Verlangt wird eine einzige
    Steigung, die viele Messpaare teilen und der keine andere nahekommt: Schnitte und Versatzsprünge streuen über alle Werte"""
    P = []
    for k in {x[0] for x in pts}:
        q = np.array(sorted((x[1], x[2]) for x in pts if x[0] == k))
        t = q[:, 0]
        for i in range(len(q)):                 # Partner nach Zeit statt nach Nummer: So hängt es nicht davon ab, wie dicht gemessen wurde
            P += [((q[j, 1] - q[i, 1]) / (t[j] - t[i]), t[j] - t[i]) for j in {int(np.searchsorted(t, t[i] + w)) for w in (20, 40)} if j < len(q) and t[j] - t[i] <= 150]
    if len(P) < 30:
        return None
    s, dt = np.array(P).T
    n = np.array([(np.abs(s - x) < 40e-6 + 2e-3 / dt).sum() for x in s])
    top = s[int(n.argmax())]
    on = np.abs(s - top) < 40e-6 + 2e-3 / dt
    other = n[np.abs(s - top) > 300e-6]
    slope = float(np.average(s[on], weights=dt[on]))
    if abs(slope) < least or on.mean() < 0.3 or len(other) and other.max() > 0.4 * on.sum():
        return None
    return slope


def _video_cut(res, k, Ap, Bp, L, dfA, dfB, strength):
    """Schnittstelle mit dem Bild prüfen und ggf. auf den Kameraschnitt legen."""
    vE, vG = res.get("vE"), res.get("vG")
    if vE is None:
        return
    Ta = Ap["end"]
    try:
        r_ = VID.locate_cut(vE, vG, Ta, dfA, dfB, L if L > 0 else 0.0)
    except Exception as e:
        ff.dbg(f"[Bild] Schnitt {k}: Bildprüfung nicht möglich ({e})")
        return
    if r_ is None:
        ff.dbg(f"[Bild] Schnitt {k}: im Bild nicht eindeutig")
        return
    Tv, clarity, snapped = r_
    dist = Tv - Ta
    ff.dbg(f"[Bild] Schnitt {k}: Ton {Ta:.3f} s, Bild {Tv:.3f} s ({dist * 1000:+.0f} ms), Deutlichkeit {clarity:.2f}"
           + (", auf Kameraschnitt" if snapped else ""))
    Ap["video_clarity"] = clarity
    # Ton ist auf die ms genau, wenn er deutlich ist und zum Bild passt (±2,5 Bilder)
    if abs(dist) <= 0.1 and strength > 0:
        Ap["video_ok"] = True
        return
    if clarity < 0.25 or (not snapped and clarity < 0.4):
        return
    Ap["end"] = Tv
    Ap["cut_video_ms"] = dist * 1000
    Ap["video_ok"] = True
    Bp["start"] = Tv + (max(0.0, dfA - dfB) if L > 0 else 0.0)


ENV_HZ = 10


def _envelope(x):
    """Pegel (dBFS) in 0,1-s-Schritten aus dem 8-kHz-Analyse-Ton."""
    n = int(A.AN_SR / ENV_HZ)
    m = len(x) // n
    if m == 0:
        return np.zeros(0, np.float32)
    e = (x[:m * n].astype(np.float32).reshape(m, n) ** 2).mean(1)
    return (10 * np.log10(e + 1e-12)).astype(np.float32)


def _video_verify(res, segs, warns, log):
    """Schlusskontrolle per Bild: zeigt jeder übernommene Abschnitt dasselbe Bild wie die Referenz?"""
    vE, vG = res.get("vE"), res.get("vG")
    if vE is None:
        return
    n_bad = 0
    for s_ in segs:
        if s_["src"] != "de" or s_.get("glitch"):
            continue
        m = VID.verify_segment(vE, vG, s_["a"], s_["b"], s_["d"])
        s_["vmatch"] = m
        if m is not None and m < 0.4:
            s_["video_bad"] = True
            n_bad += 1
            warns.append(f"Bildkontrolle: {ff.fmt_time(s_['a'])}–{ff.fmt_time(s_['b'])} zeigt im Bild nicht "
                         f"dasselbe wie die Referenz (Übereinstimmung {max(0.0, m) * 100:.0f} %) – bitte prüfen.")
        ff.dbg(f"[Bild] Kontrolle {s_['a']:.2f}–{s_['b']:.2f} s: Übereinstimmung {m}")
    if n_bad:
        log(f"Bildkontrolle: {n_bad} Abschnitt(e) auffällig – siehe Bericht.")
    else:
        log("Bildkontrolle: alle übernommenen Abschnitte passen auch im Bild.")


STEP_THR = 0.25e-3      # ab 0,25 ms gilt ein Versatzsprung als Fehler (Zeitverlust/Zusatzdaten)


def _find_steps(p):
    good = sorted((an[0], an[1]) for an in p.get("anchors", [])
                  if an[1] is not None and an[2] and an[2] > 7 and abs(an[1] - p["d"]) < p.get("tol", 0.045))
    steps = []
    if len(good) < 2:
        return steps
    level = good[0][1]
    for i in range(1, len(good)):
        t, df = good[i]
        if abs(df - level) > STEP_THR:
            # Bestätigung durch den nächsten Messpunkt; kleine Restdrift (bis 60 ppm) zwischen den Punkten zulassen
            nxt_ok = i + 1 == len(good) or abs(good[i + 1][1] - df) < min(
                3e-3, 0.15e-3 + 60e-6 * (good[i + 1][0] - t))
            # Treppe: der nächste Punkt springt weiter, kehrt aber nicht zum alten Wert zurück (zwei Aussetzer
            # kurz hintereinander, dazwischen kaum Messpunkte) – dann ist auch dieser Sprung echt
            if not nxt_ok and i + 1 < len(good):
                nx = good[i + 1][1]
                nxt_ok = abs(nx - level) > STEP_THR and (nx - level) * (df - level) > 0
            if nxt_ok:
                steps.append(dict(t1=good[i - 1][0], t2=t, dA=level, dB=df))
                level = df
        else:
            level = 0.7 * level + 0.3 * df
    return steps


def _run_levels(p, steps):
    """Versatz je Teilbereich (Median der Messpunkte zwischen den Sprüngen)."""
    good = [(an[0], an[1]) for an in p.get("anchors", [])
            if an[1] is not None and an[2] and an[2] > 7 and abs(an[1] - p["d"]) < p.get("tol", 0.045)]
    cuts = [st["pe"] for st in steps]
    lv = []
    for i in range(len(cuts) + 1):
        lo = cuts[i - 1] if i else -1e9
        hi = cuts[i] if i < len(cuts) else 1e9
        v = [df for t, df in good if lo < t + ANCHOR / 2 < hi]
        lv.append(float(np.median(v)) if v else (steps[i - 1]["dB"] if i else steps[0]["dA"]))
    return lv


SOFT_MAX = 0.2     # s: so kleine Ton-Sprünge ohne Bild-Schnitt werden ohne Referenz-Ton überbrückt


def _quiet_cut(res, lo, hi, d1, d2, pref):
    """Leiseste Stelle zwischen lo und hi für einen Sprung Deutsch(d1) -> Deutsch(d2)."""
    eG = res.get("envG")
    if eG is None or not len(eG) or hi - lo < 0.1:
        return pref
    ts = np.arange(lo, hi, 1 / ENV_HZ)
    i1 = np.clip(((ts + d1) * ENV_HZ).astype(int), 0, len(eG) - 1)
    i2 = np.clip(((ts + d2) * ENV_HZ).astype(int), 0, len(eG) - 1)
    cost = np.maximum(eG[i1], eG[i2]) + np.abs(ts - pref) * 2.0      # leise + nah an der gemessenen Stelle
    return float(ts[int(np.argmin(cost))])
