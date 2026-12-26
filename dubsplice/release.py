"""Dateiname, NFO und Spurdaten nach den „DL / Multi Audio Release Rules“ 1.0.

Grundsatz des Regelwerks: Nichts wird erfunden. Was weder im Dateinamen steht noch angegeben wurde, fehlt im Namen und heißt
in NFO und JSON „unknown“ bzw. null. Bild- und Tonquelle sind getrennt; ein angepasster Ton behält seine Herkunft."""
import json
import os
import re

from . import namesearch as N, output as O, translate as TR
from .version import VERSION

RULES = "DL / Multi Audio Release Rules 1.0"
VIDEO_SOURCES = ("VHS", "LD", "TV", "HDTV", "HDTVRip", "WEB", "WEB-DL", "DVD", "DVDRip", "BluRay", "BDRip", "BluRay.REMUX", "REMUX")
AUDIO_SOURCES = ("VHS", "LD", "TV", "DVD", "WEB", "BluRay", "HDTV")
DUB_TYPES = ("THEATRICAL", "TV", "VHS", "DVD", "LD", "STREAMING", "DIRECTOR", "ALTERNATE")
LANG = {"de": "GERMAN", "en": "ENGLISH", "fr": "FRENCH", "es": "SPANISH", "it": "ITALIAN", "nl": "DUTCH", "pl": "POLISH",
        "pt": "PORTUGUESE", "tr": "TURKISH", "ru": "RUSSIAN", "uk": "UKRAINIAN", "cs": "CZECH", "sk": "SLOVAK", "hu": "HUNGARIAN",
        "ro": "ROMANIAN", "bg": "BULGARIAN", "el": "GREEK", "sv": "SWEDISH", "da": "DANISH", "nb": "NORWEGIAN", "fi": "FINNISH",
        "ar": "ARABIC", "ja": "JAPANESE", "ko": "KOREAN", "zh": "CHINESE"}
# Die Beispiele des Regelwerks setzen Auflösung vor Quelle und MULTi davor – so ist es auch allgemein üblich
TEMPLATE = "{title}.{year}.{episode}.{edition}.{multi}.{resolution}.{source}.{codec}.{dl}.{language}.{processing}-{group}"
FIELDS = tuple(re.findall(r"{(\w+)}", TEMPLATE))
_VIDEO = {"VHSRip": "VHS", "LDRip": "LD", "DVD5": "DVD", "DVD9": "DVD", "DVDRip": "DVDRip", "DVD": "DVD", "DVB": "TV", "DVBRip": "TV",
          "SATRip": "TV", "TVRip": "TV", "SDTV": "TV", "PDTV": "TV", "HDTV": "HDTV", "HDTVRip": "HDTVRip", "WEBRip": "WEB", "WEB": "WEB",
          "WEB-DL": "WEB-DL", "BDRip": "BDRip", "BluRay": "BluRay", "UHD.BluRay": "BluRay"}
_AUDIO = {"DVDRip": "DVD", "HDTVRip": "HDTV", "WEB-DL": "WEB", "BDRip": "BluRay"}
_NO_EDITION = {"REPACK", "PROPER", "iNTERNAL", "READNFO", "FS", "WS", "COMPLETE"}


def _tags(path):
    return [t for _, _, t in N.find_tags(os.path.splitext(os.path.basename(path or ""))[0])]


def video_source(path, info=None):
    """Bildquelle aus dem Dateinamen (oder dem Vermerk einer von DubSplice ausgelesenen DVD), sonst ""."""
    t = _tags(path)
    src = next((_VIDEO[x] for x in t if x in _VIDEO), "") or ((info or {}).get("tags", {}).get("SOURCE_MEDIUM") or "")
    if src and src not in VIDEO_SOURCES:
        src = ""
    if "REMUX" in t:
        return "BluRay.REMUX" if src == "BluRay" else "REMUX"
    return src


def audio_source(path, info=None):
    s = video_source(path, info)
    s = _AUDIO.get(s, s)
    return s if s in AUDIO_SOURCES else ""


def process_tag(match, sync, edit, voice=False):
    """Kennzeichnung der Bearbeitung nach Abschnitt 3.6; AI-VOICE nur bei erzeugten Stimmen (kann DubSplice nicht)."""
    if voice:
        return "AI-VOICE"
    if match and (sync or edit) or (sync and edit):
        return "AI-ADAPT"
    return "AI-EDIT" if edit else "AI-SYNC" if sync else "AI-MATCH" if match else ""


def check(opt):
    """Angaben prüfen: dict(group, video_source, audio_source, audio_source2, dub_type, dub_type2, edition, template). ValueError."""
    out = {}
    for k, allowed in (("video_source", VIDEO_SOURCES), ("audio_source", AUDIO_SOURCES), ("audio_source2", AUDIO_SOURCES),
                       ("dub_type", DUB_TYPES), ("dub_type2", DUB_TYPES)):
        v = str(opt.get(k) or "")
        if v and v not in allowed:
            raise ValueError(f"Unbekannte Angabe „{v}“ (möglich: {', '.join(allowed)}).")
        out[k] = v
    out["group"] = re.sub(r"[^A-Za-z0-9_]", "", str(opt.get("group") or ""))[:30]
    out["title"] = " ".join(str(opt.get("title") or "").split())[:150]
    y = str(opt.get("year") or "").strip()
    if y and not re.fullmatch(r"(18|19|20)\d\d", y):
        raise ValueError("Das Jahr braucht vier Ziffern.")
    out["year"] = y
    out["edition"] = N.clean_part(str(opt.get("edition") or ""))[:60]
    t = str(opt.get("template") or "").strip() or TEMPLATE
    wrong = [x for x in re.findall(r"{(.*?)}", t) if x not in FIELDS]
    if wrong or "{title}" not in t or re.search(r'[<>:"/\\|?*]', t) or re.sub(r"{\w+}", "", t).count("{"):
        raise ValueError("Die Vorlage braucht {title} und darf sonst nur diese Felder enthalten: " + ", ".join("{%s}" % f for f in FIELDS))
    out["template"] = t
    return out


def languages(tracks):
    """Aus [(Sprachcode, angepasst?)] die Bestandteile dl, multi und language."""
    ls = [c for c, _ in tracks if c in LANG]
    kinds = list(dict.fromkeys(ls))
    multi = len(ls) >= 3
    adapted = list(dict.fromkeys(c for c, a in tracks if a and c in LANG))
    named = [] if multi else adapted or (kinds if len(kinds) == 1 else [])
    return dict(dl="DL" if len(kinds) >= 2 else "", multi="MULTi" if multi else "", language=".".join(LANG[c] for c in named))


def render(template, parts):
    s = re.sub(r"{(\w+)}", lambda m: str(parts.get(m[1]) or ""), template)
    s = re.sub(r"\s+", ".", s)
    s = re.sub(r"\.{2,}", ".", s)
    return re.sub(r"\.-", "-", s).strip(".-_ ")


def _content(info, plan, ref_track, ref_lang, adj_lang):
    """Sprachen der Tonspuren mit Filmton (ohne Kommentar und Audiodeskription)."""
    out = []
    for x in plan[0]:
        if {"comment", "visual_impaired"} & set(x["flags"]):
            continue
        if x["new"] is not None:
            out.append((adj_lang, True))
        else:
            tag = x["lang"] or info["audio"][x["rel"]]["lang"]
            out.append((TR.lang_from_tag(tag) or (ref_lang if x["rel"] == ref_track else ""), False))
    return out


def suggest(en_path, de_path, info, opt, *, ref_track=0, ref_lang="en", adj_lang="de", keep_orig=True, tracks=(), mux=True, stream=None):
    """Name nach den Regeln. info: ff.probe der Bildquelle. Rückgabe: dict(name, parts, missing=[fehlende Angaben], video_source)."""
    opt = check(opt)
    m, ref, _ = N.merge_parsed(en_path, de_path)
    if re.fullmatch(r"(?=\D*\d)(?=.*[A-Za-z])\w+", m["title"]) and ref["title"]:       # „Sta94Vo“ ist ein Kürzel, kein Titel
        m["title"] = ref["title"]
    names = _tags(en_path)
    from . import ff
    vt = N.video_tags_from_stream(stream) if stream else N.probe_video_tags(info["path"], ff.FFPROBE) if info["path"] else []
    src = opt["video_source"] or video_source(en_path, info)
    codec = next((t for t in names if t in ("x264", "x265", "H.264", "H.265", "AVC", "HEVC", "XviD", "DivX", "AV1", "VC-1", "MPEG-2")), "") \
        or (vt[-1] if vt and vt[-1] not in N.RES_TAGS | N.HDR_TAGS else "")
    plan = O.plan_tracks(info, [("", "", "")], (), keep_orig, 0, None, tracks) if mux else ([dict(new=0, rel=None, lang="", flags=[])], [])
    code = (m["code"] or "").upper()
    p = dict(title=N.clean_part(opt["title"] or m["title"]), year=opt["year"] or ("" if code else m["year"] or ""), episode=code,
             edition=opt["edition"] or ".".join(t for t in names if t in N.TAG_GROUPS["Edition"] and t not in _NO_EDITION),
             resolution=next((t for t in vt if t in N.RES_TAGS), ""), source=src, codec=codec, processing="AI-ADAPT", group=opt["group"],
             **languages(_content(info, plan, ref_track, ref_lang, adj_lang)))
    miss = [t for k, t in (("source", "Videoquelle"), ("group", "Gruppe")) if not p[k] and "{%s}" % k in opt["template"]]
    if not code and not p["year"] and "{year}" in opt["template"]:
        miss.append("Jahr")
    return dict(name=render(opt["template"], p), parts=p, missing=miss, video_source=src)


# ---------------------------------------------------------------------------- Dokumentation
def record(job, res, segs, plan, out_info, video_info, de_info, name, spoken=True):
    """Alles, was über diese Datei belegt ist (Grundlage für NFO und JSON)."""
    o = check(job.release or {})
    src = o["video_source"] or video_source(video_info["path"], video_info)
    ref = [s for s in segs if s["src"] == "en" and not s.get("alt") and not s.get("glitch")]
    alt = [s for s in segs if s.get("alt")]
    de = [s for s in segs if s["src"] == "de"]
    ratio = float(res["ratio"])
    manual = sum(1 for s in segs if s.get("manual") or s.get("edited_src"))
    sync = abs(ratio - 1) > 1e-9 or any(abs(s["d"]) > 0.001 for s in de) or bool(job.shift_ms)
    edit = len(segs) > 1
    fc = res.get("final_check") or {}
    flagged = len(res.get("dialog") or []) + len(res.get("silent") or [])
    status = "failed" if not fc.get("ok") else "needs_review" if flagged else "verified" if "dialog" in res and spoken else "not_fully_checked"
    a1 = o["audio_source"] or audio_source(job.de_path, de_info)
    ch = lambda c: {1: "1.0", 2: "2.0", 6: "5.1", 8: "7.1"}.get(c, str(c))
    codec = lambda a: {"ac3": "AC3", "eac3": "E-AC3", "dts": "DTS-HD MA" if "MA" in a.get("profile", "") else "DTS", "truehd": "TrueHD",
                       "aac": "AAC", "flac": "FLAC", "opus": "Opus", "mp3": "MP3", "mp2": "MP2"}.get(a["codec"], a["codec"].upper())
    tracks = []
    for x, a in zip(plan[0], out_info["audio"]):
        new, lang = x["new"], TR.lang_from_tag(a["lang"])
        t = dict(language=LANG.get(lang, "").capitalize() or "unknown", dub_type="UNKNOWN", original_source="unknown", audio_codec=codec(a),
                 channels=ch(a["channels"]), sample_rate=a["sample_rate"], bitrate=a.get("bit_rate"), title=a["title"] or None,
                 flags=[f for f in a["flags"] if f != "default"], adapted=new is not None)
        if new is not None:
            steps = dict(ai_match=True, ai_sync=sync, ai_edit=edit, ai_voice=False, manual_corrections=manual > 0)
            t.update(dub_type=o["dub_type"] or "UNKNOWN", original_source=a1 or "unknown", processing=steps,
                     processing_tag=process_tag(True, sync, edit), synchronization_status=status if new == 0 else "not_fully_checked",
                     original_codec=codec(de_info["audio"][job.de_track]) if new == 0 else None)
            if alt and new == 0:
                t["second_source"] = dict(original_source=o["audio_source2"] or audio_source(job.de2_path) or "unknown",
                                          dub_type=o["dub_type2"] or "UNKNOWN", seconds=round(sum(s["b"] - s["a"] for s in alt), 1))
        else:
            t.update(original_source=src or "unknown", processing=None, processing_tag="Original", synchronization_status="original")
            if lang == job.ref_lang or x["rel"] == job.en_track and not job.video_path:
                t["dub_type"] = "Original"
        tracks.append(t)
    lines = " ".join(fc.get("problems") or [])
    ok = lambda good, known=True: ("passed" if good else "needs review") if known else "not checked"
    kinds = {c["kind"] for c in res.get("checks") or []}
    talked = bool(res.get("transitions"))
    qc = [("Dialogue in sync with picture", ok(not flagged, "dialog" in res and spoken)),
          ("No unintended dropouts", ok("Stumm" not in lines and not res.get("silent"), bool(fc))),
          ("No duplicated dialogue", ok("dup" not in kinds)),
          ("Clean transitions", ok(not any(s.get("level_jump") is not None or s.get("video_bad") for s in segs))),
          ("No words cut off", ok(not res.get("chopped") and not any(x.get("de_speech") for x in res.get("transitions") or []), talked or "chopped" in res or not edit)),
          ("Track assignment correct", ok(not re.search(r"spur\(en\)|Kennzeichen|Inhalt", lines), bool(fc))),
          ("Audio duration correct", ok("lang, der Film" not in lines, bool(fc))),
          ("Language tags correct", ok("Sprache" not in lines, bool(fc)))]
    v = video_info["video"][0]
    return dict(rules=RULES, tool=f"DubSplice {VERSION}", release_name=name, group=o["group"] or None,
                video=dict(source=src or "unknown", codec=v["codec"], width=v["width"], height=v["height"], processing="Original"),
                audio=tracks,
                timing=dict(original_audio_duration=round(res["G_dur"] / ratio, 3), target_video_duration=round(res["E_dur"], 3),
                            speed_factor=round(ratio, 7), initial_offset=round(de[0]["d"], 3) if de else None,
                            final_offset=round(de[-1]["d"], 3) if de else None, adjusted_segments=len(de),
                            removed_segments=len(res.get("unused_de") or []), inserted_segments=len(ref) + len(alt),
                            inserted_original_language_seconds=round(sum(s["b"] - s["a"] for s in ref), 1),
                            manually_corrected_segments=manual),
                loudness_lufs=dict(adapted=(res.get("loud") or {}).get("new"), reference=(res.get("loud") or {}).get("ref")),
                quality_control=[dict(check=k, result=r) for k, r in qc],
                extra=[t for t in ("Noise, hum and click reduction" if job.restore else "",
                                   "Volume of the adapted track changed" if job.boost else "",
                                   "Audio stream copied without re-encoding" if res.get("copied") else "",
                                   f"Whole track shifted by {job.shift_ms:+.0f} ms" if job.shift_ms else "") if t])


def nfo(r):
    """Lesbare Fassung von record()."""
    L, bar = [], "=" * 72
    add = lambda k, v: L.append(f"  {k + ':':<32}{'unknown' if v in (None, '') else v}")
    head = lambda t: L.extend(["", bar, "  " + t, bar, ""])
    clock = lambda s: f"{int(s // 3600)}:{int(s // 60) % 60:02d}:{s % 60:06.3f}"
    L += [bar, "  " + r["release_name"], bar, ""]
    if r["group"]:
        add("Group", r["group"])
    add("Video Source", r["video"]["source"])
    add("Video", f"{r['video']['codec'].upper()}, {r['video']['width']}x{r['video']['height']}, not re-encoded")
    head("AUDIO TRACKS")
    for n, t in enumerate(r["audio"], 1):
        L.append(f"  Audio Track {n}" + (f" ({', '.join(t['flags'])})" if t["flags"] else ""))
        for k, v in (("Language", t["language"]), ("Dub Type", t["dub_type"]), ("Original Source", t["original_source"]),
                     ("Codec", t["audio_codec"]), ("Channels", t["channels"]), ("Sample Rate", f"{t['sample_rate']} Hz"),
                     ("Bitrate", f"{t['bitrate'] // 1000} kb/s" if t["bitrate"] else None), ("Processing", t["processing_tag"]),
                     ("Synchronization", t["synchronization_status"].replace("_", " ").capitalize())):
            add("  " + k, v)
        L.append("")
    tm = r["timing"]
    for t in r["audio"]:
        if not t["adapted"]:
            continue
        head("AUDIO PROCESSING INFORMATION")
        s = t["processing"]
        for k, v in (("Video Source", r["video"]["source"]), ("Audio Track", t["language"]), ("Original Audio Source", t["original_source"]),
                     ("Dub Type", t["dub_type"]), ("Processing", t["processing_tag"])):
            add(k, v)
        if t.get("second_source"):
            x = t["second_source"]
            add("Second Audio Source", f"{x['original_source']}, dub type {x['dub_type']}, {x['seconds']} s")
        L += ["", "  AI Processing:"] + [f"    - {k}" for k, on in (
            ("Audio Matching", s["ai_match"]), ("Scene Detection", s["ai_edit"]), ("Segment Alignment", s["ai_sync"]),
            ("Audio Cutting", s["ai_edit"]), ("Timing Adjustment", s["ai_sync"])) if on] + [f"    - {x}" for x in r["extra"]]
        L += ["", "  No synthetic voices (no AI-VOICE).", ""]
        add("Manual Corrections", "Yes" if s["manual_corrections"] else "No")
        add("Synchronization", t["synchronization_status"].replace("_", " ").capitalize())
        add("Audio Codec", t["audio_codec"])
        add("Channels", t["channels"])
    head("TIMING")
    for k, v in (("Original Audio Duration", clock(tm["original_audio_duration"])), ("Target Video Duration", clock(tm["target_video_duration"])),
                 ("Speed Factor", tm["speed_factor"]), ("Initial Offset", None if tm["initial_offset"] is None else f"{tm['initial_offset']:+.3f} s"),
                 ("Final Offset", None if tm["final_offset"] is None else f"{tm['final_offset']:+.3f} s"),
                 ("Adjusted Segments", tm["adjusted_segments"]), ("Removed Segments", tm["removed_segments"]),
                 ("Inserted Segments", tm["inserted_segments"]),
                 ("Original language inserted", f"{tm['inserted_original_language_seconds']} s"),
                 ("Manually Corrected Segments", tm["manually_corrected_segments"])):
        add(k, v)
    if (r.get("loudness_lufs") or {}).get("adapted") is not None:
        add("Loudness (EBU R128)", f"{r['loudness_lufs']['adapted']:.1f} LUFS")
    head("QUALITY CONTROL")
    L += ["  Automatic checks by DubSplice, not a complete viewing.", ""]
    for q in r["quality_control"]:
        add(q["check"], q["result"])
    L += ["", f"  {r['tool']}, documented according to {r['rules']}", ""]
    return "\n".join(L)


def write(final, r):
    """NFO und JSON neben die fertige Datei schreiben. Rückgabe: die beiden Pfade."""
    base = os.path.splitext(final)[0]
    with open(base + ".nfo", "w", encoding="utf-8") as f:
        f.write(nfo(r))
    with open(base + ".release.json", "w", encoding="utf-8") as f:
        json.dump(r, f, ensure_ascii=False, indent=2)
    return base + ".nfo", base + ".release.json"
