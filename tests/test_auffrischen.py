"""Eine Tonspur ohne Anpassen auffrischen: Pfeifton finden, entfernen, nichts verschieben."""
import os
from unittest import main

import numpy as np

from hilfe import SR, Fall, ffmpeg, film, write
from dubsplice import ff, refresh as RE, soundfix as SX


class Auffrischen(Fall):
    def ton(self, pfeif=0.0, brumm=0.0):
        x = np.asarray(film(4)[1][:90 * SR], np.float32)
        x = (x if x.ndim == 2 else np.stack([x, x], 1)).copy()
        t = np.arange(len(x)) / SR
        y = pfeif * np.sin(2 * np.pi * 9000 * t) + sum(brumm / k * np.sin(2 * np.pi * 50 * k * t) for k in (1, 2, 3, 5))
        return x + y.astype(np.float32)[:, None]

    def test_pfeifton(self):
        """Nur ein dauernder schmaler Ton zählt, Musik und Rauschen nicht"""
        t = np.arange(90 * 48000) / 48000
        rng = np.random.default_rng(1)
        noise = (rng.standard_normal(len(t)) * 0.02).astype(np.float32)
        tone = (0.01 * np.sin(2 * np.pi * 15625 * t)).astype(np.float32)
        got = SX.whistles([noise + tone], 48000)
        self.assertEqual([round(f) for f, *_ in got], [15625])
        self.assertEqual(SX.whistles([noise], 48000), [])
        self.assertEqual(SX.whistles([noise + tone * (t < 60)], 48000), [])         # zwei Drittel des Films: das ist Musik
        self.assertEqual(SX.whistles([noise * 1e-4 + tone * 1e-3], 48000), [])      # unhörbar leise

    def test_herkunft(self):
        """Der Zeilenton verrät die Fernsehnorm, auch wenn das Tempo seither geändert wurde"""
        for f, want in ((15625, "PAL."), (15734, "NTSC."), (14985, "PAL, seither verlangsamt"), (16405, "NTSC, seither beschleunigt")):
            self.assertIn(want, SX.origin(f))
        self.assertIsNone(SX.origin(9000))

    def test_film_ohne_anpassen(self):
        """Der Pfeifton verschwindet, der Rest bleibt an seinem Platz, die alte Spur und die Quelle bleiben"""
        a, b = write(self.path("laut.flac"), self.ton(0.02, 0.02)), write(self.path("rein.flac"), self.ton())
        ffmpeg("-f", "lavfi", "-t", "90", "-i", "color=s=64x36:r=5", "-i", a, "-map", "0", "-map", "1", "-c:v", "libx264", "-c:a", "flac", "-metadata:s:a:0", "language=ger", self.path("Film.mkv"))
        size = os.path.getsize(self.path("Film.mkv"))
        r = RE.build(self.path("Film.mkv"), 0, {"hum", "whistle"})
        self.assertIn("Pfeifton bei 9,00 kHz", RE.text(r))
        self.assertIn("etzbrummen", RE.text(r))
        i = ff.probe(r["out"])
        self.assertEqual((len(i["audio"]), i["audio"][0]["lang"], r["was"], size), (2, "ger", 1, os.path.getsize(self.path("Film.mkv"))))
        o, x, y = (SX._mono(p, k, SR)[:, 0] for p, k in ((r["out"], 0), (b, 0), (a, 0)))
        n = min(map(len, (o, x, y)))
        self.assertLess(abs(len(o) - len(x)), 50)
        err = lambda z: np.sqrt(np.mean((z[SR:n] - x[SR:n]) ** 2))
        self.assertLess(err(o), 0.4 * err(y))
        self.assertEqual(SX.whistles([o], SR), [])
        self.assertEqual(sorted(os.listdir(self.path("."))), ["Film - Ton aufgefrischt.mkv", "Film.mkv", "laut.flac", "rein.flac"])

    def test_nichts_zu_tun(self):
        p = write(self.path("rein.flac"), self.ton())
        with self.assertRaisesRegex(ValueError, "nichts zu tun"):
            RE.build(p, 0, {"hum", "whistle"})
        self.assertEqual(os.listdir(self.path(".")), ["rein.flac"])
        r = RE.build(p, 0, {"clicks"}, "light")
        self.assertTrue(r["out"].endswith("rein - Ton aufgefrischt.flac"))
        with self.assertRaises(ValueError):
            RE.build(p, 3)


if __name__ == "__main__":
    main()
