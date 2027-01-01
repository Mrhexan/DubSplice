"""Untertitel der anzupassenden Fassung mit anpassen: Spuren der Datei selbst und beliebig viele eigene Dateien, jede mit Sprache und Art.

Alle wandern mit derselben Schnittliste wie der Ton. Text wird zu Zeilen, Bild-Untertitel (DVD, Blu-ray) bleiben Bilder."""
import os
import re

from . import control as CT, ff, output as O, styled as SD, subcheck as SK, subsync as SS, translate as TR
from .project import map_adj_cues

ENDS = (".srt", ".ass", ".ssa", ".vtt", ".sup", ".idx", ".mks")
KINDS = {"": "Komplett", "forced": "Forced", "sdh": "SDH"}
MOST = 40
_NAMES = {"german": "de", "deutsch": "de", "englisch": "en", "english": "en", "französisch": "fr", "french": "fr", "italian": "it", "italienisch": "it", "spanish": "es", "spanisch": "es"}
_KIND = {"forced": "forced", "erzwungen": "forced", "sdh": "sdh", "cc": "sdh", "hi": "sdh", "hoh": "sdh", "gehörlose": "sdh", "hörgeschädigte": "sdh"}


def guess(name):
    """Sprache und Art aus dem Dateinamen: „Film.de.forced.srt“ -> ("de", "forced"). Nur das Ende zählt, sonst wären Wörter im Titel Sprachen."""
    lang, kind = None, ""
    for w in reversed(re.split(r"[^\w]+|_", os.path.splitext(os.path.basename(name))[0].lower())[1:][-4:]):
        kind = kind or _KIND.get(w, "")
        if w not in _KIND:
            lang = lang or _NAMES.get(w) or (TR.lang_from_tag(w) if len(w) in (2, 3) else None)
    return lang, kind


def look(path):
    """Untertitel einer Datei: [dict(path, rel, name, lang, kind, image)]. Eine VobSub-Datei (.idx) kann mehrere Sprachen enthalten."""
    path = os.path.abspath(os.path.expanduser(str(path or "").strip().strip('"')))
    if path.lower().endswith(".sub") and os.path.isfile(path[:-4] + ".idx"):
        path = path[:-4] + ".idx"
    if not os.path.isfile(path) or not path.lower().endswith(ENDS):
        raise ValueError("Diese Untertitel-Datei gibt es nicht, oder das Format passt nicht. Möglich sind SRT, ASS, SSA, VTT, SUP, IDX mit SUB, und MKS.")
    if path.lower().endswith(".idx") and not os.path.isfile(path[:-4] + ".sub"):
        raise ValueError("Zu dieser IDX-Datei fehlt die SUB-Datei mit demselben Namen im selben Ordner.")
    lang, kind = guess(path)
    try:
        subs = ff.probe(path)["subs"]
    except (RuntimeError, ValueError, KeyError):
        subs = []
    subs = [s for s in subs if s["text"] or s["codec"] in SS.IMAGE]
    if not subs and path.lower().endswith(".srt"):               # mit fremder Zeichenkodierung oder kleinen Fehlern
        subs = [dict(rel=0, lang="und", codec="subrip", flags=[])] if O.parse_srt(O.read_text_file(path)) else []
    if not subs:
        raise ValueError(f"In „{os.path.basename(path)}“ stehen keine lesbaren Untertitel.")
    if not lang and len(subs) == 1 and path.lower().endswith(".srt"):
        lang = SK.language(O.parse_srt(O.read_text_file(path)))
    out = []
    for s in subs:
        mine = "forced" if "forced" in s["flags"] else "sdh" if "hearing_impaired" in s["flags"] else kind
        out.append(dict(path=path, rel=s["rel"], name=os.path.basename(path), lang=TR.lang_from_tag(s["lang"]) or lang or "", kind=mine, image=s["codec"] in SS.IMAGE))
    return out


def beside(path):
    """Weitere Untertitel-Dateien im selben Ordner"""
    d = os.path.dirname(os.path.abspath(path))
    try:
        return [os.path.join(d, n) for n in sorted(os.listdir(d), key=str.lower) if n.lower().endswith(ENDS) and not n.startswith(".") and os.path.join(d, n) != os.path.abspath(path)][:MOST]
    except OSError:
        return []


def parse(text):
    """„DATEI#de-forced“ der Kommandozeile -> [(Pfad, Spur, Sprache, Art)]"""
    path, _, tag = text.partition("#") if not os.path.isfile(text) else (text, "", "")
    lang, _, kind = tag.lower().partition("-")
    lang, kind = ("", lang) if lang in KINDS and lang else (lang, kind)
    if lang and lang not in TR.BY_CODE or kind not in KINDS:
        raise ValueError(f"„{tag}“ ist keine Angabe wie de, de-forced oder en-sdh.")
    return [(x["path"], x["rel"], lang or x["lang"], kind or x["kind"]) for x in look(path)]


def listed(job):
    """Alle mitzunehmenden Untertitel als [(Pfad oder "" für die anzupassende Datei, Spur, Sprache, Art, Titel)]"""
    out = []
    if job.adj_subs_mode == "track":
        out.append(("", job.adj_subs_track, "", "", True))
    elif job.adj_subs_mode == "file":
        out.append((job.adj_subs_file, 0, "", "", True))
    out += [(p, int(k), lang or "", kind or "", False) for p, k, lang, kind in job.adj_subs_more or ()]
    return out


def carry(job, item, n, de_info, segs, ratio, de_off, voices, tmp, log, own_name, picture=True, read=None):
    """Eine Untertitelspur auf den Zielfilm übertragen. read(Pfad, Spur, Sprache): Bild-Untertitel zusätzlich als Text lesen, oder None.
    -> (Text: [(Zeilen, Sprache3, Titel, Kennzeichen)], Bild: [(Datei, Sprache3, Titel, Kennzeichen)], Hinweise)"""
    path, rel, lang, kind, old = item
    own, texts, images, warns = not path, [], [], []
    src = job.de_path if own else path
    name = "der anzupassenden Fassung" if own else f"„{os.path.basename(path)}“"
    srt = not own and path.lower().endswith(".srt")
    s = None if srt else next((x for x in (de_info if own else ff.probe(src))["subs"] if x["rel"] == rel), None)
    if s is None and not srt:
        return [], [], [f"Diese Untertitel gibt es nicht mehr: {name}."]
    lang3 = TR.iso3(lang) if lang else s["lang"] if s and s["lang"] != "und" else TR.iso3(job.adj_lang)
    title = own_name if old else TR.lang_name(TR.lang_from_tag(lang3) or lang3) + (f" ({KINDS[kind]})" if kind else "")
    flag = kind or False
    cues = shaped = None
    if s and s["codec"] in SS.IMAGE:
        if not picture:
            return [], [], ["Bild-Untertitel lassen sich nur in eine Filmdatei übernehmen, nicht einzeln speichern."]
        out = os.path.join(tmp, f"subs_bild{n}.mks")
        n0, n1 = SS.move_images(src, rel, s["codec"], segs, ratio, de_off, out, raw=not own)
        if n1:
            images.append((out, lang3, title, flag))
            log(f"Bild-Untertitel ({SS.IMAGE[s['codec']]}) {name} übertragen: {n1} von {n0} Paketen.")
            if read:
                cues = read(src, rel, TR.lang_from_tag(lang3) or job.adj_lang)
        else:
            warns.append(f"Die Untertitel {name} passten an keiner Stelle.")
    elif srt:
        cues = O.parse_srt(O.read_text_file(path))
    elif s["codec"] in ("ass", "ssa") and not job.plain_subs and (shaped := SD.read(src, rel, tmp)):
        cues = shaped
    else:
        cues = O.extract_sub_track(src, rel, tmp)
        if not cues and s["codec"] == "dvb_teletext":
            log("Im Videotext der Aufnahme stehen zu diesem Film keine Untertitel.")
            return texts, images, warns
    if not own and cues and not images and voices is not None and kind != "forced" and len(cues) >= 30:         # eine fremde Datei passt oft nicht zum Film
        fit = SS.align([((a - de_off) * float(ratio), (b - de_off) * float(ratio), t) for a, b, t in cues], voices, CT.HZ)
        log(f"Untertitel-Datei {name} geprüft: " + SS.words(fit))
        if fit and fit["sure"] and SS.words(fit) != "Die Untertitel passen zum Film.":
            cues = SS.corrected(cues, dict(fit, shift=fit["shift"] / float(ratio)))
            log("Die Zeiten wurden berichtigt.")
        elif fit and not fit["sure"]:
            warns.append(f"Die Untertitel-Datei {name} passt nicht erkennbar zur anzupassenden Fassung – bitte prüfen.")
    if cues is not None:
        moved = SD.moved(cues, segs, ratio, de_off) if shaped else map_adj_cues(cues, segs, ratio, de_off)
        if moved:
            texts.append((moved, lang3, title, flag))
            log(f"Untertitel {name} übertragen: {len(moved)} von {len(cues)} Zeilen" + (", mit Gestaltung." if shaped else "."))
        else:
            warns.append(f"Die Untertitel {name} passten an keiner Stelle.")
    return texts, images, warns
