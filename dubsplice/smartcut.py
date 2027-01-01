"""Bild schneiden, ohne den ganzen Film neu zu kodieren: Neu entstehen nur eingesetzte Szenen und die Bilder zwischen einem Schnitt und dem nächsten Schlüsselbild.

Ein Film in H.264 oder H.265 lässt sich nur an Schlüsselbildern auftrennen. Liegt ein Schnitt daneben, wird das Stück bis dorthin neu kodiert, alles andere wandert unverändert
in die neue Datei. Neue Teile tragen eine eigene Kennung (sps-id), damit ihre Angaben die des Films nicht überschreiben. Geht es nicht sicher, sagt possible nein,
und der Film wird wie früher ganz neu kodiert.

H.265 kennt keine eigene Kennung je Teil, dort stehen die Angaben des Kodierers vor jedem Schlüsselbild. Viele dieser Filme haben offene Bildgruppen, deren
Schlüsselbilder (CRA) noch zu früheren Bildern gehören. Beginnt ein Stück mit so einem, wird es zu einem Neubeginn erklärt (BLA), wie es die Norm fürs Schneiden vorsieht.

MPEG-2 (DVD) ist einfacher: Die Angaben stehen vor jeder Bildgruppe. Auch dort sind die Gruppen meist offen, die erste eines Stücks wird deshalb zur geschlossenen."""
import os
import subprocess
from fractions import Fraction

from . import cutout as CO, ff, filetools as FT

LEAST = 4.0             # s: Kürzeres unverändert zu übernehmen lohnt keine zwei Nahtstellen
PROFILES = {"High": "high", "Main": "main", "Constrained Baseline": "baseline", "Baseline": "baseline"}
REACH = 40.0            # s: so weit wird nach einem Schlüsselbild gesucht


def possible(path, look):
    """Lässt sich dieser Film so schneiden? -> Angaben für den Kodierer (siehe depth.encoder) oder None"""
    try:
        r = ff.run([ff.FFPROBE, "-v", "error", "-select_streams", "V:0", "-show_entries", "stream=codec_name,profile,level,pix_fmt,width,height,r_frame_rate,avg_frame_rate,field_order", "-of", "default=nw=1", path]).stdout
        v = dict(x.split("=", 1) for x in r.splitlines() if "=" in x)
        fps = look["fps"]
        even = all(int(v[k]) % 2 == 0 for k in ("width", "height"))
        steady = all(abs(float(Fraction(v[k])) - float(fps)) < 0.002 * float(fps) for k in ("r_frame_rate", "avg_frame_rate"))
        if v["codec_name"] == "mpeg2video":                     # „verkämmt“ steht bei PAL-DVDs fast immer da, auch wenn es ganze Bilder sind. Was wirklich verkämmt ist, hat look["ref"]
            if look["ref"] or not even or not steady or v["pix_fmt"] != "yuv420p":
                return None
            field = {"tt": "tff", "bb": "bff"}.get(v.get("field_order"), "")
            return dict(codec="mpeg2video", field=field, args=["-flags", "+ilme+ildct"] if field else [])
        if v.get("field_order", "progressive") not in ("progressive", "unknown") or look["ref"] or not even or not steady:
            return None
        if v["codec_name"] == "hevc" and (v["profile"], v["pix_fmt"]) in (("Main", "yuv420p"), ("Main 10", "yuv420p10le")):
            level = int(v["level"]) if v.get("level", "").isdigit() and 30 <= int(v["level"]) <= 186 else 0
            # high-tier=0 ließe große Bilder nicht so viele Daten wie der Film selbst
            return dict(codec="hevc", params="open-gop=0:aud=1" + (f":level-idc={level / 30:.1f}" if level else ""))
        if v["codec_name"] != "h264" or v["profile"] not in PROFILES or v["pix_fmt"] != "yuv420p":
            return None
    except (KeyError, ValueError, ZeroDivisionError, RuntimeError):
        return None
    level = int(v["level"]) if v.get("level", "").isdigit() and 10 <= int(v["level"]) <= 62 else 41
    b = [] if PROFILES[v["profile"]] == "baseline" else ["-bf", "2"]
    # Farbangaben setzt depth.encoder über x264 und nicht über -colorspace und Co.: Dort rechnet ffmpeg das Bild um, und die neuen Teile wären zwei Stufen dunkler
    return dict(codec="h264", args=["-profile:v", PROFILES[v["profile"]], *b], params=f"open-gop=0:level={level / 10}:sps-id=5:aud=1")


def _count(path):
    r = ff.run([ff.FFPROBE, "-v", "error", "-select_streams", "V:0", "-count_packets", "-show_entries", "stream=nb_read_packets", "-of", "csv=p=0", path]).stdout
    return int(r.strip().strip(",") or 0)


def _fresh_start(path, t, codec="h264"):
    """Lässt sich der Film bei diesem Schlüsselbild neu beginnen? Bei H.264 nur, wenn er dort wirklich neu ansetzt (IDR): Bei offenen Bildgruppen greifen Bilder
    dahinter noch auf frühere zurück, und neue Angaben dürfen dort nicht gelten. ffmpeg sähe darüber hinweg, manches Gerät nicht. Bei H.265 geht es auch dort, siehe _reborn"""
    if codec == "mpeg2video":
        return True                                             # siehe _closed
    # 0,14 s zu weit gesprungen landet ffmpeg bei Filmen mit B-Bildern genau auf dem Schlüsselbild, siehe cutout._parts
    r = subprocess.run([ff.FFMPEG, "-v", "error", "-nostdin", *(["-ss", f"{t + 0.14:.3f}"] if t > 0.01 else []), "-i", path, "-map", "0:V", "-c", "copy", "-frames:v", "1", "-bsf:v", f"{codec}_mp4toannexb", "-f", codec, "pipe:1"],
                       stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, **ff._POPEN_KW)
    units = [x for x in r.stdout.split(b"\0\0\1")[1:] if x]
    return any(16 <= x[0] >> 1 & 63 <= 21 for x in units) if codec == "hevc" else any(x[0] & 31 == 5 for x in units)


def _reborn(path, tmp):
    """Ein übernommenes Stück H.265 so herrichten, dass es für sich steht: Angaben des Kodierers vor jedes Schlüsselbild, und ein offenes Schlüsselbild (CRA) am Anfang
    wird zu einem Neubeginn ohne Vorläufer (BLA_N_LP). Beide sind gleich aufgebaut, nur die Kennung ist eine andere. Die Zusatzdaten von Dolby Vision (62) fallen weg: Neue Teile haben keine, und halb und halb flackert es. -> neue Datei"""
    out = path[:-4] + "_neu.mkv"
    ff.run([ff.FFMPEG, "-v", "error", "-nostdin", "-y", "-i", path, "-map", "0:V", "-c", "copy", "-bsf:v", "filter_units=remove_types=62,hevc_mp4toannexb", "-write_crc32", "0", out])
    size, pos = [int(x) for x in ff.run([ff.FFPROBE, "-v", "error", "-select_streams", "V:0", "-read_intervals", "%+#1", "-show_entries", "packet=size,pos", "-of", "default=nw=1:nk=1", out]).stdout.split()[:2]]
    with open(out, "r+b") as f:
        f.seek(pos)
        b = f.read(size + 64)
        for start in range(64):                                 # davor steht der Kopf des Behälters
            at, units = start, []
            while at < start + size and at + 4 <= len(b):
                units.append(at + 4)
                at += 4 + int.from_bytes(b[at:at + 4], "big")
            if at == start + size:
                break
        else:
            raise RuntimeError("Der Anfang eines Stücks ließ sich nicht lesen.")
        for u in units:
            if b[u] >> 1 & 63 == 21:
                f.seek(pos + u)
                f.write(bytes([b[u] & 0x81 | 18 << 1]))
    return out


def _closed(path):
    """Ein übernommenes Stück MPEG-2 so herrichten, dass es für sich steht: Die Bilder vor dem ersten Schlüsselbild sind schon weg, also zählt die Gruppe ab ihm, und sie gilt als geschlossen. -> neue Datei"""
    out = path[:-4] + "_neu.mkv"
    ff.run([ff.FFMPEG, "-v", "error", "-nostdin", "-y", "-i", path, "-map", "0:V", "-c", "copy", "-write_crc32", "0", out])
    rows = ff.run([ff.FFPROBE, "-v", "error", "-select_streams", "V:0", "-read_intervals", "%+#60", "-show_entries", "packet=size,pos,flags", "-of", "csv=p=0", out]).stdout.split()
    first = None
    with open(out, "r+b") as f:
        for n, r in enumerate(rows):
            size, pos, flags = r.split(",")[:3]
            if n and "K" in flags:                              # die nächste Gruppe
                break
            f.seek(int(pos))
            b = bytearray(f.read(int(size) + 64))
            at = b.find(b"\0\0\1\xb8", 0, int(size))          # dahinter beginnt schon das nächste Bild
            if at >= 0:
                b[at + 7] = b[at + 7] & 0x9F | 0x40
            i = b.find(b"\0\0\1\0", 0, int(size))
            if i < 0:
                raise RuntimeError("Der Anfang eines Stücks ließ sich nicht lesen.")
            k = b[i + 4] << 2 | b[i + 5] >> 6                   # die wievielte in der Gruppe
            first = k if first is None else first
            k = max(0, k - first)
            b[i + 4], b[i + 5] = k >> 2, (k & 3) << 6 | b[i + 5] & 0x3F
            f.seek(int(pos))
            f.write(b)
    if first is None:
        raise RuntimeError("Der Anfang eines Stücks ließ sich nicht lesen.")
    return out


def _split(path, a, b, dur, fps, codec="h264"):
    """Was sich zwischen a und b (Dateizeit) unverändert übernehmen lässt: (von, bis, letztes Bild) oder None. b am Ende des Films braucht kein Schlüsselbild"""
    tiny = 0.4 / fps
    k = [x for x in FT.keyframes(path, max(0.0, a - 1), min(dur, a + REACH)) if x >= a - tiny]
    k = next(([x] for x in k if x < 0.01 or _fresh_start(path, x, codec)), None)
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
        keep = _split(path, s["a"] + p["oe"], s["b"] + p["oe"], dur, q, codec["codec"]) if s["kind"] == "ref" else None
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
            f = _reborn(f, sub) if codec["codec"] == "hevc" else _closed(f) if codec["codec"] == "mpeg2video" else f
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
    ff.run([ff.FFMPEG, "-v", "error", "-nostdin", "-y", "-f", "concat", "-safe", "0", "-i", lst, "-map", "0:V", "-c", "copy", *(["-bsf:v", "h264_mp4toannexb,dump_extra=freq=keyframe"] if codec["codec"] == "h264" else []), out])
    if _count(out) != line[-1]["n1"]:
        raise RuntimeError("Beim Zusammensetzen fehlen Bilder.")
    return fresh
