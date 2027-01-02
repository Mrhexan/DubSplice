"""Viele DVDs und Blu-rays auf einmal auslesen: alle Titel mit Laufzeit, Größe und Spuren zeigen, die gewählten verlustfrei als MKV schreiben.

Gelesen werden nur ungeschützte Scheiben, als Ordner oder Abbild (ISO)."""
import os
import re
import shutil

from . import bluray as BR, dvd as D, ff, series as SR

SHORT = 300.0           # s: kürzere Titel sind meist Trailer und Menüs und stehen eingeklappt


class DiscError(ValueError):
    """Fehler, dessen Text der Nutzer sehen soll"""


def _whole(ts):
    """Nummern (ab 0) der Titel, die andere Titel der Scheibe am Stück enthalten: „alle Folgen abspielen“"""
    out = set()
    for i, t in enumerate(ts):
        rest = [x for k, x in enumerate(ts) if k != i and SHORT <= x["duration"] < 0.7 * t["duration"]]
        if "cells" in t:
            have = {c[:2] for c in t["cells"]}
            parts = [x for x in rest if x["vts"] == t["vts"] and {c[:2] for c in x["cells"]} <= have]
        else:
            have = {c[0] for c in t["items"]}
            parts = [x for x in rest if {c[0] for c in x["items"]} <= have]
        if len(parts) > 1 and sum(x["duration"] for x in parts) > 0.8 * t["duration"] or len(rest) > 1 and abs(sum(x["duration"] for x in rest) / t["duration"] - 1) < 0.01:
            out.add(i)
    return out


def _take(ts, whole):
    """Was vorgewählt ist: der Film, oder bei einer Serie alle Folgen"""
    left = [(i, t["duration"]) for i, t in enumerate(ts) if i not in whole]
    top = max((d for _, d in left), default=0)
    like = [i for i, d in left if d >= 0.75 * top]
    return set(like) if top >= 2400 or len(like) > 2 else {max(left, key=lambda x: x[1])[0]} if left else set()


def _size(path, t):
    if "cells" in t:
        return sum(c[1] - c[0] + 1 for c in t["cells"]) * D.SECTOR
    return BR.size(BR.root(path), [i[0] for i in t["items"]])


def look(path):
    """Eine Scheibe: dict(path, name, kind, locked, titles=[dict(no, duration, size, chapters, audio, subs, height, whole, take, short)])"""
    root = BR.root(path)
    ts = BR.titles(root) if root else D.titles(D.video_ts(path))
    said, whole = D.describe(path), _whole(ts)
    take = _take(ts, whole)
    if root:
        locked = bool(ts) and BR.locked(root, [i[0] for i in ts[0]["items"]])
    else:
        main = max(ts, key=lambda t: t["duration"], default=None)
        locked = bool(main) and D._scrambled(D._Vobs(D.video_ts(path), main["vts"]), main["cells"])
    return dict(path=path, name=os.path.basename(path.rstrip(os.sep)) or path, kind="Blu-ray" if root else "DVD", locked=locked,
                titles=[dict(no=x["no"], duration=x["duration"], size=_size(path, t), chapters=x["chapters"], audio=x["audio"], subs=x["subs"], height=t.get("height") or 0,
                             whole=i in whole, take=i in take and not locked, short=x["duration"] < SHORT and i not in take) for i, (x, t) in enumerate(zip(said, ts))])


def scan(places, say=lambda f, t="": None):
    """Alle Scheiben in diesen Ordnern oder Abbildern: ([wie look], [Hinweise])"""
    found, out, notes = [], [], []
    for p in places:
        p = os.path.abspath(os.path.expanduser(str(p or "").strip().strip('"')))
        if not os.path.exists(p):
            raise DiscError("Diesen Ordner gibt es nicht.")
        say(0.0, "DVDs werden gesucht")
        found += [p] if D.is_dvd(p) else SR.discs(p) if os.path.isdir(p) else []
    found = list(dict.fromkeys(os.path.dirname(p) if os.path.basename(p).upper() in ("VIDEO_TS", "BDMV") else p for p in found))
    for n, p in enumerate(found):
        if ff.CANCEL.is_set():
            raise ff.Cancelled()
        say(n / len(found), f"{n + 1} von {len(found)}: {os.path.basename(p)}")
        try:
            x = look(p)
            if x["titles"]:
                out.append(x)
            else:
                notes.append(f"{x['name']}: Hier wurde kein Film gefunden.")
        except (OSError, RuntimeError, ValueError, IndexError) as e:
            notes.append(f"{os.path.basename(p)}: {str(e).splitlines()[0] if str(e) else type(e).__name__}")
    if not found:
        raise DiscError("Hier liegt keine DVD oder Blu-ray. Gesucht werden Ordner mit VIDEO_TS oder BDMV und Abbilder (ISO), auch in Unterordnern.")
    return out, notes


def _names(picks, known, out, tail=""):
    """Zielpfad zu jeder Wahl. Ein einziger Titel heißt wie die Scheibe, mehrere tragen ihre Nummer. Gleichnamige Scheiben nennt der Ordner darüber"""
    plain = lambda p: os.path.splitext(os.path.basename(p))[0] if D.is_iso(p) else os.path.basename(p)
    stems = {}
    for p in {p for p, _ in picks}:
        stems.setdefault(plain(p).lower(), []).append(p)
    got = {}
    for p, no in picks:
        name = plain(p)
        if out and len(stems[name.lower()]) > 1:
            name = f"{os.path.basename(os.path.dirname(p))} {name}"
        one = sum(q == p for q, _ in picks) == 1 and no == max(known[p]["titles"], key=lambda t: t["duration"])["no"]
        d = out or os.path.dirname(D.target(p))
        got[p, no] = os.path.join(d, name + ("" if one else f" Titel {no:02d}") + tail + ".mkv")
    return got


def label(track):
    """Wonach sich Spuren wählen lassen: Sprache und ob es ein Kommentar ist, ohne das Format"""
    return re.sub(r" \([^)]*\)", "", track)


def dropped(t, keep):
    """(was bei diesem Titel wegbleibt oder None, bliebe er ohne Ton?). keep: dict(audio, subs: gewählte Bezeichnungen, None: alle)"""
    out = {k: {i for i, x in enumerate(t[k]) if keep.get(k) is not None and label(x) not in keep[k]} for k in ("audio", "subs")}
    mute = bool(t["audio"]) and len(out["audio"]) == len(t["audio"])
    if mute:
        out["audio"] = set()
    out["rest"] = keep.get("subs") is not None and not keep["subs"]
    return (out if any(out.values()) else None), mute


def read(picks, found, out="", log=lambda m: None, say=lambda f, t="": None, keep=None, small=False):
    """Die gewählten Titel auslesen. small: Gebraucht wird nur der Ton, das Bild wird klein und dient dem Vergleich. keep: nur diese Spuren, siehe dropped. picks: [(Pfad, Nummer[, Tonspuren, Untertitel, die wegbleiben])], found: Ergebnis von scan, out: Zielordner, leer: neben die DVD.
    Rückgabe: dict(files=[Pfade], bad=[Fehler], stopped)"""
    known, tracks = {x["path"]: x for x in found}, {(x["path"], t["no"]): t for x in found for t in x["titles"]}
    sizes = {(p, t["no"]): t["size"] for p, x in known.items() if not x["locked"] for t in x["titles"]}
    off = {(str(p), int(no)): [{int(i) for i in x} for x in more] for p, no, *more in picks}
    picks = [k for k in off if k in sizes]
    if not picks:
        raise DiscError("Kreuze mindestens einen Titel an.")
    out = os.path.abspath(os.path.expanduser(out)) if str(out or "").strip() else ""
    if out and not os.path.isdir(out):
        raise DiscError("Diesen Ordner gibt es nicht.")
    to = _names(picks, known, out, D.SMALL_NAME if small else "")
    need = {}
    for k in picks:
        if not os.path.exists(to[k]):
            d = os.path.dirname(to[k])
            need.setdefault(os.stat(d).st_dev, [d, 0])[1] += sizes[k]
    for d, n in need.values():
        if shutil.disk_usage(d).free < 1.05 * n:
            raise DiscError(f"Zum Auslesen fehlt Platz: Gebraucht werden {1.05 * n / 1e9:.0f} GB, frei sind {shutil.disk_usage(d).free / 1e9:.0f} GB.")
    total, before, files, bad, stopped = max(1, sum(sizes[k] for k in picks)), 0, [], [], False
    for n, k in enumerate(picks):
        name = os.path.basename(to[k])
        t = tracks[k]
        drop, mute = dropped(t, keep) if keep else (None, False)
        if len(off[k]) == 2 and any(off[k]):
            a, s = off[k]
            mute = bool(t["audio"]) and a >= set(range(len(t["audio"])))
            drop = dict(audio=set() if mute else a, subs=s, rest=bool(t["subs"]) and s >= set(range(len(t["subs"]))))
        if small:
            drop = dict(drop or dict(audio=set(), subs=set()), small=True)
        if mute:
            bad.append(f"{name}: Die gewählte Tonspur gibt es hier nicht, deshalb sind alle dabei.")
        try:
            files.append(D.convert(k[0], log, lambda f, t="", k=k, n=n, name=name: say((before + f * sizes[k]) / total, f"{n + 1} von {len(picks)}: {name}"), to[k], k[1], **(dict(drop=drop) if drop else {})))
        except ff.Cancelled:
            stopped = True
            break
        except (OSError, RuntimeError, ValueError) as e:            # ein Titel, der nicht geht, hält die anderen nicht auf
            bad.append(f"{name}: {str(e).splitlines()[0]}")
        before += sizes[k]
    return dict(files=files, bad=bad, stopped=stopped)
