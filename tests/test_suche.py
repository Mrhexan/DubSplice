"""Mitschrift und Suche, kurze Aussetzer, Überblendung nach Klang, Art der Fassung."""
import os
from unittest import main, mock

import numpy as np
from hilfe import SR, Fall, film, job, run, write
from test_diagnose import Befunde, de
from test_fassungen import voice
from dubsplice import branding as B, cache as CA, checks as CK, control as CT, dna, dubs as DU, ff, losses as LS, pipeline as PL, transcript as TS


class Suche(Fall):
    def setUp(self):
        super().setUp()
        p = mock.patch.object(B, "data_dir", return_value=self.path("daten"))
        p.start()
        self.addCleanup(p.stop)

    def test_ton_wiederfinden(self):
        (a, _), (b, _) = voice(1, 320), voice(2, 320)
        poor = np.convolve(a, np.ones(3) / 3, "same") * 0.4 + np.random.default_rng(1).standard_normal(len(a)) * 0.003
        up = lambda x: np.repeat(x, SR // DU.SR)
        fa, fb = write(self.path("a.flac"), up(a)), write(self.path("b.flac"), up(b))
        clip = write(self.path("k.flac"), up(poor[100 * DU.SR:106 * DU.SR]))
        got = dna.search(clip, [fa, fb])
        self.assertEqual([p for _, p, *_ in got], [fa])
        self.assertAlmostEqual(got[0][3], 100.0, delta=0.1)
        self.assertEqual(len(os.listdir(CA.folder())), 2)                           # beide Filme gemerkt, das kurze Stück nicht
        n = int(8 * dna.HZ)
        fast = dna.shape(fa)[2500:2500 + n]
        i = np.linspace(0, n - 1, int(n / 1.0427))
        pal = np.stack([np.interp(i, np.arange(n), fast[:, k].astype(float)) for k in range(6)], 1)
        self.assertGreater(dna.find_any(pal, dna.shape(fa))[0], dna.FOUND)          # auch im PAL-Tempo

    def test_mitschrift_nebeneinander(self):
        A = [(10.0, 12.0, "Hello there"), (20.0, 22.0, "Where is he?"), (30.0, 31.0, "Gone.")]
        G = [(10.2, 12.5, "Guten Tag"), (20.1, 21.0, "Wo"), (21.0, 22.2, "ist er?"), (50.0, 51.0, "Nur auf Deutsch")]
        self.assertEqual(TS.pair(A, G), [(10.0, "Hello there", "Guten Tag"), (20.0, "Where is he?", "Wo ist er?"), (30.0, "Gone.", ""), (50.0, "", "Nur auf Deutsch")])

    def test_untertitel_gegen_ton(self):
        said = [(10.0, 12.0, "Wir haben noch Sauerstoff für fünf Tage"), (20.0, 22.0, "Der Kapitän ist verschwunden"), (30.0, 32.0, "Mach sofort die Luke zu")]
        same = [(10.1, 12.0, "Wir haben noch Sauerstoff\nfür fünf Tage."), (20.0, 22.0, "<i>Der Kapitän ist verschwunden!</i>"), (30.0, 32.0, "Mach die Luke zu!")]
        other = [(10.1, 12.0, "Die Luft reicht bis Freitag."), (20.0, 22.0, "Niemand findet ihn mehr."), (30.0, 32.0, "Schließ endlich ab, Mann!")]
        self.assertGreater(TS.agreement(same, said)[0], 0.95)
        share, odd = TS.agreement(other, said)
        self.assertLess(share, 0.2)
        self.assertEqual(len(odd), 3)

    def test_satz_suchen(self):
        lines = [(1.0, 2.0, "Guten Morgen"), (5.0, 7.0, "Wo ist denn der"), (7.0, 9.0, "goldene Schlüssel geblieben?"), (12.0, 13.0, "Keine Ahnung")]
        info = dict(audio=[dict(rel=0, lang="ger")])
        with mock.patch.object(TS, "write", return_value=lines), mock.patch.object(ff, "probe", return_value=info):
            got = TS.search(["x.mkv"], "wo ist der goldene Schlüssel")
            self.assertEqual((got[0][0], got[0][3]), (1.0, 5.0))                    # über zwei Zeilen
            self.assertEqual(TS.search(["x.mkv"], "völlig anderer Satz hier"), [])


class Aussetzer(Fall):
    def test_nur_schlagartige(self):
        rng = np.random.default_rng(1)
        E = rng.standard_normal(60 * 8000).astype(np.float32) * 0.05
        G = np.concatenate([np.zeros(16000, np.float32), rng.standard_normal(60 * 8000).astype(np.float32) * 0.05])
        T = lambda t: int((t + 2) * 8000)
        G[T(10):T(10.2)] = 0                                                        # Abriss
        fade = np.concatenate([np.linspace(1, 0, 4000), np.zeros(3200), np.linspace(0, 1, 4000)])
        G[T(20):T(20) + len(fade)] *= fade ** 2                                     # ausgeblendet
        G[T(30):T(30.3)] = 0
        E[30 * 8000:int(30.3 * 8000)] = 0                                           # auch im Original still
        got = LS.dropouts(E, G, [dict(src="de", a=0.0, b=60.0, d=2.0)])
        self.assertEqual([(round(a, 1), round(b, 1)) for a, b in got], [(12.0, 12.2)])

    def test_im_auftrag_gefuellt(self):
        en, de_ = film(6)
        bad = de_.copy()
        loud = lambda x, a, b: float(x[a:b].std()) > 0.03
        k = next(k for k in range(40 * SR, 100 * SR, SR // 4) if loud(en, k, k + SR // 5) and loud(de_, k - SR // 10, k) and loud(de_, k + SR // 5, k + SR // 3))
        bad[k:k + SR // 5] = 0
        a, b = write(self.path("en.flac"), en), write(self.path("de.flac"), bad)
        r, log = run(job(a, b, self.path("o"), save_project=False))
        y = ff.read_all_mono(r["output"], 0, SR)
        self.assertGreater(float(y[k + SR // 50:k + SR // 5 - SR // 50].std()), 0.005, [x for x in log if "Aussetzer" in x])
        self.assertTrue(any("Kurze Aussetzer" in x for x in log))


class Ueberblendung(Fall):
    def test_laenger_nur_in_der_pause(self):
        hz = CK.ENV_HZ
        eE = np.full(200 * hz, -40.0, np.float32)
        eG = np.where(np.arange(300 * hz) < 100 * hz, -40.0, -25.0).astype(np.float32)             # nach dem Sprung ist der Hintergrund lauter
        segs = lambda: [dict(src="de", a=0.0, b=50.0, d=0.0, xf=0.02), dict(src="de", a=50.0, b=100.0, d=70.0, xf=0.02)]
        calm, busy = np.zeros(int(300 * CT.HZ)), np.ones(int(300 * CT.HZ))
        s = segs()
        PL._soft_cuts(dict(envE=eE, envG=eG, voices=(calm, calm)), s)
        self.assertGreater(s[1]["xf"], 0.2)
        s = segs()
        PL._soft_cuts(dict(envE=eE, envG=eG, voices=(busy, busy)), s)
        self.assertEqual(s[1]["xf"], 0.02)                                         # mitten im Satz bleibt sie kurz
        s = segs()
        PL._soft_cuts(dict(envE=eE, envG=np.full(300 * hz, -40.0, np.float32), voices=(calm, calm)), s)
        self.assertEqual(s[1]["xf"], 0.02)                                         # kein Unterschied, kein Grund


class Fassung(Fall):
    def test_art_der_fassung(self):
        en = lambda a, b: dict(src="en", a=a, b=b, gain=0.0)
        short = [de(0, 100, 0), en(100, 110), de(110, 300, -10), en(300, 320), de(320, 600, -30), en(600, 615), de(615, 1000, -45)]
        titles = lambda res, segs=None: " ".join(x["title"] for x in Befunde().find(res, segs))
        self.assertIn("gekürzt: 3 Szenen fehlen, zusammen 45 s", titles({}, short))
        self.assertIn("ist länger: 3 zusätzliche Szenen", titles(dict(unused_de=[(100, 130), (300, 340), (500, 520)])))
        self.assertNotIn("Fassung ist", titles({}))
        self.assertIn("80 statt 60", titles(dict(grades=[60, 80])))


if __name__ == "__main__":
    main()
