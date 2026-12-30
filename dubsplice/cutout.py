"""Stellen aus dem fertigen Film herausschneiden, Bild, Ton und Untertitel zusammen und ohne Neukodieren.

Gerechnet wird überall in der Zeit des ganzen Films: Der Editor, die Projektdatei, der Bericht und die Liste „Fertig“ kennen nur diese. Erst ganz am Schluss
verschwinden die Stellen, und file_time sagt, wo ein Augenblick in der geschnittenen Datei liegt. Nach einem Schnitt muss ein Schlüsselbild kommen: snap sucht
das letzte vor dem gewünschten Ende, damit nichts vom Film verloren geht. Nur wenn gleich dahinter eines liegt, nimmt es dieses."""
import os
import tempfile

from . import ff, output as O

SHORT, LEFT, NEAR = 0.2, 5.0, 0.25          # s: kürzeste Stelle, so viel muss vom Film übrig bleiben, so nah hinter dem Ende darf es weitergehen


class CutError(ValueError):
    pass


def clean(xs, dur):
    """Stellen geordnet, im Film und ohne Überlappung: [[von, bis]]"""
    ok = lambda t: isinstance(t, (int, float)) and not isinstance(t, bool) and t == t
    out = []
    for a, b in sorted([max(0.0, float(x[0])), min(float(dur), float(x[1]))] for x in (xs if isinstance(xs, list) else []) if isinstance(x, (list, tuple)) and len(x) == 2 and all(map(ok, x))):
        if out and a <= out[-1][1] + SHORT:
            out[-1][1] = max(out[-1][1], b)
        elif b - a >= SHORT:
            out.append([a, b])
    return [[round(a, 3), round(b, 3)] for a, b in out]


def without(xs, a, b, dur):
    """xs ohne den Bereich a..b"""
    return clean([y for x in xs for y in ([x[0], min(x[1], a)], [max(x[0], b), x[1]]) if y[1] > y[0]], dur)


def kept(xs, dur):
    """Was übrig bleibt: [(von, bis)]"""
    ends = [0.0, *[t for x in xs for t in x], dur]
    return [(a, b) for a, b in zip(ends[::2], ends[1::2]) if b - a > 0.01]


def seconds(xs):
    return sum(b - a for a, b in xs or ())


def file_time(xs, t):
    """Zeit im ganzen Film -> Zeit in der geschnittenen Datei. Innerhalb einer Stelle: die Nahtstelle"""
    return t - sum(min(t, b) - a for a, b in xs or () if t > a)


def film_time(xs, t):
    """Umgekehrt"""
    for a, b in xs or ():
        if t < a:
            break
        t += b - a
    return t


def inside(xs, a, b=None):
    """Liegt a (bis b) ganz in einer der Stellen?"""
    b = a if b is None else b
    return any(x <= a + 0.05 and b <= y + 0.05 for x, y in xs or ())


def snap(path, a, b, dur, late=0.0, after=False):
    """Stelle so legen, wie sie sich ohne Neukodieren schneiden lässt. late: Beginn des Films in der Datei. Am Anfang und Ende des Films ist jede Grenze recht.
    after: das nächste Schlüsselbild hinter dem Ende nehmen, dann fehlt etwas mehr"""
    from . import filetools as FT
    a, b = (0.0 if a < 0.3 else a), (dur if b > dur - 0.3 else b)
    if b < dur and after:
        ks = [k - late for k in FT.keyframes(path, max(0.0, b + late - 1), b + late + 30) if k - late >= b - 0.02]
        b = ks[0] if ks else dur
    elif b < dur:
        ks = [k - late for k in FT.keyframes(path, max(0.0, b + late - 30), b + late + 1)]
        old, new = max((k for k in ks if k <= b + 0.06), default=a), min((k for k in ks if k > b + 0.06), default=dur)
        b = new if new - b <= NEAR and b - old > NEAR else old
    if b - a < SHORT:
        raise CutError("So kurz geht es nicht: Hinter dem Schnitt muss ein Schlüsselbild kommen, und das nächste liegt davor. Nimm die Stelle etwas länger.")
    return round(a, 3), round(b, 3)


def _packets(path, a, b):
    """Bilder zwischen a und b in der Reihenfolge, in der sie gespeichert sind: Zeiten bezogen auf den Beginn der Datei"""
    start = ff.probe(path)["start_time"]
    r = ff.run([ff.FFPROBE, "-v", "error", "-select_streams", "V:0", "-read_intervals", f"{max(0.0, a + start):.3f}%{b + start:.3f}", "-show_entries", "packet=pts_time", "-of", "csv=p=0", path]).stdout
    return [float(x.strip(",")) - start for x in r.split() if x[:1].isdigit()]


def _last(path, b):
    """Das letzte Bild vor b, nach dem sich sauber aufhören lässt. Bei B-Bildern steht ein späteres Bild vor früheren, die es brauchen: Aufgehört wird vor so einer Gruppe"""
    ts = _packets(path, b - 3, b + 1)
    best, top = None, -1.0
    for k, t in enumerate(ts):
        top = max(top, t)
        if top >= b - 0.002:
            break
        if min(ts[k + 1:], default=top + 1) > top:
            best = top
    return best


def _measure(p, info):
    """So lange dauert ein Stück vom Beginn der Datei bis zum letzten Bild und Ton. Danach darf das nächste anfangen, früher würden sie sich überlappen"""
    i, ends = ff.probe(p), []
    for k in ("V:0", *(["a:0"] if info["audio"] else [])):
        r = ff.run([ff.FFPROBE, "-v", "error", "-select_streams", k, "-read_intervals", f"{max(0.0, i['duration'] - 4):.2f}%", "-show_entries", "packet=pts_time,duration_time", "-of", "csv=p=0", p]).stdout
        ends += [float(t) + (float(d) if d[:1].isdigit() else 0.0) for t, d in ((x + ",").split(",")[:2] for x in r.split()) if t[:1].isdigit()]
    return max(ends) - i["start_time"] if ends else i["duration"]


def _parts(path, info, spans, td, say, only_video=False):
    """Jedes bleibende Stück als eigene Datei. only_video: ohne Ton und Untertitel"""
    out, total, done = [], sum(b - a for a, b in spans), 0.0
    for i, (a, b) in enumerate(spans):
        p, late, n0 = os.path.join(td, f"teil{i}.mkv"), 0.14 if a > 0.01 else 0.0, done         # ffmpeg springt bei B-Bildern 0,13 s zu früh
        end = None if b >= info["duration"] - 0.01 else _last(path, b)
        # Hinter dem Schnitt können Bilder folgen, die noch zum Bild davor gehören (offene Gruppe): Ohne es lassen sie sich nicht zeigen
        drop = [*([f"lt(pts*tb,{-late - 0.004:.4f})"] if late else []), *([f"gt(pts*tb,{end - a - late + 0.004:.4f})"] if end is not None else [])]
        stop = ["-bsf:v", f"noise=drop='{'+'.join(drop)}'"] if drop else []
        # Bild und Ton einzeln gelesen: Aus einem gemeinsamen Lauf käme Ton von kurz vor dem Schnitt mit
        take = [*(["-ss", f"{a + late:.3f}"] if late else []), "-t", f"{b - a - late:.3f}", "-i", path]
        cmd = lambda more, take=take, p=p: [ff.FFMPEG, "-v", "error", "-y", "-nostdin", *take, *([] if only_video else take), "-map", "0:V", *([] if only_video else ["-map", "1:a?", "-map", "1:s?"]), "-c", "copy", *more,
                            "-map_chapters", "-1", "-avoid_negative_ts", "make_zero", p]
        tell = lambda f, n0=n0, n=b - a: say(0.6 * (n0 + f * n) / total)
        try:
            ff.run_progress(cmd(stop), b - a, tell)
        except RuntimeError:                    # ein altes ffmpeg kennt den Filter nicht: dann stehen ein, zwei Bilder zu viel da
            if not stop:
                raise
            ff.run_progress(cmd([]), b - a, tell)
        done += b - a
        out.append(p)
    return out


def cut(path, out, xs, late=0.0, say=lambda f: None, end=None):
    """Film ohne die Stellen xs (Zeit des Films, late: sein Beginn in der Datei, end: sein Ende) nach out schreiben. Rückgabe: Länge der neuen Datei"""
    info = ff.probe(path)
    dur = info["duration"]
    gone = clean([[a + late if a > 0.01 else 0.0, dur if end and b >= end - 0.01 else b + late] for a, b in xs], dur)
    spans = kept(gone, dur)
    if sum(b - a for a, b in spans) < LEFT:
        raise CutError("Von diesem Film bliebe nichts übrig.")
    names = [c["title"] for c in info["chapters"]]
    chs = [(file_time(gone, c["start"] - info["start_time"]), names[i] or f"Kapitel {i + 1}") for i, c in enumerate(info["chapters"]) if not inside(gone, c["start"] - info["start_time"], min(c["end"] - info["start_time"], dur) - 1.0)]
    with tempfile.TemporaryDirectory(prefix="_schnitt_", dir=os.path.dirname(os.path.abspath(out))) as td:
        ps, chap, lst = _parts(path, info, spans, td, say), os.path.join(td, "k.txt"), os.path.join(td, "teile.txt")
        want = sum(b - a for a, b in spans)
        if chs:
            O.write_chapters(chap, chs, want)
        with open(lst, "w", encoding="utf-8") as f:
            f.write("ffconcat version 1.0\n" + "".join("file '" + p.replace("\\", "/").replace("'", "'\\''") + "'\nduration " + f"{_measure(p, info):.3f}\n" for p in ps))
        n = [("v", len(info["video"])), ("a", len(info["audio"])), ("s", len(info["subs"]))]
        marks = [y for k, m in n for i in range(m) for y in (f"-map_metadata:s:{k}:{i}", f"1:s:{k}:{i}")]
        flags = [y for k, xs_ in (("a", info["audio"]), ("s", info["subs"])) for i, s in enumerate(xs_) for y in (f"-disposition:{k}:{i}", "+".join(w for w in ("default", "forced") if s.get(w)) or "0")]
        ff.run_progress([ff.FFMPEG, "-v", "error", "-y", "-nostdin", "-f", "concat", "-safe", "0", "-i", lst, "-i", path, *(["-i", chap] if chs else []), "-map", "0:V", "-map", "0:a?", "-map", "0:s?", "-map", "1:t?", "-c", "copy",
                         "-map_metadata", "1", *marks, *flags, "-map_chapters", "2" if chs else "-1", "-default_mode", "infer_no_subs", "-max_interleave_delta", "0", out], want, lambda f: say(0.6 + 0.4 * f))
    got = ff.probe(out)
    if abs(got["duration"] - want) > 1.0 or any(len(got[k]) != len(info[k]) for k in ("video", "audio", "subs")):
        os.remove(out)
        raise CutError("Die geschnittene Datei ist unvollständig. Der Film bleibt, wie er war.")
    return got["duration"]


def shown(segs, xs):
    """Schnittliste zum Anzeigen: Herausgeschnittenes steht als eigenes Stück (src: gone) darin"""
    out = [dict(s, **{"a": a, "b": b}) for s in segs for a, b in _outside(s["a"], s["b"], xs)] + [dict(src="gone", a=a, b=b) for a, b in xs]
    return sorted(out, key=lambda s: s["a"])


def _outside(a, b, xs):
    for x, y in xs:
        if y <= a or x >= b:
            continue
        if x > a:
            yield a, x
        a = y
        if a >= b:
            return
    if b - a > 0.005:
        yield a, b


def left_over(items, xs):
    """Befunde ohne das, was nicht mehr im Film ist"""
    if not xs:
        return items
    out = []
    for i in items:
        places = [p for p in i.get("places") or [] if not inside(xs, p[0], max(p[0], p[1]))]
        if places or not i.get("places"):
            out.append(dict(i, places=places))
    return out


def refuse(data):
    """Werkzeuge, die im fertigen Film nach der Zeit der Projektdatei arbeiten, passen nicht zu einem geschnittenen Film"""
    if data.get("own_gone"):
        raise CutError("Aus diesem Film ist etwas herausgeschnitten, dafür braucht es die ganze Fassung. Hol die Stellen im Editor zurück und erstelle ihn neu.")
