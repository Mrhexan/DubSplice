"""Lieder erkennen, Antworten behalten, einzelne Stellen eines fertigen Films neu schreiben."""
import json
import os
from unittest import main, mock

import numpy as np
from hilfe import SR, Fall, ffmpeg, film, job, movie, write
from dubsync import control as CT, doctor as DO, ff, refill as RF, store as ST, webapp as WA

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
        p = self.path("out", os.path.splitext(name)[0] + ".dubsync.json")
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

    def test_antworten_werden_geprueft(self):
        good = ["s12.5", dict(kind="en", t=12.5, title="Satz fehlt", a=11.0, b=13.0, was="de", fremd="x")]
        self.assertEqual(WA._answers([good, ["x", dict(kind="böse")], "quatsch", [1, 2]]), [["s12.5", dict(kind="en", t=12.5, title="Satz fehlt", a=11.0, b=13.0, was="de")]])
        self.assertEqual(WA._answers(None), [])

    def test_ganzer_weg(self):
        """Anpassen, Antwort speichern, danach zwei Sekunden Originalton einsetzen, ohne neu zu analysieren."""
        from dubsync.pipeline import run_job
        en, de = film(3)
        a, b = movie(self.path("a.mkv"), en, 3), movie(self.path("b.mkv"), de, 3)

        def review(d):
            d["res"]["answers"] = [["s1.0", dict(kind="ok", t=1.0, title="t")]]
            return d["segs"]
        r = run_job(job(a, b, self.path("out"), mux_mkv=True, review=True, out_name="Film"), lambda m: None, lambda d: None, ask=lambda q: True, review=review)
        with open(self.path("out", "Film.dubsync.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["answers"][0][0], "s1.0")
        log = []
        r = run_job(RF.job(r["output"], [(60.0, 62.0)]), log.append, lambda d: None)
        self.assertTrue(r["output"].endswith("Film (ergänzt).mkv"))
        self.assertTrue(any("Projekt geladen" in x for x in log))
        new, ref = (ff.read_all_mono(r["output"], k, 8000) for k in (0, 1))
        same = lambda t: np.corrcoef(new[int(t * 8000):int((t + 1) * 8000)], ref[int(t * 8000):int((t + 1) * 8000)])[0, 1]
        self.assertGreater(same(60.5), 0.95)
        self.assertLess(same(30.5), 0.6)


if __name__ == "__main__":
    main()
