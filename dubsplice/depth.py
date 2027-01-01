"""Farbtiefe und Kontrastumfang eines Films, damit neu kodiertes Bild zum übrigen passt.

8 Bit SDR wird wie bisher H.264. Filme mit 10 Bit, ob SDR oder HDR (HDR10, HLG), werden H.265 mit 10 Bit und behalten ihre Farbangaben samt der Angaben zum
Bildschirm, für den sie gemacht sind. Kommt eine eingesetzte Szene aus einer Fassung mit anderem Kontrastumfang, wird sie vorher umgerechnet."""
import atexit
import json
import os
import shutil
import tempfile

import numpy as np

from . import ff, filetools as FT

CURVES = {"smpte2084": "pq", "arib-std-b67": "hlg"}
WHITE = 203.0           # cd/m²: Weiß eines SDR-Bildes in HDR nach BT.2408
KNOWN = {"color_primaries": ("bt709", "bt470m", "bt470bg", "smpte170m", "smpte240m", "film", "bt2020"),
         "color_transfer": ("bt709", "gamma22", "gamma28", "smpte170m", "smpte240m", "linear", "iec61966-2-4", "iec61966-2-1", "bt2020-10", "smpte2084", "arib-std-b67"),
         "color_space": ("bt709", "fcc", "bt470bg", "smpte170m", "smpte240m", "bt2020nc"), "color_range": ("tv", "pc")}
NAMES = {"gamma22": "bt470m", "gamma28": "bt470bg"}
SEEN = {}
SDR = dict(hdr=None, deep=False, matrix="bt709")
PLACE = []              # Ordner der Farbtabellen, einer je Programmstart


def kind(path):
    """dict(codec, deep, hdr, marks, screen, light). deep: mehr als 8 Bit, hdr: pq, hlg oder None, marks: Farbangaben wie bei x264 und x265,
    screen und light: Angaben zu HDR10 im Format von x265, vision: Profil von Dolby Vision, 0 = keins"""
    key = path, os.path.getmtime(path)
    if key in SEEN:
        return SEEN[key]
    v = (json.loads(ff.run([ff.FFPROBE, "-v", "error", "-select_streams", "V:0", "-show_entries",
                            "stream=codec_name,pix_fmt,height,color_range,color_space,color_transfer,color_primaries:stream_side_data", "-of", "json", path]).stdout).get("streams") or [{}])[0]
    ways = (("color_primaries", "colorprim"), ("color_transfer", "transfer"), ("color_space", "colormatrix"), ("color_range", "range"))
    out = dict(codec=v.get("codec_name", ""), deep=any(x in v.get("pix_fmt", "") for x in ("p10", "p12")), hdr=CURVES.get(v.get("color_transfer")), screen="", light="", vision=0,
               matrix=v.get("color_space") if v.get("color_space") in KNOWN["color_space"] else "bt709" if (v.get("height") or 0) > 576 else "smpte170m",
               marks={o: NAMES.get(v[k], v[k]) for k, o in ways if v.get(k) in KNOWN[k]})
    sides = v.get("side_data_list") or []
    if out["hdr"] == "pq" and not any("side" in str(x).lower() and "aster" in str(x) for x in sides):       # oft stehen sie nur beim ersten Bild
        f = json.loads(ff.run([ff.FFPROBE, "-v", "error", "-select_streams", "V:0", "-read_intervals", "%+#1", "-show_entries", "frame_side_data", "-show_frames", "-of", "json", path], check=False).stdout or "{}")
        sides = sides + [s for x in f.get("frames") or [] for s in x.get("side_data_list") or []]
    for s in sides:
        if "dv_profile" in s:
            out["vision"] = int(s["dv_profile"])
        n = lambda k, unit: int(round(float(np.divide(*map(float, str(s[k]).split("/")))) * unit)) if "/" in str(s[k]) else int(round(float(s[k]) * unit))
        try:
            if "red_x" in s:
                c = {q: (n(f"{q}_x", 50000), n(f"{q}_y", 50000)) for q in ("green", "blue", "red", "white_point")}
                out["screen"] = "".join(f"{q}({x},{y})" for q, (x, y) in zip(("G", "B", "R", "WP"), c.values())) + f"L({n('max_luminance', 10000)},{n('min_luminance', 10000)})"
            if s.get("max_content"):
                out["light"] = f"{int(s['max_content'])},{int(s.get('max_average') or 0)}"
        except (KeyError, ValueError, ZeroDivisionError):
            continue
    SEEN[key] = out
    return out


def _light(v, hdr):
    """Von Werten 0 bis 1 zu Licht in cd/m², bei HLG noch ohne die Anpassung an den Schirm"""
    if hdr == "pq":
        m1, m2, c1, c2, c3 = 2610 / 16384, 2523 / 32, 3424 / 4096, 2413 / 128, 2392 / 128
        p = v ** (1 / m2)
        return 10000 * (np.maximum(p - c1, 0) / (c2 - c3 * p)) ** (1 / m1)
    return WHITE * v ** 2.4


def _code(x, hdr):
    """Licht in cd/m² (BT.2020) in Werte 0 bis 1"""
    if hdr == "pq":
        m1, m2, c1, c2, c3 = 2610 / 16384, 2523 / 32, 3424 / 4096, 2413 / 128, 2392 / 128
        p = (np.clip(x, 0, 10000) / 10000) ** m1
        return ((c1 + c2 * p) / (1 + c3 * p)) ** m2
    x = np.clip(x, 0, 1000) / 1000                          # Licht eines Schirms mit 1000 cd/m² zurück in Szenenlicht
    y = np.maximum(x @ [0.2627, 0.6780, 0.0593], 1e-9)[..., None]
    e = np.clip(x * y ** (1 / 1.2 - 1), 0, 1)
    a, b, c = 0.17883277, 0.28466892, 0.55991073
    return np.where(e <= 1 / 12, np.sqrt(3 * e), a * np.log(np.maximum(12 * e - b, 1e-9)) + c)


TO_2020 = np.array([[0.6274, 0.3293, 0.0433], [0.0691, 0.9195, 0.0114], [0.0164, 0.0880, 0.8956]])


def _lift(path, hdr):
    """Farbtabelle von SDR (BT.709) nach HDR (BT.2020)"""
    n = 33
    v = _light(np.linspace(0, 1, n), None)
    B, G, R = np.meshgrid(v, v, v, indexing="ij")
    x = _code(np.stack([R, G, B], -1) @ TO_2020.T, hdr)
    with open(path, "w", encoding="ascii") as f:
        f.write(f"LUT_3D_SIZE {n}\n" + "\n".join("%.6f %.6f %.6f" % tuple(r) for r in x.reshape(-1, 3)) + "\n")


def _folder():
    if not PLACE or not os.path.isdir(PLACE[0]):
        PLACE[:] = [tempfile.mkdtemp(prefix="dubsplice_licht_")]
        atexit.register(shutil.rmtree, PLACE[0], True)
    return PLACE[0]


def bridge(have, want):
    """Filter, der ein Bild der Art have in die Art want umrechnet, mit Komma am Ende. Leer, wenn beide denselben Kontrastumfang haben"""
    if have["hdr"] == want["hdr"] or have["hdr"] and want["hdr"]:
        return ""
    lut = os.path.join(_folder(), f"licht_{have['hdr']}_{want['hdr']}.cube")
    if not os.path.exists(lut):
        _lift(lut, want["hdr"]) if want["hdr"] else FT._cube(lut, have["hdr"] == "hlg")
    esc = lut.replace("\\", "/").replace(":", "\\:").replace("'", "\\'")
    name = lambda k: {"bt2020nc": "bt2020", "smpte170m": "bt601", "bt470bg": "bt601"}.get(k, "bt709")
    into = "bt2020" if want["hdr"] else name(want["matrix"])
    return (f"scale=in_color_matrix={name(have['matrix'])}:in_range=tv:out_range=pc,format=gbrp12le,lut3d=file='{esc}':interp=tetrahedral,scale=out_color_matrix={into}:out_range=tv,"
            f"format={'yuv420p10le' if want['deep'] else 'yuv420p'},setparams=color_primaries={'bt2020' if want['hdr'] else 'bt709'}:color_trc={dict(pq='smpte2084', hlg='arib-std-b67').get(want['hdr'], 'bt709')}:"
            f"colorspace={'bt2020nc' if want['hdr'] else want['matrix']},")


def encoder(k, crf, more=None):
    """Angaben für ffmpeg, um Bild der Art k zu kodieren. more: dict(args, params) für Teile, die zwischen unverändertem Bild stehen, siehe smartcut"""
    more = more or {}
    if more.get("codec") == "mpeg2video":               # Teile zwischen dem unveränderten Bild einer DVD, mit so viel Daten wie dort üblich
        return ["-c:v", "mpeg2video", "-q:v", "2", "-g", "12", "-bf", "2", "-maxrate", "9000k", "-bufsize", "1835k", "-pix_fmt", "yuv420p", *more.get("args", [])]
    marks = "".join(f":{a}={b}" for a, b in k["marks"].items())
    if more.get("codec", "hevc" if k["deep"] else "h264") == "h264":
        params = (more.get("params", "") + marks).strip(":")
        return ["-c:v", "libx264", "-preset", "medium", "-crf", str(crf), "-pix_fmt", "yuv420p", *more.get("args", []), *(["-x264-params", params] if params else [])]
    marks = marks.replace("range=tv", "range=limited").replace("range=pc", "range=full")
    if k["hdr"] == "pq":
        marks += ":hdr10=1" + (f":master-display={k['screen']}" if k["screen"] else "") + (f":max-cll={k['light']}" if k["light"] else "")
    params = "log-level=error:repeat-headers=1" + (":" + more["params"] if more.get("params") else "") + marks
    return ["-c:v", "libx265", "-preset", "medium", "-crf", str(crf), "-pix_fmt", "yuv420p10le" if k["deep"] else "yuv420p", *more.get("args", []), "-x265-params", params]
