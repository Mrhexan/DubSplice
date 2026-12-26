"""Schwankendes Tempo begradigen."""
from unittest import main

import numpy as np
from hilfe import Fall, ffmpeg, film, SR, write
from dubsplice import align as AL, analysis as A, ff, warp as W


class Begradigen(Fall):
    def setUp(self):
        super().setUp()
        xs = [film(k) for k in (11, 12, 13)]
        self.en, self.de = (np.concatenate([x[k] for x in xs]) for k in (0, 1))
        self.ref = write(self.path("ref.flac"), self.en)

    def test_wechselndes_tempo(self):
        """Die Aufnahme läuft erst 4 % zu schnell, dann 5 % zu langsam. Danach passt sie überall mit demselben Versatz, das Bild läuft mit."""
        n = len(self.de) / SR
        t = np.arange(0, n, 0.01)                                            # Zeit im Film -> Zeit auf dem Band
        v = np.interp(t, [0, 180, 200, 340, 360, n], [1 / 1.04, 1 / 1.04, 1.05, 1.05, 1.0, 1.0])
        band = np.concatenate([[0], np.cumsum(v[:-1]) * 0.01])
        y = np.arange(int(band[-1] * SR)) / SR
        x = np.interp(np.interp(y, band, t) * SR, np.arange(len(self.de)), self.de).astype(np.float32)
        write(self.path("x.flac"), x)
        marks = "+".join(f"between(t,{np.interp(s, t, band):.3f},{np.interp(s, t, band) + 1:.3f})" for s in (60, 270, 420))
        ffmpeg("-f", "lavfi", "-i", f"color=black:s=64x64:r=25:d={y[-1]:.2f}", "-i", self.path("x.flac"), "-vf", f"drawbox=c=white:t=fill:enable='{marks}'", "-c:v", "libx264", "-g", "25", "-bf", "2", "-c:a", "copy",
               "-metadata:s:a:0", "language=ger", self.path("band.mkv"))
        got = AL.check_pair(self.ref, 0, self.path("band.mkv"), 0)            # schon der Schnelltest sagt es
        self.assertIsNotNone(got["sway"])
        self.assertIn("Tempo der Aufnahme schwankt", got["text"])
        r = W.straighten(self.ref, 0, self.path("band.mkv"), 0)
        self.assertLess(r["low"], 0.965)
        self.assertGreater(r["high"], 1.03)
        self.assertIn("schwankte", W.told(r))
        CE, CG = (A.coarse_feat(A.features(ff.read_all_mono(p, 0, A.AN_SR))) for p in (self.ref, r["out"]))
        p = AL.anchors(CE, CG, 3000)
        self.assertGreater(len(p), 18)
        d = np.array([x for _, x in p])
        self.assertLess(np.percentile(np.abs(d - np.median(d)), 90), 0.35)     # vorher lief sie bis zu 9 s auseinander
        import subprocess
        b = subprocess.run([ff.FFMPEG, "-v", "error", "-i", r["out"], "-vf", "fps=25,scale=1:1,format=gray", "-f", "rawvideo", "-"], capture_output=True, check=True).stdout
        on = [k / 25 for k in range(1, len(b)) if b[k] > 128 >= b[k - 1]]
        self.assertEqual(len(on), 3)
        for got, want in zip(on, (60, 270, 420)):
            self.assertAlmostEqual(got - float(np.median(d)), want, delta=0.4)
        self.assertEqual(ff.probe(r["out"])["audio"][0]["lang"], "ger")

    def test_langer_film_passt_unter_windows(self):
        """Zwei Stunden mit ständig wanderndem Tempo: Der Befehl bleibt kurz genug, und das Bild liegt höchstens ein, zwei Bilder neben dem Ton."""
        r = np.random.default_rng(3)
        t = np.arange(0, 7200, 6.0)
        for size, most in ((0.004, 0.025), (0.015, 0.08), (0.03, 0.2)):
            w = 3.0 + np.concatenate([[0], np.cumsum(6.0 * (1.0 + 0.02 * np.sin(t[:-1] / 300) + r.normal(0, size, len(t) - 1)))])
            f = W._formula(t, w, 0.25)
            self.assertLessEqual(len(f), W.LONGEST)
            x = np.arange(0, t[-1], 1.7)
            first, rest = f.split(";")
            self.assertEqual(first, "st(0,TS*TB-0.2500)")
            got = eval(rest.replace("ld(0)", "x").replace("max(", "np.maximum("), {"np": np, "x": x})
            k = np.append(np.arange(0, t[-1], 5.0), t[-1])
            self.assertLess(np.abs(got + w[0] - np.interp(x, k, np.interp(k, t, w))).max(), most)

    def test_viele_knicke_nimmt_ffmpeg_an(self):
        """ffmpeg lehnt mehr als knapp hundert Summanden hintereinander ab, der begradigte Film kam dann nie zustande."""
        t = np.arange(0, 7200, 6.0)
        w = np.concatenate([[0], np.cumsum(6.0 * (1.0 + 0.03 * np.sin(np.arange(len(t) - 1) / 2)))])
        f = W._formula(t, w, 0.0)
        self.assertGreater(f.count("max("), 150)
        ffmpeg("-f", "lavfi", "-i", "color=s=64x64:r=5:d=2", "-c:v", "libx264", self.path("k.mkv"))
        ffmpeg("-i", self.path("k.mkv"), "-c", "copy", "-bsf:v", f"setts=ts='{f.replace(';', ';(', 1)})/TB'", self.path("l.mkv"))

    def test_viele_kleine_schnitte(self):
        """Gleichmäßig 4 % schneller, aber alle paar Sekunden fehlt etwas (Actionfilm, für das Fernsehen gekürzt): Das ist kein schwankendes Tempo."""
        cut = np.concatenate([self.de[int(a * SR):int((a + 14 - c) * SR)] for a, c in zip(range(0, int(len(self.de) / SR) - 14, 14), [0, .7, 0, 1.2, .5, 0, 0, .9] * 9)])
        fast = np.interp(np.arange(0, len(cut), 1.0427), np.arange(len(cut)), cut).astype(np.float32)
        r = W.straighten(self.ref, 0, write(self.path("de.flac"), fast), 0)
        self.assertIsNone(r["out"], (r["low"], r["high"]))

    def test_gleichmaessiges_tempo_bleibt(self):
        r = W.straighten(self.ref, 0, write(self.path("de.flac"), self.de), 0)
        self.assertIsNone(AL.check_pair(self.ref, 0, self.path("de.flac"), 0)["sway"])
        self.assertIsNone(r["out"])
        self.assertIn("nicht nötig", W.told(r))


if __name__ == "__main__":
    main()
