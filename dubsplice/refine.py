"""Zuordnen, zweiter Teil: Sprünge und Aussetzer finden, wandernden Ton verfolgen, Zweifelsfälle an Ton und Bild gegenprüfen."""
import json
import os
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from . import analysis as A, control as CT, ff, losses as LS, output as O, quality as QL, translate as TR, video as VID
from .align import _find_steps, _quiet_cut, _run_levels, _snippet_pass, ANCHOR, ENV_HZ, SOFT_MAX
from .jobs import _use_copy, AN, de_pre, en_pre, RN, tv_mode


def _feature_glitches(FE, FG, t0, t1, d):
    """Aussetzer (Ton bricht ein) und Knackser in der anzupassenden Spur, die es in der Referenz
    an derselben Stelle nicht gibt. Zeiten in Ausgabe-Zeit."""
    x0, x1 = int((t0 + 0.6) * A.FPS), int((t1 - 0.6) * A.FPS)
    dfr = int(round(d * A.FPS))
    if x1 - x0 < 50:
        return []
    xs = np.arange(max(0, x0), min(x1, FE.shape[0]))
    gs = xs + dfr
    ok = (gs >= 0) & (gs < FG.shape[0])
    xs, gs = xs[ok], gs[ok]
    if len(xs) < 50:
        return []
    E = FE[xs].astype(np.float32)
    G = FG[gs].astype(np.float32)
    tE = np.log10((10.0 ** E).sum(1) + 1e-9)
    tG = np.log10((10.0 ** G).sum(1) + 1e-9)
    mv = lambda v, w: A._movavg(v[None, :], w)[0]

    def floor(v):
        """Ruhepegel: leiseste normale Stellen in 2–6 s Abstand (ohne die eigene Umgebung)."""
        nb = len(v) // 100
        if nb < 3:
            return np.full(len(v), v.min())
        blk = np.sort(v[:nb * 100].reshape(nb, 100), axis=1)[:, 3]
        f = np.full(nb, np.inf)
        for dd in range(2, 7):
            f[dd:] = np.minimum(f[dd:], blk[:-dd])
            f[:-dd] = np.minimum(f[:-dd], blk[dd:])
        f[~np.isfinite(f)] = blk.min()
        f = np.repeat(f, 100)
        return np.concatenate([f, np.full(len(v) - len(f), f[-1])])
    fG, fE = floor(tG), floor(tE)
    mG = mv(tG, 101)
    active = mG > np.percentile(tG, 25)
    # Aussetzer: deutlich (≥ 15 dB) leiser als die leisesten normalen Stellen der Umgebung,
    # während die Referenz an derselben Stelle normal weiterläuft
    drop = (tG < fG - 1.5) & (tE > fE - 0.3)
    rG = G - A._movavg(G.T, 21).T
    rE = E - A._movavg(E.T, 21).T
    # Knackser: sehr kurzer, breitbandiger Sprung (v. a. in den Höhen), den die Referenz nicht hat
    click = ((rG[:, -8:] > 1.5).mean(1) >= 0.75) & ((rG > 0.8).mean(1) >= 0.5) & \
        ((rE[:, -8:] > 0.5).mean(1) < 0.25) & active
    out = []
    for kind, mask, maxlen in (("dropout", drop, 300), ("click", click, 3)):
        idx = np.flatnonzero(mask)
        if not len(idx):
            continue
        groups = np.split(idx, np.flatnonzero(np.diff(idx) > 2) + 1)
        for g in groups:
            if len(g) > maxlen:
                continue
            a = xs[g[0]] / A.FPS + A.FRAME_T0 - 0.012
            b = xs[g[-1]] / A.FPS + A.FRAME_T0 + 0.012
            out.append(dict(type=kind, at=float(a), end=float(b), ms=(b - a) * 1000))
    return out


def _detect_errors(job, ea, da, res, SR, layout, C, log, T, warns):
    """Versatzsprünge innerhalb eines Bereichs finden (immer). Bei TV-Aufnahmen zusätzlich Aussetzer und
    Knackser. Ohne TV-Aufnahme gelten Sprünge als kleine Schnittunterschiede: Fehlendes wird mit
    Referenz-Ton gefüllt (nie mit Stille), Überzähliges entfernt."""
    tv = tv_mode(job)
    res["edit_mode"] = not tv
    T.begin("errs", "Versatzsprünge werden gesucht")
    plan = res["plan"]
    errors = []
    steps_by = {}
    for k, p in enumerate(plan):
        st = _find_steps(p)
        if st:
            steps_by[k] = st
            for x in st:
                ff.dbg(f"[Fehler] Bereich {k}: Versatzsprung zwischen {x['t1']:.1f} und {x['t2']:.1f} s: "
                       f"{x['dA'] * 1000:+.3f} → {x['dB'] * 1000:+.3f} ms")
    # Sprünge genau verorten (eigener Lesedurchgang)
    if steps_by:
        en_req, de_req = [], []
        for k, sts in steps_by.items():
            for n, x in enumerate(sts):
                ws = max(x["t1"], x["t2"] - 28)
                we = x["t2"] + ANCHOR
                x["ws"], x["we"] = ws, we
                lo = min(x["dA"], x["dB"]) - 0.06
                hi = max(x["dA"], x["dB"]) + 0.06
                x["gs0"] = int(round((ws + lo) * SR))
                en_req.append((int(round(ws * SR)), int((we - ws) * SR), ("st", k, n)))
                de_req.append((x["gs0"], int((we - ws + hi - lo) * SR), ("st", k, n)))
        store = {"en": {}, "de": {}}
        _snippet_pass(job.en_path, ea["rel"], en_pre(job), SR, layout, C, en_req,
                      lambda key, d_: store["en"].__setitem__(key, d_), T.part(0.1, 0.4, "Referenz lesen"))
        _snippet_pass(job.de_path, da["rel"], de_pre(job, res["ratio"], da), SR, layout, C, de_req,
                      lambda key, d_: store["de"].__setitem__(key, d_), T.part(0.4, 0.7, "Anzupassende Spur lesen"))
        def locate(kn):        # Sprung genau verorten (läuft parallel auf allen Kernen)
            k, n, x = kn
            xe = store["en"].get(("st", k, n))
            g = store["de"].get(("st", k, n))
            pe, sure = (x["t1"] + x["t2"]) / 2, False
            if xe is not None and g is not None:
                L = len(xe)
                oa = int(round((x["ws"] + x["dA"]) * SR)) - x["gs0"]
                ob = int(round((x["ws"] + x["dB"]) * SR)) - x["gs0"]
                if min(oa, ob) >= 0 and max(oa, ob) + L <= len(g):
                    pos, strength = A.refine_cut(xe, g[oa:oa + L], g[ob:ob + L], SR,
                                                 use_side=ea["channels"] >= 6 and da["channels"] >= 6)
                    if strength > 0:
                        pe, sure = x["ws"] + pos / SR, True
            return pe, sure
        from concurrent.futures import ThreadPoolExecutor
        todo = [(k, n, x) for k, sts in steps_by.items() for n, x in enumerate(sts)]
        with ThreadPoolExecutor(A._workers()) as ex:
            located = dict(zip([(k, n) for k, n, _ in todo], ex.map(locate, todo)))
        for k, sts in steps_by.items():
            for n, x in enumerate(sts):
                pe, sure = located[(k, n)]
                x["pe"] = pe
                X = (x["dA"] - x["dB"]) * 1000
                kind = "loss" if X > 0 else "gain"
                e = dict(type=kind, at=pe, end=pe + max(0.0, X / 1000), ms=abs(X), sure=sure, edit=not tv,
                         action=("entfernt" if kind == "gain" else
                                 "Referenz eingesetzt" if not tv else
                                 {"keep": "übernommen (zeitlich exakt)", "bridge": "Referenz eingesetzt",
                                  "smooth": "geglättet"}[job.err_mode]))
                errors.append(e)
                ff.dbg(f"[Fehler] {'Zeitverlust' if kind == 'loss' else 'Zusatzdaten'} {abs(X):.2f} ms bei "
                       f"{ff.fmt_time(pe)}" + ("" if sure else " (Position unsicher)"))
        # Bereiche an den Sprüngen aufteilen
        new = []
        for k, p in enumerate(plan):
            sts = steps_by.get(k)
            if not sts:
                new.append(p)
                continue
            sts = sorted(sts, key=lambda x: x["pe"])
            lv = _run_levels(p, sts)
            for i in range(len(sts) + 1):
                q = dict(p)
                q["d_fine"] = lv[i]
                q["start"] = p["start"] if i == 0 else sts[i - 1]["pe"]
                q["end"] = p["end"] if i == len(sts) else sts[i]["pe"]
                if i > 0:
                    q["kind_in"] = "loss" if lv[i - 1] > lv[i] else "gain"
                    q["err"] = next(e for e in errors if abs(e["at"] - sts[i - 1]["pe"]) < 1e-9)
                    q["pure_in"] = True
                if i < len(sts):
                    q["bid_out"] = None
                new.append(q)
        res["plan"] = plan = new
    # Aussetzer / Knackser ohne Zeitverlust (nur bei TV-Aufnahmen)
    T.update(0.75, "Aussetzer und Knackser werden gesucht" if tv else "Versatzsprünge werden eingeordnet")
    FE, FG = res.get("FE16"), res.get("FG16")
    if tv and FE is not None and FG is not None:
        for p in plan:
            gl = _feature_glitches(FE, FG, p["start"], p["end"], p["d_fine"])
            for g in gl:
                g["action"] = "übernommen"
                ff.dbg(f"[Fehler] {'Aussetzer' if g['type'] == 'dropout' else 'Knackser'} {g['ms']:.0f} ms "
                       f"bei {ff.fmt_time(g['at'])}")
            errors += gl
    errors.sort(key=lambda e: e["at"])
    res["errors"] = errors
    if not tv:
        if errors:
            log(f"Kleine Versatzsprünge (keine TV-Aufnahme): {len(errors)} gefunden. Bis "
                f"{SOFT_MAX * 1000:.0f} ms wird die deutsche Spur ohne Referenz-Ton überbrückt bzw. gekürzt; "
                "größere Lücken werden mit Referenz-Ton gefüllt.")
            for e in errors[:30]:
                log(f"  {'fehlt' if e['type'] == 'loss' else 'zu viel'} bei {ff.fmt_time(e['at'])}: {e['ms']:.1f} ms")
            if len(errors) > 30:
                log(f"  … und {len(errors) - 30} weitere (siehe Bericht)")
        else:
            log("Keine Versatzsprünge gefunden.")
        T.update(1.0)
        return
    names = {"loss": "Zeitverlust", "gain": "Zusatzdaten", "dropout": "Aussetzer", "click": "Knackser"}
    if errors:
        log(f"Empfangsfehler in der anzupassenden Spur: {len(errors)} gefunden "
            f"(Behandlung: {dict(keep='übernehmen', bridge='Referenz einsetzen', smooth='glätten')[job.err_mode]}).")
        for e in errors[:30]:
            log(f"  {names[e['type']]} bei {ff.fmt_time(e['at'])}: {e['ms']:.1f} ms")
        if len(errors) > 30:
            log(f"  … und {len(errors) - 30} weitere (siehe Bericht)")
    else:
        log("Keine Empfangsfehler gefunden.")
    T.update(1.0)


SOUND_SHARE = 0.5      # ab diesem Anteil sicher verfolgter Zeit bestimmt der Ton den Versatz, sonst das Bild
SOUND_LESS, SOUND_TRUE = 0.2, 8     # darunter genügt dieser Anteil, wenn eine Gegenprobe an falschen Stellen so viel seltener trifft
SOUND_WIDE = 1.3       # s: Suchbereich für Stücke, bei denen in der Nähe gar nichts passt
SOUND_NEAR = 180.0     # s: so weit im Umkreis zählt, wie der Ton neben dem Bild liegt
SOUND_STEP = 0.024     # s: so fein wird eine Drift in kleine, unhörbare Schritte aufgeteilt
SOUND_FAR = 40.0       # s: so weit gilt eine Linie über ihre letzte sichere Messung hinaus


def _read_sound(job, ea, da, res, tell):
    """Beide Tonspuren (mono, klein) für die Verfolgung des Versatzes."""
    from . import track as TK
    share = [0.0, 0.0]

    def read(i, path, rel, pre):
        def part(f, *_):
            share[i] = f
            tell(sum(share) / 2)
        return ff.read_all_mono(path, rel, TK.SR, pre, progress=part)
    files = (0, job.en_path, ea["rel"], en_pre(job)), (1, job.de_path, da["rel"], de_pre(job, res["ratio"], da))
    if job.gentle:
        return tuple(read(*f) for f in files)
    with ThreadPoolExecutor(2) as ex:
        return tuple(ex.map(lambda f: read(*f), files))


SHOT_SIDE = 25.0       # s: so weit wird links und rechts eines Schnitts Einstellung für Einstellung geprüft
SHOT_SAME = 0.3        # s: so nah am bekannten Versatz gilt ein Bildtreffer als „dieselbe Stelle“


def _fill_from_shots(res, sound, log):
    """Rund um jeden Schnitt Einstellung für Einstellung nachsehen (video.align_shots).

    In umgeschnittenen Fassungen liegen zwischen zwei erkannten Szenen oft kurze Einstellungen mit eigenem Versatz.
    Ohne diesen Schritt würden sie mit Referenz-Ton gefüllt oder einer Nachbarszene zugeschlagen, obwohl der passende
    Ton in der anzupassenden Fassung vorhanden ist."""
    from . import track as TK
    vE, vG = res.get("vE"), res.get("vG")
    if vE is None or vG is None:
        return
    plan = [dict(p) for p in res["plan"]]
    new, n_found, sec = [plan[0]], 0, 0.0

    def heard(a, b, d):
        """Bestätigt der Ton diesen Versatz im Bereich a..b? Dann hat er Vorrang vor dem Bild."""
        m = TK.measure(*sound, [(a, b, d)])[0]
        if m is None:
            return False
        mid = (m[1].shape[1] - 1) // 2
        return int((m[1][:, mid - 20:mid + 21].max(1) >= TK.STRONG).sum()) >= 3
    for B_ in plan[1:]:
        A_ = new[-1]
        dA, dB = A_["d_fine"], B_["d_fine"]
        if B_.get("kind_in") in ("soft", "loss", "gain") or (B_["start"] - A_["end"] < 0.1 and abs(dB - dA) <= SHOT_SAME):
            new.append(B_)
            continue
        a, b = max(A_["start"], A_["end"] - SHOT_SIDE), min(B_["end"], B_["start"] + SHOT_SIDE)
        found = VID.align_shots(vE, vG, a, b, min(dA, dB) - 1.5, max(dA, dB) + 1.5)
        near = lambda x, d: x[2] is not None and abs(x[2] - d) <= SHOT_SAME
        ia = max((i for i, x in enumerate(found) if near(x, dA)), default=None)
        ib = min((i for i, x in enumerate(found) if near(x, dB) and (ia is None or i > ia)), default=None)
        if ia is None and ib is None:
            new.append(B_)
            continue
        # fester Abstand Ton − Bild an dieser Stelle: aus den Nachbarn, deren Versatz schon stimmt
        av = [d - found[i][2] for i, d in ((ia, dA), (ib, dB)) if i is not None]
        av = float(np.mean(av))
        left = found[ia][1] if ia is not None else A_["end"]
        right = found[ib][0] if ib is not None else B_["start"]
        if left < A_["end"] - 0.3 and heard(left, A_["end"], dA):
            left = A_["end"]
        if right > B_["start"] + 0.3 and heard(B_["start"], right, dB):
            right = B_["start"]
        left, right = max(left, A_["start"] + 0.1), min(right, B_["end"] - 0.1)
        # In Dialogen mit Schnitt und Gegenschnitt sehen sich Einstellungen zum Verwechseln ähnlich. Deshalb zählt nur
        # Material, das noch nirgends verwendet wird, und die Nachbarn dürfen einander nicht überlappen.
        if right < left or (dB < dA and dA - dB < 60 and left + dA > right + dB + 0.1):
            left, right = A_["end"], B_["start"]
        used = [(q["start"] + q["d_fine"], q["end"] + q["d_fine"]) for q in new[:-1] + plan if q is not A_ and q is not B_
                and q.get("pid") != A_.get("pid")]
        used += [(A_["start"] + dA, left + dA), (right + dB, B_["end"] + dB)]
        free = lambda x, y, d: sum(max(0.0, min(y + d, v) - max(x + d, u)) for u, v in used) <= 0.15
        mids = []
        for x, y, d, q in found:
            x, y = max(x, left), min(y, right)
            if d is None or y - x < 0.4 or q < 0.8 or not free(x, y, d + av):
                continue
            mids.append([x, y, d + av])
        # Nie Ton wegnehmen, der schon zugeordnet war, ohne besseren dafür zu haben: Zeigt die Referenz dort nur ein
        # anderes Bild, kann der Ton trotzdem stimmen
        first = mids[0][0] if mids else B_["start"]
        last = mids[-1][1] if mids else A_["end"]
        left, right = max(left, min(A_["end"], first)), min(right, max(B_["start"], last))
        if right < left:
            left = right = A_["end"] if not mids else left
        # Reste unter 0,3 s nicht mit Referenz-Ton füllen, sondern dem Nachbarn geben
        pos = left
        for m in mids:
            if m[0] - pos < 0.3:
                m[0] = pos
            pos = m[1]
        if right - pos < 0.3:
            if mids:
                mids[-1][1] = right
            else:
                left = right
        A_["end"] = left
        for x, y, d in mids:
            new.append(dict(B_, start=x, end=y, d=d, d_fine=d, anchors=[], n_anchor=0, by_picture=True, kind_in="replace",
                            pure_in=False, err=None, pid=1000 + len(new), bid_out=1000 + len(new), reorder=False))
            n_found += 1
            sec += y - x
            ff.dbg(f"[Einstellungen] {ff.fmt_time(x)}–{ff.fmt_time(y)}: gefunden bei Versatz {d:+.2f} s "
                   f"(Nachbarn {dA:+.2f} / {dB:+.2f})")
        B_["start"] = right
        if mids or right - left > 0.3:
            B_["kind_in"], B_["pure_in"] = "replace", False
        new.append(B_)
    res["plan"] = [p for p in new if p["end"] - p["start"] > 0.05]
    if n_found:
        log(f"Umgeschnittene Stellen: {n_found} kurze Einstellung(en), zusammen {sec:.1f} s, in der anzupassenden Fassung "
            "nachgefunden.")


FRAME_LOW = 0.88        # Ähneln sich sicher zugeordnete Bilder im Mittel weniger, ist der Bildausschnitt ein anderer
FRAME_GAIN = 0.04       # so viel muss das Gelernte an Bildern bringen, die es nicht kennt
GAP_MIN, GAP_REACH = 8.0, 120.0     # s: ab dieser Länge wird eine Lücke ganz durchsucht, so weit darf die Stelle verschoben sein
GAP_GOOD = 0.80


def _learn_framing(job, res, log, step=0.4):
    """Andere Bildausschnitte ausgleichen: Aus den schon zugeordneten Bildern lernen, wie ein Bild der einen Fassung in der anderen aussieht.

    Jeder Block des Referenzbilds wird als Mischung aller Blöcke des anderen geschätzt. Das gleicht Zuschnitt, Streckung und feste
    Einblendungen aus. Übernommen wird es nur, wenn es an nicht gelernten Bildern hilft. Rückgabe: True, wenn übernommen."""
    vE, vG, fps = res.get("vE"), res.get("vG"), getattr(job, "_vfp", None)
    if vE is None or vG is None or not fps:
        return False

    def norm(f):
        x = f.reshape(len(f), -1).astype(np.float32)
        return (x - x.mean(1, keepdims=True)) / (x.std(1, keepdims=True) + 4)
    half = []
    long = [p for p in res["plan"] if p["end"] - p["start"] > 1.5]
    for k in (0, 1):
        ts = [np.arange(p["start"] + 0.3, p["end"] - 0.3, step) for p in long[k::2]]
        if not ts:
            return False
        t, d = np.concatenate(ts), np.repeat([p["d_fine"] for p in long[k::2]], [len(x) for x in ts])
        i, j = vE.idx(t), vG.idx(t + d)
        ok = (i >= 0) & (j >= 0)
        half.append((i[ok], j[ok]))
    if min(len(x[0]) for x in half) < 400:
        return False
    look = lambda v, k: float(np.median((vE.vec[half[k][0]] * v).sum(1)))
    before = look(vG.vec[half[1][1]], 1)
    if before >= FRAME_LOW:
        return False

    def learn(ks):
        a = norm(fps[0]["frames"][np.concatenate([half[k][0] for k in ks])])
        b = norm(fps[1]["frames"][np.concatenate([half[k][1] for k in ks])])
        r = (a * b).mean(1)
        ok = r > np.quantile(r, 0.3)                        # falsch zugeordnete Bilder nicht mitlernen
        a, b = a[ok], b[ok]
        return np.linalg.solve(b.T @ b + 50 * np.eye(b.shape[1]), b.T @ a).astype(np.float32)
    shape = fps[1]["frames"].shape[1:]
    see = lambda M, f: VID.block_vectors((norm(f) @ M).reshape(-1, *shape))
    after = look(see(learn([0]), fps[1]["frames"][half[1][1]]), 1)
    ff.dbg(f"[Bildausschnitt] Ähnlichkeit zugeordneter Bilder {before:.2f}, gelernt {after:.2f}")
    if after < before + FRAME_GAIN:
        return False
    vG.vec = see(learn([0, 1]), fps[1]["frames"])
    log(f"Anderer Bildausschnitt ausgeglichen: Zusammengehörige Bilder ähneln sich jetzt zu {after * 100:.0f} statt {before * 100:.0f} %.")
    return True


def _fill_by_picture(res, log):
    """Lücken der ganzen Länge nach Bild für Bild durchsuchen, auch wenn die Szene dort um bis zu zwei Minuten verschoben liegt."""
    vE, vG, plan = res["vE"], res["vG"], res["plan"]
    used = [(p["start"] + p["d_fine"], p["end"] + p["d_fine"]) for p in plan]
    got = []
    for L, R in zip(plan, plan[1:]):
        a, b, dl, dr = L["end"], R["start"], L["d_fine"], R["d_fine"]
        u, v = a + dl, b + dr
        if b - a < GAP_MIN or not 3.0 <= v - u <= 2 * (b - a):
            continue
        lo, hi, x = max(u - b, min(dl, dr) - GAP_REACH), min(v - a, max(dl, dr) + GAP_REACH), a
        while x < b - 1:
            y = b if b - x < 130 else x + 100
            if ff.CANCEL.is_set():
                raise ff.Cancelled()
            for s, e, d, q in VID.align_shots(vE, vG, x, y, lo, hi):
                if d is not None and e - s >= 1.0 and q >= GAP_GOOD and u - 0.2 <= s + d and e + d <= v + 0.2:
                    got.append((q * (e - s), s, e, d, L))
            x = y
    new = []
    for _, s, e, d, L in sorted(got, key=lambda x: -x[0]):          # jede Stelle nur einmal verwenden, die sicherste zuerst
        if sum(max(0.0, min(e + d, y) - max(s + d, x)) for x, y in used) > 0.15:
            continue
        used.append((s + d, e + d))
        new.append(dict(L, start=s, end=e, d=d, d_fine=d, anchors=[], n_anchor=0, by_picture=True, by_sound=None, kind_in="replace", pure_in=False, err=None,
                        pid=2000 + len(new), bid_out=2000 + len(new), reorder=False, chunks=[]))
    if new:
        res["plan"] = sorted(plan + new, key=lambda p: p["start"])
        log(f"Lücken am Bild durchsucht: {len(new)} weitere Stelle(n), zusammen {sum(p['end'] - p['start'] for p in new) / 60:.1f} min, in der "
            "anzupassenden Fassung gefunden.")


SENTENCE_MAX = 2.5     # s: so weit darf ein Schnitt verschoben werden, damit ein Satz ganz bleibt


def _keep_sentences(res, sound, log):
    """Schnitte zwischen zwei Stücken der anzupassenden Spur nicht mitten in einen Satz legen: Läuft links ein Satz über
    den Schnitt, darf er ausreden; hat rechts einer schon begonnen, kommt er von Anfang an – sofern der andere dort
    schweigt."""
    from . import track as TK
    try:
        from faster_whisper.vad import VadOptions, get_speech_timestamps
    except Exception:      # noqa: BLE001 – ohne Spracherkennung bleiben die Schnitte, wo das Bild sie zeigt
        return
    G, plan, moved = sound[1], res["plan"], 0
    opt = VadOptions(min_silence_duration_ms=250, speech_pad_ms=60)

    def talk(c, d):
        """Sprachabschnitte um den Schnitt (Sekunden relativ zu c)."""
        w = SENTENCE_MAX + 4.0
        i0 = int((c + d - w) * TK.SR)
        x = G[max(0, i0):int((c + d + w) * TK.SR)].astype(np.float32)
        if len(x) < TK.SR:
            return []
        x = np.interp(np.arange(2 * len(x)) / 2, np.arange(len(x)), x).astype(np.float32)      # 8 -> 16 kHz
        x /= max(0.05, float(np.abs(x).max()))
        o = (max(0, i0) - (c + d) * TK.SR) / TK.SR
        return [(v["start"] / 16000 + o, v["end"] / 16000 + o) for v in get_speech_timestamps(x, opt)]
    for A_, B_ in zip(plan, plan[1:]):
        if abs(B_["start"] - A_["end"]) > 0.02 or abs(A_["d_fine"] - B_["d_fine"]) <= SOFT_MAX:
            continue
        c = A_["end"]
        L, R = talk(c, A_["d_fine"]), talk(c, B_["d_fine"])
        busy = lambda V, u, v: sum(max(0.0, min(v, y) - max(u, x)) for x, y in V)
        t = 0.0
        over = next((v for v in L if v[0] < -0.15 and v[1] > 0.1), None)
        early = next((v for v in R if v[0] < -0.1 and v[1] > 0.15), None)
        if over and over[1] <= SENTENCE_MAX and busy(R, -0.1, over[1]) < 0.25:
            t = over[1] + 0.05
        elif early and -early[0] <= SENTENCE_MAX and busy(L, early[0], 0.1) < 0.25:
            t = early[0] - 0.05
        t = min(max(t, A_["start"] + 0.3 - c), B_["end"] - 0.3 - c)
        if abs(t) > 0.1:
            ff.dbg(f"[Satz] Schnitt bei {ff.fmt_time(c)} um {t:+.2f} s verschoben, damit ein Satz ganz bleibt")
            A_["end"] = B_["start"] = c + t
            B_["pure_in"], B_["kind_in"] = False, "replace"
            moved += 1
    if moved:
        log(f"{moved} Schnitt(e) verschoben, damit Sätze ganz bleiben.")


def _confirm_by_sound(res, sound, log):
    """Letzte Kontrolle am Ton: Stimmt der Versatz jedes Stücks? Die Messpunkte davor suchen nur nahe am groben Wert;
    liegt der weit daneben, bleibt ein Stück sonst um Zehntelsekunden falsch. Nur bei Filmen, deren Ton überwiegend
    sicher vergleichbar ist oder bei denen eine Gegenprobe zeigt, dass es keine Zufallstreffer sind."""
    from . import track as TK
    plan = res["plan"]
    meas = TK.measure(*sound, [(p["start"], p["end"], p["d_fine"]) for p in plan])
    lines = [[x for x in TK.follow(m, 0.0, p["d_fine"]) if x["sure"]] if m is not None else [] for m, p in zip(meas, plan)]
    total = sum(p["end"] - p["start"] for p in plan) or 1.0
    share = sum(x["b"] - x["a"] for ls in lines for x in ls) / total
    ff.dbg(f"[Tonkontrolle] sicher verfolgt {share * 100:.0f} % der Zeit")
    if share < SOUND_LESS:
        return
    if share < SOUND_SHARE:
        wrong = 0.0             # dieselbe Messung, wo der Ton nicht passen kann: So viel trifft sie zufällig
        for off in (7.0, -11.0):
            meas = TK.measure(*sound, [(p["start"], p["end"], p["d_fine"] + off) for p in plan])
            wrong += sum(x["b"] - x["a"] for m, p in zip(meas, plan) if m is not None for x in TK.follow(m, 0.0, p["d_fine"] + off) if x["sure"]) / total / 2
        ff.dbg(f"[Tonkontrolle] Gegenprobe an falschen Stellen: {wrong * 100:.1f} %")
        if share < SOUND_TRUE * wrong:
            return
    # Stücke ganz ohne Treffer: weiter weg suchen. Auf alten Bändern kann der Ton fast eine Sekunde gegen das Bild
    # verschoben sein; dann stimmt der Bildabgleich, und der Ton ist trotzdem falsch. Meist gilt der Versatz des Nachbarn.
    far = [k for k, ls in enumerate(lines) if not ls and plan[k]["end"] - plan[k]["start"] > 6]
    wide = TK.measure(*sound, [(plan[k]["start"], plan[k]["end"], plan[k]["d_fine"]) for k in far], reach=SOUND_WIDE)
    for k, m in zip(far, wide):
        if m is None:
            continue
        d = plan[k]["d_fine"]
        found = [x for x in TK.follow(m, 0.0, d) if x["sure"] and x["n"] >= 4]
        if not found:
            mid = (m[1].shape[1] - 1) // 2
            for nb in (k - 1, k + 1):
                if 0 <= nb < len(plan) and 0.02 < abs(plan[nb]["d_fine"] - d) < SOUND_WIDE - 0.01:
                    i = mid + int(round((plan[nb]["d_fine"] - d) * 1000))
                    hit = m[0][m[1][:, i - 3:i + 4].max(1) >= TK.STRONG] + TK.WIN / 2
                    if len(hit) >= 3:
                        found = [dict(a=plan[k]["start"], b=plan[k]["end"], t0=0.0, d0=plan[nb]["d_fine"], slope=0.0,
                                      n=len(hit), sure=True, first=float(hit[0]), last=float(hit[-1]))]
                        break
        lines[k] = found
    new, fixed, moves, silent = [], [], [], []
    for p, ls in zip(plan, lines):
        parts = []
        for x in ls:
            d = p["d_fine"] if abs(x["d0"] - p["d_fine"]) < 0.005 else x["d0"]     # Messpunkte sind genauer als 1 ms
            if parts and abs(parts[-1][1] - d) < 0.005:
                parts[-1][2] = x["last"]
            else:
                parts.append([x["first"], d, x["last"], x["a"], x["n"]])
        if not parts:
            if p.get("by_picture"):
                silent.append(p)
            new.append(p)
            continue
        at = [p["start"]]
        for u, v in zip(parts, parts[1:]):
            lo, hi = u[2] + TK.WIN / 2, v[0] - TK.WIN / 2
            c = float(np.clip(v[3], min(lo, hi), max(lo, hi)))
            c = min(max(_quiet_cut(res, c - 0.7, c + 0.7, u[1], v[1], c), at[-1] + 0.1), p["end"] - 0.1)
            at.append(c)
        at.append(p["end"])
        for i, x in enumerate(parts):
            q = dict(p, start=at[i], end=at[i + 1], d_fine=x[1], n_anchor=max(p.get("n_anchor") or 0, x[4]))
            if i:
                q.update(kind_in="soft", pure_in=True, err=None)
            if i < len(parts) - 1:
                q["bid_out"] = None
            moves.append(((at[i] + at[i + 1]) / 2, x[1] - p["d_fine"]))
            if abs(x[1] - p["d_fine"]) >= 0.005:
                fixed.append(abs(x[1] - p["d_fine"]) * 1000)
                ff.dbg(f"[Tonkontrolle] {at[i]:.1f}–{at[i + 1]:.1f} s: {p['d_fine'] * 1000:+.0f} → {x[1] * 1000:+.0f} ms "
                       f"({x[4]} sichere Messungen)")
            new.append(q)
    # Stücke ohne eigene Messung, die nur nach dem Bild liegen: Liegt der Ton ringsum fest neben dem Bild, gilt das auch hier
    for p in silent:
        t = (p["start"] + p["end"]) / 2
        near = [d for u, d in moves if abs(u - t) < SOUND_NEAR and abs(d) < SOUND_WIDE / 2]
        if len(near) >= 3 and abs(np.median(near)) >= 0.02:
            p.update(d_fine=p["d_fine"] + float(np.median(near)), by_near=True)
            fixed.append(abs(np.median(near)) * 1000)
            ff.dbg(f"[Tonkontrolle] {p['start']:.1f}–{p['end']:.1f} s: ohne Messung, wie ringsum {np.median(near) * 1000:+.0f} ms")
    if fixed:
        res["plan"] = new
        log(f"Versatz am Ton kontrolliert ({share * 100:.0f} % sicher): {len(fixed)} Stück(e) um bis zu {max(fixed):.0f} ms "
            "berichtigt.")


NB_FAR = 0.03           # s: ab dieser Abweichung vom Nachbarn wird ein Stück gegengeprüft
NB_MIN = 4.5            # so gut muss der Versatz des Nachbarn am Ton belegt sein,
NB_BETTER = 1.5         # so viel besser als der eigene
NB_CLEAR = 1.15         # und so viel besser als jeder andere im Umkreis (sonst ist es Zufall)
NB_AGREE = 0.9          # Sind sich beide direkten Nachbarn einig, genügt gleichauf: Musik wiederholt sich oft im Takt


def _ask_neighbours(res, sound, log):
    """Stücke, die anders liegen als ihre Nachbarn, am Ton gegenprüfen: Gilt hier doch der Versatz des Nachbarn?

    Läuft immer, auch wenn der Ton nur an wenigen Stellen vergleichbar ist. Gefahrlos ist das, weil nicht frei gesucht wird, sondern
    nur zwischen zwei bekannten Werten entschieden: Ein Zufallstreffer genau beim Nachbarn ist sehr unwahrscheinlich."""
    snd, plan, fixed = LS._Sound(*sound), res["plan"], []
    with ThreadPoolExecutor(8) as ex:
        _ask(snd, plan, fixed, ex)
    if fixed:
        log(f"Ton gegen Bild geprüft: {len(fixed)} Stück(e) liegen wie ihre Nachbarn, um bis zu {max(fixed):.0f} ms berichtigt.")


def _ask(snd, plan, fixed, ex):
    def score(a, b, ds):
        """Güte je Versatz, über das ganze Stück zusammengezählt."""
        win = min(4.0, b - a)
        ts = np.arange(a, max(a + 0.1, b - win + 0.01), max(1.0, (b - a) / 40))
        lo, hi = min(ds) - 0.5, max(ds) + 0.5
        s = 0
        for c, l0 in ex.map(lambda t: snd.curve(t, win, lo, hi), ts):
            s = s + np.minimum(c, 30)
        s = s / len(ts)
        at = [int(round((d - l0) * LS.SR)) for d in ds]
        out = [float(s[max(0, i - 80):i + 81].max()) for i in at]
        for i in at:
            s[max(0, i - 160):i + 161] = 0
        return out, float(s.max())
    for k, p in enumerate(plan):
        a, b, d = p["start"], p["end"], p["d_fine"]
        if b - a < 2.5 or b - a > 120:
            continue
        near = []
        for step in (-1, 1):
            for j in (k + step, k + 2 * step):
                if 0 <= j < len(plan) and NB_FAR < abs(plan[j]["d_fine"] - d) < 1.0 and not plan[j].get("reorder") \
                        and all(abs(plan[j]["d_fine"] - x) > 0.01 for x in near):
                    near.append(plan[j]["d_fine"])
        if not near or p.get("reorder"):
            continue
        g, other = score(a, b, [d] + near)
        i = int(np.argmax(g[1:]))
        ff.dbg(f"[Nachbarn] {ff.fmt_time(a)}–{ff.fmt_time(b)}: eigener Versatz {d:+.3f} s Güte {g[0]:.1f}, "
               f"Nachbar {near[i]:+.3f} s Güte {g[1 + i]:.1f}, sonst höchstens {other:.1f}")
        both = 0 < k < len(plan) - 1 and all(abs(plan[j]["d_fine"] - near[i]) < 0.02 for j in (k - 1, k + 1))
        if g[1 + i] >= max(NB_MIN, NB_BETTER * g[0], (NB_AGREE if both else NB_CLEAR) * other):
            fixed.append(abs(near[i] - d) * 1000)
            p.update(d_fine=near[i], by_picture=None, by_sound=True)


VOTE_LONG, VOTE_WIN = 40.0, 8.0     # s: ab dieser Länge stimmen Messfenster dieser Länge über den Versatz ab
VOTE_NEAR, VOTE_SHARE = 0.06, 0.5   # so eng (s) und so viele davon müssen sich einig sein


def _vote_long(res, sound, log):
    """Lange Stücke ohne sichere Messung, vor allem der Abspann: Jede einzelne Messung ist zu schwach, aber zufällig landen nie die Hälfte
    der Fenster auf demselben Versatz. -> Anzahl berichtigter Stücke"""
    snd, fixed = LS._Sound(*sound), []
    for p in res["plan"]:
        a, b, d = p["start"], p["end"], p["d_fine"]
        if b - a < VOTE_LONG or p.get("reorder") or p.get("extra") or (p.get("n_anchor") or 0) >= 3 and not p.get("by_sentence"):          # dort zählt n_anchor Sätze
            continue
        ts = np.arange(a, b - VOTE_WIN + 0.01, max(VOTE_WIN, (b - a) / 40))
        got = []
        with ThreadPoolExecutor(8) as ex:
            curves = list(ex.map(lambda t, d=d: snd.curve(t, VOTE_WIN, d - SOUND_WIDE, d + SOUND_WIDE, 1.0), ts))
        for c, l0 in curves:
            if len(c) and np.max(c) > 0:
                got.append(l0 + int(np.argmax(np.convolve(c, np.ones(9), "same"))) / LS.SR)
        if len(got) < 5:
            continue
        got = np.array(got)
        near = [np.abs(got - x) <= VOTE_NEAR for x in got]
        best = max(near, key=np.sum)
        new = float(np.median(got[best]))
        if best.sum() >= max(5, VOTE_SHARE * len(ts)) and abs(new - d) > VOTE_NEAR:
            ff.dbg(f"[Abstimmung] {ff.fmt_time(a)}–{ff.fmt_time(b)}: {d:+.3f} → {new:+.3f} s, {best.sum()} von {len(ts)} Fenstern einig")
            fixed.append(abs(new - d) * 1000)
            p.update(d_fine=new, d=new, by_picture=None, by_sound=True, by_near=None, by_sentence=None, n_anchor=int(best.sum()))
    if fixed:
        log(f"Lange Stücke ohne sichere Messung: {len(fixed)} Stück(e) nach vielen schwachen Messungen um bis zu {max(fixed):.0f} ms berichtigt.")
    return len(fixed)


EDGE_HOP, EDGE_WIN, EDGE_NEAR = 0.5, 2.0, 15.0      # s: Raster, Messfenster und Umkreis, aus dem Versätze in Frage kommen
EDGE_JUMP, EDGE_OWN = 18.0, 0.5     # Hürde für einen Wechsel, Vorteil des bisherigen Versatzes
EDGE_FLOOR, EDGE_TOP = 5.0, 14.0    # so viel Güte ist Zufall, mehr als so viel zählt ein Fenster nicht
EDGE_LEAST = 0.02                   # s: kleinere Unterschiede hört niemand, dort bleibt alles, wie es ist
EDGE_PEAK = 15.0                    # ab hier gilt eine Messung über 4 s für sich allein


def _edges_by_sound(res, sound, log):
    """Wo genau wechselt der Versatz? Stücke liegen oft richtig, nur ihre Grenzen sitzen ein paar Sekunden falsch: Bild und Ton sind nicht an derselben
    Stelle geschnitten. Für jede halbe Sekunde stehen die Versätze der Umgebung und deutliche eigene Messungen zur Wahl, gesucht ist die Folge, die am
    besten zum Ton passt (Viterbi). Eine Gegenprobe an falschen Stellen schützt vor Zufall. -> Sekunden, die sich geändert haben"""
    plan = res["plan"]
    if len(plan) < 2 or any(p.get("reorder") for p in plan):
        return 0.0
    snd = LS._Sound(*sound)
    A, B, D = (np.array([p[k] for p in plan], float) for k in ("start", "end", "d_fine"))
    if np.any(A[1:] < B[:-1] - 1e-6):
        return 0.0
    T = np.arange(A[0] + EDGE_HOP / 2, B[-1], EDGE_HOP)
    cur = np.clip(np.searchsorted(A, T, side="right") - 1, 0, len(plan) - 1)
    inside = T < B[cur]

    def peak(x):
        t, d = x
        c, l0 = snd.curve(t - 2, 4.0, d - 1.5, d + 1.5, 1.0)
        c = np.convolve(c, np.ones(5), "same")
        k = int(c.argmax())
        return l0 + k / LS.SR, float(c[k] / (c.std() + 1e-9))
    at = np.flatnonzero(inside)[::3]
    with ThreadPoolExecutor(8) as ex:
        found = [(T[i], d) for i, (d, z) in zip(at, ex.map(peak, [(T[i], D[cur[i]]) for i in at])) if z > EDGE_PEAK]
        some = at[::3]
        wrong = sum(z > EDGE_PEAK for off in (7.0, -11.0) for _, z in ex.map(peak, [(T[i], D[cur[i]] + off) for i in some])) / 2 * len(at) / max(1, len(some))
    ff.dbg(f"[Schnittgrenzen] {len(found)} von {len(at)} Messungen deutlich, Gegenprobe {wrong:.0f}")
    if len(found) < 0.1 * len(at) or len(found) < SOUND_TRUE * wrong:
        return 0.0
    ft, fd = np.array(found).T

    def rate(i):
        """[(Versatz, Güte)] für das Fenster um T[i]"""
        t, own, ds = T[i], D[cur[i]], []
        for d in [own, *D[(A < t + EDGE_NEAR) & (B > t - EDGE_NEAR)], *fd[np.abs(ft - t) < 6]]:
            if abs(d - own) < 3 and all(abs(d - o) > 0.004 for o in ds):
                ds.append(float(d))
        c, l0 = snd.curve(t - EDGE_WIN / 2, EDGE_WIN, min(ds) - 0.3, max(ds) + 0.3, 1.0)
        c = c / (1.4826 * np.median(np.abs(c)) + 1e-9) if np.any(c) else c
        g = lambda k: float(c[max(0, k - 24):k + 25].max(initial=0.0))
        return [(d, min(max(g(int(round((d - l0) * LS.SR))) - EDGE_FLOOR, 0.0), EDGE_TOP) + (EDGE_OWN if d == own else 0.0)) for d in ds]
    with ThreadPoolExecutor(8) as ex:
        rows = list(ex.map(lambda i: rate(i) if inside[i] else None, range(len(T))))
    score, steps = {}, []
    for row in rows:
        if row is None:                         # hier läuft die Referenz, danach beginnt es von vorn
            score = {}
            steps.append(None)
            continue
        new, came, top = {}, {}, max(score, key=score.get) if score else None
        for d, g in row:
            same = next((o for o in score if abs(o - d) <= 0.004), None)
            best, frm = (score[same], same) if same is not None else (-1e9, None)
            if top is not None and score[top] - EDGE_JUMP > best:
                best, frm = score[top] - EDGE_JUMP, top
            new[d], came[d] = (best if score else 0.0) + g, frm
        steps.append((new, came))
        score = new
    way, d = [None] * len(T), None
    for i in range(len(T) - 1, -1, -1):
        if steps[i] is None:
            d = None
            continue
        new, came = steps[i]
        d = d if d in new else max(new, key=new.get)
        way[i], d = d, came[d]
    # Eine Änderung braucht einen eigenen Beleg: eine deutliche Messung genau dort, und zusammen klar mehr Güte als bisher
    good = [dict(r) if r else {} for r in rows]
    i = 0
    while i < len(T):
        if way[i] is None or abs(way[i] - D[cur[i]]) <= 0.004:
            i += 1
            continue
        j = i
        while j < len(T) and way[j] is not None and abs(way[j] - way[i]) <= 0.004 and abs(way[j] - D[cur[j]]) > 0.004:
            j += 1
        proof = np.any((ft >= T[i] - 1) & (ft <= T[j - 1] + 1) & (np.abs(fd - way[i]) <= 0.01))
        gain = sum(max((g for d, g in good[n].items() if abs(d - way[n]) <= 0.004), default=0.0) - good[n].get(float(D[cur[n]]), 0.0) for n in range(i, j))
        for n in range(i, j):
            if not proof or gain < EDGE_JUMP or abs(way[n] - D[cur[n]]) < EDGE_LEAST:
                way[n] = float(D[cur[n]])
        i = j
    out, moved, far = [], 0.0, 0.0
    for k, p in enumerate(plan):
        idx = np.flatnonzero(inside & (cur == k))
        parts = []
        for i in idx:
            if parts and abs(parts[-1][1] - way[i]) <= 0.004:
                parts[-1][2] = T[i] + EDGE_HOP / 2
            else:
                parts.append([T[i] - EDGE_HOP / 2, way[i], T[i] + EDGE_HOP / 2])
        if not parts:
            out.append(p)
            continue
        cuts = [p["start"], *(min(max(_quiet_cut(res, v[0] - 0.3, v[0] + 0.3, u[1], v[1], v[0]), u[0] + 0.1), v[2] - 0.1) for u, v in zip(parts, parts[1:])), p["end"]]
        for n, (_, d, _) in enumerate(parts):
            q = dict(p, start=float(cuts[n]), end=float(cuts[n + 1]))
            if abs(d - p["d_fine"]) > 0.004:
                moved, far = moved + q["end"] - q["start"], max(far, abs(d - p["d_fine"]))
                q.update(d_fine=d, by_picture=None, by_near=None, by_sound=True, n_anchor=max(1, int(((ft >= q["start"]) & (ft < q["end"])).sum())))
            if n:
                q.update(kind_in="soft", pure_in=True, err=None)
            if n < len(parts) - 1:
                q["bid_out"] = None
            out.append(q)
    if moved < 1:
        return 0.0
    # Nachbarn mit demselben Versatz zusammenlegen, sonst bliebe an jeder alten Grenze ein Schnitt
    res["plan"] = keep = out[:1]
    for p in out[1:]:
        q = keep[-1]
        if abs(p["start"] - q["end"]) < 1e-6 and abs(p["d_fine"] - q["d_fine"]) <= 0.004:
            q["end"], q["bid_out"], q["n_anchor"] = p["end"], p.get("bid_out"), max(q.get("n_anchor") or 0, p.get("n_anchor") or 0)
            q["chunks"] = [*(q.get("chunks") or []), *(p.get("chunks") or [])]
        else:
            keep.append(p)
    log(f"Schnittgrenzen am Ton nachgeführt: {moved:.0f} s lagen beim Nachbarn oder daneben, um bis zu {far * 1000:.0f} ms. {len(plan)} Stücke wurden zu {len(keep)}.")
    return moved


LONG_WIN, LONG_HOP = 240.0, 60.0    # s: über so lange Stücke wird der Ton gemeinsam ausgewertet,
LONG_FINE = 120.0, 30.0             # und wo es reicht, über kürzere: Der Versatz kann sich alle paar Minuten ändern
LONG_REACH = 0.45                   # s: Suchbereich um den Versatz, der an der Stelle bisher gilt
LONG_STEP = 0.4                     # s: ein größerer Sprung trennt zwei Stücke, die nichts miteinander zu tun haben
LONG_SURE = 5.0                     # so weit muss ein Versatz aus dem Zufall ragen
LONG_CLEAR = 1.4                    # und so viel höher sein als jeder andere
LONG_FAR = 0.02                     # s: kleinere Unterschiede bleiben, wie sie sind


def _pool_sound(res, sound, log):
    """Der Ton gibt je Stück zu wenig her, das Bild ruckelt: Folgt der Ton den kleinen Sprüngen des Bildes überhaupt?

    Alte Filme springen an Klebestellen mit Bild und Ton zugleich, schlecht umgewandelte Dateien nur im Bild. Über Minuten zusammengezählt
    ragt der wahre Versatz auch bei schwach vergleichbarem Ton heraus. Umgestellt wird ein Stück nur, wenn der Ton genau dort, wo der
    bisherige Versatz galt, deutlich für den anderen spricht."""
    from . import track as TK
    plan = res["plan"]
    runs, cur = [], []
    for k, p in enumerate(plan):
        q = plan[k - 1] if k else None
        if cur and (p.get("reorder") or q.get("reorder") or abs(p["start"] - q["end"]) > 1.0 or abs(p["d_fine"] - q["d_fine"]) > LONG_STEP):
            runs.append(cur)
            cur = []
        cur.append(k)
    runs.append(cur)
    fixed = []
    for run in runs:
        soft = [k for k in run if plan[k].get("by_picture")]
        if len(soft) < 3 or sum(plan[k]["end"] - plan[k]["start"] for k in soft) < LONG_WIN / 2:
            continue
        a, b = plan[run[0]]["start"], plan[run[-1]]["end"]
        # Über einen langen Bereich wandert der Versatz weiter, als der Suchbereich reicht: je Stück um seinen eigenen Versatz messen
        parts = [(k, m) for k, m in zip(run, TK.measure(*sound, [(plan[k]["start"], plan[k]["end"], plan[k]["d_fine"]) for k in run], reach=LONG_REACH)) if m is not None]
        if not parts:
            continue
        K = np.hanning(11)[1:-1]
        V = np.concatenate([np.stack([np.convolve(r, K / K.sum(), "same") for r in np.clip(m[1] - TK.FLOOR, 0, TK.TOP)]) for _, m in parts])
        mid = np.concatenate([m[0] for _, m in parts]) + TK.WIN / 2
        owner = np.concatenate([np.full(len(m[0]), k) for k, m in parts])
        own = np.array([plan[k]["d_fine"] for k in owner])
        n = V.shape[1]

        def rate(rows, base):
            """Güte je Versatz base − Reichweite … base + Reichweite, über alle Zeilen zusammengezählt"""
            s, w = np.zeros(n), np.zeros(n)
            for d in np.unique(own[rows]):
                g = V[rows & (own == d)]
                o = int(round((d - base) * 1000))
                i, j = max(0, o), min(n, n + o)
                if j > i:
                    s[i:j] += g[:, i - o:j - o].sum(0)
                    w[i:j] += len(g)
            ok = w >= 0.5 * max(1, rows.sum())
            if ok.sum() < 100:
                return np.zeros(n)
            s = np.where(ok, s / np.maximum(w, 1), 0)
            m = np.median(s[ok])
            return np.where(ok, (s - m) / (1.4826 * np.median(np.abs(s[ok] - m)) + 1e-9), 0)
        col = lambda d, base: int(np.clip(round((d - base + LONG_REACH) * 1000), 0, n - 1))
        found = {}
        for win, hop in ((LONG_WIN, LONG_HOP), LONG_FINE):          # das genauere Ergebnis ersetzt das gröbere
            for t in np.arange(a + win / 2, max(a + win / 2 + 1, b - win / 2 + hop), hop):
                rows = np.abs(mid - t) <= win / 2
                if rows.sum() < 0.3 * win / TK.HOP:
                    continue
                base = float(np.median(own[rows]))
                z = rate(rows, base)
                i = int(z.argmax())
                rest = max(z[:max(0, i - 25)].max(initial=0), z[i + 26:].max(initial=0))
                if z[i] >= LONG_SURE and z[i] >= LONG_CLEAR * rest:
                    if win < LONG_WIN:
                        found = {u: v for u, v in found.items() if v[1] < LONG_WIN or abs(u - t) > win / 2}
                    found[float(t)] = (base - LONG_REACH + i / 1000, win)
                    ff.dbg(f"[Ton über Minuten] {win:.0f} s um {ff.fmt_time(t)}: {found[t][0] * 1000:+.0f} ms, Güte {z[i]:.1f}, sonst höchstens {rest:.1f}")
        if not found:
            continue
        at = np.array(sorted(found))
        val, weak = np.array([found[t][0] for t in at]), []
        for k in run:                               # auch Stücke, die von einem Nachbarn übernommen haben
            p = plan[k]
            d = p["d_fine"]
            marks = [i for i in range(len(at)) if p["start"] + 30 <= at[i] <= p["end"] - 30]
            cuts = [(at[i] + at[j]) / 2 for i, j in zip(marks, marks[1:]) if abs(val[i] - val[j]) >= LONG_FAR]
            spans = list(zip([p["start"], *cuts], [*cuts, p["end"]]))
            for x, y in spans:
                m = (x + y) / 2
                near = np.abs(at - m)
                if near.min() > max(LONG_WIN, (y - x) / 2):
                    continue
                new = float(val[near.argmin()])
                left, right = val[at <= m][-1:], val[at >= m][:1]
                if near.min() > LONG_WIN / 2 and not (len(left) and len(right) and abs(left[0] - right[0]) < 2 * LONG_FAR):
                    continue
                if abs(new - d) < LONG_FAR:
                    continue
                if y - x >= 60:
                    rows = (owner == k) & (mid >= x) & (mid < y)
                else:
                    same = [j for j in run if abs(plan[j]["d_fine"] - d) < 0.01 and abs((plan[j]["start"] + plan[j]["end"]) / 2 - m) < LONG_WIN]
                    rows = np.isin(owner, same)
                z = rate(rows, d)
                i, o = col(new, d), col(d, d)
                zn, zo = z[max(0, i - 8):i + 9].max(), z[max(0, o - 8):o + 9].max()
                if zn >= 2.5 and zn >= zo + 1.0:
                    fixed.append((k, x, y, new))
                elif zo < 2.5 and len(spans) == 1:
                    weak.append((k, x, y, new))
        done = {f[0] for f in fixed}
        fixed += [f for f in weak if f[2] - f[1] < 30 and {f[0] - 1, f[0] + 1} <= done]        # zwischen zwei berichtigten Nachbarn
    if not fixed:
        return 0
    secs, far = sum(y - x for _, x, y, _ in fixed), max(abs(plan[k]["d_fine"] - d) for k, _, _, d in fixed)
    split = []
    for k, p in enumerate(plan):
        mine = sorted(f[1:] for f in fixed if f[0] == k)
        pos, pieces = p["start"], []
        for x, y, d in mine:
            if x - pos > 1:
                pieces.append((pos, x, p["d_fine"], False))
            pieces.append((x if x - pos > 1 else pos, y, d, True))
            pos = y
        if p["end"] - pos > 1 or not pieces:
            pieces.append((pos, p["end"], p["d_fine"], False))
        cut = [p["start"], *(_quiet_cut(res, v[0] - 0.7, v[0] + 0.7, u[2], v[2], v[0]) for u, v in zip(pieces, pieces[1:])), p["end"]]
        for n, (_, _, d, new) in enumerate(pieces):
            q = dict(p, start=cut[n], end=cut[n + 1], d_fine=d)
            if new:
                q.update(by_picture=None, by_sound=True)
            if n:
                q.update(kind_in="soft", pure_in=True, err=None)
            if n < len(pieces) - 1:
                q["bid_out"] = None
            split.append(q)
    plan = split
    out = plan[:1]
    for p in plan[1:]:                          # gleicher Versatz wie davor: kein Schnitt mehr
        q = out[-1]
        if p.get("kind_in") == "soft" and p.get("pure_in") and abs(p["start"] - q["end"]) < 1e-6 and abs(p["d_fine"] - q["d_fine"]) < 0.0015:
            q["end"], q["bid_out"] = p["end"], p.get("bid_out")
        else:
            out.append(p)
    res["plan"] = out
    log(f"Ton über mehrere Minuten ausgewertet: Er folgt den kleinen Bildsprüngen nicht. {len(fixed)} Stück(e), zusammen {secs / 60:.0f} min, um bis zu "
        f"{far * 1000:.0f} ms berichtigt.")
    return len(fixed)


COPY_SPREAD = 0.010     # s: bis zu so kleine Schwankungen im Versatz sind unhörbar und kein Grund, neu zu kodieren
COPY_EDGE = 0.1         # s: so viel darf am Anfang und Ende fehlen


def _copy_offset(job, da, segs, res, SR):
    """Versatz, wenn sich die Tonspur unverändert übernehmen lässt: gleiches Format, ein Versatz, nichts eingefügt oder verändert. Sonst None."""
    if job.fmt != O.SAME_AS_GERMAN or da["codec"] not in O.COPY_CODECS or job.bitrate or job.boost or job.restore or job.declip or job.fix_hum or job.fix_clicks or job.fix_balance or job.air or job.clearer or job.dynamics or job.channel_map or getattr(job, "_skew", None) or res["ratio"] != 1 or res.get("lost") \
            or getattr(job, "_de_ts", False) or ff.gap_filter(job.de_path, da["rel"]) or O.resolve_channels(job.channels, da) != da["channels"] or (job.sample_rate or da["sample_rate"]) != da["sample_rate"]:
        return None
    de = [s for s in segs if s["src"] == "de" and not s.get("alt")]
    if not de or de[0]["a"] > COPY_EDGE or segs[-1]["b"] - de[-1]["b"] > COPY_EDGE or any((s["src"] != "de" or s.get("alt")) and de[0]["b"] < s["b"] < de[-1]["b"] for s in segs):
        return None
    if any(abs(s.get("gain", 0.0)) > 0.05 for s in de):
        return None
    d, w = np.array([s["d"] for s in de]), np.array([s["b"] - s["a"] for s in de])
    mid = float(d[np.argsort(d)][np.searchsorted(np.cumsum(w[np.argsort(d)]), w.sum() / 2)])
    return mid if np.abs(d - mid).max() <= COPY_SPREAD else None


def _check_language(job, da, log, warns, ask):
    """Ist die richtige Tonspur gewählt? Vor der langen Analyse hören, welche Sprache wirklich gesprochen wird."""
    try:
        heard = QL.language(job.de_path, da["rel"], da["duration"], job.whisper_model, job.whisper_device, log)
    except ff.Cancelled:
        raise
    except Exception as e:      # noqa: BLE001 – nur eine Zusatzkontrolle
        ff.dbg(f"[Sprache] Erkennung nicht möglich: {e}")
        return
    if heard:
        log(f"Gesprochen wird {TR.lang_name(heard[0])} ({heard[1] * 100:.0f} % sicher).")
    other = QL.other_language(heard, job.adj_lang)
    if not other:
        return
    msg = f"Die gewählte Tonspur klingt nach {other}, eingestellt ist {AN(job)}."
    log("Achtung: " + msg)
    if ask is not None and not ask(msg + " Vielleicht ist die falsche Spur oder Datei gewählt.\n\nTrotzdem fortfahren?"):
        raise ff.Cancelled()
    warns.append(msg)


def _own_language(job, ea, log, warns):
    """Stimmt die eingestellte Sprache der Referenz? Danach richten sich Mitschrift, Übersetzung und Namen der Spuren. Klingt sie eindeutig anders, gilt die gehörte"""
    if getattr(job, "_ref_heard", False):          # zweiter Durchgang
        return
    job._ref_heard = True
    try:
        heard = QL.language(job.en_path, ea["rel"], ea["duration"], job.whisper_model, job.whisper_device, log)
    except ff.Cancelled:
        raise
    except Exception as e:      # noqa: BLE001 – nur eine Zusatzkontrolle
        ff.dbg(f"[Sprache] Referenz nicht erkannt: {e}")
        return
    other = QL.other_language(heard, job.ref_lang)
    code = {"yue": "zh", "no": "nb", "nn": "nb"}.get(heard[0], heard[0]) if heard else ""
    if not other or code not in TR.BY_CODE or not QL.other_language(heard, job.adj_lang):          # klingt wie die andere Fassung: dann ist eher die falsche Spur gewählt
        return
    log(f"Die Referenz ist {other}, eingestellt war {RN(job)}. Mitschrift und Übersetzung richten sich nach {other}.")
    warns.append(f"Die Referenz klingt nach {other}, eingestellt war {RN(job)}. DubSplice rechnet mit {other}.")
    job.ref_lang = code


def _patch_audio(job, de_info, tracks, tmp, log, T, warns):
    """AVI mit leeren Ton-Blöcken: Ab hier wird die Tonspur mit den Verlusten an ihrem Platz gelesen. Rückgabe: Lücken oder None."""
    if job.project_file:
        with open(job.project_file, encoding="utf-8") as f:
            if not json.load(f).get("patched"):       # ältere Analyse: ihre Zeiten gelten für den zusammengeschobenen Ton
                return None
    first = None
    for k, x in enumerate(tracks):
        h = LS.avi_holes(job.de_path, de_info, x)
        if not h:
            continue
        out = os.path.join(tmp, f"ton_vollstaendig_{k}.flac")
        LS.patch(job.de_path, x, h, out, T.part(0.3, 1.0, "Fehlende Ton-Stücke werden an ihren Platz gesetzt"))
        _use_copy(job.de_path, x["rel"], out)
        if k == 0:
            first = h
            n, total = len(LS.spans(h)), sum(r[1] for r in h["runs"]) * h["step"]
            log(f"Achtung: In der Aufnahme fehlt laufend Ton ({n} Stelle(n), zusammen {total:.1f} s). Die Datei verrät, wo: Jede Lücke "
                "wird an ihren Platz gesetzt und gefüllt.")
            warns.append(f"In der Aufnahme ({AN(job)}) fehlt an {n} Stelle(n) Ton, zusammen {total:.1f} s. Die Lücken sind genau an ihrem Platz "
                         "gefüllt. Ein Wort kann dort abgeschnitten sein.")
    return first


def _known_losses(job, res, sound, holes):
    r = float(res["ratio"])
    sp = LS.spans(holes, r)
    level = LS._loudness(sound[1])
    for a, b in sp:                       # eingesetzte Stille ist kein ruhiger Ton
        level[max(0, int(a * 100) - 2):int(b * 100) + 3] = 1.0
    return dict(steps=len(sp), total=sum(n for _, n in holes["runs"]) * holes["step"] * r, spans=sp, level=level, hop=1 / CT.HZ,
                voice=CT.voices(*sound)[0] if job.dialog_check else None)          # die zweite kommt gleich danach dran


def _close_losses(job, res, sound, log, T, warns):
    """Fehlt in der anzupassenden Datei laufend Ton (losses.py)? Dann den Verlauf nur am Ton verfolgen.

    Geprüft wird nur, wenn der Ton der Datei merklich kürzer ist als ihr eigenes Bild. Rückgabe True, wenn es so ist – dann
    sind Bereiche und Verluste fertig, und das Bild der Datei darf nichts mehr entscheiden."""
    vE, vG = res.get("vE"), res.get("vG")
    if vE is None or vG is None:
        return False
    lost = float(vG.t[-1]) - res["G_dur"]
    if not LS.MIN_LOST <= lost <= LS.MAX_LOST:
        return False
    d0 = LS.picture_offset(vE, vG, res["E_dur"])
    ff.dbg(f"[Tonverlust] Ton der Datei {lost:.2f} s kürzer als ihr Bild, gemeinsamer Bildversatz: {d0}")
    if d0 is None:
        return False
    found = LS.trace(*sound, d0, lost, T.part(0.5, 0.96, "Fehlender Ton wird gesucht"))
    if not found:
        return False
    res["plan"], res["errors"] = LS.plan_from(found, res["plan"])
    res["edit_mode"] = True
    res["vE"] = res["vG"] = None
    warns[:] = [w for w in warns if "gegenüber der angegebenen Länge" not in w and not w.startswith("Restliche Tempoabweichung")]
    voice = CT.voice(sound[0]) if job.dialog_check else None
    res["lost"] = dict(traced=True, total=found["total"], steps=found["steps"], voice=voice, hop=1 / CT.HZ, level=LS._loudness(sound[1]))
    warns.append(f"In der Aufnahme ({AN(job)}) fehlt immer wieder Ton, an {found['steps']} Stellen zusammen {found['total']:.0f} s. Die neue Spur "
                 "ist nur nach dem Ton ausgerichtet und jede Stelle ausgeglichen. Wo etwas fehlt, kann ein Wort abgeschnitten sein.")
    if found["gaps"]:
        warns.append("Hier gibt es kaum gemeinsame Geräusche, der Ton kann um Zehntelsekunden daneben liegen: "
                     + ", ".join(f"{ff.fmt_time(a, ms=False)}–{ff.fmt_time(b, ms=False)}" for a, b in found["gaps"]) + ".")
    log(f"Achtung: In der Aufnahme fehlt laufend Ton ({found['steps']} Stellen, zusammen {found['total']:.1f} s). "
        "Ihr Bild taugt deshalb nicht als Maß, ausgerichtet wird nur nach dem Ton.")
    return True


def _follow_sound(res, sound, log, T):
    """Versatz durchgehend am Ton verfolgen (track.py), auch wenn er gleichmäßig wandert und zurückspringt.
    Rückgabe True, wenn der Ton wandert und genug sichere Messungen da sind – dann ersetzt das Ergebnis die einzelnen Messpunkte."""
    from . import track as TK
    plan = res["plan"]
    T.update(0.96, "Tonverlauf wird verfolgt")
    meas = TK.measure(*sound, [(p["start"], p["end"], p["d"]) for p in plan])
    slope = TK.find_slope(meas)
    if not slope:           # kein Wandern: die einzelnen Messpunkte sind genauer und erkennen auch Empfangsfehler
        ff.dbg("[Tonverlauf] Ton wandert nicht")
        return False
    res["_points"] = TK.points(meas, [p["d"] for p in plan])
    lines = [TK.follow(m, slope, p["d"]) if m is not None else [] for m, p in zip(meas, plan)]
    total = sum(p["end"] - p["start"] for p in plan) or 1.0
    share = sum(x["b"] - x["a"] for ls in lines for x in ls if x["sure"]) / total
    ff.dbg(f"[Tonverlauf] Steigung {slope * 1e6:+.0f} ppm, sicher verfolgt {share * 100:.0f} % der Zeit")
    if share < SOUND_SHARE:
        return False
    new, resets = [], 0
    for p, ls in zip(plan, lines):
        good = []
        for x in ls:
            if not x["sure"]:
                continue
            if good and abs(TK.at(good[-1], x["t0"]) - x["d0"]) < 0.008:        # dieselbe Linie geht weiter
                good[-1].update(b=x["b"], last=x["last"], n=good[-1]["n"] + x["n"])
            else:
                good.append(dict(x))
        if not good:
            new.append(dict(p, anchors=[]))
            continue
        # weit weg von jeder sicheren Messung: mittlerer Wert statt einer Linie, die davonläuft
        mid = float(np.median([TK.at(x, t) for x in good for t in np.arange(x["first"], x["last"] + 1, 5.0)]))
        parts = []                      # (von, bis, Linie oder None)
        pos = p["start"]
        for i, x in enumerate(good):
            a, b = x["first"] - TK.WIN / 2, x["last"] + TK.WIN / 2
            nxt = good[i + 1]["first"] - TK.WIN / 2 if i + 1 < len(good) else p["end"]
            if a - pos > SOUND_FAR:
                parts.append((pos, a - SOUND_FAR, None))
                pos = a - SOUND_FAR
            if nxt - b > (2 if i + 1 < len(good) else 1) * SOUND_FAR:
                end = b + SOUND_FAR
            elif i + 1 < len(good):     # Rücksprung: dort, wo die Verfolgung ihn sieht, aber zwischen den Messungen
                end = float(np.clip(good[i + 1]["a"], min(b, nxt), max(b, nxt)))
            else:
                end = p["end"]
            end = min(max(end, pos), p["end"])
            parts.append((pos, end, x))
            pos = end
        if p["end"] - pos > 1e-6:
            parts.append((pos, p["end"], None))
        pieces = []
        for a, b, x in parts:
            if b - a < 1e-3:
                continue
            k = max(1, int(np.ceil(abs(slope) * (b - a) / SOUND_STEP))) if x is not None else 1
            for u, v in zip(np.linspace(a, b, k + 1), np.linspace(a, b, k + 1)[1:]):
                pieces.append([float(u), float(v), mid if x is None else TK.at(x, (u + v) / 2), 0 if x is None else x["n"]])
        for i in range(1, len(pieces)):
            c, room = pieces[i][0], 0.3 * min(pieces[i][1] - pieces[i][0], pieces[i - 1][1] - pieces[i - 1][0])
            w = min(1.5, room)
            c = _quiet_cut(res, c - w, c + w, pieces[i - 1][2], pieces[i][2], c)
            pieces[i - 1][1] = pieces[i][0] = c
        for i, (a, b, d, n) in enumerate(pieces):
            q = dict(p, start=p["start"] if i == 0 else a, end=p["end"] if i == len(pieces) - 1 else b, d_fine=d,
                     anchors=[], n_anchor=n, by_sound=True)
            if i:
                q.update(kind_in="soft", pure_in=True, err=None)
                resets += abs(d - pieces[i - 1][2]) > 1.5 * SOUND_STEP
            if i < len(pieces) - 1:
                q["bid_out"] = None
            new.append(q)
            ff.dbg(f"[Tonverlauf] {q['start']:.1f}–{q['end']:.1f} s: Versatz {d * 1000:+.0f} ms, {n} sichere Messungen")
    res["plan"] = new
    vG = res.get("vG")
    if vG is not None:
        vG.loose = 0.24             # der Ton wandert gegen das Bild: Bildkontrolle entsprechend großzügig
    log(f"Versatz am Ton verfolgt ({share * 100:.0f} % sicher): "
        + f"Ton wandert um {slope * 1000:+.2f} ms je Sekunde, "
        + f"{resets} Rücksprung/-sprünge ausgeglichen.")
    return True


FOLLOW_TOL = 0.045     # s: das Bild ist nur auf etwa ein Einzelbild genau – kleinere Abweichungen ändern nichts
FOLLOW_MIN = 0.4       # so gut muss die Bewegung im Bild passen, damit der Versatz daraus gilt


def _follow_picture(res, log):
    """Wo der Ton keine Feinmessung hergibt (andere Sprecher, altes Band), den Versatz laufend am Bild nachführen.

    Alte Kopien verlieren an Klebestellen immer wieder zwei, drei Bilder samt Ton. Im Ton allein ist das oft nicht zu
    sehen, im Bild sehr wohl. Der feste Abstand zwischen Ton und Bild der Datei wird vorher bestimmt: aus den guten
    Ton-Messpunkten, sonst aus dem bisherigen Abgleich."""
    vE, vG = res.get("vE"), res.get("vG")
    if vE is None or vG is None:
        return
    plan = res["plan"]
    todo, by_ear, by_plan = [], [], []
    for k, p in enumerate(plan):
        # über den ganzen ursprünglichen Bereich urteilen: nach einem Tonsprung aufgeteilte Stücke teilen die Messpunkte
        an = [a for a in p.get("anchors", []) if a[1] is not None]
        good = [a for a in an if a[2] and a[2] > 7 and abs(a[1] - p["d"]) < p.get("tol", 0.045)]
        track = [x for x in VID.track_offset(vE, vG, p["start"], p["end"], p["d_fine"]) if x[3] >= FOLLOW_MIN]
        for a, b, d, _ in track:
            by_plan.append((p["d_fine"] - d, b - a))
            by_ear += [x[1] - d for x in good if a <= x[0] < b - ANCHOR]
        if track and not (len(good) >= 2 and len(good) >= 0.5 * len(an)):       # sonst bleibt der Ton maßgebend
            todo.append((k, track))
    if not todo:
        return
    if len(by_ear) >= 5:
        av = float(np.median(by_ear))
    else:
        by_plan.sort()
        w = np.cumsum([x[1] for x in by_plan])
        av = by_plan[int(np.searchsorted(w, w[-1] / 2))][0]
    new, n_steps, moved = [], 0, []
    todo = dict(todo)
    for k, p in enumerate(plan):
        track = todo.get(k)
        if not track:
            new.append(p)
            continue
        def level(a, b, d):
            """Versatz des Tons: Bild + fester Abstand; genauer, wenn ein Ton-Messpunkt im Stück das bestätigt."""
            ear = [x[1] for x in p.get("anchors", []) if x[1] is not None and x[2] and x[2] > 7
                   and a <= x[0] < b - ANCHOR and abs(x[1] - d - av) < FOLLOW_TOL]
            if ear:
                return float(np.median(ear))
            return p["d_fine"] if abs(d + av - p["d_fine"]) < FOLLOW_TOL else d + av
        track = [(a, b, level(a, b, d), c) for a, b, d, c in track]
        joined = track[:1]
        for x in track[1:]:                     # gleicher Wert wie davor: kein Sprung
            if abs(x[2] - joined[-1][2]) < 0.005:
                joined[-1] = (joined[-1][0], x[1], joined[-1][2], min(joined[-1][3], x[3]))
            else:
                joined.append(x)
        track = joined
        # unsichere Abschnitte dazwischen übernehmen den Wert davor
        cuts = [_quiet_cut(res, x[0] - 0.7, x[0] + 0.7, track[i][2], x[2], x[0]) for i, x in enumerate(track[1:])]
        for i, (_, _, d, c) in enumerate(track):
            q = dict(p, d_fine=d, by_picture=True)
            q["start"] = p["start"] if i == 0 else cuts[i - 1]
            q["end"] = p["end"] if i == len(track) - 1 else cuts[i]
            if i:
                q.update(kind_in="soft", pure_in=True, err=None)
                n_steps += 1
            if i < len(track) - 1:
                q["bid_out"] = None
            moved.append(abs(q["d_fine"] - p["d_fine"]) * 1000)
            ff.dbg(f"[Nachführung] Bereich {k}: {q['start']:.1f}–{q['end']:.1f} s: {p['d_fine'] * 1000:+.0f} → "
                   f"{q['d_fine'] * 1000:+.0f} ms, Bewegung passt zu {c * 100:.0f} %")
            new.append(q)
    res["plan"] = new
    if max(moved) < 1:
        return
    log(f"Versatz am Bild nachgeführt: {len(todo)} Bereich(e), {n_steps} kleine(r) Sprung/Sprünge gefunden, "
        f"Korrektur bis {max(moved):.0f} ms (Ton liegt {av * 1000:+.0f} ms gegen das Bild der Datei).")


QUIET_DB = -50.0   # Referenz gilt hier als still (dann darf eine Lücke still bleiben)


def ref_quiet(res, a, b, pad=0.15):
    """Ist die Referenz im Bereich a..b (± pad) still? Ohne Pegeldaten: nein (sicherer: Referenz-Ton)."""
    eE = res.get("envE")
    if eE is None or not len(eE):
        return False
    i0 = max(0, int((a - pad) * ENV_HZ))
    i1 = min(len(eE), int(np.ceil((b + pad) * ENV_HZ)) + 1)
    return i1 > i0 and float(np.max(eE[i0:i1])) < QUIET_DB


def _segments_sec(res, err_mode="keep"):
    """Schnittliste in Sekunden (Zeitachse der Referenz-Spur).
    Eine Lücke wird nie einfach mit Stille gefüllt – außer die Referenz ist an der Stelle selbst still."""
    plan = res["plan"]
    if res.get("edit_mode"):
        err_mode = "bridge"     # keine TV-Aufnahme: fehlende Stücke kommen aus der Referenz
    E_dur = res["E_dur"]
    # reine Einfügungen exakt schließen (deutsche Spur läuft lückenlos weiter)
    for k in range(1, len(plan)):
        A_, B_ = plan[k - 1], plan[k]
        if B_.get("kind_in") == "loss":
            B_["start"] = A_["end"] + max(0.0, A_["d_fine"] - B_["d_fine"])
        elif B_.get("kind_in") == "gain":
            B_["start"] = A_["end"]
        elif B_.get("kind_in") == "soft":
            B_["start"] = A_["end"]          # kein Bild-Schnitt: deutsche Spur läuft nahtlos weiter
        elif B_.get("pure_in"):
            if B_.get("kind_in") == "insert":
                B_["start"] = A_["end"] + max(0.0, A_["d_fine"] - B_["d_fine"])
            else:
                B_["start"] = A_["end"]
    segs = []
    t = 0.0
    for k, p in enumerate(plan):
        st = max(p["start"], t)
        if st > t + 1e-6:
            key = "pre" if k == 0 else plan[k - 1]["bid_out"]
            if p.get("kind_in") == "loss":
                err = p["err"]
                if res.get("edit_mode") and st - t <= SOFT_MAX and segs and segs[-1]["src"] == "de":
                    # kleiner Aussetzer der Datei (kein Schnitt): deutsche Spur kurz weiterführen statt
                    # Referenz-Ton einzusetzen (wiederholt höchstens ein paar Millisekunden, weich überblendet)
                    segs[-1]["b"] = st
                    p["xf_in"] = 0.03
                    err["action"] = "überbrückt (deutsche Spur kurz weitergeführt, kein Referenz-Ton)"
                    st = t = segs[-1]["b"]
                elif err_mode == "keep" and ref_quiet(res, t, st):
                    segs.append(dict(src="sil", a=t, b=st, key=key, keep_short=True, err=err))
                    err["action"] = "übernommen (Referenz ist hier auch still)"
                elif err_mode == "keep":
                    # Fehler übernehmen, aber die fehlenden Millisekunden nicht stumm lassen
                    segs.append(dict(src="en", a=t, b=st, key=key, keep_short=True, glitch=True, err=err, xf=0.01))
                    err["action"] = "übernommen, Lücke mit Referenz-Ton gefüllt (keine Stille)"
                elif err_mode == "smooth" and st - t <= 0.08:
                    mid = (t + st) / 2         # Lücke durch weiche Überblendung schließen
                    if segs:
                        segs[-1]["b"] = mid
                    st = mid
                    p["xf_in"] = (st - t) * 2 + 0.03
                else:
                    segs.append(dict(src="en", a=t, b=st, key=key, keep_short=True, glitch=True, err=err,
                                     xf=0.01 if err_mode == "bridge" else 0.03))
            else:
                segs.append(dict(src="en", a=t, b=st, key=key))
        if p["end"] > st:
            segs.append(dict(src="de", a=st, b=p["end"], d=p["d_fine"], run=k, pid=p["pid"], bid=p["bid_out"],
                             reorder=p.get("reorder", False)))
            if p.get("kind_in") in ("soft", "loss", "gain"):
                segs[-1]["soft_in"] = True            # kein Bild-Schnitt davor (nur Ton-Sprung)
                segs[-1].setdefault("xf", 0.03)
            if p.get("xf_in"):
                segs[-1]["xf"] = p["xf_in"]
            elif p.get("kind_in") == "gain":
                segs[-1]["xf"] = 0.02
            t = p["end"]
    if t < E_dur - 1e-4:
        segs.append(dict(src="en", a=t, b=E_dur, key="post"))
    # Aussetzer/Knackser ohne Zeitverlust: durch Referenz ersetzen (außer "übernehmen")
    if err_mode != "keep":
        for g in [e for e in res.get("errors", []) if e["type"] in ("dropout", "click")]:
            pad = 0.02 if err_mode == "bridge" else 0.03
            a, b = g["at"] - pad, g["end"] + pad
            for i, sg in enumerate(segs):
                if sg["src"] == "de" and sg["a"] + 0.05 < a and b < sg["b"] - 0.05:
                    left = dict(sg, b=a)
                    right = dict(sg, a=b)
                    right.pop("xf", None)
                    patch = dict(src="en", a=a, b=b, key=sg["bid"], glitch=True, keep_short=True, err=g,
                                 xf=0.01 if err_mode == "bridge" else 0.03)
                    right["xf"] = patch["xf"]
                    segs[i:i + 1] = [left, patch, right]
                    g["action"] = "Referenz eingesetzt" if err_mode == "bridge" else "geglättet"
                    break
    return segs
