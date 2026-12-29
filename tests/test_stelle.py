"""Hier stimmt's nicht: rund um eine Stelle neu messen."""
import contextlib
import io
import types
import unittest

import numpy as np

import hilfe
from dubsplice import cli, spot as SP, webapp as WA
from hilfe import Fall

SR, E = 8000, 240.0


def noise(n, seed, step=0.35):
    """Geräuschkulisse: Schläge unterschiedlicher Farbe an zufälligen Stellen"""
    r, x = np.random.default_rng(seed), np.zeros(int(n * SR), np.float32)
    t = 0.2
    while t < n - 0.5:
        m, f = int(r.uniform(0.05, 0.25) * SR), r.uniform(200, 3000)
        w = np.arange(m) / SR
        x[int(t * SR):int(t * SR) + m] += (np.exp(-w * r.uniform(15, 50)) * (np.sin(2 * np.pi * f * w) + 0.5 * r.standard_normal(m))).astype(np.float32) * r.uniform(0.2, 0.6)
        t += r.exponential(step) + 0.05
    return x + 1e-3 * r.standard_normal(len(x)).astype(np.float32)


class Stelle(Fall):
    """Die Synchronfassung lässt bei 120 s vier Sekunden weg: davor Versatz +10, danach +6"""

    @classmethod
    def setUpClass(cls):
        e = noise(E, 1)
        cls.ref = e
        cls.adj = np.concatenate([noise(10, 2), e[:120 * SR], e[124 * SR:], noise(20, 3)])
        cls.G = len(cls.adj) / SR

    def look(self, segs, t, **k):
        return SP.look(segs, t, (self.ref, self.adj), None, E, self.G, **k)

    def de(self, a, b, d, **k):
        return dict(src="de", a=a, b=b, d=d, **k)

    def test_versetztes_stueck(self):
        """Ein Teil liegt 1,2 s daneben: Versatz und beide Grenzen stimmen"""
        r = self.look([self.de(0, 50, 10.0), self.de(50, 80, 11.2), self.de(80, 120, 10.0), dict(src="en", a=120, b=124), self.de(124, E, 6.0)], 62.0)
        x = r["rows"][0]
        self.assertAlmostEqual(x["d"], 10.0, delta=0.02)
        self.assertAlmostEqual(x["a"], 50.0, delta=0.1)
        self.assertAlmostEqual(x["b"], 80.0, delta=0.1)
        self.assertIn("sound", x["why"])
        self.assertFalse(r["fits"])

    def test_neuer_schnitt(self):
        """Der Übergang fehlt: Gefunden wird, was kein Stück daneben hat, und die Grenze entsteht dort, wo die Geräusche wechseln"""
        r = self.look([self.de(0, E, 10.0)], 150.0)
        x = r["rows"][0]
        self.assertAlmostEqual(x["d"], 6.0, delta=0.02)
        self.assertGreater(x["a"], 118)
        self.assertLess(x["a"], 126)

    def test_was_stimmt_bleibt(self):
        r = self.look([self.de(0, 120, 10.0), dict(src="en", a=120, b=124), self.de(124, E, 6.0)], 60.0)
        self.assertTrue(r["fits"])
        self.assertTrue(all(x["score"] < r["now"] for x in r["rows"]))

    def test_ganze_spur_verschoben(self):
        """Ist der ganze Plan um 60 ms verschoben, kommt auch der Vorschlag so heraus"""
        r = self.look([self.de(0, 20, 10.06), self.de(20, 50, 10.06), self.de(50, 80, 11.2), self.de(80, 100, 10.06), self.de(100, 120, 10.06), dict(src="en", a=120, b=124), self.de(124, 160, 6.06), self.de(160, E, 6.06)], 65.0)
        self.assertAlmostEqual(r["rows"][0]["d"], 10.06, delta=0.02)

    def test_eigens_angelegte_musik(self):
        """Wandern Musik und Geräusche innerhalb eines Stücks hin und her, sagen sie nichts über die Lage: kein Rat, ihnen zu folgen"""
        t = np.arange(int(E * SR)) / SR
        saw = 0.3 * ((t % 60) / 60 - 0.5)
        adj = np.interp(t + saw, t, self.ref).astype(np.float32)
        segs = [self.de(0, E, 0.0)]
        self.assertTrue(SP._loose(segs, (self.ref, adj), 100.0))
        self.assertFalse(SP._loose([self.de(0, 120, 10.0), dict(src="en", a=120, b=124), self.de(124, E, 6.0)], (self.ref, self.adj), 100.0))
        for x in (55.0, 100.0, 170.0):
            r = SP.look(segs, x, (self.ref, adj), None, E, E)
            self.assertFalse([w for w in r["rows"] if abs(w["d"]) < 0.2], x)

    def test_eigene_entscheidungen_bleiben(self):
        """Was von Hand festgelegt ist, rührt ein Vorschlag nicht an"""
        r = self.look([self.de(0, 50, 10.0), self.de(50, 60, 12.0, manual=True), self.de(60, 90, 11.2), self.de(90, 120, 10.0), dict(src="en", a=120, b=124), self.de(124, E, 6.0)], 70.0)
        self.assertGreaterEqual(r["rows"][0]["a"], 60.0)

    def test_gewaehlter_bereich(self):
        r = self.look([self.de(0, 120, 11.0), dict(src="en", a=120, b=124), self.de(124, E, 6.0)], 60.0, span=(55.0, 66.0))
        self.assertEqual((r["rows"][0]["a"], r["rows"][0]["b"]), (55.0, 66.0))
        self.assertAlmostEqual(r["rows"][0]["d"], 10.0, delta=0.02)

    def test_nichts_zu_finden(self):
        """Fehlt die Stelle in der anderen Fassung und läuft das Original, gibt es keinen Vorschlag ohne Beleg"""
        r = SP.look([dict(src="en", a=0, b=100), self.de(100, E, 10.0)], 50.0, (noise(E, 9), self.adj), None, E, self.G, near_too=False)
        self.assertFalse(r["fits"])
        self.assertTrue(all(x["score"] < 1 for x in r["rows"]))
        self.assertIn("nicht", SP.told(dict(r, rows=[]), 50.0).lower())

    def test_route(self):
        """Der Editor bekommt Vorschläge und übernimmt auch einen Bereich, der länger als eine Minute ist"""
        q = WA.Queue()
        segs = [self.de(0, 20, 10.0), self.de(20, 110, 11.2), self.de(110, 120, 10.0), dict(src="en", a=120, b=124), self.de(124, E, 6.0)]
        q.review = dict(segs=segs, control=types.SimpleNamespace(sound=(self.ref, self.adj), voices=None), frames=dict(en_video="x"), _src=(None, None), res=dict(E_dur=E, G_dur=self.G))
        r = q.spot_find(dict(t=60))
        self.assertAlmostEqual(r["items"][0]["d"], 10.0, delta=0.02)
        self.assertGreater(r["items"][0]["b"] - r["items"][0]["a"], 60)
        q._remember, q._anchor_done = lambda d: None, lambda d, fast=False: d["_edits"]
        x = r["items"][0]
        self.assertEqual(q.anchor_set(dict(a=x["a"], b=x["b"], d=x["d"]))[-1][0], "anchor")
        with self.assertRaises(WA.Problem):
            q.spot_find(dict(t=60, a=0, b=230))

    def test_kommandozeile(self):
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            self.assertEqual(cli.main(["--spot"]), 2)
            self.assertEqual(cli.main(["--spot", self.path("fehlt.mkv"), "0:10"]), 1)
        self.assertIn("--spot", said.getvalue())


if __name__ == "__main__":
    unittest.main()
