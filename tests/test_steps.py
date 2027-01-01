"""Starke Pegelsprünge in der Synchronspur finden."""
from unittest import main, mock

import numpy as np
from hilfe import Fall
from dubsplice import steps as S


class Sprung(Fall):
    def envs(self, jumps=(), secs=600, seed=1):
        r = np.random.default_rng(seed)
        E = -30 + 8 * np.repeat(r.normal(size=secs // 5), 50) + r.normal(size=secs * 10) * 3
        G = E - 2 + r.normal(size=len(E)) * 2
        for a, b, db in jumps:
            G[int(a * 10):int(b * 10)] += db
        return E, G

    SEG = [dict(src="de", a=0.0, b=600.0, d=0.0)]

    def test_ohne_sprung(self):
        for k in range(5):
            self.assertEqual(S.find(*self.envs(seed=k), self.SEG), [])
        self.assertEqual((S.find(None, None, self.SEG), S.find(np.zeros(5), np.zeros(5), self.SEG)), ([], []))

    def test_hin_und_zurueck(self):
        a, b = S.find(*self.envs([(200, 320, 14)]), self.SEG)
        self.assertAlmostEqual(a["t"], 200, delta=1)
        self.assertAlmostEqual(a["b"], 320, delta=1)
        self.assertAlmostEqual(a["db"], 14, delta=2)
        self.assertAlmostEqual(b["db"], -14, delta=2)

    def test_zu_viele(self):
        """Springt es ständig, ist es so gemischt"""
        E, G = self.envs([(40 * k, 40 * k + 20, 14) for k in range(1, 14)])
        with mock.patch.object(S, "MANY", 99):
            self.assertGreater(len(S.find(E, G, self.SEG)), 10)
        self.assertEqual(S.find(E, G, self.SEG), [])

    def test_versatz_und_eigener_pegel(self):
        """Das Stück liegt woanders in der Fassung, und was im Editor schon angeglichen ist, zählt nicht mehr"""
        E, G = self.envs([(200, 600, -12)])
        G = np.concatenate([np.full(300, -30.0), G])
        seg = [dict(src="de", a=0.0, b=200.0, d=30.0), dict(src="de", a=200.0, b=600.0, d=30.0)]
        self.assertEqual([round(x["t"]) for x in S.find(E, G, seg)], [200])
        seg[1]["gain"] = 12.0
        self.assertEqual(S.find(E, G, seg), [])

    def test_originalstellen_zaehlen_nicht(self):
        E, G = self.envs([(200, 260, 14)])
        self.assertEqual(S.find(E, G, [dict(src="de", a=0.0, b=199.0, d=0.0), dict(src="en", a=199.0, b=261.0), dict(src="de", a=261.0, b=600.0, d=0.0)]), [])

    def test_allmaehlich(self):
        E, G = self.envs()
        G = G + np.interp(np.arange(len(G)), [2000, 4000], [0, 12])
        self.assertEqual(S.find(E, G, self.SEG), [])


if __name__ == "__main__":
    main()
