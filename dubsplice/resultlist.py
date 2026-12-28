"""Fertige Ergebnisse auswerten, aus ihren Projektdateien: Wo fehlt die Synchronfassung, und worin unterscheiden sich zwei Ergebnisse desselben Films?"""
import gzip
import json
import os

import numpy as np

from . import control as CT, ff, projectfile as PF, translate as TR

LEAST = 1.0             # s: Kürzeres sucht niemand in einer zweiten Fassung


class ResultError(ValueError):
    """Fehler, dessen Text der Nutzer sehen soll"""


def load(path):
    try:
        with (gzip.open if str(path).endswith(".gz") else open)(path, "rt", encoding="utf-8") as f:
            d = json.load(f)
        d["job"]["en_path"], d["segs"][0]["a"]
        return d
    except (OSError, ValueError, KeyError, IndexError, TypeError):
        raise ResultError("Diese Projektdatei lässt sich nicht lesen.") from None


def project_of(path):
    """Projektdatei zu einem Film oder sie selbst"""
    from . import refill as RF
    p = path if PF.is_project(path) else (RF.project_of(path) or (None,))[0]
    if not p or not os.path.isfile(p):
        raise ResultError("Zu diesem Film gibt es keine Projektdatei.")
    return p


# ---------------------------------------------------------------------------- Wo fehlt die Synchronfassung?
def gaps(segs, least=LEAST):
    """[(von, bis, ohne Stimme?)] der Stellen, an denen das Original oder Stille läuft. Was nur durch einen Rest getrennt ist, gehört zusammen"""
    out = []
    for s in segs:
        if s["src"] == "de" or s.get("alt") or s.get("glitch") or s.get("norepeat"):
            continue
        if out and s["a"] - out[-1][1] < 0.3:
            out[-1][1], out[-1][2] = s["b"], out[-1][2] and bool(s.get("calm"))
        else:
            out.append([s["a"], s["b"], bool(s.get("calm"))])
    return [tuple(x) for x in out if x[1] - x[0] >= least]


def missing(project, say=lambda f, t="": None, listen=True):
    """dict(rows=[dict(a, b, said, quiet)], total, share). said: Sekunden, in denen das Original dort spricht, None wenn die Quelle fehlt"""
    from . import tidyname as TN
    d = load(project)
    rows, E = gaps(d["segs"]), float(d.get("E_dur") or d["segs"][-1]["b"])
    film, track = TN.now(d["job"]["en_path"]), int(d["job"].get("en_track") or 0)
    there = listen and os.path.isfile(film)
    out = []
    for n, (a, b, quiet) in enumerate(rows):
        said = None
        if there:
            say(n / len(rows), "Es wird nachgehört, wo gesprochen wird")
            said = 0.0
            for t in np.arange(a, b, 50.0):
                x = _piece(film, track, float(t), min(50.0, b - t))
                v = CT.voice(x) if len(x) > 4000 else None
                said += 0.0 if v is None else float((v > 0.5).sum()) / CT.HZ
            said = round(min(said, b - a), 1)
        out.append(dict(a=round(a, 1), b=round(b, 1), said=said, quiet=quiet))
    return dict(rows=out, total=round(sum(r["b"] - r["a"] for r in out), 1), share=round(sum(r["b"] - r["a"] for r in out) / max(1.0, E), 4), name=TR.lang_name(d["job"].get("adj_lang") or "de"))


def _piece(path, rel, t, n):
    import subprocess
    cmd = [ff.FFMPEG, "-v", "error", "-nostdin", "-ss", f"{max(0.0, t):.3f}", "-t", f"{n:.3f}", *ff.inp(path), "-map", f"0:a:{rel}", "-ac", "1", "-ar", "8000", "-f", "f32le", "pipe:1"]
    return np.frombuffer(subprocess.run(cmd, capture_output=True, check=False, **ff._POPEN_KW).stdout, np.float32)


def missing_text(r):
    """Als Text zum Weitergeben: eine Zeile je Stelle"""
    head = f"{r['name']} fehlt an {len(r['rows'])} Stellen, zusammen {r['total'] / 60:.1f} Minuten ({r['share'] * 100:.0f} % des Films)."
    c = lambda t: ff.fmt_time(t, ms=False)
    return "\n".join([head, "", *(f"{c(x['a'])} bis {c(x['b'])}, {x['b'] - x['a']:.0f} s" + ("" if x["said"] is None else ", kein Dialog" if x["said"] < 0.5 else f", davon {x['said']:.0f} s Dialog") for x in r["rows"])]) + "\n"


# ---------------------------------------------------------------------------- Zwei Ergebnisse desselben Films
def _at(segs, t, k):
    while k + 1 < len(segs) and segs[k]["b"] <= t:
        k += 1
    return k


def differ(one, two, least=0.2, shift=0.02):
    """Worin sich zwei Schnittlisten hörbar unterscheiden: [dict(a, b, was, now, shift)]. Unter least Sekunden oder shift Versatz hört es niemand"""
    edges = sorted({0.0, *(s["a"] for s in one), *(s["a"] for s in two), max(one[-1]["b"], two[-1]["b"])})
    out, i, j = [], 0, 0
    name = lambda s: "alt" if s.get("alt") else "calm" if s["src"] == "en" and s.get("calm") else s["src"]
    for a, b in zip(edges, edges[1:]):
        if b - a < 1e-3:
            continue
        t = (a + b) / 2
        i, j = _at(one, t, i), _at(two, t, j)
        x, y = one[i], two[j]
        far = (y.get("d", 0.0) - x.get("d", 0.0)) if x["src"] == y["src"] == "de" else 0.0
        loud = abs(y.get("gain", 0.0) - x.get("gain", 0.0)) if name(x) == name(y) else 0.0
        if name(x) == name(y) and abs(far) < shift and loud < 2.0:
            continue
        r = dict(a=a, b=b, was=name(x), now=name(y), shift=round(far, 3), gain=round(y.get("gain", 0.0) - x.get("gain", 0.0), 1) if loud >= 2.0 else 0.0)
        if out and a - out[-1]["b"] < 0.05 and all(out[-1][k] == r[k] for k in ("was", "now")) and abs(out[-1]["shift"] - r["shift"]) < 0.01 and abs(out[-1]["gain"] - r["gain"]) < 1:
            out[-1]["b"] = b
        else:
            out.append(r)
    return [dict(r, a=round(r["a"], 2), b=round(r["b"], 2)) for r in out if r["b"] - r["a"] >= least]


def compare(old, new):
    """dict(rows, cuts=(vorher, nachher), missing=(vorher, nachher), grade=(vorher, nachher), ref, adj)"""
    A, B = load(old), load(new)
    for k in ("en_path", "de_path"):
        sizes = [(x.get("sources") or {}).get(k[:2], {}).get("size") for x in (A, B)]
        if os.path.basename(A["job"][k].replace("\\", "/")) != os.path.basename(B["job"][k].replace("\\", "/")) and (None in sizes or sizes[0] != sizes[1]):
            raise ResultError("Das sind nicht dieselben zwei Fassungen. Vergleichen lassen sich nur Ergebnisse aus denselben Dateien.")
    away = lambda d: round(sum(b - a for a, b, _ in gaps(d["segs"], 0.0)), 1)
    note = lambda d: (d.get("grade") or {}).get("total") if isinstance(d.get("grade"), dict) else None
    return dict(rows=differ(A["segs"], B["segs"]), cuts=(len(A["segs"]) - 1, len(B["segs"]) - 1), missing=(away(A), away(B)), grade=(note(A), note(B)),
                ref=TR.lang_name(B["job"].get("ref_lang") or "en"), adj=TR.lang_name(B["job"].get("adj_lang") or "de"))


def told(row, ref, adj):
    """Eine Zeile in Worten"""
    name = {"en": ref, "de": adj, "sil": "Stille", "calm": f"{ref} ohne Stimme", "alt": f"{adj} aus der zweiten Fassung"}
    if row["was"] != row["now"]:
        return f"vorher {name[row['was']]}, jetzt {name[row['now']]}"
    if row["shift"]:
        n = f"{abs(row['shift']):.2f}".replace(".", ",")
        return f"{adj} aus einer anderen Stelle der Aufnahme, {n} s weiter {'hinten' if row['shift'] > 0 else 'vorn'}"
    n = f"{abs(row['gain']):.0f}"
    return f"{n} dB {'lauter' if row['gain'] > 0 else 'leiser'}"


def compare_text(r):
    c = lambda t: ff.fmt_time(t, ms=False)
    n, (k1, k2), (m1, m2), (g1, g2) = len(r["rows"]), r["cuts"], r["missing"], r["grade"]
    head = f"{n} Stellen sind anders. Schnitte vorher {k1}, jetzt {k2}. {r['adj']} fehlte {m1:.0f} s, jetzt {m2:.0f} s."
    if g1 is not None and g2 is not None:
        head = f"{n} Stellen sind anders. Schnitte vorher {k1}, jetzt {k2}. {r['adj']} fehlte {m1:.0f} s, jetzt {m2:.0f} s, Note {g1} und {g2}."
    return "\n".join([head, "", *(f"{c(x['a'])} bis {c(x['b'])}: {told(x, r['ref'], r['adj'])}" for x in r["rows"])]) + "\n"


def since(old, new):
    """Was hat das Neurechnen gebracht? dict(text, rows) oder None, wenn nichts anders ist"""
    r = compare(old, new)
    if not r["rows"]:
        return None
    (k1, k2), (m1, m2), said = r["cuts"], r["missing"], []
    if abs(m1 - m2) >= 1:
        said.append(f"{abs(m1 - m2):.0f} s {'mehr' if m1 > m2 else 'weniger'} {r['adj']}")
    if k1 != k2:
        n = abs(k1 - k2)
        said.append(f"{n} Schnitt{'' if n == 1 else 'e'} {'weniger' if k1 > k2 else 'mehr'}")
    n = len(r["rows"])
    said.append("eine Stelle ist anders" if n == 1 else f"{n} Stellen sind anders")
    return dict(text=", ".join(said), said=said, rows=[dict(a=x["a"], b=x["b"], text=told(x, r["ref"], r["adj"])) for x in r["rows"][:60]])
