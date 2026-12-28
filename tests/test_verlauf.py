"""Verlauf und Warteschlange: verschieben, wiederfinden, Hinweise vor dem Start, Reihenfolge, Höchstdauer."""
import json
import os
import threading
import time
from unittest import main, mock

import numpy as np

from hilfe import SR, Fall, ffmpeg, job, write
from dubsplice import ff, issues as IS, shelf as SH, store as ST, webapp as WA


class Daten(Fall):
    def setUp(self):
        super().setUp()
        p = mock.patch.dict(os.environ, APPDATA=self.path("daten"))
        p.start()
        self.addCleanup(p.stop)
        for d in ("a", "b", "quellen"):
            os.makedirs(self.path(d))

    def put(self, *p, n=10):
        with open(self.path(*p), "wb") as f:
            f.write(b"x" * n)
        return self.path(*p)

    def film(self, hid="1", name="Film (1990)", **more):
        en, de = self.put("quellen", hid + "en.mkv", n=100), self.put("quellen", hid + "de.avi", n=50)
        out = self.put("a", name + ".mkv", n=1000)
        e = dict(id=hid, time=time.time(), output=out, report=self.put("a", name + "_Bericht.html"), project=self.put("a", name + ".dubsplice.json"), ref=hid + "en.mkv", adj=hid + "de.avi", ref_lang="en", adj_lang="de",
                 dur=100.0, bytes=1000, light="grün", why="", secs=10, segs=[], diag=[], hints=[], grade=dict(total=90, grade="gut"), sources=[dict(path=p, size=os.path.getsize(p)) for p in (en, de)])
        ST._write("verlauf.json", [dict(e, **more)] + ST._read("verlauf.json"))
        return out, en, de


class Regal(Daten):
    def test_verschieben_samt_zubehoer(self):
        out, en, de = self.film()
        self.put("a", "Film (1990) - Lange Fassung.mkv")
        IS.memo(out, "Mit Oma geschaut")
        os.makedirs(self.path("a", "Film (1990)_Hoerproben"))
        SH.move("1", self.path("b"))
        self.assertEqual(sorted(os.listdir(self.path("b"))), ["Film (1990).dubsplice.json", "Film (1990).mkv", "Film (1990)_Bericht.html", "Film (1990)_Hoerproben"])
        self.assertEqual(os.listdir(self.path("a")), ["Film (1990) - Lange Fassung.mkv"])                   # eine eigene Fassung, kein Zubehör
        e, = ST.history()
        self.assertTrue(e["there"] and e["has_report"] and e["has_project"])
        self.assertEqual(IS.memo(e["output"]), "Mit Oma geschaut")
        self.put("a", "Film (1990).mkv")
        with self.assertRaisesRegex(ValueError, "gibt es schon"):
            SH.move("1", self.path("a"))
        self.assertRaises(ValueError, SH.move, "1", self.path("b"))
        self.assertRaises(ValueError, SH.move, "9", self.path("a"))

    def test_scheitert_das_verschieben_bleibt_alles(self):
        self.film()
        import shutil
        real, n = shutil.move, []

        def move(a, b):
            n.append(a)
            if len(n) == 2:
                raise OSError(5, "Laufwerk weg")
            return real(a, b)
        with mock.patch.object(SH.shutil, "move", move), self.assertRaisesRegex(ValueError, "ging nicht"):
            SH.move("1", self.path("b"))
        self.assertEqual((len(os.listdir(self.path("a"))), os.listdir(self.path("b"))), (3, []))

    def test_aus_der_liste_nehmen(self):
        """Mehrere auf einmal; Auftrag und Protokoll gehen mit, Dateien und die übrigen Einträge bleiben"""
        def film(n):
            p = {k: self.path(n + e) for k, e in (("output", ".mkv"), ("report", "_Bericht.html"), ("project", ".dubsplice.json"))}
            for f in p.values():
                open(f, "wb").close()
            return dict(p, id=n, time=1.0, ref="a", adj="b", ref_lang="en", adj_lang="de", dur=1.0)
        rows, last = [film(n) for n in "abc"], ST._path("letzter_auftrag.json")
        ST._write("verlauf.json", rows)
        ST._write("letzter_auftrag.json", dict(log="geheim", files=[rows[0]["report"]]))
        q = WA.Queue()
        q.jobs = [dict(id=1, status="fertig", _output=rows[0]["output"]), dict(id=2, status="fertig", _output=rows[2]["output"])]
        q.log = [(1, "geheim")]
        self.assertEqual(q.forget(["b"]), dict(n=1, quiet=False))
        self.assertTrue(os.path.isfile(last))                       # gehört zu einem anderen Film
        self.assertEqual(q.forget(["a", "gibt es nicht", 5]), dict(n=1, quiet=False))
        self.assertEqual(([x["id"] for x in ST.history()], [j["id"] for j in q.jobs], os.path.exists(last), len(q.log)), (["c"], [2], False, 1))
        self.assertEqual(q.forget("c"), dict(n=1, quiet=True))
        self.assertEqual((ST.history(), q.jobs, q.log), ([], [], []))
        self.assertTrue(all(os.path.isfile(x[k]) for x in rows for k in ("output", "report", "project")))
        self.assertEqual(q.forget(["a"]), dict(n=0, quiet=False))
        for bad in (None, [], 5):
            self.assertRaises(WA.Problem, q.forget, bad)

    def test_wiederfinden(self):
        out, *_ = self.film()
        os.makedirs(self.path("b", "Regal", "tief"))
        for n in ("Film (1990).mkv", "Film (1990).dubsplice.json"):
            os.replace(self.path("a", n), self.path("b", "Regal", "tief", n))
        self.put("b", "Film (1990).mkv", n=7)                       # gleicher Name, andere Datei
        self.assertEqual(SH.relocate(self.path("b")), [("Film (1990).mkv", self.path("b", "Regal", "tief"))])
        e, = ST.history()
        self.assertTrue(e["there"] and e["has_project"])
        self.assertTrue(e["report"].startswith(self.path("a")))      # der Bericht blieb liegen

    def test_fehlende_quellen(self):
        """Eine umbenannte Quelle wird an Größe und Länge erkannt, gleich große andere Dateien nicht. Liegt sie auf einem fremden Laufwerk, wird das gesagt"""
        from dubsplice import tidyname as TN
        out, en, de = self.film()
        write(self.path("ton.flac"), np.random.default_rng(1).normal(size=3 * SR) * 0.1)
        p = os.path.splitext(out)[0] + ".dubsplice.json"
        away = "/Volumes/Fremde Platte/quelle.mkv"
        with open(p, "w", encoding="utf-8") as f:
            json.dump(dict(E_dur=3.0, sources=dict(en=dict(path=self.path("alt.flac"), size=os.path.getsize(self.path("ton.flac"))), de=dict(path=away, size=5))), f)
        self.assertEqual({r["path"]: r["drive"] for r in SH.missing()}, {self.path("alt.flac"): None, away: "Fremde Platte"})
        self.assertIn("„Fremde Platte“ ist nicht angeschlossen", TN.gone(away))
        os.makedirs(self.path("neu"))
        os.replace(self.path("ton.flac"), self.path("neu", "ganz anders.flac"))
        with open(self.path("neu", "a.flac"), "wb") as f:                                   # gleich groß, aber kein Ton
            f.write(bytes(os.path.getsize(self.path("neu", "ganz anders.flac"))))
        self.assertEqual(SH.refind(self.path("neu")), [("alt.flac", self.path("neu", "ganz anders.flac"))])
        self.assertEqual(TN.now(self.path("alt.flac")), self.path("neu", "ganz anders.flac"))
        self.assertEqual([r["path"] for r in SH.missing()], [away])

    def test_quellen(self):
        out, en, de = self.film()
        self.assertEqual([e["id"] for e in SH.needed_by(de)], ["1"])
        self.assertEqual(SH.needed_by(out), [])
        self.assertEqual([e["id"] for e in SH.earlier(en, de)], ["1"])
        self.assertEqual(SH.changed(ST.history()[0]), [])
        self.put("quellen", "1de.avi", n=60)
        self.assertEqual(SH.changed(ST.history()[0]), [de])

    def test_hinweise_vor_dem_start(self):
        for n, d in (("en.mkv", 200), ("de.mkv", 60)):
            ffmpeg("-f", "lavfi", "-i", f"sine=d={d}", "-ac", "2", "-metadata:s:a:0", "language=eng", self.path(n))
        j = lambda **k: job(self.path("en.mkv"), self.path("de.mkv"), self.dir, **dict(dict(dialog_check=True), **k))
        self.assertEqual(SH.odd(j()), [])
        self.assertIn("0:02:20 verschieden lang", SH.odd(j(no_cuts=True))[0])
        self.assertIn("Echter Raumklang", SH.odd(j(channels="5.1"))[0])
        self.assertIn("dieselbe Sprache", SH.odd(j(ref_lang="de"))[0])
        self.film(sources=[dict(path=self.path(n), size=1) for n in ("en.mkv", "de.mkv")])
        self.assertEqual([t.split(" am ")[0] for t in SH.odd(j())], ["Diese beiden Dateien hast du", "Seitdem wurde eine der beiden Dateien verändert."])


class Schlange(Daten):
    def queue(self, n=3):
        q = WA.Queue()
        q.start = lambda: None
        for k in range(n):
            q.jobs.append(dict(q._entry(job("a", "b", self.dir, out_name=f"F{k}"), "wartet"), _dur=100.0))
        return q

    def test_ziehen_und_profil(self):
        q = self.queue()
        ids = [j["id"] for j in q.jobs]
        names = lambda: [j["name"] for j in q.jobs]
        q.shift(ids[2], 0, ids[0])
        self.assertEqual(names(), ["F2", "F0", "F1"])
        q.shift(ids[2], 0, -1)
        self.assertEqual(names(), ["F0", "F1", "F2"])
        q.jobs[0]["status"] = "läuft"
        self.assertRaises(WA.Problem, q.shift, ids[0], 0, ids[2])
        ST.save_profile("Meins", dict(declip=True))
        self.assertEqual(q.use_profile("Meins"), dict(n=2))
        self.assertEqual([j["_job"].declip for j in q.jobs], [False, True, True])
        self.assertRaises(WA.Problem, q.use_profile, "Fremd")

    def test_rechenzeit_und_ziel(self):
        """Filme aus einer Projektdatei gehen schneller und zählen getrennt. Was am Ziel im Weg ist, fällt vor dem Rechnen auf."""
        entry = lambda secs, **k: dict(dict(secs=secs, dur=1000.0, output=f"/x/{secs}{k}.mkv"), **k)
        ST._write("verlauf.json", [entry(500), entry(100, quick=True), entry(500), entry(120, quick=True), entry(120, quick=True)])
        self.assertEqual((ST.pace(), ST.pace(True)), (0.5, 0.12))
        ST._write("verlauf.json", [entry(500)])
        self.assertIsNone(ST.pace(True))
        ziel = self.path("ziel")
        os.makedirs(ziel)
        for n in ("bild.mkv", "ton.avi", "ziel/da.mkv"):
            with open(self.path(n), "wb") as f:
                f.write(b"x" * 1000)
        info = lambda p, **k: dict(path=os.path.abspath(p), dir=self.dir, duration=100.0)
        q = dict(en_path=self.path("bild.mkv"), de_path=self.path("ton.avi"), out_dir=ziel, mux_mkv="true", container="mkv")
        with mock.patch.object(WA, "inspect", info), mock.patch.object(WA.ff, "probe", lambda p: dict(audio=[dict(bit_rate=80_000)])):
            look = lambda **k: WA._target(dict(q, **k))
            self.assertEqual([look(out_name=n)["there"] for n in ("neu", "da", "")], [None, "film", None])
            self.assertEqual((look(out_name="da", container="mp4")["there"], look(out_name="da", film_folder="true")["there"]), (None, None))
            self.assertEqual(look(out_name="bild", out_dir=self.dir)["there"], "source")
            self.assertEqual(look(out_name="neu", mux_mkv="false")["need"] + 1000, look(out_name="neu")["need"])
            self.assertGreater(look(out_name="neu", out_dir=self.path("gibt", "es", "nicht"))["free"], 0)

    def test_fertig_um(self):
        q = self.queue()
        with mock.patch.object(ST, "pace", lambda: 1.0):
            t = q._ends()
            self.assertEqual(len(t), 3)
            self.assertAlmostEqual(max(t.values()) - time.time(), 300, delta=65)
            q.pending = dict(id="x")
            self.assertEqual(q._ends(), {})                       # wartet auf den Benutzer: nichts zu versprechen
        q.pending = None
        with mock.patch.object(ST, "pace", lambda: None):
            self.assertEqual(q._ends(), {})

    def test_hoechstdauer(self):
        q, j, stop = self.queue(1), {}, threading.Event()
        q.limit = 0.1 / 3600
        q.pending = dict(id="x")                                    # Wartezeit zählt nicht
        t = threading.Thread(target=q._guard, args=(j, stop, 0.02), daemon=True)
        t.start()
        time.sleep(0.4)
        self.assertFalse(ff.CANCEL.is_set())
        q.pending = None
        t.join(5)
        self.assertTrue(ff.CANCEL.is_set() and j["_late"])


if __name__ == "__main__":
    main()
