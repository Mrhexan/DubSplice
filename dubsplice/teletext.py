"""Untertitel aus dem Videotext einer TV-Aufnahme lesen (bei deutschen Sendern meist Seite 150, 149 oder 777).

ffmpeg kann das nur mit einer Zusatzbibliothek, die den meisten Fassungen fehlt. Gebraucht wird wenig: die Pakete der Videotext-Spur aus dem Sendestrom, darin
die Seiten mit dem Kennzeichen für Untertitel, und wann sie erscheinen und verschwinden."""
import collections
import os

import numpy as np

from . import ff

CODEC = "dvb_teletext"
TURN = 2 ** 33 / 90000          # s: nach so viel Zeit beginnt die Uhr im Sendestrom von vorn
LONGEST = 12.0                  # s: so lange steht ein Untertitel höchstens, falls sein Ende verloren ging
PIECE = 48 << 20

# Wo die Zeichensätze vom englischen abweichen, nach der Nummer im Seitenkopf
PLACES = [0x23, 0x24, 0x40, 0x5B, 0x5C, 0x5D, 0x5E, 0x5F, 0x60, 0x7B, 0x7C, 0x7D, 0x7E]
LETTERS = ["£$@←½→↑#–¼‖¾÷", bytes.fromhex("2324a7c4d6dc5e5fb0e4f6fcdf").decode("latin-1"), "#¤ÉÄÖÅÜ_éäöåü", "£$é°ç→↑#ùàòèì", "éïàëêùî#èâôûç", "ç$¡áéíóú¿üñèà", "#ůčťžýířéáěúš"]
TURNED = bytes(int(f"{k:08b}"[::-1], 2) for k in range(256))            # die Bits kommen verkehrt herum


def _hamming():
    """Byte -> vier Bits, ein falsches Bit wird berichtigt, sonst -1"""
    out = [-1] * 256
    for v in range(16):
        d1, d2, d3, d4 = (v >> k & 1 for k in range(4))
        bits = (1 ^ d1 ^ d3 ^ d4, d1, 1 ^ d1 ^ d2 ^ d4, d2, 1 ^ d1 ^ d2 ^ d3, d3, 1 ^ d1 ^ d2 ^ d3 ^ (1 ^ d1 ^ d3 ^ d4) ^ (1 ^ d1 ^ d2 ^ d4) ^ (1 ^ d1 ^ d2 ^ d3) ^ d4, d4)
        b = sum(x << k for k, x in enumerate(bits))
        out[b] = v
        for k in range(8):
            out[b ^ 1 << k] = v
    return out


HAM = _hamming()
ODD = [bin(k).count("1") % 2 == 1 for k in range(256)]


def _pid(path, rel):
    r = ff.run([ff.FFPROBE, "-v", "error", "-select_streams", f"s:{rel}", "-show_entries", "stream=id", "-of", "csv=p=0", path]).stdout.strip().strip(",")
    return int(r.split()[0], 16)


def _packets(path, pid, say=lambda f: None):
    """Alle Transportpakete mit dieser Kennung, der Reihe nach: (Bytes, Uhr des Senders an dieser Stelle in s oder None)"""
    size, clock, lead = os.path.getsize(path), None, None
    with open(path, "rb") as f:
        rest, step, done = b"", 0, 0
        while True:
            if ff.CANCEL.is_set():
                raise ff.Cancelled()
            new = f.read(PIECE)
            b = rest + new
            done += len(new)
            at = 0
            while len(b) - at >= 204 * 8:
                if not step or b[at] != 0x47:                   # Anfang suchen, auch nach einer Störung
                    found = next(((i, s) for i in range(at, min(at + 40000, len(b) - 204 * 6)) if b[i] == 0x47 for s in (188, 192, 204) if all(b[i + k * s] == 0x47 for k in range(1, 6))), None)
                    if not found:
                        at += 40000
                        continue
                    at, step = found
                n = (len(b) - at) // step
                a = np.frombuffer(b, np.uint8, n * step, at).reshape(n, step)
                bad = np.flatnonzero(a[:, 0] != 0x47)
                if len(bad):
                    a, n = a[:bad[0]], int(bad[0])
                who = (a[:, 1].astype(np.int32) & 0x1F) << 8 | a[:, 2]
                told = np.flatnonzero((a[:, 3] & 0x20 > 0) & (a[:, 4] >= 7) & (a[:, 5] & 0x10 > 0))          # hier steht die Uhr
                if lead is None and len(told):
                    lead = who[told[0]]
                told = told[who[told] == lead]
                C = a[told][:, 6:11].astype(np.int64)
                C = (C[:, 0] << 25 | C[:, 1] << 17 | C[:, 2] << 9 | C[:, 3] << 1 | C[:, 4] >> 7) / 90000
                for i in np.flatnonzero(who == pid):
                    k = int(np.searchsorted(told, i))
                    yield bytes(a[i, :188]), float(C[k - 1]) if k else clock
                clock = float(C[-1]) if len(C) else clock
                at += n * step
                if not len(bad):
                    break
            rest = b[at:]
            say(min(1.0, done / max(1, size)))
            if not new:
                return


def _units(packets):
    """Aus den Paketen die Zeilen des Videotexts: (Zeit, 42 Bytes)"""
    buf, clock, now = bytearray(), None, None

    def empty():
        nonlocal clock
        if len(buf) < 10 or buf[:3] != b"\0\0\1":
            return
        clock = now
        if buf[7] & 0x80 and len(buf) >= 14:
            p = buf[9:14]
            own = ((p[0] >> 1 & 7) << 30 | p[1] << 22 | (p[2] >> 1) << 15 | p[3] << 7 | p[4] >> 1) / 90000
            if now is None or -1 < own - now < 10:          # manche Sender stempeln den Videotext nach einer ganz anderen Uhr
                clock = own
        i = 9 + buf[8] + 1
        while clock is not None and i + 2 <= len(buf):
            kind, n = buf[i], buf[i + 1]
            if kind in (2, 3) and n == 44 and i + 46 <= len(buf):
                yield clock, bytes(buf[i + 4:i + 46]).translate(TURNED)
            i += 2 + n
    for p, t in packets:
        how = p[3] >> 4 & 3
        if not how & 1:
            continue
        at = 5 + p[4] if how == 3 else 4
        if p[1] & 0x40:
            yield from empty()
            buf, now = bytearray(), t
        buf += p[at:]
    yield from empty()


def _line(raw, letters):
    """Eine Zeile als Text. Untertitel stehen in einem Kasten, was außerhalb liegt, gehört nicht dazu"""
    out, boxed, box = [], [], False
    for b in raw:
        c = b & 0x7F if ODD[b] else 0x20
        if c == 0x0B:
            box = True
        elif c == 0x0A:
            box = False
        ch = " " if c < 0x20 or c == 0x7F else letters.get(c, chr(c))
        out.append(ch)
        boxed.append(ch if box else " ")
    return " ".join("".join(boxed if 0x0B in (b & 0x7F for b in raw) else out).split())


def _pages(units):
    """{Seite: [(Zeit, Text)]}, nur Seiten mit dem Kennzeichen für Untertitel. Leerer Text: Der Untertitel verschwindet"""
    out, now = collections.defaultdict(list), {}

    def close(m):
        p = now.pop(m, None)
        if p:
            text = "\n".join(p["rows"][k] for k in sorted(p["rows"]) if p["rows"][k])
            if not out[p["page"]] or out[p["page"]][-1][1] != text or not text:
                out[p["page"]].append((p["t"], text))
            else:
                out[p["page"]].append((p["t"], text))
    for t, u in units:
        a, b = HAM[u[0]], HAM[u[1]]
        if a < 0 or b < 0:
            continue
        m, row = a & 7, a >> 3 | b << 1
        if row == 0:
            h = [HAM[x] for x in u[2:10]]
            if min(h) < 0:
                close(m)
                continue
            for k in list(now) if h[7] & 1 else [m]:            # Seiten kommen nacheinander, oder je Hunderter für sich
                close(k)
            if h[5] & 8 and not (h[0] == h[1] == 15):
                letters = h[7] >> 1                             # drei Bits, das erste zählt am meisten
                code = (letters & 1) << 2 | letters & 2 | letters >> 2
                now[m] = dict(page=f"{m or 8}{h[1]:x}{h[0]:x}", t=t, rows={}, letters=dict(zip(PLACES, LETTERS[code])) if code < len(LETTERS) else {})
        elif row < 24 and m in now:
            now[m]["rows"][row] = _line(u[2:], now[m]["letters"])
    for m in list(now):
        close(m)
    return out


def _cues(seen):
    """Aus dem Verlauf einer Seite [(von, bis, Text)]"""
    out, text, a, last = [], "", 0.0, 0.0
    for t, x in [*seen, (float("inf"), "")]:
        if x == text and t - last < LONGEST:
            last = t
            continue
        if text:
            out.append((a, min(t, last + LONGEST if x == "" and t == float("inf") else max(a, last) + LONGEST), text))
        text, a, last = x, t, t
    return [(a, b, t) for a, b, t in out if b - a > 0.05]


def read(path, rel=0, say=lambda f: None, page=None):
    """[(von, bis, Text)] in Zeiten der Datei, von der Seite mit den meisten Untertiteln. Leer, wenn der Sender keine hatte"""
    pages = {k: _cues(v) for k, v in _pages(_units(_packets(path, _pid(path, rel), say))).items()}
    ff.dbg("[Videotext] Seiten mit Untertiteln: " + (", ".join(f"{k} ({len(v)})" for k, v in sorted(pages.items())) or "keine"))
    if page:
        got = pages.get(str(page), [])
    else:
        got = max(pages.values(), key=lambda v: len({t for *_, t in v}), default=[])
    start = ff.probe(path)["start_time"]
    back = lambda t: t - start + (TURN if t < start - TURN / 2 else 0.0)
    return [(round(max(0.0, back(a)), 3), round(back(b), 3), t) for a, b, t in got if back(b) > 0]
