"""Testclip: ein kurzer Ausschnitt des Ergebnisses, bevor der ganze Film gerechnet wird.

Gesucht wird nur, wo die gewählte Stelle in der anzupassenden Fassung liegt. Dann entstehen zwei kleine Ausschnitte der Quellen, und
der normale Ablauf läuft über sie, mit allen Einstellungen des Auftrags. So klingt der Clip wie später der Film."""
import os
import re
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

import numpy as np

from . import analysis as A, ff, losses as LS, output as O

SECONDS = 30.0
BEFORE, AFTER = 45.0, 45.0      # s: so viel Film rechnet der Ablauf um den Clip herum mit, damit er sicher zuordnen kann
AROUND = 360.0                  # s: so weit um die Stelle herum wird nach gemeinsamem Ton gesucht
ROOM = 12.0                     # s: so viel mehr Ton der anzupassenden Fassung auf jeder Seite
AUTO = (0.4, 0.6, 0.25, 0.75)   # Stellen im Film, die ohne Angabe der Reihe nach probiert werden


def parse(text):
    """„12:30“, „1:02:03“ oder Sekunden -> Sekunden, leer -> None (Stelle selbst wählen)."""
    text = str(text or "").strip().replace(",", ".")
    if not text:
        return None
    if not re.fullmatch(r"(\d+:){0,2}\d+(\.\d+)?", text):
        raise ValueError("Die Stelle für den Testclip bitte als Minuten:Sekunden angeben, zum Beispiel 12:30.")
    s = 0.0
    for p in text.split(":"):
        s = s * 60 + float(p)
    return s


def name(stem, start):
    """Dateiname des Clips."""
    if start is None or start < 0:
        return f"{stem} Testclip"
    t = int(start)
    return f"{stem} Testclip {t // 3600}.{t // 60 % 60:02d}.{t % 60:02d}"


def make(job, stem, start, seconds=SECONDS):
    """Aus einem Auftrag den für den Testclip machen."""
    return replace(job, clip=(-1.0 if start is None else float(start), float(seconds)), out_name=name(stem, start), review=False, project_file="",
                   save_project=False, release=None)


def _cut(src, a, n, out, video=True, audio=None):
    """n Sekunden ab a verlustfrei ausschneiden (Bild ab dem Schlüsselbild davor). audio: andere Datei für den Ton."""
    cmd = [ff.FFMPEG, "-v", "error", "-nostdin", "-y", "-fflags", "+genpts", "-ss", f"{max(0.0, a):.3f}", "-t", f"{n:.3f}", "-i", src]
    if audio:
        cmd += ["-ss", f"{max(0.0, a):.3f}", "-t", f"{n:.3f}", "-i", audio]
    cmd += (["-map", "0:V:0"] if video else []) + ["-map", "1:a" if audio else "0:a", "-map", "0:s?", "-map", "0:t?", "-c", "copy"]
    if any(s["codec"] == "mov_text" for s in ff.probe(src)["subs"]):
        cmd += ["-c:s", "srt"]
    r = subprocess.run(cmd + ["-avoid_negative_ts", "make_zero", "-f", "matroska", out], capture_output=True, text=True, check=False, **ff._POPEN_KW)
    if ff.CANCEL.is_set():
        raise ff.Cancelled()
    if r.returncode or not os.path.exists(out):
        raise RuntimeError("Der Ausschnitt ließ sich nicht schneiden: " + (r.stderr.strip().splitlines() or ["unbekannter Fehler"])[-1][:300])


def _first_video(path, at=None):
    """Zeit des ersten Bildes (ab dem Schlüsselbild vor at), gezählt ab Dateibeginn."""
    info = ff.probe(path)
    r = subprocess.run([ff.FFPROBE, "-v", "error", "-select_streams", "v:0", *(["-read_intervals", f"{at + info['start_time']:.3f}%+#1"] if at else
                        ["-read_intervals", "%+#1"]), "-show_entries", "packet=pts_time,dts_time", "-of", "csv=p=0", path], capture_output=True, text=True,
                       check=False, **ff._POPEN_KW)
    v = [float(x) for x in re.findall(r"-?\d+\.\d+", r.stdout)]
    return (v[0] if v else at or 0.0) - info["start_time"]


def find(CE, CG, at, secs, reach):
    """Wo liegt die Stelle at..at+secs in der anderen Fassung? CE, CG: Merkmale beider Tonspuren.

    Mitten in einer Dialogszene haben zwei Sprachfassungen oft nichts gemeinsam. Deshalb zählen auch sichere Treffer der Umgebung.
    Rückgabe: dict(d=Versatz in s, a, b=Bereich, der die nächsten Treffer enthält, n=Zahl der Treffer) oder None."""
    lo, hi = int(max(0.0, at - AROUND) * A.FPS), int((at + secs + AROUND) * A.FPS)

    def one(e):
        c = None if ff.CANCEL.is_set() else A._chunk(CE, e)
        r = A.ncc_search(c, CG, e - reach, e + reach) if c is not None else None
        return (e, r[0] - e) if r and r[1] >= A.THR else None
    with ThreadPoolExecutor(A._workers()) as ex:
        hits = [x for x in ex.map(one, range(lo, min(hi, CE.shape[1]) - A.CHUNK + 1, A.STEP)) if x]
    if ff.CANCEL.is_set():
        raise ff.Cancelled()
    # sicher ist ein Treffer erst, wenn ein zweites, getrenntes Stück in der Nähe denselben Versatz hat
    sure = [(e, d) for e, d in hits if any(A.CHUNK <= abs(e - e2) <= 9000 and abs(d - d2) <= 30 for e2, d2 in hits)]
    if not sure:
        return None
    gap = lambda e: max(at - (e + A.CHUNK) / A.FPS, e / A.FPS - (at + secs), 0.0)
    near = sorted(sure, key=lambda x: gap(x[0]))
    inside = [d for e, d in near if gap(e) == 0]
    d = float(np.median(inside)) if inside else near[0][1]
    use = [x for x in near if abs(x[1] - d) <= 30][:4]          # so viele Treffer gehören in den Ausschnitt
    return dict(d=d / A.FPS, n=len(sure), a=min([at - BEFORE] + [e / A.FPS - 5 for e, _ in use]),
                b=max([at + secs + AFTER] + [(e + A.CHUNK) / A.FPS + 5 for e, _ in use]))


FIND, LAST = "Stelle in beiden Fassungen suchen", "Clip herausschneiden"


def _steps(inner=None, took=0, last=None):
    """Schrittliste wie bei einem ganzen Film: erst die Stelle suchen, dann die Schritte des Ausschnitts, zuletzt herausschneiden"""
    if inner is None:
        return [(FIND, "läuft", 0), ("Ausschnitt anpassen", "offen", 0), (LAST, "offen", 0)]
    return [(FIND, "fertig", took), *inner, (LAST, last or "offen", 0)]


def run(job, log, progress, dbg_lines, t_start, ask):
    from . import pipeline as P
    t0 = time.time()
    start, secs = job.clip
    en, de = ff.probe(job.en_path), ff.probe(job.de_path)
    if job.en_track >= len(en["audio"]) or job.de_track >= len(de["audio"]):
        raise RuntimeError("Gewählte Tonspur existiert nicht.")
    if not en["video"]:
        raise RuntimeError("Für einen Testclip braucht die Referenz ein Bild.")
    ea, da = en["audio"][job.en_track], de["audio"][job.de_track]
    dur = en["duration"] or ea["duration"]
    if start >= dur - 1:
        raise RuntimeError(f"Der Film ist nur {ff.fmt_time(dur, ms=False)} lang. Bitte eine frühere Stelle wählen.")
    secs = min(secs, dur)
    where = [min(start, dur - secs)] if start >= 0 else [f * dur for f in AUTO]
    os.makedirs(job.out_dir, exist_ok=True)
    job._tmp = tmp = os.path.join(job.out_dir, f"_{P.safe_name(job.out_name)}_tmp")
    os.makedirs(tmp, exist_ok=True)
    out_f = lambda *p: os.path.join(tmp, *p)

    def say(f, text, step=FIND):
        progress(dict(overall=f, step=step, step_no=1, n_steps=2, step_frac=min(1.0, f / 0.35), detail=text, eta_step=None, eta_total=None, steps=_steps()))
    say(0.01, "Die anzupassende Tonspur wird gelesen")
    log(f"Referenz ({P.RN(job)}): {ff.describe_audio(ea)}")
    log(f"Anzupassen ({P.AN(job)}): {ff.describe_audio(da)}")
    whole, fmt, rate = None, job.fmt, job.bitrate
    holes = LS.avi_holes(job.de_path, de, da)
    if holes:           # Ton fehlt laufend: erst mit den Lücken an ihrem Platz liegt er beim Bild dieser Datei
        whole = out_f("ton.flac")
        LS.patch(job.de_path, da, holes, whole, lambda f: say(0.01 + 0.09 * f, "Fehlende Ton-Stücke werden an ihren Platz gesetzt"))
        fmt = O.resolve_format(job.fmt, da)
        rate = rate or (O.default_bitrate(fmt, O.resolve_channels(job.channels, da), da, True) or "" if job.fmt == O.SAME_AS_GERMAN else "")
    done = [0.0, 0.0]

    def read(k, path, rel, n):
        def pg(f):
            done[k] = f
            say(0.1 + 0.15 * min(done), "Beide Tonspuren werden gelesen")
        y = ff.read_all_mono(path, rel, A.AN_SR, expected_dur=n, progress=pg)
        return A.coarse_feat(A.features(y)), len(y) / A.AN_SR
    with ThreadPoolExecutor(2) as ex:
        fe = ex.submit(read, 0, job.en_path, ea["rel"], ea["duration"])
        fg = ex.submit(read, 1, whole or job.de_path, 0 if whole else da["rel"], da["duration"])
        (CE, _), (CG, g_dur) = fe.result(), fg.result()
    hint = P._fps_ratio(en, de)
    pal = float(A.TEMPO_CANDIDATES[1][0])
    tempi = sorted((1.0, pal, 1 / pal), key=lambda r: abs(r - float(hint)) if hint else abs(r - 1))
    e_file, got = out_f("referenz.mkv"), None
    for k, at in enumerate(where):
        say(0.26 + 0.02 * k, f"Passende Stelle zu {ff.fmt_time(at, ms=False)} wird gesucht")
        for r_ in tempi:
            reach = int(max(job.maxshift_min * 60, abs(dur - g_dur * r_) + 120) * A.FPS)
            hit = find(CE, CG if r_ == 1 else A._resample_feat(CG, r_), at, secs, reach)
            if hit and (got is None or hit["n"] > got[2]["n"]):
                got = (at, r_, hit)
            if hit and hit["n"] >= 6:           # eindeutig, die anderen Tempi braucht es nicht mehr
                break
        if got:
            break
    if not got:
        raise RuntimeError("An dieser Stelle findet sich kein gemeinsamer Ton: Die Szene fehlt in der anzupassenden Fassung, oder es sind verschiedene "
                           "Filme. Bitte eine andere Stelle wählen." if start >= 0 else
                           "Es findet sich kein gemeinsamer Ton. Sind es wirklich zwei Fassungen desselben Films?")
    at, tempo, hit = got
    d, n, a = hit["d"], hit["n"], max(0.0, hit["a"])
    length = min(hit["b"], dur) - a
    log(f"Testclip: {ff.fmt_time(at, ms=False)} bis {ff.fmt_time(at + secs, ms=False)}. In der Fassung {P.AN(job)} bei "
        f"{ff.fmt_time(max(0.0, (at + d) / tempo), ms=False)} ({n} Treffer).")
    say(0.33, "Ausschnitte werden geschnitten")
    _cut(job.en_path, a, length, e_file)
    b0 = max(0.0, (a + d) / tempo - ROOM)
    d_file = out_f("anzupassen.mkv")
    if whole:           # nur diese eine Spur ist geflickt
        _cut(job.de_path, b0, length / tempo + 2 * ROOM, d_file, bool(de["video"]), whole)
    else:
        _cut(job.de_path, b0, length / tempo + 2 * ROOM, d_file, bool(de["video"]))
    sub = replace(job, clip=(), en_path=e_file, de_path=d_file, de_track=0 if whole else job.de_track, out_dir=out_f("clip"), out_name="clip", fmt=fmt,
                  bitrate=rate, mux_mkv=True, video_path="", de2_path="", de_more=(), extra_tracks=() if whole else job.extra_tracks, review=False,
                  previews=False, save_project=False, project_file="", debug=False, chapters=False, release=None,
                  subs_mode="none" if job.subs_mode == "file" else job.subs_mode, adj_subs_mode="none" if job.adj_subs_mode == "file" else job.adj_subs_mode, adj_subs_more=())
    sub._pair_ok = sub._lang_ok = True
    took, inner = round(time.time() - t0), []

    def pass_on(q):
        inner[:] = q.get("steps") or []
        progress(dict(q, overall=0.35 + 0.62 * q["overall"], step=q["step"], steps=_steps(inner, took)))
    r = P._run_job(sub, log, pass_on, dbg_lines, t_start, ask=lambda q: True)
    inner = [(n_, "entfällt" if s_ in ("offen", "entfällt") else "fertig", x_) for n_, s_, x_ in inner]
    progress(dict(overall=0.97, step=LAST, step_no=2, n_steps=2, step_frac=0.0, detail="", eta_step=None, eta_total=None, steps=_steps(inner, took, "läuft")))
    # genau den Clip herausschneiden (das Bild beginnt am Schlüsselbild davor)
    first = at - _first_video(job.en_path, a) + _first_video(r["output"])
    final = out_f(P.safe_name(job.out_name) + ".mkv")
    _cut_final(r["output"], first, secs, final)
    info = ff.probe(final)
    want = ff.probe(r["output"])
    if len(info["audio"]) != len(want["audio"]) or not info["video"] or info["duration"] < min(secs, 5) * 0.8:
        raise RuntimeError("Der Testclip ist unvollständig. Bitte eine andere Stelle wählen.")
    final = P._deliver(final, os.path.join(job.out_dir, os.path.basename(final)), False)
    # Zeiten im Ausschnitt sagen dem Benutzer nichts, und dass außen etwas übrig bleibt, ist hier so gewollt
    warns = [w for w in r["warnings"] if "nirgends verwendet" not in w and not re.search(r"\d:\d\d:\d\d", w)]
    if job.boost in ("ref", "max") or str(job.boost).startswith("lufs"):
        warns.append("Die Lautstärke ist hier nur am Ausschnitt gemessen. Im ganzen Film kann sie um ein paar dB anders ausfallen.")
    if job.de2_path:
        warns.append("Die zweite Fassung ist im Testclip nicht berücksichtigt.")
    r["res"]["diagnose"] = []           # Zeiten und Befunde des Ausschnitts sagen nichts über den Film
    segs = [dict(s, a=max(0.0, s["a"] - first), b=min(secs, s["b"] - first)) for s in r["segments"] if s["b"] > first and s["a"] < first + secs]
    log(f"Testclip fertig: {final}")
    progress(dict(overall=1.0, step="Testclip", step_no=2, n_steps=2, step_frac=1.0, detail="Fertig", eta_step=None, eta_total=None, steps=_steps(inner, took, "fertig")))
    ff.remove_tree(tmp)
    return dict(r, output=final, report="", warnings=warns, segments=segs, res=dict(r["res"], E_dur=secs), clip=(at, secs))


def _cut_final(src, a, n, out):
    r = subprocess.run([ff.FFMPEG, "-v", "error", "-nostdin", "-y", "-ss", f"{max(0.0, a):.3f}", "-t", f"{n:.3f}", "-i", src, "-map", "0", "-c", "copy",
                        "-avoid_negative_ts", "make_zero", "-default_mode", "infer_no_subs", out], capture_output=True, text=True, check=False, **ff._POPEN_KW)
    if r.returncode:
        raise RuntimeError("Der Testclip ließ sich nicht schreiben: " + r.stderr.strip()[-300:])
