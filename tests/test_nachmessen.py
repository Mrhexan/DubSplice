"""Nachmessen, wenn die Schnittliste steht: findet falsch gelegte und unnötig durch Originalton ersetzte Stellen, lässt Richtiges in Ruhe."""
from unittest import TestCase, main

import numpy as np

import hilfe  # noqa: F401
from dubsplice import remeasure as RM

SR = RM.SR


def world(secs, seed=1):
    """Gemeinsame Geräusche: Schläge und Töne, dazu in jeder Fassung eigene Sprache"""
    r = np.random.default_rng(seed)
    n = secs * SR
    x = np.zeros(n, np.float32)
    for t in np.sort(r.uniform(0, secs - 0.5, secs * 2)):
        i, m = int(t * SR), int(r.uniform(0.05, 0.4) * SR)
        env = np.exp(-np.arange(m) / (0.08 * SR))
        x[i:i + m] += (env * (np.sin(2 * np.pi * r.uniform(200, 3000) * np.arange(m) / SR) + 0.6 * r.standard_normal(m)))[:len(x[i:i + m])]
    own = lambda s: 0.12 * np.convolve(np.random.default_rng(s).standard_normal(n), np.ones(6) / 6, "same").astype(np.float32)
    return 0.4 * x + own(seed + 10), 0.4 * x + own(seed + 20)


def de(a, b, d, **k):
    return dict(src="de", a=float(a), b=float(b), d=d, gain=0.0, xf=0.02, **k)


def en(a, b, **k):
    return dict(src="en", a=float(a), b=float(b), gain=3.0, xf=0.02, key=7, **k)


class Nachmessen(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.E, g = world(400)
        cls.G = np.concatenate([np.zeros(2 * SR, np.float32), g])            # überall 2 s später

    def go(self, segs):
        return RM.run(segs, (self.E, self.G), 400.0, 402.0)

    def covered(self, segs):
        self.assertEqual((segs[0]["a"], segs[-1]["b"]), (0.0, 400.0))
        for p, q in zip(segs, segs[1:]):
            self.assertAlmostEqual(p["b"], q["a"], delta=1e-6)

    def test_richtiges_bleibt(self):
        segs = [de(0, 180, 2.0), de(180, 400, 2.0)]
        self.assertEqual(self.go(segs), (segs, []))

    def test_falscher_versatz(self):
        segs, places = self.go([de(0, 150, 2.0), de(150, 210, 3.4), de(210, 400, 2.0)])
        (a, b, d, _, was), = places
        self.assertEqual((round(d, 2), was), (2.0, False))
        self.assertLess(abs(a - 150) + abs(b - 210), 1.0)
        self.covered(segs)
        wrong = sum(s["b"] - s["a"] for s in segs if abs(s["d"] - 2.0) > 0.05)
        self.assertLess(wrong, 1.0)

    def test_deutscher_ton_statt_original(self):
        segs, places = self.go([de(0, 150, 2.0), en(150, 190), de(190, 400, 2.0)])
        self.assertTrue(places[0][4])
        self.covered(segs)
        self.assertLess(sum(s["b"] - s["a"] for s in segs if s["src"] == "en"), 1.0)
        self.assertTrue(all("key" not in s for s in segs if s["src"] == "de"))

    def test_guete_zeigt_die_bessere_liste(self):
        good, off, less = [de(0, 400, 2.0)], [de(0, 200, 2.0), de(200, 400, 2.5)], [de(0, 200, 2.0), en(200, 400)]
        a, b, c = RM.score((good, off, less), (self.E, self.G))
        self.assertGreater(a, 1.2 * b)
        self.assertGreater(a, 1.2 * c)

    def test_entscheidungen_des_nutzers_gelten(self):
        segs = [de(0, 150, 2.0), en(150, 190, manual=True), de(190, 400, 2.0)]
        self.assertEqual(self.go(segs)[1], [])

    def test_fehlende_szene_bleibt_original(self):
        """Was es in der Fassung nicht gibt, wird nicht mit irgendetwas gefüllt."""
        G = np.concatenate([self.G[:152 * SR], self.G[192 * SR:]])
        segs = [de(0, 150, 2.0), en(150, 190), de(190, 400, -38.0)]
        self.assertEqual(RM.run(segs, (self.E, G), 400.0, 362.0)[1], [])

    def test_stille_und_kurzes(self):
        self.assertEqual(RM.run([de(0, 20, 0.0)], (np.zeros(20 * SR, np.float32),) * 2, 20.0, 20.0)[1], [])
        self.assertEqual(RM.run([en(0, 1)], (np.zeros(10, np.float32),) * 2, 1.0, 1.0)[1], [])


if __name__ == "__main__":
    main()
