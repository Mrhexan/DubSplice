"""Strecken, deren Bild an eine andere Stelle gehört: umlegen, wenn die Geräusche nicht dagegen sprechen"""
from unittest import main
import numpy as np
from hilfe import Fall
from dubsplice import picturemove as PM, video as VID

F = VID.VFPS


def bilder(n, seed):
    """n Bilder mit wechselnden Einstellungen und Bewegung"""
    r, out = np.random.default_rng(seed), []
    while len(out) < n:
        a, b = r.uniform(20, 235, (2, VID.H, VID.W))
        out += [a + (b - a) * k / 50 for k in range(50)]
    return np.stack(out[:n]).astype(np.uint8)


def spur(x):
    return VID.VideoTrack(dict(frames=x, times=np.arange(len(x)) / F), 0.0, 1.0)


class Bildlage(Fall):
    def setUp(self):
        super().setUp()
        # Der Film hat bei 60 bis 63 s drei Sekunden, die der Synchronfassung fehlen. Danach gehört ihr Ton um 3 s früher
        self.film = bilder(140 * F, 1)
        self.dub = np.concatenate([self.film[:60 * F], self.film[63 * F:]])
        r = np.random.default_rng(3)
        self.stumm = r.standard_normal(140 * 8000).astype(np.float32) * 0.01, r.standard_normal(137 * 8000).astype(np.float32) * 0.01
        # Von 60 bis 90 s liegt es falsch, ab 90 s richtig
        self.segs = [dict(src="de", a=0.0, b=90.0, d=0.0), dict(src="de", a=90.0, b=140.0, d=-3.0)]

    def finde(self, sound, segs=None, dub=None):
        return PM.find(segs or self.segs, spur(self.film), spur(self.dub if dub is None else dub), sound, 140.0, 137.0)

    def test_legt_die_strecke_um(self):
        got = self.finde(self.stumm)
        self.assertEqual(len(got), 1)
        x = got[0]
        self.assertAlmostEqual(x["d"], -3.0, delta=0.05)
        self.assertAlmostEqual(x["left"], 60.0, delta=0.4)
        self.assertAlmostEqual(x["a"], 63.0, delta=0.4)
        new = PM.apply(self.segs, got)
        self.assertEqual([(s["src"], round(s.get("d", 0))) for s in new], [("de", 0), ("en", 0), ("de", -3), ("de", -3)])
        self.assertTrue(all(abs(p["b"] - q["a"]) < 1e-6 for p, q in zip(new, new[1:])))
        self.assertEqual((new[0]["a"], new[-1]["b"]), (0.0, 140.0))

    def test_der_ton_hat_das_letzte_wort(self):
        """Laufen die Geräusche an der jetzigen Lage gleich, bleibt alles, wie es ist: Viele Filme zeigen Bilder zweimal"""
        t = np.arange(140 * 8000)
        ton = np.random.default_rng(5).standard_normal(len(t)).astype(np.float32) * (0.2 + 0.8 * (np.sin(t / 900.0) * np.sin(t / 2311.0) > 0.3)).astype(np.float32)
        self.assertEqual(self.finde((ton, ton[:137 * 8000])), [])

    def test_nichts_laeuft_doppelt(self):
        """Benutzt ein anderes Stück denselben Ton schon an der richtigen Stelle, wird nichts umgelegt"""
        segs = [dict(src="de", a=0.0, b=90.0, d=0.0), dict(src="en", a=90.0, b=100.0), dict(src="de", a=100.0, b=140.0, d=-40.0)]
        dub = np.concatenate([self.film[:60 * F], self.film[100 * F:], self.film[:37 * F]])
        film = self.film.copy()
        film[66 * F:90 * F] = film[106 * F:130 * F]              # dieselben Bilder kommen im Film zweimal vor
        self.film = film
        self.assertEqual(self.finde(self.stumm, segs, dub), [])

    def test_passt_alles_geschieht_nichts(self):
        segs = [dict(src="de", a=0.0, b=60.0, d=0.0), dict(src="en", a=60.0, b=63.0), dict(src="de", a=63.0, b=140.0, d=-3.0)]
        self.assertEqual(self.finde(self.stumm, segs), [])
        self.assertEqual(PM.run(segs, dict(vE=None, vG=None), self.stumm), (segs, []))


if __name__ == "__main__":
    main()
