"""Gesamtablauf eines Auftrags: Analyse -> Feinabgleich -> Zusammenbau -> Ausgabe.

Die Schritte stehen in eigenen Dateien und hängen nur in eine Richtung voneinander ab: jobs, align, refine, cutlist, project;
assemble, listening und verify benutzen dieselben Grundlagen. Was von außen gebraucht wird, ist hier weiter unter dem alten Namen zu finden."""
import contextlib
import json
import os
import shutil
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from types import SimpleNamespace

import numpy as np

from . import adjsubs as AS, small as SMA, ahead as AH, apart as APA, aspect as AP, avsync as AV, azimuth as AZ, better as BT, checks as CK, control as CT, cutout as CO, diagnose as DG, doctor as DO, dynamics as DY, edits as ED, ff, learn as LR, library as LI, losses as LS, manifest as MF, mediafiles as MD, ocr as OC, output as O, ownclips as OWN, ownsubs as OSU, pace as PC, picture as PIC, picturemove as PM, pitch as PT, plans as PN, projectfile as PF, quality as QL, refill as RF, release as RL, remeasure as RM, report, restore as RS, shelf as SH, soundfix as SX, speech as SP, steady as SY, store as ST, subsync as SS, takes as TA, techinfo as TI, trackrules as TRR, transcript as TS, transitions as TN, translate as TR, video as VID
from . import styled as SDS
from .loudness import track_loudness
from .align import _analyze, _envelope, _fine, _hidden_tempo, _read_pictures, _read_ref, check_pair, ENV_HZ
from .assemble import _air, _assemble, _level_plan, _own, _tones, BOOST_PEAK, calibrate_delay, shifted, valid_boost
from .cutlist import (keep_sound, _auto_subs, _better_tempo, _by_meaning, _control, _control_words, _only_sound, _foreign_ends, _loose, _NoTracker, _prefer_de, _soft_cuts,
    _speech_masks, build_segments, no_double)
from .jobs import (_fps_ratio, _use_copy, AN, channel_filter, de_pre, default_name, en_pre, guess_tv, Job, orig_names, RN, safe_name, track_title, Tracker, TS_FIX,
    tv_mode)
from .listening import _bw_find, _fetch_boundary_audio, _fetch_insert_audio, render_at, set_error_action
from .project import _to_samples, fix_edited, load_project, map_adj_cues, save_project
from .refine import (_ask_neighbours, _check_language, _own_language, _close_losses, _confirm_by_sound, _copy_offset, _detect_errors, _fill_by_picture, _fill_from_shots,
    _follow_picture, _follow_sound, _keep_sentences, _known_losses, _learn_framing, _edges_by_sound, _patch_audio, _pool_sound, _vote_long, _read_sound, _segments_sec)
from .verify import _verify_output


def run_job(job: Job, log, progress, debug=None, ask=None, review=None):
    ff.check_tools()
    t_start = time.time()
    dbg_lines = []

    def _dbg(msg):
        line = f"{time.strftime('%H:%M:%S')} {msg}"
        dbg_lines.append(line)
        if debug:
            debug(line)
    ff.set_debug(_dbg)
    ff.set_gentle(job.gentle)
    try:
        if job.clip:
            job.cutter = ""                     # eine Kostprobe ist immer ein kurzer Film
            from . import clip
            with ff.awake():
                return clip.run(job, log, progress, dbg_lines, t_start, ask)
        with ff.awake():
            return _run_job(job, log, progress, dbg_lines, t_start, ask, review)
    except Exception as e:
        import traceback
        _dbg("[Fehler] " + traceback.format_exc())
        why = DG.explain(str(e)) if not isinstance(e, ff.Cancelled) else None
        if why:
            log(f"{why['title']}. {why['cause']} Was tun: {why['advice']}")
        raise
    finally:
        if getattr(job, "_guard", None):
            job._guard.leave()
        if getattr(job, "_ahead", None):
            job._ahead.stop()
        job._ahead = None
        if getattr(job, "_reading", None):          # abgebrochen, bevor die Bilder dran waren
            job._reading.stop()
            job._reading = None
        for f_ in list(ff.AUDIO_CACHE.values()):   # Kopien gehören zu diesem Auftrag (auch bei Abbruch löschen)
            try:
                if os.path.exists(f_):
                    os.remove(f_)
            except OSError as e:
                ff.dbg(f"[Aufräumen] {os.path.basename(f_)} nicht gelöscht: {e}")
        ff.AUDIO_CACHE.clear()
        ff.LATER.clear()
        if getattr(job, "_tmp", None):             # auch nach Abbruch oder Fehler bleibt nichts Unfertiges liegen
            ff.remove_tree(job._tmp)
        ff.set_debug(None)
        if job.debug and dbg_lines:
            try:
                stem = safe_name(job.out_name) or default_name(job.en_path, job.adj_lang, job.de_path)
                os.makedirs(job.out_dir, exist_ok=True)
                with open(PF.place(os.path.join(job.out_dir, stem), "_Debug.log"), "w", encoding="utf-8") as f:
                    f.write(ff.anon("\n".join(dbg_lines)))
            except Exception:
                pass


def _deliver(src, dst, keep):
    """Fertige Datei aus dem Zwischenordner an ihren Platz legen. Gibt den Pfad zurück.
    keep: Eine schon vorhandene Datei nicht ersetzen (die neue hat Mängel). Dann, oder wenn die alte gerade geöffnet
    ist, bekommt die neue einen eigenen Namen."""
    if not (keep and os.path.exists(dst)):
        try:
            os.replace(src, dst)
            return dst
        except PermissionError:
            pass
    base, ext = os.path.splitext(dst)
    n = 1
    while True:
        p = f"{base} (neu{'' if n == 1 else f' {n}'}){ext}"
        if not os.path.exists(p):
            os.replace(src, p)
            return p
        n += 1


def _frame_info(job, ea, da, en_info, de_info, res):
    """Wo die Standbilder für die Kontrolle herkommen (Datei + Zeitumrechnung)."""
    fi = dict(ratio=float(res["ratio"]), en_video=None, en_off=0.0, de_video=None, de_off=0.0)
    if job.video_path:
        try:
            if ff.probe(job.video_path)["video"]:
                fi["en_video"] = job.video_path
        except Exception as e:      # noqa: BLE001
            ff.dbg(f"[Hinweis] pipeline:2051 ignoriert: {e}")
    elif en_info["video"]:
        fi["en_video"], fi["en_off"] = job.en_path, ea["start_time"] - en_info["start_time"]
    if de_info["video"]:
        fi["de_video"], fi["de_off"] = job.de_path, da["start_time"] - de_info["start_time"]
    return fi


def room(audio, dur, tracks, video=""):
    """So viel Platz braucht ein Auftrag im Zielordner, in Bytes. audio: Größe der neuen Tonspuren, tracks: gelesene Tonspuren, video: Film, der übernommen wird"""
    need = audio * 2 + 300e6 + sum((a.get("bit_rate") or 1_536_000) / 8 * dur for a in tracks if a)        # Kopien der Tonspuren: die großen Dateien werden nur einmal gelesen
    try:
        return need + (os.path.getsize(video) if video else 0)
    except OSError:
        return need


def _disk_check(job, en_info, dur, fmt, C, SR, bitrate, log, ask, n_tracks, ea=None, da=None):
    spec = O.FORMATS[fmt]
    if spec["codec"] == "flac":
        audio = SR * C * 3 * dur * 0.65
    elif spec["codec"].startswith("pcm"):
        audio = SR * C * (2 if "s16" in spec["codec"] else 3) * dur
    else:
        br = int(str(bitrate or "640k").rstrip("k")) * 1000
        audio = br / 8 * dur
    audio *= n_tracks
    need = room(audio, dur, (ea, da), (job.video_path or job.en_path) if job.mux_mkv else "")
    os.makedirs(job.out_dir, exist_ok=True)
    free = shutil.disk_usage(job.out_dir).free
    ff.dbg(f"[Speicher] benötigt ca. {need / 1e9:.2f} GB, frei {free / 1e9:.2f} GB im Zielordner")
    if free < need:
        msg = (f"Im Zielordner sind nur {free / 1e9:.1f} GB frei, benötigt werden voraussichtlich etwa "
               f"{need / 1e9:.1f} GB (fertige Datei und Zwischendateien).")
        if ask is None or not ask(msg + "\n\nTrotzdem starten?"):
            raise RuntimeError(msg + " Bitte Platz schaffen oder einen anderen Zielordner wählen.")


def _pitch(job, res, sound, log, warns, ask):
    """Klingt gemeinsame Musik gleich hoch wie im Original? True, wenn die Einstellung zur Tonhöhe falsch war und neu gerechnet werden soll."""
    if getattr(job, "_pitch_ok", False):
        return False
    job._pitch_ok = True
    try:
        p = PT.compare(sound[1], sound[0], lambda t: next((x["d"] for x in res["plan"] if x["start"] <= t < x["end"] - 5), None), 70)
    except (ValueError, IndexError, FloatingPointError) as e:
        ff.dbg(f"[Tonhöhe] nicht messbar: {e}")
        return False
    ff.dbg(f"[Tonhöhe] {p}")
    res["pitch"] = p
    if p["wow"] is not None and p["wow"] >= PT.WOW:
        warns.append(f"Die Aufnahme leiert: Die Tonhöhe schwankt gegenüber dem Original um etwa {p['wow']:.1f} %".replace(".", ",") + ". Das hört man an langen Tönen. Ausgleichen kann DubSplice es nicht.")
    if not p["sure"]:
        return False
    r, tempo = p["ratio"], float(res["ratio"])
    if abs(r - 1) < 0.012:
        log(f"Tonhöhe: stimmt mit dem Original überein (an {p['n']} Stellen mit Musik verglichen).")
        return False
    if abs(tempo - 1) > 0.02 and abs(np.log(r) + (-1 if job.keep_pitch else 1) * np.log(tempo)) < 0.012:
        msg = f"Die Fassung {AN(job)} klänge mit der jetzigen Einstellung {PT.words(r)}. " + ("Ihre Tonhöhe wurde nie berichtigt, das muss DubSplice tun." if job.keep_pitch else "Ihre Tonhöhe wurde schon einmal berichtigt.")
        if ask is None or ask(msg + "\n\nEinstellung ändern und neu rechnen? Das dauert einige Minuten länger."):
            log("Tonhöhe: " + msg + " Die Einstellung wird geändert, die Analyse beginnt noch einmal.")
            job.keep_pitch = not job.keep_pitch
            return True
    warns.append(f"Die neue Spur klingt gegenüber dem Original {PT.words(r)} (an gemeinsamer Musik gemessen).")
    return False


MOST_ALIEN = 35         # höchste Note für zwei verschieden gedrehte Fassungen


def _turned(job, res, segs):
    """Spiegelverkehrte Einstellungen der anzupassenden Datei in Zeit der Referenz: [[von, bis]], soweit sie im Film vorkommen"""
    found = getattr(job, "_turned", None)
    if found is None:
        return res.get("turned") or []
    r, off, out = float(res["ratio"]), getattr(job, "_da_off", 0.0), []
    for a, b in found:
        ga, gb = (a - off) * r, (b - off) * r
        for s in segs:
            if s["src"] == "de" and (y := min(gb - s["d"], s["b"])) - (x := max(ga - s["d"], s["a"])) > 0.3:
                out.append([round(x, 2), round(y, 2)])
    return sorted(out)


def _own_cuts(job, da, dx, segs, res, SR, n, log, T):
    """Schnittliste einer weiteren Tonspur: die der ersten samt aller Handarbeit, nachgerückt nur um das, was die Spuren in der Datei auseinanderliegen"""
    from . import extratrack as XT
    try:
        T.update(0.0, f"Spur {n} wird mit der ersten verglichen")
        read = lambda t: ff.read_all_mono(job.de_path, t["rel"], 8000, de_pre(job, res["ratio"], t))
        new, moved, far = XT.fit(segs, XT.lines(read(dx), read(da)))
    except ff.Cancelled:
        raise
    except Exception as e:      # noqa: BLE001 – dann genau wie die erste Spur
        ff.dbg(f"[Weitere Spur] Vergleich nicht möglich: {e}")
        return segs
    if not moved:
        return segs
    log(XT.told(n, dx.get("title") or TR.lang_name(TR.lang_from_tag(dx["lang"]) or "") or dx["lang"], moved, far))
    return _to_samples(XT.joined(new), SR)


def _hand_over(job, res, segs, first_segs, second, from_project, stem, tmp, warns, T, log, SR):
    """Statt eines Films ein Ordner für das eigene Schnittprogramm: Bild, Tonstücke, Projekt und Prüfliste. Die Projektdatei von DubSplice liegt mit darin, damit später auch noch ein fertiger Film daraus wird"""
    from . import studio as SD
    T.begin("handover", "Bild und Tonstücke werden geschrieben")
    if second:
        warns.append("Was aus einer weiteren Fassung stammt, läuft im Projekt für das Schnittprogramm im Original.")
    res["diagnose"] = DG.findings(job, res, segs, warns, RN(job), AN(job))
    pj = os.path.join(tmp, stem + PF.END)
    save_project(pj, job, res, shifted(first_segs, -job.shift_ms), warns)
    try:
        r = SD.build(pj, "", job.out_dir, res["diagnose"], (), 0.0, lambda f, t="": T.update(f, t or None), only=job.cutter, segs=segs)
    except SD.StudioError as e:
        raise RuntimeError(str(e)) from None
    kept = os.path.join(r["folder"], stem + PF.END)
    shutil.copyfile(pj, kept)
    loose = PF.beside(os.path.join(job.out_dir, stem))             # die eben neben dem Ziel gespeicherte wäre doppelt
    if not from_project and os.path.isfile(loose):
        os.remove(loose)
        PF.emptied(job.out_dir)
    ff.remove_tree(tmp)
    res["ampel"] = DG.light(res["diagnose"])
    log(f"Projekt für {SD.PROGRAMS[job.cutter][0]}: {r['text']}")
    log("Fertig: " + r["folder"])
    for x_ in DG.lines(res["diagnose"]):
        log(x_)
    for k_ in ("FE16", "FG16", "vE", "vG", "bw2", "masks"):
        res.pop(k_, None)
    return dict(output=r["main"], report="", project=kept, folder=r["folder"], warnings=warns, segments=segs, res=res, SR=SR, ampel=res["ampel"], grade=None, kept=None)


def _cut_out(job, final, path, gone, late, res, T, log, warns):
    """Eigene Stellen aus der fertigen Datei nehmen. Was sich nicht schneiden lässt, bleibt im Film und wird gemeldet. -> die wirklich entfernten Stellen in der Zeit des Films"""
    T.update(1.0, "Gewählte Stellen werden herausgeschnitten")
    done = []
    for a, b in gone:
        try:
            done.append(list(CO.snap(final, a, b, res["E_dur"], late)))
        except CO.CutError:
            warns.append(f"Nicht herausgeschnitten: {ff.fmt_time(a, ms=False)} bis {ff.fmt_time(b, ms=False)}. Kurz davor oder dahinter fehlt das Schlüsselbild, an dem es ohne Neukodieren weitergehen könnte.")
    done = CO.clean(done, res["E_dur"])
    if not done:
        return []
    try:
        n = CO.cut(final, path, done, late, lambda f: T.update(1.0, f"Gewählte Stellen werden herausgeschnitten ({f * 100:.0f} %)"), res["E_dur"])
    except (CO.CutError, RuntimeError) as e:
        warns.append(f"Herausschneiden hat nicht geklappt, der Film ist vollständig: {str(e).splitlines()[0]}")
        return []
    os.replace(path, final)
    log(f"Herausgeschnitten: {', '.join(f'{ff.fmt_time(a, ms=False)} bis {ff.fmt_time(b, ms=False)}' for a, b in done)}, zusammen {ff.fmt_time(CO.seconds(done), ms=False)}. Der Film ist jetzt {ff.fmt_time(n, ms=False)} lang.")
    warns.append(f"Herausgeschnitten: {len(done)} {'Stelle' if len(done) == 1 else 'Stellen'}, zusammen {ff.fmt_time(CO.seconds(done), ms=False)}. Zeitangaben im Bericht zählen im ganzen Film.")
    return done


def _rate_cuts(job, ea, final, rel, segs):
    """Übergänge der fertigen Datei benoten"""
    with ThreadPoolExecutor(2) as ex:
        x = ex.submit(ff.read_all_mono, final, rel, TN.SR)
        y = ex.submit(ff.read_all_mono, job.en_path, ea["rel"], TN.SR, en_pre(job))
        return TN.rate(x.result(), y.result(), segs)


def _grade_now(path, dub, home, tell):
    """Benoten, während die Datei noch kontrolliert wird. None: Dann benotet _grade sie am Schluss"""
    try:
        return DO.check(path, dub, progress=tell, home=home)
    except ff.Cancelled:
        raise
    except Exception as e:      # noqa: BLE001
        ff.dbg(f"[Doctor] nebenher nicht möglich: {e}")
        return None


def _grade(job, final, dub, res, log, T):
    """Den fertigen Film unabhängig prüfen und benoten. Eine schlechte Note gehört in die Befunde: Die Zuordnung kann sich sicher sein und trotzdem irren."""
    if len(ff.probe(final)["audio"]) < 2:
        return None
    T.begin("doctor", "Fertiger Film wird benotet")
    try:
        r = job._ahead.take("grade", T.update) if job._ahead and "grade" in job._ahead else None
        r = dict(r, path=final, name=os.path.basename(final)) if r else DO.check(final, dub, progress=lambda f, t="": T.update(f, t or None))
    except ff.Cancelled:                # der Film ist schon fertig, nur die Note entfällt
        log("Benotung abgebrochen. Der Film ist fertig.")
        ff.CANCEL.clear()
        return None
    except Exception as e:      # noqa: BLE001 – eine Zugabe darf den fertigen Film nicht scheitern lassen
        ff.dbg(f"[Doctor] keine Note: {e}")
        return None
    log(f"Dub Doctor: {r['total']} von 100, {r['grade']} (" + ", ".join(f"{p['name']} {p['points'] if p['points'] is not None else '–'}" for p in r["parts"]) + ")")
    two = DO.two_sides({p["name"]: p["points"] for p in r["parts"]})
    if two["fit"] is not None and two["source"] is not None:
        log(f"Aufgeteilt: Anpassung {two['fit']}, Quelle {two['source']}. Die Quelle zeigt, wie viel die Synchronfassung hergibt.")
    # Die Zuordnung prüft sich mit ihren eigenen Annahmen. Was an der fertigen Datei nicht passt, gehört deshalb auch in die Befunde
    for x in r.get("items") or []:
        if x["part"] == "Synchronität" and "liegt" in x["title"] and x["level"] >= DG.LISTEN:
            log(f"Nachgemessen an der fertigen Datei: {x['title']} ({DG.where(x['places'])})" if x["places"] else f"Nachgemessen an der fertigen Datei: {x['title']}")
            whole = lambda t: CO.film_time(res.get("gone"), t)
            res["diagnose"].insert(0, dict({k: x[k] for k in ("level", "title", "cause", "advice")}, places=[(whole(a), whole(b)) for a, b in x["places"]]))
    if res.get("alien") and r["total"] > MOST_ALIEN:         # die Note misst, was sich messen lässt, und das ist hier fast nichts
        log(f"Die Note ist auf {MOST_ALIEN} begrenzt: Die Fassungen zeigen verschiedene Aufnahmen.")
        r = dict(r, total=MOST_ALIEN)
    if r["total"] < 70:
        weak = sorted((p for p in r["parts"] if p["points"] is not None), key=lambda p: p["points"])[:2]
        res["diagnose"].insert(0, dict(level=DG.ACT if r["total"] < 50 else DG.LISTEN, title=f"Der fertige Film bekommt {r['total']} von 100 Punkten", places=[],
                                       cause=". ".join(f"{p['name']}: {p['text']}" for p in weak if p["text"]) + ".", advice="Unter „Prüfen“ den Dub Doctor fragen, er nennt die Stellen."))
    return dict(total=r["total"], grade=r["grade"], full=r)


def _join(job, video_info, audio_files, eng_off, final, plan, subs, chap, T, meta, leads, tmp, stem, log, warns):
    """Bild und Ton zusammenfügen. Scheitert das am Bild der Quelle, zweiter Versuch mit neu verpacktem Bild und nur den neuen Spuren. Geht auch das nicht,
    bleibt wenigstens die fertige Tonspur: Darin steckt die ganze Rechenzeit. Rückgabe: der verwendete Spurenplan"""
    go = lambda info, pl, s: O.mux_mkv(info, audio_files, eng_off, final, pl, s, chap, progress=lambda f: T.update(f), meta=meta, leads=leads)
    try:
        go(video_info, plan, subs)
        return plan
    except RuntimeError as e:
        first = ff.anon(str(e)).strip().splitlines()[-1][:200]
    if any(x["new"] is None for x in plan[1]):               # meist liegt es an den Untertiteln der Quelle: Bild und Originalton sollen deshalb nicht verloren gehen
        log(f"Zusammenfügen gescheitert ({first}). Zweiter Versuch ohne die Untertitel der Quelle.")
        less = (plan[0], [x for x in plan[1] if x["new"] is not None])
        try:
            go(video_info, less, subs)
            warns.append("Die Untertitel der Quelle ließen sich nicht übernehmen. Der fertige Film enthält sie deshalb nicht.")
            return less
        except RuntimeError as e:
            ff.dbg(f"[Zusammenfügen] auch ohne Untertitel gescheitert: {e}")
    log(f"Zusammenfügen gescheitert ({first}). Neuer Versuch mit neu verpacktem Bild.")
    try:
        again = os.path.join(tmp, "bild_neu.mkv")
        T.update(0.0, "Neuer Versuch: Das Bild wird neu verpackt")
        ff.run([ff.FFMPEG, "-v", "error", "-nostdin", "-y", "-fflags", "+genpts+igndts+discardcorrupt", "-err_detect", "ignore_err", "-i", video_info["path"], "-map", "0:V:0", "-c", "copy", "-max_interleave_delta", "0", again])
        info = ff.probe(again)
        if not info["video"] or info["duration"] < 0.98 * video_info["duration"] - 2:
            raise RuntimeError("Das neu verpackte Bild ist unvollständig.")
        # Beginnt das Bild der Quelle später als ihr Ton, muss dieser Vorsprung bleiben: Allein verpackt beginnt es bei null
        info["aspect"] = video_info.get("aspect")
        info["lead"] = max(0.0, ff.first_kept(video_info) - video_info["start_time"])
        small = tuple([x for x in xs if x["new"] is not None] for xs in plan)
        go(info, small, subs)
        warns.append("Die Quelle mit dem Bild ließ sich nicht direkt übernehmen und wurde neu verpackt. Der fertige Film enthält deshalb nur die neuen Spuren, nicht die übrigen der Quelle.")
        return small
    except RuntimeError as e:
        ff.dbg(f"[Zusammenfügen] auch der zweite Versuch scheiterte: {e}")
    saved = []
    for n, (p, lang, _) in enumerate(audio_files):
        to = os.path.join(job.out_dir, f"{stem}.{lang}{'' if n == 0 else n + 1}{os.path.splitext(p)[1]}")
        shutil.copy2(p, to)
        saved.append(to)
    raise RuntimeError(f"Bild und Ton ließen sich nicht zusammenfügen: {first}. Die fertige Tonspur ist gerettet: {', '.join(saved)}. Sie passt genau zum Bild der Referenz.")


def _sawtooth(job, res, log):
    """Zweite Chance nach dem Verfolgen des Tons: Steigt der Versatz überall gleich schnell an und springt dazwischen zurück, stimmt das Tempo nicht. Die ersten Messpunkte
    liegen 20 Sekunden auseinander und zeigen das nicht immer. Dann rechnet alles noch einmal, mit dem richtigen Tempo. Gemessen wird direkt am Ton: Aus der fertigen
    Zuordnung geschätzt lag das Tempo um ein Zehntausendstel daneben, und der Film wurde schlechter statt besser"""
    pts = res.pop("_points", None)
    if not pts or not job.tempo_auto or getattr(job, "_tempo_fixed", False) or len(res["plan"]) < 20:
        return False
    slope = _hidden_tempo(pts)
    new = _better_tempo(res["ratio"], slope) if slope else None
    if new is None:
        return False
    log(f"Verdeckte Tempoabweichung erkannt ({slope * 1e6:+.0f} ppm) – die Analyse beginnt mit Faktor {float(new):.6f} neu.")
    job._tempo_fixed, job._ratio = True, new
    return True


def _one_piece(job, res, slope):
    """Betriebsart „Keine Schnitte“: Zuordnung auf ein einziges Stück bringen. Rückgabe: Resttempo (Versatz in s je s)"""
    if getattr(job, "_steady", None):
        res["plan"], res["steady"] = SY.plan(res["plan"], job._steady["d"], res["E_dur"], res["G_dur"]), {k: job._steady[k] for k in ("was", "now", "share", "cuts")}
        return 0.0
    r = ED.straight(res["plan"], res["E_dur"], res["G_dur"])
    if r is None:
        raise RuntimeError("Beide Fassungen passen nirgends zusammen. „Keine Schnitte“ geht nur, wenn es derselbe Film ist.")
    res["plan"], slope, res["straight_fit"], res["straight_off"] = r
    ff.dbg(f"[Ohne Schnitte] Versatz {res['plan'][0]['d']:+.3f} s, Resttempo {slope * 1e6:+.1f} ppm, {res['straight_fit'] * 100:.0f} % der Messpunkte passen")
    return slope


def _tell_straight(job, res, log, warns):
    if res.get("steady"):
        log(f"Die ganze Spur läuft an einem Stück mit einem Versatz von {res['plan'][0]['d']:+.3f} s.")
        return
    fit, off = res["straight_fit"], res["straight_off"]
    log(f"Keine Schnitte: Die ganze Spur läuft mit einem Versatz von {res['plan'][0]['d']:+.3f} s durch. {fit * 100:.0f} % der Messpunkte liegen auf 0,1 s richtig.")
    if fit < 0.9 and off:
        where = ", ".join(ff.fmt_time(t, ms=False) for t, _ in off[::max(1, len(off) // 6)][:6])
        warns.append(f"„Keine Schnitte“ passt hier nicht überall: An {len(off)} Messpunkten liegt der Ton bis zu {max(abs(o) for _, o in off):.1f} s daneben (zum Beispiel bei {where}). "
                     "Die Fassungen sind doch unterschiedlich geschnitten. Ohne diese Einstellung wird jedes Stück einzeln zugeordnet.")
        log("Achtung: " + warns[-1])


def _no_small(job, res, segs, SR, log):
    """Kurze Einfügungen weglassen, wenn so eingestellt"""
    if not job.min_insert_s:
        return segs
    segs, n = ED.small_refs_to_de(segs, job.min_insert_s, res["G_dur"])
    if n:
        log(f"{n} Einfügung(en) unter {job.min_insert_s:g} s weggelassen, dort läuft die Fassung {AN(job)} weiter.")
    return _to_samples(ED.tidy(segs), SR)


def _smooth(segs, SR, log):
    """Winzige Versatzstufen weglassen (edits.fewer_cuts)"""
    from .edits import TINY, fewer_cuts
    segs, n = fewer_cuts(segs)
    if n:
        log(f"Winzige Stufen: {n} Schnitt(e) weggelassen, an denen sich die Lage um höchstens {TINY * 1000:.0f} ms geändert hätte.")
    return _to_samples(segs, SR)


def _evidence(job, res, segs, control, T, log=None):
    """Belege für die Lage der Synchronfassung nach res["proof"] schreiben. Nur eine Auskunft, sie darf nichts aufhalten"""
    from . import evidence as EV
    sound = getattr(control, "sound", None)
    if sound is None or job.shift_ms or res.get("takes"):                   # selbst verschoben oder andere Aufnahmen: Da gibt es nichts zu belegen
        res["proof"] = None
        return
    try:
        T.update(0.99, "Belege für die Lage werden gesammelt")
        if getattr(control, "heard", None):
            control.heard(segs, res.setdefault("_proof_memo", {}))
        res["proof"] = EV.measure(segs, sound, getattr(control, "voices", None), res.get("vE"), res.get("vG"), res.setdefault("_proof_memo", {}), (res.get("proof") or {}).get("shown") or ())
        if "apart" not in res:
            res["apart"] = APA.find(segs, res.get("vE"), res.get("vG"), sound)
            if res["apart"] and log:
                log(APA.told(res["apart"]))
        if log:
            log(EV.told(res["proof"]))
    except ff.Cancelled:
        raise
    except Exception as e:      # noqa: BLE001
        ff.dbg(f"[Belege] nicht messbar: {e}")
        res["proof"] = None


def _witnesses(job, most=3):
    """Die übrigen Tonspuren der Referenz, 8 kHz mono: Oft hat eine andere Sprache dieselben Geräusche wie die Synchronfassung"""
    out = []
    for a in ff.probe(job.en_path)["audio"]:
        dub = a["rel"] == job.de_track and os.path.exists(job.de_path) and os.path.samefile(job.en_path, job.de_path)          # die Synchronspur selbst sagt nichts
        if a["rel"] != job.en_track and not dub and len(out) < most:
            try:
                out.append(ff.read_all_mono(job.en_path, a["rel"], RM.SR, en_pre(job)))
            except (RuntimeError, OSError) as e:
                ff.dbg(f"[Zeuge] Spur {a['rel']} nicht lesbar: {e}")
    return out


def _tempo_soon(job, da, r, SR, out):
    """Das Tempo steht fest: Die Spur schon umrechnen, während die Bilder verglichen werden"""
    if job._ahead:
        job._ahead.start("tempo", lambda tell: (ff.prepare(job.de_path, da["rel"], de_pre(job, r, da), SR, out, later=True, quit=job._ahead.quit), r, out))


def _tempo_ready(job, da, r, SR, out):
    if job._ahead and "tempo" in job._ahead:
        done, at, ready = job._ahead.take("tempo")
        if done and at == r:
            ff.release(job.de_path, da["rel"], de_pre(job, r, da), ready)
    ff.prepare(job.de_path, da["rel"], de_pre(job, r, da), SR, out)          # schon fertig, außer das Bild fand ein anderes Tempo


def _ready_later(job, de_info, da, extra, res, SR, tmp, warns, log):
    """Geöffnetes Projekt: Tonlücken füllen und ins richtige Tempo bringen, während der Editor schon aufgeht. Wer die Spur vorher liest, wartet darauf (ff.LATER)"""
    with open(job.project_file or job._open, encoding="utf-8") as f:
        job._patched = bool(json.load(f).get("patched"))
    quiet = SimpleNamespace(part=lambda *a: lambda f, *x: None)

    def work(tell):
        with ff.settling(job._ahead.quit):
            found = []
            _patch_audio(job, de_info, [da] + extra, tmp, log, quiet, found)
            warns.extend(x for x in found if x not in warns)                # meist steht es schon in den Hinweisen des Projekts
            ff.prepare(job.de_path, da["rel"], de_pre(job, res["ratio"], da), SR, os.path.join(tmp, "tempo.flac"), quit=job._ahead.quit)
    job._ahead.start("ready", work)
    for x in [da] + extra:
        ff.LATER[ff._cache_key(job.de_path, x["rel"])] = job._ahead.jobs["ready"][0]


def _sound_soon(job, ea, da, res):
    """Tonverlauf lesen und Stimmen suchen, während der Versatz fein gemessen wird"""
    if not job._ahead:
        return

    def work(tell):
        sound = _read_sound(job, ea, da, res, tell)
        if job.dialog_check:
            job._ahead.start(f"voices {res['ratio']}", lambda _: CT.voices(*sound))
        return sound
    job._ahead.start(f"sound {res['ratio']}", work)


def _run_job(job, log, progress, dbg_lines, t_start, ask=None, review=None):
    from . import versions as VS                # erst hier: versions.py ruft für jede weitere Fassung wieder diesen Auftrag auf
    again = getattr(job, "_open", "")              # fertige Analyse eines Films, der noch nicht geschrieben ist, siehe Queue._opened
    from_project = bool(job.project_file or again)
    steady = None if from_project or job.no_cuts else getattr(job, "_steady", None)            # siehe steady.py: Das Bild läuft ohne Schnitt durch
    straight = (job.no_cuts or bool(steady)) and not from_project
    if straight and not steady:                # Bild, umgestellte Szenen und Schnittstellen spielen keine Rolle
        job.video_match = job.allow_reorder = False
    want_speech = bool(job.speech_cuts) and not from_project and not straight
    want_subs = job.subs_mode == "auto"
    want_review = bool(job.review and review) and not job.cutter              # dort wird im eigenen Schnittprogramm geprüft
    second = ["second"] if VS.listed(job) else []
    job._ask = ask
    if abs(job.shift_ms) > 2000:
        raise RuntimeError("Der Versatz der ganzen Spur darf höchstens 2000 ms betragen.")
    if from_project:
        keys = ["probe"] + second + (["subs"] if want_subs else []) + (["review"] if want_review else []) + \
            ["build"] + (["mux"] if job.mux_mkv else []) + ["verify"]
    else:
        keys = ["probe", "en", "de"] + (["vid"] if job.video_match else []) + ["offs", "fine"] + \
            ([] if straight else ["errs"]) + ["check"] + \
            (["speech"] if want_speech else []) + ["again"] + second + (["subs"] if want_subs else []) + \
            (["review"] if want_review else []) + ["build"] + (["mux"] if job.mux_mkv else []) + ["verify"]
    if job.cutter:
        keys = [k for k in keys if k not in ("build", "mux", "verify", "subs")] + ["handover"]
    elif job.grade and job.mux_mkv and job.keep_orig and not job.clip:
        keys.append("doctor")
    T = Tracker(progress, keys, {"en": f"Referenz-Spur ({RN(job)}) einlesen",
                                 "de": f"Anzupassende Spur ({AN(job)}) einlesen, Tempo prüfen"}, getattr(job, "_bar", 0.0))
    job._bar = 0.0
    T.begin("probe", "Dateien werden untersucht")
    ff.dbg(f"[Auftrag] {asdict(job) | {'deepl_key': '***' if job.deepl_key else ''}}")
    ff.dbg(f"[System] ffmpeg: {ff.FFMPEG}, soxr: {ff.has_soxr()}, CPU-Threads: {os.cpu_count()}")
    warns = []
    en_info = ff.probe(job.en_path)
    de_info = ff.probe(job.de_path)
    if SMA.is_small(en_info) or job.video_path and os.path.isfile(job.video_path) and SMA.is_small(ff.probe(job.video_path)):
        raise RuntimeError("Diese Datei hat nur ein kleines Vergleichsbild. Sie taugt als Synchronfassung, nicht als Bild des Films.")
    job._fps_hint = _fps_ratio(en_info, de_info)
    if job.en_track >= len(en_info["audio"]) or job.de_track >= len(de_info["audio"]):
        raise RuntimeError("Gewählte Tonspur existiert nicht.")
    ea = en_info["audio"][job.en_track]
    da = de_info["audio"][job.de_track]
    extra = [de_info["audio"][x] for x in job.extra_tracks
             if 0 <= x < len(de_info["audio"]) and x != job.de_track]
    if job.ts_gapfill:
        job._en_ts = "mpegts" in en_info.get("format_name", "")
        job._de_ts = "mpegts" in de_info.get("format_name", "")
        if job._en_ts or job._de_ts:
            log("TV-Aufnahme (MPEG-TS) erkannt: Lücken im Datenstrom werden anhand der Zeitstempel "
                "in der richtigen Länge aufgefüllt.")
    job._vid_ok = False
    if getattr(job, "_reading", None):
        job._reading.stop()
    job._reading = None
    job._vfp, job._own_done = None, False           # auch wenn die Analyse neu beginnt: Sonst fehlt danach das berichtigte Bild
    if job.video_match and not from_project:
        vref_info = en_info if en_info["video"] else (ff.probe(job.video_path) if job.video_path else None)
        if vref_info and vref_info["video"] and de_info["video"]:
            job._vid_ok = True
            job._vref_path, job._vref_info, job._de_info = vref_info["path"], vref_info, de_info
            job._ea_off = ea["start_time"] - en_info["start_time"] if vref_info is en_info else 0.0
            job._da_off = da["start_time"] - de_info["start_time"]
        else:
            log("Bildabgleich nicht möglich (eine der Dateien hat kein Video) – es wird nur der Ton verglichen.")
    if getattr(job, "_ahead", None):
        job._ahead.stop()
    job._ahead = None if job.gentle else AH.Ahead()
    if job._vid_ok and job._ahead:
        job._reading = _read_pictures(job)              # dauert am längsten, also zuerst
    try:
        tech = TI.compare(TI.read(job.en_path), TI.read(job.de_path), job.en_track, job.de_track)
        for n_ in tech["notes"]:
            log("Quellen: " + n_)
    except (RuntimeError, ValueError, KeyError) as e:       # nur eine Zusatzangabe für den Bericht
        ff.dbg(f"[Quellen] Vergleich nicht möglich: {e}")
        tech = None
    try:
        channel_filter(job.channel_map, da)
    except ValueError as e:
        raise RuntimeError(str(e)) from None
    pics = PIC.look_both(en_info, de_info) if job.video_match else None
    if job.azimuth and da["channels"] == 2 and getattr(job, "_skew", None) is None:
        T.update(0.2, "Tonkopf: links und rechts werden verglichen")
        job._skew = AZ.measure(job.de_path, da) or 0.0
        log(f"Schiefer Tonkopf: {'links' if job._skew > 0 else 'rechts'} lag {abs(job._skew) * 1000:.2f} ms zurück, beide Kanäle sind jetzt zeitgleich." if job._skew else
            "Schiefer Tonkopf: nichts auszugleichen (die Kanäle sind zeitgleich, oder es ist echtes Stereo).")
    log(f"Referenz ({RN(job)}): {ff.describe_audio(ea)}")
    log(f"Anzupassen ({AN(job)}): {ff.describe_audio(da)}")
    if (same := ff.twins(de_info, da["rel"])) and not extra:
        log("In derselben Sprache gibt es dort auch: " + "; ".join(ff.describe_audio(x) for x in same) + ". Klingt der fertige Film nicht gut, nimm diese.")
    for x in extra:
        log(f"Zusätzlich anzupassen: {ff.describe_audio(x)}")

    if job.dialog_check and not from_project and not getattr(job, "_lang_ok", False):
        T.update(0.4, "Gesprochene Sprache wird erkannt")
        _check_language(job, da, log, warns, ask)
        _own_language(job, ea, log, warns)

    fmt = O.resolve_format(job.fmt, da)
    spec = O.FORMATS[fmt]
    C = O.resolve_channels(job.channels, da)
    if C > spec["maxch"]:
        warns.append(f"{fmt} kann höchstens {spec['maxch']} Kanäle – es wird auf "
                     f"{O.LAYOUTS[spec['maxch']]} heruntergemischt.")
        C = spec["maxch"]
    layout = O.LAYOUTS[C]
    SR = job.sample_rate or (48000 if da["sample_rate"] >= 48000 or ea["sample_rate"] >= 48000 else 44100)
    if spec.get("srs") and SR not in spec["srs"]:
        SR = 48000 if 48000 in spec["srs"] else spec["srs"][-1]
    same = job.fmt == O.SAME_AS_GERMAN and da["codec"] in ("ac3", "eac3", "dts", "aac", "opus", "mp3")
    bitrate = job.bitrate or O.default_bitrate(fmt, C, da, same)
    log(f"Ziel: {fmt}, {layout}, {SR} Hz" + (f", {bitrate}" if bitrate else ""))
    if da["codec"] == "truehd" or "MA" in (da.get("profile") or "") or "X" in (da.get("profile") or ""):
        warns.append("Die anzupassende Quelle ist ein HD-/Objekt-Format (TrueHD/Atmos/DTS-HD/DTS:X). "
                     "Es wird als PCM verarbeitet; Atmos-/DTS:X-Objektdaten können nicht erhalten werden.")
        job._hd_note = warns[-1]
    _disk_check(job, en_info, ea["duration"] or en_info["duration"], fmt, C, SR, bitrate, log, ask, 1 + len(extra),
                ea=ea, da=da)
    stem = safe_name(job.out_name) or default_name(job.en_path, job.adj_lang, job.de_path)
    if job.film_folder and not job.clip:
        job.out_dir = LI.folder_for(job.out_dir, stem, "film")
    os.makedirs(job.out_dir, exist_ok=True)
    goal = os.path.join(job.out_dir, stem)
    for p_ in (job.en_path, job.de_path, job.video_path, *(x_ for x_, _ in VS.listed(job))):
        if p_ and any(os.path.exists(goal + e_) and os.path.samefile(p_, goal + e_) for e_ in (".mkv", ".mp4", "." + spec["ext"])):
            raise RuntimeError(f"Der Name der neuen Datei ist derselbe wie der einer Quelle ({os.path.basename(p_)}). "
                               "Bitte einen anderen Namen oder Zielordner wählen.")

    # Zwischenordner gleich zu Beginn: dort landen auch die Kopien der Tonspuren
    tmp = os.path.join(job.out_dir, f"_{stem}_tmp")
    os.makedirs(tmp, exist_ok=True)
    job._tmp = tmp
    if job._ahead and not from_project:
        job._ahead.start("ref", lambda tell: _read_ref(job, ea, tell))
    if from_project and job._ahead:
        holes = None                            # dauert, und der Editor braucht es nicht gleich: siehe _ready_later
    else:
        holes = _patch_audio(job, de_info, [da] + extra, tmp, log, T, warns)
        job._patched = bool(holes)

    # --- Analyse ---------------------------------------------------------
    if from_project:
        res, segs = load_project(job.project_file or again, job, log, warns)
        _to_samples(segs, SR)
        if job._ahead:
            _ready_later(job, de_info, da, extra, res, SR, tmp, warns, log)
        else:
            ff.prepare(job.de_path, da["rel"], de_pre(job, res["ratio"], da), SR, os.path.join(tmp, "tempo.flac"))
    else:
        job._soon = lambda r: _tempo_soon(job, da, r, SR, os.path.join(tmp, "tempo_voraus.flac"))
        res = _analyze(job, ea, da, log, T, forced_ratio=getattr(job, "_ratio", None))
        job._soon = None
        if getattr(job, "_ratio", None):
            res["tempo_name"] = f"individuell ({float(job._ratio):.6f})"
        _tempo_ready(job, da, res["ratio"], SR, os.path.join(tmp, "tempo.flac"))
        _sound_soon(job, ea, da, res)
        slope = _fine(job, ea, da, res, SR, layout, C, log, T, want_speech, want_subs)
        if straight:
            slope = _one_piece(job, res, slope)
        newr = _better_tempo(res["ratio"], slope) if job.tempo_auto else None
        if newr is not None:
            log(f"Leichte Tempoabweichung erkannt ({slope * 1e6:+.1f} ppm) – Analyse wird mit Faktor "
                f"{float(newr):.7f} wiederholt.")
            job._tempo_fixed = abs(slope) >= 150e-6
            _tempo_soon(job, da, newr, SR, os.path.join(tmp, "tempo2_voraus.flac"))
            res = _analyze(job, ea, da, log, T, forced_ratio=newr)
            res["tempo_name"] = f"individuell ({float(newr):.6f})"
            _tempo_ready(job, da, res["ratio"], SR, os.path.join(tmp, "tempo2.flac"))
            _sound_soon(job, ea, da, res)
            slope = _fine(job, ea, da, res, SR, layout, C, log, T, want_speech, want_subs)
            if straight:
                slope = _one_piece(job, res, slope)
        for p_, r_, n_ in ((job.en_path, ea["rel"], RN(job)), (job.de_path, da["rel"], AN(job))):
            if ff.read_note(p_, r_):
                warns.append(f"Quelle {n_} ({os.path.basename(p_)}): {ff.read_note(p_, r_)}.")
                log("Achtung: " + warns[-1])
        if abs(slope) > 4e-6:
            warns.append(f"Restliche Tempoabweichung von {slope * 1e6:+.1f} ppm (≈ "
                         f"{abs(slope) * res['E_dur'] * 1000:.0f} ms über den Film).")
        tell_ = T.part(0.9, 0.96, "Tonverlauf wird gelesen")
        sound = job._ahead.take(f"sound {res['ratio']}", tell_) if job._ahead else _read_sound(job, ea, da, res, tell_)
        if _pitch(job, res, sound, log, warns, ask):
            ff.AUDIO_CACHE.clear()
            job._bar = T.shown()
            return _run_job(job, log, progress, dbg_lines, t_start, ask, review)
        if holes:
            res["lost"] = _known_losses(job, res, sound, holes)
        lossy = not holes and not straight and _close_losses(job, res, sound, log, T, warns)
        drifting = straight or lossy or _follow_sound(res, sound, log, T)
        if not straight and _sawtooth(job, res, log):
            ff.AUDIO_CACHE.clear()
            job._bar = T.shown()
            return _run_job(job, log, progress, dbg_lines, t_start, ask, review)
        if not lossy and not straight:
            _detect_errors(job, ea, da, res, SR, layout, C, log, T, warns)
        T.begin("check", "Stellen werden mit dem Bild verglichen")
        if not drifting:
            _follow_picture(res, log)
            _fill_from_shots(res, sound, log)
            if _learn_framing(job, res, log):
                _fill_by_picture(res, log)
            T.update(0.15, "Stellen werden mit den Geräuschen verglichen")
            _confirm_by_sound(res, sound, log)
            _ask_neighbours(res, sound, log)
            for _ in range(3):                              # nach dem Berichtigen zeigen sich manchmal weitere Stellen
                if not _pool_sound(res, sound, log):
                    break
        if not lossy and not straight:
            _keep_sentences(res, sound, log)
        taken = False
        if job.dialog_check and not lossy and not straight and SP.whisper_available():
            try:
                taken = TA.rebuild(job, ea, res, sound, 8000, log, tmp, lambda f, t="": T.update(0.3 + 0.2 * f, t or None))
            except ff.Cancelled:
                raise
            except Exception as e:      # noqa: BLE001 – dann bleibt die bisherige Zuordnung
                ff.dbg(f"[Takes] nicht möglich: {e}")
        if not lossy and not straight and not drifting:
            if not taken:
                _edges_by_sound(res, sound, log)
            _vote_long(res, sound, log)
        res["loose"] = [] if taken or straight else _loose(res["plan"])
        for a_, _ in res["loose"]:
            warns.append(f"Bereich ab {ff.fmt_time(a_)}: Feinabgleich nicht möglich, "
                         "der Ton kann hörbar neben dem Bild liegen – bitte Dialoge prüfen.")
        base = _segments_sec(res, job.err_mode)
        if straight:
            _tell_straight(job, res, log, warns)
        else:
            T.update(0.55, "Ton und Bild werden gegengeprüft")
        if lossy:
            LS.room_tone(base, res["lost"])
        elif not taken and not straight:
            base = _prefer_de(job, res, base, log)
        if not lossy and not taken and not straight:
            base = CT.stutter(base, log)
        if job.dialog_check and not lossy and not taken and not straight and not getattr(job, "_deaf", False):
            T.update(0.7, "Eingefügte Stellen werden geprüft")
            base = CT.refill(res, base, sound, log, CK.Ctx(res).video_sim)
            v_ = res.get("voices") or CT.voices(*sound)
            if v_[0] is not None and v_[1] is not None:
                res["voices"] = v_
                base = CT.settle(base, *v_, log)
                if not CK.Ctx(res).video:
                    base = CT.through(base, *v_, log)
        checks = [] if taken or straight else CK.find_checks(job, res, base, log, AN(job), RN(job), sound)
        for c in checks:                    # Vor- und Abspann sind in einer Staffel gleich
            key, ref = ST.season_choices(job).get(c["kind"], (None, "")) if c["kind"] in ("head", "tail") else (None, "")
            if any(o["key"] == key for o in c["opts"]):
                c.update(choice=key, like=f"bei „{ref}“")
                log(f"{c['title']}: wie bei „{ref}“ entschieden.")
            elif (h_ := ST.habit(f"check:{c['kind']}")) and h_[0] != c["choice"] and any(o["key"] == h_[0] for o in c["opts"]):
                c.update(choice=h_[0], like=f"in {h_[1]} von {h_[2]} früheren Fällen")
                log(f"{c['title']}: entschieden wie in {h_[1]} von {h_[2]} früheren Fällen.")
        res["base"], res["checks"] = base, checks
        if checks:
            log(f"Prüfrunde: {len(checks)} Prüfpunkt(e) – " + ", ".join(
                f"{c['title']} ({ff.fmt_time(c['a'])})" for c in checks[:6]) + (" …" if len(checks) > 6 else ""))
        else:
            log("Prüfrunde: alles eindeutig, keine Prüfpunkte.")
        if want_speech and not lossy and not taken:
            _speech_masks(job, res, log, T, warns)
    if not from_project:
        T.begin("again", "Geräusche und Stimmen werden nachgemessen")
        if job.dialog_check:
            v_ = CT.voices(*sound)
            res["voices"] = tuple(v_) if all(x_ is not None for x_ in v_) else None
        if not (lossy or drifting or taken or straight):
            try:
                res["own"] = [(float(a_), float(b_), round(float(x_), 2)) for a_, b_, x_ in getattr(job, "_own", None) or []]
                res["avsync"] = AV.check(res, sound)
                ff.dbg(f"[Quellen synchron?] {res['avsync']}")
            except (ValueError, IndexError, FloatingPointError) as e:
                ff.dbg(f"[Quellen synchron?] nicht messbar: {e}")
        res["sound8"] = sound if not tv_mode(job) and job.detect_errors and not res.get("takes") else None
        segs, dyn = build_segments(job, res, SR, log)
        segs = _no_small(job, res, segs, SR, log)
        if not (lossy or taken or straight):
            try:
                res["pace"] = PC.suspect(job, segs, res["E_dur"], log)
            except (ValueError, IndexError, FloatingPointError) as e:
                ff.dbg(f"[Tempo am Bild] nicht messbar: {e}")
        if not (lossy or taken or straight):
            try:
                before_ = segs
                segs, moved_ = RM.run(segs, sound, res["E_dur"], res["G_dur"], log)
                if job.dialog_check:
                    segs, moved_ = RM.take_back(before_, segs, moved_, sound, res.get("voices"), log)
                    T.update(0.3, "Versetzter Dialog wird gesucht")
                    segs, more_ = RM.by_dialog(segs, sound, res.get("voices"), res["E_dur"], res["G_dur"], log)
                    moved_ = sorted([*moved_, *more_])
                if job._vid_ok:
                    segs, seen_ = PM.run(segs, res, sound, log)
                    moved_ = sorted([*[tuple(z_[:2]) for z_ in moved_], *[(z_["a"], z_["b"]) for z_ in seen_]])
                T.update(0.45, "Weitere Originalspuren werden verglichen")
                segs, more_ = RM.settle(segs, sound, res.get("voices"), res["E_dur"], res["G_dur"], _witnesses(job), log)
                moved_ = sorted([*[tuple(z_[:2]) for z_ in moved_], *[tuple(z_[:2]) for z_ in more_]])
                if moved_ and res.get("voices") and not (res.get("lost") or {}).get("traced"):
                    segs = [dict(s_) for s_ in segs]
                    n_ = CT.whole_words(segs, res["voices"][1])             # beim Umlegen entstehen neue Schnitte, auch sie gehören in eine Sprechpause
                    ff.dbg(f"[Wort] nach dem Nachmessen {n_} Schnitt(e) in eine Sprechpause verlegt")
                res["remeasured"] = [[round(float(z_[0]), 2), round(float(z_[1]), 2)] for z_ in moved_]
                segs = _to_samples(segs, SR)
            except (ValueError, IndexError, FloatingPointError) as e:       # eine Zugabe: Dann gilt die bisherige Schnittliste
                ff.dbg(f"[Nachmessung] nicht möglich: {e}")
        if not (lossy or taken or straight or holes) and job.dialog_check and job._vid_ok and not getattr(job, "_own", None) and not getattr(job, "_steady", None):
            T.update(0.5, "Der Tonverlauf wird mit dem Bild verglichen")
            found_ = SY.find(res, segs, sound)
            if found_:
                log(f"Das Bild läuft in beiden Fassungen ohne Schnitt durch, die Musik der Fassung {AN(job)} ist nur anders angelegt. Die Analyse beginnt neu, ohne Schnitte und mit Tempofaktor {float(found_['ratio']):.6f}. "
                    f"Versetzter Dialog: {found_['now']} statt {found_['was']} s.")
                job._steady, job._ratio, job._tempo_fixed = found_, found_["ratio"], True
                ff.AUDIO_CACHE.clear()
                job._bar = T.shown()
                return _run_job(job, log, progress, dbg_lines, t_start, ask, review)
        res["smooth"] = not (lossy or taken or straight or drifting)            # sonst ist jede Stufe gewollt
        segs = _smooth(segs, SR, log) if res["smooth"] else segs
        segs = no_double(job, res, segs, SR, log)
        if job.carry:
            segs, n_ = RF.carry(job.carry, segs, res["G_dur"])
            segs = _to_samples(segs, SR)
            log(f"{n_} eigene Änderung(en) aus der früheren Fassung übernommen.")
        res.pop("sound8", None)
    else:                     # Projekt: gespeicherte Schnittliste unverändert übernehmen
        dyn = []
    if job.shift_ms:
        segs = _to_samples(shifted(segs, job.shift_ms), SR)
        log(f"Ganze Spur um {abs(job.shift_ms):.0f} ms {'später' if job.shift_ms > 0 else 'früher'} gelegt.")
    if job.cut_out:
        res["own_gone"] = CO.clean([*(res.get("own_gone") or []), *map(list, job.cut_out)], res["E_dur"])
    if not from_project:
        T.update(0.65, "Dialoge werden geprüft")
    control = _control(job, ea, da, res, None if from_project else sound, T, log) if job.dialog_check else None
    if control is None and want_review:         # ohne geprüfte Dialoge braucht der Editor trotzdem den Ton für seine Zeitleiste
        control = _only_sound(job, ea, da, res, None if from_project else sound)
    if not from_project:
        if job._ahead and not job.clip:
            job._ahead.start("keep", lambda tell, s=sound: keep_sound(job, ea, da, res, s))
        del sound
    if control:
        control(segs)
        try:
            _by_meaning(job, res, segs, getattr(control, "sound", None), getattr(control, "voices", None), log, T)
        except ff.Cancelled:
            raise
        except Exception as e:      # noqa: BLE001 – eine Zusatzkontrolle darf den Auftrag nicht scheitern lassen
            ff.dbg(f"[Bedeutung] Prüfung nicht möglich: {e}")
        _evidence(job, res, segs, control, T, log)
        if job.follow_picture and res.get("apart"):
            way = APA.moves(res["apart"], segs, [(0.0, res["E_dur"])], "picture")
            for a_, b_, by_ in way:
                segs = ED.slip(segs, a_, b_, by_, res["G_dur"])
            segs = _to_samples(segs, SR)
            log(f"Nach dem Bild gerichtet: {len(way)} Stelle(n).")

    def ins_list():
        return [s_ for s_ in segs if s_["src"] == "en" and not s_.get("glitch") and not s_.get("alt")]

    # --- Plausibilität ------------------------------------------------------
    share = sum(s_["b"] - s_["a"] for s_ in ins_list()) / max(1.0, res["E_dur"])
    mf = res.get("match_frac", 1.0)
    ff.dbg(f"[Prüfung] Anteil Referenz-Ton {share * 100:.1f} %, zugeordnete Abschnitte {mf * 100:.0f} %")
    if not from_project:       # bei Projekten steht der Hinweis schon in den übernommenen Hinweisen
        res["different"] = CK.very_different(job, res, segs, en_info, de_info)
        if getattr(job, "_vid_ok", False) and any("Bildformat" in x for x in res["different"]):
            try:
                res["stretched"] = AP.look(getattr(job, "_vref_info", en_info), de_info, segs, res["ratio"], getattr(job, "_ea_off", 0.0), getattr(job, "_da_off", 0.0))
            except (RuntimeError, OSError, ValueError) as e:       # nur ein Hinweis
                ff.dbg(f"[Bildformat] nicht vergleichbar: {e}")
            if (res.get("stretched") or {}).get("stretched"):
                res["different"] = [x for x in res["different"] if "Bildformat" not in x]
        res["alien"] = CK.other_takes(res, segs)
    if res.get("alien") and not from_project:
        msg_a = (f"Die beiden Fassungen zeigen offenbar verschiedene Aufnahmen: Nur an {res['alien']['same'] * 100:.0f} % der Stellen bewegt sich dasselbe im Bild, und gemeinsame Geräusche gibt es kaum. "
                 "Der Film wurde vermutlich in zwei Fassungen gedreht oder völlig neu geschnitten. Der Ton passt dann nie richtig zu den Lippen.")
        warns.append(msg_a)
        log("Achtung: " + msg_a)
        if ask is not None and not ask(msg_a + "\n\nTrotzdem fortfahren?"):
            raise ff.Cancelled()
    if res.get("different") and not from_project:
        msg_d = ("Die beiden Fassungen sind sehr verschieden: " + ", ".join(res["different"]) +
                 ". Bitte die markierten Stellen besonders genau prüfen.")
        warns.append(msg_d)
        log("Achtung: " + msg_d)
    if (share > 0.2 or mf < 0.5) and not res.get("takes") and not res.get("alien"):          # dort ist der Film an den Sätzen bestätigt
        res["plaus"] = True
        msg = (f"{ff.fmt_time(share * res['E_dur'], ms=False)} des Films ({share * 100:.0f} %) bleiben im Original ({RN(job)}).\n"
               "Es ist derselbe Film, aber so viele Szenen sind anders geschnitten oder ließen sich nicht sicher zuordnen.") if getattr(job, "_same_film", False) else \
              (f"Auffällig: {share * 100:.0f} % der neuen Spur wären Ton der Referenz ({RN(job)}), "
               f"nur {mf * 100:.0f} % der Abschnitte wurden in der anzupassenden Spur gefunden.\n"
               "Vielleicht ist die falsche Datei, Folge oder Tonspur gewählt.")
        warns.append(msg.replace("\n", " "))
        log("Achtung: " + msg.replace("\n", " "))
        if ask is not None and not ask(msg + "\n\nTrotzdem fortfahren?"):
            raise ff.Cancelled()

    # --- Ausgabe vorbereiten --------------------------------------------
    video_info = None
    if job.mux_mkv:
        vp = job.video_path or job.en_path
        video_info = en_info if vp == job.en_path else ff.probe(vp)
        if not video_info["video"]:
            warns.append("Die Videoquelle enthält kein Video – es wird nur die Tonspur ausgegeben.")
            video_info = None
    if video_info is not None and video_info["path"] == job.en_path:
        eng_off = ea["start_time"] - video_info["start_time"]
    else:
        eng_off = 0.0

    if video_info is not None and job.aspect:
        video_info["aspect"] = job.aspect
        log(f"Bildformat: Der fertige Film bekommt {job.aspect}, das Bild wird dafür nicht neu kodiert.")

    more = VS.listed(job)
    second = [x for x in (VS.fetch(job, res, C, SR, tmp, log, T, warns, p_, t_, n_, len(more)) for n_, (p_, t_) in enumerate(more, 1)) if x]
    for n_, x_ in enumerate(second, 1):
        x_["n"] = n_

    # --- Prüfen vor dem Schreiben ------------------------------------------
    if want_review:
        T.begin("review", "Übergänge werden für die Kontrolle vorbereitet")
        if getattr(control, "sound", None):                 # Hörproben kommen in voller Güte aus den Dateien, als Notnagel genügt der grobe Ton
            res["mono8"] = control.sound
        else:
            _fetch_boundary_audio(job, ea, da, res, segs, SR, layout, C, T)
        T.update(1.0, "Warte auf Bestätigung in der Kontrolle")
        state = dict(dyn=dyn)

        def rebuild():
            sg, dy = build_segments(job, res, SR, lambda m: None)
            sg = _no_small(job, res, sg, SR, lambda m: None)
            sg = _smooth(sg, SR, lambda m: None) if res.get("smooth") else sg
            sg = no_double(job, res, sg, SR, lambda m: None)
            state["dyn"] = dy
            return _to_samples(shifted(sg, job.shift_ms), SR)
        col, why = CK.traffic_light(res, segs, res.get("checks", []), _control_words(res))
        res["picture"] = PIC.job_findings(job, pics, en_info, de_info, segs, res["ratio"], (ea["start_time"] - en_info["start_time"], da["start_time"] - de_info["start_time"]))
        edited = review(dict(job=job, res=res, segs=segs, rn=RN(job), an=AN(job), SR=SR,
                             checks=res.get("checks", []), rebuild=rebuild if res.get("base") is not None else None,
                             frames=_frame_info(job, ea, da, en_info, de_info, res),
                             chapters=[[round(c["start"] - (ea["start_time"] if c["start"] > ea["start_time"] else 0.0), 1), c["title"]] for c in en_info["chapters"]],
                             ampel=(col, why), different=res.get("different") or [],
                             edit_mode=bool(res.get("edit_mode")),
                             ea=ea, da=da, tmp=tmp, control=control, second=bool(second),
                             video=dict(path=job.en_path if en_info["video"] else None,
                                        off=ea["start_time"] - en_info["start_time"])))
        if edited is None:
            raise ff.Cancelled()
        dyn = state["dyn"]
        try:                                  # Lern-Daten (nur lokal): Vorschlag gegen Ergebnis, nur Zahlen
            LR.save_record(LR.build_record(job, res, segs, edited, res.get("checks")))
        except Exception as e:      # noqa: BLE001
            ff.dbg(f"[Lernen] Datensatz nicht gespeichert: {e}")
        segs = _to_samples(fix_edited(edited, res, job), SR)
        if control:
            control(segs)
        ff.dbg("[Prüfung] Schnittliste nach Kontrolle übernommen: " +
               ", ".join(f"{s_['src']} {s_['a']:.3f}-{s_['b']:.3f}" for s_ in segs))
    if control and want_review:
        _evidence(job, res, segs, control, T)
    control = None                       # gibt den Ton im Speicher frei
    first_segs = segs
    for x_ in second:
        segs = VS.splice(job, da, res, segs, x_, SR, log, T, ask if want_review else None)
    inserts = ins_list()
    log(f"{len(inserts)} Stelle(n) mit Ton der Referenz ({RN(job)}), insgesamt "
        f"{sum((s_['n1'] - s_['n0']) for s_ in inserts) / SR:.1f} s.")
    for s_ in inserts:
        log(f"  {RN(job)} {ff.fmt_time(s_['a'])} – {ff.fmt_time(s_['b'])} "
            f"({(s_['n1'] - s_['n0']) / SR:.3f} s, Pegel {s_['gain']:+.1f} dB)" +
            next((" – " + w_["why"] for w_ in res.get("why") or [] if abs(w_["a"] - s_["a"]) < 0.05), ""))
    for x_ in res.get("dialog") or []:
        warns.append(f"{ff.fmt_time(x_['a'], ms=False)}–{ff.fmt_time(x_['b'], ms=False)}: {CT.text(x_, AN(job))} – bitte ansehen.")
    for a_, b_ in res.get("silent") or []:
        warns.append(f"{ff.fmt_time(a_, ms=False)}–{ff.fmt_time(b_, ms=False)}: Im Original wird hier gesprochen, in der neuen "
                     "Spur nicht – bitte anhören.")
    if res.get("vE") is not None and res.get("vG") is not None and getattr(job, "_vfp", None):
        try:
            from . import longcut as LC
            res["absent"] = LC.absent(segs, CK.unused_de(segs, res["G_dur"], LC.WHOLE), *job._vfp, res["vE"], res["vG"], res["E_dur"], res["G_dur"])
        except ff.Cancelled:
            raise
        except Exception as e:      # noqa: BLE001 – nur ein zusätzlicher Hinweis
            ff.dbg(f"[Szenen] Vergleich nicht möglich: {e}")
    if job.save_project and (not job.project_file or want_review):          # im Editor kann sich auch an einem geöffneten Projekt etwas geändert haben. Der Stand davor bleibt gesichert
        try:
            job._guard = BT.watch(job, stem)
            pj = PF.place(os.path.join(job.out_dir, stem), PF.END)
            res["older"] = PN.keep(PF.beside(os.path.join(job.out_dir, stem)))
            res["turned"] = _turned(job, res, segs)
            save_project(pj, job, res, shifted(first_segs, -job.shift_ms), warns)     # der Versatz gilt nur für diese Ausgabe
            PF.written(pj)
            log(f"Analyse gespeichert: {os.path.basename(pj)} (über „Projekt laden“ wiederverwendbar)")
        except Exception as e:
            ff.dbg(f"[Projekt] Speichern fehlgeschlagen: {e}")

    if job.cutter:
        return _hand_over(job, res, segs, first_segs, second, from_project, stem, tmp, warns, T, log, SR)

    # --- Untertitel -----------------------------------------------------------
    image_subs = []
    sub_sets = []   # [(cues in Zeit der Referenz-Spur, sprache3, titel, forced)]
    if job.subs_mode != "none" and inserts:
        try:
            if job.subs_mode == "auto":
                _fetch_insert_audio(job, ea, res, segs, SR, layout, C, T)
                for lang, cues in _auto_subs(job, res, segs, log, T, warns).items():
                    if cues:
                        sub_sets.append((cues, TR.BY_CODE[lang][2],
                                         f"Forced – {TR.lang_name(lang)} (automatisch)", True))
            else:
                if job.subs_mode == "track":
                    src = video_info or (ff.probe(job.video_path) if job.video_path else en_info)
                    sinfo = src["subs"][job.subs_track]
                    sub_lang = sinfo["lang"] if sinfo["lang"] != "und" else TR.iso3(job.adj_lang)
                    cues = O.extract_sub_track(src["path"], job.subs_track, tmp)
                else:
                    sub_lang = TR.iso3(job.adj_lang)
                    cues = O.parse_srt(O.read_text_file(job.subs_file))
                fc = O.forced_cues(cues, [(s_["a"], s_["b"]) for s_ in inserts], eng_off)
                if fc:
                    sub_sets.append((fc, sub_lang, f"Forced (Stellen in {RN(job)})", True))
                else:
                    warns.append("Für die eingefügten Stellen wurden keine passenden Untertitel gefunden.")
        except ff.Cancelled:
            raise
        except Exception as e:
            warns.append(f"Untertitel konnten nicht erstellt werden: {e}")
    own_ = OSU.clean(res.get("own_subs"), res["E_dur"])
    if own_ and OSU.cues(own_):                     # im Editor bearbeitet: Sie treten an die Stelle der automatischen in dieser Sprache
        lang_ = own_["lang"] or job.adj_lang
        l3_ = TR.iso3(lang_)
        if own_["only"]:
            sub_sets = [x for x in sub_sets if not (x[3] is True and x[1] == l3_)]
        sub_sets.append((OSU.cues(own_), l3_, f"{'Forced – ' if own_['only'] else ''}{TR.lang_name(lang_)} (bearbeitet)", own_["only"]))
    def read_images(path, rel, lang):
        T.update(0.0, "Bild-Untertitel werden in Text umgewandelt")
        got = OC.cues(path, rel, lang, lambda f, t="": T.update(f, t or None))
        log(OC.told(got) + " Sie kommen als Textspur dazu.")
        return got["cues"]
    for n, item in enumerate(AS.listed(job)):
        try:
            T.update(0.0, "Untertitel werden angepasst")
            a_, b_, w_ = AS.carry(job, item, n, de_info, segs, res["ratio"], da["start_time"] - de_info["start_time"], (res.get("voices") or (None, None))[1], tmp, log, f"{AN(job)} (angepasst)", bool(video_info), read_images if job.subs_text else None)
            sub_sets += a_
            image_subs += b_
            warns += w_
        except ff.Cancelled:
            raise
        except Exception as e:      # noqa: BLE001 – ohne diese Untertitel wird der Film trotzdem fertig
            warns.append(f"Untertitel „{os.path.basename(item[0]) or AN(job)}“ konnten nicht übertragen werden: {str(e).splitlines()[0]}")
    if job.dub_subs and not AS.listed(job) and not job.clip:
        try:
            T.update(0.0, "Der Dialog wird mitgeschrieben")
            said = TS.write(job.de_path, da["rel"], job.adj_lang, job.whisper_model, log, lambda f: T.update(f, f"Der Dialog wird mitgeschrieben ({f * 100:.0f} %)"))
            mc = map_adj_cues(said, segs, res["ratio"], 0.0)
            if mc:
                sub_sets.append((mc, TR.iso3(job.adj_lang), f"{AN(job)} (automatisch)", False))
                log(f"Untertitel aus der Synchronspur: {len(mc)} Zeilen, von der Spracherkennung und mit Hörfehlern.")
        except ff.Cancelled:
            raise
        except Exception as e:      # noqa: BLE001 – eine Zugabe
            warns.append(f"Untertitel aus der Synchronspur gingen nicht: {str(e).splitlines()[0]}")
    if getattr(job, "_only_subs", None):            # subsmove.py: Gebraucht werden nur die Untertitel, kein Ton
        job._only_subs(sub_sets, image_subs, eng_off)
        return dict(output="", warnings=warns, segments=segs, res=res, SR=SR)
    sub_files = []
    for n, (cues, lang3, title, forced) in enumerate(sub_sets):
        if video_info:
            pth = os.path.join(tmp, f"subs_{n}.{'ass' if SDS.is_styled(cues) else 'srt'}")
            (SDS.write if SDS.is_styled(cues) else O.write_srt)(cues, pth)
        else:
            pth = os.path.join(tmp, f"{stem}.{'sdh.' if forced == 'sdh' else 'forced.' if forced else ''}{lang3}.srt")
            if any(pth == x[0] for x in sub_files):
                pth = pth[:-4] + f".{n + 1}.srt"
            if SDS.is_styled(cues):
                pth = pth[:-4] + ".ass"
                SDS.write(cues, pth, eng_off)
            else:
                O.write_srt([(a + eng_off, b + eng_off, t) for a, b, t in cues], pth)
        sub_files.append((pth, lang3, title, forced))
        log(f"Untertitel „{title}“: {len(cues)} Zeilen.")
    sub_files += image_subs
    fonts = list(dict.fromkeys(c[0][2].sheet.fonts for c, *_ in sub_sets if SDS.is_styled(c) and c[0][2].sheet.fonts))
    if fonts and video_info:
        video_info["fonts"] = fonts                 # die Schriften gestalteter Untertitel kommen mit in den Film
    n_forced = sum(len(c) for c, _, _, f in sub_sets if f in (True, "forced"))

    # Alles entsteht im Zwischenordner und kommt erst nach der Kontrolle an seinen Platz: Ein Abbruch lässt so weder
    # Unfertiges zurück noch beschädigt er eine Datei, die es unter diesem Namen schon gibt
    prev_dir = os.path.join(tmp, "Hoerproben") if job.previews else None

    # --- Zusammenbau ------------------------------------------------------
    T.begin("build", "Encoder wird geprüft")
    delay = calibrate_delay(fmt, C, SR, bitrate, tmp, video_info is not None)
    if delay:
        log(f"Encoder-Verzögerung {delay} Samples ({delay / SR * 1000:.2f} ms) wird ausgeglichen.")
    total_s = segs[-1]["n1"] / SR
    tracks = [(da, track_title(job), TR.iso3(job.adj_lang))]
    for n, x in enumerate(extra, 2):
        tracks.append((x, (x.get("title") or f"{AN(job)} #{n}") + " (angepasst)",
                       x["lang"] if x["lang"] != "und" else TR.iso3(job.adj_lang)))
    audio_files = []
    prev_files = []
    norm = O.dialnorm(job.en_path, ea["rel"], ea["codec"])          # dieselbe Angabe wie die Referenz: Der Verstärker behandelt dann beide gleich
    if norm and spec["codec"] in ("ac3", "eac3"):
        ff.dbg(f"[Dialnorm] Referenz und neue Spur: {norm} dB")
    n_out = 0
    alt = [x_["path"] for x_ in second]
    if job.declip:
        for ti, (dx, *_) in enumerate(tracks):
            o_ = os.path.join(tmp, f"entzerrt_{ti}.mka")
            s_ = RS.declip(job.de_path, dx["rel"], dx, o_, [TS_FIX] if job._de_ts else ff.gap_filter(job.de_path, dx["rel"]),
                           lambda f: T.update(0.0, f"Übersteuerte Spitzen werden rekonstruiert ({f * 100:.0f} %)"))
            _use_copy(job.de_path, dx["rel"], o_)
            log(f"Übersteuerung der Fassung {AN(job)}: " + (f"abgeschnittene Spitzen an Stellen von zusammen {s_:.0f} s rekonstruiert." if s_ else "keine gefunden."))
    clean_ = {dx["rel"] for dx, *_ in tracks} if job.declip else set()      # diese Spuren liegen schon als fertige Kopie ohne Lücken vor
    fixes = {k for k in ("hum", "clicks", "balance") if getattr(job, "fix_" + k)}
    if fixes:
        for ti, (dx, *_) in enumerate(tracks):
            pre_ = () if dx["rel"] in clean_ else tuple([TS_FIX] if job._de_ts else ff.gap_filter(job.de_path, dx["rel"]))
            T.update(0.0, "Fehler der Tonspur werden gemessen")
            flt, told = SX.plan(job.de_path, dx["rel"], dx, fixes | ({"whistle"} if "hum" in fixes else set()), pre_)
            if flt:
                o_ = os.path.join(tmp, f"berichtigt_{ti}.flac")
                SX.apply(job.de_path, dx["rel"], dx, flt, o_, pre_, lambda f: T.update(0.0, f"Fehler der Tonspur werden berichtigt ({f * 100:.0f} %)"))
                _use_copy(job.de_path, dx["rel"], o_)
                clean_.add(dx["rel"])
            log(f"Ton der Fassung {AN(job)}: " + ", ".join(told) + ".")
    if job.restore:
        for ti, (dx, *_) in enumerate(tracks):
            o_ = os.path.join(tmp, f"aufgefrischt_{ti}.flac")
            RS.clean(job.de_path, dx["rel"], dx, o_, job.restore, () if dx["rel"] in clean_ else [TS_FIX] if job._de_ts else ff.gap_filter(job.de_path, dx["rel"]),
                     lambda f, ti=ti: T.update(0.45 * (ti + f) / len(tracks), "Alter Ton wird aufgefrischt"))
            _use_copy(job.de_path, dx["rel"], o_)
        log(f"Ton der Fassung {AN(job)} aufgefrischt (" + ("vorsichtig" if job.restore == "light" else "kräftig") +
            "): Rauschen, Brummen und Knackser gemindert.")
    b0 = 0.45 if job.restore else 0.0
    leads = {}
    for ti, (dx, title, lang3) in enumerate(tracks):
        # Weitere Spuren gibt es in der zweiten Fassung nicht. Sonst gilt für sie alles, was für die erste gilt, auch eigene Stücke aus dem Editor
        sg_x = segs if ti == 0 else _own_cuts(job, da, dx, first_segs, res, SR, ti + 1, log, T)
        d_copy = _copy_offset(job, dx, sg_x, res, SR) if video_info and not holes and not DY.points(res) and not res.get("own_clips") else None
        if d_copy is not None:
            out_x = os.path.join(tmp, f"{stem}.kopie{ti + 1}.{dx['codec']}")
            T.update(b0 + (1 - b0) * ti / len(tracks), "Tonspur wird unverändert übernommen")
            lead = O.copy_packets(job.de_path, dx["rel"], dx["codec"], d_copy, res["E_dur"], eng_off, out_x)
            if lead is not None:
                leads[ti] = lead
                audio_files.append((out_x, lang3, title))
                if ti == 0:
                    warns[:] = [w_ for w_ in warns if w_ != getattr(job, "_hd_note", None)]          # unverändert übernommen bleibt auch Atmos
                    n_out = segs[-1]["n1"]
                    res["copied"] = True
                log((f"Spur {ti + 1}: " if len(tracks) > 1 else "") + f"Nichts zu schneiden: Der Ton wird unverändert übernommen, ohne Neukodieren (Versatz {d_copy:+.3f} s).")
                continue
        Cx = C if ti == 0 or job.channels != "auto" else min(spec["maxch"], O.resolve_channels("auto", dx))
        layx = O.LAYOUTS[Cx]
        brx = bitrate if Cx == C else (job.bitrate or O.default_bitrate(fmt, Cx, dx, same))
        dl = delay if Cx == C else calibrate_delay(fmt, Cx, SR, brx, tmp, video_info is not None)
        out_x = os.path.join(tmp,
                             f"{stem}.{spec['ext']}" if ti == 0 else f"{stem}.spur{ti + 1}.{spec['ext']}")
        wcmd = O.writer_cmd(fmt, Cx, SR, brx, out_x, lang=lang3, title=title, norm=norm)
        a_, b_ = b0 + (1 - b0) * ti / len(tracks), b0 + (1 - b0) * (ti + 1) / len(tracks)
        up, curve = 0.0, None
        if job.boost or job.dynamics or job.declip:
            mid = a_ + (b_ - a_) * 0.35
            lp = _level_plan(job, ea, dx, res, sg_x, SR, layx, Cx,
                                 lambda f, a_=a_, mid=mid: T.update(a_ + (mid - a_) * f, "Pegel der neuen Spur wird gemessen"),
                                 alt, ti == 0)
            up, peak, aim, have, curve = (lp[k] for k in ("up", "peak", "aim", "have", "curve"))
            a_ = mid
            which = f"Spur {ti + 1}: " if len(tracks) > 1 else ""
            if aim is not None and have is not None:
                log(f"{which}Lautheit {have:.1f} → {lp['after']:.1f} LUFS (Ziel {aim:.1f}), Änderung {up:+.1f} dB.")
                if aim - lp["after"] > 1.0:
                    warns.append(f"{which}Das Lautheitsziel von {aim:.1f} LUFS geht nicht ohne hörbares Übersteuern. Die neue Spur hat {lp['after']:.1f} LUFS.")
            elif up:
                log(f"{which}Neue Spur um {up:+.1f} dB geändert (höchster Pegel {peak:.1f} → {min(BOOST_PEAK if curve else 0.0, peak + up):.1f} dB).")
            elif job.boost:
                log(f"{which}Lautstärke bleibt: Die neue Spur ist schon voll ausgesteuert (höchster Pegel {peak:.1f} dB).")
            if job.dynamics and ti == 0:
                log(f"{which}Leise Dialoge: {lp['lifted']} Äußerungen angehoben." if lp["lifted"] else f"{which}Leise Dialoge: nichts anzuheben, alle Stimmen sind ähnlich laut.")
                res["lifted"] = lp["lifted"]
            if lp["cut"] >= 0.5:
                log(f"{which}Einzelne Spitzen um bis zu {lp['cut']:.1f} dB begrenzt, damit nichts übersteuert.")
            if lp["cut"] > DY.LIMIT_MAX + 2 and job.boost != "max":         # dort betrifft es nur laute Logos am Anfang und Ende
                warns.append(f"{which}Laute Stellen wurden um bis zu {lp['cut']:.0f} dB begrenzt, damit nichts übersteuert." if up < 0.5 else
                             f"{which}Die Anhebung um {up:.1f} dB übersteuert laute Stellen, sie wurden um bis zu {lp['cut']:.0f} dB begrenzt. Ohne "
                             f"Begrenzen gehen höchstens {max(0.0, BOOST_PEAK - peak):.1f} dB.")

        def prog_build(f, a_=a_, b_=b_, ti=ti):
            T.update(a_ + (b_ - a_) * f, (f"Spur {ti + 1}/{len(tracks)}: " if len(tracks) > 1 else "") +
                     f"{ff.fmt_time(f * total_s, ms=False)} von {ff.fmt_time(total_s, ms=False)} geschrieben")
        tones = _tones(job, ea, dx, res, sg_x, SR, layx, Cx, alt)
        if tones and ti == 0:
            res["tone"] = "; ".join(("Stücke aus der zweiten Fassung: " if k == "alt1" else f"Stücke aus der {int(k[3:]) + 1}. Fassung: " if k.startswith("alt") else f"Fassung {AN(job)} aufgehellt: " if k == "de" else f"Stücke aus {RN(job)}: ") + t.text() for k, t in tones.items())
            log("Eingesetzte Stücke im Klang angeglichen. " + res["tone"] + ".")
        if DY.points(res):
            curve = DY.Drawn(DY.points(res), SR, job.shift_ms / 1000, curve)
        nx, pf = _assemble(job, ea, dx, res, sg_x, SR, layx, Cx, wcmd, prev_dir if ti == 0 else None,
                           prog_build, dl, up, alt, tones, curve, _air(job, ea, dx, res, sg_x, SR, layx, log) if ti == 0 else None,
                           _own(job, ea, dx, res, SR, layx, Cx))
        if ti == 0:
            n_out, prev_files = nx, pf
        audio_files.append((out_x, lang3, title))
    if (job.restore or job.declip or job.dynamics or fixes or res.get("better")) and not job.clip:
        try:                                      # was hat die Bearbeitung gebracht?
            with ThreadPoolExecutor(2) as ex:
                w_ = [ex.submit(lambda p_, r_: QL.judge(QL.measure(p_, r_)), p_, r_) for p_, r_ in ((job.de_path, da["rel"]), (audio_files[0][0], 0))]
                res["grades"] = [x_.result()["points"] for x_ in w_]
            log(f"Klangnote: vorher {res['grades'][0]}, nachher {res['grades'][1]} von 100.")
        except ff.Cancelled:
            raise
        except Exception as e:      # noqa: BLE001
            ff.dbg(f"[Klangnote] {e}")
    log(f"Länge neue Spur: {ff.fmt_time(n_out / SR)} (Referenz: {ff.fmt_time(res['E_dur'])})")
    def both_loud(tell=None, new_=audio_files[0][0]):
        with ThreadPoolExecutor(2) as ex:
            fs = ex.submit(track_loudness, new_, 0), ex.submit(track_loudness, job.en_path, ea["rel"], en_pre(job))
            return dict(new=fs[0].result(), ref=fs[1].result())

    def loud_told(loud, at_):
        """Lautheit beider Spuren. at_: Stelle in den Hinweisen"""
        res["loud"] = loud
        if None in loud.values():
            return
        gap = loud["new"] - loud["ref"]
        log(f"Lautheit: neue Spur {loud['new']:.1f} LUFS, Referenz {loud['ref']:.1f} LUFS.")
        if abs(gap) >= 4 and not job.boost:
            warns.insert(at_, f"Die neue Spur ist {abs(gap):.0f} dB {'lauter' if gap > 0 else 'leiser'} als der Originalton. Mit der Einstellung "
                         "„So laut wie der Originalton“ gleicht DubSplice das an.")
    loud_at = len(warns)
    if job._ahead:
        job._ahead.start("loud", both_loud)             # läuft, während die MKV entsteht
    else:
        loud_told(both_loud(), loud_at)

    # --- Kapitel + MKV -----------------------------------------------------
    final, plan = audio_files[0][0], None
    if video_info:
        T.begin("mux", "Video, Ton und Untertitel werden zusammengefügt")
        plan = O.plan_tracks(video_info, audio_files, sub_files, job.keep_orig, job.default_audio,
                             orig_names(job, video_info["audio"]), job.tracks)
        if job.keep_langs and not job.tracks:
            plan, gone = O.only_langs(plan, video_info, job.keep_langs)
            if gone:
                log(f"Nur gewünschte Sprachen behalten: {gone} Spur(en) der Referenz weggelassen.")
        if job.no_default:
            plan = O.without_default(plan)
        if gone := sorted({s["lang"] for s in video_info["subs"] if s["codec"] in O.NOT_IN_MKV}) if job.keep_orig else []:
            warns.append("Der Videotext der Aufnahme kommt nicht mit in den Film, MKV kann ihn nicht speichern (" + ", ".join(TR.lang_name(TR.lang_from_tag(x)) if TR.lang_from_tag(x) else x for x in gone) + ").")
        if job.tracks:
            log(f"Spuren nach Auswahl: {len(plan[0])} Ton, {len(plan[1])} Untertitel.")
        chap = None
        moved = SS.move_chapters([dict(c, start=c["start"] - de_info["start_time"]) for c in de_info["chapters"]], segs, res["ratio"], da["start_time"] - de_info["start_time"]) \
            if job.chapters and len(de_info["chapters"]) > 1 else []
        own = [c["start"] - video_info["start_time"] for c in video_info["chapters"]]
        if moved and len(own) > 1:
            log(f"Kapitel verglichen: {SS.same_chapters([t_ + eng_off for t_, _ in moved], own)} von {len(moved)} der Fassung {AN(job)} gibt es auch in der Referenz. Es gelten die der Referenz.")
        elif moved:
            log(f"Kapitel: Die Referenz hat keine, {len(moved)} werden aus der Fassung {AN(job)} übernommen.")
        made = []
        if job.chapters and len(own) <= 1 and not moved and not job.clip and getattr(job, "_vfp", None) and job._vfp[0] and res["E_dur"] > 1800:
            made = VID.chapters(VID.VideoTrack(job._vfp[0], getattr(job, "_ea_off", 0.0), 1), res.get("envE"), ENV_HZ, res["E_dur"])
            if len(made) > 1:
                log(f"Die Quellen haben keine Kapitel: {len(made)} an Szenenwechseln gesetzt.")
            else:
                made = []
        if res.get("own_chapters"):
            made = []
        # Hat der Film Kapitel, kommen sie unverändert mit. Was wo eingesetzt ist, steht im Schnittbericht und gehört nicht in die Kapitel
        if moved and len(own) <= 1 or made or res.get("own_chapters"):
            chs = []
            if len(own) <= 1 and moved:
                chs = [(t_ + eng_off, n_ or f"Kapitel {i + 1}") for i, (t_, n_) in enumerate(moved)]
            if made:
                chs = [(t_ + (eng_off if t_ else 0.0), f"Kapitel {i + 1}") for i, t_ in enumerate(made)]
            if res.get("own_chapters"):
                chs = [(t_ + (eng_off if t_ else 0.0), n_) for t_, n_ in res["own_chapters"]]
                log(f"Kapitel: {len(chs)} nach deinen Angaben.")
            chap = os.path.join(tmp, "chapters.txt")
            O.write_chapters(chap, chs, video_info["duration"])
        final = os.path.join(tmp, "fertig", f"{stem}.mkv")
        os.makedirs(os.path.dirname(final), exist_ok=True)
        meta = dict(job.mkv_ids or ())
        if job.mkv_title.strip():
            meta["title"] = job.mkv_title.strip()
        plan = _join(job, video_info, audio_files, eng_off, final, plan, sub_files, chap, T, meta, leads, tmp, stem, log, warns)
        T.update(1.0)

    if job._ahead:
        loud_told(job._ahead.take("loud"), loud_at)
    # --- Kontrolle der fertigen Datei, unbenutzte Teile, Ampel ---------------
    T.begin("verify", "Fertige Datei wird eingelesen")
    log("Kontrolle der fertigen Datei:")
    if job._ahead and video_info and "doctor" in T.keys and not (job.trim or job.clip or job.container == "mp4" or res.get("own_gone")) and len(ff.probe(final)["audio"]) > 1:
        new_ = next((i_ for i_, p_ in enumerate(plan[0]) if p_["new"] == 0), 0) if plan else 0          # an der Datei ändert sich nichts mehr, also gleich mit benoten
        job._ahead.start("grade", lambda tell: _grade_now(final, new_, os.path.join(job.out_dir, os.path.basename(final)), tell))
    try:
        fc = _verify_output(job, final, audio_files, video_info, plan, res, OWN.hidden(segs, OWN.clean(res.get("own_clips"), res["E_dur"])), log,
                            lambda f, txt="Fertige Datei wird geprüft": T.update(f, txt), eng_off)
    except ff.Cancelled:
        raise
    except Exception as e:
        fc = dict(ok=False, lines=[], problems=[f"Kontrolle nicht möglich: {e}"])
        log(f"  ✗ Kontrolle nicht möglich: {e}")
    res["final_check"] = fc
    if not fc["ok"]:
        warns.append("Kontrolle der fertigen Datei: " + "; ".join(fc["problems"]))
    T.update(1.0)
    CK.unused_report(res, segs, AN(job), warns)
    try:
        T.update(1.0, "Übergänge werden benotet")
        new_rel = next((i_ for i_, p_ in enumerate(plan[0]) if p_["new"] == 0), 0) if plan else 0
        res["cuts"] = _rate_cuts(job, ea, final, new_rel, segs)
        log(TN.summary(res["cuts"]))
    except ff.Cancelled:
        raise
    except Exception as e:      # noqa: BLE001 – eine Zugabe
        ff.dbg(f"[Übergänge] nicht benotet: {e}")
    if job.previews and res.get("dialog"):
        os.makedirs(prev_dir, exist_ok=True)
        for n, x_ in enumerate(res["dialog"][:20], 1):
            f_ = os.path.join(prev_dir, f"Dialog_{n:02d}.wav")
            if CT.snippet(final, next(i_ for i_, p_ in enumerate(plan[0]) if p_["new"] == 0) if plan else 0, (x_["a"] + x_["b"]) / 2, f_, start=eng_off if video_info else 0.0):
                x_["wav"] = f_
    if video_info and job.trim and not job.clip and fc["ok"]:
        x0, x1 = _foreign_ends(segs, res["E_dur"])
        if x0 or x1 < res["E_dur"]:
            T.update(1.0, "Fremder Anfang und Schluss werden abgeschnitten")
            cut = os.path.join(tmp, "fertig", f"{stem}.zugeschnitten.mkv")
            at = O.trim(final, cut, x0 + eng_off if x0 else 0.0, x1 + eng_off if x1 < res["E_dur"] else video_info["duration"])
            os.replace(cut, final)
            res["trimmed"] = (at, x1)
            log(f"Zugeschnitten: Der Film beginnt jetzt bei {ff.fmt_time(at, ms=False)} der Referenz" + (f" und endet bei {ff.fmt_time(x1, ms=False)}." if x1 < res["E_dur"] else "."))
            warns.append(f"Zeitangaben im Bericht zählen ab dem Beginn der Referenz. Die fertige Datei beginnt {ff.fmt_time(at, ms=False)} später.")
        else:
            log("Zuschneiden: Die Referenz hat keinen fremden Anfang oder Schluss.")
    gone = CO.clean(res.get("own_gone"), res["E_dur"])
    if gone and not video_info:
        warns.append("Herausschneiden geht nur, wenn DubSplice den ganzen Film schreibt. Die Tonspur ist vollständig.")
    elif gone and not job.clip:
        res["gone"] = _cut_out(job, final, os.path.join(tmp, "fertig", f"{stem}.geschnitten.mkv"), gone, eng_off - (res.get("trimmed") or (0.0,))[0], res, T, log, warns)
    if video_info and job.container == "mp4":
        T.update(1.0, "Als MP4 speichern")
        mp4 = os.path.join(tmp, "fertig", f"{stem}.mp4")
        try:
            gone = LI.to_mp4(final, mp4)
            final = mp4
            if gone:
                warns.append("MP4 kann nicht alles aufnehmen, weggelassen wurde: " + ", ".join(gone) + ".")
        except RuntimeError as e:
            warns.append(f"Als MKV gespeichert, MP4 geht hier nicht: {str(e).splitlines()[0]}")
    no_grade = False
    if job._ahead and "grade" in job._ahead:            # gelesen wird die Datei dabei bis zuletzt, und Windows verschiebt keine offene
        T.begin("doctor", "Fertiger Film wird benotet")
        job._ahead.wait("grade", T.update)
        if ff.CANCEL.is_set():                          # der Film ist schon fertig, nur die Note entfällt
            log("Benotung abgebrochen. Der Film ist fertig.")
            ff.CANCEL.clear()
            job._ahead.drop("grade")
            no_grade = True
    done = [final] if video_info else [a[0] for a in audio_files] + [s_[0] for s_ in sub_files]
    guard = getattr(job, "_guard", None)
    if guard and fc["ok"] and not gone and not any(s_.get("manual") for s_ in segs):         # eigene Entscheidungen in der Kontrolle gehen jeder Note vor
        guard.aside(os.path.join(job.out_dir, os.path.basename(final)))
    done = [_deliver(p_, os.path.join(job.out_dir, os.path.basename(p_)), not fc["ok"]) for p_ in done]
    for p_ in done:
        if " (neu" in os.path.basename(p_):
            warns.append(f"Die neue Datei heißt „{os.path.basename(p_)}“: Die vorhandene Datei " +
                         ("ist gerade geöffnet." if fc["ok"] else "wurde nicht ersetzt, weil die neue bei der Kontrolle auffiel."))
    final = done[0]
    if job.release is not None and video_info:
        rec = RL.record(job, res, segs, plan, ff.probe(final), video_info, de_info, os.path.splitext(os.path.basename(final))[0])
        tag = rec["audio"][next(i_ for i_, p_ in enumerate(plan[0]) if p_["new"] == 0)]["processing_tag"]
        if "AI-ADAPT" in rec["release_name"] and tag != "AI-ADAPT":      # der Name darf nur nennen, was wirklich geschah
            final = _deliver(final, final.replace("AI-ADAPT", tag), False)
            rec["release_name"] = os.path.splitext(os.path.basename(final))[0]
        log("NFO und Spurdaten: " + ", ".join(os.path.basename(p_) for p_ in RL.write(final, rec)))
    if job.media_files and video_info and not job.clip and job.release is None:         # mit Release-Regeln gibt es schon eine NFO anderer Art
        try:
            MD.write(final, (job.en_path, job.de_path), res["E_dur"], job.film_folder, log)
        except (OSError, ValueError, KeyError) as e:
            log(f"NFO und Plakat ließen sich nicht schreiben: {ff.anon(str(e))[:200]}")
    sha = ""
    if job.checksum and not job.clip:
        for p_ in [final] if video_info else done:
            sha = LI.checksum(p_, lambda f: T.update(1.0, f"Prüfsumme wird berechnet ({f * 100:.0f} %)"))
            log("Prüfsumme: " + os.path.basename(sha))
    said_ = res.pop("said", None)
    if said_ and job.release is None and not job.clip:
        try:
            log("Originaltext der eingefügten Stellen, zum Nachlesen oder selbst Übersetzen: " + os.path.basename(O.write_said([(CO.file_time(res.get("gone"), a_) + eng_off, CO.file_time(res.get("gone"), b_) + eng_off, t_) for a_, b_, t_ in said_ if not CO.inside(res.get("gone"), a_, b_)], os.path.join(job.out_dir, stem + ".x"), job.ref_lang)))
        except OSError as e:
            warns.append(f"Der Originaltext der eingefügten Stellen ließ sich nicht speichern: {e}")
    log("Fertig: " + (final if video_info else ", ".join(os.path.basename(p_) for p_ in done)))
    old_prev = PF.place(os.path.join(job.out_dir, stem), "_Hoerproben")
    if prev_dir:
        PF.outdated(os.path.join(job.out_dir, stem), "_Hoerproben")
        shutil.rmtree(old_prev, ignore_errors=True)
        if os.path.isdir(prev_dir):
            shutil.copytree(prev_dir, old_prev, dirs_exist_ok=True)
        prev_files = [(i_, os.path.join(old_prev, os.path.basename(f_))) for i_, f_ in prev_files]
        for x_ in res.get("dialog") or []:
            if x_.get("wav"):
                x_["wav"] = os.path.join(old_prev, os.path.basename(x_["wav"]))

    # --- Diagnose, Ampel, Bericht ----------------------------------------------
    warns = warns + [w_ for w_ in dyn if w_ not in warns]
    res["picture"] = PIC.job_findings(job, pics, en_info, de_info, segs, res["ratio"], (eng_off, da["start_time"] - de_info["start_time"]))
    res["diagnose"] = CO.left_over(DG.findings(job, res, segs, warns, RN(job), AN(job)), res.get("gone"))
    res["grade"] = _grade(job, final, new_rel, res, log, T) if video_info and "doctor" in T.keys and not no_grade else None
    if res["grade"] and job.save_project and not job.project_file:
        PN.graded(PF.beside(os.path.join(job.out_dir, stem)), res["grade"])
    kept = guard.settle((res["grade"] or {}).get("full"), lambda f, t="": T.update(f, "Bisherige Fassung wird zum Vergleich benotet"), log) if guard else None
    if kept:
        res["diagnose"], res["grade"], warns = [], None, [kept]
    res["ampel"] = col, why = ("grün", kept) if kept else DG.light(res["diagnose"])
    log(f"Ergebnis: {col.upper()} – {why}")
    if video_info:
        for x_ in TRR.check(ff.probe(final)):
            log(f"Spuren: {x_['title']}. {x_['cause']}")
    res["times"] = T.spent()
    log("Rechenzeit: " + ", ".join(f"{n_} {s_:.0f} s" for n_, s_ in res["times"][:4] if s_ >= 1))
    if job.manifest and not job.clip:
        try:
            with open(sha, encoding="utf-8") if sha else contextlib.nullcontext() as f_:
                sum_ = f_.read().split()[0] if f_ else ""
            log("Manifest: " + os.path.basename(MF.write(final, MF.build(job, final, res, segs, warns, video_info, sum_))))
        except (OSError, RuntimeError, ValueError, KeyError) as e:
            warns.append(f"Das Manifest ließ sich nicht schreiben: {e}")
    rep = PF.place(os.path.join(job.out_dir, stem), "_Bericht.html")
    if not kept:
        PF.outdated(os.path.join(job.out_dir, stem), "_Bericht.html")
    res["tech"] = tech
    jd = asdict(job)
    jd["deepl_key"] = ""
    if not kept:
        report.write(rep, dict(before=None if job.clip else SH.last_time(job.en_path, job.de_path), job=jd, rn=RN(job), an=AN(job), ea=ff.describe_audio(ea), da=ff.describe_audio(da),
                               fmt=fmt, layout=layout, sr=SR, bitrate=bitrate, res=res, segs=segs, warns=warns,
                               previews=prev_files, out=final, n_out=n_out, n_forced=n_forced,
                               secs=time.time() - t_start, report_dir=job.out_dir))
    ff.remove_tree(tmp)
    for x_ in DG.lines(res["diagnose"]):
        log(x_)
    if warns:
        log("Alle Einzelhinweise stehen im Bericht.")
    res["video_used"] = res.get("vE") is not None
    for k_ in ("FE16", "FG16", "vE", "vG", "bw2", "masks"):    # Speicher freigeben (Warteschlange)
        res.pop(k_, None)
    for k_ in ("voice", "level", "spans"):
        (res.get("lost") or {}).pop(k_, None)
    return dict(output=final, report=rep, warnings=warns, segments=segs, res=res, SR=SR, ampel=res["ampel"], grade=res.pop("grade", None), kept=kept)
