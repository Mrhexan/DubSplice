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

    def test_hoerprobe(self):
        """Vorher, nachher und das Entfernte, ohne dass eine Datei neben dem Film entsteht. Ein Störton von Hand geht auch."""
        p = write(self.path("laut.flac"), self.ton(0.02))
        os.mkdir(self.path("probe"))
        r = RE.sample(p, 0, set(), "", 30.0, self.path("probe"), tones=[9000.0], length=5.0)
        self.assertEqual(r["told"], ["Störton bei 9000 Hz entfernt"])
        x, y, z = (SX._mono(self.path("probe", n + ".wav"), 0, SR)[:, 0] for n in ("vorher", "nachher", "entfernt"))
        self.assertEqual(len(x), len(y))
        F = np.abs(np.fft.rfft(z * np.hanning(len(z))))
        self.assertAlmostEqual(F.argmax() * SR / len(z), 9000, delta=2)              # entfernt wurde der Ton und sonst fast nichts
        self.assertGreater(F.max() ** 2, 0.2 * (F ** 2).sum())
        self.assertEqual(sorted(os.listdir(self.path("."))), ["laut.flac", "probe"])
        with self.assertRaisesRegex(ValueError, "Störton muss"):
            RE.sample(p, 0, set(), "", 30.0, self.path("probe"), tones=[5.0])

    def test_nur_ein_abschnitt(self):
        """Außerhalb des Abschnitts bleibt jeder Abtastwert, darin verschwindet der Ton"""
        p = write(self.path("laut.flac"), self.ton(0.02))
        r = RE.build(p, 0, set(), tones=[9000.0], spans=[(30.0, 40.0)])
        self.assertIn("0:00:30–0:00:40: Störton bei 9000 Hz entfernt", RE.text(r))
        x, y = (SX._mono(q, 0, SR)[:, 0] for q in (p, r["out"]))
        self.assertEqual(len(x), len(y))
        self.assertLess(np.abs(x[:30 * SR] - y[:30 * SR]).max(), 1e-4)
        self.assertLess(np.abs(x[40 * SR:] - y[40 * SR:]).max(), 1e-4)
        ton = lambda z: np.abs(np.fft.rfft(z[32 * SR:38 * SR] * np.hanning(6 * SR)))[9000 * 6]
        self.assertLess(ton(y), 0.05 * ton(x))
        with self.assertRaisesRegex(ValueError, "Abschnitt muss"):
            RE.build(p, 0, set(), tones=[9000.0], spans=[(500.0, 510.0)])

    def test_angaben(self):
        self.assertEqual((RE.tones("440, 9000"), RE.tones("49,8 Hz"), RE.tones("")), ([440.0, 9000.0], [49.8], []))
        self.assertEqual(RE.spans("0:10:00-0:12:30, 1:02:03 bis 1:02:09"), [(600.0, 750.0), (3723.0, 3729.0)])
        for bad in ("0:10:00", "0:12:00-0:10:00", "a-b", "0:01:00-0:02:00, 0:01:30-0:03:00"):
            with self.assertRaises(ValueError):
                RE.spans(bad)
        with self.assertRaises(ValueError):
            RE.tones("laut")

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
