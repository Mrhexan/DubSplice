"""Eingesetzte Stücke im Klang angleichen: gelernt wird nur echter Unterschied, ohne Zeitversatz und ohne hörbare Blockgrenzen."""
from unittest import main

import numpy as np
from hilfe import SR, Fall, ff, film, job, run, write
from dubsplice import match as MA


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

    def test_hinweis_auf_dumpfen_ton(self):
        """Nicht eingeschaltet, aber nötig: Der Bericht schlägt das Aufhellen vor. Bei normalem Klang sagt er nichts."""
        en, de = film(5)
        a = write(self.path("en.flac"), en)
        for n, x, want in (("dumpf", tilt(de, -9), True), ("normal", de, False)):
            r, log = run(job(a, write(self.path(n + ".flac"), x), self.path(n)))
            self.assertEqual(any("dumpfer als das Original" in t for t in log), want, n)
            self.assertNotIn("aufgehellt", r["res"].get("tone") or "")

    def test_hoehen_vom_original(self):
        """Der Synchronspur fehlt alles oberhalb von 5 kHz. An Stellen ohne Sprache kommt es vom Original dazu, in Dialogen und bei fremdem Ton nicht."""
        from dubsplice import air as AI, control as CT
        rng, n = np.random.default_rng(12), 60 * SR
        beat = np.repeat(rng.uniform(0.02, 1.0, 60 * 5), SR // 5)[:n]
        ref = (rng.normal(0, 0.1, n) * beat).astype(np.float32)
        F = np.fft.rfft(ref)
        F[np.fft.rfftfreq(n, 1 / SR) > 5000] = 0
        dub = (np.fft.irfft(F, n) * 0.5 + rng.normal(0, 2e-4, n)).astype(np.float32)
        dub[40 * SR:] = rng.normal(0, 0.02, 20 * SR)                              # hier läuft etwas anderes
        talk = np.zeros(int(61 * CT.HZ))
        talk[int(20 * CT.HZ):int(30 * CT.HZ)] = 1
        read = lambda x: lambda t, k: x[int(t * SR):int(t * SR) + k]
        low = lambda x: x.reshape(-1, SR // 8000).mean(1)
        segs, log = [dict(src="de", a=0.0, b=60.0, d=0.0)], []
        air = AI.plan(read(ref), read(dub), low(ref), low(dub), segs, talk, 60, 60, SR, log.append)
        self.assertIsNotNone(air, log)

        class Stream:
            def read(self, i, k):
                x = np.zeros((k, 1), np.float32)
                u, w = max(0, i), min(n, i + k)
                x[u - i:w - i, 0] = ref[u:w]
                return x
        got = np.zeros(n, np.float32)
        for i in range(0, n, 5 * SR):
            x = air.take(Stream(), i, 5 * SR)
            if x is not None:
                got[i:i + 5 * SR] = x[:, 0]
        for u, w, on in ((5, 17, True), (20, 30, False), (44, 58, False)):
            self.assertEqual(level(got[u * SR:w * SR], 8000, 14000) > level(ref[u * SR:w * SR], 8000, 14000) - 9, on, (u, w))
        self.assertAlmostEqual(level(got[5 * SR:17 * SR], 8000, 14000), level(ref[5 * SR:17 * SR] * 0.5, 8000, 14000), delta=2.5)     # so laut wie die Synchronspur
        whole = air.take(Stream(), 6 * SR, 4 * SR)
        np.testing.assert_allclose(np.concatenate([air.take(Stream(), 6 * SR, SR), air.take(Stream(), 7 * SR, 3 * SR)]), whole, atol=1e-6)      # nahtlos
        self.assertIsNone(AI.plan(read(ref), read(ref), low(ref), low(ref), segs, talk, 60, 60, SR, log.append))              # nichts zu holen

    def test_entrauschen_macht_keine_loecher(self):
        """Eine leise, aber hörbare Stelle bleibt als Grund stehen, lautes Rauschen sinkt weiter deutlich."""
        from dubsplice import restore as RS
        rng = np.random.default_rng(13)
        db = lambda x: 20 * np.log10(np.sqrt((x ** 2).mean()) + 1e-12)
        x = rng.normal(0, 10 ** (-60 / 20), (30 * SR, 1)).astype(np.float32)
        x[10 * SR:15 * SR] += 0.05 * np.sin(np.arange(5 * SR) / 20)[:, None]
        y = RS.denoise(x, SR, "strong")
        self.assertGreater(min(db(y[i:i + SR // 10]) for i in range(SR, 29 * SR, SR // 10)), -65)
        z = rng.normal(0, 10 ** (-40 / 20), (30 * SR, 1)).astype(np.float32)
        z[10 * SR:15 * SR] += 0.3 * np.sin(np.arange(5 * SR) / 20)[:, None]
        self.assertLess(db(RS.denoise(z, SR, "strong")[20 * SR:28 * SR]), -50)

    def test_klang_auswaehlen(self):
        """Proben einer Stelle: gleich laut, gleich lang, die helle ist heller. Die gewählte wird zum Auftrag mit demselben Schnitt."""
        import json
        import wave
        from unittest import mock
        from dubsplice import refill as RF, soundlab as SL
        en, de = film(5)
        dumpf = tilt(de, -9) + np.random.default_rng(3).normal(0, 2e-3, len(de)).astype(np.float32)
        a, b = write(self.path("en.flac"), en), write(self.path("de.flac"), dumpf)
        with open(self.path("film.dubsplice.json"), "w", encoding="utf-8") as f:
            json.dump(dict(job=dict(en_path=a, de_path=b, en_track=0, de_track=0, out_dir=self.dir, ref_lang="en", adj_lang="de"), ratio=[1, 1], E_dur=150.0, G_dur=150.0,
                           segs=[dict(src="de", a=0.0, b=100.0, d=0.0, gain=0.0), dict(src="en", a=100.0, b=150.0, d=0.0, gain=0.0)]), f)
        out = self.path("film.mkv")
        with mock.patch.object(SL.AI, "plan", return_value=None):
            got = {x["key"]: x["path"] for x in SL.make(out, 50, self.path("proben"))}
        self.assertEqual([k for k in got if k != "clicks"], ["raw", "light", "bright", "strong", "orig"])                   # ohne geliehene Höhen keine Probe dafür
        y = {}
        for k, p in got.items():
            with wave.open(p) as w:
                y[k] = np.frombuffer(w.readframes(w.getnframes()), "<i2").reshape(-1, 2) / 32768
        self.assertEqual({len(x) for x in y.values()}, {int(SL.SECS * SR)})
        loud = [SL.integrated_loudness(x.astype(np.float32), SR) for x in y.values()]
        self.assertLess(max(loud) - min(loud), 0.6)
        hell = lambda x: level(x[:, 0], 4000, 8000) - level(x[:, 0], 400, 1200)
        self.assertGreater(hell(y["bright"]), hell(y["light"]) + 3)
        with self.assertRaisesRegex(SL.LabError, "kaum Ton der Synchronfassung"):
            SL.make(out, 120, self.path("proben"))
        with self.assertRaises(SL.LabError):
            SL.changes("gibtsnicht")
        j = RF.job(out, [], SL.changes("strong"))
        self.assertEqual((j.restore, j.clearer, j.air), ("strong", True, False))
        with open(j.project_file, encoding="utf-8") as f:
            self.assertEqual(len(json.load(f)["segs"]), 2)

    def test_kurze_ruecksprunge_lesen_nicht_neu(self):
        """Ruhiger Ton aus der Nähe: Der Puffer reicht weit genug zurück, die Datei wird nicht jedes Mal von vorn gelesen."""
        from unittest import mock
        en, de = film(5)
        a, b = write(self.path("en.flac"), en), write(self.path("de.flac"), de)
        from dubsplice import cutlist as CL
        seen = []

        def rooms(segs, res):
            """Alle 10 s eine halbe Sekunde Ton von 25 s weiter vorn"""
            out = []
            for k in range(3, 14):
                out += [dict(segs[0], a=(k - 1) * 10 + 0.5 if out else 0.0, b=k * 10.0), dict(segs[0], a=k * 10.0, b=k * 10 + 0.5, d=-25.0, room=True)]
            out.append(dict(segs[0], a=130.5, b=segs[-1]["b"]))
            segs[:] = out
            return len(out) // 2
        old = ff.SeekStream.read

        def read(s, start, n):
            x = old(s, start, n)
            seen.append((s.label, s.reopens))
            return x
        with mock.patch.object(CL.LS, "bridge", rooms), mock.patch.object(ff.SeekStream, "read", read):
            r, _ = run(job(a, b, self.path("o"), boost="ref"))
        self.assertEqual(sum(bool(s.get("room")) for s in r["segments"]), 11)
        self.assertEqual(max(n for label, n in seen if label == "Anzupassen"), 0)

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



class Gezielt(Fall):
    def ton(self, brumm=0.0, base=50.2, links=1.0, secs=150):
        en, de = film(6)
        x = np.asarray(de[:secs * SR], np.float32)
        x = (x if x.ndim == 2 else np.stack([x, x], 1)).copy()
        t = np.arange(len(x)) / SR
        for k in (1, 2, 3, 5):
            x += (brumm / k * np.sin(2 * np.pi * k * base * t)).astype(np.float32)[:, None]
        x[:, 0] *= links
        return x

    def test_brummen(self):
        """Nur echtes Brummen wird gefunden, auch wenn das Band nicht genau läuft, und nur das verschwindet."""
        from dubsplice import soundfix as SX
        laut, rein = write(self.path("b.flac"), self.ton(0.02)), write(self.path("r.flac"), self.ton())
        i = ff.probe(laut)["audio"][0]
        self.assertEqual(SX.hum(SX._mono(rein, 0, SX.LOW)[:, 0]), [])
        got = SX.hum(SX._mono(laut, 0, SX.LOW)[:, 0])
        self.assertAlmostEqual(got[0][0], 50.2, delta=0.15)
        flt, told = SX.plan(laut, 0, i, {"hum"})
        self.assertIn("Netzbrummen bei 50,", told[0])
        SX.apply(laut, 0, i, flt, self.path("o.flac"))
        a, b, o = (SX._mono(self.path(n), 0, 8000)[:, 0] for n in ("r.flac", "b.flac", "o.flac"))
        self.assertEqual(len(a), len(o))
        self.assertLess(np.sqrt(np.mean((o - a)[8000:] ** 2)), 0.3 * np.sqrt(np.mean((b - a)[8000:] ** 2)))
        self.assertEqual(SX.plan(rein, 0, i, {"hum"})[0], [])

    def test_balance(self):
        from dubsplice import soundfix as SX
        p = write(self.path("s.flac"), self.ton(links=0.6))
        i = ff.probe(p)["audio"][0]
        self.assertAlmostEqual(SX.balance(SX._mono(p, 0, 8000, (), 2)), 20 * np.log10(0.6), delta=0.2)
        SX.apply(p, 0, i, SX.plan(p, 0, i, {"balance"})[0], self.path("o.flac"))
        x = SX._mono(self.path("o.flac"), 0, 8000, (), 2)
        self.assertAlmostEqual(20 * np.log10(np.sqrt((x[:, 0] ** 2).mean() / (x[:, 1] ** 2).mean())), 0.0, delta=0.2)
        self.assertIsNone(SX.balance(SX._mono(write(self.path("g.flac"), self.ton()), 0, 8000, (), 2)))

    def test_aufhellen_in_bloecken(self):
        """Egal, wie der Ton in Blöcke fällt: Das Ergebnis ist dasselbe, auch mit Abschnitten und gedämpften S-Lauten. Ohne scharfe Laute bleibt alles, wie es ist."""
        B, rng = MA.BANDS, np.random.default_rng(1)
        lift = lambda v: np.where((B > 2500) & (B < 12000), float(v), 0.0)
        t = MA.Bright(B, lift(5), SR, [(1.0, lift(2)), (3.0, lift(8))], sharp=-6.0)
        x = (rng.standard_normal((5 * SR, 2)) * 0.05).astype(np.float32)
        x[2 * SR:2 * SR + SR // 5] += (0.3 * np.sin(2 * np.pi * 7000 * np.arange(SR // 5) / SR))[:, None].astype(np.float32)
        full = np.pad(x, ((t.half, t.half), (0, 0)))
        whole = t.shape(full, 0)
        self.assertEqual(len(whole), len(x))
        parts = np.concatenate([t.shape(full[a:a + 30000 + 2 * t.half], a) for a in range(0, len(x), 30000)])
        self.assertLess(float(np.abs(parts - whole).max()), 1e-4)
        hart = MA.Bright(B, lift(5), SR, [(1.0, lift(2)), (3.0, lift(8))])
        h = np.pad(x, ((hart.half, hart.half), (0, 0)))
        roh = hart.shape(h, 0)
        e = lambda y, a, b: float(np.sqrt((y[a:b] ** 2).mean()))
        self.assertLess(e(whole, 2 * SR, 2 * SR + SR // 5), 0.7 * e(roh, 2 * SR, 2 * SR + SR // 5))
        still = MA.Bright(B, lift(5), SR, sharp=60.0)
        self.assertLess(float(np.abs(still.shape(np.pad(x, ((still.half, still.half), (0, 0)))) - MA.Tone(B, lift(5), None, SR).shape(np.pad(x, ((MA.TAPS // 2,) * 2, (0, 0))))).max()), 1e-4)


if __name__ == "__main__":
    main()
