"""Kleine Werkzeuge für einzelne Dateien, alle nach demselben Muster: Datei und Angaben hinein, eine neue Datei daneben, die Quelle bleibt unverändert.

Jedes Werkzeug beschreibt sich in TOOLS selbst (Name, Erklärung, Felder). Daraus entstehen die Seite im Browser, die Kommandozeile und die Abläufe."""
import base64
import json
import os
import re
import subprocess
import tempfile
import threading
import time
from html import escape

from . import archive as AR, aspect as AP, cleanup as CU, clip as CL, ff, output as O, parts as PA, picture as PIC, store as ST, techinfo as TI, trackrules as TRR, tracksort as TSO, translate as TR

AUDIO = {"AC3": ("ac3", "ac3"), "E-AC3": ("eac3", "eac3"), "AAC": ("aac", "m4a"), "FLAC": ("flac", "flac"), "MP3": ("libmp3lame", "mp3"), "WAV": ("pcm_s16le", "wav")}
SOUND_END = {"ac3": "ac3", "eac3": "eac3", "aac": "m4a", "mp3": "mp3", "mp2": "mp2", "flac": "flac", "dts": "dts", "truehd": "thd", "opus": "opus", "vorbis": "ogg"}
SUB_END = {"subrip": "srt", "mov_text": "srt", "ass": "ass", "ssa": "ass", "webvtt": "vtt", "hdmv_pgs_subtitle": "sup"}
PAL = 25 * 1001 / 24000


class ToolError(ValueError):
    """Fehler, dessen Text der Nutzer sehen soll"""


# ---------------------------------------------------------------------------- Hilfen
def fresh(path):
    """Freier Name neben der Datei"""
    stem, ext = os.path.splitext(path)
    n = 2
    while os.path.exists(path):
        path, n = f"{stem} {n}{ext}", n + 1
    return path


def beside(path, what, ext=None):
    stem, old = os.path.splitext(path)
    return fresh(f"{stem} - {what}{ext or old}")


def _box(path):
    """Behälter für die neue Datei: was MKV nicht ist, wird MKV, außer es geht verlustlos im eigenen"""
    return ".mkv"


def _make(cmd, out, dur, say, what, least=0.0):
    """ffmpeg schreibt erst unter einem Zwischennamen. least: So lang muss das Ergebnis mindestens sein"""
    part = out + ".neu" + os.path.splitext(out)[1]
    try:
        ff.run_progress([ff.FFMPEG, "-v", "error", "-nostdin", "-y", *cmd, part], dur, lambda f: say(0.02 + 0.96 * f, what))
        if not os.path.isfile(part) or not os.path.getsize(part) or least and ff.probe(part)["duration"] < least:
            raise ToolError("Die neue Datei ist unvollständig und wurde verworfen. Die Quelle ist unverändert.")
        os.replace(part, out)
    finally:
        if os.path.exists(part):
            os.remove(part)
    say(1.0, "Fertig")
    return out


def _track(info, k, kind="audio"):
    """Spur nach ihrer Nummer ab 1"""
    xs = info[kind]
    if not 1 <= int(k or 1) <= len(xs):
        raise ToolError("Diese Tonspur gibt es nicht." if kind == "audio" else "Diese Untertitelspur gibt es nicht.")
    return xs[int(k or 1) - 1]


def _num(v, name, lo, hi):
    try:
        x = float(str(v).replace(",", "."))
    except ValueError:
        x = None
    if x is None or not lo <= x <= hi:
        raise ToolError(f"{name}: Bitte eine Zahl zwischen {lo:g} und {hi:g} angeben.")
    return x


def _time(v, name):
    t = CL.parse(str(v or "").strip()) if str(v or "").strip() else None
    if t is None:
        raise ToolError(f"{name}: Bitte eine Zeit angeben, zum Beispiel 0:12:30.")
    return float(t)


def _subs(info, first=0):
    """Untertitel aus einer MP4 müssen für die MKV umgewandelt werden"""
    return [z for k, s in enumerate(info["subs"]) if s["codec"] == "mov_text" for z in (f"-c:s:{first + k}", "srt")]


KEEP = ["-map_chapters", "0", "-default_mode", "infer_no_subs"]


def _with_track(film, info, new, out, lang, title, say, keep=None, at=0.0, extra=()):
    """Film mit einer zusätzlichen Tonspur vorn. keep: diese bisherigen Tonspuren bleiben (alle, wenn None)"""
    old = [a["rel"] for a in info["audio"] if keep is None or a["rel"] in keep]
    cmd = ["-i", film, "-itsoffset", f"{at:.6f}", "-i", new, "-map", "0:V?", "-map", "1:a:0", *[z for k in old for z in ("-map", f"0:a:{k}")], "-map", "0:s?", "-map", "0:t?", "-c", "copy", *_subs(info), *KEEP,
           "-metadata:s:a:0", f"language={TR.iso3(lang) if lang else 'und'}", "-metadata:s:a:0", f"title={title}", "-disposition:a:0", "default", *[z for n in range(len(old)) for z in (f"-disposition:a:{n + 1}", "0")], *extra]
    return _make(cmd, out, info["duration"], say, "Film wird geschrieben", 0.9 * info["duration"])


def keyframes(path, a, b):
    """Zeiten der Schlüsselbilder zwischen a und b, bezogen auf den Beginn der Datei"""
    r = ff.run([ff.FFPROBE, "-v", "error", "-select_streams", "v:0", "-skip_frame", "nokey", "-read_intervals", f"{max(0.0, a):.2f}%{b:.2f}", "-show_entries", "frame=best_effort_timestamp_time", "-of", "csv=p=0", path]).stdout
    start = ff.probe(path)["start_time"]
    return sorted(float(x.strip(" ,")) - start for x in r.split() if re.fullmatch(r"[\d.]+,?", x.strip()))


# ---------------------------------------------------------------------------- Kapitel
def _clock(t):
    """Zeit so genau wie nötig: 0:02:44 oder 0:02:44.3"""
    return re.sub(r"\.?0+$", "", ff.fmt_time(t)) if abs(t - round(t)) >= 0.0005 else ff.fmt_time(round(t), ms=False)


def chapters_text(chs):
    return "\n".join(f"{_clock(c['start'])} {c['title']}".rstrip() for c in chs)


def _chapter_file(folder, rows, dur):
    """Kapitel für ffmpeg. rows: [(Beginn, Name)]"""
    clean = lambda x: re.sub(r"([=;#\\])", r"\\\1", x)
    meta = os.path.join(folder, "k.txt")
    with open(meta, "w", encoding="utf-8") as f:
        f.write(";FFMETADATA1\n")
        for (a, name), b in zip(rows, [t for t, _ in rows[1:]] + [dur]):
            f.write(f"[CHAPTER]\nTIMEBASE=1/1000\nSTART={round(a * 1000)}\nEND={round(max(b, a + 0.001) * 1000)}\ntitle={clean(name)}\n")
    return meta


def chapters_read(path, how):
    """Text für das Feld: vorhandene Kapitel, alle zehn Minuten, oder an Szenenwechseln in der Nähe davon"""
    info = ff.probe(path)
    if how == "read":
        return chapters_text([c for c in info["chapters"] if c["start"] < info["duration"]]) or "0:00:00 Kapitel 1"
    dur = info["duration"]
    marks = [t for t in (600.0 * k for k in range(1, 100)) if t < dur - 120]
    if how == "scenes" and info["video"]:
        import numpy as np
        w, h = 32, 18
        out = []
        for t in marks:                         # rund um jede Marke: der dunkelste Augenblick, sonst der größte Bildwechsel
            r = ff.popen([ff.FFMPEG, "-v", "error", "-nostdin", "-ss", f"{t - 60:.2f}", "-t", "120", "-skip_frame", "nokey", "-i", path, "-map", "0:V:0", "-vf", f"scale={w}:{h},format=gray,showinfo", "-fps_mode", "passthrough", "-f", "rawvideo", "pipe:1"], stdout=-1, stderr=-1, **ff._POPEN_KW)
            raw, _ = r.communicate()
            F = np.frombuffer(raw[:len(raw) // (w * h) * w * h], np.uint8).reshape(-1, w * h).astype(float)
            T = keyframes(path, t - 60, t + 60)
            n = min(len(F), len(T))
            if n < 3:
                out.append(t)
                continue
            F, T = F[-n:], T[-n:]
            dark, jump = F.mean(1), np.abs(np.diff(F, axis=0)).mean(1)
            out.append(T[int(dark.argmin())] if dark.min() < 20 else T[int(jump.argmax()) + 1])
        marks = sorted({round(t, 1) for t in out})
    return chapters_text([dict(start=t, title=f"Kapitel {n}") for n, t in enumerate([0.0, *marks], 1)])


def chapters(path, q, say):
    info = ff.probe(path)
    rows = []
    for l in str(q.get("chapters") or "").splitlines():
        if not l.strip():
            continue
        m = re.match(r"\s*(\d+(?::\d+){0,2}(?:[.,]\d+)?)\s*[-–]?\s*(.*)$", l)
        t = CL.parse(m[1]) if m else None
        if t is None or t > info["duration"]:
            raise ToolError(f"Diese Zeile verstehe ich nicht: {l.strip()[:60]}")
        rows.append((float(t), m[2].strip() or f"Kapitel {len(rows) + 1}"))
    rows.sort()
    if len({t for t, _ in rows}) < len(rows):
        raise ToolError("Zwei Kapitel beginnen zur selben Zeit.")
    with tempfile.TemporaryDirectory(prefix="dubsplice_") as td:
        meta = _chapter_file(td, rows, info["duration"])
        out = _make(["-i", path, "-i", meta, "-map", "0:V?", "-map", "0:a?", "-map", "0:s?", "-map", "0:t?", "-c", "copy", *_subs(info), "-map_metadata", "0", "-map_chapters", "1", "-default_mode", "infer_no_subs"], beside(path, "Kapitel", _box(path)), info["duration"], say, "Film wird geschrieben", 0.9 * info["duration"])
    return dict(text=f"{len(rows)} Kapitel geschrieben." if rows else "Alle Kapitel entfernt.", out=out)


# ---------------------------------------------------------------------------- Ton
def shift(path, q, say):
    info = ff.probe(path)
    a, ms = _track(info, q.get("track")), _num(q.get("ms"), "Verschiebung", -600000, 600000)
    if not ms:
        raise ToolError("Um wie viele Millisekunden soll der Ton verschoben werden?")
    al = [z for x in info["audio"] for z in ("-map", f"{1 if x is a or q.get('all') else 0}:a:{x['rel']}")]
    out = _make(["-i", path, "-itsoffset", f"{ms / 1000:.6f}", "-i", path, "-map", "0:V?", *al, "-map", "0:s?", "-map", "0:t?", "-c", "copy", *_subs(info), *KEEP], beside(path, f"Ton {ms:+.0f} ms", _box(path)), info["duration"], say, "Film wird geschrieben", 0.9 * info["duration"])
    return dict(text=f"Der Ton kommt jetzt {abs(ms):.0f} ms {'später' if ms > 0 else 'früher'}.", out=out)


_late = {}


def on_time(form, channels, rate):
    """Filter, der die Verzögerung des Encoders ausgleicht. Bis ffmpeg 8 beginnt AC3 sonst 5 ms zu spät, neuere gleichen das selbst aus. Gemessen wird einmal"""
    codec = {"AC3": "ac3", "E-AC3": "eac3"}.get(form)
    if not codec:
        return []
    key = form, channels, rate
    if key not in _late:
        import numpy as np
        from . import analysis as A
        _late[key] = 0.0
        try:
            with tempfile.TemporaryDirectory(prefix="dubsplice_") as td:
                x = np.zeros(2 * rate, np.float32)
                x[rate // 2:3 * rate // 2] = np.random.default_rng(0).standard_normal(rate) * 0.2 * np.hanning(rate)
                p = os.path.join(td, "probe.mka")
                subprocess.run([ff.FFMPEG, "-v", "error", "-y", "-f", "f32le", "-ar", str(rate), "-ac", "1", "-i", "pipe:0", "-c:a", codec, "-ac", str(channels), p], input=x.tobytes(), check=True, capture_output=True, **ff._POPEN_KW)
                y, m = ff.read_all_mono(p, 0, rate), rate // 5
                a, b = rate // 2 + rate // 10, 3 * rate // 2 - rate // 10
                lag, sure = A.gcc_lag(x[a:b], y[a - m:b + m], rate)
                if sure > 6:
                    _late[key] = (lag - m) / rate
        except (subprocess.SubprocessError, RuntimeError, OSError, ValueError) as e:
            ff.dbg(f"[Encoder] {e}")
    return [f"atrim=start={_late[key]:.6f}", "asetpts=PTS-STARTPTS"] if _late[key] > 0.0005 else []


def convert(path, q, say):
    info = ff.probe(path)
    a, form = _track(info, q.get("track")), q.get("format") or "AC3"
    codec, ext = AUDIO[form]
    many = min(a["channels"], 2 if form == "MP3" or q.get("stereo") else 6 if form in ("AC3", "E-AC3") else 8)
    rate = [] if form in ("FLAC", "WAV") else ["-b:a", f"{int(q.get('kbit') or 0) or {1: 128, 2: 256}.get(many, 640)}k"]
    pre = [*ff.gap_filter(path, a["rel"]), *on_time(form, many, a["sample_rate"] if a["sample_rate"] in (32000, 44100, 48000) else 48000)]
    enc = [*(["-af", ",".join(pre)] if pre else []), "-c:a", codec, *rate, "-ac", str(many)]
    if form in ("AC3", "MP3") and a["sample_rate"] not in (32000, 44100, 48000):
        enc += ["-ar", "48000"]
    if q.get("alone") or not info["video"]:
        out = _make(["-i", path, "-map", f"0:a:{a['rel']}", "-vn", *enc], beside(path, form, "." + ext), info["duration"], say, "Ton wird umgewandelt")
        return dict(text=f"Tonspur als {form} gespeichert.", out=out)
    with tempfile.TemporaryDirectory(prefix="_ton_", dir=os.path.dirname(os.path.abspath(path))) as td:
        new = _make(["-i", path, "-map", f"0:a:{a['rel']}", "-vn", *enc], os.path.join(td, "neu.mka"), info["duration"], lambda f, t="": say(0.6 * f, t), "Ton wird umgewandelt")
        n = ff.probe(new)["audio"][0]
        lang = TR.lang_from_tag(a["lang"])
        title = " ".join(filter(None, (TR.lang_name(lang) if lang else "", TSO.kind(n), TSO.places(n))))
        out = _with_track(path, info, new, beside(path, form, _box(path)), lang, title, lambda f, t="": say(0.6 + 0.4 * f, t), None if q.get("keep", True) else {x["rel"] for x in info["audio"] if x is not a}, a["start_time"] - info["start_time"])
    return dict(text=f"Neue Tonspur in {form}, sie steht vorn." + (" Die bisherige ist noch dabei." if q.get("keep", True) else ""), out=out)


def fit(path, q, say):
    """Einzelne Tondatei im Tempo an den Film anpassen und einsetzen"""
    info, snd = ff.probe(path), str(q.get("file") or "")
    if not os.path.isfile(snd):
        raise ToolError("Wähle zuerst die Tondatei.")
    s = ff.probe(snd)
    if not s["audio"]:
        raise ToolError("In der gewählten Datei ist kein Ton.")
    a, have = s["audio"][0], s["duration"]
    k = {"slow": 1 / PAL, "fast": PAL, "same": 1.0}.get(q.get("tempo") or "auto")
    if k is None:                               # nach der Länge: eines der üblichen Verhältnisse, sonst genau passend
        want = info["duration"] / have
        k = next((x for x in (1.0, 1 / PAL, PAL) if abs(want / x - 1) < 0.004), want)
        if abs(k - 1) > 0.06:
            raise ToolError(f"Die Tondatei ist {ff.fmt_time(have, ms=False)} lang, der Film {ff.fmt_time(info['duration'], ms=False)}. Das ist mehr als ein anderes Tempo, hier fehlen Szenen. Dafür ist „Neuer Film“ da.")
    lang = str(q.get("lang") or "") or TR.lang_from_tag(a["lang"])
    flt = [] if abs(k - 1) < 1e-6 else [f"atempo={1 / k:.8f}"] if q.get("pitch") else [f"asetrate={round(a['sample_rate'] / k)}", f"aresample={a['sample_rate']}"]
    with tempfile.TemporaryDirectory(prefix="_ton_", dir=os.path.dirname(os.path.abspath(path))) as td:
        new = snd
        if flt:
            new = _make(["-i", snd, "-map", "0:a:0", "-vn", "-af", ",".join(flt + (on_time("AC3", a["channels"], a["sample_rate"]) if a["channels"] <= 6 else [])), *(["-c:a", "ac3", "-b:a", "448k" if a["channels"] > 2 else "256k"] if a["channels"] <= 6 else ["-c:a", "flac"])], os.path.join(td, "neu.mka"), have * k, lambda f, t="": say(0.6 * f, t), "Tempo wird angeglichen")
        out = _with_track(path, info, new, beside(path, "mit Ton", _box(path)), lang, TR.lang_name(lang) if lang else "", lambda f, t="": say(0.6 + 0.4 * f, t), None, _num(q.get("ms") or 0, "Verschiebung", -600000, 600000) / 1000)
    return dict(text=(f"Tempo um {abs(k - 1) * 100:.2f} % {'verlangsamt' if k > 1 else 'beschleunigt'}, " if flt else "Das Tempo passt schon, ").replace(".", ",") + "die Tonspur steht vorn im Film.", out=out)


def louder(path, q, say):
    """Alle Dateien eines Ordners auf dieselbe Lautheit bringen"""
    goal = _num(q.get("lufs") or -23, "Lautheit", -40, -10)
    files = [p for p in TSO.find(path) if " - gleich laut" not in p]
    got, outs = [], []
    for n, p in enumerate(files):
        say(0.4 * n / len(files), "Lautheit wird gemessen")
        info = ff.probe(p)
        if info["audio"]:
            r = ff.run([ff.FFMPEG, "-hide_banner", "-nostdin", "-i", p, "-map", "0:a:0", "-vn", "-af", "ebur128=peak=true:framelog=quiet", "-f", "null", "-"]).stderr
            i, tp = re.findall(r"I:\s+(-?[\d.]+) LUFS", r), re.findall(r"Peak:\s+(-?[\d.]+) dBFS", r)
            if i:
                got.append((p, info, float(i[-1]), float(tp[-1]) if tp else 0.0))
    if not got:
        raise ToolError("Hier liegen keine Filme mit Ton.")
    lines = []
    for n, (p, info, i, tp) in enumerate(got):
        g = min(goal - i, -1.0 - tp) if goal > i else goal - i          # lauter nur, solange nichts übersteuert
        lines.append(f"{os.path.basename(p)}: {i:.1f} LUFS, {g:+.1f} dB".replace(".", ",") if abs(g) >= 1 else f"{os.path.basename(p)}: {i:.1f} LUFS, passt".replace(".", ","))
        if abs(g) < 1 or q.get("look"):
            continue
        a = info["audio"][0]
        with tempfile.TemporaryDirectory(prefix="_ton_", dir=os.path.dirname(os.path.abspath(p))) as td:
            from . import refresh as RSH
            new = _make(["-i", p, "-map", "0:a:0", "-vn", "-af", ",".join([*ff.gap_filter(p, 0), f"volume={g:.2f}dB"]), *RSH._codec(a)], os.path.join(td, "neu.mka"), info["duration"], lambda f, t="", n=n: say(0.4 + 0.6 * (n + 0.6 * f) / len(got), t), "Lautstärke wird angeglichen")
            lang = TR.lang_from_tag(a["lang"])
            outs.append(_with_track(p, info, new, beside(p, "gleich laut", _box(p)), lang, a["title"], lambda f, t="", n=n: say(0.4 + 0.6 * (n + 0.6 + 0.4 * f) / len(got), t), {x["rel"] for x in info["audio"][1:]}, a["start_time"] - info["start_time"]))
    say(1.0, "Fertig")
    return dict(text=f"{len(got)} Dateien gemessen, {len(outs)} angeglichen.", lines=lines, out=outs[0] if outs else None, outs=outs)


# ---------------------------------------------------------------------------- Spuren
def extract(path, q, say):
    info = ff.probe(path)
    kind = "subs" if str(q.get("kind")) == "subs" else "audio"
    x = _track(info, q.get("track"), kind)
    lang = TR.lang_from_tag(x["lang"]) or "und"
    if kind == "audio":
        ext = SOUND_END.get(x["codec"], "mka")
        out = _make(["-i", path, "-map", f"0:a:{x['rel']}", "-vn", "-c", "copy"], fresh(f"{os.path.splitext(path)[0]}.{lang}.{ext}"), info["duration"], say, "Spur wird gespeichert")
        late = (x["start_time"] - (info["video"][0]["start_time"] if info["video"] else info["start_time"])) * 1000
        return dict(text="Tonspur gespeichert, unverändert." + (f" Im Film beginnt sie {abs(late):.0f} ms {'nach' if late > 0 else 'vor'} dem Bild." if abs(late) >= 5 else ""), out=out)
    ext = SUB_END.get(x["codec"])
    if not ext:
        ext = "mks"
    out = _make(["-i", path, "-map", f"0:s:{x['rel']}", "-c", "srt" if x["codec"] == "mov_text" else "copy"], fresh(f"{os.path.splitext(path)[0]}.{lang}{'.forced' if x['forced'] else ''}.{ext}"), info["duration"], say, "Spur wird gespeichert")
    return dict(text="Untertitel gespeichert.", out=out)


def add(path, q, say):
    info, new = ff.probe(path), str(q.get("file") or "")
    if not os.path.isfile(new):
        raise ToolError("Wähle zuerst die Datei, die hinein soll.")
    n = ff.probe(new)
    lang, at = str(q.get("lang") or ""), _num(q.get("ms") or 0, "Verschiebung", -600000, 600000) / 1000
    kind = "a" if n["audio"] else "s" if n["subs"] else ""
    if not kind:
        raise ToolError("In der gewählten Datei ist weder Ton noch ein Untertitel.")
    lang = lang or TR.lang_from_tag((n["audio"] or n["subs"])[0]["lang"]) or next((TR.lang_from_tag(x) for x in reversed(os.path.basename(new).lower().split(".")[1:-1]) if TR.lang_from_tag(x)), None)
    title = str(q.get("title") or "").strip() or (TR.lang_name(lang) if lang else "")
    if kind == "a":
        out = _with_track(path, info, new, beside(path, "mit Ton", _box(path)), lang, title, say, None, at)
        return dict(text="Tonspur eingesetzt, sie steht vorn.", out=out)
    forced = "forced" in os.path.basename(new).lower() or n["subs"][0]["forced"]
    k = len(info["subs"])
    out = _make(["-i", path, "-itsoffset", f"{at:.6f}", "-i", new, "-map", "0:V?", "-map", "0:a?", "-map", "0:s?", "-map", "1:s:0", "-map", "0:t?", "-c", "copy", *_subs(info), *([f"-c:s:{k}", "srt"] if n["subs"][0]["codec"] == "webvtt" else []), *KEEP, f"-metadata:s:s:{k}", f"language={TR.iso3(lang) if lang else 'und'}",
                 f"-metadata:s:s:{k}", f"title={title + (' Forced' if forced else '')}", f"-disposition:s:{k}", "forced" if forced else "0"], beside(path, "mit Untertiteln", _box(path)), info["duration"], say, "Film wird geschrieben", 0.9 * info["duration"])
    return dict(text="Untertitel eingesetzt.", out=out)


# ---------------------------------------------------------------------------- Schneiden
def _cut(path, info, a, b, out, say):
    """Ohne Neukodieren von a bis b. a muss auf einem Schlüsselbild liegen. ffmpeg sucht bei Filmen mit B-Bildern 0,13 s früher, als man angibt, und landete sonst eines davor"""
    late = 0.14 if a > 0 and info["video"] else 0.0
    chs = [(max(0.0, c["start"] - a), c["title"]) for c in info["chapters"] if c["end"] > a + 0.5 and c["start"] < b - 0.5]          # ffmpeg ließe Kapitel hinter dem neuen Ende stehen
    with tempfile.TemporaryDirectory(prefix="dubsplice_") as td:
        meta = ["-i", _chapter_file(td, chs, b - a)] if chs else []
        cmd = [*(["-ss", f"{a + late:.3f}"] if a > 0 else []), "-i", path, *meta, "-t", f"{b - a - late:.3f}", "-map", "0:V?", "-map", "0:a?", "-map", "0:s?", "-map", "0:t?", "-c", "copy", *_subs(info), "-map_metadata", "0", "-map_chapters", "1" if chs else "-1", "-default_mode", "infer_no_subs", "-avoid_negative_ts", "make_zero"]
        return _make(cmd, out, b - a, say, "Film wird geschnitten", 0.8 * (b - a))


def _near(path, t, dur):
    """Schlüsselbild bei t: das letzte davor"""
    ks = [k for k in keyframes(path, t - 30, min(dur, t + 0.5)) if k <= t + 0.02]
    return ks[-1] if ks else 0.0


def landing(path, t):
    """Wo ein Schnitt bei t ohne Neukodieren wirklich landet"""
    info = ff.probe(path)
    t = max(0.0, min(float(t), info["duration"]))
    return _near(path, t, info["duration"]) if t and info["video"] else t


_PEAKS, _PLOCK, PHZ = {}, threading.Lock(), 50


def peaks(path, a, b, n=600):
    """Tonkurve zwischen a und b in Sekunden: n Werte von 0 bis 1 (−60 dB bis voll). Die Spur wird einmal gelesen und danach gemerkt"""
    import numpy as np
    key = (path, os.path.getmtime(path), os.path.getsize(path))
    with _PLOCK:                                # beide Leisten fragen gleichzeitig: nur einmal rechnen
        x = _PEAKS.get(key)
        if x is None:
            info = ff.probe(path)
            if not info["audio"]:
                x = np.zeros(1, np.float32)
            else:
                t = next((t for t in info["audio"] if t["default"]), info["audio"][0])
                sr, late = 4000, t["start_time"] - info["start_time"]
                p = ff.popen([ff.FFMPEG, "-v", "error", "-nostdin", "-i", path, "-map", f"0:a:{t['rel']}", "-vn", "-ac", "1", "-ar", str(sr), "-f", "s16le", "pipe:1"], stdout=-1, stderr=subprocess.DEVNULL, **ff._POPEN_KW)
                w, got = sr // PHZ, [np.zeros(max(0, round(late * PHZ)), np.float32)]
                while d := p.stdout.read(w * 2 * 4000):
                    y = np.abs(np.frombuffer(d[:len(d) // (2 * w) * 2 * w], np.int16).astype(np.float32)).reshape(-1, w)
                    got.append(y.max(1) / 32768)
                p.wait()
                x = np.clip(20 * np.log10(np.concatenate(got) + 1e-6) / 60 + 1, 0, 1)
            _PEAKS.clear() if len(_PEAKS) > 4 else None
            _PEAKS[key] = x
    e = np.linspace(a * PHZ, b * PHZ, n + 1)
    return [round(float(x[max(0, int(u)):max(int(u) + 1, int(v))].max(initial=0)), 2) if v > 0 and u < len(x) else 0 for u, v in zip(e, e[1:])]


def trim(path, q, say):
    info = ff.probe(path)
    dur = info["duration"]
    a = _time(q["start"], "Neuer Anfang") if str(q.get("start") or "").strip() else 0.0
    b = _time(q["end"], "Neues Ende") if str(q.get("end") or "").strip() else dur
    if not 0 <= a < b - 1 or b > dur + 1 or a == 0 and b >= dur:
        raise ToolError("Gib einen neuen Anfang oder ein neues Ende an, das im Film liegt.")
    k = _near(path, a, dur) if a and info["video"] else a
    out = _cut(path, info, k, min(b, dur), beside(path, "geschnitten", _box(path)), say)
    return dict(text=f"Der Film läuft jetzt von {ff.fmt_time(k, ms=False)} bis {ff.fmt_time(min(b, dur), ms=False)}." + (f" Der Anfang liegt {a - k:.1f} s vor deiner Angabe, denn ohne Neukodieren geht es nur an bestimmten Bildern.".replace(".", ",", 1) if a - k > 0.2 else ""), out=out)


def split(path, q, say):
    info = ff.probe(path)
    ts = sorted({_time(x, "Schnittstelle") for x in re.split(r"[,;\n]+", str(q.get("at") or "")) if x.strip()})
    if not ts or ts[0] <= 1 or ts[-1] >= info["duration"] - 1:
        raise ToolError("Wo soll geteilt werden? Zum Beispiel 0:45:00, mehrere mit Komma.")
    ks = sorted({_near(path, t, info["duration"]) if info["video"] else t for t in ts})
    edge = [0.0, *[k for k in ks if k > 1], info["duration"]]
    outs = []
    for n, (a, b) in enumerate(zip(edge, edge[1:])):
        outs.append(_cut(path, info, a, b, beside(path, f"Teil {n + 1}", _box(path)), lambda f, t="", n=n: say((n + f) / (len(edge) - 1), t)))
    return dict(text=f"In {len(outs)} Teile geteilt, bei " + ", ".join(ff.fmt_time(k, ms=False) for k in edge[1:-1]) + ".", out=outs[0], outs=outs)


def join(path, q, say):
    more = str(q.get("file") or "")
    ps = [path, more] if more else PA.siblings(path)
    if not ps:
        raise ToolError("Zu dieser Datei wurde kein zweiter Teil gefunden. Wähle ihn selbst.")
    return dict(text=f"{len(ps)} Teile verbunden.", out=PA.join(ps, progress=say, out=beside(path, "verbunden", ".mkv") if more else None))


def snippet(path, q, say):
    info = ff.probe(path)
    a, n = _time(q.get("start"), "Beginn"), _num(q.get("secs") or 30, "Länge", 1, 300)
    if a >= info["duration"]:
        raise ToolError("Der Beginn liegt hinter dem Ende des Films.")
    snd = ["-map", f"0:a:{_track(info, q.get('track'))['rel']}", "-c:a", "aac", "-b:a", "160k", "-ac", "2"] if info["audio"] else []
    out = _make(["-ss", f"{a:.3f}", "-i", path, "-t", f"{n:.2f}", "-map", "0:V:0", *snd, "-vf", "yadif=deint=interlaced,scale='min(1280,iw)':-2,format=yuv420p", "-c:v", "libx264", "-preset", "medium", "-crf", "21", "-movflags", "+faststart", "-map_metadata", "-1", "-map_chapters", "-1"],
                beside(path, "Clip " + ff.fmt_time(a, ms=False).replace(":", "-"), ".mp4"), n, say, "Clip wird geschrieben")
    return dict(text=f"Clip mit {n:.0f} Sekunden gespeichert, {os.path.getsize(out) / 1e6:.0f} MB.", out=out)


# ---------------------------------------------------------------------------- Bild
def aspect(path, q, say):
    return dict(text=f"Der Film zeigt sich jetzt in {q.get('shape') or '16:9'}. Das Bild selbst ist unverändert.", out=AP.fix(path, q.get("shape") or "16:9", progress=lambda f: say(f, "Film wird geschrieben")))


def crop(path, q, say):
    """Schwarze Balken wegschneiden, ohne Neukodieren: Nur die Maße im Bildstrom ändern sich"""
    info = ff.probe(path)
    v = info["video"][0] if info["video"] else None
    if not v or v["codec"] not in ("h264", "hevc"):
        raise ToolError("Das geht nur bei Filmen in H.264 oder H.265.")
    marks = []
    for k in range(12):
        say(0.3 * k / 12, "Balken werden gesucht")
        t = info["duration"] * (k + 1) / 13
        r = ff.run([ff.FFMPEG, "-hide_banner", "-nostdin", "-ss", f"{t:.2f}", "-i", path, "-map", "0:V:0", "-t", "2", "-vf", "cropdetect=limit=24:round=2:reset=0", "-f", "null", "-"], check=False).stderr
        m = re.findall(r"crop=(\d+):(\d+):(\d+):(\d+)", r)
        if m:
            marks.append(tuple(map(int, m[-1])))
    if not marks:
        raise ToolError("In diesem Film ließ sich kein Bild auswerten.")
    x, y = min(m[2] for m in marks) // 2 * 2, min(m[3] for m in marks) // 2 * 2          # nur, was in jeder Stichprobe schwarz ist
    r, b = (v["width"] - max(m[0] + m[2] for m in marks)) // 2 * 2, (v["height"] - max(m[1] + m[3] for m in marks)) // 2 * 2
    if max(x, y, r, b) < 8:
        raise ToolError("Dieser Film hat keine schwarzen Balken.")
    if q.get("look"):
        return dict(text=f"Schwarze Ränder: oben {y}, unten {b}, links {x}, rechts {r} Bildpunkte.", out=None)
    # Die neuen Angaben ersetzen die alten. H.264 speichert in Blöcken zu 16 Punkten, H.265 zu 8: Was dabei übersteht, muss weiter abgeschnitten bleiben
    size, want = 16 if v["codec"] == "h264" else 8, (v["width"] - x - r, v["height"] - y - b)
    r, b = r + -v["width"] % size, b + -v["height"] % size
    out = _make(["-i", path, "-map", "0:V", "-map", "0:a?", "-map", "0:s?", "-map", "0:t?", "-c", "copy", *_subs(info), *KEEP, "-bsf:v", f"{'h264' if v['codec'] == 'h264' else 'hevc'}_metadata=crop_left={x}:crop_right={r}:crop_top={y}:crop_bottom={b}"],
                beside(path, "ohne Balken", ".mkv"), info["duration"], lambda f, t="": say(0.3 + 0.7 * f, t), "Film wird geschrieben", 0.9 * info["duration"])
    n = ff.probe(out)["video"][0]
    if (n["width"], n["height"]) != want:
        os.remove(out)
        raise ToolError("Bei diesem Film lassen sich die Maße nicht ohne Neukodieren ändern. Die Quelle ist unverändert.")
    return dict(text=f"Balken entfernt, das Bild hat jetzt {n['width']} × {n['height']} Punkte. Neu kodiert wurde nichts.", out=out)


def fields(path, q, say):
    """Halbbilder und Pulldown erkennen, auf Wunsch Vollbilder machen"""
    info = ff.probe(path)
    if not info["video"]:
        raise ToolError("Die Datei hat kein Bild.")
    v, dur, sums = info["video"][0], info["duration"], [0, 0, 0, 0]
    rep = [0, 0]
    for k in range(8):
        say(0.3 * k / 8, "Bilder werden angesehen")
        r = ff.run([ff.FFMPEG, "-hide_banner", "-nostdin", "-ss", f"{dur * (k + 1) / 9:.2f}", "-i", path, "-map", "0:V:0", "-t", "10", "-vf", "idet", "-f", "null", "-"], check=False).stderr
        m = re.findall(r"Multi frame detection: TFF:\s*(\d+) BFF:\s*(\d+) Progressive:\s*(\d+) Undetermined:\s*(\d+)", r)
        f = re.findall(r"Repeated Fields: Neither:\s*(\d+) Top:\s*(\d+) Bottom:\s*(\d+)", r)
        if m:
            sums = [a + int(b) for a, b in zip(sums, m[-1])]
        if f:
            rep = [rep[0] + int(f[-1][0]), rep[1] + int(f[-1][1]) + int(f[-1][2])]
    half, full = sums[0] + sums[1], sums[2] + sums[3]            # Unklares sind ruhige Bilder, dort stören auch Halbbilder nicht
    share, pull = half / max(1, half + full), rep[1] / max(1, sum(rep))
    fps = v.get("fps") or "?"
    if pull > 0.15:
        text, flt, rate = "Kinofilm mit eingestreuten Halbbildern (3:2-Pulldown): Schwenks ruckeln leicht.", "fieldmatch,yadif=deint=interlaced,decimate", 24000 / 1001
    elif share > 0.5:
        text, flt, rate = "Das Bild besteht aus Halbbildern. Am Computer sieht man bei Bewegung Kammstreifen.", "bwdif=mode=send_frame", None
    elif share > 0.08:
        text, flt, rate = "Teils Vollbilder, teils Halbbilder.", "bwdif=mode=send_frame:deint=interlaced", None
    else:
        return dict(text="Lauter Vollbilder, hier ist nichts zu tun.", out=None, lines=[f"Bildrate {fps}, Halbbilder {share * 100:.0f} %"])
    lines = [f"Bildrate {fps}, Halbbilder {share * 100:.0f} %, wiederholte Halbbilder {pull * 100:.0f} %"]
    if not q.get("fix"):
        return dict(text=text, out=None, lines=lines)
    if abs(TI._rate(fps) or 0) and rate and abs((TI._rate(fps) or 0) - 30000 / 1001) > 0.1:
        flt = "bwdif=mode=send_frame:deint=interlaced"
    out = _make(["-i", path, "-map", "0:V:0", "-map", "0:a?", "-map", "0:s?", "-map", "0:t?", "-c", "copy", *_subs(info), *KEEP, "-vf", flt, "-c:v", "libx264", "-preset", "medium", "-crf", "17"], beside(path, "Vollbilder", ".mkv"), dur, lambda f, t="": say(0.3 + 0.7 * f, t), "Bild wird neu kodiert", 0.9 * dur)
    return dict(text=text + " Jetzt sind es Vollbilder, das Bild wurde dafür neu kodiert.", out=out, lines=lines)


def sheet(path, q, say):
    """Eine Seite mit Standbildern quer durch den Film und den technischen Angaben"""
    from . import pagestyle as PS
    info, t = ff.probe(path), TI.read(path)
    if not info["video"]:
        raise ToolError("Die Datei hat kein Bild.")
    n, pics = int(_num(q.get("count") or 20, "Zahl der Bilder", 4, 60)), []
    for k in range(n):
        say(k / n, "Standbilder werden geholt")
        at = info["duration"] * (k + 0.5) / n
        with tempfile.TemporaryDirectory(prefix="dubsplice_") as td:
            p = os.path.join(td, "b.jpg")
            ff.run([ff.FFMPEG, "-v", "error", "-nostdin", "-y", "-ss", f"{at:.2f}", "-i", path, "-map", "0:V:0", "-frames:v", "1", "-vf", "yadif=deint=interlaced,scale=480:-2", "-q:v", "4", p], check=False)
            if os.path.isfile(p):
                with open(p, "rb") as f:
                    pics.append((at, base64.b64encode(f.read()).decode()))
    v = t["video"]
    rows = [("Länge", ff.fmt_time(info["duration"], ms=False)), ("Größe", f"{t['size'] / 1e9:.2f} GB".replace(".", ",")), ("Bild", f"{v['width']} × {v['height']}, {v['codec']}, {TI.de(v['fps'], 3) if v['fps'] else '?'} Bilder je Sekunde" + (", " + " und ".join(v["hdr"]) if v["hdr"] else "")),
            ("Ton", "; ".join(" ".join(filter(None, (TR.lang_name(TR.lang_from_tag(a["lang"])) if TR.lang_from_tag(a["lang"]) else "", TSO.kind(a), TSO.places(a)))) for a in info["audio"]) or "keiner"), ("Untertitel", ", ".join(TR.lang_name(c) if c else "unbekannt" for c in t["subs"]) or "keine")]
    name, out = os.path.basename(path), beside(path, "Bildübersicht", ".html")
    html = (f"<!doctype html><html lang='de'><meta charset='utf-8'><meta name='viewport' content='width=device-width'><title>{escape(name)}</title><style>{PS.BASE}.g{{display:grid;grid-template-columns:repeat(auto-fill,minmax(15rem,1fr));gap:.6rem;margin-top:1.5rem}}"
            f".g figure{{margin:0}}.g img{{width:100%;display:block;border-radius:3px}}.g figcaption{{color:var(--soft);font-size:.85rem}}dl{{display:grid;grid-template-columns:auto 1fr;gap:.2rem 1.2rem}}dt{{color:var(--soft)}}dd{{margin:0}}</style><main><h1>{escape(name)}</h1><dl>"
            + "".join(f"<dt>{a}</dt><dd>{escape(b)}</dd>" for a, b in rows) + "</dl><div class='g'>" + "".join(f"<figure><img src='data:image/jpeg;base64,{b}' alt=''><figcaption>{ff.fmt_time(a, ms=False)}</figcaption></figure>" for a, b in pics) + "</div></main></html>")
    with open(out, "w", encoding="utf-8") as f:
        f.write(html)
    say(1.0, "Fertig")
    return dict(text=f"Übersicht mit {len(pics)} Bildern gespeichert.", out=out, open=True)


def _cube(path, hlg):
    """Farbtabelle von HDR (BT.2020, PQ oder HLG) nach SDR (BT.709). Bis 60 % des Weißwerts bleibt alles, darüber laufen die Lichter weich aus"""
    import numpy as np
    n = 33
    v = np.linspace(0, 1, n)
    if hlg:
        a, b, c = 0.17883277, 0.28466892, 0.55991073
        lin = np.where(v <= 0.5, v * v / 3, (np.exp((v - c) / a) + b) / 12)
    else:
        m1, m2, c1, c2, c3 = 2610 / 16384, 2523 / 32, 3424 / 4096, 2413 / 128, 2392 / 128
        p = v ** (1 / m2)
        lin = 10000 * (np.maximum(p - c1, 0) / (c2 - c3 * p)) ** (1 / m1)
    B, G, R_ = np.meshgrid(lin, lin, lin, indexing="ij")                    # Rot läuft in der Datei am schnellsten
    x = np.stack([R_, G, B], -1)
    if hlg:                                     # Szenenlicht in Anzeigelicht eines Schirms mit 1000 cd/m²
        x = 1000 * x * np.maximum(x @ [0.2627, 0.6780, 0.0593], 1e-6)[..., None] ** 0.2
    x = x / 203                                 # Weiß eines SDR-Bildes in HDR nach BT.2408
    top = np.maximum(x.max(-1, keepdims=True), 1e-9)
    knee = 0.6
    x = x * np.where(top <= knee, top, knee + (1 - knee) * (1 - np.exp(-(top - knee) / (1 - knee)))) / top
    x = np.clip(x @ np.array([[1.6605, -0.1246, -0.0182], [-0.5876, 1.1329, -0.1006], [-0.0728, -0.0083, 1.1187]]), 0, 1) ** (1 / 2.4)
    with open(path, "w", encoding="ascii") as f:
        f.write(f"LUT_3D_SIZE {n}\n" + "\n".join("%.6f %.6f %.6f" % tuple(r) for r in x.reshape(-1, 3)) + "\n")


def hdr(path, q, say):
    """HDR erkennen, auf Wunsch eine SDR-Fassung schreiben"""
    info, t = ff.probe(path), TI.read(path)
    if not info["video"]:
        raise ToolError("Die Datei hat kein Bild.")
    s = json.loads(ff.run([ff.FFPROBE, "-v", "error", "-select_streams", "V:0", "-show_entries", "stream=color_transfer,color_primaries", "-of", "json", path]).stdout)["streams"][0]
    kinds, curve = t["video"]["hdr"], s.get("color_transfer")
    names = " und ".join({"HDR": "HDR10", "DV": "Dolby Vision"}.get(k, k) for k in kinds)
    if not kinds and curve not in ("smpte2084", "arib-std-b67"):
        return dict(text="Dieser Film ist SDR, also ohne erweiterten Kontrast.", out=None)
    text = f"Dieser Film hat {names or ('HLG' if curve == 'arib-std-b67' else 'HDR')}."
    if not q.get("sdr"):
        return dict(text=text, out=None)
    if curve not in ("smpte2084", "arib-std-b67"):
        raise ToolError("Dieses Dolby Vision hat kein HDR10 darunter und lässt sich hier nicht umrechnen.")
    with tempfile.TemporaryDirectory(prefix="dubsplice_") as td:
        lut = os.path.join(td, "l.cube")
        _cube(lut, curve == "arib-std-b67")
        esc = lut.replace("\\", "/").replace(":", "\\:").replace("'", "\\'")
        flt = f"scale=in_color_matrix=bt2020:in_range=tv:out_range=pc,format=gbrp12le,lut3d=file='{esc}':interp=tetrahedral,scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,setparams=range=tv:color_primaries=bt709:color_trc=bt709:colorspace=bt709"
        out = _make(["-i", path, "-map", "0:V:0", "-map", "0:a?", "-map", "0:s?", "-map", "0:t?", "-c", "copy", *_subs(info), *KEEP, "-vf", flt, "-c:v", "libx264", "-preset", "medium", "-crf", "17", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv"],
                    beside(path, "SDR", ".mkv"), info["duration"], say, "Bild wird neu kodiert", 0.9 * info["duration"])
    return dict(text=text + " Die SDR-Fassung liegt daneben, das Bild wurde dafür neu kodiert.", out=out)


# ---------------------------------------------------------------------------- Prüfen und Retten
def comments(path, q, say):
    """Kommentare, Hörfassungen und doppelten Ton am Klang erkennen, auf Wunsch kennzeichnen"""
    from . import control as CT, dubs as DU
    info = ff.probe(path)
    A = info["audio"]
    if len(A) < 2:
        raise ToolError("Die Datei hat nur eine Tonspur.")
    main = next((a for a in A if a["default"]), A[0])
    got, waves = [], {}
    for n, a in enumerate(A[:8]):
        say(0.8 * n / len(A), "Tonspuren werden verglichen")
        waves[a["rel"]] = ff.read_all_mono(path, a["rel"], DU.SR)
    V = {k: CT.voice(x) for k, x in waves.items()}
    if V[main["rel"]] is None:
        raise ToolError("Dafür braucht DubSplice die Spracherkennung. Sie lässt sich unter „Einstellungen“ laden.")
    word = {"commentary": "Kommentar", "described": "Hörfassung", "same": "gleicher Ton wie die Hauptspur", "other": "eigene Fassung, zum Beispiel eine andere Sprache", None: "nicht sicher zu sagen"}
    for a in A[:8]:
        k = "main" if a is main else DU.kind(waves[main["rel"]], waves[a["rel"]], V[main["rel"]], V[a["rel"]])
        got.append((a, k))
    lines = [f"Tonspur {a['rel'] + 1}: " + ("Hauptspur" if k == "main" else word[k]) for a, k in got]
    new = [(a, k) for a, k in got if k in ("commentary", "described") and {"commentary": "comment", "described": "visual_impaired"}[k] not in a["flags"]]
    if not new or not q.get("mark"):
        return dict(text=f"{len(new)} Spuren sind nicht gekennzeichnet." if new else "Hier ist nichts zu kennzeichnen.", out=None, lines=lines)
    more = []
    for a, k in new:
        lang = TR.lang_from_tag(a["lang"])
        more += [f"-disposition:a:{a['rel']}", "comment" if k == "commentary" else "visual_impaired", f"-metadata:s:a:{a['rel']}", "title=" + " ".join(filter(None, (TR.lang_name(lang) if lang else "", word[k])))]
    out = _make(["-i", path, "-map", "0:V?", "-map", "0:a", "-map", "0:s?", "-map", "0:t?", "-c", "copy", *_subs(info), "-map_chapters", "0", *more, "-default_mode", "passthrough"], beside(path, "gekennzeichnet", ".mkv"), info["duration"], lambda f, t="": say(0.85 + 0.15 * f, t), "Film wird geschrieben", 0.9 * info["duration"])
    return dict(text=f"{len(new)} Spuren gekennzeichnet, der Player spielt sie nicht mehr von selbst.", out=out, lines=lines)


def compare(path, q, say):
    other = str(q.get("file") or "")
    if not os.path.isfile(other):
        raise ToolError("Wähle zuerst die zweite Datei.")
    c = TI.compare(TI.read(path), TI.read(other))
    return dict(text="Die Dateien unterscheiden sich in {} Punkten.".format(sum(not r["same"] for r in c["rows"])), out=None, table=dict(head=["", os.path.basename(path), os.path.basename(other)], rows=[[r["label"], r["a"], r["b"], r["same"]] for r in c["rows"]]))


DEVICES = {"tv": ("Fernseher", {"h264", "hevc", "mpeg2video", "vp9", "av1"}, {"ac3", "eac3", "aac", "mp3", "mp2"}, {"subrip", "mov_text"}), "stick": ("Streaming-Stick", {"h264", "hevc", "vp9", "av1"}, {"ac3", "eac3", "aac", "mp3", "flac", "opus"}, {"subrip", "mov_text", "ass", "webvtt"}),
           "phone": ("Handy", {"h264", "hevc", "vp9", "av1"}, {"aac", "mp3", "flac", "opus", "ac3", "eac3"}, {"subrip", "mov_text"}), "old": ("Älterer DVD- oder Mediaplayer", {"h264", "mpeg4", "mpeg2video"}, {"ac3", "mp3", "mp2", "aac"}, {"subrip"})}


def device(path, q, say):
    """Was könnte an diesem Gerät nicht laufen? Aus Erfahrungswerten, nicht aus einer Messung am Gerät"""
    name, vid, aud, sub = DEVICES.get(q.get("device") or "tv", DEVICES["tv"])
    info, t = ff.probe(path), TI.read(path)
    v, bad = t["video"], []
    if v and v["codec"] not in vid:
        bad.append(f"Das Bildformat {v['codec']} spielt so ein Gerät oft nicht ab.")
    if v and v["bits"] > 8 and v["codec"] == "h264":
        bad.append("H.264 mit 10 Bit bleibt auf fast allen Geräten schwarz.")
    if v and "DV" in v["hdr"] and "HDR" not in v["hdr"]:
        bad.append("Nur Dolby Vision ohne HDR10: Geräte ohne Dolby Vision zeigen falsche Farben.")
    first = next((a for a in info["audio"] if a["default"]), info["audio"][0] if info["audio"] else None)
    for a in info["audio"]:
        if a["codec"] not in aud:
            bad.append(f"Tonspur {a['rel'] + 1} ({TSO.kind(a)}) bleibt vermutlich stumm" + (", und sie läuft beim Öffnen." if a is first else ".") + " „Ton umwandeln“ macht daraus AC3.")
    for s in info["subs"]:
        if s["codec"] not in sub:
            bad.append(f"Untertitel {s['rel'] + 1} zeigt so ein Gerät oft nicht, es sind {'Bilder' if not s['text'] else 'gestaltete Untertitel'}.")
    lines = bad + [f"{x['title']}. {x['cause']}" for x in TRR.check(info) if "Fernseher" not in x["title"]]
    return dict(text=f"{name}: " + ("Das sollte laufen." if not bad else "Hier könnte es haken."), out=None, lines=lines)


def sums(path, q, say):
    """Prüfsummen für einen Ordner anlegen oder gegen vorhandene vergleichen"""
    folder = path if os.path.isdir(path) else os.path.dirname(os.path.abspath(path))
    lst = os.path.join(folder, "dubsplice-pruefsummen.sha256")
    files = [os.path.join(d, n) for d, dirs, names in os.walk(folder) if not dirs.sort() for n in sorted(names) if not n.startswith(".") and os.path.join(d, n) != lst and os.path.isfile(os.path.join(d, n))]
    if q.get("mode") != "check":
        out = []
        for n, p in enumerate(files):
            say(n / len(files), os.path.basename(p))
            out.append(f"{AR.sha256(p)}  {os.path.relpath(p, folder).replace(os.sep, '/')}")
            if ff.CANCEL.is_set():
                raise ff.Cancelled()
        with open(lst + ".neu", "w", encoding="utf-8") as f:
            f.write("\n".join(out) + "\n")
        os.replace(lst + ".neu", lst)
        return dict(text=f"Prüfsummen von {len(out)} Dateien gespeichert. Kopiere die Liste mit, dann lässt sich die Kopie prüfen.", out=lst)
    if not os.path.isfile(lst):
        raise ToolError("In diesem Ordner liegt keine Liste mit Prüfsummen.")
    with open(lst, encoding="utf-8") as f:
        want = [l.rstrip("\n").split("  ", 1) for l in f if "  " in l]
    bad = []
    for n, (h, rel) in enumerate(want):
        say(n / len(want), os.path.basename(rel))
        p = os.path.normpath(os.path.join(folder, rel))
        if not p.startswith(os.path.join(os.path.normpath(folder), "")):
            continue                            # Eine fremde Liste darf nicht aus dem Ordner hinausführen
        if not os.path.isfile(p):
            bad.append(f"Fehlt: {rel}")
        elif AR.sha256(p) != h:
            bad.append(f"Verändert oder beschädigt: {rel}")
        if ff.CANCEL.is_set():
            raise ff.Cancelled()
    say(1.0, "Fertig")
    return dict(text=f"Alle {len(want)} Dateien sind heil." if not bad else f"{len(bad)} von {len(want)} Dateien stimmen nicht.", out=None, lines=bad)


def rescue(path, q, say):
    """Kopie einer schlecht lesbaren Datei: Was sich nicht lesen lässt, wird mit Nullen gefüllt und aufgelistet"""
    size, out = os.path.getsize(path), beside(path, "gerettet")
    BIG, SMALL = 1 << 20, 2048
    gaps, part = [], out + ".neu"
    try:
        with open(path, "rb", buffering=0) as f, open(part, "wb") as g:
            at = 0
            while at < size:
                if ff.CANCEL.is_set():
                    raise ff.Cancelled()
                step = min(BIG, size - at)
                try:
                    f.seek(at)
                    x = f.read(step)
                    if len(x) != step:
                        raise OSError("zu kurz")
                    g.write(x)
                except OSError:
                    for p in range(at, at + step, SMALL):
                        n, x = min(SMALL, at + step - p), b""
                        for _ in range(3):
                            try:
                                f.seek(p)
                                x = f.read(n)
                                if len(x) == n:
                                    break
                            except OSError:
                                x = b""
                        if len(x) != n:
                            x = b"\0" * n
                            if gaps and gaps[-1][1] == p:
                                gaps[-1][1] = p + n
                            else:
                                gaps.append([p, p + n])
                        g.write(x)
                at += step
                say(at / size, "Datei wird gelesen")
        os.replace(part, out)
    finally:
        if os.path.exists(part):
            os.remove(part)
    lost = sum(b - a for a, b in gaps)
    if not gaps:
        return dict(text="Alles ließ sich lesen, die Kopie ist vollständig.", out=out)
    try:
        dur = ff.probe(out)["duration"]
    except RuntimeError:
        dur = 0
    return dict(text=f"{len(gaps)} Stellen waren nicht lesbar, zusammen {lost / 1e6:.2f} MB von {size / 1e6:.0f} MB.".replace(".", ",", 1), out=out, lines=[(f"bei etwa {ff.fmt_time(dur * a / size, ms=False)}, " if dur else "") + f"{(b - a) // 1024 or 1} KB" for a, b in gaps[:50]])


POSTER = "https://image.tmdb.org/t/p/w780"


def cover_find(path, title, key):
    """Film zu einer Datei bei TMDB suchen: dict(title, original, year, imdb, tmdb, posters). title: was der Nutzer selbst eingegeben hat, sonst gilt der Dateiname"""
    from . import filmcard as FC, namesearch as N, poster as PO, titles as TT
    if not key:
        raise ToolError("Dafür braucht es deinen TMDB-Schlüssel. Er lässt sich unter „Einstellungen“ eintragen und kostet nichts.")
    hit = None
    if title:
        m = re.search(r"\(?\b((?:19|20)\d\d)\)?\s*$", title)
        d = N._tmdb(key, "/search/movie", query=(title[:m.start()] if m else title).strip(), language="de-DE", **({"year": m[1]} if m else {}))
        hit = next(iter(d.get("results") or []), None)
    else:
        hit = PO._by_title((path, None), key)
        if not hit:                             # nicht eindeutig: der erste Treffer zum Titel aus dem Dateinamen, der Nutzer sieht ja, was es ist
            g = TT.guess(path)
            d = N._tmdb(key, "/search/movie", query=g.get("title") or "", language="de-DE", **({"year": str(g["year"])} if g.get("year") else {})) if g.get("title") else {}
            hit = next(iter(d.get("results") or []), None)
    if not hit:
        raise ToolError("Dazu findet TMDB keinen Film. Gib den Titel ein, am besten mit Jahr, und suche noch einmal.")
    d = N._tmdb(key, f"/movie/{int(hit['id'])}", language="de-DE")
    imdb = str(d.get("imdb_id") or "")
    return dict(title=d.get("title") or "", original=d.get("original_title") or "", year=(d.get("release_date") or "")[:4], imdb=imdb if re.fullmatch(r"tt\d+", imdb) else "", tmdb=int(hit["id"]), posters=FC.posters(hit["id"], key))


def cover(path, q, say):
    """Plakat, Titel und Kennungen in die Datei. Das Plakat als Anhang, nicht als Bildspur: Die machte in manchen Playern den Ton stumm"""
    info, pic, title, year, imdb, web = ff.probe(path), str(q.get("file") or ""), str(q.get("title") or "").strip(), str(q.get("year") or "").strip(), str(q.get("imdb") or "").strip(), str(q.get("poster") or "")
    if not any((pic, title, year, imdb, web)):
        raise ToolError("Wähle ein Bild oder gib einen Titel ein.")
    if year and not re.fullmatch(r"(18|19|20)\d\d", year):
        raise ToolError("Das Jahr bitte vierstellig angeben.")
    if imdb and not re.fullmatch(r"tt\d{5,10}", imdb):
        raise ToolError("Eine IMDb-Kennung sieht so aus: tt0083658.")
    with tempfile.TemporaryDirectory(prefix="dubsplice_") as td:
        if web and not pic:
            from . import filmcard as FC
            say(0.01, "Plakat wird geholt")
            pic = os.path.join(td, "cover.jpg")
            with open(pic, "wb") as f:
                f.write(FC._image(POSTER, web))
        more = []
        if pic:
            ext = os.path.splitext(pic)[1].lower()
            if ext not in (".jpg", ".jpeg", ".png") or not os.path.isfile(pic):
                raise ToolError("Das Plakat muss eine JPG- oder PNG-Datei sein.")
            n = ff.run([ff.FFPROBE, "-v", "error", "-select_streams", "t", "-show_entries", "stream=index", "-of", "csv=p=0", path]).stdout.split()
            kind = "png" if ext == ".png" else "jpeg"
            more = ["-attach", pic, f"-metadata:s:t:{len(n)}", f"mimetype=image/{kind}", f"-metadata:s:t:{len(n)}", f"filename=cover.{'png' if kind == 'png' else 'jpg'}"]
        for k, v in (("title", title), ("DATE_RELEASED", year), ("IMDB", imdb), ("TMDB", f"movie/{int(q['tmdb'])}" if str(q.get("tmdb") or "").isdigit() else "")):
            more += ["-metadata", f"{k}={v}"] if v else []
        out = _make(["-i", path, "-map", "0:V?", "-map", "0:a?", "-map", "0:s?", "-map", "0:t?", "-c", "copy", *_subs(info), *KEEP, *more], beside(path, "mit Plakat" if pic else "mit Titel", ".mkv"), info["duration"], say, "Film wird geschrieben", 0.9 * info["duration"])
    return dict(text="Geschrieben: " + ", ".join(filter(None, ("Plakat" if pic else "", f"Titel „{title}“" if title else "", f"Jahr {year}" if year else "", f"IMDb {imdb}" if imdb else ""))) + ".", out=out)


# ---------------------------------------------------------------------------- Verzeichnis
F = lambda k, name, kind="text", **m: dict(key=k, name=name, kind=kind, **m)
TRACK = F("track", "Tonspur", "track")
TOOLS = dict(
    chapters=dict(name="Kapitel bearbeiten", group="Film", text="Kapitel setzen, umbenennen oder entfernen. Eine Zeile je Kapitel: Zeit und Name.", run=chapters, go="Kapitel schreiben",
                  fields=[F("chapters", "Kapitel", "lines", fill=[("read", "Vorhandene laden"), ("scenes", "An Szenenwechseln vorschlagen"), ("every", "Alle zehn Minuten")])]),
    trim=dict(name="Anfang und Ende abschneiden", group="Film", text="Entfernt Werbung oder Trailer am Rand, ohne neu zu kodieren. Der Anfang liegt dann auf dem nächsten passenden Bild davor.", run=trim, go="Schneiden", scrub="span", fields=[F("start", "Neuer Anfang", hint="0:01:30, leer für den Anfang"), F("end", "Neues Ende", hint="1:32:00, leer für das Ende")]),
    split=dict(name="Film teilen", group="Film", text="Teilt an den angegebenen Stellen, ohne neu zu kodieren.", run=split, go="Teilen", scrub="cuts", fields=[F("at", "Teilen bei", hint="0:45:00, 1:30:00")]),
    join=dict(name="Teile verbinden", group="Film", text="Macht aus CD1 und CD2 eine Datei, ohne neu zu kodieren. Den zweiten Teil findet DubSplice oft selbst.", run=join, go="Verbinden", fields=[F("file", "Zweiter Teil, leer für die Suche von selbst", "file")]),
    snippet=dict(name="Szene als Clip", group="Film", text="Kurzer Ausschnitt als MP4, zum Zeigen oder Nachfragen. Titel und andere Angaben stehen nicht darin.", run=snippet, go="Clip speichern", scrub="clip", fields=[F("start", "Beginn", hint="0:12:30"), F("secs", "Länge in Sekunden", "number", value=30), TRACK]),
    sheet=dict(name="Bildübersicht", group="Film", text="Eine Seite mit Standbildern quer durch den Film und allen technischen Angaben.", run=sheet, go="Übersicht erstellen", fields=[F("count", "Zahl der Bilder", "number", value=20)]),
    shift=dict(name="Ton verschieben", group="Ton", text="Kommt der Ton im ganzen Film zu früh oder zu spät? Hier rückst du ihn zurecht, ohne neu zu kodieren.", run=shift, go="Verschieben", fields=[TRACK, F("ms", "Millisekunden, mit Minus früher", hint="250 oder -120"), F("all", "Alle Tonspuren verschieben", "flag")]),
    convert=dict(name="Ton umwandeln", group="Ton", text="Macht aus DTS, TrueHD oder FLAC zum Beispiel AC3, das jeder Fernseher spielt.", run=convert, go="Umwandeln",
                 fields=[TRACK, F("format", "Neues Format", "choice", options=[(k, k) for k in AUDIO]), F("keep", "Bisherige Spur behalten", "flag", value=True), F("alone", "Nur den Ton speichern, ohne Film", "flag"), F("stereo", "Auf Stereo mischen", "flag")]),
    fit=dict(name="Tondatei einpassen", group="Ton", text="Eine einzelne Tondatei ist nur etwas zu lang oder zu kurz? DubSplice gleicht das Tempo an und setzt sie in den Film ein.", run=fit, go="Einpassen",
             fields=[F("file", "Tondatei", "file"), F("lang", "Sprache", "lang"), F("tempo", "Tempo", "choice", options=[("auto", "Nach der Länge"), ("slow", "25 auf 23,976 Bilder verlangsamen"), ("fast", "23,976 auf 25 Bilder beschleunigen"), ("same", "Lassen")]), F("pitch", "Tonhöhe behalten", "flag"), F("ms", "Danach verschieben um Millisekunden", hint="0")]),
    louder=dict(name="Gleich laut machen", group="Ton", text="Bringt alle Filme eines Ordners auf dieselbe Lautstärke, etwa die Folgen einer Serie. Es entstehen Kopien.", run=louder, go="Angleichen", folder=True, fields=[F("lufs", "Ziel in LUFS", "number", value=-23), F("look", "Nur messen", "flag")]),
    extract=dict(name="Spur herausziehen", group="Spuren", text="Speichert eine Tonspur oder Untertitel als eigene Datei, unverändert.", run=extract, go="Speichern", fields=[F("kind", "Art", "choice", options=[("audio", "Tonspur"), ("subs", "Untertitel")]), F("track", "Nummer der Spur", "number", value=1)]),
    add=dict(name="Spur hinzufügen", group="Spuren", text="Setzt eine Tondatei oder Untertitel in den Film ein. Länge und Tempo müssen schon passen.", run=add, go="Einsetzen", fields=[F("file", "Ton- oder Untertiteldatei", "file"), F("lang", "Sprache", "lang"), F("title", "Name der Spur"), F("ms", "Verschieben um Millisekunden", hint="0")]),
    cover=dict(name="Plakat und Titel", group="Spuren", text="Schreibt Plakat, Titel, Jahr und IMDb-Kennung in die Datei, damit Mediatheken den Film richtig zeigen. „Film suchen“ holt alles von TMDB.", run=cover, go="Schreiben", fields=[F("title", "Titel"), F("year", "Jahr"), F("imdb", "IMDb-Kennung", hint="tt0083658"), F("file", "Eigenes Plakat (JPG oder PNG)", "file")]),
    aspect=dict(name="Bildformat berichtigen", group="Bild", text="Läuft der Film gestreckt oder gestaucht? Das Bild wird dafür nicht neu kodiert.", run=aspect, go="Berichtigen", fields=[F("shape", "Richtiges Format", "choice", options=[(x, x) for x in ("16:9", "4:3", "1.85:1", "2.35:1", "2.39:1")])]),
    crop=dict(name="Schwarze Balken entfernen", group="Bild", text="Findet eingebrannte schwarze Ränder und schneidet sie weg, ohne neu zu kodieren.", run=crop, go="Balken entfernen", fields=[F("look", "Nur nachsehen", "flag")]),
    fields=dict(name="Halbbilder prüfen", group="Bild", text="Zeigt, ob eine DVD oder Aufnahme aus Halbbildern besteht. Auf Wunsch entstehen Vollbilder, dafür wird das Bild neu kodiert.", run=fields, go="Prüfen", fields=[F("fix", "Gleich beheben", "flag")]),
    hdr=dict(name="HDR prüfen", group="Bild", text="Zeigt, ob ein Film HDR10, HLG oder Dolby Vision hat. Auf Wunsch entsteht eine normale Fassung für Schirme ohne HDR, dafür wird das Bild neu kodiert.", run=hdr, go="Prüfen", fields=[F("sdr", "SDR-Fassung schreiben", "flag")]),
    comments=dict(name="Kommentare erkennen", group="Spuren", text="Hört, welche Tonspur ein Audiokommentar oder eine Hörfassung ist, und kennzeichnet sie, damit der Player sie nicht von selbst abspielt.", run=comments, go="Erkennen", fields=[F("mark", "Gleich kennzeichnen", "flag")]),
    compare=dict(name="Zwei Dateien vergleichen", group="Prüfen", text="Bild, Ton, Spuren und Laufzeit nebeneinander, um zu entscheiden, welche du behältst.", run=compare, go="Vergleichen", fields=[F("file", "Zweite Datei", "file")]),
    device=dict(name="Läuft das auf meinem Gerät?", group="Prüfen", text="Nennt, was am Fernseher oder Handy Probleme machen könnte. Das sind Erfahrungswerte, keine Messung am Gerät.", run=device, go="Nachsehen", fields=[F("device", "Gerät", "choice", options=[(k, v[0]) for k, v in DEVICES.items()])]),
    sums=dict(name="Prüfsummen für Ordner", group="Prüfen", text="Damit siehst du nach dem Kopieren auf eine andere Platte, ob jede Datei heil angekommen ist.", run=sums, go="Starten", folder=True, fields=[F("mode", "Was tun?", "choice", options=[("make", "Liste anlegen"), ("check", "Mit der Liste vergleichen")])]),
    rescue=dict(name="Notfall-Kopie", group="Prüfen", text="Liest von einer beschädigten Platte oder zerkratzten Scheibe, was noch lesbar ist, und nennt die Lücken. Einen Kopierschutz umgeht das nicht.", run=rescue, go="Retten", fields=[]),
)


from . import findtools, moretools, soundtools, subtools  # noqa: E402, F401 – sie brauchen die Hilfen von oben und tragen sich am Ende selbst in TOOLS ein


def spec():
    """Beschreibung aller Werkzeuge für Browser und Kommandozeile"""
    return [dict(id=k, **{x: t[x] for x in ("name", "group", "text", "go", "fields")}, folder=bool(t.get("folder")), subs=bool(t.get("subs")), scrub=t.get("scrub") or "") for k, t in TOOLS.items()]


def run(tool, path, q, say=lambda f, t="": None):
    """Ein Werkzeug ausführen. Rückgabe: dict(text, out, …)"""
    if tool not in TOOLS:
        raise ToolError("Dieses Werkzeug gibt es nicht.")
    path = os.path.abspath(os.path.expanduser(str(path or "")))
    q = {k: v for k, v in dict(q).items() if v is not None}
    t = TOOLS[tool]
    if not (os.path.isdir(path) if t.get("folder") else os.path.isfile(path)) and not (t.get("folder") and os.path.isfile(path)):
        raise ToolError("Diesen Ordner gibt es nicht." if t.get("folder") else "Diese Datei gibt es nicht mehr.")
    r = dict(tool=tool, name=t["name"], **t["run"](path, q, say))
    remember(t["name"], path, r.get("outs") or [r["out"]])
    return r


LOG = "werkzeuge.json"


def remember(name, path, outs):
    """Merken, was geschrieben wurde: So lässt es sich später wiederfinden und zurücknehmen"""
    rows = [dict(path=p, size=os.path.getsize(p), mtime=os.path.getmtime(p)) for p in outs if p and os.path.isfile(p)]
    if rows:
        ST._write(LOG, (ST._read(LOG) + [dict(id=f"{time.time():.3f}", time=time.time(), name=name, source=path, outs=rows)])[-200:])


def recent():
    """Was die Werkzeuge zuletzt geschrieben haben, das Neueste zuerst. there: die Datei liegt noch unverändert da"""
    same = lambda x: os.path.isfile(x["path"]) and os.path.getsize(x["path"]) == x["size"] and abs(os.path.getmtime(x["path"]) - x["mtime"]) < 2
    return [dict(e, outs=[dict(x, name=os.path.basename(x["path"]), there=same(x)) for x in e["outs"]], source=os.path.basename(e["source"])) for e in reversed(ST._read(LOG)) if isinstance(e, dict) and e.get("outs")][:60]


def undo(i):
    """Geschriebenes in den Papierkorb. Nur, was seither niemand geändert hat"""
    e = next((e for e in recent() if e["id"] == i), None)
    ps = [x["path"] for x in e["outs"] if x["there"]] if e else []
    if not ps:
        raise ToolError("Diese Dateien gibt es nicht mehr, oder sie wurden seither geändert.")
    for p in ps:
        CU.trash(p)
    return len(ps)

