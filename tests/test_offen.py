"""Fertige Analysen ungeschriebener Filme, DVDs mit mehreren Filmen, zwei verschiedene Filme, stotternder Ton."""
import os
import time
from unittest import main, mock

import numpy as np
from hilfe import SR, Fall, ff, film, job, write
from dubsplice import branding as B, control as CT, dvd as D, store as ST, webapp as WA
from dubsplice.pipeline import run_job


class Offen(Fall):
    def setUp(self):
        super().setUp()
        p = mock.patch.object(B, "data_dir", return_value=self.path("daten"))
        p.start()
        self.addCleanup(p.stop)

    def until(self, what, secs=90):
        t = time.time()
        while not what():
            self.assertLess(time.time() - t, secs)
            time.sleep(0.05)

    def test_nach_abbruch_gleich_wieder_im_editor(self):
        """Abgebrochen und noch einmal versucht: keine neue Analyse, die eigene Änderung ist noch da. Ist der Film geschrieben, gilt wieder das Projekt daneben"""
        en, de = film(4)
        de = np.concatenate([de[:60 * SR], de[80 * SR:]])
        a, b = write(self.path("en.flac"), en), write(self.path("de.flac"), de)
        q, seen = WA.Queue(), []
        q.say = lambda t: seen.append(str(t))
        j = dict(id=1, _job=job(a, b, self.path("aus"), ref_lang="en", adj_lang="de", review=True, dialog_check=True, out_name="film"), name="film", status="wartet", ref="", adj="", error=None, result=None, progress=None)
        os.makedirs(self.path("aus"))
        with q.lock:
            q.jobs.append(j)
        q.start()
        self.until(lambda: q.pending)
        q.edit(dict(what="src", src="sil", a=10.0, b=12.0))
        there = os.listdir(ST._path(ST.OPEN))
        self.assertEqual(len(there), 1)
        q.cancel(1)
        self.until(lambda: j["status"] == "abgebrochen")
        self.assertFalse(any("schon analysiert" in t for t in seen))
        with mock.patch("dubsplice.pipeline._analyze", side_effect=AssertionError("neu analysiert")):
            q.retry(1)
            self.until(lambda: q.pending or j["status"] == "Fehler")
            self.assertEqual(j["status"], "läuft", j.get("error"))
            self.assertTrue(any("schon analysiert" in t for t in seen))
            self.assertIn("sil", [s["src"] for s in q.review["segs"]])
            q.accept([], None, [])
            self.until(lambda: j["status"] in ("fertig", "Fehler"))
        self.assertEqual(j["status"], "fertig", j.get("error"))
        self.assertEqual(os.listdir(ST._path(ST.OPEN)), [])
        self.assertTrue(os.path.isfile(self.path("aus", "film.dubsplice.json")))

    def test_schluessel(self):
        """Name und Zielordner spielen keine Rolle, eine andere Einstellung schon"""
        a, b = write(self.path("a.flac"), np.zeros(SR, np.float32)), write(self.path("b.flac"), np.zeros(SR, np.float32))
        p = lambda **k: ST.open_path(job(a, b, k.pop("aus", self.dir), **k))
        self.assertEqual(p(), p(out_name="anders", aus=self.path("x")))
        self.assertNotEqual(p(), p(no_cuts=True))


class Dvd(Fall):
    def test_mehrere_filme(self):
        """Fast gleich lange Titel sind vermutlich verschiedene Filme, Trailer und Folgen nicht"""
        t = lambda *xs: [dict(duration=float(x)) for x in xs]
        self.assertEqual(D.films(t(5415, 80, 95, 5386)), [0, 3])
        self.assertEqual(D.films(t(5400, 1500, 60)), [0])
        self.assertEqual(D.films(t(1300, 1290, 1310)), [])
        self.assertEqual(D.films([]), [])


class Verschieden(Fall):
    def test_haelt_nach_dem_weitermachen_an(self):
        """Wer trotz Warnung weitermacht, wartet sonst über eine Stunde auf Unsinn"""
        a, b = write(self.path("a.flac"), film(5)[0]), write(self.path("b.flac"), film(6)[1])
        with self.assertRaises(RuntimeError):
            run_job(job(a, b, self.path("o")), lambda m: None, lambda d: None, ask=lambda q: True)


class Stottern(Fall):
    def test_wiederholungen(self):
        """Derselbe kurze Ton viermal hintereinander: Nur das erste Stück bleibt. Zweimal, oder kleine Nachbesserungen am Band, bleiben unberührt"""
        chain = lambda n: [dict(src="de", a=0.0, b=20.0, d=0.0)] + [dict(src="de", a=20.0 + 1.5 * k, b=21.5 + 1.5 * k, d=-1.5 * (k + 1)) for k in range(n)] + [dict(src="de", a=20.0 + 1.5 * n, b=60.0, d=5.0)]
        got = CT.stutter(chain(4))
        self.assertEqual([(s["src"], s["a"], s["b"]) for s in got], [("de", 0.0, 20.0), ("en", 20.0, 26.0), ("de", 26.0, 60.0)])
        self.assertEqual(CT.stutter(chain(1)), chain(1))
        drift = [dict(src="de", a=2.0 * k, b=2.0 * k + 2, d=-.03 * k) for k in range(9)]
        self.assertEqual(CT.stutter(drift), drift)


if __name__ == "__main__":
    main()
