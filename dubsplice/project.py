"""Gespeicherte Analysen (.dubsplice.json), von Hand geänderte Schnittlisten, übertragene Untertitel."""
import json
import os
import time
from dataclasses import asdict
from fractions import Fraction

from . import checks as CK, cutout as CO, dynamics as DY, ff, ownclips as OC, ownsubs as OSU
from .cutlist import _loud_diffs, seg_gain
from .edits import tidy


PROJECT_VERSION = 1
SEG_KEYS = ("src", "a", "b", "d", "key", "gain", "xf", "glitch", "bridge", "reorder", "keep_short", "err", "soft_in",
            "run", "pid", "bid", "moved_in", "moved_out", "vmatch", "video_bad", "check", "level_jump", "manual", "edited_src", "anchor", "room", "calm", "norepeat")


def _fileinfo(path):
    try:
        st = os.stat(path)
        return dict(path=path, size=st.st_size, mtime=int(st.st_mtime))
    except OSError:
        return dict(path=path)


def save_project(path, job, res, segs, warns):
    import json
    jd = asdict(job)
    jd["deepl_key"] = ""
    jd["project_file"] = ""
    jd["cut_out"] = ()                          # steht in own_gone, dort lässt es sich im Editor zurückholen
    plan = [{k: p.get(k) for k in ("start", "end", "d", "d_fine", "ncc", "n_anchor", "by_picture", "by_sound", "d_spread_ms", "cut_in",
                                    "cut_out", "reorder", "kind_in", "pid", "extra", "cut_video_ms")}
            for p in res["plan"]]
    data = dict(version=PROJECT_VERSION, program="DubSplice", created=time.strftime("%Y-%m-%d %H:%M:%S"),
                job=jd, sources=dict(en=_fileinfo(job.en_path), de=_fileinfo(job.de_path)),
                ratio=[res["ratio"].numerator, res["ratio"].denominator], tempo_name=res.get("tempo_name"),
                E_dur=res["E_dur"], G_dur=res["G_dur"], match_frac=res.get("match_frac"),
                plan=plan, errors=res.get("errors", []), transitions=res.get("transitions", []),
                segs=[{k: s_[k] for k in SEG_KEYS if k in s_} for s_ in segs], warns=warns,
                filled=[[n, r, ff.GAPS[ff._cache_key(p, r)]] for n, p in (("en", job.en_path), ("de", job.de_path)) for r in range(32)
                        if ff._cache_key(p, r) in ff.GAPS],
                base=[{k: s_[k] for k in SEG_KEYS if k in s_} for s_ in (res.get("base") or [])] or None,
                checks=res.get("checks", []), answers=res.get("answers") or [], notes=res.get("notes") or [], own_curve=res.get("own_curve") or [], own_fades=res.get("own_fades") or [], own_clips=OC.clean(res.get("own_clips"), res["E_dur"]), own_gone=CO.clean(res.get("own_gone"), res["E_dur"]), own_subs=OSU.clean(res.get("own_subs"), res["E_dur"]), songs=res.get("songs") or [], proof=res.get("proof"), apart=res.get("apart") or [], absent=res.get("absent") or [], edit_mode=bool(res.get("edit_mode")),
                ampel=res.get("ampel"), turned=res.get("turned") or [], different=res.get("different") or [], alien=res.get("alien"), steady=res.get("steady"), pace=res.get("pace"), avsync=res.get("avsync"), patched=bool((res.get("lost") or {}).get("spans")),
                lost={k: res["lost"][k] for k in ("steps", "total")} if res.get("lost") else None)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1, default=float)


def load_project(path, job, log, warns):
    import json
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if data.get("version") != PROJECT_VERSION:
        raise RuntimeError("Projektdatei stammt aus einer anderen Programmversion.")
    for k, cur in (("en", job.en_path), ("de", job.de_path)):
        old = data["sources"].get(k, {})
        now = _fileinfo(cur)
        if old.get("size") and now.get("size") and old["size"] != now["size"]:
            raise RuntimeError(f"Die Datei {os.path.basename(cur)} hat sich seit der Analyse geändert – "
                               "bitte neu analysieren.")
    res = dict(plan=data["plan"], ratio=Fraction(*data["ratio"]), tempo_name=data.get("tempo_name", ""),
               E_dur=data["E_dur"], G_dur=data["G_dur"], match_frac=data.get("match_frac", 1.0),
               errors=data.get("errors", []), transitions=data.get("transitions", []), speech_win={}, chunks=[],
               base=data.get("base"), checks=data.get("checks") or [], answers=data.get("answers") or [], notes=data.get("notes") or [], own_curve=data.get("own_curve") or [], own_fades=_fades(data.get("own_fades")), own_clips=OC.clean(data.get("own_clips"), data["E_dur"]), own_gone=CO.clean(data.get("own_gone"), data["E_dur"]), own_subs=OSU.clean(data.get("own_subs"), data["E_dur"]), proof=data.get("proof"), apart=data.get("apart") or [], absent=data.get("absent") or [], edit_mode=data.get("edit_mode", False),
               different=data.get("different") or [], turned=data.get("turned") or [], alien=data.get("alien"), steady=data.get("steady"), pace=data.get("pace"), avsync=data.get("avsync"))
    for n, r, secs in data.get("filled") or []:                 # die Zeiten dieser Analyse gelten für den gefüllten Ton
        ff.GAPS[ff._cache_key(job.en_path if n == "en" else job.de_path, r)] = secs
    if data.get("lost"):
        res["lost"] = dict(data["lost"], spans=data.get("patched"))
    for L_, R_ in zip(data["segs"], data["segs"][1:]):          # Meldungen älterer Versionen, die keine sind
        if CK.goes_on(L_, R_):
            R_.pop("level_jump", None)
    warns += [w for w in data.get("warns", []) if w not in warns]
    log(f"Projekt geladen ({data.get('created', '?')}): Analyse wird übernommen.")
    return res, data["segs"]


def _fades(xs):
    """Fades aus einer Projektdatei, nur was die richtige Form hat"""
    return [[float(t), side, float(n), *([list(b)] if (b := DY.bend(x[3] if len(x) == 4 else None)) else [])] for x in xs if isinstance(xs, list) and isinstance(x, (list, tuple)) and len(x) in (3, 4) for t, side, n in [x[:3]]
            if side in ("in", "out") and all(isinstance(v, (int, float)) and 0 <= v < 1e6 for v in (t, n))] if isinstance(xs, list) else []


def fix_edited(segs, res, job):
    """Nach Handänderungen: Lücken/Überlappungen schließen, fehlende Pegel und Überblendungen ergänzen."""
    diffs, glob = _loud_diffs(res)
    out = []
    for s_ in sorted((dict(x) for x in segs if x["b"] - x["a"] > 1e-4), key=lambda x: x["a"]):
        if out:
            s_["a"] = out[-1]["b"]
            if s_["b"] <= s_["a"] + 1e-4:
                continue
        out.append(s_)
    if out:
        out[0]["a"] = 0.0
        out[-1]["b"] = max(out[-1]["b"], res["E_dur"])
    for i, s_ in enumerate(out):
        s_.setdefault("xf", job.xfade_ms / 1000)
        if i == 0:
            s_["xf"] = 0.0
        if "gain" not in s_ or (s_.get("edited_src") and not s_.get("gain_manual")):
            if s_["src"] == "en":          # wie _finalize: Pegelausgleich der Referenz an diese Fassung
                g = seg_gain(res, out, i) if job.loudness else 0.0
                s_["gain"] = g + job.extra_gain_db
            else:
                s_["gain"] = 0.0
        if s_["src"] == "de" and "d" not in s_:
            raise ValueError("deutsches Stück ohne Versatz")
    out = tidy(out)
    for i in range(1, len(out)):              # Überblendung höchstens 90 % des kürzeren Nachbarn
        lim = min(out[i - 1]["b"] - out[i - 1]["a"], out[i]["b"] - out[i]["a"])
        out[i]["xf"] = max(0.0, min(out[i]["xf"], lim * 0.9))
    return out


def _to_samples(segs, SR):
    for s_ in segs:
        s_["n0"] = int(round(s_["a"] * SR))
        s_["n1"] = int(round(s_["b"] * SR))
        if s_["src"] == "de":
            s_["src0"] = int(round((s_["a"] + s_["d"]) * SR))
        else:
            s_["src0"] = s_["n0"]
    return segs


def map_adj_cues(cues, segs, ratio, de_off):
    """cues in Zeit der anzupassenden DATEI -> Zeit der Referenz-Spur (nur deutsche Stücke)."""
    r = float(ratio)
    out = []
    for a, b, txt in cues:
        ga, gb = (a - de_off) * r, (b - de_off) * r
        pieces = []
        for s_ in segs:
            if s_["src"] != "de":
                continue
            lo, hi = s_["a"] + s_["d"], s_["b"] + s_["d"]
            x0, x1 = max(ga, lo), min(gb, hi)
            if x1 - x0 > 0.05:
                pieces.append((x0 - s_["d"], x1 - s_["d"]))
        if not pieces:
            continue
        pieces.sort()
        merged = [list(pieces[0])]
        for p0, p1 in pieces[1:]:
            if p0 - merged[-1][1] < 0.3:
                merged[-1][1] = max(merged[-1][1], p1)
            else:
                merged.append([p0, p1])
        for p0, p1 in merged:
            if p1 - p0 >= 0.3:
                out.append((p0, p1, txt))
    out.sort()
    return out
