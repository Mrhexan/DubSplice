"""Namen, Sprachen und Kennzeichen der Spuren direkt im Kopf einer MKV ändern, ohne den Film neu zu schreiben.

Bild und Ton werden dabei nicht angefasst. Der Kopf wird neu gepackt, die freien Stellen darin wandern ans Ende und machen Platz. Reicht das nicht oder ist
etwas ungewöhnlich, kommt NoRoom, und der Aufrufer schreibt die Datei wie bisher neu. Der alte Kopf liegt so lange daneben, bis die Nachprüfung stimmt."""
import os
import struct
import zlib

from . import ff, translate as TR

SEGMENT, SEEKHEAD, TRACKS, CLUSTER, VOID, CRC = b"\x18\x53\x80\x67", b"\x11\x4d\x9b\x74", b"\x16\x54\xae\x6b", b"\x1f\x43\xb6\x75", b"\xec", b"\xbf"
ENTRY, KIND, SEEK, SEEK_ID, SEEK_POS = b"\xae", b"\x83", b"\x4d\xbb", b"\x53\xab", b"\x53\xac"
NAME, LANG, LANG2 = b"\x53\x6e", b"\x22\xb5\x9c", b"\x22\xb5\x9d"
FLAGS = {"default": b"\x88", "forced": b"\x55\xaa", "hearing_impaired": b"\x55\xab", "visual_impaired": b"\x55\xac", "original": b"\x55\xae", "comment": b"\x55\xaf"}
KINDS = {1: "video", 2: "audio", 17: "sub"}
MOST = 4 << 20          # Bytes: so viel Kopf wird höchstens umgepackt
KEPT = ".dubsplice-kopf"


class NoRoom(ValueError):
    """Hier geht es nur mit einer neu geschriebenen Datei"""


def _width(first):
    if not first:
        raise NoRoom("Der Kopf der Datei ist ungewöhnlich aufgebaut.")
    return 9 - first.bit_length()


def _element(b, i):
    """(Kennung, Beginn des Inhalts, Ende). Ende None: Länge offen"""
    try:
        n = _width(b[i])
        m = _width(b[i + n])
        size = int.from_bytes(b[i + n:i + n + m], "big") & ((1 << 7 * m) - 1)
    except IndexError:
        raise NoRoom("Der Kopf der Datei ist größer als erwartet.") from None
    at = i + n + m
    return bytes(b[i:i + n]), at, None if size == (1 << 7 * m) - 1 else at + size


def _inside(b, i, end):
    """[(Kennung, Beginn, Beginn des Inhalts, Ende)]"""
    out = []
    while i < end:
        k, at, to = _element(b, i)
        if to is None or to > end:
            raise NoRoom("Der Kopf der Datei ist ungewöhnlich aufgebaut.")
        out.append((k, i, at, to))
        i = to
    return out


def _pack(kind, body, width=0):
    n = len(body)
    w = max(width, next(w for w in range(1, 9) if n < (1 << 7 * w) - 1))
    return kind + (n | 1 << 7 * w).to_bytes(w, "big") + body


def _void(n):
    """Füllstück mit genau n Bytes"""
    if not n:
        return b""
    return _pack(VOID, bytes(n - 2)) if n < 120 else _pack(VOID, bytes(n - 9), 8)


def _entry(b, at, to, want):
    """Ein Spureintrag mit neuen Angaben"""
    gone = {NAME, LANG, LANG2, CRC, *FLAGS.values()}
    body = b"".join(bytes(b[i:z]) for k, i, _, z in _inside(b, at, to) if k not in gone)
    body += _pack(LANG, TR.iso3(want["lang"]).encode() if want["lang"] != "und" else b"und")
    if want["name"]:
        body += _pack(NAME, want["name"].encode("utf-8"))
    on = set(want["flags"])
    for f, k in FLAGS.items():
        if f in on or f == "default":               # „Standard“ gilt ohne Angabe als gesetzt
            body += _pack(k, b"\x01" if f in on else b"\x00")
    return _pack(ENTRY, body)


def _seek(body, moved):
    """Inhaltsverzeichnis mit den neuen Plätzen. Jede Zahl behält ihre Länge"""
    out = bytearray()
    for k, i, at, to in _inside(body, 0, len(body)):
        if k == CRC:
            continue
        piece = bytearray(body[i:to])
        if k == SEEK:
            for q, _, u, v in _inside(body, at, to):
                if q == SEEK_ID and bytes(body[u:v]) == SEEKHEAD:
                    raise NoRoom("Die Datei hat ein zweites Inhaltsverzeichnis.")
                pos = int.from_bytes(body[u:v], "big")
                if q == SEEK_POS and pos in moved:
                    if moved[pos] >= 1 << 8 * (v - u):
                        raise NoRoom("Im Kopf der Datei ist zu wenig Platz.")
                    piece[u - i:v - i] = moved[pos].to_bytes(v - u, "big")
        out += piece
    return _pack(CRC, struct.pack("<I", zlib.crc32(out))) + out if _inside(body, 0, len(body))[0][0] == CRC else bytes(out)


def _rebuilt(path, wanted):
    """(Stelle in der Datei, alte Bytes, neue Bytes)"""
    with open(path, "rb") as f:
        b = f.read(MOST)
    k, _, to = _element(b, 0)
    if k != b"\x1a\x45\xdf\xa3" or to is None:
        raise NoRoom("Das ist keine MKV.")
    k, base, _ = _element(b, to)
    if k != SEGMENT:
        raise NoRoom("Der Kopf der Datei ist ungewöhnlich aufgebaut.")
    parts, i = [], base
    while i < len(b) - 12:
        k, at, z = _element(b, i)
        if k == CLUSTER or z is None or z > len(b):
            break
        parts.append((k, i, at, z))
        i = z
    ids = [p[0] for p in parts]
    if ids.count(TRACKS) != 1 or ids.count(SEEKHEAD) != 1 or ids[0] != SEEKHEAD:
        raise NoRoom("Der Kopf der Datei ist ungewöhnlich aufgebaut.")
    t = ids.index(TRACKS)
    _, _, at, to = parts[t]
    count, body = {}, b""
    for k, i, u, v in _inside(b, at, to):
        if k != ENTRY:
            body += b"" if k in (CRC, VOID) else bytes(b[i:v])
            continue
        what = next((int.from_bytes(b[x:y], "big") for q, _, x, y in _inside(b, u, v) if q == KIND), 0)
        name = KINDS.get(what, "?")
        n = count[name] = count.get(name, -1) + 1
        body += _entry(b, u, v, wanted[name, n]) if (name, n) in wanted else bytes(b[i:v])
    if {k: n + 1 for k, n in count.items() if k != "video"} != {k: sum(x[0] == k for x in wanted) for k in {x[0] for x in wanted}}:
        raise NoRoom("Die Spuren im Kopf passen nicht zum Plan.")
    for last in range(t, len(parts)):                       # so wenig umpacken wie möglich
        block = parts[:last + 1]
        start, end = block[0][1], block[-1][3]
        for width in range(1, 9):
            new = [(k, i, _pack(TRACKS, body, width) if k == TRACKS else bytes(b[i:z])) for k, i, _, z in block if k != VOID]
            rest = end - start - sum(len(x) for *_, x in new)
            if rest >= 0 and rest != 1:
                break
        else:
            continue
        moved, here = {}, start
        for _, i, x in new:
            moved[i - base] = here - base
            here += len(x)
        _, at, to = _element(new[0][2], 0)
        head = _pack(SEEKHEAD, _seek(new[0][2][at:to], moved), at - len(SEEKHEAD))
        if len(head) != len(new[0][2]):
            raise NoRoom("Der Kopf der Datei ist ungewöhnlich aufgebaut.")
        out = head + b"".join(x for *_, x in new[1:]) + _void(rest)
        if len(out) != end - start:
            raise NoRoom("Im Kopf der Datei ist zu wenig Platz.")
        return start, bytes(b[start:end]), out
    raise NoRoom("Im Kopf der Datei ist zu wenig Platz.")


def _put(path, at, data):
    with open(path, "r+b") as f:
        f.seek(at)
        f.write(data)
        f.flush()
        os.fsync(f.fileno())


def _sample(path, dur):
    """Prüfsummen der ersten Pakete und einiger aus der Mitte"""
    out = []
    for t in (0, dur / 2):
        r = ff.run([ff.FFMPEG, "-v", "error", "-nostdin", *(["-ss", f"{t:.1f}"] if t else []), "-i", path, "-map", "0:V", "-map", "0:a?", "-map", "0:s?", "-c", "copy", "-t", "2", "-f", "framecrc", "-"])
        out.append([x for x in r.stdout.splitlines() if not x.startswith("#")])
    return out


def _fits(path, wanted):
    """Steht jetzt in der Datei, was gewünscht war?"""
    info = ff.probe(path)
    for (kind, n), w in wanted.items():
        x = info["audio" if kind == "audio" else "subs"][n]
        if x["title"] != w["name"] or (TR.lang_from_tag(x["lang"]) or "und") != w["lang"] or {f for f in x["flags"] if f in FLAGS} != set(w["flags"]):
            return False
    return True


def restore(path):
    """Alten Kopf zurückschreiben, falls eine Änderung unterbrochen wurde. -> gab es etwas zu tun?"""
    try:
        with open(path + KEPT, "rb") as f:
            at, old = int.from_bytes(f.read(8), "big"), f.read()
    except OSError:
        return False
    if old:
        _put(path, at, old)
    os.remove(path + KEPT)
    return True


def change(path, wanted):
    """wanted: {("audio" oder "sub", Nummer): dict(name, lang, flags=[...])}, für jede Ton- und Untertitelspur. Ändert die Datei selbst"""
    restore(path)
    at, old, new = _rebuilt(path, wanted)
    dur = ff.probe(path)["duration"]
    before = _sample(path, dur)
    with open(path + KEPT + ".neu", "wb") as f:
        f.write(at.to_bytes(8, "big") + old)
        f.flush()
        os.fsync(f.fileno())
    os.replace(path + KEPT + ".neu", path + KEPT)
    good = False
    try:
        _put(path, at, new)
        good = _fits(path, wanted) and _sample(path, dur) == before
    finally:
        if good:
            os.remove(path + KEPT)
        else:
            restore(path)
    if not good:
        raise NoRoom("Die Nachprüfung stimmte nicht, der alte Kopf ist wieder da.")
