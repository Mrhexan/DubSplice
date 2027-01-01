"""Synchronisation an künstlichen Filmen mit bekannter Wahrheit (Zeiten in Sekunden)."""
import os
import subprocess
from unittest import TestCase, main

import numpy as np
from hilfe import FLAC, O, SR, Fall, ff, ffmpeg, film, holey_avi, job, movie, run, run_job, write
from dubsplice.pipeline import check_pair

DUR = 150.0


class Sync(Fall):
    def sync(self, en, de, **k):
        r, _ = run(job(write(self.path("en.flac"), en), write(self.path("de.flac"), de), self.path("out"), save_project=False, **k))
        return r

    def at(self, r, t):
        return next(s for s in r["segments"] if s["a"] <= t < s["b"])

    def test_fester_versatz(self):
        en, de = film(5)
        for off in (0.3, 5.0, -2.0):
            with self.subTest(off):
                n = int(abs(off) * SR)
                r = self.sync(en, np.concatenate([np.zeros(n, np.float32), de]) if off > 0 else de[n:])
                for t in (10, 60, 140):
                    s = self.at(r, t)
                    self.assertEqual(s["src"], "de")
                    self.assertAlmostEqual(s["d"], off, delta=0.001)
                self.assertEqual(r["segments"][-1]["n1"], len(en))

    def test_keine_schnitte(self):
        en, de = film(5)
        late = np.concatenate([np.zeros(4 * SR, np.float32), de])
        r = self.sync(en, late, no_cuts=True)
        self.assertEqual([s["src"] for s in r["segments"]], ["de"])
        self.assertAlmostEqual(r["segments"][0]["d"], 4.0, delta=0.002)
        self.assertFalse([w for w in r["warnings"] if "Keine Schnitte" in w])
        cut = np.concatenate([late[:64 * SR], late[72 * SR:]])                 # acht Sekunden fehlen: Das muss gesagt werden
        r = self.sync(en, cut, no_cuts=True, out_name="b")
        self.assertEqual(sum(s["src"] == "de" for s in r["segments"]), 1)
        self.assertTrue([w for w in r["warnings"] if "unterschiedlich geschnitten" in w])

    def test_kurze_einfuegungen_weglassen(self):
        en, de = film(5)
        cut = np.concatenate([de[:80 * SR], de[82 * SR:]])
        a = self.sync(en, cut)
        self.assertTrue([s for s in a["segments"] if s["src"] == "en" and 1.5 < s["b"] - s["a"] < 2.5])
        b = self.sync(en, cut, min_insert_s=3, out_name="b")
        self.assertFalse([s for s in b["segments"][1:-1] if s["src"] == "en"])

    def test_ganze_spur_verschieben(self):
        en, de = film(5)
        a = self.sync(en, de)
        x = ff.read_all_mono(a["output"], 0, SR)
        b = self.sync(en, de, shift_ms=250, out_name="v")
        y = ff.read_all_mono(b["output"], 0, SR)
        self.assertAlmostEqual(self.at(b, 60)["d"], self.at(a, 60)["d"] - 0.25, delta=1e-6)
        n = SR // 4
        np.testing.assert_allclose(y[20 * SR + n:100 * SR + n], x[20 * SR:100 * SR], atol=1e-5)
        self.assertEqual(len(x), len(y))
        with self.assertRaisesRegex(RuntimeError, "2000"):
            self.sync(en, de, shift_ms=3000)

    def test_gleicher_film(self):
        en, de = film(5)
        p = [write(self.path(n), x) for n, x in (("a.flac", en), ("b.flac", de), ("c.flac", film(6)[1]))]
        r = check_pair(p[0], 0, p[1], 0)
        self.assertEqual((r["verdict"], r["weak"]), ("same", False))
        self.assertEqual(check_pair(p[0], 0, p[2], 0)["verdict"], "different")

    def test_hinweis_bei_schwachem_ton(self):
        """Der Hinweis kommt vor dem Start und nur, wenn der Ton wirklich kaum trägt"""
        from unittest import mock
        from dubsplice import align as AL
        self.assertEqual([AL.sound_weak(*x) for x in ((6, 60), (12, 60), (1, 5))], [True, False, False])
        p = [write(self.path(n), x) for n, x in zip(("a.flac", "b.flac"), film(5))]
        with mock.patch.object(AL.A, "pair_score", return_value=(5, 60)):
            r = check_pair(p[0], 0, p[1], 0)
        self.assertTrue(r["weak"])
        self.assertIn(AL.SOUND_ALONE, r["text"])

    def test_falsches_paar_fragt_vor_der_analyse(self):
        a, b = write(self.path("a.flac"), film(5)[0]), write(self.path("b.flac"), film(6)[1])
        asked, steps = [], []
        with self.assertRaises(ff.Cancelled):
            run_job(job(a, b, self.path("o")), lambda m: None, lambda d: steps.append(d["step"]), ask=lambda q: asked.append(q))
        self.assertIn("nicht derselbe Film", asked[0])
        self.assertNotIn("Fehlende Szenen suchen", steps)

    def test_anderes_logo_und_anderer_abspann(self):
        en, de = film(6)
        rng = np.random.default_rng(1)
        a, b = 25 * SR, 130 * SR
        noise = lambda n: (rng.standard_normal(n) * 0.05).astype(np.float32)
        r = self.sync(en, np.concatenate([noise(12 * SR), de[a:b], noise(15 * SR)]))
        for t in (40, 80, 120):
            self.assertAlmostEqual(self.at(r, t)["d"], 12 - 25, delta=0.001)
        for t in (5, 15, 140, 148):
            self.assertEqual(self.at(r, t)["src"], "en", f"bei {t} s")

    def test_pal(self):
        en, de = film(7)
        k = 25025 / 24000
        r = self.sync(en, np.interp(np.arange(int(len(de) / k)) * k, np.arange(len(de)), de))
        self.assertAlmostEqual(float(r["res"]["ratio"]), k, delta=2e-5)
        for t in (10, 75, 140):
            self.assertLess(abs(self.at(r, t)["d"]), 0.002)

    def test_laufend_fehlender_ton(self):
        """Dem Ton der Datei fehlen viele kleine Stücke, ihr Bild ist vollständig: Der Ton entscheidet, nicht das Bild."""
        en, de = film(8)
        rng = np.random.default_rng(3)
        keep, lost, gone = np.ones(len(de), bool), [], 0.0
        for t in np.arange(12, 140, 8.0):
            n = float(rng.choice([0.096, 0.192, 0.288, 0.48]))
            keep[int(t * SR):int((t + n) * SR)] = False
            gone += n
            lost.append((t, gone))
        a, b = movie(self.path("a.mkv"), en, 1), movie(self.path("b.mkv"), de[keep], 1)
        r, log = run(job(a, b, self.path("out"), save_project=False))
        self.assertTrue(any("fehlt laufend Ton" in x for x in log), "nicht erkannt")
        ok = n = 0
        for (t, g), (t2, _) in zip(lost, lost[1:] + [(148.0, 0)]):
            for x in np.arange(t + 1.5, t2 - 1.0, 0.5):
                s = self.at(r, x)
                n += 1
                ok += s["src"] == "de" and abs(s["d"] + g) < 0.005
        self.assertGreater(ok / n, 0.95)
        self.assertEqual(r["ampel"][0], "gelb")

    def test_avi_mit_leeren_tonbloecken(self):
        """Die Datei zeigt selbst, wo Ton fehlt: Alles sitzt genau, kleine Lücken deutsch überbrückt, große gefüllt."""
        en, de = film(8)
        lost = {b for t, n in ((12, 1), (20, 3), (33, 6), (47, 15), (61, 3), (62, 2), (90, 12), (120, 3)) for b in range(int(t / 0.032), int(t / 0.032) + n)}
        a = movie(self.path("a.mkv"), en, 1)                        # AC3 verzögert um 256 Werte
        n = holey_avi(self.path("b.avi"), movie(self.path("b.mkv"), de, 1), lost)
        self.assertGreater(n, 4600)
        j = job(a, self.path("b.avi"), self.path("out"))
        r, log = run(j)
        self.assertTrue(any("Die Datei verrät" in x for x in log), "nicht erkannt")
        for t in np.arange(3, 147, 0.25):
            s = self.at(r, t)
            if not any(abs(t - b * 0.032) < 0.7 for b in lost):
                self.assertEqual(s["src"], "de", f"bei {t} s")
                self.assertAlmostEqual(s["d"], 256 / SR, delta=0.002, msg=f"bei {t} s")
        self.assertEqual(self.at(r, 47.2)["src"], "en")             # 480 ms: Referenz
        self.assertEqual(self.at(r, 20.05)["src"], "de")            # 96 ms: überbrückt
        self.assertEqual(r["ampel"][0], "gelb")
        x = ff.read_all_mono(r["output"], 0, 8000)
        level = np.sqrt((x[:len(x) // 80 * 80].reshape(-1, 80) ** 2).mean(1))
        for b in lost:                                              # nirgends ein Loch
            self.assertGreater(level[int(b * 3.2) + 1:int(b * 3.2) + 3].max(), 1e-4, f"Loch bei {b * 0.032:.2f} s")
        # gespeicherte Analyse: gleiche Spur ohne neue Analyse
        p = next(self.path("out", "DubSplice", f) for f in os.listdir(self.path("out", "DubSplice")) if f.endswith(".dubsplice.json"))
        r2, _ = run(job(a, self.path("b.avi"), self.path("out2"), project_file=p))
        y = ff.read_all_mono(r2["output"], 0, 8000)
        np.testing.assert_allclose(x, y, atol=2e-3)
        self.assertEqual(r2["ampel"][0], "gelb")

    def test_gestoertes_bild_bei_gleichem_versatz(self):
        """Bild und Ton passen eine Weile nicht: Bei gleichem Versatz davor und danach läuft die Fassung durch, sonst fehlt die Szene."""
        from unittest import mock
        from dubsplice import checks as CK

        def choice(d_mid, d_end):
            base = [dict(src="de", a=x, b=x + 100.0, d=d) for x, d in ((0.0, -5.4), (100.0, d_mid), (200.0, d_mid), (300.0, d_end))]
            bad = lambda x, y, d: 100 <= x < 300
            ctx = mock.Mock(ok=True, video=True, envE=None, envG=None, G_dur=400.0)
            ctx.video_sim.side_effect = lambda x, y, d: 0.15 if bad(x, y, d) else 0.9
            ctx.audio_sim.side_effect = lambda x, y, d: 0.1 if bad(x, y, d) else 0.5
            ctx.search.return_value = None
            with mock.patch.object(CK, "Ctx", return_value=ctx):
                return [c["choice"] for c in CK.find_checks(job("a", "b", "c"), dict(G_dur=400.0), base, lambda m: None) if c["kind"] == "uncertain"]
        self.assertEqual(choice(-5.41, -5.4), ["base", "base"])
        self.assertEqual(choice(-5.4, -9.0), ["en", "en"])
        self.assertEqual(choice(-7.0, -5.4), ["en", "en"])

    def test_truehd_wird_kopiert(self):
        """TrueHD kommt Bit für Bit in den Film, auch wenn der Beginn auf keinem Einstiegspunkt liegt. Muss geschnitten werden, wird es FLAC"""
        en, de = film(5)
        a = movie(self.path("a.mkv"), en, 5)
        def go(name, x):
            write(self.path(name + ".flac"), x)
            ffmpeg("-i", self.path(name + ".flac"), "-c:a", "truehd", "-strict", "-2", "-ar", "48000", self.path(name + ".mkv"))
            r, log = run(job(a, self.path(name + ".mkv"), self.path("o"), mux_mkv=True, out_name=name, save_project=False, fmt=O.SAME_AS_GERMAN, loudness=False, match_sound=False))
            return ff.probe(r["output"])["audio"][0], ff.read_all_mono(r["output"], 0, SR), ff.read_all_mono(self.path(name + ".mkv"), 0, SR)
        for late in (1.0, 0.7337):
            n = int(late * SR)
            t, y, x = go(f"spaet{n}", np.concatenate([np.zeros(n, np.float32), de]))
            self.assertEqual(t["codec"], "truehd")
            k = int(round(t["start_time"] * SR))
            c = [np.abs(y[60 * SR + s:70 * SR + s] - x[60 * SR + n + k:70 * SR + n + k]).max() for s in range(-60, 61)]
            self.assertLess(min(c), 1e-4)
        self.assertEqual(go("schnitt", np.concatenate([de[:50 * SR], de[62 * SR:]]))[0]["codec"], "flac")

    def test_unveraenderter_ton_wird_kopiert(self):
        """Ist nichts zu schneiden, kommen die Ton-Pakete der Quelle bitgleich in die neue Datei und liegen richtig."""
        en, de = film(8)
        a = movie(self.path("a.mkv"), en, 1)
        cut = lambda p: ffmpeg("-i", p, "-map", "0:a:0", "-c", "copy", "-f", "ac3", p + ".ac3") or open(p + ".ac3", "rb").read()

        def go(name, sound, **k):
            wav = write(self.path(name + ".flac"), sound)
            ffmpeg("-i", wav, "-c:a", "ac3", "-b:a", "256k", self.path(name + ".mka"))
            k.setdefault("fmt", O.SAME_AS_GERMAN)
            r, log = run(job(a, self.path(name + ".mka"), self.path("o_" + name), mux_mkv=True, save_project=False, out_name=name, **k))
            return r, any("ohne Neukodieren" in x for x in log)
        lead = np.random.default_rng(1).standard_normal(int(2.345 * SR)).astype(np.float32) * 0.01
        r, copied = go("vorlauf", np.concatenate([lead, de]))
        self.assertTrue(copied)
        self.assertEqual(r["ampel"][0], "grün", r["warnings"])
        x, y = cut(self.path("vorlauf.mka")), cut(r["output"])
        self.assertIn(y, x)                                         # bitgleich, an Paketgrenzen gekürzt
        self.assertLess(len(y), len(x))
        # Lage laut Zeitstempeln: Ton der neuen Datei gegen den der Quelle
        first = float(subprocess.run([ff.FFPROBE, "-v", "error", "-select_streams", "a:0", "-read_intervals", "%+1", "-show_entries", "packet=pts_time",
                                      "-of", "csv=p=0", r["output"]], capture_output=True, text=True).stdout.split()[0].strip(","))
        k = x.index(y) // (len(x) // round(len(x) / 1024)) * 1536 / SR
        self.assertAlmostEqual(k - first, 2.345 + 256 / SR, delta=0.003)
        for name, sound, kw in (("lauter", np.concatenate([lead, de]), dict(boost="3")), ("flac", de, dict(fmt=FLAC)),
                                ("fehlt", np.concatenate([de[:60 * SR], de[63 * SR:]]), {})):
            with self.subTest(name):
                self.assertFalse(go(name, sound, **kw)[1])

    def test_ton_entscheidet_gegen_falschen_versatz(self):
        """Ein Stück liegt anders als seine Nachbarn: Der Ton stellt es richtig, einen echten Sprung lässt er stehen."""
        from dubsplice import pipeline as PL
        en, de = film(8)
        de = np.concatenate([de[:80 * SR], np.zeros(int(0.2 * SR), np.float32), de[80 * SR:]])          # ab 80 s wirklich 0,2 s später
        snd = [x[:len(x) // 6 * 6].reshape(-1, 6).mean(1) for x in (en, de)]
        cut = [(0, 30, 0.0), (30, 37, 0.25), (37, 80, 0.0), (80, 100, 0.2), (100, 108, 0.0), (108, 150, 0.2)]
        plan = [dict(start=float(a), end=float(b), d_fine=d) for a, b, d in cut]
        log = []
        PL._ask_neighbours(dict(plan=plan), snd, log.append)
        self.assertEqual([round(p["d_fine"], 3) for p in plan], [0.0, 0.0, 0.0, 0.2, 0.2, 0.2])
        self.assertIn("2 Stück(e)", log[0])

    def test_kurzer_ton_ist_kein_verlust(self):
        """Der Ton hört nur früher auf als das Bild, oder es fehlt ein einziges Stück: ganz normaler Ablauf."""
        en, de = film(8)
        a = movie(self.path("a.mkv"), en, 1)
        for name, x in (("ende", de[:-6 * SR]), ("schnitt", np.concatenate([de[:60 * SR], de[63 * SR:]]))):
            with self.subTest(name):
                r, log = run(job(a, movie(self.path(name + ".mkv"), x, 1), self.path(name), save_project=False))
                self.assertFalse(any("fehlt laufend Ton" in x for x in log))
                self.assertLess(abs(self.at(r, 30)["d"]), 0.002)


class Prognose(Fall):
    def test_wie_viel_bleibt_im_original(self):
        """40 s fehlen in der Mitte, 30 s gibt es zusätzlich, eine Szene ist umgestellt, dazu ein Fehltreffer durch wiederkehrende Musik."""
        from dubsplice.align import forecast, forecast_text
        p = [(t, 2.0) for t in range(5, 1000, 8)] + [(t, -38.0) for t in range(1048, 2000, 8)] + [(t, -8.0) for t in range(2008, 3000, 8)]
        p += [(t, -400.0) for t in range(3008, 3080, 8)] + [(t, -8.0) for t in range(3088, 3600, 8)]
        p = [(t, 700.0) if t in (501, 509) else (t, d) for t, d in p]
        f = forecast(p, 3600.0, 3592.0)
        self.assertAlmostEqual(f["orig"], 40, delta=18)
        self.assertEqual(f["cuts"], 4)
        self.assertEqual(f["worth"], "gut")
        self.assertIn("lohnt sich", forecast_text(f))
        self.assertIsNone(forecast(p[:5], 3600.0, 3592.0))
        vage = forecast_text(dict(orig=424.8, extra=133.8, cuts=13, seen=0.283, share=0.0673, worth="mittel"))          # doppelt gedrehter Film 25 % wurden es
        self.assertIn("Zwischen 7 und 30 %", vage)
        self.assertIn("(9 %)", forecast_text(dict(orig=555.7, extra=20.1, cuts=49, seen=0.61, share=0.091, worth="mittel")))
        # Gleich geschnitten: Das steht zuerst da. Wandert der Versatz in kleinen Schritten oder ist zu wenig belegt, sagt es niemand
        from dubsplice.align import fits
        whole = lambda d: fits(forecast([(t, d(t)) for t in range(5, 3600, 8)], 3600.0, 3602.0))
        self.assertEqual([whole(lambda t: 1.2 + 0.05 * (t % 3 - 1)), whole(lambda t: -0.5), whole(lambda t: 0.01)], ["Passt ohne Schnitt, der Ton liegt 1,20 s später.", "Passt ohne Schnitt, der Ton liegt 0,50 s früher.", "Passt ohne Schnitt und ohne Versatz."])
        self.assertEqual([whole(lambda t: 9.0 + 0.3 * (t // 900)), whole(lambda t: 0.0 if t < 1800 else 4.0), fits(forecast([(t, 1.0) for t in range(5, 900, 8)], 3600.0, 3600.0)), fits(None)], ["", "", "", ""])
        q = forecast([(t, 0.0 if t < 900 else -1500.0) for t in [*range(5, 900, 8), *range(2408, 3600, 8)]], 3600.0, 2100.0)
        self.assertEqual(q["worth"], "schlecht")


class TonUeberMinuten(Fall):
    """Schwach vergleichbarer Ton, dazu ein Bild, das ständig um 80 ms springt."""

    def _plan(self, folgt):
        from dubsplice import refine as R, track as TK
        r, n = np.random.default_rng(5), 600 * TK.SR
        gemeinsam, a, b = (np.convolve(r.standard_normal(n), [1, -0.6], "same").astype(np.float32) for _ in range(3))
        wahr = [0.08 if not folgt or k % 2 else 0.0 for k in range(30)]
        en, de = 0.3 * gemeinsam + a, b.copy()
        for k, d in enumerate(wahr):
            i, j, s = k * 20 * TK.SR, (k + 1) * 20 * TK.SR, int(d * TK.SR)
            de[i + s:j + s] += 0.3 * gemeinsam[i:j][:len(de[i + s:j + s])]
        res = dict(plan=[dict(start=20.0 * k, end=20.0 * (k + 1), d_fine=0.08 if k % 2 else 0.0, by_picture=True, kind_in="soft" if k else None, pure_in=bool(k)) for k in range(30)])
        R._pool_sound(res, (en, de), lambda t: None)
        return res["plan"]

    def test_nur_das_bild_springt(self):
        p = self._plan(folgt=False)
        self.assertLess(max(abs(x["d_fine"] - 0.08) for x in p), 0.004)
        self.assertLess(len(p), 6)

    def test_letzte_kontrolle_vor_dem_schreiben(self):
        """Ein Stück liegt 0,15 s falsch, mitten in einem längeren: Es wird nur dort berichtigt. Eine richtige Schnittliste bleibt, wie sie ist."""
        from dubsplice import cutlist as CL, track as TK
        r, n = np.random.default_rng(7), 900 * TK.SR
        gemeinsam, a, b = (np.convolve(r.standard_normal(n), [1, -0.6], "same").astype(np.float32) for _ in range(3))
        en, de = 0.35 * gemeinsam + a, b.copy()
        wahr = [(0, 300, 0.0), (300, 600, 0.15), (600, 900, 0.0)]
        for i, j, d in wahr:
            x, y, s = i * TK.SR, j * TK.SR, int(d * TK.SR)
            de[x + s:y + s] += 0.35 * gemeinsam[x:y][:len(de[x + s:y + s])]
        res, log = dict(sound8=(en, de), E_dur=900.0), []
        segs = CL._last_look(res, [dict(src="de", a=0.0, b=900.0, d=0.0)], log.append)
        self.assertIn("berichtigt", log[0])
        for t in [*range(20, 260, 40), *range(340, 560, 40), *range(640, 880, 40)]:
            s = next(s for s in segs if s["a"] <= t < s["b"])
            self.assertAlmostEqual(s["d"], next(d for i, j, d in wahr if i <= t < j), delta=0.005, msg=t)
        gut = [dict(src="de", a=float(i), b=float(j), d=d) for i, j, d in wahr]
        self.assertEqual(CL._last_look(res, gut, log.append), gut)
        self.assertEqual(len(log), 1)

    def test_weit_daneben_und_mitten_im_stueck(self):
        """Der Ton liegt 0,3 s neben dem Bild und springt mitten in einem langen Stück: Es wird geteilt."""
        from dubsplice import refine as R, track as TK
        r, n = np.random.default_rng(6), 900 * TK.SR
        gemeinsam, a, b = (np.convolve(r.standard_normal(n), [1, -0.6], "same").astype(np.float32) for _ in range(3))
        en, de = 0.35 * gemeinsam + a, b.copy()
        for i, j, d in ((0, 450, 0.3), (450, 900, 0.1)):
            x, y, s = i * TK.SR, j * TK.SR, int(d * TK.SR)
            de[x + s:y + s] += 0.35 * gemeinsam[x:y][:len(de[x + s:y + s])]
        zeiten = [0, 100, 200, 800, 900]
        res = dict(plan=[dict(start=float(u), end=float(v), d_fine=0.0, by_picture=True, kind_in="soft" if u else None, pure_in=bool(u)) for u, v in zip(zeiten, zeiten[1:])])
        R._pool_sound(res, (en, de), lambda t: None)
        for p in res["plan"]:
            for t in np.arange(p["start"] + 40, p["end"] - 40, 20):
                if abs(t - 450) > 40:
                    self.assertAlmostEqual(p["d_fine"], 0.3 if t < 450 else 0.1, delta=0.004)

    def test_der_ton_springt_mit(self):
        p = self._plan(folgt=True)
        self.assertEqual([round(x["d_fine"], 3) for x in p], [0.08 if k % 2 else 0.0 for k in range(30)])

    def test_ton_neben_dem_bild_wird_erkannt(self):
        """Nur 40 % des Tons sind vergleichbar, und er liegt überall 0,3 s neben dem Bild: Eine Gegenprobe an falschen Stellen zeigt, dass
        die Treffer kein Zufall sind. Stücke ohne eigene Messung folgen ihren Nachbarn. Ohne gemeinsamen Ton bleibt alles, wie es ist."""
        from dubsplice import refine as RF
        rng, sr = np.random.default_rng(3), 8000
        ref = rng.normal(0, 0.1, 200 * sr).astype(np.float32)
        other = rng.normal(0, 0.1, 200 * sr).astype(np.float32)
        same = other.copy()
        for k in range(0, 200, 25):
            same[k * sr + 2400:(k + 10) * sr + 2400] = ref[k * sr:(k + 10) * sr][:len(same[k * sr + 2400:(k + 10) * sr + 2400])]

        def plan():
            return [dict(start=float(a), end=float(a + n), d=0.0, d_fine=0.0, by_picture=True, n_anchor=0, chunks=[]) for k in range(0, 200, 25) for a, n in ((k, 10), (k + 10, 15))]
        res = dict(plan=plan())
        RF._confirm_by_sound(res, (ref, same), lambda m: None)
        self.assertLess(max(abs(p["d_fine"] - 0.3) for p in res["plan"]), 0.005)
        res = dict(plan=plan())
        RF._confirm_by_sound(res, (ref, other), lambda m: None)
        self.assertEqual({p["d_fine"] for p in res["plan"]}, {0.0})

    def test_viele_schwache_messungen_stimmen_ab(self):
        """Abspann: Das gemeinsame Lied ist leise, der Ton 0,4 s falsch eingestellt. Ohne gemeinsamen Ton bleibt alles."""
        from dubsplice import refine as RF
        rng, sr = np.random.default_rng(8), 8000
        song, a, b = (rng.normal(0, 1, 170 * sr).astype(np.float32) for _ in range(3))
        ref, dub = 0.25 * song + a, b.copy()
        dub[int(0.4 * sr):] += 0.25 * song[:-int(0.4 * sr)]
        plan = lambda: [dict(start=5.0, end=155.0, d=0.0, d_fine=0.0, n_anchor=0)]
        for other, want in ((dub, 0.4), (b, 0.0)):
            res = dict(plan=plan())
            self.assertEqual(RF._vote_long(res, (ref, other), lambda m: None), int(want > 0))
            self.assertAlmostEqual(res["plan"][0]["d_fine"], want, delta=0.02)

    def test_kurzes_stueck_mit_klarem_ton(self):
        """Nur 5,5 s lang, aber der Ton passt eindeutig: Das genügt. Fremder Ton gilt weiter nicht."""
        from dubsplice import track as TK
        rng, sr = np.random.default_rng(9), TK.SR
        ref, other = (rng.normal(0, 0.1, 30 * sr).astype(np.float32) for _ in range(2))
        dub = np.concatenate([np.zeros(int(0.25 * sr), np.float32), ref])[:len(ref)] + 0.3 * other
        for snd, want in ((dub, True), (other, False)):
            m = TK.measure(ref, snd, [(10.0, 15.5, 0.0)])[0]
            sure = [x for x in TK.follow(m, 0.0, 0.0) if x["sure"]]
            self.assertEqual(bool(sure), want)
            if want:
                self.assertAlmostEqual(sure[0]["d0"], 0.25, delta=0.002)

    def test_grenze_sitzt_ein_paar_sekunden_falsch(self):
        """Der Versatz wechselt bei 60 s, eingetragen ist 66 s. Ohne gemeinsamen Ton bleibt alles, ein Unterschied von 5 ms auch."""
        from dubsplice import refine as RF
        rng, sr = np.random.default_rng(11), 8000
        ref, other = (rng.normal(0, 0.1, 130 * sr).astype(np.float32) for _ in range(2))
        dub = other * 0.5
        for a, b, d in ((0, 60, 0.0), (60, 120, 0.4)):
            dub[int((a + d) * sr):int((b + d) * sr)] += ref[a * sr:b * sr]
        plan = lambda: [dict(start=a, end=b, d=d, d_fine=d, n_anchor=3, kind_in=k, chunks=[]) for a, b, d, k in ((0.0, 66.0, 0.0, None), (66.0, 120.0, 0.4, "soft"))]
        res = dict(plan=plan())
        self.assertAlmostEqual(RF._edges_by_sound(res, (ref, dub), lambda m: None), 6, delta=1.1)
        self.assertEqual(len(res["plan"]), 2)
        self.assertAlmostEqual(res["plan"][0]["end"], 60, delta=0.9)
        self.assertEqual((res["plan"][0]["start"], res["plan"][1]["end"]), (0.0, 120.0))
        res = dict(plan=plan())
        self.assertEqual(RF._edges_by_sound(res, (ref, other), lambda m: None), 0)
        self.assertEqual(res["plan"], plan())
        near = [dict(p, start=p["start"] - (6 if p["start"] else 0), end=60.0 if p["end"] == 66 else p["end"], d_fine=p["d_fine"] + 0.005) for p in plan()]
        res = dict(plan=[dict(p) for p in near])
        self.assertEqual(RF._edges_by_sound(res, (ref, dub), lambda m: None), 0)



class KurzePause(TestCase):
    def test_luecke_wandert_in_die_sprechpause(self):
        """Es fehlen 0,3 s mitten im Satz: Die Pause kommt danach oder davor, der Satz läuft durch. Ohne Sprechpause in der Nähe oder ohne Gewinn bleibt alles beim Alten"""
        from dubsplice import cutlist as CL
        a, gap, b = dict(src="de", a=0.0, b=20.0, d=0.0), dict(src="en", a=20.0, b=20.3), dict(src="de", a=20.3, b=60.0, d=-0.3)
        t = CL._hold(a, gap, b, [(18.5, 23.0)], [(17.0, 21.5)], 3.0)                  # der Satz endet, im Ton des zweiten Stücks, bei 21,5
        self.assertAlmostEqual(t, 21.26, delta=0.05)
        self.assertAlmostEqual(CL._hold(a, gap, b, [(19.9, 23.0)], [(17.0, 24.0)], 3.0), 19.82, delta=0.05)
        self.assertIsNone(CL._hold(a, gap, b, [(10.0, 30.0)], [(10.0, 30.0)], 3.0))
        self.assertIsNone(CL._hold(a, gap, b, [(18.5, 23.0)], [(17.0, 21.5)], 0.8))    # das Original liefe ohnehin nur kurz
        self.assertIsNone(CL._hold(a, gap, dict(b, d=5.0), [(18.5, 23.0)], [(17.0, 21.5)], 3.0))

if __name__ == "__main__":
    main()
