"""Untertitel aus dem Videotext. Die Übungssendung wird hier selbst gebaut: ein kurzer Film als Sendestrom, dazu eine Videotext-Spur mit Seite 150."""
import binascii
import os
from unittest import main

from hilfe import Fall, ffmpeg
from dubsplice import ff, output as O, teletext as T

PID, PMT = 0x1F0, 0x1000


def crc(b):
    c = 0xFFFFFFFF
    for x in b:
        c ^= x << 24
        for _ in range(8):
            c = (c << 1 ^ 0x04C11DB7 if c & 0x80000000 else c << 1) & 0xFFFFFFFF
    return c.to_bytes(4, "big")


def ham(v):
    return next(b for b in range(256) if T.HAM[b] == v and all(T.HAM[b ^ 1 << k] == v for k in range(8)))


def odd(c):
    return c if T.ODD[c] else c | 0x80


def header(page, sub=True, code=1):
    m, u, z = int(page[0]) % 8, int(page[2]), int(page[1])
    return bytes([ham(m), ham(0), ham(u), ham(z), ham(0), ham(0), ham(0), ham(8 if sub else 0), ham(0), ham(1 | (code & 1) << 3 | (code & 2) << 1 | (code & 4) >> 1)]) + bytes(odd(0x20) for _ in range(32))


def row(page, n, text, box=True):
    m, back = int(page[0]) % 8, {c: p for c, p in zip(T.LETTERS[1], T.PLACES)}
    raw = ([0x0D, 0x0B, 0x0B] if box else []) + [back.get(c, ord(c)) for c in text] + ([0x0A, 0x0A] if box else [])
    return bytes([ham(m | (n & 1) << 3), ham(n >> 1)]) + bytes(odd(c) for c in (raw + [0x20] * 40)[:40])


def pes(t, lines):
    """Ein Paket Videotext mit Zeitstempel t (s)"""
    p = round(t * 90000)
    stamp = bytes([0x21 | p >> 29 & 14, p >> 22 & 255, 1 | p >> 14 & 254, p >> 7 & 255, 1 | p << 1 & 254])
    body = b"\x10" + b"".join(b"\x03\x2c\xe7\xe4" + x.translate(T.TURNED) for x in lines)
    head = b"\x84\x80\x24" + stamp + b"\xff" * 31
    return b"\0\0\1\xbd" + (len(head) + len(body)).to_bytes(2, "big") + head + body


def packets(data, count):
    out = b""
    for k in range(0, len(data), 184):
        x = data[k:k + 184]
        n = 184 - len(x)
        fill = b"" if not n else bytes([n - 1]) + (b"\0" + b"\xff" * (n - 2) if n > 1 else b"")
        out += bytes([0x47, (0x40 if not k else 0) | PID >> 8, PID & 255, (0x30 if n else 0x10) | count[0] & 15]) + fill + x
        count[0] += 1
    return out


class Videotext(Fall):
    def sendung(self, shows, name="Sendung.ts", shift=0.0):
        """shows: [(Zeit nach Beginn, Seite, Zeilen)]"""
        ffmpeg("-f", "lavfi", "-i", "testsrc2=s=320x240:r=25:d=20", "-f", "lavfi", "-i", "sine=300:d=20", "-c:v", "mpeg2video", "-c:a", "mp2", "-f", "mpegts", self.path("roh.ts"))
        with open(self.path("roh.ts"), "rb") as f:
            b = f.read()
        start, out, count, todo = ff.probe(self.path("roh.ts"))["start_time"], b"", [0], sorted(shows)
        for i in range(0, len(b), 188):
            p = b[i:i + 188]
            pid = (p[1] & 31) << 8 | p[2]
            if pid == PMT:                              # die neue Spur anmelden
                at = 5 + p[4]
                n = (p[at + 1] & 15) << 8 | p[at + 2]
                new = b"\x06" + bytes([0xE0 | PID >> 8, PID & 255, 0xF0, 7]) + b"\x56\x05ger\x11\x50"
                sec = p[at:at + 3 + n - 4] + new
                sec = sec[:1] + bytes([0xB0 | (len(sec) + 1) >> 8, (len(sec) + 1) & 255]) + sec[3:]
                p = (p[:5] + sec + crc(sec)).ljust(188, b"\xff")
            elif p[3] & 0x20 and p[4] >= 7 and p[5] & 16:
                now = (p[6] << 25 | p[7] << 17 | p[8] << 9 | p[9] << 1 | p[10] >> 7) / 90000
                while todo and todo[0][0] + start <= now:
                    t, page, rows = todo.pop(0)
                    out += packets(pes(t + start + shift, [header(page), *(row(page, 20 + k, x) for k, x in enumerate(rows))]), count)
            out += p
        with open(self.path(name), "wb") as f:
            f.write(out)
        return self.path(name)

    SHOWS = [(3, "150", ["Grüße aus Köln!"]), (5, "150", []), (7, "150", ["Das ist schön,", "nicht wahr?"]), (8, "150", ["Das ist schön,", "nicht wahr?"]), (9, "150", ["Straße"]), (11, "150", []), (4, "777", ["Andere Seite"]), (17, "100", [])]

    def test_lesen(self):
        p = self.sendung(self.SHOWS)
        s = ff.probe(p)["subs"]
        self.assertEqual([(x["codec"], x["lang"], x["text"]) for x in s], [("dvb_teletext", "ger", True)])
        got = O.extract_sub_track(p, 0, self.dir)
        self.assertEqual([t for *_, t in got], ["Grüße aus Köln!", "Das ist schön,\nnicht wahr?", "Straße"])
        for (a, b, _), (x, y) in zip(got, ((3, 5), (7, 9), (9, 11))):
            self.assertAlmostEqual(a, x, delta=0.2)
            self.assertAlmostEqual(b, y, delta=0.2)
        self.assertEqual([t for *_, t in T.read(p, 0, page="777")], ["Andere Seite"])

    def test_fremde_uhr(self):
        """Manche Sender stempeln den Videotext nach einer anderen Uhr: Dann zählt die des Senders"""
        got = T.read(self.sendung(self.SHOWS, shift=40000.0))
        self.assertEqual(len(got), 3)
        self.assertAlmostEqual(got[0][0], 3, delta=0.3)

    def test_ohne_untertitel_und_stoerung(self):
        self.assertEqual(T.read(self.sendung([(3, "100", [])])), [])
        p = self.sendung(self.SHOWS)
        with open(p, "r+b") as f:
            f.seek(os.path.getsize(p) // 2 // 188 * 188 + 50)
            f.write(b"\0" * 1000)
            f.seek(0)
            data = f.read()
        with open(p, "wb") as f:
            f.write(data[:188 * 40] + b"xyz" * 30 + data[188 * 40:])       # ein paar Bytes zu viel: Der Anfang wird neu gesucht
        self.assertEqual(T.read(p)[0][2], "Grüße aus Köln!")

    def test_hamming(self):
        for v in range(16):
            good = ham(v)
            self.assertTrue(all(T.HAM[good ^ 1 << k] == v for k in range(8)))
            self.assertEqual(T.HAM[good ^ 3], -1)
        self.assertEqual(binascii.hexlify(bytes([ham(0), ham(15)])), b"15ea")


if __name__ == "__main__":
    main()
