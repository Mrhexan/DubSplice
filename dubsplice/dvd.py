"""DVD-Ordner (VIDEO_TS) oder DVD-Abbild (ISO) verlustfrei in eine MKV auslesen: ein Titel mit allen Tonspuren, Untertiteln und Kapiteln.

Die Struktur steht in den IFO-Dateien. Gelesen werden genau die Abschnitte („Zellen“) des gewählten (sonst des längsten) Titels, in der
Reihenfolge, in der ein DVD-Player sie abspielt – nicht einfach alle VOB-Dateien hintereinander, denn darin können auch
Trailer oder andere Blickwinkel stecken. Kopiergeschützte DVDs werden erkannt und abgelehnt.
"""
import os
import re
import shutil
import struct
import subprocess
import tempfile
import threading

from . import bluray as BR, ff, small as SMA, translate as TR

SECTOR = 2048
MIN_TITLE = 60.0        # s: kürzere Titel sind Menüs und Vorspänne
AUDIO_ID = {0: 0x80, 2: 0x1C0, 3: 0x1C0, 4: 0xA0, 6: 0x88}      # Tonart in der IFO -> Kennung im Datenstrom
AUDIO_NAME = {0: "AC3", 2: "MPEG", 3: "MPEG", 4: "PCM", 6: "DTS"}
ISO3 = {"de": "ger", "en": "eng", "fr": "fre", "es": "spa", "it": "ita", "nl": "dut", "pt": "por", "sv": "swe", "da": "dan",
        "no": "nor", "fi": "fin", "pl": "pol", "cs": "cze", "hu": "hun", "ru": "rus", "ja": "jpn", "zh": "chi", "ko": "kor",
        "tr": "tur", "el": "gre", "ar": "ara", "ro": "rum", "bg": "bul", "uk": "ukr", "sk": "slo"}


class DvdError(RuntimeError):
    """Fehler, dessen Text der Benutzer sehen soll."""


def is_iso(path):
    return path.lower().endswith((".iso", ".img")) and os.path.isfile(path)


def iso_files(path):
    """Dateien im Ordner VIDEO_TS eines Abbilds: {NAME: (Beginn, Länge) in Byte}. DVDs tragen immer ein Verzeichnis nach ISO 9660, es wird direkt
    gelesen, ohne das Abbild einzuhängen. Leer, wenn es keine DVD ist."""
    size = os.path.getsize(path)

    def entries(f, sector, length):
        f.seek(sector * SECTOR)
        b, o = f.read(min(length, 1 << 20)), 0
        while o < len(b):
            n = b[o]
            if n < 34:                          # Rest des Sektors ist leer
                o = (o // SECTOR + 1) * SECTOR
                continue
            r = b[o:o + n]
            if len(r) == n and 33 + r[32] <= n:
                yield r[33:33 + r[32]].decode("latin-1").split(";")[0].rstrip(".").upper(), struct.unpack_from("<I", r, 2)[0], struct.unpack_from("<I", r, 10)[0], r[25]
            o += n
    with open(path, "rb") as f:
        f.seek(16 * SECTOR)
        head = f.read(SECTOR)
        if len(head) < SECTOR or head[:6] != b"\x01CD001":
            return {}
        out = {}
        for name, at, n, flags in entries(f, struct.unpack_from("<I", head, 158)[0], struct.unpack_from("<I", head, 166)[0]):
            if name == "VIDEO_TS" and flags & 2:
                for x, a, k, fl in entries(f, at, n):
                    if fl & 2 or a * SECTOR + k > size:
                        continue
                    if x in out and sum(out[x]) == a * SECTOR:          # Datei in mehreren Teilen
                        a, k = out[x][0] // SECTOR, out[x][1] + k
                    out[x] = (a * SECTOR, k)
        return out


def files(place):
    """{NAME: (Datei, Beginn, Länge)} eines VIDEO_TS-Ordners oder Abbilds"""
    if is_iso(place):
        return {n: (place, a, k) for n, (a, k) in iso_files(place).items()}
    out = {}
    for n in _ls(place):
        p = os.path.join(place, n)
        if os.path.isfile(p):
            out[n.upper()] = (p, 0, os.path.getsize(p))
    return out


def video_ts(path):
    """VIDEO_TS-Ordner zu einem DVD-Ordner, dem VIDEO_TS-Ordner selbst oder einer Datei darin, bei einem Abbild (ISO) dieses selbst – sonst None."""
    if is_iso(path):
        return path if any(re.fullmatch(r"VTS_\d\d_0\.IFO", n) for n in iso_files(path)) else None
    if os.path.isfile(path):
        if os.path.splitext(path)[1].lower() not in (".ifo", ".vob", ".bup"):
            return None
        path = os.path.dirname(path)
    if not os.path.isdir(path):
        return None
    try:
        names = os.listdir(path)
    except OSError:
        return None
    for d in [path] + [os.path.join(path, n) for n in names if n.upper() == "VIDEO_TS"]:
        if os.path.isdir(d) and any(re.fullmatch(r"(?i)VTS_\d\d_0\.IFO", n) for n in _ls(d)):
            return d
    return None


def _ls(d):
    try:
        return os.listdir(d)
    except OSError:
        return []


def _time(b):
    bcd = lambda x: (x >> 4) * 10 + (x & 15)      # noqa: E731
    pal = b[3] >> 6 == 1
    t = bcd(b[0]) * 3600 + bcd(b[1]) * 60 + bcd(b[2]) + bcd(b[3] & 0x3F) / (25 if pal else 30)
    return t if pal else t * 1.001              # NTSC zählt 30 Bilder je Sekunde, gespielt werden 29,97


def _palette(b, o):
    """16 Farben der Untertitel aus der Programmkette (YCrCb) als „rrggbb“."""
    out = []
    for i in range(16):
        _, y, cr, cb = b[o + 0xA4 + 4 * i:o + 0xA8 + 4 * i]
        y, cr, cb = (y - 16) * 1.164, cr - 128, cb - 128
        rgb = (y + 1.596 * cr, y - 0.813 * cr - 0.391 * cb, y + 2.018 * cb)
        out.append("".join(f"{int(min(255, max(0, round(c)))):02x}" for c in rgb))
    return out


def titles(folder):
    """Alle Titel über MIN_TITLE: [dict(vts, duration, cells=[(erster, letzter Sektor, Dauer, Kapitelanfang)], audio, subs,
    palette, height)]"""
    out = []
    names = files(folder)
    for n in sorted(names):
        m = re.fullmatch(r"VTS_(\d\d)_0\.IFO", n)
        if not m:
            continue
        p, at, size = names[n]
        with open(p, "rb") as f:
            f.seek(at)
            b = f.read(size)
        if b[:12] != b"DVDVIDEO-VTS":
            continue
        try:
            u16, u32 = (lambda o: struct.unpack_from(">H", b, o)[0]), (lambda o: struct.unpack_from(">I", b, o)[0])
            tracks = []
            for i in range(min(8, u16(0x202))):
                a = b[0x204 + 8 * i:0x20C + 8 * i]
                lang = a[2:4].decode("ascii", "replace").lower() if (a[0] >> 2) & 3 == 1 else ""
                tracks.append(dict(i=i, kind=a[0] >> 5, lang=lang if lang.isalpha() else "", extra=a[5]))
            wide = (b[0x200] >> 2) & 3 == 3                 # 16:9: eigene Untertitel-Kennungen
            height = 576 if (b[0x200] >> 4) & 3 == 1 else 480
            stracks = []
            for i in range(min(32, u16(0x254))):
                a = b[0x256 + 6 * i:0x25C + 6 * i]
                lang = a[2:4].decode("ascii", "replace").lower() if a[0] & 3 == 1 else ""
                stracks.append(dict(i=i, lang=lang if lang.isalpha() else "", extra=a[5]))
            table = u32(0xCC) * SECTOR
            for k in range(u16(table)):
                o = table + u32(table + 12 + 8 * k)
                programs, count = b[o + 2], b[o + 3]
                pmap, cells = o + u16(o + 0xE6), o + u16(o + 0xE8)
                if not count:
                    continue
                starts = {b[pmap + j] for j in range(programs)}      # Zellen, mit denen ein Kapitel beginnt
                cs = []
                for j in range(count):
                    c = cells + 24 * j
                    if (b[c] >> 4) & 3 == 1 and b[c] >> 6 != 1:         # anderer Blickwinkel
                        continue
                    cs.append((u32(c + 8), u32(c + 20), _time(b[c + 4:c + 8]), j + 1 in starts))
                au = []
                for t in tracks:
                    w = u16(o + 0x0C + 2 * t["i"])
                    if w & 0x8000 and t["kind"] in AUDIO_ID:
                        au.append(dict(t, id=AUDIO_ID[t["kind"]] + ((w >> 8) & 7)))
                su = []
                for t in stracks:
                    w = u32(o + 0x1C + 4 * t["i"])
                    if w & 0x80000000:
                        sid = 0x20 + ((w >> (16 if wide else 24)) & 31)
                        if sid not in [x["id"] for x in su]:
                            su.append(dict(t, id=sid))
                dur = sum(c[2] for c in cs)
                same = any(x["vts"] == m.group(1) and [c[:2] for c in x["cells"]] == [c[:2] for c in cs] for x in out)
                if dur >= MIN_TITLE and not same:
                    out.append(dict(vts=m.group(1), duration=dur, cells=cs, audio=au, subs=su, palette=_palette(b, o),
                                    height=height))
        except (struct.error, IndexError):
            ff.dbg(f"[DVD] {n} ist beschädigt")
    return out


def films(ts):
    """Nummern der Titel (ab 0), die ein ganzer Film sein können. Mehrere heißt: Auf der DVD liegen vermutlich verschiedene Filme"""
    top = max((t["duration"] for t in ts), default=0)
    return [i for i, t in enumerate(ts) if t["duration"] >= max(2400.0, 0.75 * top)]


def _piece(path, no, part, secs):
    """(Anfang des ffmpeg-Befehls, Daten für die Eingabe, Titel) zu einer Stelle in Titel no, oder None. part: 0 bis 1"""
    root = BR.root(path)
    folder = None if root else video_ts(path)
    ts = BR.titles(root) if root else titles(folder) if folder else []
    if not 1 <= no <= len(ts):
        return None
    t = ts[no - 1]
    if root:
        at = part * max(0.0, t["duration"] - secs)
        for clip, a, b in t["items"]:
            if at < b - a or clip == t["items"][-1][0]:
                break
            at -= b - a
        return ["-ss", f"{max(0.0, min(at, b - a - secs)):.1f}", "-i", BR.source(root, clip)], None, t
    vobs, total = _Vobs(folder, t["vts"]), sum(c[1] - c[0] + 1 for c in t["cells"])
    n = max(2000, int(1.3 * secs * total / max(1.0, t["duration"])))
    want = int(part * max(0, total - n))
    for a, b, *_ in t["cells"]:
        if want <= b - a:
            break
        want -= b - a + 1
    a = min(a + want, b)
    return ["-f", "mpeg", "-i", "pipe:0"], b"".join(vobs.read(a, min(vobs.total - 1, a + n))), t


def still(path, no, part=0.25):
    """Ein Bild (JPEG) aus Titel no, nach einem Viertel der Länge, oder None"""
    x = _piece(path, no, part, 1.0)
    if x is None:
        return None
    p = subprocess.run([ff.FFMPEG, "-v", "error", *x[0], "-an", "-sn", "-vf", "yadif=deint=interlaced,scale='trunc(oh*dar/2)*2':180", "-frames:v", "1", "-q:v", "4", "-f", "image2pipe", "-c:v", "mjpeg", "pipe:1"],
                       **(dict(input=x[1]) if x[1] is not None else dict(stdin=subprocess.DEVNULL)), capture_output=True, check=False, timeout=30, **ff._POPEN_KW)
    return p.stdout or None


def clip(path, no, part=0.25, audio=0, secs=12.0):
    """Ein kurzes Stück (MP4) aus Titel no mit einer seiner Tonspuren, zum Ansehen vor dem Auslesen, oder None"""
    x = _piece(path, no, part, secs)
    if x is None:
        return None
    t = x[2]
    ear = [] if not 0 <= audio < len(t["audio"]) else ["-map", f"0:i:{t['audio'][audio]['id']:#x}?" if x[1] is not None else f"0:a:{audio}?"]
    p = subprocess.run([ff.FFMPEG, "-v", "error", *x[0], "-map", "0:V:0", *ear, "-sn", "-dn", "-t", f"{secs:.1f}", "-vf", "yadif=deint=interlaced,scale='trunc(oh*dar/2)*2':360,setsar=1,format=yuv420p", "-c:v", "libx264", "-preset", "veryfast", "-crf", "25",
                        "-c:a", "aac", "-b:a", "160k", "-ac", "2", "-movflags", "frag_keyframe+empty_moov", "-f", "mp4", "pipe:1"],
                       **(dict(input=x[1]) if x[1] is not None else dict(stdin=subprocess.DEVNULL)), capture_output=True, check=False, timeout=60, **ff._POPEN_KW)
    return p.stdout or None


def describe(path):
    """Titel zur Auswahl, in der Reihenfolge der DVD: [dict(no, duration, chapters, audio, subs, main)]"""
    if BR.root(path):
        return BR.describe(path)
    ts = titles(video_ts(path))
    top = max((t["duration"] for t in ts), default=0)
    many = films(ts)
    names = lambda xs: [TR.lang_name(x["lang"]) if x["lang"] in TR.BY_CODE else (x["lang"] or "unbekannt") for x in xs]
    first = next((i for i, t in enumerate(ts) if t["duration"] == top), 0)
    return [dict(no=i + 1, duration=t["duration"], chapters=sum(c[3] for c in t["cells"]), main=i == first, long=len(many) > 1 and i in many,
                 audio=[f"{n} ({AUDIO_NAME[a['kind']]})" + (", Kommentar" if a["extra"] in (3, 4) else "")
                        for n, a in zip(names(t["audio"]), t["audio"])], subs=names(t["subs"])) for i, t in enumerate(ts)]


class _Vobs:
    """Die VOB-Dateien eines Titelsatzes als ein durchgehender Bereich von Sektoren."""

    def __init__(self, folder, vts):
        self.parts, pos = [], 0             # (erster, letzter Sektor + 1, Datei, Beginn darin)
        for n, (p, at, size) in sorted(files(folder).items()):
            if not re.fullmatch(rf"VTS_{vts}_[1-9]\.VOB", n):
                continue
            k = size // SECTOR
            self.parts.append((pos, pos + k, p, at))
            pos += k
        self.total = pos

    def read(self, first, last):
        """Sektoren first..last (einschließlich) in Blöcken liefern."""
        for a, b, p, at in self.parts:
            lo, hi = max(first, a), min(last + 1, b)
            if hi <= lo:
                continue
            with open(p, "rb") as f:
                f.seek(at + (lo - a) * SECTOR)
                left = (hi - lo) * SECTOR
                while left:
                    x = f.read(min(1 << 20, left))
                    if not x:
                        raise DvdError("Die DVD-Dateien sind unvollständig.")
                    left -= len(x)
                    yield x


def _scrambled(vobs, cells):
    """Stichprobe: Sind die Bildpakete verschlüsselt (Kopierschutz)?"""
    bad = seen = 0
    for first, last, _, _ in cells:
        for k in range(40):
            s = first + (last - first) * k // 40
            x = next(iter(vobs.read(s, s)), b"")
            if len(x) == SECTOR and x[:4] == b"\0\0\1\xba" and x[14:17] == b"\0\0\1" and 0xE0 <= x[17] <= 0xEF:
                seen += 1
                bad += bool((x[20] >> 4) & 3)
    return seen > 0 and bad > seen * 0.05


def target(path):
    """Wohin die MKV geschrieben wird: neben den DVD-Ordner, benannt nach ihm. Bei einer eingelegten DVD oder einem
    schreibgeschützten Ort in den Filme-Ordner."""
    if BR.root(path):
        return BR.target(path)
    d = video_ts(path)
    if is_iso(d):
        d = os.path.splitext(d)[0]
    top = os.path.dirname(os.path.abspath(d)) if os.path.basename(d).upper() == "VIDEO_TS" else os.path.abspath(d)
    where, name = os.path.dirname(top), os.path.basename(top) or "DVD"
    if os.path.ismount(top) or not os.access(where, os.W_OK):
        home = os.path.expanduser("~")
        where = next((p for p in (os.path.join(home, n) for n in ("Movies", "Videos")) if os.path.isdir(p)), home)
    return os.path.join(where, name + ".mkv")


SUB_NAME = {5: "Hörgeschädigte", 6: "Hörgeschädigte", 7: "Hörgeschädigte", 9: "Forced", 13: "Kommentar", 14: "Kommentar",
            15: "Kommentar"}


def _pts(x):
    return ((x[0] >> 1) & 7) << 30 | x[1] << 22 | (x[2] >> 1) << 15 | x[3] << 7 | x[4] >> 1


def _subs(vobs, t, folder, skip=(), strays=True):
    """Untertitel als VobSub (.idx/.sub) herausschreiben: Dort stehen auch die Farben, die dem Datenstrom fehlen.
    Rückgabe: (idx-Datei, [Spuren mit Inhalt]). Zeiten zählen ab Filmbeginn und laufen über Abschnittsgrenzen weiter."""
    want = {s["id"]: s for s in t["subs"]}
    base = os.path.join(folder, "untertitel")
    marks, pos, shift, last, start = {k: [] for k in want}, 0, 0.0, None, 0.0
    # Filmbeginn wie bei ffmpeg: kleinster Zeitstempel von Bild und Ton am Anfang (das erste Bild im Strom ist oft
    # nicht das erste, das gezeigt wird)
    a, b, _, _ = t["cells"][0]
    head = b"".join(vobs.read(a, min(b, a + 1000)))
    begin = [_pts(head[o + 23:o + 28]) / 90000 for o in range(0, len(head), SECTOR)
             if head[o + 21] & 0x80 and (0xE0 <= head[o + 17] <= 0xEF or 0xC0 <= head[o + 17] <= 0xDF or
                                         (head[o + 17] == 0xBD and head[o + 23 + head[o + 22]] >= 0x80))]
    if not begin:
        return None, []
    begin = min(begin)
    with open(base + ".sub", "wb") as f:
        for first, end, dur, _ in t["cells"]:
            fresh = True
            for blk in vobs.read(first, end):
                for o in range(0, len(blk), SECTOR):
                    if ff.CANCEL.is_set():
                        raise ff.Cancelled()
                    kind = blk[o + 17]
                    if 0xE0 <= kind <= 0xEF and blk[o + 21] & 0x80 and fresh:
                        v = _pts(blk[o + 23:o + 28]) / 90000
                        if last is not None and abs(v + shift - (begin + start)) > 5:    # Uhr beginnt in diesem Abschnitt neu
                            shift = begin + start - v
                        last, fresh = v, False
                    if kind != 0xBD:
                        continue
                    n = blk[o + 22]
                    sid = blk[o + 23 + n]
                    if sid in skip or sid not in want and not strays:
                        continue
                    if sid not in want:
                        if not 0x20 <= sid <= 0x3F:
                            continue
                        want[sid], marks[sid] = dict(id=sid, lang=None, extra=0, unlisted=True), []         # steht nicht im Verzeichnis, läuft aber mit
                    if blk[o + 21] & 0x80:
                        ms = round((_pts(blk[o + 23:o + 28]) / 90000 + shift - begin) * 1000)
                        if ms >= 0 and (not marks[sid] or ms > marks[sid][-1][0]):
                            marks[sid].append((ms, pos))
                    f.write(blk[o:o + SECTOR])
                    pos += SECTOR
            start += dur
    found = [want[k] for k in want if marks[k] and (not want[k].get("unlisted") or len(marks[k]) >= 3)]         # einzelne Bilder sind Reste, keine Untertitel
    with open(base + ".idx", "w", encoding="ascii") as f:
        f.write(f"# VobSub index file, v7 (do not modify this line!)\nsize: 720x{t['height']}\n"
                f"palette: {', '.join(t['palette'])}\n")
        for n, s in enumerate(found):
            f.write(f"\nid: {s['lang'] or '--'}, index: {s['id'] - 0x20}\n")
            for ms, p in marks[s["id"]]:
                h, m, sec = ms // 3600000, ms // 60000 % 60, ms // 1000 % 60
                f.write(f"timestamp: {h:02d}:{m:02d}:{sec:02d}:{ms % 1000:03d}, filepos: {p:09x}\n")
    return base + ".idx", found


def _feed(proc, blocks, total, progress):
    done = 0
    try:
        for x in blocks:
            if ff.CANCEL.is_set():
                break
            proc.stdin.write(x)
            done += len(x)
            if progress:
                progress(min(1.0, done / total))
    except (BrokenPipeError, OSError):
        pass                        # ffmpeg hat genug gelesen oder abgebrochen – sein Rückgabewert entscheidet
    finally:
        try:
            proc.stdin.close()
        except OSError:
            pass


KEPT = "DUBSPLICE_OHNE"          # steht in der MKV, wenn Spuren weggelassen wurden
SMALL_NAME = " (Ton und kleines Bild)"


def kept_note(drop):
    """Kennzeichen für weggelassene Spuren, leer, wenn alle dabei sind"""
    return " ".join([*(f"a{i}" for i in sorted(drop["audio"])), *(f"s{i}" for i in sorted(drop["subs"])), *(["rest"] if drop.get("rest") else [])]) if drop else ""


def was_kept(path):
    p = subprocess.run([ff.FFPROBE, "-v", "error", "-show_entries", f"format_tags={KEPT}", "-of", "default=nk=1:nw=1", path], capture_output=True, text=True, encoding="utf-8", errors="replace", check=False, **ff._POPEN_KW)
    return p.stdout.strip()


def convert(path, log=lambda m: None, progress=None, out=None, title=None, drop=None):
    """Einen Titel auslesen (title: Nummer aus describe, sonst der längste). Rückgabe: Pfad der MKV. Eine schon
    vorhandene, passende MKV wird wiederverwendet. drop: dict(audio, subs: Nummern der Spuren, die wegbleiben, rest: auch nicht verzeichnete Untertitel, small: nur der Ton zählt, das Bild wird klein)"""
    ff.check_tools()
    if drop and drop.get("small"):
        out, say = out or target(path)[:-4] + SMALL_NAME + ".mkv", progress or (lambda f: None)
        if os.path.isfile(out):
            i = ff.probe(out)
            if SMA.is_small(i) and was_kept(out) == kept_note(drop) and any(abs(i["duration"] - t["duration"]) < 5 for t in describe(path)):
                log(f"Schon ausgelesen: {os.path.basename(out)}")
                return out
            raise DvdError(f"Es gibt schon eine andere Datei „{os.path.basename(out)}“. Bitte umbenennen oder verschieben.")
        whole = out[:-4] + " ganz.mkv"
        if os.path.exists(whole):
            raise DvdError(f"Es gibt schon eine andere Datei „{os.path.basename(whole)}“. Bitte umbenennen oder verschieben.")
        try:
            convert(path, log, lambda f: say(0.3 * f), whole, title, {k: x for k, x in drop.items() if k != "small"} if any(drop.get(k) for k in ("audio", "subs", "rest")) else None)
            log("Das Bild wird klein geschrieben …")
            return SMA.shrink(whole, out, lambda f: say(0.3 + 0.7 * f), [f"{KEPT}={kept_note(drop)}"] if kept_note(drop) else [])
        finally:
            if os.path.exists(whole):
                os.remove(whole)
    if BR.root(path):
        try:
            return BR.convert(path, log, progress, out, title, drop)
        except BR.BlurayError as e:
            raise DvdError(str(e)) from None
    folder = video_ts(path)
    if folder is None:
        raise DvdError("Hier ist keine DVD (Ordner VIDEO_TS mit IFO- und VOB-Dateien, oder ein Abbild davon).")
    ts = titles(folder)
    if not ts:
        raise DvdError("Auf dieser DVD wurde kein Film gefunden.")
    t = max(ts, key=lambda t: t["duration"])
    if not title and len(films(ts)) > 1:
        log(f"Achtung: Auf dieser DVD liegen {len(films(ts))} lange Filme (Titel {', '.join(str(i + 1) for i in films(ts))}). Genommen wird der längste. Ist das der falsche, wähle den Titel selbst.")
    if title:
        if not 1 <= title <= len(ts):
            raise DvdError(f"Titel {title} gibt es auf dieser DVD nicht (vorhanden: 1 bis {len(ts)}).")
        if ts[title - 1] is not t and out is None:
            out = target(path)[:-4] + f" Titel {title:02d}.mkv"
        t = ts[title - 1]
    what = "Hauptfilm" if t["duration"] == max(x["duration"] for x in ts) else f"Titel {title}"
    vobs = _Vobs(folder, t["vts"])
    if not t["cells"] or max(c[1] for c in t["cells"]) >= vobs.total:
        raise DvdError("Die DVD-Dateien sind unvollständig – es fehlen VOB-Dateien des Hauptfilms.")
    if _scrambled(vobs, t["cells"]):
        raise DvdError("Diese DVD ist kopiergeschützt. DubSplice kann nur ungeschützte DVDs lesen.")
    size = sum(c[1] - c[0] + 1 for c in t["cells"]) * SECTOR
    out = out or target(path)
    newest = max(os.path.getmtime(x[2]) for x in vobs.parts)
    if os.path.isfile(out):
        try:
            same = abs(ff.probe(out)["duration"] - t["duration"]) < 5 and os.path.getmtime(out) >= newest and was_kept(out) == kept_note(drop)
        except Exception:      # noqa: BLE001 – unlesbar, z. B. von einem Abbruch
            same = False
        if same:
            log(f"DVD ist schon ausgelesen: {os.path.basename(out)}")
            return out
        raise DvdError(f"Es gibt schon eine andere Datei „{os.path.basename(out)}“ neben der DVD. Bitte umbenennen oder "
                       "verschieben.")
    if shutil.disk_usage(os.path.dirname(out)).free < size * 1.05:
        raise DvdError(f"Zu wenig freier Speicher: Für die DVD werden {size / 1e9:.1f} GB gebraucht.")
    log(f"DVD: {what} {ff.fmt_time(t['duration'], ms=False)}, {sum(c[3] for c in t['cells'])} Kapitel, "
        f"{len(t['audio'])} Tonspur(en), {len(t['subs'])} Untertitel – wird verlustfrei ausgelesen …")
    # Welche der angegebenen Tonspuren gibt es wirklich?
    head = ff.popen([ff.FFPROBE, "-v", "error", "-f", "mpeg", "-probesize", "80M", "-analyzeduration", "80M",
                             "-show_entries", "stream=id,codec_type", "-of", "csv=p=0", "pipe:0"], stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, **ff._POPEN_KW)
    def first_mb(n=100):
        k = 0
        for a, b, _, _ in t["cells"]:
            for x in vobs.read(a, b):
                yield x
                k += 1
                if k >= n:
                    return
    th = threading.Thread(target=_feed, args=(head, first_mb(), 1, None), daemon=True)
    th.start()
    ids = {int(x, 16) for x in re.findall(r"0x[0-9a-fA-F]+", head.stdout.read().decode("ascii", "replace"))}
    head.wait()
    th.join()
    if ff.CANCEL.is_set():
        raise ff.Cancelled()
    drop = drop or dict(audio=(), subs=())
    audio = [a for i, a in enumerate(t["audio"]) if a["id"] in ids and i not in drop["audio"]]
    if not audio:
        raise DvdError("Auf der DVD wurde keine lesbare Tonspur gefunden.")
    tmp = out + ".teil"
    with tempfile.TemporaryDirectory(prefix="dubsplice_dvd_") as td:
        meta = os.path.join(td, "kapitel.txt")
        marks, pos = [], 0.0
        for _, _, dur, start in t["cells"]:
            if start:
                marks.append(pos)
            pos += dur
        if len(marks) > 1 and pos - marks[-1] < 3:      # letzte Zelle ist oft nur eine Sekunde Schwarzbild
            marks.pop()
        with open(meta, "w", encoding="utf-8") as f:
            f.write(";FFMETADATA1\n")
            for i, a in enumerate(marks):
                b = marks[i + 1] if i + 1 < len(marks) else pos
                f.write(f"[CHAPTER]\nTIMEBASE=1/1000\nSTART={int(a * 1000)}\nEND={int(b * 1000)}\ntitle=Kapitel {i + 1}\n")
        # Untertitel erscheinen oft erst nach vielen Minuten – ihre Spuren stehen deshalb in einer eigenen kleinen Datei
        sub_file, found = _subs(vobs, dict(t, subs=[s for i, s in enumerate(t["subs"]) if i not in drop["subs"]]), td, {s["id"] for i, s in enumerate(t["subs"]) if i in drop["subs"]}, not drop.get("rest"))
        extra = [s for s in found if s.get("unlisted")]
        if extra:
            log(f"{len(extra)} Untertitelspur(en) stehen nicht im Verzeichnis der DVD, laufen aber im Film mit. Sie werden übernommen, ihre Sprache ist nicht angegeben.")
        cmd = [ff.FFMPEG, "-v", "error", "-y", "-fflags", "+genpts", "-f", "mpeg", "-probesize", "80M", "-analyzeduration",
               "80M", "-i", "pipe:0", "-i", meta] + (["-i", sub_file] if found else []) + ["-map", "0:v:0"]
        for a in audio:
            cmd += ["-map", f"0:i:{a['id']:#x}"]
        for i in range(len(found)):
            cmd += ["-map", f"2:s:{i}"]
        cmd += ["-c", "copy", "-map_chapters", "1"]
        for i, s in enumerate(found):
            cmd += [f"-metadata:s:s:{i}", f"language={ISO3.get(s['lang'], 'und')}", f"-disposition:s:{i}", "0"]
            if s["extra"] in SUB_NAME:
                cmd += [f"-metadata:s:s:{i}", f"title={SUB_NAME[s['extra']]}"]
        for i, a in enumerate(audio):
            if a["kind"] == 4:
                cmd += [f"-c:a:{i}", "flac"]               # DVD-PCM gibt es im MKV nicht
            if a["lang"]:
                cmd += [f"-metadata:s:a:{i}", f"language={ISO3.get(a['lang'], 'und')}"]
            if a["extra"] in (3, 4):
                cmd += [f"-metadata:s:a:{i}", "title=Kommentar"]
        cmd += ["-metadata", "SOURCE_MEDIUM=DVD", *(["-metadata", f"{KEPT}={kept_note(drop)}"] if kept_note(drop) else []), "-f", "matroska", tmp]
        ff.dbg(f"[DVD] {ff.cmd_str(cmd)}")
        p = ff.popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, **ff._POPEN_KW)
        err = []
        te = threading.Thread(target=lambda: err.append(p.stderr.read().decode("utf-8", "replace")), daemon=True)
        te.start()
        try:
            _feed(p, (x for a, b, _, _ in t["cells"] for x in vobs.read(a, b)), size, progress)
            p.wait()
            te.join()
            if ff.CANCEL.is_set():
                raise ff.Cancelled()
            if p.returncode != 0:
                raise DvdError("Die DVD konnte nicht ausgelesen werden:\n" + "".join(err)[-1500:])
            got = ff.probe(tmp)["duration"]
            if abs(got - t["duration"]) > max(5.0, t["duration"] * 0.01):
                raise DvdError(f"Die ausgelesene DVD ist {ff.fmt_time(got, ms=False)} statt "
                               f"{ff.fmt_time(t['duration'], ms=False)} lang – die DVD-Dateien sind vermutlich beschädigt.")
            os.replace(tmp, out)
        finally:
            if p.poll() is None:
                ff.kill(p)
                p.wait()
            if os.path.exists(tmp):
                os.remove(tmp)
    log(f"DVD ausgelesen: {out}")
    return out


def is_dvd(path):
    """DVD- oder Blu-ray-Ordner, Abbild (ISO) davon oder IFO-Datei. Eine einzelne VOB-Datei bleibt eine normale Videodatei."""
    return bool(path) and (os.path.isdir(path) or is_iso(path) or path.lower().endswith(".ifo")) and (video_ts(path) is not None or BR.root(path) is not None)


def resolve(path, log=lambda m: None, progress=None, title=None):
    """Pfad unverändert zurückgeben – oder, wenn es ein DVD-Ordner ist, die daraus ausgelesene MKV."""
    return convert(path, log, progress, title=title) if is_dvd(path) else path
