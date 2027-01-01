"""Eine ganze Staffel anpassen: Folgen von DVDs, Blu-rays oder aus einem Ordner den Folgen der Referenz zuordnen, auslesen und einreihen.

Folgen einer Serie sind alle gleich lang, und die DVD nennt keine Nummern. Zugeordnet wird deshalb am Ton der ersten Viertelstunde. Die DVD muss dafür noch
nicht ausgelesen sein."""
import os
import re
import shutil
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from . import analysis as A, bluray as BR, dvd as D, ff, library as LI, stock as SO, translate as TR
from .season import episode_key

HEAR = 900.0            # s: So viel vom Anfang wird verglichen
LENGTH = 0.12           # so weit darf eine Folge von den Laufzeiten der Referenz abweichen, schon mit PAL-Tempo gerechnet
CLEAR = 2.0             # die passende Folge braucht so viel mehr Treffer als die nächste. Vorspann und Titelmusik sind ja in allen gleich
SUB = "Folgen"


class SeriesError(ValueError):
    """Fehler, dessen Text der Nutzer sehen soll"""


def code(key):
    return f"S{key[0]:02d}E{key[1]:02d}"


def discs(folder):
    """DVD- und Blu-ray-Ordner und Abbilder unter folder, der Name entscheidet die Reihenfolge"""
    out = []
    for d, subs, names in os.walk(folder):
        if D.is_dvd(d):
            out.append(d)
            subs[:] = []
            continue
        subs[:] = sorted(x for x in subs if not x.startswith((".", "_", "$")))
        out += [p for n in sorted(names) if D.is_iso(p := os.path.join(d, n)) and D.is_dvd(p)]
    return sorted(out, key=_natural)


def _natural(p):
    return [int(x) if x.isdigit() else x.lower() for x in re.split(r"(\d+)", p)]


def episodes(folders):
    """Folgen der Referenz: [dict(path, key, dur, lang)]. Jede Folge einmal, der erste Ordner geht vor, darin die größere Datei"""
    out, seen = [], set()
    for top in folders:
        found = [dict(path=p, key=k, size=os.path.getsize(p)) for p in _videos(top) if (k := episode_key(p))]
        for x in sorted(found, key=lambda x: (x["key"], -x["size"])):
            if x["key"] not in seen:
                seen.add(x["key"])
                out.append(x)
    return sorted(out, key=lambda x: x["key"])


def _videos(top):
    out = []
    for d, subs, names in os.walk(top):
        if D.is_dvd(d):
            subs[:] = []
            continue
        subs[:] = sorted(x for x in subs if not x.startswith((".", "_", "$")) and x != SUB)
        out += [os.path.join(d, n) for n in sorted(names) if os.path.splitext(n)[1].lower() in LI.VIDEO_EXT and not n.startswith(".") and not LI.OURS.search(n) and "sample" not in n.lower()]
    return out


def _fits(dur, refs):
    return any(abs(dur * r / x["dur"] - 1) <= LENGTH for x in refs for r in (1.0, SO.PAL, 1 / SO.PAL))


def sources(folder, refs):
    """Was eine Folge sein kann: ([dict(path, title, name, dur, langs)], [Hinweise]). title: Nummer auf der Scheibe, None bei einer Datei"""
    out, notes = [], []
    for p in discs(folder):
        name = os.path.basename(p)
        try:
            root = BR.root(p)
            ts = BR.titles(root) if root else D.titles(D.video_ts(p))
        except (OSError, RuntimeError, ValueError) as e:
            notes.append(f"{name}: {e}")
            continue
        fit = [(i + 1, t) for i, t in enumerate(ts) if _fits(t["duration"], refs)]
        if root:                                # dort steht der längste zuerst, gebraucht wird die Reihenfolge der Scheibe
            fit.sort(key=lambda x: x[1]["name"])
        for no, t in fit:
            out.append(dict(path=p, title=no, name=f"{name}, Titel {no}", dur=t["duration"], langs=[_lang(a if root else a["lang"]) for a in t["audio"]], disc=t))
        if not fit:
            notes.append(f"{name}: Hier ist kein Titel so lang wie eine Folge." + (" Der längste enthält vermutlich mehrere Folgen am Stück, das geht noch nicht." if ts and max(t["duration"] for t in ts) > 1.5 * max(x["dur"] for x in refs) else ""))
    for p in _videos(folder):
        try:
            i = ff.probe(p)
        except (OSError, RuntimeError, ValueError, KeyError):
            continue
        if i["audio"] and _fits(i["duration"], refs):
            out.append(dict(path=p, title=None, name=os.path.relpath(p, folder), dur=i["duration"], langs=[_lang(a["lang"]) for a in i["audio"]], key=episode_key(p)))
    return out, notes


def _lang(tag):
    return TR.lang_from_tag(tag) or tag or ""


def _print(cmd, feed=None):
    """Klang-Fingerabdruck der ersten HEAR Sekunden. feed: Blöcke, die ffmpeg über die Eingabe bekommt"""
    p = ff.popen(cmd, stdin=subprocess.PIPE if feed is not None else subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, **ff._POPEN_KW)
    try:
        if feed is not None:
            threading.Thread(target=D._feed, args=(p, feed, 1, None), daemon=True).start()
        parts, left = [], int(HEAR * A.AN_SR) * 4
        while left > 0 and (b := p.stdout.read(min(left, 1 << 20))):
            if ff.CANCEL.is_set():
                raise ff.Cancelled()
            parts.append(b)
            left -= len(b)
    finally:
        ff.kill(p)
        p.wait()
    b = b"".join(parts)
    x = np.frombuffer(b[:len(b) // 4 * 4], np.float32)
    if len(x) < 60 * A.AN_SR:
        return None
    F = A.features(x)
    k = A.FPS // SO.HZ
    n = len(F) // k
    return np.clip(np.round(F[:n * k].reshape(n, k, SO.BANDS, -1).mean((1, 3)) * 12), -127, 127).astype(np.int8)


def _tail(pick):
    return ["-map", pick, "-vn", "-sn", "-dn", "-af", ff.resample_filter(A.AN_SR) + ",aformat=sample_fmts=flt:channel_layouts=mono", "-t", str(HEAR), "-f", "f32le", "pipe:1"]


def heard(x, lang):
    """Fingerabdruck einer Quelle, am liebsten von der Tonspur in der Sprache der Referenz: Dieselben Stimmen erkennen sich am besten"""
    rel = x["langs"].index(lang) if lang in x["langs"] else 0
    if x.get("title") is None:
        return _print([ff.FFMPEG, "-v", "error", "-nostdin", *ff.inp(x["path"]), *_tail(f"0:a:{rel}")])
    t, root = x["disc"], BR.root(x["path"])
    if root:
        clip, a, _ = t["items"][0]
        return _print([ff.FFMPEG, "-v", "error", "-nostdin", "-i", os.path.join(root, "STREAM", clip + ".m2ts"), *_tail(f"0:a:{rel}")])
    vobs = D._Vobs(D.video_ts(x["path"]), t["vts"])
    return _print([ff.FFMPEG, "-v", "error", "-f", "mpeg", "-probesize", "20M", "-analyzeduration", "20M", "-i", "pipe:0", *_tail(f"0:i:{t['audio'][rel]['id']:#x}")], (b for a, z, *_ in t["cells"] for b in vobs.read(a, z)))


def match(P, Q):
    """Treffer je Paar: Matrix [Quelle, Folge], aus den Fingerabdrücken. None steht für Unlesbares"""
    M = np.zeros((len(P), len(Q)), int)

    def row(i):
        if P[i] is not None:
            test = SO._compare(P[i])
            for k, q in enumerate(Q):
                if ff.CANCEL.is_set():
                    raise ff.Cancelled()
                M[i, k] = test(q)[0] if q is not None else 0
    with ThreadPoolExecutor(3) as ex:
        list(ex.map(row, range(len(P))))
    return M


def assign(M):
    """[(Quelle, Folge, sicher)]: das deutlichste Paar zuerst, jede Folge und jede Quelle einmal"""
    out, M = [], M.astype(float)
    full = M.copy()
    while M.size and M.max() >= SO.SURE:
        i, k = np.unravel_index(int(M.argmax()), M.shape)
        rest = max(np.delete(full[i], k).max(initial=0), np.delete(full[:, k], i).max(initial=0))
        out.append((int(i), int(k), bool(full[i, k] >= CLEAR * rest)))
        M[i], M[:, k] = -1, -1
    return out


def plan(folder, refs, ref_lang="en", adj_lang="de", say=lambda f, t="": None):
    """Die Folgen in folder denen in den Ordnern refs zuordnen, geschrieben wird nichts.
    Rückgabe: dict(rows=[dict(code, ref, path, title, name, hit, sure, warn)], left=[Quellen ohne Folge], missing=[Folgen ohne Quelle], notes, folder, refs, swapped=waren die Ordner vertauscht?)"""
    folder, refs = os.path.abspath(os.path.expanduser(str(folder or ""))), [os.path.abspath(os.path.expanduser(str(r))) for r in refs if str(r or "").strip()]
    if not os.path.isdir(folder) or not refs or not all(os.path.isdir(r) for r in refs):
        raise SeriesError("Wähle den Ordner mit der Synchronfassung und den mit den Folgen der Referenz.")
    swapped = len(refs) == 1 and not episodes(refs) and bool(episodes([folder]))          # leicht verwechselt: Die DVDs stehen im Feld der Referenz
    if swapped:
        folder, refs = refs[0], [folder]
    say(0.0, "Die Folgen werden gesucht")
    eps = []
    for x in episodes(refs):
        try:
            i = ff.probe(x["path"])
        except (OSError, RuntimeError, ValueError, KeyError):
            continue
        if i["audio"] and i["duration"] > 60:
            eps.append(dict(x, title=None, dur=i["duration"], langs=[_lang(a["lang"]) for a in i["audio"]]))
    if not eps:
        raise SeriesError(f"In „{os.path.basename(refs[0])}“ gibt es keine Folgen mit Nummer im Namen. Hierher gehören die Dateien mit dem Bild, zum Beispiel „Serie S01E02.mkv“." + (" Die DVDs gehören ins Feld daneben." if any(discs(r) for r in refs) else ""))
    own = {os.path.normcase(x["path"]) for x in eps}
    src, notes = sources(folder, eps)
    src = [x for x in src if os.path.normcase(x["path"]) not in own]
    if not src:
        raise SeriesError("In diesem Ordner gibt es nichts, was so lang ist wie eine Folge." + (" " + " ".join(notes) if notes else ""))
    todo, done, lock = [*src, *eps], [0], threading.Lock()

    def one(x):
        try:
            p = heard(x, ref_lang)
        except (OSError, RuntimeError, ValueError) as e:
            ff.dbg(f"[Staffel] {type(e).__name__}: {e}")
            p = None
        with lock:
            done[0] += 1
            say(0.9 * done[0] / len(todo), f"{done[0]} von {len(todo)} Folgen angehört")
        return p
    with ThreadPoolExecutor(3) as ex:
        prints = list(ex.map(one, todo))
    say(0.92, "Die Folgen werden zugeordnet")
    M = match(prints[:len(src)], prints[len(src):])
    got = assign(M)
    a, b = ([n for n in range(size) if n not in {g[k] for g in got}] for k, size in ((0, len(src)), (1, len(eps))))
    if len(a) == len(b) == 1:                   # nur dieses Paar ist noch übrig
        got.append((a[0], b[0], False))
        a, b = [], []
    rows = []
    for i, k, sure in sorted(got, key=lambda g: eps[g[1]]["key"]):
        x, e = src[i], eps[k]
        warn = "" if adj_lang in x["langs"] or not any(x["langs"]) else f"Hier gibt es keine Tonspur auf {TR.lang_name(adj_lang)}."
        rows.append(dict(code=code(e["key"]), ref=e["path"], path=x["path"], title=x["title"], name=x["name"], hit=int(M[i, k]), sure=sure and not warn, warn=warn or ("" if sure else "Am Ton nicht sicher bestätigt.")))
    return dict(rows=rows, left=[src[i]["name"] for i in a], missing=[code(eps[k]["key"]) for k in b], notes=notes, folder=folder, refs=refs, swapped=swapped)


def named(rows, tmdb=""):
    """Jeder Zeile aus plan den Namen „Serie - S01E03 - Folgentitel“ geben (name_new) und merken, zu welcher Serie sie gehört (show, season). Fragt das Internet.
    Rückgabe: [Hinweise], wo es nicht ging"""
    from . import seriesname as SN
    eps, found, notes = {x["code"]: SN.of(x["ref"]) for x in rows}, {}, []
    for k in dict.fromkeys(SN.key(p) for p in eps.values() if p):
        mine = [p for p in eps.values() if p and SN.key(p) == k]
        found[k] = SN.find(mine[0]["title"], mine[0]["year"], {(p["season"], p["episode"]) for p in mine}, tmdb)
        if found[k][0] is None:
            notes.append(f"{mine[0]['title']}: {found[k][1]}. Die Folgen behalten deshalb ihren Namen.")
    for x in rows:
        p = eps[x["code"]]
        show = found[SN.key(p)][0] if p else None
        if show is not None and SN.title_of(show, p) is not None:
            x.update(name_new=SN.build(show, p, dots=False, ext=""), show=show, season=p["season"])
    return notes


def home(row, out):
    """Zielordner einer benannten Folge: „Serie (Jahr)/Season 01“ unter out. Heißt out schon so wie die Serie, genügt „Season 01“"""
    from . import seriesname as SN
    d = SN.home(out, os.path.join(out, "x"), row["show"], row["season"])
    os.makedirs(d, exist_ok=True)
    return d


def place(folder, out):
    """Ordner für die ausgelesenen Folgen: neben den DVDs, und wenn dort nichts geschrieben werden darf, im Zielordner"""
    d = os.path.join(folder if os.access(folder, os.W_OK) else out, SUB)
    os.makedirs(d, exist_ok=True)
    return d


def _bytes(x):
    root = BR.root(x["path"])
    if root:
        return sum(os.path.getsize(os.path.join(root, "STREAM", c + ".m2ts")) for c in {i[0] for i in BR.titles(root)[x["title"] - 1]["items"]})
    return sum(c[1] - c[0] + 1 for c in D.titles(D.video_ts(x["path"]))[x["title"] - 1]["cells"]) * D.SECTOR


def read(folder, rows, out, log=lambda m: None, say=lambda f, t="": None):
    """Die gewählten Folgen von den Scheiben auslesen, was eine Datei ist, bleibt. Die neuen Dateien tragen die Folgennummer im Namen.
    Rückgabe: dict(pairs=[dict(ref, adj, row=Zeile aus plan)], bad=[Fehler], stopped)"""
    folder = os.path.abspath(os.path.expanduser(folder))
    todo, pairs, bad = [x for x in rows if x["title"]], [], []
    d = place(folder, out) if todo else ""
    name = lambda x: os.path.join(d, f"{x['code']} ({os.path.splitext(os.path.basename(x['path']))[0]}, Titel {x['title']}).mkv")
    sizes = {id(x): _bytes(x) for x in todo}
    need = sum(s for x in todo for s in [sizes[id(x)]] if not os.path.exists(name(x)))
    if todo and shutil.disk_usage(d).free < 1.05 * need:
        raise SeriesError(f"Zum Auslesen fehlt Platz: Gebraucht werden {1.05 * need / 1e9:.0f} GB, frei sind {shutil.disk_usage(d).free / 1e9:.0f} GB.")
    total, before, stopped = max(1, sum(sizes.values())), 0, False
    for x in rows:
        if not x["title"]:
            pairs.append(dict(ref=x["ref"], adj=x["path"], row=x))
            continue
        try:
            n = len(pairs) + len(bad) + 1
            p = D.convert(x["path"], log, lambda f, t="", x=x, n=n: say((before + f * sizes[id(x)]) / total, f"{x['code']} wird ausgelesen, {n} von {len(rows)}"), name(x), x["title"])
            pairs.append(dict(ref=x["ref"], adj=p, row=x))
        except ff.Cancelled:
            stopped = True
            break
        except (OSError, RuntimeError, ValueError) as e:            # eine Folge, die nicht geht, hält die anderen nicht auf
            bad.append(f"{x['code']}: {str(e).splitlines()[0]}")
        before += sizes[id(x)]
    return dict(pairs=pairs, bad=bad, stopped=stopped)
