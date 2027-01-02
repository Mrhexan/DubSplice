"""Blu-ray-Ordner (BDMV) oder Abbild (ISO): Titel finden und verlustfrei in eine MKV auslesen. Die Reihenfolge der Stücke steht in den Playlists (MPLS).

Nur ungeschützte Ordner: Verschlüsselte Dateien werden erkannt und abgelehnt."""
import os
import struct
import tempfile

from . import ff, translate as TR, udf as U

MIN_TITLE = 60.0


class BlurayError(RuntimeError):
    """Fehler, dessen Text der Benutzer sehen soll."""


def root(path):
    """Ordner BDMV zu einem Blu-ray-Ordner oder BDMV selbst, bei einem Abbild (ISO) dieses selbst, sonst None"""
    if not path:
        return None
    if path.lower().endswith((".iso", ".img")) and os.path.isfile(path):
        try:
            return path if any(n.startswith("BDMV/PLAYLIST/") for n in U.files(path)) else None
        except OSError:
            return None
    if not os.path.isdir(path):
        return None
    for d in (path, os.path.join(path, "BDMV")):
        if os.path.isdir(os.path.join(d, "PLAYLIST")) and os.path.isdir(os.path.join(d, "STREAM")):
            return d
    return None


def _find(d, folder, name=""):
    """(Datei, Abschnitte darin oder None) zu einer Datei der Scheibe, ohne name alle Namen des Ordners"""
    if os.path.isdir(d):
        return (os.path.join(d, folder, name), None) if name else os.listdir(os.path.join(d, folder))
    at, fs = f"BDMV/{folder}/", U.files(d)
    return (d, fs[at + name.upper()]) if name else [n[len(at):] for n in fs if n.startswith(at)]


def _has(d, clip):
    return os.path.isfile(os.path.join(d, "STREAM", clip + ".m2ts")) if os.path.isdir(d) else f"BDMV/STREAM/{clip.upper()}.M2TS" in U.files(d)


def source(d, clip):
    """Eingabe für ffmpeg zu einem Stück"""
    p, ext = _find(d, "STREAM", clip + ".m2ts")
    return U.url(p, ext) if ext else p


def size(d, clips):
    """Größe dieser Stücke in Byte, jedes einmal"""
    return sum(sum(n for _, n in x[1]) if x[1] else os.path.getsize(x[0]) for x in (_find(d, "STREAM", c + ".m2ts") for c in set(clips)))


def target(path):
    """Wohin die MKV geschrieben wird: neben die Scheibe, benannt nach ihr. Darf dort nichts geschrieben werden, in den Filme-Ordner"""
    d = root(path)
    top = os.path.dirname(os.path.abspath(d)) if os.path.isdir(d) else os.path.splitext(os.path.abspath(d))[0]
    where = os.path.dirname(top)
    if os.path.ismount(top) or not os.access(where, os.W_OK):
        home = os.path.expanduser("~")
        where = next((p for p in (os.path.join(home, n) for n in ("Movies", "Videos")) if os.path.isdir(p)), home)
    return os.path.join(where, (os.path.basename(top) or "Blu-ray") + ".mkv")


def playlist(b):
    """MPLS -> dict(items=[(Clip, von, bis)], audio=[Sprache], subs=[Sprache], marks=[Zeit]) oder None"""
    u16, u32 = (lambda o: struct.unpack_from(">H", b, o)[0]), (lambda o: struct.unpack_from(">I", b, o)[0])
    try:
        if b[:4] != b"MPLS":
            return None
        p = u32(8)
        n, o = u16(p + 6), p + 10
        items, audio, subs, starts, pos = [], [], [], [], 0.0
        for k in range(n):
            size = u16(o)
            clip, multi = b[o + 2:o + 7].decode("ascii"), u16(o + 11) >> 4 & 1
            a, z = u32(o + 14) / 45000, u32(o + 18) / 45000
            items.append((clip, a, z))
            starts.append((pos, a))
            pos += z - a
            if k == 0:
                s = o + 34
                if multi:
                    s += 2 + (b[s] - 1) * 10
                nv, na, ns = b[s + 4], b[s + 5], b[s + 6]
                q = s + 16
                for i in range(nv + na + ns):
                    q += 1 + b[q]                       # Kennung des Datenstroms
                    x = b[q + 1:q + 1 + b[q]]
                    q += 1 + b[q]
                    if nv <= i < nv + na:
                        audio.append(x[2:5].decode("latin-1").lower())
                    elif i >= nv + na:
                        subs.append((x[1:4] if x[0] in (0x90, 0x91) else x[2:5]).decode("latin-1").lower())
            o += 2 + size
        marks, m = [], u32(12)
        for k in range(u16(m + 4)):
            e = m + 6 + 14 * k
            if b[e + 1] == 1 and u16(e + 2) < len(starts):
                at, first = starts[u16(e + 2)]
                marks.append(round(at + u32(e + 4) / 45000 - first, 3))
        return dict(items=items, audio=audio, subs=subs, marks=marks, duration=pos)
    except (struct.error, IndexError, UnicodeDecodeError):
        return None


def titles(d):
    """Titel über einer Minute, der längste zuerst. Playlists mit denselben Stücken zählen einmal, solche mit Wiederholungen (Kopierschutz) gar nicht."""
    out, seen = [], set()
    for n in sorted(_find(d, "PLAYLIST")):
        if not n.lower().endswith(".mpls"):
            continue
        p, ext = _find(d, "PLAYLIST", n)
        if ext:
            t = playlist(U.read(p, ext))
        else:
            with open(p, "rb") as f:
                t = playlist(f.read())
        if not t or t["duration"] < MIN_TITLE or tuple(t["items"]) in seen or len({c for c, *_ in t["items"]}) < 0.5 * len(t["items"]):
            continue
        if all(_has(d, c) for c, *_ in t["items"]):
            seen.add(tuple(t["items"]))
            out.append(dict(t, name=n))
    return sorted(out, key=lambda t: -t["duration"])


def describe(path):
    name = lambda c: TR.lang_name(TR.lang_from_tag(c)) if TR.lang_from_tag(c) else c or "unbekannt"
    return [dict(no=i + 1, duration=t["duration"], chapters=len(t["marks"]), main=i == 0, audio=[name(c) for c in t["audio"]], subs=[name(c) for c in t["subs"]]) for i, t in enumerate(titles(root(path)))]


def locked(d, clips):
    """Verschlüsselt? In einer lesbaren M2TS steht alle 192 Byte die Kennung 0x47."""
    return any(_locked(*_find(d, "STREAM", c + ".m2ts")) for c in dict.fromkeys(clips))


def _locked(path, ext=None):
    ext = ext or [(0, os.path.getsize(path))]
    b = U.read(path, ext, min(sum(n for _, n in ext) // 2, 1 << 28) // 6144 * 6144, 192 * 2000)
    x = b[4::192]
    return bool(x) and x.count(0x47) < 0.98 * len(x)


def convert(path, log=lambda m: None, progress=None, out=None, title=None, drop=None):
    """Titel auslesen (title: Nummer aus describe, sonst der längste). drop: wie bei dvd.convert. Rückgabe: Pfad der MKV."""
    from . import dvd as D
    d = root(path)
    ts = titles(d) if d else []
    if not ts:
        raise BlurayError("In diesem Ordner ist keine lesbare Blu-ray (Ordner BDMV mit PLAYLIST und STREAM, oder ein Abbild davon).")
    if title and not 1 <= title <= len(ts):
        raise BlurayError(f"Titel {title} gibt es nicht (vorhanden: 1 bis {len(ts)}).")
    t = ts[(title or 1) - 1]
    clips = [source(d, c) for c, *_ in t["items"]]
    if locked(d, [c for c, *_ in t["items"]]):
        raise BlurayError("Diese Blu-ray ist kopiergeschützt. DubSplice kann nur ungeschützte Ordner lesen.")
    out = out or target(path)[:-4] + (f" Titel {title:02d}" if title and title > 1 else "") + ".mkv"
    if os.path.isfile(out):
        if abs(ff.probe(out)["duration"] - t["duration"]) < 5 and D.was_kept(out) == D.kept_note(drop):
            log(f"Blu-ray ist schon ausgelesen: {os.path.basename(out)}")
            return out
        raise BlurayError(f"Es gibt schon eine andere Datei „{os.path.basename(out)}“ neben der Blu-ray. Bitte umbenennen oder verschieben.")
    log(f"Blu-ray: Titel {title or 1}, {ff.fmt_time(t['duration'], ms=False)}, {len(clips)} Stück(e), {len(t['marks'])} Kapitel, wird verlustfrei ausgelesen …")
    info = ff.probe(clips[0])
    # Weglassen geht nur, wenn die Datei dieselben Spuren nennt wie das Verzeichnis der Scheibe
    take = {k: [i for i in range(len(info[k])) if not drop or len(t[k]) != len(info[k]) or i not in drop[k]] for k in ("audio", "subs")}
    with tempfile.TemporaryDirectory(prefix="dubsplice_") as td:
        lst, meta, tmp = os.path.join(td, "t.txt"), os.path.join(td, "k.txt"), out + ".teil"
        start = {p: ff.probe(p)["start_time"] for p in dict.fromkeys(clips)}
        with open(lst, "w", encoding="utf-8") as f:
            f.write("ffconcat version 1.0\n")
            for p, (_, a, z) in zip(clips, t["items"]):
                f.write("file '" + p.replace("\\", "/").replace("'", "'\\''") + "'\n")
                if a - start[p] > 0.5:
                    f.write(f"inpoint {a:.3f}\n")
                f.write(f"outpoint {z:.3f}\nduration {z - a:.3f}\n")
        with open(meta, "w", encoding="utf-8") as f:
            f.write(";FFMETADATA1\n")
            for i, a in enumerate(t["marks"]):
                b = t["marks"][i + 1] if i + 1 < len(t["marks"]) else t["duration"]
                if b > a:
                    f.write(f"[CHAPTER]\nTIMEBASE=1/1000\nSTART={int(a * 1000)}\nEND={int(b * 1000)}\ntitle=Kapitel {i + 1}\n")
        cmd = [ff.FFMPEG, "-v", "error", "-y", "-nostdin", "-fflags", "+genpts", "-probesize", "80M", "-analyzeduration", "80M", "-protocol_whitelist", "file,subfile,concat", "-f", "concat", "-safe", "0", "-i", lst, "-i", meta, "-map", "0:V:0", *(x for k, n in (("a", "audio"), ("s", "subs")) for i in take[n] for x in ("-map", f"0:{k}:{i}")),
               "-map_chapters", "1", "-c", "copy", *(["-metadata", f"{D.KEPT}={D.kept_note(drop)}"] if D.kept_note(drop) else [])]
        for i, k in enumerate(take["audio"]):
            a = info["audio"][k]
            if a["codec"].startswith("pcm"):
                cmd += [f"-c:a:{i}", "flac"]
            if len(t["audio"]) == len(info["audio"]):
                cmd += [f"-metadata:s:a:{i}", f"language={t['audio'][k]}"]
        for i, k in enumerate(take["subs"]):
            if len(t["subs"]) == len(info["subs"]):
                cmd += [f"-metadata:s:s:{i}", f"language={t['subs'][k]}"]
        try:
            ff.run_progress(cmd + ["-f", "matroska", tmp], t["duration"], progress or (lambda f: None))
            if abs(ff.probe(tmp)["duration"] - t["duration"]) > max(5.0, 0.01 * t["duration"]):
                raise BlurayError("Die Blu-ray ließ sich nicht vollständig auslesen.")
            os.replace(tmp, out)
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
    log(f"Blu-ray ausgelesen: {out}")
    return out
