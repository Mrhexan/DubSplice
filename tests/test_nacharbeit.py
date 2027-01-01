"""Lieder erkennen, Antworten behalten, einzelne Stellen eines fertigen Films neu schreiben."""
import json
import os
from unittest import main, mock

import numpy as np
from hilfe import SR, Fall, ffmpeg, film, job, movie, write
from dubsplice import control as CT, doctor as DO, ff, refill as RF, store as ST, webapp as WA

HZ = CT.HZ


class Lieder(Fall):
    def test_in_beiden_gleich(self):
        """40 bis 70 s läuft in beiden Fassungen dieselbe Aufnahme samt Stimme, sonst nur dieselben Geräusche."""
        en, de = film(5)
        de = de.copy()
        rng = np.random.default_rng(1)
        en, de = (x + rng.standard_normal(len(x) // 6 + 1).repeat(6)[:len(x)] * x.std() for x in (en, de))
        de[40 * SR:70 * SR] = en[40 * SR:70 * SR]
        E, G = (ff.read_all_mono(write(self.path(n), x * 0.3), 0, 8000) for n, x in (("e.flac", en), ("d.flac", de)))
        pE = np.ones(int(len(E) / 8000 * HZ), np.float32)
        segs = [dict(src="de", a=0.0, b=100.0, d=0.0), dict(src="en", a=100.0, b=110.0), dict(src="de", a=110.0, b=150.0, d=0.0)]
        got = CT.shared(pE, segs, (E, G))
        self.assertEqual(len(got), 1, got)
        self.assertAlmostEqual(got[0][0], 40, delta=2)
        self.assertAlmostEqual(got[0][1], 70, delta=2)
        self.assertEqual(CT.shared(pE * 0, segs, (E, G)), [])                # nur Musik zählt nicht

    def test_in_der_quelle_gesucht(self):
        """Ohne Projektdatei hilft die Quelle der Synchronfassung, auch wenn sie anders beginnt und schneller läuft."""
        en, de = film(5)
        rng = np.random.default_rng(2)
        en, de = ((x + rng.standard_normal(len(x) // 6 + 1).repeat(6)[:len(x)] * x.std()) * 0.3 for x in (en, de))
        de = de.copy()
        de[40 * SR:70 * SR] = en[40 * SR:70 * SR]
        O = ff.read_all_mono(write(self.path("e.flac"), en), 0, 8000)
        for name, x in (("a.flac", np.concatenate([np.zeros(7 * SR), de])), ("b.flac", np.interp(np.arange(0, len(de) - 1, 25 / (24000 / 1001)), np.arange(len(de)), de))):
            got = DO._in_source([(41.0, 69.0), (100.0, 120.0)], O, write(self.path(name), x.astype(np.float32)))
            self.assertEqual(got, [(41.0, 69.0)], name)


class Nachher(Fall):
    def setUp(self):
        super().setUp()
        p = mock.patch.dict(os.environ, APPDATA=self.path("daten"))
        p.start()
        self.addCleanup(p.stop)

    def project(self, name, **more):
        a, b = self.path("en", name), self.path("de", name)
        for p in (a, b):
            os.makedirs(os.path.dirname(p), exist_ok=True)
            open(p, "wb").close()
        import dataclasses
        d = dict(version=1, job=dataclasses.asdict(job(a, b, self.path("out"))), E_dur=100.0, G_dur=100.0, ratio=[1, 1], segs=[dict(src="de", a=0.0, b=100.0, d=0.0, gain=0.0)], **more)
        os.makedirs(self.path("out"), exist_ok=True)
        p = self.path("out", os.path.splitext(name)[0] + ".dubsplice.json")
        with open(p, "w", encoding="utf-8") as f:
            json.dump(d, f)
        return p, a, b

    def test_staffel_merkt_sich_vorspann(self):
        check = dict(id=0, kind="head", choice="de")
        p, a, b = self.project("Serie S01E01.mkv", checks=[check, dict(id=1, kind="wander", choice="en")], answers=[["c0", dict(kind="check")]])
        ST._write("verlauf.json", [dict(id="x", output=self.path("out", "x.mkv"), project=p, ref="Serie S01E01.mkv")])
        j = job(self.path("en", "Serie S01E02.mkv"), self.path("de", "Serie S01E02.mkv"), self.path("out"))
        self.assertEqual(ST.season_choices(j), {"head": ("de", "Serie S01E01.mkv")})
        self.assertEqual(ST.season_choices(job(a, b, self.path("out"))), {})                  # dieselbe Folge noch einmal
        self.assertEqual(ST.season_choices(job(self.path("en", "Film.mkv"), b, self.path("out"))), {})
        self.project("Serie S01E01.mkv", checks=[check])                                        # nicht selbst beantwortet
        self.assertEqual(ST.season_choices(j), {})

    def test_stellen_im_original(self):
        p, a, b = self.project("Film.mkv")
        film_ = self.path("out", "Film.mkv")
        open(film_, "wb").close()
        j = RF.job(film_, [(10.0, 12.0), (50.0, 53.0)])
        with open(j.project_file, encoding="utf-8") as f:
            segs = json.load(f)["segs"]
        self.assertEqual([(s["src"], round(s["a"], 2)) for s in segs], [("de", 0.0), ("en", 9.75), ("de", 12.25), ("en", 49.75), ("de", 53.25)])
        self.assertEqual((j.out_name, j.review), ("Film (ergänzt)", False))
        os.remove(b)
        with self.assertRaisesRegex(ValueError, "nicht mehr da"):
            RF.job(film_, [(1.0, 2.0)])
        with self.assertRaisesRegex(ValueError, "keine Projektdatei"):
            RF.job(self.path("out", "Anderer.mkv"), [(1.0, 2.0)])

    def test_szene_verschieben(self):
        """Verschoben wird die ganze Szene, aber nicht die nächste."""
        d = lambda a, b, x: dict(src="de", a=a, b=b, d=x)
        segs = [d(0, 10, 0.0), d(10, 20, 0.01), d(20, 30, 1.5), dict(src="en", a=30, b=40)]
        self.assertEqual([RF.scene_of(segs, t) for t in (5, 25, 35)], [[0, 1], [2], []])

    def test_antworten_werden_geprueft(self):
        good = ["s12.5", dict(kind="en", t=12.5, title="Satz fehlt", a=11.0, b=13.0, was="de", fremd="x")]
        self.assertEqual(WA._answers([good, ["x", dict(kind="böse")], "quatsch", [1, 2]]), [["s12.5", dict(kind="en", t=12.5, title="Satz fehlt", a=11.0, b=13.0, was="de")]])
        self.assertEqual(WA._answers(None), [])

    def test_ganzer_weg(self):
        """Anpassen, Antwort speichern, danach zwei Sekunden Originalton einsetzen, ohne neu zu analysieren."""
        from dubsplice.pipeline import run_job
        en, de = film(3)
        a, b = movie(self.path("a.mkv"), en, 3), movie(self.path("b.mkv"), de, 3)

        def review(d):
            d["res"]["answers"] = [["s1.0", dict(kind="ok", t=1.0, title="t")]]
            return d["segs"]
        r = run_job(job(a, b, self.path("out"), mux_mkv=True, review=True, out_name="Film"), lambda m: None, lambda d: None, ask=lambda q: True, review=review)
        with open(self.path("out", "DubSplice", "Film.dubsplice.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["answers"][0][0], "s1.0")
        log = []
        r = run_job(RF.job(r["output"], [(60.0, 62.0)]), log.append, lambda d: None)
        self.assertTrue(r["output"].endswith("Film (ergänzt).mkv"))
        self.assertTrue(any("Projekt geladen" in x for x in log))
        new, ref = (ff.read_all_mono(r["output"], k, 8000) for k in (0, 1))
        same = lambda t: np.corrcoef(new[int(t * 8000):int((t + 1) * 8000)], ref[int(t * 8000):int((t + 1) * 8000)])[0, 1]
        self.assertGreater(same(60.5), 0.95)
        self.assertLess(same(30.5), 0.6)

        # Beim Anhören vorgemerkt: Ton dieser Szene 0,2 s später. Gemessen an der fertigen Datei
        film_ = self.path("out", "Film.mkv")
        e = dict(id="x", output=film_, there=True, has_project=True, dur=120.0)
        q = WA.Queue()
        with mock.patch.object(WA, "_past", return_value=e), mock.patch.object(q, "add", side_effect=lambda d, job=None: self.__setattr__("auftrag", job) or 1):
            self.assertRaises(WA.Problem, q.history_fix, dict(id="x"))
            q.history_fix(dict(id="x", shifts=[[30, 200]], places=[[80, 82]]))
        r2 = run_job(self.auftrag, log.append, lambda d: None)
        old, new2 = ff.read_all_mono(film_, 0, 8000), ff.read_all_mono(r2["output"], 0, 8000)
        x, y = old[25 * 8000:35 * 8000], new2[24 * 8000:36 * 8000]
        k = int(np.argmax(np.correlate(y, x, "valid"))) - 8000
        self.assertAlmostEqual(k / 8000, 0.2, delta=0.01)
        self.assertGreater(np.corrcoef(new2[int(80.5 * 8000):int(81.5 * 8000)], ff.read_all_mono(r2["output"], 1, 8000)[int(80.5 * 8000):int(81.5 * 8000)])[0, 1], 0.95)

        # Zum Vergleichen gleich laut: beide Spuren mit derselben mittleren Lautstärke
        lv = []
        for k in (0, 1):
            with open(self.path(f"laut{k}.mp4"), "wb") as f:
                f.write(DO.clip(film_, k, 30.0, even=True))
            lv.append(DO._level(["-i", self.path(f"laut{k}.mp4")], 0))
        self.assertAlmostEqual(lv[0], lv[1], delta=1.0)


class Kontrolle(Fall):
    def queue(self, **frames):
        t = np.arange(100 * 8000) / 8000
        E, G = (np.sin(2 * np.pi * f * t).astype(np.float32) * 0.5 for f in (300, 500))

        class Hold:
            sound, voices = (E, G), None

            def __call__(self, segs):
                pass
        q = WA.Queue()
        res = dict(E_dur=100.0, G_dur=100.0, plan=[], dialog=[dict(a=5.0, b=7.0, lag=1.0, sure=True)], silent=[(40.0, 48.0), (60.0, 61.0)])
        q.review = dict(segs=[dict(src="de", a=0.0, b=50.0, d=0.0), dict(src="en", a=50.0, b=100.0)], res=res, control=Hold(), frames=dict(en_video="x", **frames), checks=[], rn="Englisch", an="Deutsch",
                        job=job("a", "b", self.dir), rebuild=lambda *a: None, _dir=self.dir)
        return q

    @staticmethod
    def tones(wav):
        """Stärkste Frequenz je Kanal"""
        import io
        import wave
        with wave.open(io.BytesIO(wav)) as f:
            x, sr = np.frombuffer(f.readframes(f.getnframes()), "<i2").reshape(-1, f.getnchannels()), f.getframerate()
        return [round(float(np.abs(np.fft.rfft(c.astype(float))).argmax()) * sr / len(c), -2) for c in x.T]

    def test_quelle_beim_anhoeren(self):
        """Wie es wird, eine Fassung allein oder Original links und neue Spur rechts"""
        q = self.queue()
        self.assertEqual([self.tones(q.sound(20, w)) for w in ("new", "ref", "adj", "both")], [[500.0], [300.0], [500.0], [300.0, 500.0]])
        self.assertEqual(self.tones(q.sound(80)), [300.0])

    def test_woher_die_lage_stammt(self):
        """Gemessen, nach dem Bild, von Nachbarn übernommen oder selbst festgelegt: Die Zeitleiste zeigt, wo sich das Anhören lohnt."""
        P = lambda a, b, d, **k: dict(start=a, end=b, d=d, d_fine=d, **k)
        plan = [P(0, 10, 1.0, n_anchor=4, by_picture=True), P(10, 20, 2.0, by_picture=True), P(20, 30, 3.0, by_picture=True, by_near=True), P(30, 40, 4.0, by_sentence=True), P(40, 50, 5.0)]
        S = lambda a, b, d, **k: dict(src="de", a=a, b=b, d=d, **k)
        segs = [S(0, 10, 1.0), S(10, 20, 2.0), S(20, 30, 3.0), S(30, 40, 4.0), S(40, 50, 5.0), S(0, 10, 9.0), S(0, 10, 1.0, manual=True), S(0, 1, 7.0, room=True), dict(src="en", a=0, b=1)]
        self.assertEqual([WA._trust(plan, s) for s in segs], ["sound", "picture", "near", "sentence", "near", "near", "own", "room", None])
        self.assertEqual(WA.Queue._review_view(self.queue().review)["pieces"][0]["trust"], "near")

    def test_korrektur_nimmt_ungemessene_nachbarn_mit(self):
        P = lambda a, b, d, **k: dict(start=a, end=b, d=d, d_fine=d, **k)
        plan = [P(0, 10, 1.0, n_anchor=4), P(10, 20, 1.1, by_picture=True), P(20, 40, 1.2, by_picture=True, by_near=True), P(41, 50, 1.3, by_picture=True), P(60, 70, 1.3, by_picture=True)]
        S = lambda a, b, d, **k: dict(src="de", a=float(a), b=float(b), d=d, **k)
        en = lambda a, b: dict(src="en", a=float(a), b=float(b), d=0.0)
        segs = [S(0, 10, 1.0), S(10, 20, 1.1), S(20, 40, 1.2), en(40, 41), S(41, 50, 1.3), en(50, 60), S(60, 70, 1.3)]
        # 25 bis 30 s wird 0,2 s verschoben: Gemessenes und alles hinter dem langen Einsatz bleibt
        self.assertEqual(WA._follow(plan, segs, 25.0, 30.0, 1.2, 1.4), [(10.0, 20.0, 1.3), (20.0, 25.0, 1.4), (30.0, 40.0, 1.4), (41.0, 50.0, 1.5)])
        self.assertEqual(WA._follow(plan, segs, 25.0, 30.0, 1.2, 9.0), [])              # eine andere Stelle, keine Korrektur

    def test_vorschlaege_aus_der_nachbarschaft(self):
        """Der Versatz der Stücke daneben steht zur Wahl, ohne Doppelte und ohne ferne Szenen"""
        from dubsplice import anchor as AN
        S = lambda a, b, d: dict(src="de", a=float(a), b=float(b), d=float(d))
        segs = [S(0, 20, 5), S(20, 40, 0), S(40, 60, 0.02), S(60, 80, -3), S(300, 400, 9)]
        self.assertEqual(AN.beside(segs, 30.0, 0.0), [5.0, -3.0])
        got = AN.suggest(None, None, None, None, 28.0, 32.0, 0.0, 34.0, near=[5.0, -3.0])
        self.assertEqual([(x["d"], x["why"]) for x in got], [(0.0, "now"), (-3.0, "near")])          # bei +5 s gibt es keinen Ton mehr

    def test_lautstaerkekurve(self):
        """Punkte werden geprüft, wirken nur zwischen dem ersten und letzten, und Rückgängig nimmt sie zurück"""
        from dubsplice import dynamics as DY
        self.assertEqual(DY.clean_points([[5, 3], [1, 99], ["x", 1], [2], [3, float("nan")], [-1, 0], [5, 4]]), [[1.0, 12.0], [5.0, 4.0]])
        c = [[10.0, 0.0], [12.0, -6.0], [14.0, -60.0]]
        g = DY.own_gain(c, np.array([5.0, 10.0, 11.0, 12.0, 14.0, 20.0]))
        self.assertTrue(np.allclose(g, [1, 1, 10 ** (-3 / 20), 10 ** (-6 / 20), 0, 1], atol=1e-3))
        self.assertTrue(np.allclose(DY.Drawn(c, 8000, 1.0, DY.Curve(np.full(5000, 6.0), 8000)).at(13 * 8000, 3), 10 ** (-6 / 20) * 10 ** (6 / 20), atol=2e-2))
        q = self.queue()
        self.assertEqual(q.set_curve(c)["curve"], c)
        self.assertEqual(q.undo()["curve"], [])
        self.assertEqual(q.undo(True)["curve"], c)

    def test_uebungsfilm(self):
        """Entsteht ganz auf dem Rechner und enthält die versprochenen Fehler"""
        from dubsplice import control as CT, practice as PRA
        a, b = PRA.build(self.path("uebung"))
        i, j = ff.probe(a), ff.probe(b)
        self.assertAlmostEqual(i["duration"], len(PRA.TALK) * PRA.SCENE, delta=0.2)
        self.assertAlmostEqual(j["duration"], i["duration"] - PRA.SCENE, delta=0.2)
        v = CT.voice(ff.read_all_mono(a, 0, 8000))
        if v is not None:
            said = lambda p, x, y: float((p[int(x * CT.HZ):int(y * CT.HZ)] > 0.5).mean())
            self.assertGreater(said(v, 3.2, 5.8), 0.8)
            self.assertLess(said(v, 6.5, 8.2), 0.2)
        self.assertEqual(PRA.build(self.path("uebung")), (a, b))

    def test_weniger_fragen(self):
        """Gleiche Meldungen dicht hintereinander werden eine, „Doppelt verwendet“ ohne Sprache wird zurückgestellt"""
        from dubsplice import control as CT
        X = lambda t, why, w=30: dict(t=float(t), why=why, w=w, cut="Im Original" not in why, pic="Bild" in why)
        L, B = "Die Lautstärke springt um {} dB.", "Das Bild passt nicht zur Referenz."
        got = CT.fewer([X(100, L.format(12)), X(112, L.format(19), 40), X(300, L.format(9)), X(110, B), X(500, B), X(505, "Im Original wird hier gesprochen, in der neuen Spur nicht.")], [dict(kind="uncertain", a=105.0, b=115.0)])
        self.assertEqual([(x["t"], x["why"], x.get("n"), x["w"]) for x in got], [(100.0, L.format(19), 2, 40), (300.0, L.format(9), None, 30), (500.0, B, None, 30), (505.0, "Im Original wird hier gesprochen, in der neuen Spur nicht.", None, 30)])
        S = lambda a, b, d: dict(src="de", a=float(a), b=float(b), d=float(d))
        segs, talk = [S(0, 20, 0), S(20, 50, -3)], np.zeros(int(100 * CT.HZ))
        self.assertEqual(CT.said_twice(segs, talk, 20.0, 50.0), 0.0)
        talk[int(17 * CT.HZ):int(19 * CT.HZ)] = 1
        self.assertAlmostEqual(CT.said_twice(segs, talk, 20.0, 50.0), 2.0, delta=0.1)
        q = self.queue()
        q.review["control"].voices = (talk, np.zeros_like(talk))
        q.review.update(segs=segs, checks=[dict(id=1, kind="dup", title="Doppelt verwendet", detail="", a=20.0, b=50.0, choice="base", default="base", opts=[dict(key="base", label="x")])])
        self.assertTrue(WA.Queue._review_view(q.review)["checks"][0]["minor"])

    def test_sprache_wird_nur_einmal_gehoert(self):
        from unittest import mock
        from dubsplice import control as CT
        x, n = np.random.default_rng(5).normal(0, 0.1, 8000 * 61).astype(np.float32), []
        with mock.patch.object(CT, "_voice", lambda y: n.append(1) or np.ones(10, np.float32)):
            a = CT.voice(x)
            a[:] = 0                                            # wer das Ergebnis ändert, ändert nicht die Vorlage
            self.assertEqual((float(CT.voice(x).sum()), len(n)), (10.0, 1))
            x[100] += 0.01
            CT.voice(x)
        self.assertEqual(len(n), 2)

    def test_winzige_stufen(self):
        """Lagen, die sich um wenige Millisekunden unterscheiden, werden eins. Keine weicht danach mehr als 3 ms ab, alles andere bleibt"""
        from dubsplice import edits as ED
        S = lambda a, b, d, **k: dict(src="de", a=float(a), b=float(b), d=d, **k)
        segs = [S(0, 10, 1.000), S(10, 20, 1.004), S(20, 30, 1.0055), S(30, 40, 1.012), S(40, 50, 1.013, manual=True), dict(src="en", a=50.0, b=52.0), S(52, 60, 1.013), S(60, 70, 1.014), S(70, 80, 1.2)]
        out, n = ED.fewer_cuts(segs)
        self.assertEqual((n, [(s["src"], s["a"], s["b"]) for s in out]), (3, [("de", 0, 30), ("de", 30, 40), ("de", 40, 50), ("en", 50, 52), ("de", 52, 70), ("de", 70, 80)]))
        for s in segs:
            t = next(x for x in out if x["a"] <= s["a"] < x["b"])
            self.assertLessEqual(abs(t.get("d", 0) - s.get("d", 0)), 0.003 + 1e-9)
        stairs = [S(i, i + 1, i * 0.002) for i in range(40)]                              # eine lange Treppe darf nicht zu einem Stück zusammenfallen
        self.assertGreater(len(ED.fewer_cuts(stairs)[0]), 9)

    def test_doppelter_satz_ohne_stimme(self):
        """Sprechen beide, läuft das Original kurz ohne Stimme, aber nur mit Modell und nicht länger als drei Sekunden"""
        from dubsplice import control as CT
        S = lambda a, b, d: dict(src="de", a=float(a), b=float(b), d=float(d))
        talk, loud = np.zeros(int(100 * CT.HZ)), np.ones(int(100 * CT.HZ))
        talk[int(10 * CT.HZ):int(20 * CT.HZ)] = 1
        for jump, hush, want in ((1.5, True, True), (1.5, False, None), (4.0, True, None)):
            segs = [S(0, 20, 0), S(20, 50, -jump)]
            CT.no_repeat(segs, loud, talk, hush=hush)
            self.assertEqual(next((s.get("calm") for s in segs if s["src"] == "en"), None), want)

    def test_notizen(self):
        """Sie werden geprüft, kommen ins Projekt und ohne Dateinamen in die Fassung zum Einschicken"""
        import json
        from dubsplice import sharing as SHA
        got = WA._notes([dict(t=12.34, text="  Satz doppelt  "), dict(t="x", text="nein"), dict(t=5, text=" "), 7, dict(t=9, text="y" * 900)])
        self.assertEqual([(n["t"], len(n["text"])) for n in got], [(12.3, 12), (9.0, 500)])
        self.assertEqual(WA._notes(None), [])
        p = self.path("Geheimer Film.dubsplice.json")
        job_ = dict(en_path=self.path("Geheimer Film.mkv"), de_path=self.path("Andere Quelle.avi"), out_dir=self.dir, out_name="Geheimer Film")
        with open(p, "w", encoding="utf-8") as f:
            json.dump(dict(version=1, program="DubSplice", job=job_, segs=[], plan=[], ratio=[1, 1], E_dur=10.0, G_dur=10.0, notes=[dict(t=4311.9, text="Hier wiederholt sich in Geheimer Film ein Satz")]), f)
        n, = SHA.clean(p)["notes"]
        self.assertEqual(n["t"], 4311.9)
        self.assertIn("wiederholt sich", n["text"])
        self.assertNotIn("Geheimer", n["text"])

    def test_wiederholen_und_einrasten(self):
        """Zurückgenommenes lässt sich wieder anbringen, bis etwas Neues geändert wird. Einrasten nur dort, wo in keinem der beiden Stücke gesprochen wird"""
        from dubsplice import control as CT
        q = self.queue()
        at = lambda: next(s["src"] for s in q.review["segs"] if s["a"] <= 20.5 < s["b"])
        q.edit(dict(what="src", a=20, b=21, src="en"))
        self.assertEqual((at(), q.undo()["again"], at()), ("en", 1, "de"))
        v = q.undo(True)
        self.assertEqual((at(), v["again"], v["undo"]), ("en", 0, 1))
        q.undo()
        q.edit(dict(what="src", a=30, b=31, src="sil"))
        with self.assertRaises(WA.Problem):
            q.undo(True)
        pE, pG = np.zeros(int(60 * CT.HZ)), np.zeros(int(60 * CT.HZ))
        pG[int(10 * CT.HZ):int(12 * CT.HZ)] = 1                                                   # im linken Stück bei 10 bis 12 s, im rechten 2 s später
        got = CT.calm_spots(dict(src="de", d=0.0), dict(src="de", d=-2.0), pE, pG, 8.0, 16.0)
        self.assertEqual([(round(a, 1), round(b, 1)) for a, b in got], [(8.0, 10.0), (14.0, 16.0)])
        self.assertEqual(len(CT.calm_spots(dict(src="en", d=0.0), dict(src="sil"), pE, pG, 8.0, 16.0)), 1)

    def test_von_selbst_begonnenes_macht_platz(self):
        """Der nächtliche Prüfsatz weicht, sobald jemand etwas startet. Was jemand selbst begonnen hat, wird nicht abgebrochen"""
        import threading
        import time
        q, ended = WA.Queue(), []

        def slow(P):
            for _ in range(600):
                if ff.CANCEL.is_set():
                    ended.append(1)
                    raise ff.Cancelled()
                time.sleep(0.02)
        self.assertTrue(q._alone())
        q._side_start("Prüfsatz", slow, auto=True)
        done = threading.Event()
        q._side_start("Dub Doctor", lambda P: done.set() or dict(ok=1))
        self.assertTrue(done.wait(5))
        q.side_worker.join(5)
        self.assertEqual((ended, q.side["what"], q.side["result"], q._alone()), ([1], "Dub Doctor", dict(ok=1), False))
        q._side_start("Spuren ordnen", slow)
        with self.assertRaisesRegex(WA.Problem, "Spuren ordnen"):
            q._side_start("Dub Doctor", lambda P: None)
        self.assertEqual(ended, [1])
        q.side_stop()
        q.side_worker.join(5)
        q._side_start("Schnelltest", slow, yields=True)          # selbst begonnen, macht aber trotzdem Platz
        q._side_start("Dub Doctor", lambda P: dict(ok=2))
        q.side_worker.join(5)
        self.assertEqual((ended, q.side["result"]), ([1, 1, 1], dict(ok=2)))

    def test_texte_der_originalstellen(self):
        """Die Stelle beim Zeiger kommt zuerst, Gemerktes wird nicht noch einmal gemacht, und nach einer Änderung nur das Neue"""
        from dubsplice import captions as CAP
        en, de = (lambda a, b: dict(src="en", a=a, b=b)), (lambda a, b: dict(src="de", a=a, b=b, d=0.0))
        segs = [en(0.0, 10.0), de(10.0, 100.0), en(100.0, 170.0), de(170.0, 200.0), en(200.0, 200.5)]
        self.assertEqual(CAP.parts(segs), [(0.0, 10.0), (100.0, 123.3), (123.3, 146.7), (146.7, 170.0)])          # Kurzes braucht keinen Text, Langes geht in Teilen
        asked, memo = [], {}

        def source(a, b):
            asked.append(a)
            return [(a + 1, a + 2, "<i>Hello</i>\nthere"), (a + 3, a + 4, " ")]
        turn = lambda texts: [t.upper() for t in texts]
        r = CAP.step(segs, memo, 130.0, source, turn, budget=0)
        self.assertEqual((asked, len(r["rows"]), r["rows"][0]["was"], r["rows"][0]["text"], r["spans"]), ([123.3], 1, "Hello there", "HELLO THERE", 4))
        self.assertLess(r["done"], 1)
        r = CAP.step(segs, memo, 0.0, source, turn, budget=60)
        self.assertEqual((r["done"], asked, [x["a"] for x in r["rows"]]), (1.0, [123.3, 0.0, 100.0, 146.7], [1.0, 101.0, 124.3, 147.7]))
        CAP.step(segs[:1] + [en(10.0, 30.0)], memo, 0.0, source, turn)
        self.assertEqual(asked[4:], [0.0])
        self.assertEqual(CAP.step([de(0.0, 9.0)], {}, 0.0, source, turn), dict(done=1.0, rows=[], spans=0))
        self.assertEqual(CAP.from_subs([(1.5, 2.5, "a"), (9.8, 11.0, "b")], 0.5, 0.0, 9.0), [(1.0, 2.0, "a")])

    def test_pegelsprung_angleichen(self):
        """Aus einem Projekt fehlen die Pegel, der gemessene Sprung ist aber gespeichert. Angleichen erledigt die Frage, ohne sie noch einmal zu stellen"""
        q = self.queue()
        q.review["res"].pop("envE", None)
        q.review["segs"][1]["level_jump"] = 14.0
        q.edit(dict(what="gain", a=50.0, b=100.0, db=-1.0))
        loud = lambda v: [s["why"] for s in v["spots"] if "Lautstärke" in s["why"]]
        v = q.edit(dict(what="gain", a=50.0, b=100.0, db=-1.0))
        self.assertEqual((v["cuts"][0]["jump"], loud(v)), (12.0, ["Die Lautstärke springt um 12 dB."]))
        v = q.edit(dict(what="gain", a=50.0, b=100.0, db=-12.0))
        self.assertEqual((v["cuts"][0]["jump"], loud(v)), (0.0, []))

    def test_schere_kleben_fades(self):
        """Teilen ist nur ein Strich, bis jemand ein Teilstück ändert. Fades hängen am Rand und wandern mit dem Schnitt"""
        q = self.queue()
        see = lambda v: [(s["src"], s["a"], s["b"]) for s in v["pieces"]]
        v = q.edit(dict(what="split", t=20.0))
        self.assertEqual((see(v), len(q.review["segs"]), v["splits"][0]["least"]), ([("de", 0, 20), ("de", 20, 50), ("en", 50, 100)], 2, 0.1))
        self.assertRaises(WA.Problem, q.edit, dict(what="split", t=20.03))                 # ein Bild muss dazwischen passen, mehr nicht
        self.assertEqual(len(q.edit(dict(what="split", t=20.05))["splits"]), 2)
        q.undo()
        q.edit(dict(what="split", t=30.0))
        v = q.edit(dict(what="slip", a=20.0, b=30.0, by=0.5))                      # nur das mittlere Stück
        self.assertEqual([(s["a"], s["b"], s["d"]) for s in v["pieces"][:3]], [(0, 20, 0.0), (20, 30, -0.5), (30, 50, 0.0)])
        with self.assertRaisesRegex(WA.Problem, "nicht verbinden"):
            q.edit(dict(what="join", t=20.0))
        self.assertEqual(len(q.review["segs"]), 4)                                  # der Versuch hat nichts verändert
        q.undo()
        self.assertEqual(see(q.edit(dict(what="join", t=20.0))), [("de", 0, 30), ("de", 30, 50), ("en", 50, 100)])
        self.assertRaises(WA.Problem, q.edit, dict(what="join", t=50.0))
        q.edit(dict(what="fade", t=50.0, side="in", secs=2.0))
        v = q.edit(dict(what="fade", t=50.0, side="out", secs=1.0))
        self.assertEqual((v["fades"], q.review["segs"][1]["xf"]), ([[50.0, "in", 2.0], [50.0, "out", 1.0]], 0.004))
        q.review["_edits"].append(("cut", 50.0, 48.0))
        self.assertEqual([f[0] for f in q.edit(dict(what="split", t=70.0))["fades"]], [48.0, 48.0])
        v = q.edit(dict(what="fade", t=48.0, side="out", secs=0))
        self.assertEqual((v["fades"], v["mine"][-1]["text"]), ([[48.0, "in", 2.0]], "0:00:48: Ausblenden entfernt"))
        self.assertRaises(WA.Problem, q.edit, dict(what="fade", t=48.0, side="oben", secs=1))
        self.assertEqual(q.edit(dict(what="fade", t=48.0, side="in", secs=2.0, bend=[.5, .2]))["fades"], [[48.0, "in", 2.0, [.5, .2]]])
        self.assertEqual(q.edit(dict(what="fade", t=48.0, side="in", secs=2.0, bend=None))["fades"], [[48.0, "in", 2.0]])

    def test_kurve_und_fades_zusammen(self):
        from dubsplice import dynamics as DY
        self.assertEqual(DY.points({}), [])
        g = lambda t, **res: 20 * np.log10(max(1e-3, float(DY.own_gain(DY.points(res), np.array([t]))[0])))
        both = dict(own_curve=[[0.0, -6.0], [100.0, -6.0]], own_fades=[[10.0, "in", 4.0], [30.0, "out", 2.0]])
        for t, want in ((5.0, -6), (12.0, -12), (14.5, -6), (20.0, -6), (29.0, -12), (30.5, -6)):
            self.assertAlmostEqual(g(t, **both), want, delta=0.3, msg=t)
        self.assertLess(g(10.0, **both), -55)

    def test_fade_mit_zwischenpunkt(self):
        """Der Verlauf geht glatt durch den Punkt, steigt immer und ist am Rand still. Auf der Geraden bleibt es der alte Fade"""
        from dubsplice import dynamics as DY, project as PJ
        for b in ((.5, .2), (.5, .9), (.05, .98), (.95, .02), (.2, .6)):
            y = DY.bow(np.linspace(0, 1, 300), b)
            self.assertTrue((np.diff(y) >= -1e-9).all() and abs(y[0]) < 1e-9 and abs(y[-1] - 1) < 1e-9, b)
            self.assertAlmostEqual(float(DY.bow([b[0]], b)[0]), b[1], delta=1e-6)
        g = lambda t, *f: float(DY.own_gain(DY.points(dict(own_fades=[list(f)])), np.array([t]))[0])
        self.assertAlmostEqual(g(12.0, 10.0, "in", 4.0, [.5, .2]), .2, delta=.01)
        self.assertAlmostEqual(g(28.0, 30.0, "out", 4.0, [.5, .2]), .2, delta=.01)
        self.assertAlmostEqual(g(12.0, 10.0, "in", 4.0), .5, delta=.01)
        self.assertEqual((g(10.0, 10.0, "in", 4.0, [.5, .2]), g(20.0, 10.0, "in", 4.0, [.5, .2])), (0.0, 1.0))
        self.assertEqual([DY.bend(x) for x in (None, "x", [1], [.5, .5], [.5, "a"], [True, .2])], [None] * 6)
        self.assertEqual(PJ._fades([[1, "in", 2, [.5, .2]], [1, "in", 2, "kaputt"], [3, "out", 1]]), [[1.0, "in", 2.0, [.5, .2]], [1.0, "in", 2.0], [3.0, "out", 1.0]])

    def test_andere_wahl_aendert_nur_ihre_stelle(self):
        """Der gezeigte Plan ist nachgebessert. Wählt jemand an einer Stelle etwas anderes, bleibt der Rest, wie er ist"""
        from dubsplice import edits as ED
        en, de = (lambda a, b: dict(src="en", a=a, b=b)), (lambda a, b, d: dict(src="de", a=a, b=b, d=d))
        old = [en(0.0, 10.0), de(10.0, 50.0, 1.0), de(50.0, 60.0, 1.2), de(60.0, 100.0, 1.0)]
        new = [de(0.0, 4.0, 0.5), en(4.0, 10.0), *old[1:]]
        now = [en(0.0, 9.98), de(9.98, 100.0, 1.0)]                              # hier war der Sprung bei 50 schon geglättet
        self.assertEqual(ED.changed_spans(old, new), [(0.0, 4.0)])
        got = ED.only_there(now, old, new)
        self.assertEqual([(s["src"], s["a"], s["b"]) for s in got], [("de", 0.0, 4.0), ("en", 4.0, 9.98), ("de", 9.98, 100.0)])
        self.assertEqual([(s["src"], s["a"], s["b"]) for s in ED.only_there(got, new, old)][-1], ("de", 9.98, 100.0))
        self.assertEqual(len(ED.only_there(now, old, old)), 2)
        self.assertEqual([s["a"] for s in ED.only_there(old, old, new)], [s["a"] for s in new])

    def test_verdeckter_tempofehler(self):
        """Der Versatz steigt gleichmäßig und springt zurück: Das ist ein falsches Tempo, keine Folge von hundert Schnitten"""
        from dubsplice import align as AL
        rng = np.random.default_rng(3)
        t = np.sort(rng.uniform(0, 4800, 160))
        saw = [(0, x, 0.64e-3 * (x % 230) + rng.normal(0, 0.8e-3)) for x in t]
        self.assertAlmostEqual(AL._hidden_tempo(saw) * 1e6, 640, delta=25)
        self.assertIsNone(AL._hidden_tempo([(0, x, rng.normal(0, 0.8e-3)) for x in t]))                       # Tempo stimmt
        self.assertIsNone(AL._hidden_tempo([(0, x, np.floor(x / 37) * 7 % 5 * 0.02) for x in t]))              # nur Sprünge
        self.assertIsNone(AL._hidden_tempo([(0, x, rng.uniform(-0.05, 0.05)) for x in t]))                     # Zufall
        self.assertIsNone(AL._hidden_tempo(saw[:12]))
        # Es darf nicht darauf ankommen, wie dicht gemessen wurde: Mit einem Punkt alle zwei Sekunden blieb der Fehler früher unerkannt
        for step in (1.0, 2.0, 5.0, 20.0):
            dense = [(0, x, 0.64e-3 * (x % 95) + rng.normal(0, 0.8e-3)) for x in np.arange(0, 4800, step)]
            self.assertAlmostEqual(AL._hidden_tempo(dense) * 1e6, 640, delta=25)
            self.assertIsNone(AL._hidden_tempo([(0, x, rng.normal(0, 0.8e-3)) for x in np.arange(0, 4800, step)]))

    def test_zweite_chance_beim_tempo(self):
        """Der Ton verrät das falsche Tempo erst beim Verfolgen. Dann beginnt die Analyse neu, aber nur einmal und nur, wenn es wirklich so ist"""
        from fractions import Fraction
        from dubsplice import pipeline as PL
        saw = [(0, x, 0.64e-3 * (x % 95)) for x in np.arange(0.0, 4800, 2)]
        plan, said = [dict(start=0, end=1, d=0)] * 40, []
        j = job("a", "b", self.dir)
        self.assertTrue(PL._sawtooth(j, dict(ratio=Fraction(1), plan=plan, _points=saw), said.append))
        self.assertAlmostEqual(float(j._ratio) * 1e6, 1e6 / 1.00064, delta=20)
        self.assertFalse(PL._sawtooth(j, dict(ratio=Fraction(1), plan=plan, _points=saw), said.append))                   # kein zweites Mal
        self.assertEqual(len(said), 1)
        for res in (dict(plan=plan, _points=[(0, x, 0.0) for x in np.arange(0.0, 4800, 2)]), dict(plan=plan[:5], _points=saw), dict(plan=plan)):
            self.assertFalse(PL._sawtooth(job("a", "b", self.dir), dict(res, ratio=Fraction(1)), said.append))

    def test_original_ohne_stimme(self):
        """Ohne Modell geprüft: Die Maske bestimmt, was verschwindet. Lage, Länge und Nähte müssen stimmen, und wo nichts gesprochen wird, bleibt der Ton gleich"""
        from unittest import mock
        from dubsplice import edits as ED, project as PJ, stems as SM
        t = np.arange(20 * SM.SR) / SM.SR
        x = np.stack([np.sin(2 * np.pi * 300 * t) * 0.3, np.sin(2 * np.pi * 5000 * t) * 0.2], 1).astype(np.float32)
        with mock.patch.object(SM, "_mask", lambda X: np.zeros(X.shape)):
            self.assertLess(float(np.abs(SM.calm(x) - x).max()), 1e-4)
            self.assertEqual(SM.calm(x[:44100 * 3], 44100).shape, (44100 * 3, 2))
        low = lambda X: np.broadcast_to((np.arange(X.shape[0]) < 60)[:, None], X.shape).astype(float)               # unter 1400 Hz ist hier „Stimme“
        with mock.patch.object(SM, "_mask", low):
            y = SM.calm(x)
            self.assertEqual(y.shape, x.shape)
            self.assertLess(float(np.abs(y[4800:-4800, 0]).max()), 0.01)
            self.assertLess(float(np.abs(y[4800:-4800, 1] - x[4800:-4800, 1]).max()), 0.01)

            class Stream:
                def read(self, a, n):
                    i = np.arange(a, a + n)
                    return np.where(((i >= 0) & (i < len(x)))[:, None], x[np.clip(i, 0, len(x) - 1)], 0)
            c = SM.Calm(Stream(), 100000, 200000, SM.SR, 50)
            self.assertLess(float(np.abs(c.read(100000 + 7, 5000)[:, 1] - x[100007:105007, 1]).max()), 0.01)
        S = [dict(src="de", a=0.0, b=10.0, d=0.0), dict(src="en", a=10.0, b=12.0, gain=2.0), dict(src="de", a=12.0, b=20.0, d=0.0), dict(src="en", a=20.0, b=40.0)]
        r = ED.set_range(S, 10.0, 12.0, "calm")
        self.assertEqual((r[1]["src"], r[1]["calm"], r[1]["gain"]), ("en", True, 2.0))
        self.assertNotIn("calm", ED.set_range(r, 10.0, 12.0, "en")[1])
        self.assertNotIn("calm", ED.set_range(r, 10.0, 12.0, "de", 50.0)[1])
        self.assertTrue(ED.set_range(S, 2.0, 4.0, "calm")[1]["calm"])
        self.assertEqual([bool(s.get("calm")) for s in ED.calm_small(S, 3.0)[0]], [False, True, False, False])
        self.assertIn("calm", PJ.SEG_KEYS)
        self.assertEqual(WA._answers([["s1", dict(kind="calm", t=1.0, a=1.0, b=2.0, was="en")]])[0][1]["kind"], "calm")

    def test_doppelter_satz_wird_vermieden(self):
        """Der Ton springt zurück und das Original schweigt: Dort läuft das Original, alles dahinter bleibt, wo es war. Sprechen beide, ändert sich nichts"""
        from dubsplice import control as CT
        S = lambda a, b, d, **k: dict(src="de", a=float(a), b=float(b), d=float(d), **k)
        talk, calm = np.zeros(int(100 * CT.HZ)), np.zeros(int(100 * CT.HZ))
        talk[int(18 * CT.HZ):int(20 * CT.HZ)] = 1
        segs = [S(0, 20, 0), S(20, 50, -1.5)]
        self.assertEqual(CT.no_repeat(segs, calm, talk), [(20.0, 21.5)])
        self.assertEqual([(s["src"], s["a"], s["b"]) for s in segs], [("de", 0, 20), ("en", 20, 21.5), ("de", 21.5, 50)])
        self.assertEqual(CT.twice(segs, talk), [])
        loud = np.ones_like(calm)
        for other in ((loud, talk, {}), (calm, calm, {}), (calm, talk, dict(check=1))):
            segs = [S(0, 20, 0), S(20, 50, -1.5, **other[2])]
            self.assertEqual((CT.no_repeat(segs, *other[:2]), len(segs)), ([], 2))
        late = calm.copy()
        late[int(20 * CT.HZ):int(22 * CT.HZ)] = 1                                         # erst danach spricht das Original: Der Wechsel liegt davor
        segs = [S(0, 20, 0), S(20, 50, -1.5)]
        self.assertEqual(CT.no_repeat(segs, late, talk), [(18.5, 20.0)])

    def test_satz_laeuft_zweimal(self):
        """Springt die Fassung zurück und wird dort gesprochen, steht es in der Kontrolle, sonst nicht"""
        from dubsplice import control as CT
        S = lambda a, b, d: dict(src="de", a=float(a), b=float(b), d=float(d))
        segs, talk = [S(0, 20, 0), S(20, 50, -3), dict(src="en", a=50.0, b=100.0)], np.zeros(int(100 * CT.HZ))
        self.assertEqual(CT.twice(segs, talk), [])                                        # nur Musik oder Geräusch
        talk[int(17 * CT.HZ):int(20 * CT.HZ)] = 1
        (first, again, said, _end), = CT.twice(segs, talk)
        self.assertEqual((first, again), (17.0, 20.0))
        self.assertAlmostEqual(said, 3.0, delta=0.1)
        self.assertEqual(CT.twice([S(0, 20, 0), S(20, 50, 3)], talk), [])                 # nach vorn gesprungen: nichts doppelt
        self.assertEqual(CT.twice([S(0, 20, 0), S(200, 250, -190)], talk), [])            # Rückblende Minuten später
        q = self.queue()
        q.review["control"].voices, q.review["segs"] = (talk, talk), segs
        x, = [x for x in WA.Queue._review_view(q.review)["spots"] if "zweites Mal" in x["why"]]
        self.assertEqual(x["t"], 21.0)

    def test_wechsel_in_sprache_nur_mit_zweitem_hinweis(self):
        """Liegt ein Wechsel in Sprache, wird nur gefragt, wenn auch die Prüfung der Wörter dort etwas findet oder noch etwas anderes auffällt"""
        q = self.queue()
        segs = [dict(src="de", a=float(a), b=float(a + 30), d=float(-a / 100)) for a in range(0, 300, 30)]
        for i in (3, 5, 7):
            segs[i]["moved_in"] = dict(de_speech=True)
        segs[7]["level_jump"] = 12.0
        q.review["segs"] = segs
        q.review["res"].update(chopped=[150.1], dialog=[], silent=[], why=[])
        got = {x["t"]: bool(x.get("minor")) for x in WA.Queue._review_view(q.review)["spots"] if "mitten in Sprache" in x["why"]}
        self.assertEqual(got, {90.0: True, 150.0: False, 210.0: False})

    def test_lautstaerke_zwischen_langen_stuecken(self):
        """Dieselbe Tonspur auf beiden Seiten und beide Stücke lang: keine Frage. Mit einem kurzen Stück oder dem Original daneben schon"""
        q, at = self.queue(), 0.0
        segs = []
        for n, (src, long) in enumerate((("de", 40), ("de", 40), ("de", 3), ("de", 40), ("en", 40), ("de", 40))):
            segs.append(dict(src=src, a=at, b=at + long, d=-0.1 * n))
            at += long
        for i in (1, 2, 5):
            segs[i]["level_jump"] = 12.0
        q.review["segs"] = segs
        q.review["res"].update(chopped=[], dialog=[], silent=[], why=[])
        got = {x["t"]: bool(x.get("minor")) for x in WA.Queue._review_view(q.review)["spots"] if "springt" in x["why"]}
        self.assertEqual(got, {40.0: True, 80.0: False, 163.0: False})

    def test_belege(self):
        """Grün ist, was Geräusche bestätigen. Offen bleibt, wo lange nichts bestätigt und gesprochen wird. Nach einer Änderung wird nur das Geänderte neu gemessen"""
        from dubsplice import checks as CK, control as CT
        q, talk = self.queue(), np.ones(int(300 * CT.HZ))
        q.review["segs"] = [dict(src="de", a=0.0, b=100.0, d=0.0), dict(src="en", a=100.0, b=110.0), dict(src="de", a=110.0, b=140.0, d=1.0)]
        q.review["control"].sound, q.review["control"].voices = (0, 0), (talk, talk)
        seen = []

        def hits(sound, a, b, d, when, known=()):
            seen.append(a)
            t = np.arange(a + 2, b if d else 50.0, 4.0)
            return np.zeros(len(t)), t
        with mock.patch.object(CK, "clear_hits", hits):
            r = q.proof()
            self.assertEqual((r["done"], r["open"]), (1.0, [[47.2, 100.0]]))
            self.assertEqual(r["good"][0], [0.8, 3.2, "t"])
            q.review["segs"][2]["d"] = 2.0
            q.proof()
        self.assertEqual(seen, [0.0, 110.0, 110.0])
        talk[:] = 0
        self.assertEqual(q.proof()["open"], [])                               # niemand spricht: nichts anzuhören

    def test_belegtes_fragt_niemand(self):
        """Was auf beiden Seiten belegt ist, wird zurückgestellt. Eine lange Stelle ohne Beleg kommt dazu"""
        q = self.queue()
        q.review["segs"] = [dict(src="de", a=0.0, b=100.0, d=0.0), dict(src="de", a=100.0, b=200.0, d=1.0, level_jump=12.0), dict(src="en", a=200.0, b=260.0, level_jump=15.0)]
        q.review["checks"] = [dict(id=1, kind="uncertain", title="Abschnitt passt nicht sicher", detail="", a=20.0, b=30.0, choice="base", default="base", opts=[])]
        q.review["res"].update(chopped=[], dialog=[], silent=[], why=[], proof=dict(good=[[0, 99, "t"], [101, 130, "p"]], open=[[140.0, 199.0]], share=0.7))
        v = WA.Queue._review_view(q.review)
        self.assertTrue(v["checks"][0]["minor"])
        self.assertEqual({x["t"]: bool(x.get("minor")) for x in v["spots"]}, {100.0: True, 140.0: False, 200.0: False})

    def test_gewicht_und_sicherheit(self):
        s = {x["t"]: x for x in WA.Queue._review_view(self.queue().review)["spots"]}
        self.assertGreater(s[44.0]["w"], s[60.5]["w"])
        self.assertIn("8 s lang", s[44.0]["sure"])
        self.assertIn("Unsicher", s[60.5]["sure"])
        self.assertIn("Ziemlich sicher", s[6.0]["sure"])

    def test_aenderungen_einzeln_zuruecknehmen(self):
        q = self.queue()
        q.edit(dict(what="src", src="en", a=10, b=12))
        v = q.edit(dict(what="gain", a=20, b=30, db=-3))
        self.assertEqual([x["text"] for x in v["mine"]], ["0:00:10 bis 0:00:12: Englisch", "0:00:20 bis 0:00:30: 3 dB leiser"])
        v = q.drop_edit("e0")                                       # die erste geht, die zweite bleibt
        self.assertEqual([x["text"] for x in v["mine"]], ["0:00:20 bis 0:00:30: 3 dB leiser"])
        self.assertEqual({s["src"] for s in v["pieces"] if s["b"] <= 50}, {"de"})
        self.assertEqual(len(q.undo()["mine"]), 2)
        self.assertRaises(WA.Problem, q.drop_edit, "e7")

    def test_beide_bilder(self):
        for n, c in (("a.mkv", "red"), ("b.mkv", "blue")):
            ffmpeg("-f", "lavfi", "-i", f"color={c}:s=320x240:r=25:d=20", "-c:v", "libx264", "-preset", "ultrafast", self.path(n))
        q = self.queue(de_video=self.path("b.mkv"))
        q.review["frames"].update(en_video=self.path("a.mkv"))
        with open(self.path("x.mp4"), "wb") as f:
            f.write(q.both(10))
        i = ff.probe(self.path("x.mp4"))
        self.assertEqual((i["video"][0]["width"], i["video"][0]["height"], len(i["audio"])), (960, 360, 1))
        self.assertAlmostEqual(i["duration"], 6, delta=0.2)


if __name__ == "__main__":
    main()
