"""Bild ohne Schnitt, Musik anders angelegt: Es gilt das Bild, wenn die Stimmen dort besser sitzen (steady.py)."""
from fractions import Fraction
from types import SimpleNamespace
from unittest import TestCase, main, mock

import numpy as np

import hilfe  # noqa: F401
from dubsplice import control as CT, doctor as DO, diagnose as DG, steady as SY

DUR = 1800.0
SLOPE, START = 0.00096, -12.3


def picture(shape):
    """Ersatz für den Bildvergleich: shape(t) ist die wahre Lage des Bildes"""
    return lambda vE, vG, a, b, lo, hi: [(a, b, shape((a + b) / 2), 0.93)]


class Gerade(TestCase):
    def setUp(self):
        r, n = np.random.default_rng(2), int(DUR * CT.HZ)
        self.E, t = np.zeros(n, np.float32), 13.0
        while t < DUR - 10:
            u = r.uniform(0.6, 3.0)
            self.E[int(t * CT.HZ):int((t + u) * CT.HZ)] = 1
            t += u + r.uniform(0.4, 2.5)
        g = np.arange(n) / CT.HZ                                # Zeit der Fassung -> Zeit der Referenz
        self.G = self.E[np.clip(((g - START) / (1 + SLOPE) * CT.HZ).astype(int), 0, n - 1)]
        self.res = dict(voices=(self.E, self.G), vE=1, vG=1, E_dur=DUR, G_dur=DUR, ratio=Fraction(8303, 8295))
        d = lambda t: START + SLOPE * t
        self.right = SY.pieces(SLOPE, START, DUR, DUR)
        self.wrong = [dict(s, d=s["d"] + (0.7 if int(s["a"]) // 200 % 2 else 0)) if s["src"] == "de" else s for s in self.right]
        self.d = d

    def find(self, segs, shape):
        with mock.patch.object(SY.VID, "align_shots", picture(shape)), mock.patch.object(CT, "_bed", return_value=np.zeros(0)):
            return SY.find(self.res, segs, (np.zeros(8), np.zeros(8)))

    def test_bild_gilt(self):
        x = self.find(self.wrong, self.d)
        self.assertEqual(x["ratio"], Fraction(1))
        self.assertAlmostEqual(x["d"], START, delta=0.03)
        self.assertLess(x["now"], 0.2 * x["was"])

    def test_sonst_bleibt_alles(self):
        self.assertIsNone(self.find(self.right, self.d))                                            # die Dialoge sitzen schon
        self.assertIsNone(self.find(self.wrong, lambda t: self.d(t) + (3.0 if t > 900 else 0)))    # ein echter Schnitt im Bild
        self.assertIsNone(self.find(self.wrong, lambda t: self.d(t) + 0.9))                        # die Stimmen passen dort auch nicht
        self.res["vE"] = None
        self.assertIsNone(self.find(self.wrong, self.d))

    def test_zuordnung_und_projekt(self):
        p, = SY.plan([dict(start=0, end=5, d=1.0)], -12.3, 5402.8, 5386.1)
        self.assertEqual((p["start"], round(p["end"], 1), p["d_fine"]), (12.3, 5398.4, -12.3))
        one = dict(steady=dict(was=246), E_dur=100.0, segs=[dict(src="en", a=0, b=10), dict(src="de", a=10, b=100, d=-1.0)])
        self.assertTrue(SY.whole(one, 100.5))
        self.assertFalse(SY.whole(dict(one, steady=None), 100.5))
        self.assertFalse(SY.whole(dict(one, segs=one["segs"] + [dict(src="de", a=50, b=100, d=-2.0)]), 100.5))      # seither von Hand zerschnitten

    def test_note(self):
        x = DO._by_picture(dict(level=DG.ACT, part="Synchronität", cost=50, title="An 2 Stellen liegt der Ton daneben, bis zu 600 ms", cause="", advice="", places=[(10, 20), (50, 60)]))
        self.assertEqual((x["level"], x["cost"], x["title"]), (DG.INFO, 0, "An 2 Stellen liegen Musik oder Geräusche anders als im Original"))


if __name__ == "__main__":
    main()
