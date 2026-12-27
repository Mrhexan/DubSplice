"""Werkzeuge für eine Tonspur: Jedes findet seinen Fehler, behebt ihn an seinem Platz und lässt sauberen Ton in Ruhe."""
import os
from unittest import main

import numpy as np

from hilfe import SR, Fall, ffmpeg, write
from dubsplice import ff, filetools as FT, soundfix as SX, soundtools as TO


def speech(secs, seed=1):
    """Silben: gefärbtes Rauschen und Töne mit wechselnder Lautstärke"""
    r, out = np.random.default_rng(seed), []
    while sum(map(len, out)) < secs * SR:
        n = int(r.uniform(0.12, 0.35) * SR)
        t = np.arange(n) / SR
        f = r.uniform(110, 220)
        x = sum(np.sin(2 * np.pi * f * k * t + r.uniform(0, 6)) / k for k in range(1, 12)) + 0.2 * r.normal(size=n)
        out += [x * np.hanning(n) * r.uniform(0.04, 0.12), r.normal(size=int(r.uniform(0.02, 0.1) * SR)) * 0.002]
    return np.concatenate(out)[:int(secs * SR)].astype(np.float32)


def two(x):
    return np.stack([x, x], 1).astype(np.float32)


class Ton(Fall):
    def go(self, tool, x, **q):
        write(self.path("a.flac"), x if x.ndim == 2 else two(x))
        r = FT.run(tool, self.path("a.flac"), q)
        return r, (self.read(r["out"]) if r.get("out") else None)

    def read(self, p):
        r = ff.run([ff.FFMPEG, "-v", "error", "-i", p, "-f", "f32le", "-y", self.path("r.raw")])
        del r
        x = np.fromfile(self.path("r.raw"), np.float32).reshape(-1, 2)
        os.remove(self.path("r.raw"))
        return x

    def test_aussetzer(self):
        x = speech(30)
        y = x.copy()
        for t, ms in ((5.03, 40), (12.4, 120), (20.0, 15)):
            i = int(t * SR)
            while abs(y[i - 400:i]).max() < 0.02 or abs(y[i + SR * ms // 1000:i + SR * ms // 1000 + 400]).max() < 0.02:
                i += 100
            y[i:i + SR * ms // 1000] = 0
        r, z = self.go("patch", y)
        self.assertIn("3 Aussetzer geschlossen", r["text"])
        self.assertEqual(len(z), len(y))
        n = SR // 200
        v = np.abs(z[:len(z) // n * n, 0]).reshape(-1, n).max(1)
        self.assertGreater(v[200:-200].min(), 2e-5)                                 # nirgends mehr ganz still
        self.assertGreater(np.isclose(z[:, 0], y, atol=2e-3).mean(), 0.9)            # der Rest bleibt
        self.assertIsNone(self.go("patch", x)[0]["out"])

    def test_dehnen(self):
        """Gedehnt wird ohne Tonhöhenwechsel, Anfang und Ende passen an den übrigen Ton"""
        t = np.arange(6000) / SR
        x = two(0.3 * np.sin(2 * np.pi * 440 * t))
        y = TO._stretch(x, 8000, SR)
        F = np.abs(np.fft.rfft(y[:, 0] * np.hanning(8000), 1 << 16))
        self.assertAlmostEqual(F.argmax() * SR / (1 << 16), 440, delta=12)
        self.assertEqual(len(y), 8000)
        self.assertTrue(np.allclose(y[:100], x[:100]) and np.allclose(y[-100:], x[-100:]))

    def test_pegelwechsel(self):
        x = speech(600)
        y = x.copy()
        y[300 * SR:] *= 0.35                                                       # ab der Mitte 9 dB leiser
        r, z = self.go("even", y)
        lev = lambda a, u, w: 20 * np.log10(np.sqrt((a[u * SR:w * SR] ** 2).mean()))
        self.assertLess(abs(lev(z[:, 0], 60, 200) - lev(z[:, 0], 400, 560)), 5)
        self.assertGreater(abs(lev(y, 60, 200) - lev(y, 400, 560)), 8)
        self.assertLessEqual(np.abs(z).max(), 1.0)
        y = x.copy()
        y[300 * SR:330 * SR] *= 3                                                   # eine laute Szene ist kein Fehler
        self.assertIsNone(self.go("even", y)[0]["out"])

    def test_kanal(self):
        x = two(speech(60))
        self.assertIsNone(self.go("channel", x)[0]["out"])
        r = np.random.default_rng(3)
        for i in r.integers(1000, len(x) - 1000, 900):
            x[i, 1] += r.choice([-0.5, 0.5])
        g, z = self.go("channel", x)
        self.assertIn("rechts ist jetzt eine Kopie von links", g["text"])
        self.assertTrue(np.allclose(z[:, 0], z[:, 1]) and np.allclose(z[:, 0], x[:, 0], atol=1e-4))

    def test_knackser(self):
        x = speech(40)
        y = x.copy()
        for t in (5.0, 15.0, 25.0):
            y[int(t * SR)] += 0.7
        r, _ = self.go("clicks", y, look=True)
        self.assertEqual(len(r["lines"]), 3, r)
        r, z = self.go("clicks", y, keep="0:15")
        self.assertIn("2 Knackser entfernt, 1 behalten", r["text"])
        d = lambda t: abs(z[int(t * SR), 0] - x[int(t * SR)])
        self.assertTrue(d(5) < 0.1 and d(25) < 0.1 and d(15) > 0.5, (d(5), d(15), d(25)))
        self.assertIsNone(self.go("clicks", x)[0]["out"])

    def test_s_laute(self):
        r = np.random.default_rng(2)
        x = speech(30)
        F = np.fft.rfft(r.normal(size=SR // 5))
        f = np.fft.rfftfreq(SR // 5, 1 / SR)
        hiss = np.fft.irfft(F * ((f > 5000) & (f < 9500)), SR // 5) * 0.4 * np.hanning(SR // 5)
        y = x.copy()
        for t in range(2, 28, 3):
            y[t * SR:t * SR + SR // 5] = hiss
        g, z = self.go("deess", y, level="strong")
        self.assertIn("gezähmt", g["text"])
        e = lambda a, t: np.sqrt((a[t * SR:t * SR + SR // 5] ** 2).mean())
        self.assertLess(e(z[:, 0], 5), 0.6 * e(y, 5))
        self.assertLess(np.sqrt(((z[6 * SR:7 * SR, 0] - y[6 * SR:7 * SR]) ** 2).mean()), 0.12 * np.sqrt((y[6 * SR:7 * SR] ** 2).mean()))

    def test_stft_ohne_eingriff(self):
        """Verstärkung 1 heißt: jeder Wert bleibt, auch über die Grenzen der Rechenstücke"""
        x = two(speech(70))
        y = x.copy()
        TO._stft(y, SR, lambda S, f: np.ones_like(S), lambda *a: None, "")
        self.assertLess(np.abs(y - x).max(), 1e-4)

    def test_nach_einem_fehler_ist_alles_frei(self):
        """Bricht ein Werkzeug ab, darf nichts den Ton offen halten: Windows löscht offene Dateien nicht, und statt der Meldung käme ein Zugriffsfehler"""
        import shutil
        import weakref
        from unittest import mock
        from dubsplice import soundtools as SO
        write(self.path("a.flac"), np.zeros((SR * 4, 2), np.float32))
        seen, gone = [], []

        def raw(*a, real=SO._raw, **k):
            x = real(*a, **k)
            seen.append(weakref.ref(x))
            return x

        def rmtree(*a, real=shutil.rmtree, **k):
            gone.append([r() is None for r in seen])
            return real(*a, **k)

        def work(x, sr, say):
            part = x[:100]
            raise kind(f"{len(part)} Werte")
        for kind in (FT.ToolError, ff.Cancelled):
            seen.clear(), gone.clear()
            with mock.patch.object(SO, "_raw", raw), mock.patch.object(shutil, "rmtree", rmtree), self.assertRaises(kind):
                SO._edit(self.path("a.flac"), {}, lambda *a: None, "x", work)
            self.assertIn([True], gone)
            self.assertNotIn([False], gone)

    def test_geraeusch_lernen(self):
        r = np.random.default_rng(5)
        x = speech(40)
        x[:4 * SR] = 0
        noise = np.convolve(r.normal(size=len(x) + 63), np.hanning(64), "valid") * 0.0015
        g, z = self.go("template", x + noise, start="0:00:01", end="0:00:03", level="strong")
        e = lambda a: np.sqrt((a ** 2).mean())
        self.assertLess(e(z[2 * SR:3 * SR, 0]), 0.35 * e(noise[2 * SR:3 * SR]))
        self.assertGreater(np.corrcoef(z[10 * SR:20 * SR, 0], x[10 * SR:20 * SR])[0, 1], 0.98)
        with self.assertRaises(ValueError):
            self.go("template", x, start="0:00:01", end="0:00:03")                   # dort ist es still

    def test_echo(self):
        x = speech(60)
        d = int(0.18 * SR)
        y = x.copy()
        y[d:] += 0.5 * x[:-d]
        r, z = self.go("echo", y)
        self.assertIn("180 ms", r["text"])
        self.assertLess(np.sqrt(((z[SR:, 0] - x[SR:]) ** 2).mean()), 0.35 * np.sqrt(((y - x)[SR:] ** 2).mean()))
        self.assertIsNone(self.go("echo", x)[0]["out"])

    def test_nachtmodus(self):
        x = speech(40) * 0.25
        x[20 * SR:22 * SR] += np.random.default_rng(1).normal(size=2 * SR) * 0.25
        write(self.path("a.flac"), two(x))
        ffmpeg("-f", "lavfi", "-t", "40", "-i", "color=s=64x36:r=5", "-i", self.path("a.flac"), "-map", "0", "-map", "1", "-c:v", "libx264", "-c:a", "flac", "-metadata:s:a:0", "language=ger", "-disposition:a:0", "default", self.path("Film.mkv"))
        r = FT.run("night", self.path("Film.mkv"), {})
        i = ff.probe(r["out"])["audio"]
        self.assertEqual([(a["title"], a["default"]) for a in i], [("", True), ("Deutsch Nachtmodus", False)])
        z = SX._mono(r["out"], 1, 8000)[:, 0]
        e = lambda a, u, w, sr: 20 * np.log10(np.sqrt((a[int(u * sr):int(w * sr)] ** 2).mean()))
        self.assertLess(e(z, 20.2, 21.8, 8000) - e(z, 10, 19, 8000), e(x, 20.2, 21.8, SR) - e(x, 10, 19, SR) - 5)

    def test_tempo_am_zeilenton(self):
        """0,5 % zu schnell: gemessen am Zeilenton, eine einzelne Tondatei lässt sich berichtigen"""
        sr = 48000
        t = np.arange(90 * sr) / sr
        r = np.random.default_rng(1)
        x = (r.normal(size=len(t)) * 0.02 + 0.01 * np.sin(2 * np.pi * 15625 * 1.005 * t)).astype(np.float32)
        ffmpeg("-f", "f32le", "-ar", str(sr), "-ac", "1", "-i", "pipe:0", self.path("a.flac"), data=x.tobytes())
        g = FT.run("speed", self.path("a.flac"), {})
        self.assertIn("PAL", g["lines"][0])
        self.assertIn("+0,50 %", g["lines"][1])
        self.assertIn("Gleichlauf: schwankt um 0,0", g["lines"][2])
        g = FT.run("speed", self.path("a.flac"), dict(fix=True))
        self.assertAlmostEqual(TO._line(g["out"], 0, 90)[0], 15625, delta=2)
        s = FT.run("scan", self.path("."), {})
        self.assertIn("In keinem der 0", s["text"])

    def test_stimmung(self):
        sr = 16000
        t = np.arange(30 * sr) / sr
        for cent in (0, 30, -30):
            x = sum(np.sin(2 * np.pi * 440 * 2 ** ((n + cent / 100) / 12) * t) for n in (-9, -5, 0, 3, 7)) * 0.1
            self.assertAlmostEqual(TO.tuning([x + np.random.default_rng(1).normal(size=len(t)) * 1e-3], sr)[0], cent, delta=2)


if __name__ == "__main__":
    main()
