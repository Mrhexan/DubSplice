"""Eingesetzte Stücke im Klang angleichen: gelernt wird nur echter Unterschied, ohne Zeitversatz und ohne hörbare Blockgrenzen."""
from unittest import main

import numpy as np
from hilfe import SR, Fall, ff, film, job, run, write
from dubsync import match as MA


def tilt(x, db_at_8k):
    """Höhen ab 1 kHz gleichmäßig absenken oder anheben."""
    f = np.fft.rfftfreq(len(x), 1 / SR)
    g = 10 ** (np.clip(np.log2(np.maximum(f, 1) / 1000), 0, 3.5) * db_at_8k / 3 / 20)
    return np.fft.irfft(np.fft.rfft(x) * g, len(x)).astype(np.float32)


def level(x, lo, hi):
    p = np.abs(np.fft.rfft(x * np.hanning(len(x)))) ** 2
    f = np.fft.rfftfreq(len(x), 1 / SR)
    return 10 * np.log10(p[(f > lo) & (f < hi)].mean())


class Klang(Fall):
    def learn(self, dub, src):
        cut = lambda x: lambda t, n: x[int(t * SR):int((t + n) * SR), None]
        return MA.learn(cut(dub), cut(src), [(t, 0.0) for t in np.arange(2, 145, 2.0)], SR)

    def test_lernt_nur_echten_unterschied(self):
        en, de = film(5)
        self.assertIsNone(self.learn(de, en))                               # gleiche Quelle, andere Stimmen: nichts zu tun
        t = self.learn(tilt(de, -9), en)
        self.assertIsNone(t.noise)
        self.assertAlmostEqual(np.interp(8000, t.bands, t.tone), -9, delta=2)
        rng = np.random.default_rng(2)
        t = self.learn(de + rng.standard_normal(len(de)).astype(np.float32) * 0.02, en)
        self.assertIsNotNone(t.noise)
        h = t.hum(0, 5 * SR)
        self.assertAlmostEqual(20 * np.log10(level(h, 3000, 8000) is not None and h.std() / 0.02), 0, delta=4)

    def test_dumpfe_fassung_aufhellen(self):
        """Die ganze Synchronspur wird oben wieder so hell wie das Original, eine normale bleibt unangetastet."""
        en, de = film(5)
        dumpf = tilt(de, -8)
        a, b = write(self.path("en.flac"), en), write(self.path("de.flac"), dumpf)
        r, log = run(job(a, b, self.path("o"), clearer=True))
        self.assertIn("aufgehellt", r["res"]["tone"])
        y, orig = ff.read_all_mono(r["output"], 0, SR), ff.read_all_mono(b, 0, SR)
        w = slice(20 * SR, 130 * SR)
        hell = lambda x: level(x[w], 5000, 8000) - level(x[w], 400, 1200)
        self.assertGreater(hell(y) - hell(orig), 4)
        self.assertLess(abs(hell(y) - hell(de)), 3)
        cut = lambda x: lambda t, n: x[int(t * SR):int((t + n) * SR), None]
        self.assertIsNone(MA.clearer(cut(en), cut(de), [(t, 0.0) for t in np.arange(2, 145, 2.0)], SR))

    def test_kein_versatz_und_nahtlos(self):
        t = MA.Tone(MA.BANDS, np.where(MA.BANDS > 3000, -8.0, 0.0), np.full(len(MA.BANDS), -60.0), SR)
        x = np.zeros((6000, 2), np.float32)
        x[3000] = 1
        y = t.shape(np.pad(x, ((t.half, t.half), (0, 0))))
        self.assertEqual((y.shape, int(np.abs(y[:, 0]).argmax())), (x.shape, 3000))
        whole = t.hum(100000, 40000)
        np.testing.assert_allclose(np.concatenate([t.hum(100000, 7000), t.hum(107000, 33000)]), whole, atol=1e-6)

    def test_im_auftrag(self):
        """Der Synchronfassung fehlen 8 s, und sie klingt dumpfer: Das eingesetzte Stück muss so dumpf klingen wie der Rest."""
        en, de = film(5)
        dub = tilt(de, -10)
        en_p, de_p = write(self.path("en.flac"), en), write(self.path("de.flac"), np.concatenate([dub[:70 * SR], dub[78 * SR:]]))
        got = {}
        for on in (True, False):
            r, log = run(job(en_p, de_p, self.path(f"o{on}"), match_sound=on, save_project=False))
            s = next(s for s in r["segments"] if s["src"] == "en" and s["a"] < 74 < s["b"])
            x = ff.read_all_mono(r["output"], 0, SR)[int((s["a"] + 0.5) * SR):int((s["b"] - 0.5) * SR)]
            ref = en[int((s["a"] + 0.5) * SR):int((s["b"] - 0.5) * SR)]
            got[on] = (level(x, 5000, 9000) - level(x, 400, 1000)) - (level(ref, 5000, 9000) - level(ref, 400, 1000))
            self.assertEqual(any("im Klang angeglichen" in t for t in log), on)
            k = np.fft.irfft(np.fft.rfft(x, 1 << 20) * np.conj(np.fft.rfft(ref, 1 << 20)))
            self.assertLessEqual(abs((int(k.argmax()) + (1 << 19)) % (1 << 20) - (1 << 19)), 1)       # auf den Wert genau an derselben Stelle
        self.assertAlmostEqual(got[False], 0, delta=0.5)
        self.assertLess(got[True], -6)


if __name__ == "__main__":
    main()
