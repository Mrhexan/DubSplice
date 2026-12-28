"""Zuordnung weitergeben: nur die Zeiten, ohne Film, Ton, Namen oder Ordner. Wer dieselben zwei Fassungen hat, spart sich damit die Analyse und die Kontrolle.

Passt sie zu den eigenen Dateien? Das sagt nicht der Dateiname, sondern der Ton: An Stellen quer durch den Film wird nachgemessen. Beginnt die eigene
Fassung nur früher oder später, wird das ausgeglichen."""
import json
import os
import re
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from fractions import Fraction

import numpy as np

from . import ff, losses as LS, projectfile as PF, remeasure as RM, track as TK
from .jobs import Job, de_pre
from .version import VERSION

KIND = "DubSplice-Zuordnung"
SEG = {"a", "b", "d", "xf", "gain", "run", "pid", "bid", "glitch", "bridge", "reorder", "keep_short", "soft_in", "edited_src", "manual", "calm", "norepeat"}      # nur Zahlen und Schalter, nie Text
PLAN = {"start", "end", "d", "d_fine", "ncc", "n_anchor", "by_picture", "by_sound", "d_spread_ms", "cut_in", "cut_out", "reorder", "pid", "cut_video_ms"}
SPOTS = 24              # an so vielen Stellen wird nachgemessen
LEAST, ENOUGH = 0.35, 0.6           # so viele aller Stellen müssen einig sein, und so viele von denen mit klarem Ergebnis
WIDE = 15.0             # s: so weit darf die eigene Fassung früher oder später beginnen
LONGER = 1.0            # s: so weit darf die Länge der Referenz abweichen


class ShareError(ValueError):
    """Fehler, dessen Text der Nutzer sehen soll"""


_plain = lambda v: v is None or isinstance(v, bool) or isinstance(v, (int, float)) and abs(v) < 1e7           # NaN fällt durch


def pack(project):
    """Zeiten aus einer Projektdatei, ohne alles, was auf Film oder Nutzer schließen lässt"""
    try:
        with open(project, encoding="utf-8") as f:
            d = json.load(f)
        keep = lambda xs, ks: [{k: v for k, v in x.items() if k in ks and _plain(v)} for x in xs]
        segs = [dict(x, src="en" if s["src"] == "en" else "de") for s, x in zip(d["segs"], keep(d["segs"], SEG))]
        return dict(kind=KIND, version=1, program=VERSION, ratio=[int(x) for x in d["ratio"]], ref_dur=float(d["E_dur"]), adj_dur=float(d["G_dur"]), ref_lang=str(d["job"].get("ref_lang") or "")[:3], adj_lang=str(d["job"].get("adj_lang") or "")[:3],
                    match=d.get("match_frac") if _plain(d.get("match_frac")) else None,
                    # Fehlt in der Datei Ton, gelten die Zeiten nur, wenn er beim Lesen genauso aufgefüllt wird
                    filled={n: float(x) for n, k, x in d.get("filled") or [] if n in ("en", "de") and k == d["job"][n + "_track"]}, patched=bool(d.get("patched")), lost=[int(d["lost"]["steps"]), float(d["lost"]["total"])] if d.get("lost") else None,
                    plan=keep(d["plan"], PLAN), segs=segs)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        raise ShareError("Aus dieser Projektdatei lassen sich keine Zeiten lesen.") from None


def write(project, out, whole=False):
    with open(out, "w", encoding="utf-8") as f:
        json.dump(clean(project) if whole else pack(project), f, ensure_ascii=False, separators=(",", ":"))
    return out


def read(text):
    """Fremde Datei streng prüfen: Nur bekannte Felder mit Zahlen kommen durch"""
    try:
        d = json.loads(text)
        if d["kind"] != KIND:
            raise KeyError
        if d["version"] != 1:
            raise ShareError("Diese Zuordnung stammt aus einer neueren Version von DubSplice.")
        r = Fraction(int(d["ratio"][0]), int(d["ratio"][1]))
        segs, plan = [{k: x[k] for k in SEG if k in x and _plain(x[k])} | dict(src="en" if x["src"] == "en" else "de") for x in d["segs"]], [{k: x[k] for k in PLAN if k in x and _plain(x[k])} for x in d["plan"]]
        dur, adj = float(d["ref_dur"]), float(d["adj_dur"])
        t = 0.0
        for s in segs:
            if not (abs(s["a"] - t) < 0.05 and s["b"] > s["a"] and (s["src"] == "en" or abs(s["d"]) < 86400)):
                raise ValueError
            t = s["b"]
        if not segs or not 0.8 < r < 1.25 or not 1 < dur < 86400 or not 1 < adj < 86400 or abs(t - dur) > 2 or any("start" not in p or "end" not in p or "d" not in p for p in plan):
            raise ValueError
        lang = lambda k: x if (x := str(d.get(k) or "")).isalpha() and x.isascii() and len(x) <= 3 else ""
        return dict(ratio=r, ref_dur=dur, adj_dur=adj, segs=segs, plan=plan, match=d.get("match") if _plain(d.get("match")) else None, ref_lang=lang("ref_lang"), adj_lang=lang("adj_lang"),
                    filled={n: float(x) for n, x in (d.get("filled") or {}).items() if n in ("en", "de") and 0 <= float(x) < 3600}, patched=d.get("patched") is True, lost=(int(d["lost"][0]), float(d["lost"][1])) if d.get("lost") else None)
    except ShareError:
        raise
    except (ValueError, KeyError, TypeError, IndexError, ZeroDivisionError, AttributeError):
        raise ShareError("Das ist keine Zuordnung von DubSplice.") from None


def _spots(segs, n=SPOTS):
    """Stellen im Synchronton, gleichmäßig über den Film verteilt: [(Zeit, Versatz)]"""
    xs = [s for s in segs if s["src"] == "de" and s["b"] - s["a"] >= 2 * RM.HALF + 1]
    whole = sum(s["b"] - s["a"] for s in xs)
    out = []
    for w in (np.arange(n) + 0.5) / n * whole if xs else ():
        for s in xs:
            if w <= s["b"] - s["a"]:
                out.append((float(np.clip(s["a"] + w, s["a"] + RM.HALF, s["b"] - RM.HALF)), s["d"]))
                break
            w -= s["b"] - s["a"]
    return out


def _piece(path, rel, off, t, n, pre=()):
    """n Sekunden Ton ab t (Zeit der Tonspur) als Mono mit 8 kHz. Vor dem Beginn und nach dem Ende ist Stille."""
    lead = max(0.0, -t)
    p = subprocess.run([ff.FFMPEG, "-v", "error", "-nostdin", *ff.sound_at(path, max(0.0, t + lead + off), max(0.1, n - lead)), "-map", f"0:a:{rel}", "-vn", "-sn", "-dn", "-af", ",".join([*pre, ff.resample_filter(TK.SR), "aformat=sample_fmts=flt:channel_layouts=mono"]), "-f", "f32le", "pipe:1"],
                       capture_output=True, check=False, **ff._POPEN_KW)
    return np.concatenate([np.zeros(int(lead * TK.SR), np.float32), np.frombuffer(p.stdout[:len(p.stdout) // 4 * 4], np.float32)])


def _bias(path, rel, off):
    """Beim Vorspulen landet ffmpeg je nach Datei gleichbleibend etwas daneben. So viele Sekunden, gemessen gegen den von vorn gelesenen Ton"""
    cmd = ff.decode_cmd(path, rel, TK.SR, mono=True)
    p = subprocess.run([*cmd[:-3], "-t", "50", *cmd[-3:]], capture_output=True, check=False, **ff._POPEN_KW)
    x = np.frombuffer(p.stdout[:len(p.stdout) // 4 * 4], np.float32)
    if len(x) < 47 * TK.SR or x[10 * TK.SR:].std() < 1e-4:
        return 0.0
    y = _piece(path, rel, off, 12.0, 30.0)
    w, N = x[10 * TK.SR:46 * TK.SR], 1 << 20
    c = np.fft.irfft(np.fft.rfft(w, N) * np.conj(np.fft.rfft(y, N)), N)[:4 * TK.SR]
    k = int(c.argmax())
    return k / TK.SR - 2.0 if c[k] > 0.8 * float((y * y).sum()) else 0.0


def fits(d, en, de, say=lambda f, t="": None):
    """Nachmessen an Stellen quer durch den Film. en, de: (Pfad, Tonspur, Beginn der Spur in der Datei in s, Filter fürs Tempo).
    -> (Zahl der Stellen mit klarem Ergebnis, Anteil der einigen daran, gemeinsamer Unterschied in s)"""
    spots, r, n = _spots(d["segs"]), float(d["ratio"]), [0]
    en, de = [(p, k, off - _bias(p, k, off), pre) for p, k, off, pre in (en, de)]

    def one(x):
        t, o = x
        A = _piece(*en[:3], t - RM.HALF, 2 * RM.HALF)
        lo = t + o - RM.HALF - WIDE
        B = _piece(*de[:3], lo / r, (2 * RM.HALF + 2 * WIDE) / r, de[3])
        n[0] += 1
        say(n[0] / len(spots), "Passt die Zuordnung?")
        if len(A) < 1.8 * RM.HALF * TK.SR or len(B) < len(A) + TK.SR:
            return None
        fa, fb = RM.flux(A), RM.flux(B)
        m = min(len(fa), len(A) // 80)
        N = 1 << int(np.ceil(np.log2(len(fa) + len(fb))))
        c = np.fft.irfft((np.fft.rfft(fb, N, axis=0) * np.conj(np.fft.rfft(fa[:m], N, axis=0))).sum(1), N)[:max(1, len(fb) - m)]
        z = (c - np.median(c)) / (np.median(np.abs(c - np.median(c))) * 1.48 + 1e-9)
        k = int(z.argmax())
        top = float(z[k])
        z[max(0, k - 25):k + 25] = 0
        if top < RM.SURE or top < 1.2 * float(z.max()):
            return None
        # fein am Tonsignal, auf die Millisekunde
        at = k / RM.HZ
        q = TK.measure(A, B, [(0.0, len(A) / TK.SR, at)], reach=0.05)[0]
        if q is not None and (c := q[1].mean(0)).max() > 4:
            at += (int(c.argmax()) - len(c) // 2) / 1000
        return at - WIDE
    with ThreadPoolExecutor(4) as ex:
        off = [x for x in ex.map(one, spots) if x is not None]
    if not off:
        return 0, 0.0, 0.0
    mid = float(np.median(off))
    return len(off), sum(abs(x - mid) < 0.12 for x in off) / len(off), mid


def check(d, en, de, pre, say=lambda f, t="": None):
    """fits für zwei Dateien (Pfad, Tonspur, Angaben). Fehlen in der AVI laufend Tonstücke, wird sie dafür so aufgefüllt wie beim Rechnen."""
    side = lambda p, k, i, f=(): (p, k, i["audio"][k]["start_time"] - i["start_time"], f)
    with tempfile.TemporaryDirectory(prefix="dubsplice_zeiten_") as tmp:
        b = side(*de, pre)
        h = LS.avi_holes(de[0], de[2], de[2]["audio"][de[1]]) if d["patched"] else None
        if h:
            out = os.path.join(tmp, "ton.flac")
            LS.patch(de[0], de[2]["audio"][de[1]], h, out, lambda f: say(0.0, "Fehlende Ton-Stücke werden an ihren Platz gesetzt"))
            b = (out, 0, 0.0, pre)
        return fits(d, side(*en), b, say)


def use(text, en_path, en_track, de_path, de_track, folder, name="", say=lambda f, t="": None):
    """Fremde Zuordnung auf die eigenen Dateien anwenden. Schreibt eine Projektdatei. -> dict(project, spots, share, moved, text)"""
    d = read(text)
    ei, gi = ff.probe(en_path), ff.probe(de_path)
    ea, da = ei["audio"][en_track], gi["audio"][de_track]
    have = ea["duration"] or ei["duration"]
    if abs(have - d["ref_dur"]) > LONGER:
        raise ShareError(f"Die Zuordnung gehört zu einem Film von {ff.fmt_time(d['ref_dur'], ms=False)}, deiner ist {ff.fmt_time(have, ms=False)} lang. Das ist ein anderer Schnitt.")
    job = Job(en_path=os.path.abspath(en_path), en_track=en_track, de_path=os.path.abspath(de_path), de_track=de_track, out_dir=folder, ref_lang=d["ref_lang"] or "en", adj_lang=d["adj_lang"] or "de")
    n, share, move = check(d, (en_path, en_track, ei), (de_path, de_track, gi), de_pre(job, d["ratio"], da), say)
    if share < ENOUGH or n * share < max(3, LEAST * len(_spots(d["segs"]))):
        raise ShareError("Die Zuordnung passt nicht zu deinen Dateien: Beim Nachmessen liegt der Ton an verschiedenen Stellen woanders. Starte ohne sie, dann rechnet DubSplice selbst.")
    # So genau ist die Messung an wenigen Stellen nicht. Fehlt laufend Ton, verschiebt schon jede Lücke die Zeit ein wenig
    if abs(move) < (0.1 if d["filled"] or d["patched"] or d["lost"] else 0.02):
        move = 0.0
    G = (da["duration"] or gi["duration"]) * float(d["ratio"])
    if move:
        for x in d["segs"]:
            if x["src"] == "de":
                x["d"] += move
        for p in d["plan"]:
            for k in ("d", "d_fine"):
                if isinstance(p.get(k), (int, float)):
                    p[k] += move
    from .edits import set_range
    for x in [x for x in d["segs"] if x["src"] == "de"]:                       # reicht der eigene Ton am Anfang oder Schluss nicht, läuft dort das Original
        lo, hi = max(x["a"], -x["d"]), min(x["b"], G - x["d"])
        if hi - lo < 0.2:
            d["segs"] = set_range(d["segs"], x["a"], x["b"], "en", G_dur=G)
        else:
            if lo > x["a"] + 0.02:
                d["segs"] = set_range(d["segs"], x["a"], lo, "en", G_dur=G)
            if hi < x["b"] - 0.02:
                d["segs"] = set_range(d["segs"], hi, x["b"], "en", G_dur=G)
    d["segs"][-1]["b"] = have
    from .project import PROJECT_VERSION, _fileinfo
    from .jobs import default_name, safe_name
    stem, k = (safe_name(name) or default_name(en_path, job.adj_lang, de_path)), 1
    while os.path.exists(p := os.path.join(folder, stem + (f" {k}" if k > 1 else "") + PF.END)):
        k += 1
    text, much = f"Die Zuordnung passt, nachgemessen an {n} Stellen.", f"{abs(move):.2f}".replace(".", ",")
    if move:
        text += f" Deine Tonquelle beginnt {much} s später als die ursprüngliche, das ist ausgeglichen." if move > 0 else f" Deine Tonquelle beginnt {much} s früher als die ursprüngliche, das ist ausgeglichen."
    with open(p, "w", encoding="utf-8") as f:
        json.dump(dict(version=PROJECT_VERSION, program="DubSplice", created=time.strftime("%Y-%m-%d %H:%M:%S"), job=asdict(job), sources=dict(en=_fileinfo(job.en_path), de=_fileinfo(job.de_path)), ratio=[d["ratio"].numerator, d["ratio"].denominator],
                       tempo_name="übernommen", E_dur=have, G_dur=G, match_frac=d["match"], plan=d["plan"], errors=[], transitions=[], segs=d["segs"], warns=[], checks=[],
                       filled=[[n, en_track if n == "en" else de_track, x] for n, x in d["filled"].items()], patched=d["patched"], lost=dict(steps=d["lost"][0], total=d["lost"][1]) if d["lost"] else None), f, ensure_ascii=False, indent=1, default=float)
    say(1.0, "Fertig")
    return dict(project=p, spots=n, share=round(share, 3), moved=round(move, 3), text=text)


AROUND = 90.0           # s: so viel vor und nach der Stelle gehört zur Meldung


def spot(project, t, note=""):
    """Eine einzelne Stelle als Zahlen für einen Fehlerbericht: Schnittliste ringsum und nachgemessener Versatz. Kein Name, kein Ordner, kein Ton.
    t: Zeit in der Referenz. note schreibt der Nutzer selbst, sie bleibt, wie sie ist."""
    d = pack(project)
    with open(project, encoding="utf-8") as f:
        j = json.load(f)["job"]
    from . import tidyname as TN
    near = [s for s in d["segs"] if s["b"] > t - AROUND and s["a"] < t + AROUND]
    out = dict(kind="DubSplice_Stelle", version=1, program=VERSION, note=str(note)[:1000], at=round(t, 2), ratio=d["ratio"], ref_dur=d["ref_dur"], adj_dur=d["adj_dur"], ref_lang=d["ref_lang"], adj_lang=d["adj_lang"], patched=d["patched"], filled=d["filled"], lost=d["lost"],
               segs=near, plan=[p for p in d["plan"] if p["end"] > t - AROUND and p["start"] < t + AROUND], measured=[])
    en, de = TN.now(j["en_path"]), TN.now(j["de_path"])
    if not (os.path.isfile(en) and os.path.isfile(de)):
        return dict(out, sources=False)
    ei, gi = ff.probe(en), ff.probe(de)
    kind = lambda i, k: dict(codec=i["audio"][k]["codec"], channels=i["audio"][k]["channels"], rate=i["audio"][k]["sample_rate"], container=os.path.splitext(i["path"])[1].lower() if i.get("path") else "", fps=i["video"][0].get("fps") if i["video"] else None)
    out.update(sources=True, ref=kind(ei, j["en_track"]), adj=kind(gi, j["de_track"]))
    side = lambda p, k, i: (p, k, i["audio"][k]["start_time"] - i["start_time"])
    if d["patched"]:                            # die Lücken der AVI verschieben die Zeiten, eine Messung an der rohen Datei führte in die Irre
        return out
    a, b = side(en, j["en_track"], ei), side(de, j["de_track"], gi)
    pre, r = de_pre(Job(en_path=en, en_track=0, de_path=de, de_track=j["de_track"], out_dir=""), Fraction(*d["ratio"]), gi["audio"][j["de_track"]]), d["ratio"][0] / d["ratio"][1]
    a, b = [(p, k, o - _bias(p, k, o)) for p, k, o in (a, b)]
    guess = min((s for s in d["segs"] if s["src"] == "de"), key=lambda s: max(s["a"] - t, t - s["b"], 0.0), default=None)
    for x in np.arange(t - 24.0, t + 25.0, 8.0) if guess else ():
        if not RM.HALF <= x <= d["ref_dur"] - RM.HALF:
            continue
        o = next((s["d"] for s in near if s["src"] == "de" and s["a"] <= x < s["b"]), guess["d"])
        lo = x + o - RM.HALF - WIDE
        fa, fb = RM.flux(_piece(*a, x - RM.HALF, 2 * RM.HALF)), RM.flux(_piece(*b, lo / r, (2 * RM.HALF + 2 * WIDE) / r, pre))
        if len(fa) < 100 or len(fb) < len(fa) + 100:
            continue
        N = 1 << int(np.ceil(np.log2(len(fa) + len(fb))))
        c = np.fft.irfft((np.fft.rfft(fb, N, axis=0) * np.conj(np.fft.rfft(fa, N, axis=0))).sum(1), N)[:len(fb) - len(fa)]
        z, best = (c - np.median(c)) / (np.median(np.abs(c - np.median(c))) * 1.48 + 1e-9), []
        for _ in range(3):                      # die drei besten Lagen mit ihrer Deutlichkeit
            k = int(z.argmax())
            best.append([round(k / RM.HZ - WIDE, 2), round(float(z[k]), 1)])
            z[max(0, k - 25):k + 25] = -99
        out["measured"].append(dict(at=round(float(x), 2), used=round(o, 4), best=best))
    return out


# Angaben eines Projekts, die das Programm selbst schreibt. Text in jedem anderen Feld fällt weg.
WORDS = {"program", "tempo_name", "type", "action", "kind", "kind_in", "src", "key", "title", "detail", "label", "choice", "default", "sev", "like", "warns", "different", "ampel", "answers"}
CHOICES = {"fmt", "bitrate", "channels", "boost", "sensitivity", "err_mode", "container", "channel_map", "ref_lang", "adj_lang", "subs_mode", "adj_subs_mode", "whisper_model", "whisper_device", "restore", "dynamics"}


def clean(project):
    """Das ganze Projekt zum Einschicken: Schnittplan, Prüfpunkte und Antworten, aber keine Ordner, Dateinamen, Titel oder Sätze aus dem Film"""
    from . import bugreport as BR, tidyname as TN
    try:
        with open(project, encoding="utf-8") as f:
            d = json.load(f)
        job, out = d["job"], {}
        paths = [job.get(k) for k in ("en_path", "de_path", "de2_path", "video_path", "subs_file", "adj_subs_file")] + [project, os.path.join(job.get("out_dir") or "", (job.get("out_name") or "") + ".mkv")]
        hide = BR._hider(BR.film_names(paths, [job.get(k) for k in ("mkv_title", "track_title", "out_name") if job.get(k)]))

        def text(x):
            return re.sub("„[^“]*“", "„…“", hide(ff.anon(x)))[:400]

        def tidy(x, name):
            if isinstance(x, dict):
                return {k: tidy(v, k) for k, v in x.items() if re.fullmatch(r"[A-Za-z_]\w{0,23}", k) and not (isinstance(v, str) and k not in WORDS)}
            if isinstance(x, list):
                return [tidy(v, name) for v in x if not isinstance(v, str) or name in WORDS]
            return text(x) if isinstance(x, str) else x
        out = {k: tidy(v, k) for k, v in d.items() if k not in ("job", "sources", "created", "filled") and not (isinstance(v, str) and k not in WORDS)}
        out["job"] = {k: v for k, v in job.items() if v is None or isinstance(v, (bool, int, float)) or k in CHOICES and re.fullmatch(r"[\w.,:+-]{0,24}", str(v))}
        out["notes"] = [dict(t=float(n["t"]), text=text(str(n["text"]))) for n in d.get("notes") or [] if _plain(n["t"])]            # selbst geschrieben und zum Lesen gedacht
        out["filled"] = [[n, r, x] for n, r, x in d.get("filled") or [] if n in ("en", "de") and _plain(r) and _plain(x)]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        raise ShareError("Diese Projektdatei lässt sich nicht lesen.") from None
    out.update(kind=CLEAN, saved_by=VERSION, files={})
    for n in ("en", "de"):
        p = TN.now(job[n + "_path"])
        try:                                    # womit gerechnet wurde, ohne zu sagen, was es ist
            i = ff.probe(p) if os.path.isfile(p) else None
            out["files"][n] = i and dict(container=os.path.splitext(p)[1].lower(), dur=i.get("duration"), video=[{k: v.get(k) for k in ("codec", "width", "height", "fps")} for v in i["video"][:1]], audio=[{k: a.get(k) for k in ("codec", "channels", "sample_rate")} for a in i["audio"]])
        except (RuntimeError, OSError, ValueError, KeyError):
            out["files"][n] = None
    return out


CLEAN = "DubSplice-Projekt ohne Namen"


def bundle(project, out, film="", items=(), memo=""):
    """Alles, was jemand zum Nachvollziehen braucht, in einer ZIP: lesbarer Bericht mit Befunden und Notizen, das Projekt ohne Namen, Angaben zum Rechner"""
    import zipfile
    from . import bugreport as BR, issues as IS
    d = clean(project)
    with open(project, encoding="utf-8") as f:
        raw = json.load(f)
    job = raw["job"]
    hide = BR._hider(BR.film_names([job.get("en_path"), job.get("de_path"), job.get("de2_path"), project, film], [job.get(k) for k in ("mkv_title", "track_title", "out_name") if job.get(k)]))
    text = lambda x: re.sub("„[^“]*“", "„…“", hide(ff.anon(str(x))))
    at = lambda t: ff.fmt_time(float(t), ms=False)
    segs, notes = d.get("segs") or [], sorted(d.get("notes") or [], key=lambda n: n["t"])
    L = ["Sammelbericht aus DubSplice " + VERSION, "Ohne Namen, Ordner, Ton und Bild.", "", f"Länge {at(raw.get('E_dur') or 0)}, {len(segs)} Stücke, davon {sum(x.get('src') == 'en' for x in segs)} im Original."]
    if memo:
        L += ["", "Notiz zum Film", text(memo)]
    L += ["", f"Eigene Notizen ({len(notes)})"] + [f"{at(n['t'])}  {n['text']}" for n in notes]
    items = IS.annotate(film, [dict(x) for x in items]) if film and items else []
    L += ["", f"Befunde ({len(items)})"]
    for x in items:
        L.append(f"[{IS.STATES[x['state']]}] {text(x['title'])}" + (": " + ", ".join(at(a) for a, _ in x["places"][:12]) if x.get("places") else ""))
        L += ["    " + text(t) for t in (x.get("cause"), f"Notiz: {x['note']}" if x.get("note") else "") if t]
    ev = raw.get("proof")
    if ev and ev.get("share") is not None:
        from . import evidence as EV
        L += ["", EV.told(ev), *(f"{at(a)} bis {at(b)}" for a, b in ev["open"])]
    ch = d.get("checks") or []
    L += ["", f"Prüfpunkte ({len(ch)})"] + [f"{at(c['a'])} bis {at(c['b'])}  {text(c.get('title') or '')}" for c in ch if isinstance(c.get("a"), (int, float)) and isinstance(c.get("b"), (int, float))]
    new = out + ".neu"
    try:
        with zipfile.ZipFile(new, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("Bericht.txt", "\n".join(L) + "\n")
            z.writestr("Projekt.json", json.dumps(d, ensure_ascii=False))
            z.writestr("System.txt", ff.anon(BR.system_info()))
        os.replace(new, out)
    finally:
        if os.path.exists(new):
            os.remove(new)
    return out
