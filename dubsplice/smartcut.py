"""Bild schneiden, ohne den ganzen Film neu zu kodieren: Neu entstehen nur eingesetzte Szenen und die Bilder zwischen einem Schnitt und dem nächsten Schlüsselbild.

Ein H.264-Film lässt sich nur an Schlüsselbildern auftrennen. Liegt ein Schnitt daneben, wird das Stück bis dorthin neu kodiert, alles andere wandert unverändert
in die neue Datei. Neue Teile tragen eine eigene Kennung (sps-id), damit ihre Angaben die des Films nicht überschreiben. Geht es nicht sicher, sagt possible nein,
und der Film wird wie früher ganz neu kodiert."""
import os
import subprocess
from fractions import Fraction

from . import cutout as CO, ff, filetools as FT

LEAST = 4.0             # s: Kürzeres unverändert zu übernehmen lohnt keine zwei Nahtstellen
PROFILES = {"High": "high", "Main": "main", "Constrained Baseline": "baseline", "Baseline": "baseline"}
PRIM = ("bt709", "bt470m", "bt470bg", "smpte170m", "smpte240m", "film", "bt2020")       # Farbangaben, die ffprobe und x264 kennen
CURVE = ("bt709", "gamma22", "gamma28", "smpte170m", "smpte240m", "linear", "iec61966-2-4", "iec61966-2-1", "bt2020-10")
MATRIX = ("bt709", "fcc", "bt470bg", "smpte170m", "smpte240m", "bt2020nc")
NAMES = {"gamma22": "bt470m", "gamma28": "bt470bg"}
REACH = 40.0            # s: so weit wird nach einem Schlüsselbild gesucht


def possible(path, look):
    """Lässt sich dieser Film so schneiden? -> Angaben für den Kodierer oder None"""
    try:
        r = ff.run([ff.FFPROBE, "-v", "error", "-select_streams", "V:0", "-show_entries", "stream=codec_name,profile,level,pix_fmt,width,height,r_frame_rate,avg_frame_rate,field_order,color_range,color_space,color_transfer,color_primaries",
                    "-of", "default=nw=1", path]).stdout
        v = dict(x.split("=", 1) for x in r.splitlines() if "=" in x)
        fps = look["fps"]
        even = all(int(v[k]) % 2 == 0 for k in ("width", "height"))
        steady = all(abs(float(Fraction(v[k])) - float(fps)) < 0.002 * float(fps) for k in ("r_frame_rate", "avg_frame_rate"))
        if v["codec_name"] != "h264" or v["profile"] not in PROFILES or v["pix_fmt"] != "yuv420p" or v.get("field_order", "progressive") not in ("progressive", "unknown") or look["ref"] or not even or not steady:
            return None
    except (KeyError, ValueError, ZeroDivisionError, RuntimeError):
        return None
    # Über x264 und nicht über -colorspace und Co.: Dort rechnet ffmpeg das Bild um, und die neuen Teile wären zwei Stufen dunkler
    marks = "".join(f":{o}={NAMES.get(v[k], v[k])}" for k, o, ok in (("color_primaries", "colorprim", PRIM), ("color_transfer", "transfer", CURVE), ("color_space", "colormatrix", MATRIX), ("color_range", "range", ("tv", "pc"))) if v.get(k) in ok)
    level = int(v["level"]) if v.get("level", "").isdigit() and 10 <= int(v["level"]) <= 62 else 41
    b = [] if PROFILES[v["profile"]] == "baseline" else ["-bf", "2"]
    return ["-profile:v", PROFILES[v["profile"]], *b, "-x264-params", f"open-gop=0:level={level / 10}:sps-id=5:aud=1{marks}"]


def _count(path):
    r = ff.run([ff.FFPROBE, "-v", "error", "-select_streams", "V:0", "-count_packets", "-show_entries", "stream=nb_read_packets", "-of", "csv=p=0", path]).stdout
    return int(r.strip().strip(",") or 0)


def _fresh_start(path, t):
    """Beginnt der Film bei diesem Schlüsselbild wirklich neu (IDR)? Bei offenen Bildgruppen greifen Bilder dahinter noch auf frühere zurück, und neue Angaben
    dürfen dort nicht gelten: ffmpeg sähe darüber hinweg, manches Gerät nicht"""
    # 0,14 s zu weit gesprungen landet ffmpeg bei Filmen mit B-Bildern genau auf dem Schlüsselbild, siehe cutout._parts
    r = subprocess.run([ff.FFMPEG, "-v", "error", "-nostdin", *(["-ss", f"{t + 0.14:.3f}"] if t > 0.01 else []), "-i", path, "-map", "0:V", "-c", "copy", "-frames:v", "1", "-bsf:v", "h264_mp4toannexb", "-f", "h264", "pipe:1"],
                       stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, **ff._POPEN_KW)
    return any(len(x) > 0 and x[0] & 31 == 5 for x in r.stdout.split(b"\0\0\1")[1:])


def _split(path, a, b, dur, fps):
    """Was sich zwischen a und b (Dateizeit) unverändert übernehmen lässt: (von, bis, letztes Bild) oder None. b am Ende des Films braucht kein Schlüsselbild"""
    tiny = 0.4 / fps
    k = [x for x in FT.keyframes(path, max(0.0, a - 1), min(dur, a + REACH)) if x >= a - tiny]
    k = next(([x] for x in k if x < 0.01 or _fresh_start(path, x)), None)
    if not k:
        return None
    if b >= dur - 1.5 / fps:
        return (k[0], dur, None) if dur - k[0] >= LEAST else None
    e = [x for x in FT.keyframes(path, max(0.0, b - REACH), b + 1) if x <= b + tiny]
    if not e or e[-1] - k[0] < LEAST:
        return None
    last = CO._last(path, e[-1])
    return None if last is None else (k[0], e[-1], last)


def write(p, line, codec, encode, out, tmp, say=lambda f: None):
    """Alle Stücke von line schreiben. encode(Stücke, Datei, Angaben für den Kodierer, say): der übliche Weg über den Kodierer. line bekommt die wirklichen Bildnummern.
    -> neu kodierte Bilder"""
    path, fps = p["ref"], Fraction(p["fps"])
    q, info = float(fps), ff.probe(path)
    dur = info["duration"]
    video = dict(info, audio=[], subs=[])
    parts, fresh, total, done = [], 0, line[-1]["n1"], 0

    def coded(s, a=None, b=None):
        """Ein Stück neu kodieren. a, b: nur dieser Teil des Films, in Dateizeit"""
        nonlocal fresh
        n = s["n1"] - s["n0"] if a is None else int(round((b - a) * q))
        if n < 1:
            return 0
        f = os.path.join(tmp, f"neu{len(parts)}.mkv")
        one = dict(s, n0=0, n1=n) if a is None else dict(s, a=a - p["oe"], b=b - p["oe"], n0=0, n1=n)
        encode([one], f, codec, lambda g: say(min(1.0, (done + g * n) / total)))
        n = _count(f)
        parts.append((f, n))
        fresh += n
        return n
    for s in line:
        n = 0
        keep = _split(path, s["a"] + p["oe"], s["b"] + p["oe"], dur, q) if s["kind"] == "ref" else None
        if keep is None:
            n = coded(s)
        else:
            a, b = s["a"] + p["oe"], s["b"] + p["oe"]
            k0, k1, last = keep
            if k0 - a > 0.5 / q:
                n += coded(s, a, k0)
                done += n
            sub = os.path.join(tmp, f"teil{len(parts)}")
            os.makedirs(sub)
            f = CO._parts(path, video, [(k0, k1)], sub, lambda g: None, only_video=True)[0]
            m = _count(f)
            parts.append((f, m))
            n += m
            if last is not None and b - (last + 1 / q) > 0.5 / q:
                n += coded(s, last + 1 / q, b)
        s["n0"], s["n1"] = sum(m for _, m in parts) - n, sum(m for _, m in parts)
        done = s["n1"]
        say(min(1.0, done / total))
    lst = os.path.join(tmp, "bildteile.txt")
    with open(lst, "w", encoding="utf-8") as f:
        f.write("ffconcat version 1.0\n" + "".join("file '" + x.replace("\\", "/").replace("'", "'\\''") + f"'\nduration {n / q:.6f}\n" for x, n in parts))
    # Jedes Schlüsselbild bekommt die Angaben seines Kodierers mit, sonst gälten überall die des ersten Stücks
    ff.run([ff.FFMPEG, "-v", "error", "-nostdin", "-y", "-f", "concat", "-safe", "0", "-i", lst, "-map", "0:V", "-c", "copy", "-bsf:v", "h264_mp4toannexb,dump_extra=freq=keyframe", out])
    if _count(out) != line[-1]["n1"]:
        raise RuntimeError("Beim Zusammensetzen fehlen Bilder.")
    return fresh
