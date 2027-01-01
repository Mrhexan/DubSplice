"""Herkunft und Änderungen einer fertigen Datei, für Menschen lesbar und für Programme auswertbar (JSON): Quellen, Einstellungen, Werkzeuge,
jedes Stück der neuen Spur mit Begründung, was sich an Spuren und Angaben geändert hat, Befunde und Prüfsumme. Keine Pfade, keine Schlüssel."""
import json
import os
import platform
import re
import subprocess
import time
from dataclasses import asdict

from . import ff, projectfile as PF, translate as TR
from .version import VERSION

SKIP = ("deepl_key", "out_dir", "project_file", "en_path", "de_path", "de2_path", "video_path", "subs_file", "adj_subs_file", "adj_subs_more", "de_more")


def tools():
    try:
        v = subprocess.run([ff.FFMPEG, "-version"], capture_output=True, text=True, check=False, timeout=20, **ff._POPEN_KW).stdout.split("\n")[0]
    except (OSError, subprocess.SubprocessError):
        v = ""
    m = re.search(r"version (\S+)", v)
    out = dict(DubSplice=VERSION, ffmpeg=m[1] if m else "", Python=platform.python_version(), System=platform.system())
    try:
        import faster_whisper
        out["faster-whisper"] = getattr(faster_whisper, "__version__", "")
    except ImportError:
        pass
    return out


def source(path):
    try:
        st = os.stat(path)
        return dict(name=os.path.basename(path), size=st.st_size, changed=time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(st.st_mtime)))
    except OSError:
        return dict(name=os.path.basename(path))


def why(s, res):
    """Warum liegt hier dieser Ton? Ein Satz."""
    c = next((c for c in res.get("checks") or [] if c["id"] == s.get("check")), None)
    if s.get("anchor"):
        return "von Hand festgelegt"
    if c:
        o = next((o["label"] for o in c["opts"] if o["key"] == c["choice"]), "")
        return f"{c['title']}: {o}" + ("" if c["choice"] == c["default"] else " (von Hand gewählt)")
    if s.get("manual"):
        return "von Hand geändert"
    if s.get("better"):
        return "klingt in der weiteren Fassung deutlich besser"
    if s.get("alt"):
        return "fehlt in der ersten Fassung, aus der weiteren Fassung genommen"
    if s["src"] == "sil":
        return "Stille"
    if s["src"] == "en":
        w = next((w["why"] for w in res.get("why") or [] if abs(w["a"] - s["a"]) < 0.05), "")
        return w or ("Empfangsfehler überbrückt" if s.get("glitch") else "fehlt in der anzupassenden Fassung")
    r = s.get("run")
    p = res["plan"][r] if isinstance(r, int) and 0 <= r < len(res.get("plan") or []) else {}
    how = [x for x in (f"{p['n_anchor']} Messpunkte am Ton" if p.get("n_anchor") else "", "am Bild" if p.get("by_picture") else "") if x]
    return "wiedererkannt" + (f" ({', '.join(how)})" if how else "") + (", umgestellt" if s.get("reorder") else "")


def _tracks(info):
    k = lambda x: dict(codec=x["codec"], language=x["lang"], title=x["title"], default=x["default"], flags=[f for f in x["flags"] if f != "default"])
    return dict(video=[dict(codec=v["codec"], size=f"{v.get('width')}x{v.get('height')}", fps=v.get("fps")) for v in info["video"]],
                audio=[dict(k(a), channels=a["channels"], rate=a["sample_rate"]) for a in info["audio"]], subs=[k(s) for s in info["subs"]],
                chapters=len(info["chapters"]), tags=info["tags"])


def diff(a, b):
    """Was ist an b anders als an a? Zeilen in Worten (Spuren, Kapitel, Angaben der Datei)."""
    out = []
    lang = lambda x: TR.lang_name(TR.lang_from_tag(x["lang"])) if TR.lang_from_tag(x["lang"]) else "Sprache unbekannt"
    for name, k in (("Tonspur", "audio"), ("Untertitel", "subs"), ("Bild", "video")):
        X, used = list(a[k]), set()
        for n, y in enumerate(b[k], 1):
            same = lambda x: x["codec"] == y["codec"] and x["lang"] == y["lang"] and x.get("channels") == y.get("channels") and x.get("sample_rate") == y.get("sample_rate")
            i = next((i for i, x in enumerate(X) if i not in used and same(x) and x["title"] == y["title"]), None)
            i = next((i for i, x in enumerate(X) if i not in used and same(x)), None) if i is None else i
            if i is None:
                out.append(f"{name} {n} ist neu: {y['codec'].upper()}" + ("" if k == "video" else f", {lang(y)}" + (f", „{y['title']}“" if y["title"] else "")))
                continue
            used.add(i)
            x = X[i]
            if i + 1 != n:
                out.append(f"{name} {n} war vorher {name} {i + 1}")
            if x["title"] != y["title"]:
                out.append(f"{name} {n} heißt jetzt „{y['title']}“ statt „{x['title']}“")
            if x["default"] != y["default"] and k != "video":
                out.append(f"{name} {n} ist {'jetzt' if y['default'] else 'nicht mehr'} Standard")
            fx, fy = ({f for f in z["flags"] if f != "default"} for z in (x, y))
            if fx != fy:
                out.append(f"{name} {n}: Kennzeichen " + ", ".join([f"+{f}" for f in sorted(fy - fx)] + [f"−{f}" for f in sorted(fx - fy)]))
        out += [f"{name} {i + 1} fehlt: {x['codec'].upper()}, {lang(x) if k != 'video' else ''}".rstrip(", ") for i, x in enumerate(X) if i not in used]
    if len(a["chapters"]) != len(b["chapters"]):
        out.append(f"Kapitel: {len(b['chapters'])} statt {len(a['chapters'])}")
    skip = ("ENCODER", "CREATION_TIME", "MAJOR_BRAND", "MINOR_VERSION", "COMPATIBLE_BRANDS")
    for k in sorted(set(a["tags"]) | set(b["tags"])):
        x, y = a["tags"].get(k), b["tags"].get(k)
        if k not in skip and x != y:
            out.append(f"Angabe {k}: " + (f"„{y}“ neu" if x is None else f"„{x}“ entfernt" if y is None else f"„{y}“ statt „{x}“"))
    return out


def build(job, final, res, segs, warns, video_info=None, checksum=""):
    info = ff.probe(final)
    extra = [p for p, _ in job.de_more] if job.de_more else []
    return dict(
        program="DubSplice", kind="manifest", version=1, created=time.strftime("%Y-%m-%d %H:%M:%S"), tools=tools(),
        sources=dict(reference=source(job.en_path), adjusted=source(job.de_path), more=[source(p) for p in ([job.de2_path] if job.de2_path else []) + extra]),
        settings={k: v for k, v in asdict(job).items() if k not in SKIP}, tempo=str(res["ratio"]),
        output=dict(source(final), sha256=checksum or None, duration=round(info["duration"], 3), tracks=_tracks(info)),
        changes=diff(video_info, info) if video_info else [],
        pieces=[dict(start=round(s["a"], 3), end=round(s["b"], 3), source="more" if s.get("alt") else {"de": "adjusted", "en": "reference"}.get(s["src"], "silence"),
                     offset=round(s["d"], 4) if s["src"] == "de" else None, gain=round(s.get("gain", 0.0), 1), why=why(s, res)) for s in segs],
        seconds={k: round(v, 1) for k, v in res.get("times") or []}, light=(res.get("ampel") or ("", ""))[0], findings=[dict(title=x["title"], level=x["level"], places=x["places"]) for x in res.get("diagnose") or []],
        check=dict(ok=bool((res.get("final_check") or {}).get("ok")), problems=(res.get("final_check") or {}).get("problems") or []), warnings=[ff.anon(w) for w in warns])


def write(final, data):
    out = PF.place(os.path.splitext(final)[0], ".manifest.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1, default=str)
    return out
