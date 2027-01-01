"""Nur Untertitel an einen anderen Schnitt anpassen, ohne Ton zu schreiben.

Untertitel gehören zu einer Fassung des Films, gebraucht werden sie für eine andere. Beide Filme werden wie sonst über Ton und Bild verglichen, mit der
Schnittliste wandern dann nur die Untertitel. Das geht auch, wo der Sprechrhythmus allein nicht reicht: bei Bild-Untertiteln, Forced-Spuren mit wenigen
Zeilen und Fassungen mit fehlenden Szenen."""
import os
import time

from . import adjsubs as AS, ff, filetools as FT, output as O, styled as SD, translate as TR


def _wanted(q, info):
    """Welche Untertitel sollen mit? [(Pfad oder "", Spur, Sprache, Art)]"""
    file = str(q.get("subs") or "")
    if file:
        if not os.path.isfile(file) or not file.lower().endswith(AS.ENDS):
            raise FT.ToolError("Diese Untertitel-Datei lässt sich nicht lesen. Es gehen SRT, ASS, VTT, SUP, IDX und MKS.")
        try:
            rows = AS.look(file)
        except ValueError as e:
            raise FT.ToolError(str(e)) from None
        return [(r["path"], r["rel"], r["lang"], r["kind"]) for r in rows]
    if not info["subs"]:
        near = [p for p in AS.beside(info["path"]) if os.path.basename(p).lower().startswith(os.path.splitext(os.path.basename(info["path"]))[0].lower() + ".") and not p.lower().endswith(".sub")]
        rows = []
        for p in near:                              # „Folge.de.srt“ neben „Folge.mkv“
            try:
                rows += AS.look(p)
            except ValueError as e:
                ff.dbg(f"[Untertitel] {e}")
        if rows:
            return [(r["path"], r["rel"], r["lang"], r["kind"]) for r in rows]
        raise FT.ToolError("Der andere Film hat keine Untertitel. Wähle die Untertitel-Datei, die zu ihm gehört.")
    return [("", s["rel"], "", "forced" if s["forced"] else "") for s in info["subs"]]


def save(sets, images, folder, stem, off):
    """Fertige Untertitel neben den Film legen, Zeiten ab Beginn der Datei. -> [Pfad]"""
    out = []

    def name(lang3, flag, end):
        base = f"{stem}.{TR.lang_from_tag(lang3) or lang3}" + (".forced" if flag in (True, "forced") else ".sdh" if flag == "sdh" else "")
        return FT.fresh(os.path.join(folder, base + end))
    for cues, lang3, _, flag in sets:
        p = name(lang3, flag, ".ass" if SD.is_styled(cues) else ".srt")
        if SD.is_styled(cues):
            SD.write(cues, p, off)
            out.append(p)
            continue
        O.write_srt([(max(0.0, a + off), b + off, t) for a, b, t in cues if b + off > 0], p)
        out.append(p)
    for mks, lang3, _, flag in images:
        s = ff.probe(mks)["subs"][0]
        p = name(lang3, flag, ".sup" if s["codec"] == "hdmv_pgs_subtitle" else ".mks")
        ff.run([ff.FFMPEG, "-v", "error", "-nostdin", "-y", "-copyts", "-itsoffset", f"{off:.6f}", "-i", mks, "-map", "0:s:0", "-c", "copy", "-avoid_negative_ts", "disabled", "-f", "sup" if p.endswith(".sup") else "matroska", p])        # sonst zöge ffmpeg die Zeit des ersten Bildes ab
        out.append(p)
    return out


def _pair(a, b):
    """Tonspuren, die am besten zusammenpassen: dieselbe Sprache in beiden Filmen, sonst die ersten"""
    for x in a["audio"]:
        for y in b["audio"]:
            if x["lang"] == y["lang"] != "und":
                return x, y
    return a["audio"][0], b["audio"][0]


def move(film, other, wanted, folder, say=lambda f, t="": None, log=lambda m: None):
    """Untertitel von other auf film übertragen. -> dict(files, warns, same)"""
    from . import jobs as J, pipeline as P
    A, B = ff.probe(film), ff.probe(other)
    if not A["audio"] or not B["audio"]:
        raise FT.ToolError("Beide Filme brauchen eine Tonspur, daran erkennt DubSplice den Schnitt.")
    x, y = _pair(A, B)
    code = lambda t, d: TR.lang_from_tag(t["lang"]) or d
    stem, files, odd = os.path.splitext(os.path.basename(film))[0], [], []

    def ask(text):
        if "Trotzdem" not in text:
            return True
        odd.append(text.split("\n")[0])
        return False
    with ff.workdir("dubsplice_", None) as td:
        job = J.Job(en_path=film, de_path=other, en_track=x["rel"], de_track=y["rel"], out_dir=td, out_name="untertitel", ref_lang=code(x, "en"), adj_lang=code(y, "de"), adj_subs_more=tuple(wanted), tv_recording=False,
                    speech_cuts=False, dialog_check=False, review=False, previews=False, save_project=False, grade=False, chapters=False, match_sound=False)
        job._only_subs = lambda sets, images, off: files.extend(save(sets, images, folder, stem, off))
        try:
            r = P._run_job(job, log, lambda d: say(0.95 * d["overall"], d["step"]), [], time.time(), ask)
        except ff.Cancelled:
            if odd:
                raise FT.ToolError("Diese beiden Filme passen nicht zusammen. " + odd[0]) from None
            raise
    de = [s for s in r["segments"] if s["src"] == "de"]
    return dict(files=files, warns=[w for w in r["warnings"] if "Untertitel" in w], gone=sum(s["b"] - s["a"] for s in r["segments"] if s["src"] != "de"), cuts=max(0, len(de) - 1))


def run(path, q, say):
    other = str(q.get("other") or "")
    if not os.path.isfile(other):
        raise FT.ToolError("Wähle den anderen Film, zu dem die Untertitel gehören.")
    if os.path.samefile(path, other):
        raise FT.ToolError("Das ist zweimal derselbe Film.")
    r = move(path, other, _wanted(q, ff.probe(other)), os.path.dirname(os.path.abspath(path)), say)
    if not r["files"]:
        raise FT.ToolError("Die Untertitel passten an keiner Stelle. " + " ".join(r["warns"][:1]))
    n = len(r["files"])
    lines = [os.path.basename(p) for p in r["files"]] + r["warns"]
    if r["gone"] > 20:
        lines.append(f"Für {r['gone'] / 60:.1f} Minuten gibt es im anderen Film keine Entsprechung, dort fehlen Untertitel.".replace(".", ",", 1))
    return dict(text="Untertitel angepasst, sie liegen neben dem Film." if n == 1 else f"{n} Untertitel angepasst, sie liegen neben dem Film.", lines=lines, out=r["files"][0])


def season(path, q, say):
    """Alle Folgen eines Ordners: Jede bekommt die Untertitel derselben Folge aus dem anderen Ordner"""
    from . import season as SE
    other = str(q.get("other") or "")
    if not os.path.isdir(other):
        raise FT.ToolError("Wähle den Ordner mit den Folgen, zu denen die Untertitel gehören.")
    if os.path.samefile(path, other):
        raise FT.ToolError("Das ist zweimal derselbe Ordner.")
    pairs, alone, _ = SE.pair(path, other)
    if not pairs:
        raise FT.ToolError("In beiden Ordnern kommt keine gemeinsame Folge vor. Erkannt werden Namen mit S01E02, 1x02 oder Folge 2.")
    code, lines, outs, good = (lambda k: f"S{k[0]:02d}E{k[1]:02d}"), [], [], 0
    for n, (k, film, src) in enumerate(pairs):
        step = lambda f, t="", n=n, k=k: say((n + f) / len(pairs), f"{code(k)}: {t}" if t else "")
        try:
            r = move(film, src, _wanted({}, ff.probe(src)), os.path.dirname(os.path.abspath(film)), step)
            outs += r["files"]
            good += bool(r["files"])
            lines.append(f"{code(k)}: " + (", ".join(os.path.basename(p) for p in r["files"]) or " ".join(r["warns"][:1]) or "Die Untertitel passten an keiner Stelle."))
        except ff.Cancelled:
            raise
        except (RuntimeError, ValueError, OSError) as e:            # eine Folge, die nicht geht, hält die anderen nicht auf
            lines.append(f"{code(k)}: {str(e).splitlines()[0]}")
    lines += [f"{code(SE.episode_key(p))}: Diese Folge fehlt im anderen Ordner." for p in alone]
    return dict(text=f"{good} von {len(pairs)} Folgen haben angepasste Untertitel.", lines=lines, out=outs[0] if outs else None, outs=outs)


F = FT.F
FT.TOOLS["subseason"] = dict(name="Untertitel für eine ganze Staffel", group="Mehrere auf einmal", text="Zwei Ordner mit denselben Folgen, aber anderem Schnitt: Jede Folge bekommt die Untertitel ihres Gegenstücks, angepasst und als eigene Datei daneben. Zugeordnet wird nach der Folgennummer im Namen.", run=season, go="Alle anpassen", folder=True,
                             fields=[F("other", "Ordner, zu dessen Folgen die Untertitel gehören", "dir")])
FT.TOOLS["submove"] = dict(name="Untertitel aus einer anderen Fassung", group="Untertitel", text="Die Untertitel gehören zu einem anders geschnittenen Film? DubSplice vergleicht beide Filme und passt nur die Untertitel an, auch Bild-Untertitel von DVD und Blu-ray. Ton und Film bleiben, wie sie sind.", run=run, go="Anpassen",
                           fields=[F("other", "Film, zu dem die Untertitel gehören", "file"), F("subs", "Untertitel-Datei, leer für die Untertitel in diesem Film", "subs")])
