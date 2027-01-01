"""Untertitel für Szenen, die im fertigen Film im Original laufen: nachträglich, aus der Projektdatei, als eigene Datei neben dem Film.

Player laden „Film.de.forced.srt“ von selbst dazu. Quelle ist, was schon da ist: Untertitel in der Zielsprache, sonst Untertitel des Originals, auch versteckte im
Bild amerikanischer DVDs, sonst eine Mitschrift. Übersetzt wird auf dem eigenen Rechner oder, wenn ein Schlüssel eingetragen ist, mit DeepL (dann geht nur Text hinaus)."""
import json
import os
import re
import tempfile

from .cutlist import _wrap
from . import ccaption as CC, ff, output as O, projectfile as PF, speech as SP, transcript as TS, translate as TR

LEAST = 1.2             # s: kürzere Stücke im Original brauchen keinen Untertitel


def spans(segs):
    """Zusammenhängende Stellen im Original: [(von, bis)]"""
    out = []
    for s in segs:
        if s["src"] != "en" or s.get("glitch"):
            continue
        if out and s["a"] - out[-1][1] < 0.3:
            out[-1][1] = s["b"]
        else:
            out.append([s["a"], s["b"]])
    return [(a, b) for a, b in out if b - a >= LEAST]


def _full(cues, dur):
    return len(cues) > dur / 60


def build(project, lang=None, deepl_key="", say=lambda f, t="": None, log=lambda m: None):
    """Rückgabe: dict(out, lines, spans, secs, source, service)"""
    with open(project, encoding="utf-8") as f:
        data = json.load(f)
    film = PF.stem(project) + ".mkv"
    if not os.path.isfile(film):
        raise ValueError(f"Der fertige Film {os.path.basename(film)} liegt nicht mehr dort.")
    lang, ref = lang or data["job"].get("adj_lang") or "de", data["job"].get("ref_lang") or "en"
    where = spans(data["segs"])
    if not where:
        raise ValueError("Der Film läuft überall in der neuen Sprache, Untertitel braucht er nicht.")
    info = ff.probe(film)
    return _make(film, info, where, lang, ref, next((a for a in info["audio"][1:] if TR.lang_from_tag(a["lang"]) == ref), None), deepl_key, say, log)


def from_film(film, lang=None, deepl_key="", say=lambda f, t="": None, log=lambda m: None):
    """Dasselbe für jeden fertigen Film mit Synchronspur und Originalton in einer Datei, auch wenn er von Hand oder mit einem anderen Programm entstand:
    Wo in der Synchronspur der Originalton mitsamt Stimmen läuft, wird gemessen."""
    from . import control as CT, doctor as DO
    info = ff.probe(film)
    try:
        dub, orig = DO.tracks(info)
    except DO.DoctorError as e:
        raise ValueError(str(e)) from None
    if orig is None:
        raise ValueError("Dafür braucht die Datei neben der Synchronspur auch den Originalton.")
    a, b = info["audio"][dub], info["audio"][orig]
    lang, ref = lang or TR.lang_from_tag(a["lang"]) or "de", TR.lang_from_tag(b["lang"]) or "en"
    if lang == ref:
        raise ValueError("Beide Tonspuren haben dieselbe Sprache eingetragen. Bitte die Sprachen der Spuren berichtigen.")
    say(0.02, "Beide Tonspuren werden gelesen")
    D, O = (ff.read_all_mono(film, k, CT.TK.SR) for k in (dub, orig))
    say(0.2, "Stellen im Original werden gesucht")
    voice = CT.voice(O)
    if voice is None:
        raise ValueError("Dafür braucht DubSplice die Spracherkennung. Sie lässt sich unter „Einstellungen“ laden.")
    where = []
    for u, w in CT.same_voices(D, O, voice):
        if where and u - where[-1][1] < 0.3:
            where[-1][1] = max(w, where[-1][1])
        elif w - u >= LEAST:
            where.append([u, w])
    if not where:
        raise ValueError("Keine Stelle gefunden, an der in der Synchronspur der Originalton mit Stimmen läuft. Untertitel braucht dieser Film nicht.")
    return _make(film, info, where, lang, ref, b, deepl_key, lambda f, t="": say(0.3 + 0.7 * f, t), log)


def _marked(film, info, lang):
    """Forced-Untertitel in dieser Sprache, die der Film schon hat: [(Datei, Spur)], in ihm selbst und daneben"""
    out = [(film, s) for s in info["subs"] if TR.lang_from_tag(s["lang"]) == lang and (s["forced"] or "forced" in s["title"].lower())]
    base = os.path.splitext(film)[0]
    for ext in (".sup", ".idx", ".mks"):
        x = f"{base}.{lang}.forced{ext}"
        if os.path.isfile(x):
            out += [(x, s) for s in ff.probe(x)["subs"][:1]]
    return out


def _times(path, s):
    """Wann die Untertitel einer Spur beginnen (s), ohne sie zu lesen"""
    r = ff.run([ff.FFPROBE, "-v", "error", "-select_streams", f"s:{s['rel']}", "-show_entries", "packet=pts_time,size", "-of", "csv=p=0", path])
    lead = ff.probe(path)["start_time"] or 0.0 if not path.lower().endswith((".sup", ".idx")) else 0.0
    rows = [x.split(",") for x in (r if isinstance(r, str) else r.stdout).split()]
    return [float(x[0]) - lead for x in rows if len(x) > 1 and x[0] != "N/A" and (s["text"] or int(x[1] or 0) > 40)]          # kleinere Pakete löschen nur das Bild


def _there(film, info, lang, td, say, log):
    """Vorhandene Forced-Untertitel als Text: ([(von, bis, Text)], waren es Bilder?). Bilder liest die Texterkennung"""
    from . import ocr as OCR
    for path, s in _marked(film, info, lang):
        try:
            if s["text"]:
                got, seen = O.extract_sub_track(path, s["rel"], td), False
            else:
                got, seen = OCR.cues(path, s["rel"], lang, lambda f, t="": say(0.1 * f, "Vorhandene Forced-Untertitel werden gelesen"))["cues"], True
        except (ValueError, RuntimeError, OSError) as e:
            log(f"Hinweis: Die vorhandenen Forced-Untertitel ließen sich nicht lesen ({str(e).splitlines()[0]}). Die neuen Zeilen stehen allein in ihrer Datei.")
            continue
        if got:
            return [tuple(x[:3]) for x in got], seen
    return [], False


def _make(film, info, where, lang, ref, orig, deepl_key, say, log):
    """Untertitel für die Stellen where schreiben"""
    code = lambda x: TR.lang_from_tag(x["lang"])
    lead = (info["audio"][0]["start_time"] if info["audio"] else 0.0) - info["start_time"]          # Beginn des Tons in der Datei
    cues, source, frm = None, "", ref
    with tempfile.TemporaryDirectory(prefix="dubsplice_") as td:
        old, seen = _there(film, info, lang, td, say, log)
        old = [(a - lead, b - lead, t) for a, b, t in old]
        texts = [s for s in info["subs"] if s["text"] and not s["forced"] and "forced" not in s["title"].lower()]
        for want, what in ((lang, "vorhandene Untertitel"), (ref, "Untertitel des Originals")):
            for s in (s for s in texts if code(s) == want):
                c = O.extract_sub_track(film, s["rel"], td)
                if _full(c, info["duration"]):
                    cues, source, frm = [(a - lead, b - lead, t) for a, b, t in c], what, want
                    break
            if cues:
                break
    if cues is None and "en" in (lang, ref) and CC.there(film):
        say(0.1, "Versteckte Untertitel werden aus dem Bild gelesen")
        try:
            c = CC.read(film)
        except (RuntimeError, OSError, ValueError) as e:
            c = []
            log(f"Hinweis: Die versteckten Untertitel im Bild ließen sich nicht lesen ({str(e).splitlines()[0]}). Der Originalton wird mitgeschrieben.")
        if _full(c, info["duration"]):
            cues, source, frm = [(a - lead, b - lead, t) for a, b, t in c], "versteckte Untertitel im Bild (Closed Captions)", "en"
    if cues is None:
        if orig is None:
            raise ValueError("Dem Film fehlt die Originalspur, aus der sich Untertitel machen ließen.")
        cues, source = TS.write(film, orig["rel"], ref, "small", log, lambda f: say(0.8 * f, "Der Originalton wird mitgeschrieben")), "Mitschrift des Originaltons"
        x = ff.read_all_mono(film, orig["rel"], TS.SR)
        read = lambda a, b: SP.resample_to_16k(x[int(a * TS.SR):int(b * TS.SR)], TS.SR)
        more = []
        for n, (a, b) in enumerate(where):
            say(0.8 + 0.02 * n / len(where), "Leiser und lauter Dialog wird nachgelesen")
            more += TS.missed(read, ref, cues, a, b, "small", log)
        cues = sorted([*cues, *more])
    cues = [c for c in O.forced_cues(cues, where, 0.0) if not any(min(c[1], b) - max(c[0], a) > 0.3 * (c[1] - c[0]) for a, b, _ in old)]       # wo schon eine Zeile steht, bleibt sie
    if not cues:
        raise ValueError("Die vorhandenen Forced-Untertitel decken diese Stellen schon ab." if old else "An diesen Stellen wird nicht gesprochen.")
    service, before, said = "nicht nötig", [None] * len(cues), None
    if frm != lang:
        say(0.82, "Untertitel werden übersetzt")
        done, service = TR.translate([t.replace("\n", " ") for *_, t in cues], lang, deepl_key, log, lambda t: say(0.85, t), source=frm)
        before = [t.replace("\n", " ") for *_, t in cues]
        said = O.write_said([(a + lead, b + lead, t) for a, b, t in cues], film, frm)
        cues = [(a, b, _wrap(t)) for (a, b, _), t in zip(cues, done)]
    fresh, rows = len(cues), sorted([*((*c, w) for c, w in zip(cues, before)), *((*c, None) for c in old)], key=lambda x: x[0])
    cues, before = [r[:3] for r in rows], [r[3] for r in rows]
    out = f"{os.path.splitext(film)[0]}.{lang}.forced.srt"
    O.write_srt([(a + lead, b + lead, t) for a, b, t in cues], out)
    say(1.0, "Fertig")
    return dict(out=out, said=said, lines=fresh, kept=len(old), seen=seen, spans=len(where), secs=sum(b - a for a, b in where), source=source, service=service, look=dict(film=film, out=out, track=orig["rel"] if orig else None, cues=[dict(a=a + lead, b=b + lead, text=t, was=w) for (a, b, t), w in zip(cues, before)]))


def told(r):
    text = (f"{r['lines']} Untertitel für {r['spans']} Stelle{'n' if r['spans'] != 1 else ''} im Original ({ff.fmt_time(r['secs'], ms=False)}). Grundlage: {r['source']}, Übersetzung: {r['service']}. "
            "Die Datei liegt neben dem Film, die meisten Player laden sie von selbst." + (" Der Originaltext mit denselben Zeiten liegt als eigene SRT daneben, falls du ihn selbst übersetzen willst." if r.get("said") else ""))
    if r.get("kept"):
        text += f" {r['kept']} vorhandene Forced-Untertitel stehen mit in der Datei."
    if r.get("kept") and r["seen"]:
        text += " Sie sind aus Bildern gelesen, einzelne Buchstaben können falsch sein."
    return text


def _files(film):
    """Die Untertitel für Originalstellen, die schon neben dem Film liegen"""
    base = os.path.splitext(film)[0]
    try:
        names = sorted(os.listdir(os.path.dirname(film) or "."))
    except OSError:
        return []
    return [os.path.join(os.path.dirname(film), n) for n in names if n.startswith(os.path.basename(base) + ".") and re.fullmatch(r"\.[a-z]{2,3}\.forced\.srt", n[len(os.path.basename(base)):])]


def look(film):
    """Vorhandene Untertitel zum Durchsehen"""
    got = _files(film)
    if not got:
        raise ValueError("Neben diesem Film liegen noch keine Untertitel für Originalstellen. Bitte zuerst erstellen.")
    info = ff.probe(film)
    out, lang = got[0], os.path.basename(got[0]).split(".")[-3]
    orig = next((a for a in info["audio"][1:] if TR.lang_from_tag(a["lang"]) != lang), None)
    return dict(film=film, out=out, track=orig["rel"] if orig else None, cues=[dict(a=a, b=b, text=t, was=None) for a, b, t in O.parse_srt(O.read_text_file(out))])


WORTH, LONG, EDGE = 5.0, 2.0, 60.0          # s: so viel Original muss zusammenkommen, und so kurze Stellen zählen dafür nicht


def wanted(data, film):
    """Fehlen dem fertigen Film Untertitel für Szenen im Original? dict(n, secs) oder None: nichts zu tun, schon vorhanden oder nur gleich gesungene Lieder"""
    song = lambda a, b: sum(max(0.0, min(b, y) - max(a, x)) for x, y in data.get("songs") or []) >= 0.5 * (b - a)
    end = data["segs"][-1]["b"]
    logo = lambda a, b: (a < 0.5 or b > end - 0.5) and b - a < EDGE          # ganz vorn und hinten läuft meist nur Logo oder Abspann
    where = [(a, b) for a, b in spans(data["segs"]) if b - a >= LONG and not song(a, b) and not logo(a, b)]
    secs = sum(b - a for a, b in where)
    if secs < WORTH or not os.path.isfile(film) or _files(film):
        return None
    lang = data["job"].get("adj_lang") or "de"
    info = ff.probe(film)
    old = _marked(film, info, lang)
    if old:                                                 # Decken sie die Originalstellen schon ab, ist nichts zu tun
        try:
            t = sorted(x for p, s in old for x in _times(p, s))
        except (RuntimeError, OSError, ValueError):
            return None
        where = [(a, b) for a, b in where if not any(a - 1 <= x < b for x in t)]
        secs = sum(b - a for a, b in where)
        if secs < WORTH:
            return None
    return dict(n=len(where), secs=round(secs, 1), **({"more": True} if old else {}))


def save(film, out, cues):
    """Verbesserte Sätze zurückschreiben. Leere fallen weg. Geschrieben wird nur in eine Untertitel-Datei, die schon zu diesem Film gehört."""
    out = next((x for x in _files(film) if os.path.normcase(x) == os.path.normcase(str(out))), None)
    if out is None:
        raise ValueError("Die Untertitel-Datei liegt nicht mehr neben dem Film.")
    rows = [(float(c["a"]), float(c["b"]), re.sub(r"\s*\n\s*", "\n", str(c["text"]).replace("-->", "").strip())) for c in cues]
    rows = [r for r in rows if r[2] and 0 <= r[0] < r[1] < 1e6]
    if not rows:
        raise ValueError("Mindestens ein Untertitel muss bleiben.")
    O.write_srt(rows, out + ".neu")
    os.replace(out + ".neu", out)
    return len(rows)
