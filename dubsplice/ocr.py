"""Bild-Untertitel von DVD und Blu-ray in Text umwandeln (.srt).

Die Bilder liest PyAV, das mit der Spracherkennung schon dabei ist. Lesen lässt DubSplice sie von der Texterkennung in macOS oder Windows, sonst von
tesseract, wenn es installiert ist. Es wird nichts heruntergeladen und nichts verschickt."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from . import ff, output as O, translate as TR

LONGEST = 8.0                               # s: so lange steht ein Untertitel höchstens, wenn sein Ende fehlt
VISION = dict(de="de-DE", en="en-US", fr="fr-FR", it="it-IT", es="es-ES", pt="pt-BR", nl="nl-NL", sv="sv-SE", da="da-DK", nb="no-NO", pl="pl-PL", cs="cs-CZ", tr="tr-TR", ru="ru-RU",
              uk="uk-UA", ro="ro-RO", id="id-ID", vi="vi-VT", ja="ja-JP", ko="ko-KR", zh="zh-Hans", th="th-TH", ar="ar-SA")
TESS = dict(de="deu", en="eng", fr="fra", it="ita", es="spa", pt="por", nl="nld", sv="swe", da="dan", nb="nor", fi="fin", pl="pol", cs="ces", hu="hun", tr="tur", ru="rus", el="ell", ro="ron", bg="bul",
            uk="ukr", hr="hrv", sr="srp", sk="slk", sl="slv", ja="jpn", ko="kor", zh="chi_sim", ar="ara")
SCRIPT = r"""
ObjC.import('Foundation'); ObjC.import('Vision');
function run(argv) {
  const langs = argv[0].split(','), dir = argv[1], out = [];
  for (const name of argv.slice(2)) {
    const req = $.VNRecognizeTextRequest.alloc.init;
    req.recognitionLevel = 0; req.usesLanguageCorrection = true; req.recognitionLanguages = $(langs);
    const h = $.VNImageRequestHandler.alloc.initWithURLOptions($.NSURL.fileURLWithPath(dir + '/' + name), $({}));
    h.performRequestsError($([req]), null);
    const r = req.results, lines = [];
    for (let i = 0; i < (r.isNil() ? 0 : Number(r.count)); i++) {
      const o = r.objectAtIndex(i), c = o.topCandidates(1).objectAtIndex(0), b = o.boundingBox;
      lines.push([1 - b.origin.y - b.size.height / 2, b.origin.x, b.size.height, c.string.js, Number(c.confidence)]);
    }
    out.push(JSON.stringify([name, lines]));
  }
  return out.join('\n');
}
"""


def _spu_end(d):
    """Anzeigedauer aus den Steuerbefehlen eines DVD-Untertitels in s, oder None"""
    try:
        at, stop = int.from_bytes(d[2:4], "big"), None
        while True:
            delay, nxt, p = int.from_bytes(d[at:at + 2], "big"), int.from_bytes(d[at + 2:at + 4], "big"), at + 4
            while p < len(d) and d[p] != 0xFF:
                if d[p] == 0x02:
                    stop = delay * 1024 / 90000
                p += {0x00: 1, 0x01: 1, 0x02: 1, 0x03: 3, 0x04: 3, 0x05: 7, 0x06: 5}.get(d[p], 1 << 20)
            if nxt <= at or nxt >= len(d):
                return stop
            at = nxt
    except IndexError:
        return None


def _pgs_parts(d, t):
    """Abschnitte eines Blu-ray-Untertitels: trägt die Farbtabelle in t ein (Helligkeit je Nummer, Durchsichtiges ist schwarz). True, wenn er ein neues oder leeres Bild ansagt"""
    p, new = 0, False
    while p + 3 <= len(d):
        kind, n = d[p], int.from_bytes(d[p + 1:p + 3], "big")
        if kind == 0x14:
            for k in range(p + 5, p + 3 + n - 4, 5):
                t[d[k]] = d[k + 1] * d[k + 4] / 255
        new |= kind == 0x16
        p += 3 + n
    return new


def _ink(x):
    """Welche Farbnummer ist die Schrift? Rand und Schatten berühren den Hintergrund, das Innere der Buchstaben kaum."""
    pad = np.pad(x, 1)
    side = np.zeros(x.shape, bool)
    for a in (pad[:-2, 1:-1], pad[2:, 1:-1], pad[1:-1, :-2], pad[1:-1, 2:]):
        side |= a == 0
    best = None
    for k in range(1, 4):
        m = x == k
        n = int(m.sum())
        if n >= max(12, 0.08 * int((x > 0).sum())):
            v = float((m & side).sum()) / n
            if best is None or v < best[0]:
                best = (v, k)
    return x == best[1] if best else x > 0


def pictures(path, rel, say=lambda f: None):
    """[(Beginn, Ende, Bild als 0/255, Schrift schwarz)] einer Bild-Untertitelspur"""
    try:
        import av
    except ImportError:
        raise ValueError("Dafür fehlt PyAV. Es kommt mit der Spracherkennung (faster-whisper).") from None
    out, open_, light = [], None, np.zeros(256, np.float32)
    with av.open(path) as c:
        s = c.streams.subtitles[rel]
        dur = float(c.duration or 0) / 1e6
        first = float(c.start_time or 0) / 1e6 if c.streams.video or c.streams.audio else 0.0       # reine Untertitel-Dateien zählen schon ab Filmbeginn
        for p in c.demux(s):
            if ff.CANCEL.is_set():
                raise ff.Cancelled()
            if p.pts is None or not p.size:
                continue
            t, d = float(p.pts * p.time_base) - first, bytes(p)
            say(min(1.0, t / dur) if dur else 0.0)
            pgs = s.codec_context.name in ("pgssub", "hdmv_pgs_subtitle")
            fresh = pgs and _pgs_parts(d, light)            # in .sup-Dateien kommt jeder Abschnitt einzeln, in MKV alle zusammen
            rects = [u for u in p.decode() if getattr(u, "planes", None) and u.width and u.height]
            if open_ and (fresh or rects) and open_[1] is None:           # der nächste Untertitel oder das leere Bild beendet den vorigen
                open_[1] = t
            if not rects:
                continue
            pics = []
            for u in sorted(rects, key=lambda u: u.y):
                x = np.frombuffer(u.planes[0], np.uint8)
                x = x.reshape(u.height, -1)[:, :u.width]
                if pgs:
                    y = light[x]
                    pics.append(255 - np.clip(y * 255 / max(1.0, y.max()), 0, 255).astype(np.uint8))
                else:
                    pics.append(np.where(_ink(x), 0, 255).astype(np.uint8))
            w = max(q.shape[1] for q in pics)
            img = np.concatenate([np.pad(q, ((12, 12), (16, 16 + w - q.shape[1])), constant_values=255) for q in pics])
            if (img < 128).sum() < 12:
                continue
            end = None if pgs else _spu_end(d)
            if end is None and p.duration:
                end = float(p.duration * p.time_base)
            open_ = [t, t + end if end else None, img]
            out.append(open_)
    return [(a, min(b or a + LONGEST, a + 4 * LONGEST), x) for a, b, x in out]


def _winrt():
    """Bausteine der Texterkennung von Windows oder None. Angesprochen wird sie im eigenen Prozess: Ein fremdes Programm wie PowerShell dafür zu starten, melden Virenscanner"""
    if os.name != "nt":
        return None
    try:
        from winrt.windows.globalization import Language
        from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
        from winrt.windows.media.ocr import OcrEngine
        from winrt.windows.storage.streams import DataWriter
        return Language, BitmapPixelFormat, SoftwareBitmap, OcrEngine, DataWriter
    except (ImportError, OSError) as e:
        ff.dbg(f"[Texterkennung] Windows: {e}")
        return None


def engine():
    """vision (macOS), tesseract, windows oder None"""
    if sys.platform == "darwin" and shutil.which("osascript"):
        return "vision"
    if shutil.which("tesseract"):
        return "tesseract"
    return "windows" if _winrt() else None


OTHER_SCRIPT = {"ru", "uk", "bg", "sr", "el", "ja", "ko", "zh", "th", "ar"}           # hier hilft eine andere eingerichtete Sprache nicht weiter


def _windows(images, lang):
    """Bilder (Graustufen) mit der Texterkennung von Windows lesen: [Text]. Sie kann die Sprachen, die in Windows eingerichtet sind"""
    import asyncio
    Language, Format, Bitmap, Engine, Writer = _winrt()
    want = Language(VISION.get(lang, "en-US"))
    eng = Engine.try_create_from_language(want) if Engine.is_language_supported(want) else None
    if eng is None and lang not in OTHER_SCRIPT:                    # lateinische Schrift liest auch eine andere Sprache, nur Umlaute und Akzente leiden
        eng = Engine.try_create_from_user_profile_languages()
    if eng is None:
        raise ValueError(f"Windows kann {TR.lang_name(lang)} noch nicht lesen. Füge die Sprache in den Windows-Einstellungen unter „Zeit und Sprache“, „Sprache und Region“ hinzu, dann klappt es.")

    async def one(x):
        w = Writer()
        w.write_bytes(np.ascontiguousarray(x).tobytes())
        r = await eng.recognize_async(Bitmap.create_copy_from_buffer(w.detach_buffer(), Format.GRAY8, x.shape[1], x.shape[0]))
        rows = []
        for line in r.lines:
            b = [q.bounding_rect for q in line.words]
            rows.append((min(q.y for q in b), min(q.x for q in b), max(q.height for q in b), line.text))
        return _rows(rows)

    async def all_():
        return [_whole(await one(x), " ".join([await one(_smaller(x, f)) for f in (0.5, 0.7)])) if min(x.shape) >= 40 else await one(x) for x in images]
    return asyncio.run(all_())


def _tall(x):
    """Höhe einer Textzeile in Bildpunkten"""
    ink = np.concatenate([[False], (x < 128).any(1), [False]]).astype(int)
    a, b = np.flatnonzero(np.diff(ink) > 0), np.flatnonzero(np.diff(ink) < 0)
    return int(np.median((b - a)[b - a > 3])) if (b - a > 3).any() else 0


def _smaller(x, f):
    """Bild verkleinert, weich gerechnet"""
    from PIL import Image
    return np.asarray(Image.fromarray(x).resize((max(1, round(x.shape[1] * f)), max(1, round(x.shape[0] * f))), Image.LANCZOS))


def _whole(text, small):
    """Bei engen Schriften trennt Windows große Bilder mitten im Wort („tonig ht“), kleine liest es am Stück: Was dort ein Wort ist, gehört zusammen"""
    bare = lambda w: re.sub(r"\W", "", w).lower()
    known, out = {bare(w) for w in small.split()}, []
    for line in text.split("\n"):
        words, i = line.split(), 0
        while i < len(words):
            n = next((n for n in (4, 3, 2) if i + n <= len(words) and all(re.search(r"\w$", w) for w in words[i:i + n - 1]) and bare("".join(words[i:i + n])) in known
                      and not any(bare(w) in known for w in words[i:i + n])), 1)
            words[i:i + n] = ["".join(words[i:i + n])]
            i += 1
        out.append(" ".join(words))
    return "\n".join(out)


def _rows(lines):
    """Erkannte Stücke in Zeilen ordnen: Was auf gleicher Höhe steht, gehört nebeneinander"""
    rows = []
    for x in sorted(lines):
        if rows and abs(rows[-1][0][0] - x[0]) < 0.5 * min(x[2], rows[-1][0][2]):
            rows[-1].append(x)
        else:
            rows.append([x])
    return "\n".join(" ".join(x[3].strip() for x in sorted(r, key=lambda x: x[1])) for r in rows)


def tidy(t, lang):
    """Übliche Verwechslungen: | und l statt I, Striche am Zeilenanfang"""
    t = re.sub(r"(?<![^\s\"'„»(¿¡-])\|(?=[\s'’a-z]|$)", "I", t)
    if lang == "en":
        t = re.sub(r"(?<![^\s\"'(-])l(?=(['’](m|ll|ve|d)\b)|\s)", "I", t)
        t = re.sub(r"^-\s+(?=[a-z])", "-I ", t, flags=re.M)              # nach dem Strich beginnt ein Satz: Das einzelne I ging im Strich unter
    t = re.sub(r"([¿¡])\s+", r"\1", t)
    t = re.sub(r"^[–—_~]\s*(?=\S)", "- ", t, flags=re.M)
    return "\n".join(x for x in (re.sub(r"\s+", " ", x).strip() for x in t.split("\n")) if x)


def read(images, lang, say=lambda f: None, how=None, sure=None):
    """[Text] zu den Bildern. sure: Liste, die je Bild die kleinste Sicherheit bekommt (0 bis 1, tesseract kennt sie hier nicht)"""
    from PIL import Image
    how = how or engine()
    if not how:
        raise ValueError("Auf diesem Rechner gibt es keine Texterkennung. Installiere tesseract mit der passenden Sprache, dann klappt es.")
    with tempfile.TemporaryDirectory(prefix="dubsplice_") as td:
        names = []
        for i, x in enumerate(images):
            im = Image.fromarray(x)
            k = 3 if x.shape[0] < 200 else 2
            if how == "windows":                    # Vergrößert trennt es mitten im Wort, nur sehr kleine Schrift liest es so besser. Bilder über 2500 Punkte lehnt es ab
                k = max(1, min(2 if _tall(x) < 20 else 1, 2500 // max(x.shape[:2])))
            im.resize((im.width * k, im.height * k), Image.LANCZOS).save(os.path.join(td, f"{i:05d}.png"))
            names.append(f"{i:05d}.png")

        def vision(part):
            r = subprocess.run(["osascript", "-l", "JavaScript", "-", VISION.get(lang, "en-US"), td, *part], input=SCRIPT, capture_output=True, text=True)
            if r.returncode:
                raise RuntimeError("Die Texterkennung von macOS meldet: " + r.stderr.strip()[:200])
            rows = [json.loads(x) for x in r.stdout.split("\n") if x]
            conf.update({n: min((x[4] for x in ls), default=0.0) for n, ls in rows})
            return {n: _rows(ls) for n, ls in rows}

        def tess(part):
            got = {}
            for n in part:
                r = subprocess.run(["tesseract", os.path.join(td, n), "-", "--psm", "6", "-l", TESS.get(lang, "eng")], capture_output=True, text=True, encoding="utf-8")
                if r.returncode:
                    raise RuntimeError("tesseract meldet: " + r.stderr.strip()[:200])
                got[n] = r.stdout.strip()
            return got

        def windows(part):
            return dict(zip(part, _windows([np.asarray(Image.open(os.path.join(td, n)).convert("L")) for n in part], lang)))
        conf = {}
        parts, got = [names[i:i + 25] for i in range(0, len(names), 25)], {}
        with ThreadPoolExecutor(min(4, max(1, ff.cores() // 2))) as ex:
            for k, r in enumerate(ex.map(dict(vision=vision, windows=windows).get(how, tess), parts), 1):
                if ff.CANCEL.is_set():
                    ex.shutdown(cancel_futures=True)
                    raise ff.Cancelled()
                got.update(r)
                say(k / len(parts))
    if sure is not None:
        sure += [conf.get(n, 1.0 if got.get(n) else 0.0) for n in names]
    return [tidy(got.get(n, ""), lang) for n in names]


def join(cues):
    """Gleicher Text direkt hintereinander ist ein Untertitel; leere fallen weg, Überlappungen enden am nächsten"""
    out = []
    for a, b, t in cues:
        if not t:
            continue
        if out and out[-1][2] == t and a - out[-1][1] < 0.15:
            out[-1][1] = max(b, out[-1][1])
        else:
            if out and out[-1][1] > a:
                out[-1][1] = a
            out.append([a, b, t])
    return [tuple(x) for x in out if x[1] - x[0] > 0.05]


def cues(path, rel=None, lang=None, say=lambda f, t="": None):
    """Bild-Untertitelspur einer Datei (Film, .idx, .sup) lesen. Rückgabe: dict(cues=[(von, bis, Text)], lang, n, empty)
    rel: Nummer unter den Untertitelspuren ab 0, sonst die erste mit Bildern. lang: Kürzel, sonst laut Datei oder am Text erkannt."""
    from . import subcheck as SK
    info = ff.probe(path)
    subs = [s for s in info["subs"] if not s["text"]]
    if rel is not None:
        subs = [s for s in subs if s["rel"] == rel]
    if not subs:
        raise ValueError("Diese Datei hat keine Bild-Untertitel." if rel is None else "Diese Spur hat keine Bild-Untertitel.")
    s = subs[0]
    lang = lang or (s["lang"] if s["lang"] != "und" else None)
    lang = TR.lang_from_tag(lang) or lang if lang else None
    if not engine():
        read([], "en")
    try:
        pics = pictures(path, s["rel"], lambda f: say(0.3 * f, "Untertitel-Bilder werden gelesen"))
    except (OSError, ValueError) as e:
        if not type(e).__module__.startswith("av"):
            raise
        raise ValueError("Diese Untertitel-Datei lässt sich nicht lesen. Vielleicht ist sie beschädigt oder stammt von einer HD-DVD.") from None
    if not pics:
        raise ValueError("In dieser Spur stehen keine Untertitel.")
    if lang is None:                        # Probe lesen, am Text erkennen
        mid = [x[2] for x in pics[len(pics) // 4:][:60]]
        lang = SK.language([(0, 0, t) for t in read(mid, "en")]) or "en"
    sure = []
    texts = read([x[2] for x in pics], lang, lambda f: say(0.3 + 0.69 * f, "Text wird erkannt"), sure=sure)
    got = join([(a, b, t) for (a, b, _), t in zip(pics, texts)])
    at = {round(a, 3): (x, s) for (a, _, x), s in zip(pics, sure)}
    return dict(cues=got, shots=[at.get(round(a, 3), (None, 1.0)) for a, *_ in got], lang=lang, n=len(got), empty=sum(not t for t in texts))


def convert(path, rel=None, lang=None, out=None, say=lambda f, t="": None):
    """Wie cues, dazu als .srt neben der Datei gespeichert: out"""
    r = cues(path, rel, lang, say)
    if out is None:
        base, n = f"{os.path.splitext(path)[0]}.{r['lang']}", 1
        while os.path.exists(out := base + (f".{n}" if n > 1 else "") + ".srt"):
            n += 1
    O.write_srt(r["cues"], out)
    say(1.0, "Fertig")
    return dict(r, out=out)


def told(r):
    return f"{r['n']} Untertitel gelesen ({TR.lang_name(r['lang'])})." + (f" {r['empty']} Bilder enthielten keinen lesbaren Text." if r["empty"] else "") + " Einzelne Buchstaben können falsch erkannt sein."
