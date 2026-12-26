"""Schwankendes Tempo begradigen."""
from unittest import main

import numpy as np
from hilfe import Fall, ffmpeg, film, SR, write
from dubsync import align as AL, analysis as A, ff, warp as W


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

    def test_gleichmaessiges_tempo_bleibt(self):
        r = W.straighten(self.ref, 0, write(self.path("de.flac"), self.de), 0)
        self.assertIsNone(AL.check_pair(self.ref, 0, self.path("de.flac"), 0)["sway"])
        self.assertIsNone(r["out"])
        self.assertIn("nicht nötig", W.told(r))


if __name__ == "__main__":
    main()
