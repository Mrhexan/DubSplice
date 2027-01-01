"""Versteckte Untertitel (Closed Captions) aus dem Bild lesen. Der Übungsfilm trägt sie so in sich wie eine amerikanische DVD oder Sendung."""
import json
import os
import unittest
from unittest import mock

from hilfe import Fall
from dubsplice import ccaption as CC, ff, gapsubs as GS

FPS = 30000 / 1001


def even(b):
    return b | (0x80 if bin(b).count("1") % 2 == 0 else 0)          # jedes Byte hat ungerade viele Einsen


def pairs(lines):
    """[(Zeit, von wann bis wann ein Satz steht)] als Bytepaare je Bild: {Bild: (b1, b2)}"""
    out = {}
    for a, b, t in lines:
        t += " " * (len(t) % 2)
        load = [(0x14, 0x20), (0x14, 0x20), (0x14, 0x2E), (0x14, 0x2E), (0x14, 0x70), (0x14, 0x70), *((ord(t[k]), ord(t[k + 1])) for k in range(0, len(t), 2))]
        for when, cmd in ((a, load + [(0x14, 0x2F)] * 2), (b, [(0x14, 0x2C)] * 2)):
            end = round(when * FPS)
            for k, c in enumerate(cmd):
                out[end - len(cmd) + 1 + k] = c
    return out


def put(src, out, lines, dvd=False):
    """Setzt die Untertitel in einen MPEG-2-Strom aus lauter ganzen Bildern"""
    with open(src, "rb") as f:
        parts = f.read().split(b"\x00\x00\x01\x01")          # vor dem ersten Streifen jedes Bildes
    at, done = pairs(lines), [parts[0]]
    for n, x in enumerate(parts[1:]):
        b1, b2 = (even(c) for c in at.get(n, (0, 0)))
        done.append((b"\x00\x00\x01\xb2CC\x01\xf8\x82\xff" + bytes((b1, b2)) + b"\xfe\x80\x80" if dvd else b"\x00\x00\x01\xb2GA94\x03\x41\xff\xfc" + bytes((b1, b2)) + b"\xff") + b"\x00\x00\x01\x01" + x)
    with open(out, "wb") as f:
        f.write(b"".join(done))


class Versteckt(Fall):
    def film(self, lines, secs=40, dvd=False, name="Film, d'1 [x].mkv"):
        es, cc, out = self.path("roh.m2v"), self.path("cc.m2v"), self.path(name)
        ff.run([ff.FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc2=s=320x240:r=30000/1001:d={secs}", "-c:v", "mpeg2video", "-g", "1", "-bf", "0", "-q:v", "8", es])
        put(es, cc, lines, dvd)
        ff.run([ff.FFMPEG, "-v", "error", "-y", "-fflags", "+genpts", "-f", "mpegvideo", "-framerate", "30000/1001", "-i", cc, "-f", "lavfi", "-i", f"sine=300:d={secs}", "-f", "lavfi", "-i", f"sine=500:d={secs}", "-map", "0", "-map", "1", "-map", "2", "-c:v", "copy", "-c:a", "aac",
                "-metadata:s:a:0", "language=ger", "-metadata:s:a:1", "language=eng", out])
        return out

    LINES = [(5, 7, "HE KNOWS IT. I DON'T."), (12, 15, "[DOOR SLAMS]"), (20, 23, "WHERE IS THE MONEY?"), (30, 33, "JOHN: RUN!")]

    def test_lesen(self):
        for dvd in (False, True):
            f = self.film(self.LINES, dvd=dvd)
            self.assertTrue(CC.there(f))
            got = CC.read(f)
            self.assertEqual([t for *_, t in got], ["He knows it. I don't.", "Where is the money?", "Run!"])
            for (a, b, _), (x, y) in zip(got, ((5, 7), (20, 23), (30, 33))):
                self.assertAlmostEqual(a, x, delta=0.15)
                self.assertAlmostEqual(b, y, delta=0.15)

    def test_ohne(self):
        f = self.path("ohne.mkv")
        ff.run([ff.FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=320x240:r=25:d=3", "-c:v", "mpeg2video", f])
        self.assertFalse(CC.there(f))
        self.assertFalse(CC.there(self.path("fehlt.mkv")))

    def test_gewoehnliche_schreibweise_bleibt(self):
        self.assertEqual(CC.clean([(1, 2, '<font face="Monospace">{\\an7}<i>(man)</i> I saw NASA.\\h</font>'), (3, 4, "♪ la la ♪"), (5, 6, ">> Mr. Smith: no")]),
                         [(1, 2, "I saw NASA."), (5, 6, "Mr. Smith: no")])

    def test_satz_ueber_mehrere_zeilen(self):
        got = CC.clean([(1, 3, "WHEN I READ IT,\nI WANTED TO PULL"), (3, 5, "MY TEETH OUT. I'M\nDONE."), (5, 6, "- NO!\n- WHY?"), (6, 7, "AND THEN"), (20, 21, "HE LEFT")])
        self.assertEqual([t for *_, t in got], ["When I read it,\nI wanted to pull", "my teeth out. I'm\ndone.", "- No!\n- Why?", "And then", "He left"])

    def test_fuer_stellen_im_original(self):
        f = self.film(self.LINES, name="Film.mkv")
        with open(self.path("Film.dubsplice.json"), "w", encoding="utf-8") as g:
            json.dump(dict(job=dict(adj_lang="de", ref_lang="en"), segs=[dict(src="de", a=0, b=18, d=0), dict(src="en", a=18, b=26, d=0), dict(src="de", a=26, b=40, d=0)]), g)
        with mock.patch.object(GS, "_full", lambda c, d: bool(c)), mock.patch.object(GS.TR, "translate", lambda t, *a, **k: (["Wo ist das Geld?" for _ in t], "Probe")), \
                mock.patch.object(GS.TS, "write", side_effect=AssertionError("nicht mitschreiben")):
            r = GS.build(self.path("Film.dubsplice.json"))
        self.assertIn("Closed Captions", r["source"])
        self.assertEqual([(round(c["a"]), c["text"], c["was"]) for c in r["look"]["cues"]], [(20, "Wo ist das Geld?", "Where is the money?")])


if __name__ == "__main__":
    unittest.main()
