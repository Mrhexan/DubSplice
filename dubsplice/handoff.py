"""Paket zum Weitergeben (ZIP): Bericht, Befunde mit Stand und Notiz, Marker und kurze Ausschnitte der Stellen. Auf Wunsch dazu der Ton beider
Quellen an diesen Stellen, damit sich ein Problem ohne die Filme nachstellen lässt. Benutzername und Ordner werden aus den Texten entfernt."""
import json
import os
import subprocess
import zipfile

from . import doctor as DO, ff, issues as IS, markers as MK, projectfile as PF

CLIPS, SIDE = 8, 10.0


def places(items, most=CLIPS):
    """Die ersten Stellen der offenen Befunde, das Wichtigste zuerst: [(Zeit, Befund)]"""
    out = []
    for x in sorted(items, key=lambda x: -x["level"]):
        if x["level"] and x.get("state", "open") in ("open", "later"):
            out += [(float(a), x) for a, _ in x["places"][:3]]
    seen, got = [], []
    for t, x in out:
        if all(abs(t - u) > 8 for u in seen):
            seen.append(t)
            got.append((t, x))
    return got[:most]


def _sound(path, rel, t, n):
    p = subprocess.run([ff.FFMPEG, "-v", "error", "-nostdin", "-ss", f"{max(0.0, t):.3f}", "-t", f"{n:.3f}", "-i", path, "-map", f"0:a:{rel}", "-c:a", "flac", "-f", "flac", "pipe:1"],
                       capture_output=True, check=False, timeout=120, **ff._POPEN_KW)
    return p.stdout


def pack(film, items, report="", project="", start=0.0, progress=lambda f, t="": None, sources=False):
    """ZIP neben den Film schreiben. items: Befunde (Zeiten der Referenz), start: so viel später beginnt die fertige Datei. Rückgabe: Pfad."""
    items = IS.annotate(film, items)
    base = os.path.splitext(film)[0]
    out, tmp = base + "_Weitergabe.zip", base + "_Weitergabe.zip.neu"
    info = ff.probe(film)
    dub, _ = DO.tracks(info)
    spots = places(items)
    data = None
    if project and sources:
        with open(project, encoding="utf-8") as f:
            data = json.load(f)
    text = [f"{os.path.basename(film)}", ""]
    for x in items:
        text += [f"[{IS.STATES[x['state']]}] {x['title']}" + (": " + ", ".join(ff.fmt_time(a, ms=False) for a, _ in x["places"][:12]) if x["places"] else "")]
        text += [f"    {t}" for t in (x.get("cause"), x.get("advice"), f"Notiz: {x['note']}" if x["note"] else "") if t]
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("Befunde.txt", ff.anon("\n".join(text)))
            z.writestr("Befunde.json", ff.anon(json.dumps(dict(film=os.path.basename(film), findings=items), ensure_ascii=False, indent=1, default=float)))
            for p in (report, PF.find(base, ".manifest.json")):
                if p and os.path.isfile(p):
                    with open(p, encoding="utf-8") as f:
                        z.writestr(os.path.basename(p), ff.anon(f.read()))
            pts = MK.points(items, start)
            if pts:
                z.writestr("Marker_Audacity.txt", MK.text(pts, "audacity"))
            cases = []
            for n, (t, x) in enumerate(spots, 1):
                progress(n / (len(spots) + 1), f"Ausschnitt {n} von {len(spots)}")
                if ff.CANCEL.is_set():
                    raise ff.Cancelled()
                try:
                    z.writestr(zipfile.ZipInfo(f"Ausschnitte/{n:02d}_{ff.fmt_time(t, ms=False).replace(':', '-')}.mp4"), DO.clip(film, dub, max(0.0, t - start)))
                except (DO.DoctorError, subprocess.SubprocessError) as e:
                    ff.dbg(f"[Weitergabe] {e}")
                if data:
                    j = data["job"]
                    s = next((s for s in data["segs"] if s["a"] <= t < s["b"] and s["src"] == "de"), None)
                    if s and os.path.isfile(j["en_path"]) and os.path.isfile(j["de_path"]):
                        r = data["ratio"][0] / data["ratio"][1]
                        a, b = max(0.0, t - SIDE), max(0.0, (t + s["d"] - SIDE) / r)
                        for name, path, rel, at, m in (("referenz", j["en_path"], j["en_track"], a, 2 * SIDE), ("anzupassen", j["de_path"], j["de_track"], b, 2 * SIDE / r)):
                            z.writestr(zipfile.ZipInfo(f"Quellen/{n:02d}_{name}.flac"), _sound(path, rel, at, m))
                        cases.append(dict(no=n, finding=x["title"], reference_start=round(a, 3), adjusted_start=round(b, 3), tempo=data["ratio"], offset=s["d"]))
            if cases:
                z.writestr("Quellen/Stellen.json", json.dumps(cases, ensure_ascii=False, indent=1))
        os.replace(tmp, out)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    progress(1.0, "Fertig")
    return out
