"""Schneller gerechnet, aber mit genau demselben Ergebnis."""
import struct
from unittest import main, mock

import numpy as np
from hilfe import Fall
from dubsplice import checks as CK, evidence as EV, losses as LS, track as TK


def chunk(name, data):
    return name + struct.pack("<I", len(data)) + data + b"\0" * (len(data) & 1)


class Avi(Fall):
    def datei(self, sizes, rec=False, frames=40):
        """Eine AVI mit Ton-Blöcken dieser Größen, dazwischen Bilder mit ungerader Länge und Füllstücke"""
        r, body = np.random.default_rng(1), b""
        for k, n in enumerate(sizes):
            x = chunk(b"01wb", bytes(n)) + (chunk(b"00dc", r.bytes(101 + k)) if k < frames else b"") + (chunk(b"JUNK", b"00dc" * 9) if k % 7 == 0 else b"")
            body += chunk(b"LIST", b"rec " + x) if rec else x
        first = chunk(b"RIFF", b"AVI " + chunk(b"LIST", b"hdrl" + chunk(b"avih", bytes(56))) + chunk(b"LIST", b"movi" + body))
        second = chunk(b"RIFF", b"AVIX" + chunk(b"LIST", b"movi" + chunk(b"01wb", bytes(sizes[0]))))
        with open(self.path("a.avi"), "wb") as f:
            f.write(first + second + b"rest")
        return self.path("a.avi")

    def suche(self, p, sizes):
        info = dict(format_name="avi", video=[dict(fps=f"{1000}/{32}")])
        with mock.patch.object(LS.subprocess, "run", return_value=mock.Mock(stdout="0.032\n" * 5)):
            return LS.avi_holes(p, info, dict(index=1))

    def test_leere_bloecke(self):
        """Gelesen wird in großen Stücken. Auch wenn ein Kopf genau auf deren Grenze liegt, fehlt keiner"""
        sizes = [512] * 60
        for k in (10, 11, 30):
            sizes[k] = 0
        want = dict(step=0.032, runs=[(10, 2), (30, 1)], n=61)
        for rec in (False, True):
            p = self.datei(sizes, rec, frames=61)
            for piece in (1 << 20, 4096, 977, 64):
                with mock.patch.object(LS, "AVI_PIECE", piece):
                    self.assertEqual(self.suche(p, sizes), want, (rec, piece))
        self.assertIsNone(self.suche(self.datei([512] * 60), sizes))

    def test_abgeschnitten(self):
        p = self.datei([512] * 60)
        with open(p, "rb") as f:
            b = f.read()
        with open(p, "wb") as f:
            f.write(b[:len(b) // 2])
        self.assertIsNone(self.suche(p, []))


class Tonvergleich(Fall):
    def spuren(self):
        r = np.random.default_rng(2)
        E = r.normal(size=8000 * 90).astype(np.float32) * 0.1
        return E, np.roll(E, 2400) + r.normal(size=len(E)).astype(np.float32) * 0.05

    def test_alle_bereiche_in_einem_zug(self):
        E, G = self.spuren()
        R = [(0.0, 20.0, 0.3), (20.0, 21.0, 0.3), (21.0, 60.0, 0.25), (60.0, 89.0, 0.4)]
        got = TK.measure(E, G, R)
        self.assertIsNone(got[1])
        for q, (ts, C) in zip([R[0], *R[2:]], [x for x in got if x]):
            (t1, C1), = TK.measure(E, G, [q])
            np.testing.assert_array_equal(ts, t1)
            np.testing.assert_array_equal(C, C1)
            np.testing.assert_array_equal(C, TK._curves(E, G, ts, q[2]))

    def test_belege_gemeinsam_gemessen(self):
        """Dasselbe wie Stück für Stück, und was schon bekannt ist, wird nicht noch einmal gemessen"""
        sound, memo = self.spuren(), {}
        segs = [dict(src="de", a=0.0, b=30.0, d=0.3), dict(src="en", a=30.0, b=33.0), dict(src="de", a=33.0, b=37.0, d=0.3), dict(src="de", a=37.0, b=90.0, d=0.3)]
        EV.sounds(segs, sound, memo)
        for s in EV.pieces(segs):
            off, when = CK.clear_hits(sound, s["a"], s["b"], s["d"], when=True)
            self.assertEqual(memo[EV._key(s)], [float(t) for o, t in zip(off, when) if abs(o) < 0.06])
        self.assertTrue(memo[EV._key(segs[3])])
        with mock.patch.object(TK, "measure", side_effect=AssertionError("schon bekannt")):
            EV.sounds(segs, sound, dict(memo))


if __name__ == "__main__":
    main()
