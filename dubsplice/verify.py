"""Schlusskontrolle: die fertige Datei noch einmal lesen und mit der Schnittliste vergleichen."""
import os
import shutil

import numpy as np

from . import ahead as AH, analysis as A, checks as CK, dynamics as DY, ff, filecheck as FC, output as O, techinfo as TI, translate as TR
from .align import _envelope, ENV_HZ
from .jobs import de_pre, en_pre


def _first_picture(path, default):
    """Zeit des ersten Bildes, wenn fehlende Zeitstempel ergänzt sind (so schreibt sie auch O.mux_mkv)."""
    p = ff.run([ff.FFPROBE, "-v", "error", "-fflags", "+genpts", "-select_streams", "V:0", "-read_intervals", "%+2",
                "-show_entries", "packet=pts_time", "-of", "csv=p=0", path], check=False)
    ts = [float(x) for x in (p.stdout or "").replace(",", " ").split() if x[:1].isdigit()]
    return min(ts) if ts else default


def _verify_output(job, final, audio_files, video_info, plan, res, segs, log, P, eng_off=0.0):
    """Die fertige Datei noch einmal einlesen und prüfen. Gibt dict(ok, lines, problems) zurück."""
    lines, problems = [], []
    try:
        info = ff.probe(final)
    except Exception as e:
        return dict(ok=False, lines=[], problems=[f"Fertige Datei nicht lesbar: {e}"])
    if video_info is not None:
        exp_v = len(video_info["video"])
        exp_a, exp_s = len(plan[0]), len(plan[1])
        if len(info["video"]) != exp_v:
            pics = sum(1 for v in info["video"] if v["codec"] in ("mjpeg", "png", "bmp", "gif", "webp"))
            problems.append(f"{len(info['video'])} Videospur(en) statt {exp_v}" +
                            (f" ({pics} davon vermutlich Coverbilder – manche Player bleiben dann stumm)"
                             if pics else ""))
        if info.get("covers"):
            problems.append(f"{info['covers']} Coverbild(er) als zusätzliche Videospur – manche Player bleiben "
                            "dann stumm")
        if len(info["audio"]) != exp_a:
            problems.append(f"{len(info['audio'])} Tonspur(en) statt {exp_a}")
        if len(info["subs"]) != exp_s:
            problems.append(f"{len(info['subs'])} Untertitelspur(en) statt {exp_s}")
        # Kennzeichen, Sprache und Name jeder Spur müssen so sein wie vorgesehen
        keep_ = {"forced", "comment", "hearing_impaired", "visual_impaired"}
        for kind_, xs, what in (("audio", plan[0], "Tonspur"), ("subs", plan[1], "Untertitelspur")):
            for k_, (x_, n_) in enumerate(zip(xs, info[kind_]), 1):
                o_ = video_info[kind_][x_["rel"]] if x_["new"] is None else {}
                diff = keep_ & (set(x_["flags"]) ^ set(n_.get("flags", ())))
                if diff:
                    problems.append(f"{what} {k_}: Kennzeichen falsch ({', '.join(O.FLAG_NAMES[d_] for d_ in sorted(diff))})")
                want = x_["lang"] or o_.get("lang", "und")
                if want != "und" and TR.lang_from_tag(n_["lang"]) != TR.lang_from_tag(want):
                    problems.append(f"{what} {k_}: Sprache {n_['lang']} statt {want}")
                name_ = o_.get("title", "") if x_["title"] is None else x_["title"]
                if n_["title"].strip() != name_.strip():
                    problems.append(f"{what} {k_}: Name „{n_['title']}“ statt „{name_}“")
        gone = TI.lost_hdr(TI.read(video_info["path"]), TI.read(final))
        if gone:
            problems.append(f"Farbangaben der Bildquelle fehlen ({', '.join(gone)}): Das Bild kann blass oder verfärbt wirken")
        nd = sum(1 for a in info["audio"] if a.get("default"))
        if nd != 1:
            problems.append(f"{nd} Tonspuren als Standard markiert (richtig wäre genau eine)")
        if not problems:
            lines.append(f"Spuren in Ordnung: {len(info['video'])} Video, {len(info['audio'])} Ton, "
                         f"{len(info['subs'])} Untertitel, keine überflüssigen Spuren.")
    # Ein Durchlauf über alle Pakete: Zeitstempel der neuen Tonspur(en) (lückenlos, Beginn, Ende) und
    # Verzahnung aller Tonspuren mit dem Bild – bei Fehlern einmal neu zusammenfügen und erneut prüfen
    P(0.0, "Zeitstempel und Verzahnung werden geprüft")
    tracks = [(i, x["title"]) for i, x in enumerate(plan[0]) if x["new"] is not None] if video_info is not None else [(0, "")]
    if video_info is not None:
        exp_start = eng_off
        vs0 = video_info["video"][0]["start_time"] - video_info["start_time"] if video_info["video"] else 0.0
        if video_info["video"] and "avi" in video_info["format_name"]:
            # AVI nennt als Beginn 0, das erste Bild erscheint bei B-Bildern aber ein Bild später (wie im MKV)
            vs0 = _first_picture(video_info["path"], vs0)
        elif video_info["video"]:
            vs0 = ff.first_kept(video_info) - video_info["start_time"]
        if info["video"]:
            exp_start = (info["video"][0]["start_time"] - info["start_time"]) + eng_off - vs0
        titles = {a["rel"]: a.get("title") or f"{a['lang']} {a['codec'].upper()}" for a in info["audio"]}
        titles.update({i: t for i, t in tracks})
        sc = FC.scan(final, lambda f: P(0.15 * f, "Zeitstempel und Verzahnung werden geprüft"))
        late = 0.04 if res.get("copied") else 0.005
        bad, tl = FC.ts_problems(sc, tracks, exp_start, res["E_dur"], late)
        il = FC.il_problems(sc, titles)
        for a_rel, (title, pr) in bad.items():
            log(f"  ! Zeitstempel von „{title}“: " + "; ".join(pr) + " – wird korrigiert …")
        for a_rel, txt in il.items():
            log(f"  ! Verzahnung: {txt} – Datei wird neu zusammengefügt …")
        if bad or il:
            def fail(why):
                for a_rel, (title, pr) in bad.items():
                    problems.append(f"Zeitstempel von „{title}“: " + "; ".join(pr) + f" – {why}")
                for a_rel, txt in il.items():
                    problems.append(f"Verzahnung: {txt} – {why}. {FC.HANG}")
            if AH.of(job):                                  # die Datei wird neu geschrieben: Eine schon begonnene Note gilt dann nicht mehr
                AH.of(job).forget("grade")
            need = FC.space_needed(final)
            if shutil.disk_usage(os.path.dirname(os.path.abspath(final))).free < need:
                fail(f"Korrektur nicht möglich, zu wenig freier Speicher ({need / 1e9:.1f} GB nötig)")
            else:
                tmp = final[:-4] + ".neu.mkv"
                try:
                    FC.remux(final, tmp, {a_rel: exp_start for a_rel in bad},
                             lambda f: P(0.15 + 0.15 * f, "Datei wird neu zusammengefügt"), video_info["duration"],
                             sep_audio=list(il))
                    sc2 = FC.scan(tmp)
                    bad2, tl2 = FC.ts_problems(sc2, tracks, exp_start, res["E_dur"], late)
                    il2 = FC.il_problems(sc2, titles)
                    moved = [x for x in FC.shifted(sc, sc2) if not any(f"Tonspur {r + 1} " in x for r in bad)]
                    if bad2 or il2 or moved:
                        for x in moved:
                            problems.append("Neu zusammenfügen: " + x)
                        os.remove(tmp)
                        bad, il = bad2, il2
                        fail("Korrektur hat nicht geholfen")
                    else:
                        os.replace(tmp, final)
                        info = ff.probe(final)
                        tl = tl2
                        if bad:
                            lines.append("Zeitstempel korrigiert: " + ", ".join(f"„{t}“" for t, _ in bad.values()) +
                                         " – jetzt lückenlos.")
                        if il:
                            lines.append("Spuren neu verzahnt – jetzt liegen alle Tonspuren richtig beim Bild.")
                        il = {}
                except ff.Cancelled:
                    raise
                except Exception as e:
                    if os.path.exists(tmp):
                        os.remove(tmp)
                    fail(f"Korrektur fehlgeschlagen: {e}")
        lines += tl
        if sc["video"] and not any("Verzahnung" in x or "verzahnt" in x for x in problems + lines) and not il:
            lines.append(f"Spuren richtig verzahnt: alle {len(info['audio'])} Tonspur(en) liegen in der Datei "
                         f"beim passenden Bild.")
    else:
        for path, lang3, title in audio_files:
            bad, tl = FC.ts_problems(FC.scan(path), [(0, title)], 0.0, res["E_dur"])
            for a_rel, (t, pr) in bad.items():
                problems.append(f"Zeitstempel von „{t}“: " + "; ".join(pr))
            lines += tl
    main = tracks[0][0]
    xo = ff.read_all_mono(final, main, A.AN_SR, expected_dur=res["E_dur"],
                          progress=lambda f: P(0.3 + 0.5 * f, "Neue Tonspur wird eingelesen"))
    if ff.read_note(final, main):
        problems.append("Neue Tonspur: " + ff.read_note(final, main))
    if res.get("copied"):          # beginnt an einer Paketgrenze, nicht genau am Filmanfang: auf die Zeitachse des Films bringen
        k_ = int(round((sc["audio"][main]["first"] - exp_start) * A.AN_SR))
        xo = np.concatenate([np.zeros(k_, xo.dtype), xo]) if k_ > 0 else xo[-k_:]
    dur = len(xo) / A.AN_SR
    if abs(dur - res["E_dur"]) > 0.25:
        problems.append(f"Neue Tonspur ist {ff.fmt_time(dur)} lang, der Film {ff.fmt_time(res['E_dur'])}")
    else:
        lines.append(f"Länge der neuen Tonspur stimmt ({ff.fmt_time(dur)}).")
    # überall Ton, wo welcher sein muss?
    envO = _envelope(xo)
    if res.get("envE") is None or res.get("FE16") is None:       # Auftrag aus einem Projekt: Vergleichsdaten neu lesen
        ea, da = (ff.probe(p_)["audio"][t_] for p_, t_ in ((job.en_path, job.en_track), (job.de_path, job.de_track)))
        for k_, p_, a_, flt in (("E", job.en_path, ea, en_pre(job)), ("G", job.de_path, da, de_pre(job, res["ratio"], da))):
            P(0.8 if k_ == "E" else 0.9, "Quellen werden zum Vergleich gelesen")
            x_ = ff.read_all_mono(p_, a_["rel"], A.AN_SR, pre_filters=flt)
            res["env" + k_], res["F" + k_ + "16"] = _envelope(x_), A.features(x_).astype(np.float16)
        del x_
    eE, eG = res.get("envE"), res.get("envG")
    if eE is not None and eG is not None and len(envO):
        exp = np.full(len(envO), -120.0, np.float32)
        for sg in segs:
            i0, i1 = max(0, int(sg["a"] * ENV_HZ)), min(len(envO), int(sg["b"] * ENV_HZ))
            if i1 <= i0 or sg["src"] == "sil" or sg.get("alt"):
                continue
            idx = np.arange(i0, i1)
            if sg["src"] == "de":
                j = idx + int(round(sg["d"] * ENV_HZ))
                ok = (j >= 0) & (j < len(eG))
                exp[idx[ok]] = eG[j[ok]]
            else:
                ok = idx < len(eE)
                exp[idx[ok]] = eE[idx[ok]] + sg.get("gain", 0.0)
        if DY.points(res):                          # selbst gezeichnete Ruhe ist kein Fehler
            exp += 20 * np.log10(np.maximum(DY.own_gain(DY.points(res), np.arange(len(exp)) / ENV_HZ - job.shift_ms / 1000), 1e-5))
        bad = (exp > -45) & (envO < exp - 20)
        quiet = CK._runs(bad, int(2 * ENV_HZ))
        for i0, i1 in quiet[:10]:
            problems.append(f"Stumm oder viel zu leise: {ff.fmt_time(i0 / ENV_HZ)}–{ff.fmt_time(i1 / ENV_HZ)}")
        if not quiet:
            lines.append("Überall Ton, wo Ton sein muss.")
    # Inhalt und Synchronität an Stichproben
    FE, FG = res.get("FE16"), res.get("FG16")
    if FE is not None and FG is not None:
        FOf = A.fine_feat(A.features(xo))
        del xo
        FEf, FGf = A.fine_feat(FE.astype(np.float32)), A.fine_feat(FG.astype(np.float32))
        cand = [sg for sg in segs if sg["src"] in ("de", "en") and not sg.get("alt") and sg["b"] - sg["a"] >= 3.0]
        if len(cand) > 40:
            cand = [cand[int(i)] for i in np.linspace(0, len(cand) - 1, 40)]
        n_ok, worst, bad_c, bad_s, n_quiet = 0, 0, [], [], 0

        def src_level(sg, m):
            """Pegel der Quelle um m (dB, Median über 2 s) – stille Stellen taugen nicht als Stichprobe."""
            env = eG if sg["src"] == "de" else eE
            if env is None:
                return 0.0
            sh = sg["d"] if sg["src"] == "de" else 0.0
            i0, i1 = int((m - 1.0 + sh) * ENV_HZ), int((m + 1.0 + sh) * ENV_HZ)
            v = env[max(0, i0):max(0, min(len(env), i1))]
            return float(np.median(v)) if len(v) else -120.0

        def probe(sg, m):
            x0 = int(round((m - 1.0 - A.FRAME_T0) * A.FPS))
            xs = np.arange(max(0, x0), min(FOf.shape[1], x0 + 200))
            S = FGf if sg["src"] == "de" else FEf
            dd = int(round(sg["d"] * A.FPS)) if sg["src"] == "de" else 0
            vals = []
            for k in range(-8, 9):
                gs = xs + dd + k
                ok = (gs >= 0) & (gs < S.shape[1])
                vals.append(float((FOf[:, xs[ok]] * S[:, gs[ok]]).sum(0).mean()) if ok.sum() > 100 else -1.0)
            return int(np.argmax(vals)) - 8, max(vals)

        for sg in cand:
            # Stichproben-Stellen: Mitte zuerst, dann weitere über das Stück verteilt; stille Stellen überspringen
            ms = [(sg["a"] + sg["b"]) / 2] + list(np.linspace(sg["a"] + 1.2, sg["b"] - 1.2, 5))
            ms = [m for m in ms if sg["a"] + 1.0 <= m <= sg["b"] - 1.0] or [(sg["a"] + sg["b"]) / 2]
            loud = [m for m in ms if src_level(sg, m) > -45.0]
            if not loud:
                n_quiet += 1          # Stück ist (fast) still: Inhalt nicht prüfbar, kein Fehler
                continue
            res_ = None
            for m in loud[:3]:        # eine unpassende Stelle an einer zweiten bestätigen lassen
                k, v = probe(sg, m)
                if v >= 0.5 and abs(k) <= 1:
                    res_ = ("ok", m, k)
                    break
                if res_ is None:
                    res_ = ("c", m, k) if v < 0.5 else ("s", m, k)
            kind_, m, k = res_
            if kind_ == "c":
                bad_c.append(m)
            elif kind_ == "s":
                bad_s.append((m, k * 10))
            else:
                n_ok += 1
                worst = max(worst, abs(k) * 10)
        for m in bad_c[:5]:
            problems.append(f"Inhalt passt nicht zur Schnittliste bei {ff.fmt_time(m)}")
        for m, ms in bad_s[:5]:
            problems.append(f"Versatz von {ms:+d} ms bei {ff.fmt_time(m)}")
        if cand and n_quiet == len(cand):
            lines.append("Inhalt und Synchronität nicht prüfbar – an den Stichproben ist es überall still.")
        elif cand and not bad_c and not bad_s:
            lines.append(f"Inhalt und Synchronität an {len(cand) - n_quiet} Stichproben geprüft – alles passt "
                         f"(Abweichung ≤ {max(worst, 10)} ms, Messraster 10 ms)"
                         + (f"; {n_quiet} stille(s) Stück(e) nicht prüfbar." if n_quiet else "."))
    ok = not problems
    for ln in lines:
        log("  ✓ " + ln)
    for pr in problems:
        log("  ✗ " + pr)
    return dict(ok=ok, lines=lines, problems=problems)
