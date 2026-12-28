"""Prüfwerkzeuge: Übergangsnote, Marker, Ordnerprüfung, 5.1-Ton, Brummen, Zwischenspeicher."""
import json
import os
import subprocess
import time
from unittest import TestCase, main, mock

import numpy as np
from hilfe import SR, Fall, write
from dubsplice import branding as B, cache as CA, diagnose as DG, doctor as DO, ff, markers as MK, quality as QL, transitions as TN


class DoppeltVerwendet(TestCase):
    def test_kleine_ueberschneidung_kostet_keinen_ton(self):
        """Überschneiden sich nur die Ränder zweier Stücke, bleibt der Synchronton. Ist ein Stück ganz doppelt und passt schlecht, kommt das Original"""
        from dubsplice import checks as CK
        S = lambda a, b, d: dict(src="de", a=float(a), b=float(b), d=float(d))
        for base, want in (([S(0, 60, 0), S(60, 90, -0.7)], "base"), ([S(0, 60, 0), S(60, 70, -20.0)], "en")):
            ctx = mock.Mock(video=False, envE=None, envG=None, G_dur=100.0)
            ctx.audio_sim.side_effect = lambda a, b, d: 0.9 if d == 0 else 0.45
            ctx.video_sim.return_value = None
            with mock.patch.object(CK, "Ctx", return_value=ctx), mock.patch.object(CK, "clear_hits", return_value=(np.zeros(4), np.arange(62.0, 88.0, 8.0))):
                got = [c for c in CK.find_checks(mock.Mock(), dict(E_dur=90.0, G_dur=100.0), base, lambda m: None) if c["kind"] == "dup"]
            self.assertEqual([(c["a"], c["default"]) for c in got], [(60.0, want)])

    def test_die_geraeusche_entscheiden(self):
        """Bestätigen sie das Stück, bleibt es. Bestätigen sie den Nachbarn, rückt es dorthin. Widersprechen sie, kommt das Original"""
        from dubsplice import checks as CK
        A = np.array
        self.assertEqual(CK.verdict(A([0.01, -0.02, 0.0, 0.9]), -5.0, [-4.4], 30), "ok")
        self.assertEqual(CK.verdict(A([0.58, 0.6, 0.59, 0.0]), -5.0, [-9.0, -4.4], 12), -4.4)
        self.assertEqual(CK.verdict(A([0.3, -1.1, 0.9, 0.0]), -5.0, [-9.0], 400), "no")
        self.assertEqual(CK.verdict(A([0.3, -1.1, 0.9, 0.0]), -5.0, [-9.0], 12), "ok")                      # kurz und uneinig
        self.assertEqual(CK.verdict(A([0.8, 0.81, 0.79, 0.0]), -5.0, [-9.0], 12), "no")
        self.assertEqual([CK.verdict(A([]), 0.0, [], n) for n in (8, 90)], ["ok", "no"])                   # nichts zu hören: kurz bleibt, lang braucht einen Beleg
        self.assertEqual(CK.unproven(A([0.02, 0.01, 0.02, 1.2]), A([2.0, 6.0, 12.0, 30.0]), 0.0, 40.0), [(14.0, 40.0)])          # belegt ist nur der Anfang
        self.assertEqual(CK.unproven(A([0.0, 0.0]), A([10.0, 28.0]), 0.0, 40.0), [])
        rng = np.random.default_rng(3)
        x = rng.normal(size=40 * 8000).astype(np.float32) * 0.1
        hits = CK.clear_hits((x, np.roll(x, 4000)), 5.0, 30.0, 0.0)
        self.assertGreater(len(hits), 5)
        self.assertAlmostEqual(float(np.median(hits)), 0.5, delta=0.01)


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
        with open(MK.save(self.path("film.mkv"), pts, "llc"), encoding="utf-8") as f:
            d = json.load(f)
        self.assertEqual((os.path.basename(f.name), d["mediaFileName"], d["cutSegments"][0]), ("film-proj.llc", "film.mkv", dict(start=5.0, end=10.0, name="Ton | daneben")))
        self.assertTrue(all(s["end"] > s["start"] for s in d["cutSegments"]))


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
        # Telefonstimme neben breiter Musik: Früher galt der Klang der Seiten
        tinny = QL.judge(dict(base, surround=good, treble=4900.0, sides=17300.0))["minus"][0]
        self.assertIn("Stimmen nur bis 4,9 kHz", tinny[1])
        self.assertNotIn("Stimmen", QL.judge(dict(base, surround=good, treble=4900.0, sides=6000.0))["minus"][0][1])

    def test_51_misst_die_mitte(self):
        """Vorn rauschfreie, breite Musik, in der Mitte die Stimme nur bis 4 kHz: Gewertet wird die Stimme"""
        n, rng = SR * 60, np.random.default_rng(3)
        env = (np.sin(np.arange(n) / SR * 2 * np.pi * 0.9) > 0).astype(np.float32)
        wide = rng.normal(0, 0.02, n) * env
        f = np.fft.rfftfreq(n, 1 / SR); X = np.fft.rfft(rng.normal(0, 0.2, n) * env); X[f > 4000] = 0
        talk = np.fft.irfft(X, n)
        x = np.stack([wide, wide * 0.9, talk, wide * 0.1, wide * 0.3, wide * 0.3], 1).astype(np.float32)
        p = self.path("51.wav")
        subprocess.run([ff.FFMPEG, "-v", "error", "-y", "-f", "f32le", "-ar", str(SR), "-ac", "6", "-i", "pipe:0", "-c:a", "pcm_s24le", p], input=x.tobytes(), check=True)
        r = QL.measure(p)
        self.assertLess(r["treble"], 6000)
        self.assertGreater(r["sides"], 12000)

    def test_brummen(self):
        rng, n = np.random.default_rng(3), 36 * SR
        t = np.arange(n) / SR
        x = rng.standard_normal(n) * 0.01 * (1 + (t % 6 < 3) * 5)
        self.assertIsNone(QL._hum(self.pieces(np.stack([x, x], 1))))
        hum = sum(np.sin(2 * np.pi * 50 * k * t) * 0.01 / k for k in (1, 2, 3, 5))
        self.assertEqual(QL._hum(self.pieces(np.stack([x + hum] * 2, 1)))[0], 50)


class Technik(Fall):
    def test_nur_gewuenschte_sprachen(self):
        from hilfe import O
        info = dict(audio=[dict(rel=0, lang="eng", flags=[]), dict(rel=1, lang="fre", flags=[]), dict(rel=2, lang="und", flags=[])], subs=[dict(rel=0, lang="ger", default=False, flags=[]), dict(rel=1, lang="spa", default=False, flags=[])])
        plan = O.plan_tracks(dict(info, video=[]), [("x", "ger", "Deutsch")])
        (a, b), gone = O.only_langs(plan, info, "de,en")
        self.assertEqual(([x["rel"] for x in a], [x["rel"] for x in b], gone), ([None, 0, 2], [0], 2))          # ohne Angabe bleibt

    def test_ruecksicht_und_eigener_ordner(self):
        import subprocess
        import sys
        from hilfe import ROOT
        code = "from dubsplice import ff, analysis as A; n = ff.cores(); ff.set_gentle(True); print(n, ff.cores(), A._workers()); import os; print(os.getpriority(0, 0) if os.name != 'nt' else 10)"
        out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split()          # eigener Prozess: die Priorität bleibt sonst
        self.assertEqual(int(out[1]), max(1, int(out[0]) // 2))
        self.assertGreaterEqual(int(out[3]), 10)
        os.makedirs(self.path("DubSplice-Daten"))
        from dubsplice import ff
        with mock.patch.object(ff, "app_dir", return_value=self.dir), mock.patch.dict(os.environ):
            os.environ.pop("APPDATA", None)
            self.assertEqual(B.data_dir(), self.path("DubSplice-Daten"))
            self.assertEqual(ff.data_root(), self.path("DubSplice-Daten"))

    def test_verschieben_und_kanal_beim_abspielen(self):
        from hilfe import ffmpeg
        from dubsplice import ff
        t = np.arange(12 * SR) / SR
        beep = np.where((t >= 5) & (t < 5.2), np.sin(2 * np.pi * 1000 * t) * 0.5, 0)
        p = write(self.path("k.flac"), np.stack([beep, np.zeros(len(t))], 1))
        for shift, ch, want in ((0, None, 2.0), (0.4, None, 2.4), (-0.4, None, 1.6), (0, 0, 2.0), (0, 1, None)):          # der Ausschnitt beginnt 3 s vor der Stelle
            with open(self.path("c.mp4"), "wb") as f:
                f.write(DO.clip(p, 0, 6.0, shift=shift, ch=ch))
            x = np.abs(ff.read_all_mono(self.path("c.mp4"), 0, 8000))
            got = None if x.max() < 0.05 else int(np.argmax(x > 0.1)) / 8000
            if want is None:
                self.assertIsNone(got)
            else:
                self.assertAlmostEqual(got, want, delta=0.06, msg=(shift, ch))
        self.assertRaises(DO.DoctorError, DO.clip, p, 0, 6.0, ch=5)

    def test_vertauschte_seiten(self):
        rng, n = np.random.default_rng(4), 60 * SR
        l, r, v = (np.convolve(rng.standard_normal(n), np.ones(12) / 12, "same") * 0.2 for _ in range(3))
        write(self.path("o.flac"), np.stack([l + v, r + v], 1))
        ffm = lambda a, b, name: __import__("hilfe").ffmpeg("-i", self.path("o.flac"), "-i", write(self.path("d.flac"), np.stack([a + v, b + v], 1)), "-map", "1:a", "-map", "0:a", "-c", "copy", self.path(name))
        ffm(l, r, "gut.mka")
        ffm(r, l, "falsch.mka")
        self.assertIs(DO._swapped(self.path("gut.mka"), 0, 1, 60.0, 0.0), False)
        self.assertIs(DO._swapped(self.path("falsch.mka"), 0, 1, 60.0, 0.0), True)
        v = -v                                   # nur umgepolt ist nicht vertauscht (Lifepod), vertauscht und umgepolt schon
        ffm(-l, -r, "gepolt.mka")
        ffm(-r, -l, "beides.mka")
        self.assertIs(DO._swapped(self.path("gepolt.mka"), 0, 1, 60.0, 0.0), False)
        self.assertIs(DO._swapped(self.path("beides.mka"), 0, 1, 60.0, 0.0), True)

    def test_spektrogramm(self):
        from dubsplice import spectrum as SX
        t = np.arange(4 * 24000) / 24000
        a = SX.picture(np.sin(2 * np.pi * 500 * t), 24000, 200, 100)
        b = SX.picture(np.sin(2 * np.pi * 6000 * t), 24000, 200, 100)
        self.assertEqual(a.shape, (100, 200, 3))
        row = lambda x: int(x.sum((1, 2)).argmax())
        self.assertGreater(row(a), row(b))                              # hohe Töne stehen weiter oben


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
