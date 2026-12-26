"""5.1-Spur aus Original und Stereo-Synchronfassung."""
import json
from unittest import main

import numpy as np
from hilfe import Fall, ffmpeg, SR
from dubsplice import ff, surround as SU

DB = lambda x: 10 * np.log10(float((x ** 2).mean()) + 1e-12)


class Raumklang(Fall):
    def setUp(self):
        """40 s: Musik in den äußeren Kanälen, englische Stimme im Center, deutsche Stimme mit derselben Musik in Stereo."""
        super().setUp()
        r, n = np.random.default_rng(3), 40 * SR
        t = np.arange(n) / SR

        def music(k):
            x = sum(np.sin(2 * np.pi * f * t + r.uniform(0, 6)) * np.repeat(r.random(n // 9600 + 1), 9600)[:n] for f in 110 * 2 ** (r.integers(0, 40, 8) / 12))
            return (x * 0.02 + r.standard_normal(n) * 0.004).astype(np.float32)

        def voice():
            v = np.convolve(r.standard_normal(n), np.ones(12) / 12, "same") * np.repeat(r.random(n // 7200 + 1) > 0.4, 7200)[:n]
            return (v * 0.3).astype(np.float32)
        self.M = np.stack([music(k) for k in range(4)], 1)
        self.eng, self.deu = voice(), voice()
        O = np.stack([self.M[:, 0], self.M[:, 1], self.eng, 0.02 * np.sin(2 * np.pi * 45 * t), self.M[:, 2], self.M[:, 3]], 1).astype("<f4")
        S = (np.stack([self.M[:, 0] + 0.7 * self.M[:, 2], self.M[:, 1] + 0.7 * self.M[:, 3]], 1) * 0.6 + 0.4 * self.deu[:, None]).astype("<f4")
        self.O = O
        for name, x, ch in (("o", O, 6), ("s", S, 2)):
            ffmpeg("-f", "f32le", "-ar", str(SR), "-ac", str(ch), "-i", "pipe:0", "-c:a", "flac", self.path(name + ".flac"), data=x.tobytes())
        ffmpeg("-f", "lavfi", "-t", "40", "-i", "color=s=64x36:r=5", "-i", self.path("s.flac"), "-i", self.path("o.flac"), "-map", "0:v", "-map", "1:a", "-map", "2:a", "-c:v", "libx264", "-c:a", "copy",
               "-metadata:s:a:0", "language=ger", "-metadata:s:a:1", "language=eng", self.path("Film.mkv"))

    def test_stimme_in_die_mitte_raum_vom_original(self):
        with open(self.path("Film.dubsplice.json"), "w", encoding="utf-8") as f:
            json.dump(dict(segs=[dict(src="de", a=0, b=30, d=0), dict(src="en", a=30, b=40)]), f)
        r = SU.build(self.path("Film.mkv"))
        i = ff.probe(r["out"])
        self.assertEqual([(a["lang"], a["channels"], a["default"]) for a in i["audio"]], [("ger", 6, True), ("ger", 2, False), ("eng", 6, False)])
        ffmpeg("-i", r["out"], "-map", "0:a:0", "-f", "f32le", self.path("neu.pcm"))
        x = np.fromfile(self.path("neu.pcm"), np.float32).reshape(-1, 6)
        k = int(np.argmax(np.correlate(x[SR:SR + 6000, 0], self.O[SR + 1000:SR + 5000, 0], "valid"))) - 1000                    # Verzögerung des Kodierers
        x, a, b = x[k:] if k > 0 else x, 3 * SR, 28 * SR
        for c in (0, 1, 4, 5):
            self.assertLess(DB(x[a:b, c] - self.O[a:b, c]) - DB(self.O[a:b, c]), -12, c)
        v = self.deu[a:b]
        g = float(np.dot(x[a:b, 2], v) / np.dot(v, v))
        rest = x[a:b, 2] - g * v
        self.assertGreater(g, 0.2)
        self.assertLess(DB(rest) - DB(g * v), -9)                                            # kaum noch Musik neben der Stimme
        self.assertLess(abs(np.corrcoef(rest, self.eng[a:b])[0, 1]), 0.05)                   # nichts von der englischen Stimme
        a, b = 32 * SR, 38 * SR
        self.assertGreater(np.corrcoef(x[a:b, 2], self.eng[a:b])[0, 1], 0.95)                # im Original laufende Stellen behalten ihren Center
        self.assertIn("5.1", SU.told(r))

    def test_was_nicht_geht(self):
        ffmpeg("-i", self.path("Film.mkv"), "-map", "0:v", "-map", "0:a:0", "-c", "copy", self.path("nur.mkv"))
        with self.assertRaisesRegex(ValueError, "keine 5.1-Spur"):
            SU.build(self.path("nur.mkv"))
        with self.assertRaisesRegex(ValueError, "keine Stereo-Spur"):
            SU.build(self.path("Film.mkv"), "fr")


if __name__ == "__main__":
    main()
