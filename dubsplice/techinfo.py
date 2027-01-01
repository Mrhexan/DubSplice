"""Technische Daten zweier Quellen nebeneinander: was sie unterscheidet und was das für den Auftrag bedeutet."""
import json
import re
from fractions import Fraction

from . import ff, namesearch as N, translate as TR


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _rate(v):
    try:
        return float(Fraction(v)) or None
    except (TypeError, ValueError, ZeroDivisionError):
        return None


def _bps(s):
    t = {k.upper(): v for k, v in (s.get("tags") or {}).items()}
    return _num(s.get("bit_rate")) or _num(t.get("BPS")) or _num(t.get("BPS-ENG"))


LOSSLESS = {"flac", "alac", "truehd", "mlp", "pcm_s16le", "pcm_s24le", "pcm_s32le", "pcm_s16be", "pcm_s24be", "pcm_bluray", "pcm_dvd"}


def made_with(path):
    """Womit das Bild kodiert wurde und wie, zum Beispiel „x264, CRF 18“. x264 und x265 schreiben das selbst an den Anfang des Bildes. "" ohne Angabe"""
    try:
        with open(path, "rb") as f:
            b = f.read(8 << 20)
    except OSError:
        return ""
    m = re.search(rb"(x26[45]) (?:- core|\(build) ?\d+.{0,300}?options: ([ -~]{20,4000})", b, re.S)
    if m:
        o = dict(x.split("=", 1) for x in m[2].decode("ascii", "replace").split() if "=" in x)
        num = lambda k: de(float(o[k]), 1).replace(",0", "") if re.fullmatch(r"[\d.]+", o.get(k, "")) else ""
        how = o.get("rc", "")
        says = f"CRF {num('crf')}" if how == "crf" and num("crf") else f"feste Qualität {num('qp')}" if how == "cqp" and num("qp") else \
            f"{'zwei Durchgänge' if how == '2pass' or int(num('stats-read') or 0) else 'ein Durchgang'}, {num('bitrate')} kbit/s" if num("bitrate") else ""
        return m[1].decode() + (", " + says if says else "")
    for mark, name in ((rb"XviD\d{4}", "Xvid"), (rb"DivX\d{3,4}(?:b|Build)\d+", "DivX")):
        if re.search(mark, b):
            return name
    return ""


def read(path):
    """Technische Daten einer Datei. Was die Datei nicht verrät, ist None."""
    d = json.loads(ff.run([ff.FFPROBE, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", "-show_chapters", path]).stdout)
    f, streams = d.get("format", {}), d.get("streams", [])
    kind = lambda k: [s for s in streams if s.get("codec_type") == k and not (s.get("disposition") or {}).get("attached_pic")]
    dur = _num(f.get("duration"))
    names = N.parse_release(path.replace("\\", "/").rsplit("/", 1)[-1])
    out = dict(path=path, title=names["title"], year=names["year"], fonts=sum(s.get("codec_type") == "attachment" for s in streams),
               covers=sum(bool((s.get("disposition") or {}).get("attached_pic")) for s in streams), container=f.get("format_name", ""), size=int(_num(f.get("size")) or 0), duration=dur, chapters=len(d.get("chapters", [])),
               subs=[TR.lang_from_tag((s.get("tags") or {}).get("language", "und")) for s in kind("subtitle")], video=None, audio=[])
    for s in kind("audio"):
        t = s.get("tags") or {}
        out["audio"].append(dict(codec=s.get("codec_name", "?"), profile=s.get("profile") or "", channels=int(s.get("channels") or 0),
                                 sample_rate=int(s.get("sample_rate") or 0), bitrate=_bps(s), lang=TR.lang_from_tag(t.get("language", "und")),
                                 bits=int(s.get("bits_per_raw_sample") or 0) or {"s16": 16, "s16p": 16, "s32": 32, "s32p": 32}.get(s.get("sample_fmt"), 0) * (s.get("codec_name") in LOSSLESS),
                                 title=t.get("title", "")))
    v = next(iter(kind("video")), None)
    if v:
        fixed, avg = _rate(v.get("r_frame_rate")), _rate(v.get("avg_frame_rate"))
        w, h = int(v.get("width") or 0), int(v.get("height") or 0)
        sar = _rate((v.get("sample_aspect_ratio") or "1:1").replace(":", "/")) or 1.0
        rate, about = _bps(v), False
        if rate is None and out["size"] and dur:          # Rest der Dateigröße, wenn der Ton bekannt ist
            known = [a["bitrate"] for a in out["audio"]]
            if None not in known:
                rate, about = max(0.0, out["size"] * 8 / dur - sum(known)) or None, True
        out["video"] = dict(codec=v.get("codec_name", "?"), profile=v.get("profile") or "", width=w, height=h, dar=w * sar / h if h else None,
                            fps=avg or fixed, fps_varies=bool(fixed and avg and abs(fixed / avg - 1) > 0.005),
                            range={"tv": "eingeschränkt (TV)", "pc": "voll (PC)"}.get(v.get("color_range"), ""), space=v.get("color_space") or "", level=v.get("level") or 0,
                            interlaced=(v.get("field_order") or "progressive") not in ("progressive", "unknown"),
                            bits=10 if "10" in (v.get("pix_fmt") or "") else 12 if "12" in (v.get("pix_fmt") or "") else 8,
                            hdr=[t for t in N.video_tags_from_stream(v) if t in N.HDR_TAGS], bitrate=rate, bitrate_estimated=about, made=made_with(path))
    return out


def de(x, digits=2):
    return f"{x:.{digits}f}".rstrip("0").rstrip(".").replace(".", ",")


def _codec(s):
    return {"h264": "H.264", "hevc": "H.265", "mpeg2video": "MPEG-2", "mpeg4": "MPEG-4 (DivX/Xvid)", "av1": "AV1", "vc1": "VC-1", "ac3": "AC3",
            "eac3": "E-AC3", "truehd": "TrueHD", "aac": "AAC", "mp3": "MP3", "mp2": "MP2", "flac": "FLAC", "opus": "Opus",
            "dts": s.get("profile") or "DTS"}.get(s["codec"], s["codec"].upper())


def _kbit(b, about=False):
    if not b:
        return "unbekannt"
    return ("etwa " if about else "") + (f"{de(b / 1e6, 1)} Mbit/s" if b >= 1e6 else f"{b / 1000:.0f} kbit/s")


def _audio(a):
    ch = {1: "Mono", 2: "Stereo", 6: "5.1", 8: "7.1"}.get(a["channels"], f"{a['channels']} Kanäle")
    return f"{_codec(a)} {ch}, {de(a['sample_rate'] / 1000, 1)} kHz, " + (f"{a['bits']} Bit, " if a.get("bits") else "") + _kbit(a["bitrate"]) + (f", {TR.lang_name(a['lang'])}" if a["lang"] else "")


def compare(a, b, ta=0, tb=0):
    """rows: [dict(label, a, b, same)], notes: [Satz] – a ist die Referenz, b die anzupassende Fassung."""
    rows, notes = [], []

    def add(label, x, y):
        rows.append(dict(label=label, a=x, b=y, same=x == y))
    box = lambda i: {"matroska": "MKV", "mov": "MP4/MOV", "avi": "AVI", "mpegts": "MPEG-TS", "mpeg": "MPEG"}.get(i["container"].split(",")[0], i["container"].split(",")[0].upper())
    add("Dateiformat", box(a), box(b))
    gb = lambda n: f"{de(n / 1e9, 1)} GB" if n >= 1e9 else f"{n / 1e6:.0f} MB"
    add("Größe", gb(a["size"]), gb(b["size"]))
    add("Länge", ff.fmt_time(a["duration"], ms=False) if a["duration"] else "unbekannt", ff.fmt_time(b["duration"], ms=False) if b["duration"] else "unbekannt")
    va, vb = a["video"], b["video"]
    if va or vb:
        no = "kein Bild"
        row = lambda label, fn: add(label, fn(va) if va else no, fn(vb) if vb else no)
        row("Bildcodec", lambda v: _codec(v) + (f" {v['profile']}" if v["profile"] and v["codec"] in ("h264", "hevc", "av1") else "") + (f", {v['bits']} Bit" if v["bits"] > 8 else ""))
        row("Auflösung", lambda v: f"{v['width']} × {v['height']}" + (" (Halbbilder)" if v["interlaced"] else ""))
        row("Seitenverhältnis", lambda v: f"{de(v['dar'])}:1" if v["dar"] else "unbekannt")
        row("Bilder je Sekunde", lambda v: (("schwankend, im Mittel " if v["fps_varies"] else "") + de(v["fps"], 3)) if v["fps"] else "unbekannt")
        row("Farbumfang", lambda v: " und ".join({"HDR": "HDR10", "DV": "Dolby Vision"}.get(t, t) for t in v["hdr"]) or "SDR")
        row("Farbraum", lambda v: ", ".join(x for x in ({"bt709": "BT.709", "bt470bg": "BT.601 (PAL)", "smpte170m": "BT.601 (NTSC)", "bt2020nc": "BT.2020"}.get(v["space"], v["space"]), v["range"]) if x and x != "unknown") or "nicht angegeben")
        row("Bitrate des Bildes", lambda v: _kbit(v["bitrate"], v["bitrate_estimated"]))
        if any(v and v.get("made") for v in (va, vb)):
            row("Bild kodiert mit", lambda v: v.get("made") or "keine Angabe")
    xa, xb = (x["audio"][t] if t < len(x["audio"]) else None for x, t in ((a, ta), (b, tb)))
    if xa and xb:
        add("Verwendete Tonspur", _audio(xa), _audio(xb))
    count = lambda n, one, many: f"{n} {one if n == 1 else many}"
    add("Tonspuren", *(count(len(x["audio"]), "Spur", "Spuren") for x in (a, b)))
    subs = lambda x: ", ".join(TR.lang_name(c) if c else "unbekannt" for c in x["subs"]) or "keine"
    add("Untertitel", subs(a), subs(b))
    add("Kapitel", str(a["chapters"] or "keine"), str(b["chapters"] or "keine"))

    if a.get("fonts") or b.get("fonts"):
        add("Schriften und Anhänge", str(a["fonts"] or "keine"), str(b["fonts"] or "keine"))
    if a.get("year") and b.get("year") and abs(int(a["year"]) - int(b["year"])) > 1:
        notes.append(f"Laut Dateinamen sind es Filme aus {a['year']} und {b['year']}. Ist es wirklich derselbe?")
    if xa and xb and xa["sample_rate"] and xb["sample_rate"] and xa["sample_rate"] != xb["sample_rate"]:
        notes.append(f"Der Ton der anzupassenden Fassung hat {de(xb['sample_rate'] / 1000, 1)} kHz. Er wird beim Schreiben auf die nötige Abtastrate umgerechnet, das ist nicht zu hören.")
    if va and va["fps_varies"]:
        notes.append("Die Bildrate der Referenz schwankt. DubSplice rechnet nach Zeit, nicht nach Bildnummern, deshalb passt der Ton trotzdem.")
    if va and vb and va["range"] and vb["range"] and va["range"] != vb["range"]:
        notes.append("Die Fassungen haben einen verschiedenen Farbbereich, eine wirkt flauer. Das Bild kommt unverändert aus der Referenz.")
    if va and vb:
        if vb["width"] * vb["height"] > 1.4 * va["width"] * va["height"]:
            notes.append("Die anzupassende Fassung hat das deutlich schärfere Bild. Das Bild kommt aber aus der Referenz: Sind die Dateien vertauscht?")
        elif vb["hdr"] and not va["hdr"]:
            notes.append("Nur die anzupassende Fassung hat HDR. Das Bild kommt aus der Referenz und bleibt SDR.")
        if va["fps"] and vb["fps"]:
            q = vb["fps"] / va["fps"]
            ntsc = (24000 / 1001, 30000 / 1001)
            if any(abs(q / r - 1) < 0.002 for n in ntsc for r in (25 / n, n / 25)):
                fast = "anzupassende Fassung" if abs(vb["fps"] - 25) < 0.05 else "Referenz"
                if a["duration"] and b["duration"] and abs(a["duration"] / b["duration"] - 1) < 0.015:
                    notes.append("Die Bildraten sind verschieden, die Laufzeiten aber fast gleich. Das Tempo passt also vermutlich schon, DubSplice misst es nach.")
                else:
                    notes.append(f"Die {fast} läuft wegen der PAL-Bildrate vermutlich 4 % schneller. DubSplice misst das und gleicht es aus.")
        if va["dar"] and vb["dar"] and abs(va["dar"] / vb["dar"] - 1) > 0.08:        # 5:4 statt 4:3 ist meist nur eine fehlende Angabe
            notes.append("Das Seitenverhältnis ist verschieden, das Bild ist also anders beschnitten. Für den Bildvergleich ist das kein Problem.")
    if xb and xb["bitrate"] and xb["codec"] in ("mp3", "mp2", "ac3", "aac") and xb["bitrate"] / max(1, xb["channels"]) < 48000:
        notes.append("Der Ton der anzupassenden Fassung ist stark komprimiert. Mit FLAC als Zielformat kommt kein weiterer Verlust dazu.")
    if xa and xb and xb["channels"] < xa["channels"]:
        notes.append("Die neue Tonspur hat weniger Kanäle als der Originalton. Aus Stereo wird kein echter Raumklang.")
    return dict(rows=rows, notes=notes)


def lost_hdr(src, dst):
    """HDR-Angaben der Bildquelle, die in der fertigen Datei fehlen (beide aus read)."""
    v, w = src["video"], dst["video"]
    return [t for t in (v["hdr"] if v else ()) if not w or t not in w["hdr"]]


def lines(c, na, nb):
    """Vergleich als Text für Protokoll und Kommandozeile."""
    wide = max(len(r["a"]) for r in c["rows"] + [dict(a=na)])
    out = [f"  {'':22}{na:<{wide + 3}}{nb}"] + [f"{'  ' if r['same'] else '≠ '}{r['label']:22}{r['a']:<{wide + 3}}{r['b']}" for r in c["rows"]]
    return out + ["Hinweis: " + n for n in c["notes"]]


def roles(a, b, adj):
    """Zwei Dateien zugleich gewählt: Welche liefert das Bild? a, b: dict(langs, lines, tv), adj: gewünschte Sprache. -> (0 oder 1: Nummer der Referenz, Grund, sicher)"""
    xs = (a, b)
    has = [adj in x["langs"] for x in xs]
    if has[0] != has[1] and all(any(x["langs"]) for x in xs):
        return has.index(False), "Nur die andere Datei hat Ton in der gewünschten Sprache.", True
    see = [bool(x["lines"]) for x in xs]
    if see[0] != see[1]:
        return see.index(True), "Nur diese Datei hat ein Bild.", True
    known = [any(x["langs"]) for x in xs]
    if known[0] != known[1] and not any(has):
        return known.index(True), "Ihr Ton ist in einer anderen Sprache, der Ton der anderen Datei hat keine Angabe.", False
    if bool(a["tv"]) != bool(b["tv"]):
        return int(bool(a["tv"])), "Die andere Datei sieht nach einer Aufnahme vom Fernseher aus.", False
    if all(see) and max(a["lines"], b["lines"]) >= 1.15 * min(a["lines"], b["lines"]):
        return int(b["lines"] > a["lines"]), "Sie hat die höhere Auflösung.", False
    return 0, "", False
