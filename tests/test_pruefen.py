"""Prüfwerkzeuge: Übergangsnote, Marker, Ordnerprüfung, 5.1-Ton, Brummen, Zwischenspeicher."""
import os
import time
from unittest import main, mock

import numpy as np
from hilfe import SR, Fall, write
from dubsync import branding as B, cache as CA, diagnose as DG, doctor as DO, markers as MK, quality as QL, transitions as TN


class Uebergaenge(Fall):
    def test_note(self):
        rng, n = np.random.default_rng(1), 40 * TN.SR
        ref = rng.standard_normal(n).astype(np.float32) * 0.02
        t = np.arange(n) / TN.SR
        dub = ref.copy()
        dub[t >= 10] *= 12                                              # hier wird der Hintergrund lauter, im Original nicht
        k = np.ones(20) / 20
        dub[t >= 20] = np.convolve(ref[t >= 20], k, "same") * 12 * 3     # und hier dumpf
        both = ref.copy()
        both[t >= 30] *= 10
        dub[t >= 30] = both[t >= 30]
        ref2 = ref.copy()
        ref2[t >= 30] *= 10
        segs = [dict(src="de", a=0.0, b=5.0, d=0.0), dict(src="de", a=5.0, b=10.0, d=1.0), dict(src="en", a=10.0, b=20.0), dict(src="de", a=20.0, b=30.0, d=2.0), dict(src="en", a=30.0, b=40.0)]
        r = {x["t"]: x for x in TN.rate(dub, ref2, segs)}
        self.assertEqual(r[5.0]["points"], 100)                         # Schnitt, den man nicht hört
        self.assertLess(r[10.0]["points"], 60)
        self.assertIn("Klangfarbe wechselt", r[20.0]["why"])
        self.assertEqual(TN.rate(ref2, ref2, segs)[-1]["points"], 100)   # wechselt auch im Original
        self.assertIn("auffällig", TN.summary(list(r.values())))

    def test_guter_uebergang_hebt_den_verdacht_auf(self):
        from test_diagnose import Befunde, de
        segs = [de(0, 100, 0), de(100, 200, 5, level_jump=12.0), de(200, 1000, 9, level_jump=14.0)]
        x = Befunde().find(dict(cuts=[dict(t=100, points=95, why=[]), dict(t=200, points=30, why=["Klangfarbe wechselt"])]), segs)
        self.assertEqual([(i["level"], i["places"]) for i in x], [(DG.LISTEN, [[200.0, 200.0]])])


class Marker(Fall):
    ITEMS = [dict(level=1, title="Ton | daneben", places=[[65.0, 70.0], [3600.5, 3600.5]]), dict(level=0, title="Info", places=[[5.0, 6.0]])]

    def test_formate(self):
        pts = MK.points(self.ITEMS, 60.0)                               # die Datei beginnt eine Minute später
        self.assertEqual([(a, b) for a, b, *_ in pts], [(5.0, 10.0), (3540.5, 3540.5)])
        self.assertEqual(MK.text(pts, "audacity").splitlines()[0], "5.000\t10.000\tTon | daneben")
        e = MK.text(pts, "edl", 25)
        self.assertIn("00:00:05:00 00:00:10:00 00:00:05:00 00:00:10:00", e)
        self.assertIn("|M:Ton / daneben |D:125", e)
        self.assertIn("00:59:00:12", e)
        with open(MK.save(self.path("film.mkv"), pts, "csv"), encoding="utf-8-sig") as f:
            self.assertIn("Ton | daneben;Anhören", f.read())


class Ordner(Fall):
    def grade(self, total, lufs=-20.0, sync=95):
        return dict(total=total, lufs=lufs, items=[], parts=[dict(name=p, points=sync if p == "Synchronität" else 95) for p in DO.PARTS])

    def test_ausreisser_und_verschlechterung(self):
        for n in "abcde":
            open(self.path(n + ".mkv"), "w").close()
        r = {"a": self.grade(95), "b": self.grade(94), "c": self.grade(95, -31.0), "d": self.grade(70, sync=40), "e": self.grade(93)}
        look = lambda p: r[os.path.basename(p)[0]]
        with mock.patch.object(DO, "check", look):
            text = "\n".join(DO.many(self.dir))
            self.assertIn("c.mkv ist 11 dB leiser", text)
            self.assertIn("d.mkv hat bei „Synchronität“ nur 40", text)
            self.assertNotIn("Schlechter", text)
            r["a"] = self.grade(80, sync=70)
            text = "\n".join(DO.many(self.dir))
        self.assertIn("Schlechter als beim letzten Mal: a.mkv (95 → 80; Synchronität 95 → 70)", text)
        self.assertEqual(text.count("Schlechter"), 1)


class Klang(Fall):
    def pieces(self, x):
        return [x[i:i + 6 * SR].astype(np.float32) for i in range(0, len(x) - 6 * SR + 1, 6 * SR)]

    def test_raumklang(self):
        rng, n = np.random.default_rng(2), 36 * SR
        band = lambda lo, hi, g: np.fft.irfft(np.where((f := np.fft.rfftfreq(n, 1 / SR)) >= lo, np.where(f <= hi, 1, 0), 0) * np.fft.rfft(rng.standard_normal(n)), n) * g
        talk, bass, l, r, bl, br = band(300, 3000, 0.4), band(30, 100, 2.0), band(100, 9000, 0.05), band(100, 9000, 0.05), band(100, 9000, 0.03), band(100, 9000, 0.03)
        good = QL._surround(self.pieces(np.stack([l, r, talk, bass, bl, br], 1)))
        self.assertTrue(good["center"] > 0 and good["bass"] < -10 and good["mix"] > -2, good)
        swapped = QL._surround(self.pieces(np.stack([l, talk, r, bl, bass, br], 1)))
        self.assertGreater(swapped["bass"], 3)
        empty = QL._surround(self.pieces(np.stack([talk, talk, talk * 1e-3, bass, bl, br], 1)))
        self.assertLess(empty["center"], -20)
        gone = QL._surround(self.pieces(np.stack([talk, -talk, talk * 0, bass, talk * -1.41, talk * 1.41], 1)))
        self.assertLess(gone["mix"], -4)
        base = dict(lost=0, treble=18000, hiss=None, clips=0, corr=None, bitrate=0, codec="flac", channels=6, lra=10, lufs=-20)
        self.assertIn("vertauscht", QL.judge(dict(base, surround=swapped))["minus"][0][1])
        self.assertEqual(QL.judge(dict(base, surround=good))["minus"], [])

    def test_brummen(self):
        rng, n = np.random.default_rng(3), 36 * SR
        t = np.arange(n) / SR
        x = rng.standard_normal(n) * 0.01 * (1 + (t % 6 < 3) * 5)
        self.assertIsNone(QL._hum(self.pieces(np.stack([x, x], 1))))
        hum = sum(np.sin(2 * np.pi * 50 * k * t) * 0.01 / k for k in (1, 2, 3, 5))
        self.assertEqual(QL._hum(self.pieces(np.stack([x + hum] * 2, 1)))[0], 50)


class Speicher(Fall):
    def setUp(self):
        super().setUp()
        p = mock.patch.object(B, "data_dir", return_value=self.path("daten"))
        p.start()
        self.addCleanup(p.stop)

    def test_merken_und_aufraeumen(self):
        f = write(self.path("geheimer name.wav"), np.zeros(SR, np.float32))
        self.assertIsNone(CA.get(f, "x"))
        CA.put(f, "x", a=np.arange(5))
        self.assertEqual(list(CA.get(f, "x")["a"]), [0, 1, 2, 3, 4])
        self.assertNotIn("geheim", " ".join(os.listdir(CA.folder())))
        os.rename(f, self.path("anders.wav"))
        self.assertIsNotNone(CA.get(self.path("anders.wav"), "x"))       # am Inhalt erkannt, nicht am Namen
        with open(self.path("anders.wav"), "ab") as h:
            h.write(b"neu")
        self.assertIsNone(CA.get(self.path("anders.wav"), "x"))
        g = write(self.path("b.wav"), np.ones(SR, np.float32))
        CA.put(g, "x", a=np.arange(9))
        old = CA._file(g, "x")
        os.utime(old, (time.time() + 50, time.time() + 50))
        self.assertEqual(CA.tidy(os.path.getsize(old)), 1)               # das zuletzt Gebrauchte bleibt
        self.assertIsNotNone(CA.get(g, "x"))
        with open(old, "wb") as h:
            h.write(b"kaputt")
        self.assertIsNone(CA.get(g, "x"))


if __name__ == "__main__":
    main()
