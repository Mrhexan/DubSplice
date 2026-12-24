"""DVD-Ordner (VIDEO_TS) verlustfrei in eine MKV auslesen: Hauptfilm, alle Tonspuren, Kapitel.

Die Struktur steht in den IFO-Dateien. Gelesen werden genau die Abschnitte („Zellen“) des längsten Titels, in der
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

from . import ff

SECTOR = 2048
MIN_TITLE = 60.0        # s: kürzere Titel sind Menüs und Vorspänne
AUDIO_ID = {0: 0x80, 2: 0x1C0, 3: 0x1C0, 4: 0xA0, 6: 0x88}      # Tonart in der IFO -> Kennung im Datenstrom
AUDIO_NAME = {0: "AC3", 2: "MPEG", 3: "MPEG", 4: "PCM", 6: "DTS"}
ISO3 = {"de": "ger", "en": "eng", "fr": "fre", "es": "spa", "it": "ita", "nl": "dut", "pt": "por", "sv": "swe", "da": "dan",
        "no": "nor", "fi": "fin", "pl": "pol", "cs": "cze", "hu": "hun", "ru": "rus", "ja": "jpn", "zh": "chi", "ko": "kor",
        "tr": "tur", "el": "gre", "ar": "ara", "ro": "rum", "bg": "bul", "uk": "ukr", "sk": "slo"}


class DvdError(RuntimeError):
    """Fehler, dessen Text der Benutzer sehen soll."""


def video_ts(path):
    """VIDEO_TS-Ordner zu einem DVD-Ordner, dem VIDEO_TS-Ordner selbst oder einer Datei darin – sonst None."""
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
    fps = 25.0 if b[3] >> 6 == 1 else 30000 / 1001
    return bcd(b[0]) * 3600 + bcd(b[1]) * 60 + bcd(b[2]) + bcd(b[3] & 0x3F) / fps


def titles(folder):
    """Alle Titel über MIN_TITLE: [dict(vts, duration, cells=[(erster, letzter Sektor, Dauer, Kapitelanfang)], audio)]"""
    out = []
    names = {n.upper(): n for n in _ls(folder)}
    for n in sorted(names):
        m = re.fullmatch(r"VTS_(\d\d)_0\.IFO", n)
        if not m:
            continue
        with open(os.path.join(folder, names[n]), "rb") as f:
            b = f.read()
        if b[:12] != b"DVDVIDEO-VTS":
            continue
        try:
            u16, u32 = (lambda o: struct.unpack_from(">H", b, o)[0]), (lambda o: struct.unpack_from(">I", b, o)[0])
            tracks = []
            for i in range(min(8, u16(0x202))):
                a = b[0x204 + 8 * i:0x20C + 8 * i]
                lang = a[2:4].decode("ascii", "replace").lower() if (a[0] >> 2) & 3 == 1 else ""
                tracks.append(dict(i=i, kind=a[0] >> 5, lang=lang if lang.isalpha() else "", extra=a[5]))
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
                dur = sum(c[2] for c in cs)
                if dur >= MIN_TITLE:
                    out.append(dict(vts=m.group(1), duration=dur, cells=cs, audio=au))
        except (struct.error, IndexError):
            ff.dbg(f"[DVD] {n} ist beschädigt")
    return out


class _Vobs:
    """Die VOB-Dateien eines Titelsatzes als ein durchgehender Bereich von Sektoren."""

    def __init__(self, folder, vts):
        names = sorted((n for n in _ls(folder) if re.fullmatch(rf"(?i)VTS_{vts}_[1-9]\.VOB", n)), key=str.upper)
        self.parts, pos = [], 0
        for n in names:
            p = os.path.join(folder, n)
            k = os.path.getsize(p) // SECTOR
            self.parts.append((pos, pos + k, p))
            pos += k
        self.total = pos

    def read(self, first, last):
        """Sektoren first..last (einschließlich) in Blöcken liefern."""
        for a, b, p in self.parts:
            lo, hi = max(first, a), min(last + 1, b)
            if hi <= lo:
                continue
            with open(p, "rb") as f:
                f.seek((lo - a) * SECTOR)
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
    d = video_ts(path)
    top = os.path.dirname(os.path.abspath(d)) if os.path.basename(d).upper() == "VIDEO_TS" else os.path.abspath(d)
    where, name = os.path.dirname(top), os.path.basename(top) or "DVD"
    if os.path.ismount(top) or not os.access(where, os.W_OK):
        home = os.path.expanduser("~")
        where = next((p for p in (os.path.join(home, n) for n in ("Movies", "Videos")) if os.path.isdir(p)), home)
    return os.path.join(where, name + ".mkv")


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


def convert(path, log=lambda m: None, progress=None, out=None):
    """Hauptfilm auslesen. Rückgabe: Pfad der MKV. Eine schon vorhandene, passende MKV wird wiederverwendet."""
    ff.check_tools()
    folder = video_ts(path)
    if folder is None:
        raise DvdError("In diesem Ordner ist keine DVD (Ordner VIDEO_TS mit IFO- und VOB-Dateien).")
    ts = titles(folder)
    if not ts:
        raise DvdError("Auf dieser DVD wurde kein Film gefunden.")
    t = max(ts, key=lambda t: t["duration"])
    vobs = _Vobs(folder, t["vts"])
    if not t["cells"] or max(c[1] for c in t["cells"]) >= vobs.total:
        raise DvdError("Die DVD-Dateien sind unvollständig – es fehlen VOB-Dateien des Hauptfilms.")
    if _scrambled(vobs, t["cells"]):
        raise DvdError("Diese DVD ist kopiergeschützt. DubSync kann nur ungeschützte DVD-Ordner lesen.")
    size = sum(c[1] - c[0] + 1 for c in t["cells"]) * SECTOR
    out = out or target(path)
    newest = max(os.path.getmtime(p) for _, _, p in vobs.parts)
    if os.path.isfile(out):
        try:
            same = abs(ff.probe(out)["duration"] - t["duration"]) < 5 and os.path.getmtime(out) >= newest
        except Exception:      # noqa: BLE001 – unlesbar, z. B. von einem Abbruch
            same = False
        if same:
            log(f"DVD ist schon ausgelesen: {os.path.basename(out)}")
            return out
        raise DvdError(f"Es gibt schon eine andere Datei „{os.path.basename(out)}“ neben der DVD. Bitte umbenennen oder "
                       "verschieben.")
    if shutil.disk_usage(os.path.dirname(out)).free < size * 1.05:
        raise DvdError(f"Zu wenig freier Speicher: Für die DVD werden {size / 1e9:.1f} GB gebraucht.")
    log(f"DVD: Hauptfilm {ff.fmt_time(t['duration'], ms=False)}, {sum(c[3] for c in t['cells'])} Kapitel, "
        f"{len(t['audio'])} Tonspur(en) – wird verlustfrei ausgelesen …")
    # Welche der angegebenen Tonspuren gibt es wirklich?
    head = subprocess.Popen([ff.FFPROBE, "-v", "error", "-f", "mpeg", "-probesize", "80M", "-analyzeduration", "80M",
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
    audio = [a for a in t["audio"] if a["id"] in ids]
    if not audio:
        raise DvdError("Auf der DVD wurde keine lesbare Tonspur gefunden.")
    tmp = out + ".teil"
    with tempfile.TemporaryDirectory(prefix="dubsync_dvd_") as td:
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
        cmd = [ff.FFMPEG, "-v", "error", "-y", "-fflags", "+genpts", "-f", "mpeg", "-probesize", "80M", "-analyzeduration",
               "80M", "-i", "pipe:0", "-i", meta, "-map", "0:v:0"]
        for a in audio:
            cmd += ["-map", f"0:i:{a['id']:#x}"]
        cmd += ["-c", "copy", "-map_chapters", "1"]
        for i, a in enumerate(audio):
            if a["kind"] == 4:
                cmd += [f"-c:a:{i}", "flac"]               # DVD-PCM gibt es im MKV nicht
            if a["lang"]:
                cmd += [f"-metadata:s:a:{i}", f"language={ISO3.get(a['lang'], 'und')}"]
            if a["extra"] in (3, 4):
                cmd += [f"-metadata:s:a:{i}", "title=Kommentar"]
        cmd += ["-f", "matroska", tmp]
        ff.dbg(f"[DVD] {ff.cmd_str(cmd)}")
        p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, **ff._POPEN_KW)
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
                p.kill()
                p.wait()
            if os.path.exists(tmp):
                os.remove(tmp)
    log(f"DVD ausgelesen: {out}")
    return out


def is_dvd(path):
    """DVD-Ordner oder IFO-Datei. Eine einzelne VOB-Datei bleibt eine normale Videodatei."""
    return bool(path) and (os.path.isdir(path) or path.lower().endswith(".ifo")) and video_ts(path) is not None


def resolve(path, log=lambda m: None, progress=None):
    """Pfad unverändert zurückgeben – oder, wenn es ein DVD-Ordner ist, die daraus ausgelesene MKV."""
    return convert(path, log, progress) if is_dvd(path) else path
