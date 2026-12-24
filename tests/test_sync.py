"""Synchronisation an künstlichen Filmen mit bekannter Wahrheit (Zeiten in Sekunden)."""
from unittest import main

import numpy as np
from hilfe import SR, Fall, ff, film, job, run, run_job, write
from dubsync.pipeline import check_pair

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

    def test_ganze_spur_verschieben(self):
        en, de = film(5)
        a = self.sync(en, de)
        x = ff.read_all_mono(a["output"], 0, SR)
        b = self.sync(en, de, shift_ms=250, out_name="v")
        y = ff.read_all_mono(b["output"], 0, SR)
        self.assertAlmostEqual(self.at(b, 60)["d"], self.at(a, 60)["d"] - 0.25, delta=1e-6)
        n = SR // 4
        np.testing.assert_allclose(y[20 * SR + n:100 * SR + n], x[20 * SR:100 * SR], atol=1e-5)
        self.assertEqual(len(x), len(y))
        with self.assertRaisesRegex(RuntimeError, "2000"):
            self.sync(en, de, shift_ms=3000)

    def test_gleicher_film(self):
        en, de = film(5)
        p = [write(self.path(n), x) for n, x in (("a.flac", en), ("b.flac", de), ("c.flac", film(6)[1]))]
        self.assertEqual(check_pair(p[0], 0, p[1], 0)["verdict"], "same")
        self.assertEqual(check_pair(p[0], 0, p[2], 0)["verdict"], "different")

    def test_falsches_paar_fragt_vor_der_analyse(self):
        a, b = write(self.path("a.flac"), film(5)[0]), write(self.path("b.flac"), film(6)[1])
        asked, steps = [], []
        with self.assertRaises(ff.Cancelled):
            run_job(job(a, b, self.path("o")), lambda m: None, lambda d: steps.append(d["step"]), ask=lambda q: asked.append(q))
        self.assertIn("nicht derselbe Film", asked[0])
        self.assertNotIn("Fehlende Szenen suchen", steps)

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
