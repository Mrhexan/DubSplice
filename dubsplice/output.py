"""Zielformate, Encoder-Aufruf, Untertitel, Kapitel und MKV-Mux."""
import json
import math
import os
import re
import subprocess

import numpy as np

from . import aspect as AS, ff

# Anzeigename -> Encoder-Einstellungen
FORMATS = {
    "FLAC (verlustfrei, empfohlen)": dict(codec="flac", ext="flac", maxch=8,
                                           args=["-compression_level", "8", "-sample_fmt", "s32"],
                                           rates=None),
    "AC3 (Dolby Digital)": dict(codec="ac3", ext="ac3", maxch=6, args=[],
                                rates={2: "224k", 6: "640k"}, choices=["640k", "448k", "384k", "224k", "192k"]),
    "E-AC3 (Dolby Digital Plus)": dict(codec="eac3", ext="eac3", maxch=6, args=[],
                                       rates={2: "256k", 6: "768k"},
                                       choices=["1536k", "1024k", "768k", "640k", "448k", "256k"]),
    "DTS (Kern, experimentell)": dict(codec="dca", ext="dts", maxch=6, args=["-strict", "-2"],
                                      rates={2: "768k", 6: "1509k"}, choices=["1509k", "1411k", "768k"],
                                      srs=(44100, 48000)),
    "AAC": dict(codec="aac", ext="m4a", maxch=8, args=[], rates={2: "256k", 6: "512k", 8: "768k"},
                choices=["768k", "512k", "384k", "320k", "256k", "192k", "128k"]),
    "Opus": dict(codec="libopus", ext="opus", maxch=8, args=[], rates={2: "192k", 6: "448k", 8: "576k"},
                 choices=["576k", "448k", "320k", "256k", "192k", "128k"], srs=(48000,)),
    "MP3": dict(codec="libmp3lame", ext="mp3", maxch=2, args=[], rates={2: "320k"},
                choices=["320k", "256k", "192k"], srs=(32000, 44100, 48000)),
    "WAV (PCM 24 Bit)": dict(codec="pcm_s24le", ext="wav", maxch=8, args=["-rf64", "auto"], rates=None),
    "WAV (PCM 16 Bit)": dict(codec="pcm_s16le", ext="wav", maxch=8, args=["-rf64", "auto", "-af", "aresample=osf=s16:dither_method=triangular"], rates=None),
}
SAME_AS_GERMAN = "Wie anzupassende Spur (automatisch)"

_CODEC_MAP = {"ac3": "AC3 (Dolby Digital)", "eac3": "E-AC3 (Dolby Digital Plus)",
              "dts": "DTS (Kern, experimentell)", "aac": "AAC", "opus": "Opus", "mp3": "MP3",
              "flac": "FLAC (verlustfrei, empfohlen)"}

LAYOUTS = {1: "mono", 2: "stereo", 6: "5.1", 8: "7.1"}


# Wer nicht über Formate nachdenken will, wählt sein Gerät
DEVICES = {"Für Fernseher und Soundbar": "AC3 (Dolby Digital)", "Für Computer und Mediaplayer": "FLAC (verlustfrei, empfohlen)", "Für Handy, Tablet und Browser": "AAC"}
FORMAT_NAMES = [SAME_AS_GERMAN, *DEVICES, *FORMATS]


def resolve_format(name, de_stream):
    name = DEVICES.get(name, name)
    if name == SAME_AS_GERMAN:
        c = de_stream["codec"]
        if c.startswith("pcm"):
            return "WAV (PCM 24 Bit)"
        if c == "dts" and "HD" in (de_stream.get("profile") or ""):     # DTS-HD MA ist verlustfrei, davon bliebe nur der Kern
            return "FLAC (verlustfrei, empfohlen)"
        # Formate, die DubSplice nicht schreibt (MP2 vom Band, WMA, Vorbis): Dolby Digital spielt jedes Gerät ab, FLAC bleibt auf manchem Fernseher stumm
        return _CODEC_MAP.get(c, "AC3 (Dolby Digital)" if de_stream.get("channels", 2) <= 6 and c not in ("truehd", "mlp", "alac", "tta", "ape", "wavpack", "wmalossless", "shorten", "tak", "mp4als") else "FLAC (verlustfrei, empfohlen)")
    return name


def resolve_channels(choice, de_stream):
    if choice in ("auto", None, ""):
        n = de_stream["channels"]
        if n <= 1:
            return 1
        if n == 2:
            return 2
        return 6 if n <= 6 else 8
    return {"mono": 1, "stereo": 2, "2.0": 2, "5.1": 6, "7.1": 8}[choice]


def dialnorm(path, rel, codec):
    """Lautstärke-Angabe einer AC3- oder E-AC3-Spur (−1 bis −31 dB). Der Verstärker senkt die Spur danach um 31 + Angabe dB ab. None, wenn es keine gibt."""
    if codec not in ("ac3", "eac3"):
        return None
    p = subprocess.run([ff.FFMPEG, "-v", "error", "-nostdin", "-i", path, "-map", f"0:a:{rel}", "-c", "copy", "-t", "2", "-f", codec, "pipe:1"], capture_output=True, check=False, **ff._POPEN_KW)
    i = p.stdout.find(b"\x0b\x77")
    b = p.stdout[i:i + 16]
    if i < 0 or len(b) < 16:
        return None
    bits, pos = int.from_bytes(b, "big"), 0

    def get(n):
        nonlocal pos
        pos += n
        return bits >> (128 - pos) & ((1 << n) - 1)
    if codec == "ac3":
        get(16 + 16 + 8 + 5 + 3)
        m = get(3)
        get((2 if m & 1 and m != 1 else 0) + (2 if m & 4 else 0) + (2 if m == 2 else 0) + 1)
    else:
        get(16 + 2 + 3 + 11 + 2 + 2 + 3 + 1 + 5)
    return -(get(5) or 31)


def default_bitrate(fmt, ch, de_stream=None, same_codec=False):
    spec = FORMATS[fmt]
    if not spec.get("rates"):
        return None
    if same_codec and de_stream and de_stream.get("bit_rate"):
        return f"{max(64, de_stream['bit_rate'] // 1000)}k"
    key = max(k for k in spec["rates"] if k <= max(2, ch)) if any(k <= ch for k in spec["rates"]) \
        else min(spec["rates"])
    return spec["rates"][key]


def writer_cmd(fmt, ch, sr, bitrate, out_path, lang="ger", title="Deutsch (angepasst)", norm=None):
    spec = FORMATS[fmt]
    cmd = [ff.FFMPEG, "-v", "error", "-y", "-f", "f32le", "-ar", str(sr), "-ac", str(ch), "-i", "pipe:0",
           "-c:a", spec["codec"]] + spec["args"]
    if bitrate:
        cmd += ["-b:a", bitrate]
    if norm and spec["codec"] in ("ac3", "eac3"):
        cmd += ["-dialnorm", str(norm)]
    if spec["codec"] == "libopus" and ch > 2:
        cmd += ["-mapping_family", "1"]
    cmd += ["-metadata:s:a:0", f"language={lang}", "-metadata:s:a:0", f"title={title}", out_path]
    return cmd


# ---------------------------------------------------------------------------
# Untertitel
# ---------------------------------------------------------------------------
def _parse_ts(s):
    h, m, rest = s.strip().replace(".", ",").split(":")
    sec, ms = rest.split(",")
    return int(h) * 3600 + int(m) * 60 + int(sec) + int(ms.ljust(3, "0")[:3]) / 1000


def parse_srt(text):
    cues = []
    blocks = re.split(r"\r?\n\s*\r?\n", text.replace("﻿", ""))
    for b in blocks:
        lines = [l for l in b.strip().splitlines()]
        for i, l in enumerate(lines):
            if "-->" in l:
                a, z = l.split("-->")
                try:
                    t0, t1 = _parse_ts(a), _parse_ts(z.split()[0])
                except Exception:
                    break
                txt = "\n".join(lines[i + 1:]).strip()
                if txt:
                    cues.append((t0, t1, txt))
                break
    return cues


def read_text_file(path):
    with open(path, "rb") as f:
        raw = f.read()
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            pass
    return raw.decode("utf-8", "replace")


def extract_sub_track(video_path, rel, tmp_dir):
    if video_path.lower().endswith(ff.AIR):
        from . import teletext as TT                # den kann ffmpeg meist nicht lesen
        subs = ff.probe(video_path)["subs"]
        if rel < len(subs) and subs[rel]["codec"] == TT.CODEC:
            return TT.read(video_path, rel)
    out = os.path.join(tmp_dir, f"subs_{rel}.srt")
    ff.run([ff.FFMPEG, "-v", "error", "-y", "-i", video_path, "-map", f"0:s:{rel}", "-c:s", "srt", out])
    return parse_srt(read_text_file(out))


def _ts(t):
    t = max(0.0, t)
    ms = int(round(t * 1000))
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def srt_text(cues):
    return "".join(f"{i}\n{_ts(a)} --> {_ts(b)}\n{t}\n\n" for i, (a, b, t) in enumerate(cues, 1))


def write_srt(cues, path):
    with open(path, "w", encoding="utf-8") as f:
        f.write(srt_text(cues))


def write_said(cues, film, lang):
    """Der unübersetzte Text zu übersetzten Untertiteln, mit denselben Zeiten, neben dem Film: zum Nachlesen oder selbst Übersetzen. Player laden ihn nicht als Forced. -> Datei"""
    p = f"{os.path.splitext(film)[0]}.{lang}.original.srt"
    write_srt(cues, p)
    return p


def forced_cues(cues, inserts, shift):
    """Untertitel, die (in der Zeitachse der englischen Spur) mit eingefügten Stellen überlappen.
    shift: Zeit der Untertitel minus Zeit der englischen Tonspur."""
    out = []
    for a, b, t in cues:
        a2, b2 = a - shift, b - shift
        for s, e in inserts:
            ov = min(b2, e) - max(a2, s)
            if ov > 0.25 * (b2 - a2) or ov > 0.4:
                out.append((a2, b2, t))
                break
    return out


# ---------------------------------------------------------------------------
# Kapitel
# ---------------------------------------------------------------------------
def write_chapters(path, chapters, total):
    chapters = sorted(chapters, key=lambda c: c[0])
    with open(path, "w", encoding="utf-8") as f:
        f.write(";FFMETADATA1\n")
        for i, (st, title) in enumerate(chapters):
            en = chapters[i + 1][0] if i + 1 < len(chapters) else total
            if en <= st:
                en = st + 0.001
            t = title.replace("=", "\\=").replace(";", "\\;").replace("#", "\\#")
            f.write(f"[CHAPTER]\nTIMEBASE=1/1000\nSTART={int(st * 1000)}\nEND={int(en * 1000)}\ntitle={t}\n")


# ---------------------------------------------------------------------------
# MKV
# ---------------------------------------------------------------------------
COPY_CODECS = {"ac3": "ac3", "eac3": "eac3", "dts": "dts", "truehd": "truehd"}     # jedes Paket für sich lesbar, ohne Vorlauf: lässt sich an Paketgrenzen kürzen


def _entry(whole, first, d, step, room):
    """TrueHD lässt sich nur ab einem Einstiegspunkt lesen, etwa alle 0,1 s kommt einer. Gesucht ist der letzte, der noch vor den Beginn passt, sonst der nächste danach"""
    r = subprocess.run([ff.FFPROBE, "-v", "error", "-select_streams", "a:0", "-read_intervals", f"%+#{first + 400}", "-show_entries", "packet=flags", "-of", "csv=p=0", whole], capture_output=True, text=True, check=True, **ff._POPEN_KW)
    keys = [k for k, x in enumerate(r.stdout.split()) if "K" in x]
    before = [k for k in keys if k <= first and k * step - d >= -room]
    return before[-1] if before else next(k for k in keys if k >= first)


def _skipped(path, a_rel, whole):
    """So viele Sekunden am Anfang lässt die Quelle beim Abspielen weg (Encoder-Vorlauf laut Container). None: nicht derselbe Ton."""
    def head(p, rel):
        r = subprocess.run([ff.FFMPEG, "-v", "error", "-nostdin", "-i", p, "-map", f"0:a:{rel}", "-t", "40", "-ac", "1", "-ar", "48000", "-f", "f32le",
                            "pipe:1"], capture_output=True, check=True, **ff._POPEN_KW)
        return np.frombuffer(r.stdout, np.float32)
    a, b = head(path, a_rel), head(whole, 0)
    n = min(len(a), len(b)) - 4096
    if n < 4096:
        return None
    for s in (0, 256, 1536, 512, 1024, 1280, 2048):
        if np.abs(a[2048:n] - b[2048 + s:n + s]).max() < 2e-3:
            return s / 48000
    return None


def copy_packets(path, a_rel, codec, d, dur, room, out):
    """Tonspur ohne Neukodieren übernehmen: die Pakete, die dur Sekunden Film ab Versatz d abdecken. room: so weit (s) darf das erste Paket
    vor dem Film beginnen. Rückgabe: Beginn des ersten Pakets auf der Zeitachse des Films (s, unter eine Paketlänge) oder None."""
    whole = out + ".ganz." + COPY_CODECS[codec]
    try:
        for cmd in ([ff.FFMPEG, "-v", "error", "-nostdin", "-y", *ff.inp(path), "-map", f"0:a:{a_rel}", "-c", "copy", "-f", COPY_CODECS[codec], whole], None):
            if cmd is None:
                r = subprocess.run([ff.FFPROBE, "-v", "error", "-select_streams", "a:0", "-read_intervals", "%+#3", "-show_entries",
                                    "frame=nb_samples:stream=sample_rate", "-of", "json", whole], capture_output=True, text=True, check=True, **ff._POPEN_KW)
                x = json.loads(r.stdout)
                n = {int(f["nb_samples"]) for f in x["frames"]}
                if len(n) != 1:
                    return None
                step = n.pop() / int(x["streams"][0]["sample_rate"])
            else:
                subprocess.run(cmd, capture_output=True, check=True, **ff._POPEN_KW)
        skip = _skipped(path, a_rel, whole)
        if skip is None:
            ff.dbg("[Kopie] Paketstrom klingt anders als die Quelle, es wird neu kodiert")
            return None
        d += skip                       # ab hier: Versatz gegen den Paketstrom
        first = max(0, math.floor(d / step + 1e-6))
        if first * step - d < -room:
            first += 1
        if codec == "truehd":
            first = _entry(whole, first, d, step, room)
        last = math.ceil((dur + d) / step - 1e-6)
        subprocess.run([ff.FFMPEG, "-v", "error", "-nostdin", "-y", "-i", whole, "-c", "copy", "-bsf:a", f"noise=drop='lt(n,{first})+gte(n,{last})'",
                        "-f", COPY_CODECS[codec], out], capture_output=True, check=True, **ff._POPEN_KW)
        return first * step - d
    except (OSError, ValueError, KeyError, StopIteration, subprocess.CalledProcessError) as e:
        ff.dbg(f"[Kopie] nicht möglich, es wird neu kodiert: {e}")
        return None
    finally:
        if os.path.exists(whole):
            os.remove(whole)


def mux_mkv(video_info, audios, offset, out_path, plan, subs=(), chapters_path=None, progress=None, meta=None, leads=None):
    """audios: [(pfad, sprache3, titel)] – neue Spuren (erste = Haupt-Spur). plan: siehe plan_tracks.
    meta: zusätzliche Datei-Angaben, z. B. {"title": "…", "IMDB": "tt…", "TMDB": "tv/1428"}.
    subs: [(srt-pfad, sprache3, titel, forced)]. leads: {Nummer der neuen Spur: Beginn in s} für unverändert kopierte Spuren."""
    vp = video_info["path"]
    P = progress or (lambda f: None)
    side = None
    own = [x["rel"] for x in plan[1] if x["new"] is None]
    if own:
        # Original-Untertitel zuerst in eine kleine Zwischendatei: Liest ffmpeg sie aus der großen
        # Videodatei, wartet es dort auf den nächsten Untertitel und schreibt die neue Tonspur als
        # Block weit hinten in die Datei – Player bleiben dann hängen (Fehler bis 1.9.1).
        side = out_path[:-4] + ".untertitel.mks"
        xc = [ff.FFMPEG, "-v", "error", "-y", *ff.inp(vp), *(t for k in own for t in ("-map", f"0:s:{k}")), "-c", "copy"]
        if any(video_info["subs"][k]["codec"] == "mov_text" for k in own):
            xc += ["-c:s", "srt"]  # MP4-Untertitel können nicht 1:1 ins MKV
        xc += ["-default_mode", "infer_no_subs", "-f", "matroska", side]
        try:
            ff.run_progress(xc, video_info["duration"], lambda f: P(0.3 * f))
        except Exception:
            if os.path.exists(side):
                os.remove(side)
            raise
    try:
        _mux(video_info, audios, offset, out_path, plan, subs, chapters_path,
             (lambda f: P(0.3 + 0.7 * f)) if side else P, side, meta, leads or {})
    finally:
        if side and os.path.exists(side):
            os.remove(side)


def trim(src, dst, start, end, progress=None):
    """Film ohne Neukodieren zuschneiden. Der Anfang rutscht auf das nächste Schlüsselbild davor (ffmpeg zieht beim Springen 0,13 s ab, das ist
    eingerechnet). Rückgabe: tatsächlicher Beginn in s."""
    r = ff.run([ff.FFPROBE, "-v", "error", "-select_streams", "V:0", "-read_intervals", f"{max(0.0, start - 20):.3f}%{start + 0.5:.3f}", "-show_entries", "packet=pts_time,flags", "-of", "csv=p=0", src])
    keys = [float(x.split(",")[0]) for x in r.stdout.split() if "K" in x.split(",")[1] and x[:1].isdigit()]
    info = ff.probe(src)
    keys = [k - info["start_time"] for k in keys if k - info["start_time"] <= start + 0.001]
    at = max(keys, default=0.0) if start > 0 else 0.0
    ff.run_progress([ff.FFMPEG, "-v", "error", "-y", "-ss", f"{at + 0.14:.3f}" if at else "0", "-t", f"{end - at - (0.14 if at else 0):.3f}", "-i", src, "-map", "0", "-c", "copy", "-map_chapters", "0", "-avoid_negative_ts", "make_zero",
                     "-default_mode", "infer_no_subs", dst], end - at, progress or (lambda f: None))
    return at


def _flags(stream, default):
    """Kennzeichen einer Originalspur (Kommentar, Forced, Hörgeschädigte …), Standard neu festgelegt."""
    return [x for x in stream.get("flags", ()) if x not in ("default", "attached_pic")] + (["default"] if default else [])


FLAG_NAMES = {"original": "Originalsprache", "comment": "Kommentar", "forced": "Forced", "hearing_impaired": "Hörgeschädigte", "visual_impaired": "Audiodeskription"}


def clean_tracks(raw, info):
    """Auswahl aus Browser, Fenster oder Kommandozeile prüfen und vereinheitlichen (siehe plan_tracks). ValueError bei Unsinn."""
    from . import translate as TR
    out, seen = [], set()
    for t in raw or ():
        kind = t.get("kind")
        n = {"new": 1, "audio": len(info["audio"]), "sub": len(info["subs"])}.get(kind)
        rel = int(t.get("rel") or 0)
        if n is None or not 0 <= rel < n:
            raise ValueError("Diese Spur gibt es nicht.")
        if (kind, rel) in seen:
            raise ValueError("Eine Spur ist doppelt ausgewählt.")
        seen.add((kind, rel))
        x = dict(kind=kind, rel=rel, default=bool(t.get("default")))
        if t.get("title") is not None:
            x["title"] = " ".join(str(t["title"]).split())[:200]
        if t.get("lang"):
            if t["lang"] not in TR.BY_CODE:
                raise ValueError("Unbekannte Sprache.")
            x["lang"] = TR.iso3(t["lang"])
        if t.get("flags") is not None:
            if any(f not in FLAG_NAMES for f in t["flags"]):
                raise ValueError("Unbekanntes Kennzeichen.")
            # was hier nicht einstellbar ist (z. B. „Übersetzung“), bleibt erhalten
            old = info["audio" if kind == "audio" else "subs"][rel]["flags"] if kind != "new" else []
            x["flags"] = [f for f in old if f not in FLAG_NAMES and f not in ("default", "attached_pic")] + list(dict.fromkeys(t["flags"]))
        out.append(x)
    if out and ("new", 0) not in seen:
        raise ValueError("Die neue Tonspur muss dabei sein.")
    return tuple(out)


# Untertitel, die MKV nicht aufnehmen kann: Videotext aus TV-Aufnahmen und ähnliches. Mit ihnen scheitert das ganze Zusammenfügen
NOT_IN_MKV = {"dvb_teletext", "eia_608", "eia_708", "arib_caption", "xsub"}


def track_list(info):
    """Spuren einer Datei für die Auswahl: [dict(kind, rel, text, title, lang, flags, default)]"""
    from . import translate as TR
    out = []
    for kind, xs in (("audio", info["audio"]), ("sub", [s for s in info["subs"] if s["codec"] not in NOT_IN_MKV])):
        for x in xs:
            ch = {1: "Mono", 2: "Stereo", 6: "5.1", 8: "7.1"}.get(x.get("channels"), "")
            what = {"subrip": "Text (SRT)", "ass": "Text (ASS)", "mov_text": "Text", "dvd_subtitle": "Bild (DVD)",
                    "hdmv_pgs_subtitle": "Bild (Blu-ray)"}.get(x["codec"], x["codec"].upper())
            out.append(dict(kind=kind, rel=x["rel"], text=f"{what} {ch}".strip(), title=x["title"], lang=TR.lang_from_tag(x["lang"]) or "",
                            flags=[f for f in x["flags"] if f in FLAG_NAMES], default=x["default"]))
    return out


def plan_tracks(video_info, audios, subs=(), keep_orig=True, default_audio=0, orig_names=None, tracks=()):
    """Welche Spuren die Datei in welcher Reihenfolge bekommt: (Ton, Untertitel), je Spur
    dict(new=Nummer der neuen Spur oder None, rel=Originalspur oder None, lang, title, flags). lang/title None = wie im Original.

    tracks: Auswahl aus dem Track Manager, in der gewünschten Reihenfolge: dict(kind="new"|"audio"|"sub", rel, title, lang,
    flags, default). Nur Genanntes kommt mit; neue Untertitel stehen immer vorn, weitere neue Tonspuren direkt hinter der ersten."""
    new = [dict(new=n, rel=None, lang=a[1], title=a[2], flags=[]) for n, a in enumerate(audios)]
    A, S = [], []
    if tracks:
        dflt = None
        for t in tracks:
            if t["kind"] == "new":
                if new[0] in A:
                    continue
                new[0].update({k: t[k] for k in ("title", "lang") if t.get(k)})
                new[0]["flags"] = [f for f in t.get("flags") or () if f != "default"]
                A += new
                got = new[0]
            else:
                src = video_info["audio" if t["kind"] == "audio" else "subs"]
                if not 0 <= t["rel"] < len(src) or any(x["rel"] == t["rel"] for x in (A if t["kind"] == "audio" else S)):
                    continue
                o = src[t["rel"]]
                lang, title = (orig_names or {}).get(t["rel"], (None, None)) if t["kind"] == "audio" else (None, None)
                got = dict(new=None, rel=t["rel"], lang=t.get("lang") or lang, title=title if t.get("title") is None else t["title"],
                           flags=[f for f in t["flags"] if f != "default"] if t.get("flags") is not None else _flags(o, False))
                (A if t["kind"] == "audio" else S).append(got)
            if t.get("default"):
                if t["kind"] == "sub":
                    got["flags"].append("default")
                elif dflt is None:
                    dflt = got
        if new[0] not in A:
            A = new + A
        (dflt or new[0])["flags"].append("default")
    else:
        A = list(new)
        if keep_orig:
            for a in video_info["audio"]:
                lang, title = (orig_names or {}).get(a["rel"], (None, None))
                A.append(dict(new=None, rel=a["rel"], lang=lang, title=title, flags=_flags(a, False)))
            S = [dict(new=None, rel=s["rel"], lang=None, title=None, flags=_flags(s, s["default"])) for s in video_info["subs"]]
        k = len(audios) + default_audio - 1 if default_audio else 0
        A[k if 0 <= k < len(A) else 0]["flags"].append("default")
    ns = [dict(new=n, rel=None, lang=x[1], title=x[2], flags=["forced"] if x[3] in (True, "forced") else ["hearing_impaired"] if x[3] == "sdh" else []) for n, x in enumerate(subs)]
    # Mitgebrachte Forced-Untertitel werden nur dann Standard, wenn sie zur Sprache der neuen Tonspur gehören
    first = next((x for x, s in zip(ns, subs) if s[3] is True or s[3] == "forced" and audios and s[1] == audios[0][1]), None)
    if first:                           # eine neue Forced-Spur ist der Standard, sonst bleibt er, wo er war
        first["flags"].append("default")
        for x in S:
            x["flags"] = [f for f in x["flags"] if f != "default"]
    return A, ns + [x for x in S if video_info["subs"][x["rel"]].get("codec") not in NOT_IN_MKV]


def only_langs(plan, video_info, langs):
    """Original-Spuren in anderen Sprachen weglassen. Spuren ohne Sprachangabe und neue bleiben. Rückgabe: (Plan, Zahl der weggelassenen)."""
    from . import translate as TR
    want = {x.strip().lower() for x in langs.split(",") if x.strip()}
    A, S = plan
    keep = lambda x, src: x["new"] is not None or (TR.lang_from_tag(src[x["rel"]]["lang"]) or None) in want | {None}
    A2, S2 = [x for x in A if keep(x, video_info["audio"])], [x for x in S if keep(x, video_info["subs"])]
    if A2 and not any("default" in x["flags"] for x in A2):
        A2[0]["flags"].append("default")
    return (A2, S2), len(A) + len(S) - len(A2) - len(S2)


def without_default(plan):
    """Keine Spur als Standard: Viele Player beachten sonst die eigene Einstellung zur Sprache nicht. Forced bleibt Forced"""
    return tuple([dict(x, flags=[f for f in x["flags"] if f != "default"]) for x in xs] for xs in plan)


def _mux(video_info, audios, offset, out_path, plan, subs, chapters_path, P, side, meta=None, leads={}):
    # AVI (DivX/Xvid mit B-Bildern) hat Bilder ohne Zeitstempel – die nimmt das MKV-Format nicht an
    if not video_info.get("lead"):
        offset -= (base := ff.ahead(video_info, [x["rel"] for x in plan[0] if x["new"] is None]))
    else:
        base = 0.0
    cmd = [ff.FFMPEG, "-v", "error", "-y", "-fflags", "+genpts", *(["-itsoffset", f"{video_info['lead']:.6f}"] if video_info.get("lead") else []), *ff.inp(video_info["path"])]
    n_in = 1
    a0 = n_in
    for k, (pth, _, _) in enumerate(audios):
        cmd += ["-itsoffset", f"{offset + leads.get(k, 0.0):.6f}", "-i", pth]
        n_in += 1
    s0 = n_in
    for sub in subs:
        # ffmpeg zieht bei einer Datei nur aus Bild-Untertiteln die Zeit des ersten Pakets ab
        first = ff.run([ff.FFPROBE, "-v", "error", "-show_entries", "format=start_time", "-of", "csv=p=0", sub[0]], check=False).stdout.strip() if sub[0].endswith(".mks") else ""
        cmd += ["-itsoffset", f"{offset + (float(first) if first[:1].isdigit() else 0.0):.6f}", "-i", sub[0]]
        n_in += 1
    side_idx = chap_idx = None
    if side:
        cmd += [*(["-itsoffset", f"{-base:.6f}"] if base else []), "-i", side]
        side_idx, n_in = n_in, n_in + 1
    if chapters_path:
        cmd += ["-i", chapters_path]
        chap_idx, n_in = n_in, n_in + 1
    cmd += ["-map", "0:V?"]   # V = echtes Video, ohne Coverbilder (sonst bleibt der Ton in Playern stumm)
    A, S = plan
    own = [x["rel"] for x in S if x["new"] is None]          # in dieser Reihenfolge stehen sie in der Zwischendatei
    for x in A:
        cmd += ["-map", f"0:a:{x['rel']}" if x["new"] is None else f"{a0 + x['new']}:a"]
    for x in S:
        cmd += ["-map", f"{side_idx}:s:{own.index(x['rel'])}" if x["new"] is None else f"{s0 + x['new']}:s"]
    cmd += ["-map", "0:t?"]
    have = set(ff.attached(video_info["path"])) if video_info.get("fonts") else set()
    for f in video_info.get("fonts") or ():
        new = [(k, n) for k, n in enumerate(ff.attached(f)) if n not in have]
        have |= {n for _, n in new}
        cmd += [z for k, _ in new for z in ("-map", f"{n_in}:t:{k}")]
        if new:
            at = len(cmd) - 1 - cmd[::-1].index("-i") + 2          # die Eingabe gehört vor alle Zuordnungen
            cmd[at:at] = ["-i", f]
            n_in += 1
    cmd += ["-c", "copy"]
    for n, x in enumerate(A):
        if x["new"] is None and ff.aac_in_ts(video_info["path"], x["rel"]):
            cmd += [f"-bsf:a:{n}", "aac_adtstoasc"]
    if video_info.get("aspect") and video_info["video"]:
        cmd += AS.args(video_info["video"][0], video_info["aspect"])
    if chap_idx is not None:
        cmd += ["-map_chapters", str(chap_idx)]
    for kind, xs in (("a", A), ("s", S)):
        for n, x in enumerate(xs):
            cmd += [f"-disposition:{kind}:{n}", "+".join(dict.fromkeys(x["flags"])) or "0"]
            if x["lang"]:
                cmd += [f"-metadata:s:{kind}:{n}", f"language={x['lang']}"]
            if x["title"] is not None:
                cmd += [f"-metadata:s:{kind}:{n}", f"title={x['title']}"]
    for k, v in (meta or {}).items():
        if v:
            cmd += ["-metadata", f"{k}={v}"]
    # sonst erklärt ffmpeg eine Forced-Spur zum Standard, und ohne Standard von sich aus die erste Tonspur
    cmd += ["-default_mode", "infer_no_subs" if any("default" in x["flags"] for x in A) or not A else "passthrough", out_path]
    ff.run_progress(cmd, video_info["duration"], P)
