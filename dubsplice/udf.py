"""Dateien in einem Abbild (ISO) mit UDF finden, dem Dateisystem der Blu-rays. Gelesen wird direkt, das Abbild muss nicht eingehängt werden."""
import functools
import os
import re
import struct

SECTOR = 2048
DEEP = 8                # so tief liegen Ordner höchstens


def _cut(f, at, n):
    f.seek(at)
    return f.read(n)


def _u(fmt, b, o):
    return struct.unpack_from("<" + fmt, b, o)[0]


class _Volume:
    def __init__(self, f, size):
        self.f, self.parts, self.maps, self.meta = f, {}, [], {}
        for s in (256, size // SECTOR - 1, size // SECTOR - 257):       # hier steht der Anker, einer davon genügt
            b = _cut(f, s * SECTOR, SECTOR) if s > 0 else b""
            if len(b) == SECTOR and _u("H", b, 0) == 2 and _u("I", b, 12) == s:
                break
        else:
            raise ValueError("UDF")
        n, at, logical = _u("I", b, 16), _u("I", b, 20), None
        for k in range(min(n // SECTOR, 64)):
            d = _cut(f, (at + k) * SECTOR, SECTOR)
            tag = _u("H", d, 0)
            if tag == 5:
                self.parts[_u("H", d, 22)] = _u("I", d, 188)
            elif tag == 6:
                logical = d
            elif tag == 8:
                break
        if logical is None or _u("I", logical, 212) != SECTOR:
            raise ValueError("UDF")
        o = 440
        for _ in range(_u("I", logical, 268)):
            kind, size_ = logical[o], logical[o + 1]
            m = logical[o:o + size_]
            self.maps.append(dict(part=_u("H", m, 4)) if kind == 1 else dict(part=_u("H", m, 38), meta=_u("I", m, 40), copy=_u("I", m, 44)) if b"Metadata" in m[4:36] else dict(part=_u("H", m, 38)))
            o += size_
        for i, m in enumerate(self.maps):                   # Verzeichnisse liegen ab UDF 2.50 in einer eigenen Datei, davon gibt es eine Kopie
            for at in (m.get("meta"), m.get("copy")):
                if at is None or i in self.meta:
                    continue
                try:
                    self.meta[i] = self.extents(self.parts[m["part"]] + at, None, m["part"])[1]
                except (ValueError, struct.error, KeyError):
                    continue
        self.root = (_u("I", logical, 252), _u("H", logical, 256))

    def sector(self, block, ref):
        """Sektor im Abbild zu einem Block im Bereich ref"""
        if ref in self.meta:
            at = block * SECTOR
            for a, n in self.meta[ref]:
                if at < n:
                    return (a + at) // SECTOR
                at -= n
            raise ValueError("UDF")
        return self.parts[self.maps[ref]["part"]] + block

    def extents(self, sector, ref, part=None):
        """(Art, [(Beginn, Länge) in Byte]) zu einem Dateieintrag"""
        b = _cut(self.f, sector * SECTOR, SECTOR)
        tag = _u("H", b, 0)
        if tag not in (261, 266):
            raise ValueError("UDF")
        kind, how, size = b[27], _u("H", b, 34) & 7, _u("Q", b, 56)
        o = 176 if tag == 261 else 216
        a, n = o + _u("I", b, o - 8), _u("I", b, o - 4)
        if how == 3:
            return kind, [(sector * SECTOR + a, min(n, size))] if size else []      # kleine Dateien stehen im Eintrag selbst
        step, out, left, todo = 8 if how == 0 else 16, [], size, b[a:a + n]
        for _ in range(4096):
            more = None
            for k in range(0, len(todo) - step + 1, step):
                n, pos = _u("I", todo, k), _u("I", todo, k + 4)
                form, n = n >> 30, n & 0x3FFFFFFF
                if not n or left <= 0:
                    break
                at = (self.parts[part] + pos if part is not None else self.sector(pos, _u("H", todo, k + 8) if how == 1 else ref))
                if form == 3:                               # die Liste geht anderswo weiter
                    more = _cut(self.f, at * SECTOR, n)
                    break
                if form:
                    raise ValueError("UDF")
                n = min(n, left)
                if out and sum(out[-1]) == at * SECTOR:
                    out[-1] = (out[-1][0], out[-1][1] + n)
                else:
                    out.append((at * SECTOR, n))
                left -= n
            if more is None:
                break
            todo = more[24:24 + _u("I", more, 20)]
        if left > 0:
            raise ValueError("UDF")
        return kind, out

    def folder(self, sector, ref):
        """(Name, Ordner?, Sektor des Eintrags, Bereich) je Eintrag eines Ordners"""
        kind, ext = self.extents(sector, ref)
        if kind != 4:
            raise ValueError("UDF")
        b = b"".join(_cut(self.f, a, n) for a, n in ext)
        o = 0
        while o + 38 <= len(b) and _u("H", b, o) == 257:
            flags, n, more = b[o + 18], b[o + 19], _u("H", b, o + 36)
            raw = b[o + 38 + more:o + 38 + more + n]
            if n > 1 and not flags & 12:                    # gelöscht oder „darüber“
                where = _u("H", b, o + 28)
                yield raw[1:].decode("utf-16-be" if raw[0] in (16, 255) else "latin-1", "replace"), bool(flags & 2), self.sector(_u("I", b, o + 24), where), where
            o += (38 + more + n + 3) // 4 * 4


@functools.lru_cache(64)
def _files(path, size, mtime, top):
    out = {}
    try:
        with open(path, "rb") as f:
            v = _Volume(f, size)
            b = _cut(f, v.sector(*v.root) * SECTOR, SECTOR)
            if _u("H", b, 0) != 256:
                return {}
            todo = [("", v.sector(_u("I", b, 404), _u("H", b, 408)), _u("H", b, 408), 0)]
            while todo:
                at, sector, ref, deep = todo.pop()
                try:
                    found = list(v.folder(sector, ref))
                except (ValueError, struct.error, IndexError, KeyError):        # ein defekter Ordner hält die anderen nicht auf
                    continue
                for name, is_dir, s, r in found:
                    p = at + name.upper()
                    if is_dir:
                        if deep < DEEP and (deep or p == top):
                            todo.append((p + "/", s, r, deep + 1))
                        continue
                    if not deep:
                        continue
                    try:
                        ext = v.extents(s, r)[1]
                    except ValueError:
                        continue
                    if all(a + n <= size for a, n in ext):
                        out[p] = ext
    except (OSError, ValueError, struct.error, IndexError, KeyError):
        return {}
    return out


def files(path, top="BDMV"):
    """{„BDMV/STREAM/00001.M2TS“: [(Beginn, Länge) in Byte]} eines Abbilds, Namen groß geschrieben. Leer, wenn es kein lesbares UDF ist"""
    s = os.stat(path)
    return _files(path, s.st_size, s.st_mtime_ns, top)


def read(path, ext, at=0, n=None):
    """Bytes einer Datei im Abbild"""
    out, n = [], sum(k for _, k in ext) - at if n is None else n
    with open(path, "rb") as f:
        for a, k in ext:
            if at >= k:
                at -= k
                continue
            if n <= 0:
                break
            b = _cut(f, a + at, min(n, k - at))
            out.append(b)
            n, at = n - len(b), 0
    return b"".join(out)


def url(path, ext):
    """Eingabe für ffmpeg: nur dieser Abschnitt des Abbilds"""
    parts = [f"subfile,,start,{a},end,{a + n},,:{os.path.abspath(path)}" for a, n in ext]
    return parts[0] if len(parts) == 1 else "concat:" + "|".join(parts)


def plain(source):
    """Die Datei hinter einer solchen Eingabe"""
    m = re.match(r"(?:concat:)?subfile,,start,\d+,end,\d+,,:([^|]+)", source)
    return m[1] if m else source
