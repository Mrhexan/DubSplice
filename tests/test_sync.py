"""Synchronisation an künstlichen Filmen mit bekannter Wahrheit (Zeiten in Sekunden)."""
from unittest import main

import numpy as np
from hilfe import SR, Fall, film, job, run, write

DUR = 150.0


class Sync(Fall):
    def sync(self, en, de, **k):
        r, _ = run(job(write(self.path("en.flac"), en), write(self.path("de.flac"), de), self.path("out"), save_project=False, **k))
        return r

    def at(self, r, t):
        return next(s for s in r["segments"] if s["a"] <= t < s["b"])

    def test_fester_versatz(self):
        en, de = film(5)
        for off in (0.3, 5.0, -2.0):
            with self.subTest(off):
                n = int(abs(off) * SR)
                r = self.sync(en, np.concatenate([np.zeros(n, np.float32), de]) if off > 0 else de[n:])
                for t in (10, 60, 140):
                    s = self.at(r, t)
                    self.assertEqual(s["src"], "de")
                    self.assertAlmostEqual(s["d"], off, delta=0.001)
                self.assertEqual(r["segments"][-1]["n1"], len(en))

    def test_anderes_logo_und_anderer_abspann(self):
        en, de = film(6)
        rng = np.random.default_rng(1)
        a, b = 25 * SR, 130 * SR
        noise = lambda n: (rng.standard_normal(n) * 0.05).astype(np.float32)
        r = self.sync(en, np.concatenate([noise(12 * SR), de[a:b], noise(15 * SR)]))
        for t in (40, 80, 120):
            self.assertAlmostEqual(self.at(r, t)["d"], 12 - 25, delta=0.001)
        for t in (5, 15, 140, 148):
            self.assertEqual(self.at(r, t)["src"], "en", f"bei {t} s")

    def test_pal(self):
        en, de = film(7)
        k = 25025 / 24000
        r = self.sync(en, np.interp(np.arange(int(len(de) / k)) * k, np.arange(len(de)), de))
        self.assertAlmostEqual(float(r["res"]["ratio"]), k, delta=2e-5)
        for t in (10, 75, 140):
            self.assertLess(abs(self.at(r, t)["d"]), 0.002)


if __name__ == "__main__":
    main()
