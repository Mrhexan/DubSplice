"""Tonspuren bewerten: bekannte Mängel in künstlichen Spuren, Reihenfolge, falsche Sprache."""
from unittest import main, mock

import numpy as np
from hilfe import SR, Fall, film, job, run, write
from dubsplice import diagnose as DG, pipeline as PL, quality as QL


class Bewerten(Fall):
    def test_maengel(self):
        x = film(3)[1][:90 * SR]
        x = x / np.abs(x).max() * 0.7
        rng = np.random.default_rng(1)
        F, f = np.fft.rfft(x), np.fft.rfftfreq(len(x), 1 / SR)
        low = np.fft.irfft(np.where(f < 4000, F, 0), len(x)).astype(np.float32)
        hiss = rng.standard_normal(len(x)).astype(np.float32) * 0.0056
        r = {n: QL.measure(write(self.path(n + ".flac"), y)) for n, y in dict(
            gut=x, dumpf=low + hiss, rauschen=x + 2 * hiss, laut=np.clip(x * 4, -1, 1), verdreht=np.stack([x, -x], 1), mono=np.stack([x, x], 1), schief=np.stack([x, x * 0.3], 1),
            stumm=x * 0).items()}
        j = {n: QL.judge(v) for n, v in r.items()}
        text = {n: " ".join(m[1] for m in v["minus"]) for n, v in j.items()}
        self.assertEqual((j["gut"]["grade"], text["gut"]), ("gut", ""))
        self.assertAlmostEqual(r["dumpf"]["treble"], 4000, delta=100)       # das Rauschen darüber zählt nicht als Klang
        self.assertIn("Leichtes Rauschen", text["dumpf"])
        self.assertIn("Deutliches Rauschen", text["rauschen"])
        self.assertIn("übersteuert", text["laut"])
        self.assertIn("verdreht", text["verdreht"])
        self.assertIn("lauter", text["schief"])
        self.assertIn("Mono", " ".join(j["mono"]["notes"]))
        self.assertEqual(j["stumm"]["grade"], "stumm")
        best = QL.rate([(self.path("dumpf.flac"), 0), (self.path("gut.flac"), 0)], lang=False)
        self.assertTrue(best[0]["path"].endswith("gut.flac"))
        self.assertIn("Beste Wahl: gut.flac", QL.lines(best)[-1])

    def test_falsche_sprache(self):
        self.assertEqual(QL.other_language(("en", 0.97), "de"), "Englisch")
        for heard, want in ((("de", 1.0), "de"), (("en", 0.6), "de"), (("no", 0.95), "da"), (None, "de")):
            self.assertIsNone(QL.other_language(heard, want))
        en, de = film(5)
        j = job(write(self.path("a.flac"), en), write(self.path("b.flac"), de), self.path("o"), dialog_check=True, save_project=False)
        asked = []
        with mock.patch.object(QL, "language", return_value=("en", 0.98)):
            with self.assertRaises(PL.ff.Cancelled):                     # „Nein“ bricht vor der Analyse ab
                PL.run_job(j, lambda m: None, lambda d: None, ask=lambda q: asked.append(q))
            r, log = run(j)
        self.assertIn("klingt nach Englisch, eingestellt ist Deutsch", asked[0])
        self.assertIn("klingt nach Englisch", " ".join(DG.lines(r["res"]["diagnose"])))


if __name__ == "__main__":
    main()
