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

    def test_bessere_spur_derselben_datei(self):
        """Neben einer dumpfen Spur liegt eine gute derselben Sprache: vorschlagen. Kommentar, andere Sprache und kleine Unterschiede nicht."""
        from unittest import mock
        from hilfe import ffmpeg
        from dubsplice import control as CT, dubs as DU
        x = film(3)[1][:90 * SR]
        x = x / np.abs(x).max() * 0.7
        F, f = np.fft.rfft(x), np.fft.rfftfreq(len(x), 1 / SR)
        low = np.fft.irfft(np.where(f < 4000, F, 0), len(x)).astype(np.float32)
        a, b = write(self.path("d.flac"), low), write(self.path("g.flac"), x)
        def mka(name, langs, *more):
            ffmpeg("-i", a, "-i", b, "-map", "0:a", "-map", "1:a", "-c", "copy", "-metadata:s:a:0", "language=" + langs[0], "-metadata:s:a:1", "language=" + langs[1], *more, self.path(name))
            return self.path(name)
        both, kind = mka("zwei.mka", ("ger", "ger")), lambda what: mock.patch.object(DU, "kind", return_value=what)
        with mock.patch.object(CT, "voice", lambda y: np.ones(10, np.float32)), kind("same"):
            r = QL.better_track(both, 0)
            self.assertEqual(r["rel"], 1)
            self.assertIn("kHz", r["why"])
            self.assertIsNone(QL.better_track(both, 1))
            self.assertIsNone(QL.better_track(mka("fremd.mka", ("ger", "eng")), 0))
            self.assertIsNone(QL.better_track(mka("komm.mka", ("ger", "ger"), "-disposition:a:1", "comment"), 0))
            with kind("commentary"):
                self.assertIsNone(QL.better_track(both, 0))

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


class Aufgeblasen(Fall):
    def test_mono_in_fuenf_kanaelen(self):
        """Fünfmal dasselbe, auch verschieden laut und verschieden hell, ist Mono. Echtes 5.1 mit Stimme in der Mitte und Musik links und rechts nicht"""
        rng = np.random.default_rng(2)
        n = 16000 * 40
        a, b, c, d, e = (np.convolve(rng.normal(0, 0.1, n), np.ones(k) / k, "same") for k in (2, 3, 4, 5, 6))
        lfe = np.zeros(n)
        same = np.stack([a * 0.4, a * 0.4, a, lfe, np.convolve(a, [0.3, 0.2], "same"), a * 0.1], 1)
        self.assertGreater(QL._alike(same), QL.SAME)
        self.assertLess(QL._alike(np.stack([a + 0.3 * c, b + 0.3 * c, c, lfe, d, e], 1)), 0.5)
        self.assertGreater(QL._alike(np.stack([a, a, a, lfe, lfe, lfe], 1)), QL.SAME)               # hinten leer
        self.assertLess(QL._alike(np.stack([a, a, lfe, lfe, b, b], 1)), 0.5)                         # Mitte leer: hochgemischtes Stereo hat einen eigenen Hinweis


class Entrauscht(Fall):
    def test_nur_im_vergleich(self):
        """Viel stillere Pausen als in der anderen Spur desselben Films sind einen Hinweis wert, für sich allein sagen sie nichts"""
        r = lambda snr, lang="de", dur=5400: dict(snr=snr, lang=lang, heard=None, duration=dur, notes=[], silent=False)
        for xs, want in (([r(56), r(35)], [1, 0]), ([r(56)], [0]), ([r(56), r(50)], [0, 0]), ([r(40), r(20)], [0, 0]), ([r(56), r(35, "en")], [0, 0]), ([r(56), r(35, dur=3000)], [0, 0])):
            QL._scrubbed(xs)
            self.assertEqual([len(x["notes"]) for x in xs], want)


if __name__ == "__main__":
    main()
