"""Befunde als Marker für andere Programme: Audacity (Textmarken), Schnittprogramme (EDL für DaVinci Resolve, CSV für Premiere und Tabellen) und LosslessCut (Abschnitte)."""
import csv
import json
import os

KINDS = {"audacity": ".marken.txt", "edl": ".marker.edl", "csv": ".marker.csv", "llc": "-proj.llc"}
COLOR = {2: "ResolveColorRed", 1: "ResolveColorYellow", 0: "ResolveColorBlue"}


def points(items, shift=0.0):
    """Befunde (diagnose.py, doctor.py) als [(von, bis, Text, Wichtigkeit)], nach Zeit geordnet. shift: um so viel später beginnt die Datei."""
    out = []
    for x in items:
        for a, b in x["places"]:
            if b - shift >= 0:
                out.append((max(0.0, a - shift), max(0.0, b - shift), x["title"], x["level"]))
    return sorted(out)


def _tc(t, fps):
    """Timecode ohne Drop-Frame."""
    f = int(round(t * fps))
    r = int(round(fps))
    return f"{f // (r * 3600):02d}:{f // (r * 60) % 60:02d}:{f // r % 60:02d}:{f % r:02d}"


def text(pts, kind, fps=25.0):
    if kind == "audacity":
        return "".join(f"{a:.3f}\t{b:.3f}\t{t}\n" for a, b, t, _ in pts)
    if kind == "edl":
        rows = ["TITLE: DubSplice", "FCM: NON-DROP FRAME", ""]
        for n, (a, b, t, lev) in enumerate(pts, 1):
            z = max(b, a + 1 / fps)
            rows += [f"{n:03d}  001      V     C        {_tc(a, fps)} {_tc(z, fps)} {_tc(a, fps)} {_tc(z, fps)}", f" |C:{COLOR[lev]} |M:{t.replace('|', '/')} |D:{max(1, round((z - a) * fps))}", ""]
        return "\n".join(rows)
    raise ValueError("Unbekanntes Format für Marker.")


def save(path, pts, kind, fps=25.0):
    """Marker neben den Film schreiben. Rückgabe: Pfad."""
    out = os.path.splitext(path)[0] + KINDS[kind]
    if kind == "csv":
        with open(out, "w", encoding="utf-8-sig", newline="") as f:             # mit Kennung, damit Excel die Umlaute erkennt
            w = csv.writer(f, delimiter=";")
            w.writerow(("Beginn", "Ende", "Beginn (s)", "Dauer (s)", "Befund", "Wichtigkeit"))
            for a, b, t, lev in pts:
                w.writerow((_tc(a, fps), _tc(b, fps), f"{a:.3f}".replace(".", ","), f"{b - a:.3f}".replace(".", ","), t, ("Info", "Anhören", "Handeln")[lev]))
        return out
    if kind == "llc":                           # unter diesem Namen neben dem Film lädt LosslessCut es von selbst
        segs = [dict(start=round(a, 3), end=round(max(b, a + 0.2), 3), name=t) for a, b, t, _ in pts]
        with open(out, "w", encoding="utf-8") as f:
            json.dump(dict(version=1, mediaFileName=os.path.basename(path), cutSegments=segs), f, ensure_ascii=False, indent=1)
        return out
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        f.write(text(pts, kind, fps))
    return out
