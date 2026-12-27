"""Werkzeuge für Untertitel, nach demselben Muster wie filetools.py. Eingabe ist eine Untertitel-Datei oder ein Film mit der Nummer der Spur."""
import os
import re
import struct
import sys
import tempfile

from . import ff, filetools as FT, output as O, translate as TR

TEXT = (".srt", ".ass", ".ssa", ".vtt")
ADS = re.compile(r"(https?://|www\.|\b[\w-]+\.(com|org|net|to|tv|info)\b|opensubtitles|subscene|addic7ed|podnapisi|untertitel (von|by|im auftrag)|untertitelung|subtitles? (by|downloaded)|sync(ed|hronized)? (and corrected )?by|korrigiert von|übersetzt von|encoded by|ripped by)", re.I)


def _read(path, q, td, say=lambda f, t="": None):
    """(Zeilen, Sprache, Name ohne Endung) aus einer Datei oder einer Spur des Films"""
    if path.lower().endswith(TEXT):
        if path.lower().endswith(".srt"):
            cues = O.parse_srt(O.read_text_file(path))
        else:
            tmp = os.path.join(td, "u.srt")
            ff.run([ff.FFMPEG, "-v", "error", "-nostdin", "-y", "-i", path, "-c:s", "srt", tmp])
            cues = O.parse_srt(O.read_text_file(tmp))
        bits = os.path.basename(path).lower().split(".")[1:-1]
        lang = next((TR.lang_from_tag(b) for b in reversed(bits) if TR.lang_from_tag(b)), None)
        stem = os.path.splitext(path)[0]
    else:
        info = ff.probe(path)
        s = FT._track(info, q.get("track"), "subs")
        lang, stem = TR.lang_from_tag(s["lang"]), os.path.splitext(path)[0] + (f".{TR.lang_from_tag(s['lang'])}" if TR.lang_from_tag(s["lang"]) else "")
        if s["text"]:
            say(0.1, "Untertitel werden gelesen")
            cues = O.extract_sub_track(path, s["rel"], td)
        else:
            from . import ocr as OC
            cues = OC.cues(path, s["rel"], lang, say)["cues"]
    if not cues:
        raise FT.ToolError("Hier sind keine Untertitel zu lesen.")
    return [c[:3] for c in cues], lang, stem


# ---------------------------------------------------------------------------- Säubern
def clean_text(t, lang=None, sdh=True, ads=True, typos=True):
    """Eine Zeile säubern. Leer: Sie fällt weg"""
    raw = re.sub(r"<[^>]+>|\{[^}]*\}", "", t).strip()
    if ads and ADS.search(raw):
        return ""
    if sdh:
        t = re.sub(r"\[[^\]]*\]", "", t)
        t = re.sub(r"\((?=[^)]*[A-Za-zÄÖÜäöüß])[^)]*\)", lambda m: "" if m[0].upper() == m[0] or raw.startswith("(") and raw.endswith(")") else m[0], t)
        t = re.sub(r"(?m)^(\s*(?:<[^>]+>)?\s*-?\s*)[A-ZÄÖÜ][A-ZÄÖÜ .'’0-9-]{1,24}:\s+", r"\1", t)
        t = re.sub(r"(?m)^\s*[♪♫#\s]+$", "", t)
        t = "\n".join(l for l in t.splitlines() if not re.fullmatch(r"\s*-?\s*\([^)]*\)\s*", re.sub(r"<[^>]+>", "", l)))
    if typos:
        t = t.replace("|", "I").replace("''", '"')
        if lang in ("de", None):
            t = re.sub(r"\bl(hr|hnen|hre|hrem|hren|hrer)\b", r"I\1", t)                                  # auch mitten im Satz groß möglich
            t = re.sub(r"(?m)(^\W*|[.!?…]\s+|[„\"»-]\s*)l(ch|hm|hn|st|n|m)\b", r"\1I\2", t)          # nur am Satzanfang
        if lang == "en":
            t = re.sub(r"(?<![\w'])l(?=\s|'(?:m|ll|ve|d)\b)", "I", t)
        t = re.sub(r"[ \t]+([,.;:!?])(?!\.)", r"\1", t) if lang != "fr" else t
        t = re.sub(r"[ \t]{2,}", " ", t)
    lines = [l.strip() for l in t.splitlines()]
    lines = [l for l in lines if re.search(r"\w", re.sub(r"<[^>]+>", "", l)) or "♪" in l]
    return "\n".join(lines)


def clean(path, q, say):
    with tempfile.TemporaryDirectory(prefix="dubsplice_") as td:
        cues, lang, stem = _read(path, q, td, say)
    o = {k: q.get(k, True) for k in ("sdh", "ads", "typos")}
    out, changed, gone, show = [], 0, 0, []
    for a, b, t in cues:
        n = clean_text(t, lang, **o)
        if not n:
            gone += 1
            if len(show) < 12:
                show.append(f"{ff.fmt_time(a, ms=False)} entfernt: " + " / ".join(t.splitlines())[:90])
            continue
        if n != t:
            changed += 1
            if len(show) < 12:
                show.append(f"{ff.fmt_time(a, ms=False)}: " + " / ".join(n.splitlines())[:90])
        out.append((a, b, n))
    if not gone and not changed:
        return dict(text="Diese Untertitel sind schon sauber.", out=None)
    if not out:
        raise FT.ToolError("Danach bliebe keine Zeile übrig, deshalb wurde nichts geschrieben.")
    p = FT.fresh(stem + ".sauber.srt")
    O.write_srt(out, p)
    return dict(text=f"{changed} Zeilen verbessert, {gone} entfernt.", out=p, lines=show)


# ---------------------------------------------------------------------------- Zwei Sprachen
def merge(A, B):
    """Oben A, darunter kursiv, was in B zur selben Zeit steht. Zeilen von B ohne Gegenstück bekommen einen eigenen Eintrag"""
    use = [[] for _ in A]
    alone = []
    for b in B:
        best, k = 0.0, None
        for i, a in enumerate(A):
            if a[0] > b[1]:
                break
            over = min(a[1], b[1]) - max(a[0], b[0])
            if over > best:
                best, k = over, i
        if k is not None and best >= 0.3 * min(b[1] - b[0], A[k][1] - A[k][0]):
            use[k].append(b)
        else:
            alone.append(b)
    flat = lambda t: " ".join(re.sub(r"<[^>]+>|\{[^}]*\}", "", t).split())
    out = [(a[0], a[1], flat(a[2]) + "".join(f"\n<i>{flat(b[2])}</i>" for b in ([(0, 0, " ".join(x[2] for x in u))] if u else []))) for a, u in zip(A, use)]
    return sorted(out + [(b[0], b[1], f"<i>{flat(b[2])}</i>") for b in alone])


def two(path, q, say):
    other = str(q.get("file") or "")
    if not other and path.lower().endswith(TEXT):
        raise FT.ToolError("Wähle zuerst die zweite Untertitel-Datei.")
    with tempfile.TemporaryDirectory(prefix="dubsplice_") as td:
        A, la, stem = _read(path, q, td, say)
        B, lb, _ = _read(other or path, dict(track=q.get("second")), td, say)
    out = merge(A, B)
    p = FT.fresh(re.sub(r"\.[a-z]{2,3}$", "", stem) + f".{la or 'xx'}-{lb or 'xx'}.srt")
    O.write_srt(out, p)
    return dict(text=f"{len(out)} Einträge mit beiden Sprachen gespeichert.", out=p)


# ---------------------------------------------------------------------------- Forced
def forced(path, q, say):
    """Nur die Zeilen, bei denen in der Tonspur eine andere Sprache gesprochen wird"""
    from . import control as CT, dubs as DU
    info = ff.probe(path)
    a = FT._track(info, q.get("sound"))
    want = TR.lang_from_tag(a["lang"])
    with tempfile.TemporaryDirectory(prefix="dubsplice_") as td:
        cues, lang, stem = _read(path, q, td, say)
    want = want or lang or "de"
    say(0.2, "Die Tonspur wird gelesen")
    x = ff.read_all_mono(path, a["rel"], DU.SR)
    v = CT.voice(x)
    if v is None:
        raise FT.ToolError("Dafür braucht DubSplice die Spracherkennung. Sie lässt sich unter „Einstellungen“ laden.")
    found = DU.language_map(x, v, progress=lambda f: say(0.3 + 0.65 * f, "Gesprochene Sprache wird erkannt"), every=25.0)
    where = [(t, w) for t, w, _ in DU.foreign_spans(found, want)]
    out = O.forced_cues(cues, where, 0.0)
    if not out:
        return dict(text=f"In dieser Tonspur wird überall {TR.lang_name(want)} gesprochen, soweit es sich erkennen lässt.", out=None)
    p = FT.fresh(re.sub(r"\.forced$", "", stem) + ".forced.srt")
    O.write_srt(out, p)
    return dict(text=f"{len(out)} von {len(cues)} Zeilen sind nötig.", out=p, lines=[f"{ff.fmt_time(u, ms=False)} bis {ff.fmt_time(w, ms=False)}" for u, w in where[:20]])


def music(x, sr, voice, hz):
    """Stellen mit Musik, in denen niemand spricht: [(von, bis)]. Musik hat Töne, die stehen bleiben, Geräusche haben das nicht"""
    import numpy as np
    n, hop = 4096, sr // 2
    if len(x) < 10 * hop:
        return []
    idx = np.arange(0, len(x) - n, hop)
    L = []
    for i in idx:
        s = np.log(np.abs(np.fft.rfft(x[i:i + n] * np.hanning(n)))[40:1200] + 1e-4)
        L.append(s - np.convolve(np.pad(s, 15, mode="edge"), np.ones(31) / 31, "valid"))
    L = np.array(L)
    Z = L / (np.linalg.norm(L, axis=1, keepdims=True) + 1e-6)
    alike = np.concatenate([[0], (Z[1:] * Z[:-1]).sum(1)])
    lev = np.array([20 * np.log10(np.sqrt((x[i:i + hop] ** 2).mean()) + 1e-6) for i in idx])
    talk = np.array([(voice[int(i / sr * hz):int((i + hop) / sr * hz)] > 0.5).mean() if len(voice[int(i / sr * hz):int((i + hop) / sr * hz)]) else 0 for i in idx])
    on = (np.convolve(np.pad(alike, 2, mode="edge"), np.ones(5) / 5, "valid") > 0.3) & (lev > -45) & (np.convolve(np.pad(talk, 1, mode="edge"), np.ones(3) / 3, "valid") < 0.2)
    e = np.flatnonzero(np.diff(np.concatenate([[0], on.astype(int), [0]])))
    return [(a * 0.5, b * 0.5) for a, b in zip(e[::2], e[1::2]) if b - a >= 8]


def heard(path, q, say):
    """Untertitel für Hörgeschädigte: Mitschrift einer Tonspur, dazu Hinweise auf Musik"""
    from . import control as CT, transcript as TS
    info = ff.probe(path)
    a = FT._track(info, q.get("sound"))
    lang = str(q.get("lang") or "") or TR.lang_from_tag(a["lang"])
    if not lang:
        raise FT.ToolError("Welche Sprache wird gesprochen? Wähle sie aus.")
    cues = TS.write(path, a["rel"], lang, "small", lambda t: None, lambda f: say(0.05 + 0.75 * f, "Der Ton wird mitgeschrieben"))
    say(0.82, "Musik wird gesucht")
    x = ff.read_all_mono(path, a["rel"], 8000)
    v = CT.voice(x)
    word = {"de": "Musik", "en": "music", "fr": "musique", "es": "música", "it": "musica", "nl": "muziek"}.get(lang, "music")
    spots = [(u, w) for u, w in (music(x, 8000, v, CT.HZ) if v is not None else []) if not any(c[0] < u + 3 and c[1] > u for c in cues)]
    late = a["start_time"] - info["start_time"]
    out = sorted([(c[0] + late, c[1] + late, c[2]) for c in cues] + [(u + late, min(w, u + 3.5) + late, f"[{word}]") for u, w in spots])
    if not out:
        raise FT.ToolError("In dieser Tonspur wird nicht gesprochen.")
    p = FT.fresh(f"{os.path.splitext(path)[0]}.{lang}.sdh.srt")
    O.write_srt(out, p)
    return dict(text=f"{len(cues)} Zeilen mitgeschrieben, {len(spots)} Mal Musik vermerkt. Einzelne Wörter können falsch verstanden sein.", out=p)


# ---------------------------------------------------------------------------- Umwandeln
def convert(path, q, say):
    form = q.get("format") or "srt"
    with tempfile.TemporaryDirectory(prefix="dubsplice_") as td:
        cues, lang, stem = _read(path, q, td, say)
        p = FT.fresh(f"{stem}.{form}")
        if form == "srt":
            O.write_srt([(a, b, re.sub(r"\{[^}]*\}|</?font[^>]*>", "", t)) for a, b, t in cues], p)
        else:
            tmp = os.path.join(td, "x.srt")
            O.write_srt(cues, tmp)
            ff.run([ff.FFMPEG, "-v", "error", "-nostdin", "-y", "-i", tmp, p])
    say(1.0, "Fertig")
    return dict(text=f"{len(cues)} Untertitel als {form.upper()} gespeichert.", out=p)


# ---------------------------------------------------------------------------- Schriften
def font_names(path):
    """Namen in einer TTF-, OTF- oder TTC-Datei, klein geschrieben"""
    out = set()
    try:
        with open(path, "rb") as f:
            d = f.read(16)
            starts = [0]
            if d[:4] == b"ttcf":
                f.seek(0)
                n = struct.unpack(">4sHHI", f.read(12))[3]
                starts = struct.unpack(f">{min(n, 60)}I", f.read(4 * min(n, 60)))
            elif d[:4] not in (b"\0\1\0\0", b"OTTO", b"true"):
                return out
            for s in starts:
                f.seek(s + 4)
                tables = struct.unpack(">H", f.read(2))[0]
                f.seek(s + 12)
                rows = [struct.unpack(">4sIII", f.read(16)) for _ in range(min(tables, 80))]
                at = next((r[2] for r in rows if r[0] == b"name"), None)
                if at is None:
                    continue
                f.seek(at)
                _, count, store = struct.unpack(">HHH", f.read(6))
                recs = [struct.unpack(">HHHHHH", f.read(12)) for _ in range(min(count, 400))]
                for plat, _, _, kind, length, off in recs:
                    if kind in (1, 4, 16):
                        f.seek(at + store + off)
                        x = f.read(min(length, 400))
                        out.add(x.decode("utf-16-be" if plat in (0, 3) else "mac_roman", "ignore").strip().lower())
    except (OSError, struct.error):
        pass
    return out - {""}


def _font_dirs():
    home = os.path.expanduser("~")
    return {"darwin": ["/System/Library/Fonts", "/Library/Fonts", home + "/Library/Fonts"], "win32": [os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"), os.path.join(home, "AppData", "Local", "Microsoft", "Windows", "Fonts")]}.get(sys.platform, ["/usr/share/fonts", "/usr/local/share/fonts", home + "/.fonts", home + "/.local/share/fonts"])


def used_fonts(text):
    """Schriften, die eine ASS-Datei braucht"""
    out, inside, col = set(), False, 1
    for l in text.splitlines():
        if l.startswith("["):
            inside = "styles" in l.lower()
        elif inside and l.lower().startswith("format:"):
            cols = [x.strip().lower() for x in l.split(":", 1)[1].split(",")]
            col = cols.index("fontname") if "fontname" in cols else 1
        elif inside and l.lower().startswith("style:"):
            x = l.split(":", 1)[1].split(",")
            if len(x) > col:
                out.add(x[col].strip().lstrip("@"))
    return (out | {m.strip().lstrip("@") for m in re.findall(r"\\fn([^\\}]+)", text)}) - {""}


def fonts(path, q, say):
    """Fehlen einer MKV mit ASS-Untertiteln Schriften? Auf Wunsch einbetten, was auf diesem Rechner liegt"""
    info = ff.probe(path)
    need, have = set(), set()
    with tempfile.TemporaryDirectory(prefix="dubsplice_") as td:
        for s in info["subs"]:
            if s["codec"] in ("ass", "ssa"):
                p = os.path.join(td, f"{s['rel']}.ass")
                ff.run([ff.FFMPEG, "-v", "error", "-nostdin", "-y", "-i", path, "-map", f"0:s:{s['rel']}", "-c", "copy", p])
                need |= used_fonts(O.read_text_file(p))
        if not need:
            raise FT.ToolError("Diese Datei hat keine gestalteten Untertitel (ASS).")
        n = len(ff.run([ff.FFPROBE, "-v", "error", "-select_streams", "t", "-show_entries", "stream=index", "-of", "csv=p=0", path]).stdout.split())
        for k in range(n):                      # eingebettete Schriften auspacken und ihre Namen lesen
            p = os.path.join(td, f"a{k}")
            ff.run([ff.FFMPEG, "-v", "error", "-nostdin", "-y", f"-dump_attachment:t:{k}", p, "-i", path, "-t", "0", "-f", "null", "-"], check=False)
            if os.path.isfile(p):
                have |= font_names(p)
    gone = sorted(x for x in need if x.lower() not in have)
    if not gone:
        return dict(text="Alle nötigen Schriften stecken in der Datei.", out=None, lines=sorted(need))
    say(0.2, "Schriften werden gesucht")
    here = {}
    for d in _font_dirs():
        for r, _, names in os.walk(d):
            for f in names:
                if f.lower().endswith((".ttf", ".otf", ".ttc")):
                    for x in font_names(os.path.join(r, f)):
                        here.setdefault(x, os.path.join(r, f))
    lines = [f"{x}: " + ("liegt auf diesem Rechner" if x.lower() in here else "fehlt auch auf diesem Rechner") for x in gone]
    put = sorted({here[x.lower()] for x in gone if x.lower() in here})
    if not q.get("embed") or not put:
        return dict(text=f"{len(gone)} Schriften fehlen in der Datei.", out=None, lines=lines)
    more = [z for k, p in enumerate(put) for z in ("-attach", p, f"-metadata:s:t:{n + k}", "mimetype=" + ("application/x-truetype-font" if not p.lower().endswith(".otf") else "application/vnd.ms-opentype"), f"-metadata:s:t:{n + k}", f"filename={os.path.basename(p)}")]
    out = FT._make(["-i", path, "-map", "0:V?", "-map", "0:a?", "-map", "0:s?", "-map", "0:t?", "-c", "copy", *FT._subs(info), *FT.KEEP, *more], FT.beside(path, "mit Schriften", ".mkv"), info["duration"], say, "Film wird geschrieben", 0.9 * info["duration"])
    return dict(text=f"{len(put)} Schriften eingebettet." + (f" {len(gone) - sum(x.lower() in here for x in gone)} fehlen weiter." if any(x.lower() not in here for x in gone) else ""), out=out, lines=lines)


F = FT.F
SUB = F("track", "Nummer der Untertitelspur", "number", value=1)
TOOLS = dict(
    subclean=dict(name="Untertitel säubern", group="Untertitel", text="Entfernt Hinweise für Hörgeschädigte, Werbezeilen und typische Lesefehler. Geht mit einer Untertitel-Datei oder einem Film.", run=clean, go="Säubern", subs=True,
                  fields=[SUB, F("sdh", "Hinweise wie [Musik] und Sprechernamen", "flag", value=True), F("ads", "Werbung und Internetadressen", "flag", value=True), F("typos", "Lesefehler wie „lch“ statt „Ich“", "flag", value=True)]),
    subtwo=dict(name="Zweisprachige Untertitel", group="Untertitel", text="Zeigt zwei Sprachen übereinander, zum Beispiel zum Sprachenlernen. Beide Untertitel müssen zur selben Fassung gehören.", run=two, go="Zusammenlegen", subs=True,
                fields=[F("track", "Nummer der oberen Spur", "number", value=1), F("file", "Zweite Untertitel-Datei, leer für eine Spur aus dem Film", "subs"), F("second", "Nummer der unteren Spur", "number", value=2)]),
    subforced=dict(name="Forced herauslösen", group="Untertitel", text="Behält aus vollen Untertiteln nur die Zeilen, bei denen im Film eine andere Sprache gesprochen wird.", run=forced, go="Herauslösen", fields=[SUB, F("sound", "Tonspur, die du hörst", "track")]),
    subheard=dict(name="Für Hörgeschädigte", group="Untertitel", text="Schreibt mit, was in einer Tonspur gesagt wird, und vermerkt Musik. Alles rechnet auf deinem Rechner, das dauert je Film einige Minuten.", run=heard, go="Mitschreiben", fields=[F("sound", "Tonspur, die du hörst", "track"), F("lang", "Sprache", "lang")]),
    subconvert=dict(name="Untertitel umwandeln", group="Untertitel", text="Macht aus Bild-Untertiteln einer DVD oder Blu-ray Text, oder aus ASS eine SRT-Datei.", run=convert, go="Umwandeln", subs=True, fields=[SUB, F("format", "Neues Format", "choice", options=[("srt", "SRT"), ("ass", "ASS"), ("vtt", "VTT")])]),
    fonts=dict(name="Schriften prüfen", group="Untertitel", text="Gestaltete Untertitel (ASS) brauchen ihre Schriften in der Datei. DubSplice nennt, was fehlt, und bettet ein, was auf deinem Rechner liegt.", run=fonts, go="Prüfen", fields=[F("embed", "Fehlende gleich einbetten", "flag")]),
)
FT.TOOLS.update(TOOLS)
