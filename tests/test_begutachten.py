"""Begutachtung, Manifest, Spuren- und Untertitelprüfung, Nachrechnen, Paket zum Weitergeben, Kanäle und eigene Bereiche."""
import json
import os
import sys
import time
import zipfile
from unittest import main, mock

import numpy as np
from hilfe import SR, Fall, ffmpeg, film, job, movie, rich_file, run, write
from dubsplice import anchor as AN, archive as AR, control as CT, doctor as DO, ff, golden as GO, handoff as HO, issues as IS, jobs as JB, manifest as MF, proofset as PS, repair as RP, store as ST, subcheck as SK, trackrules as TRR, webapp as WA
from dubsplice.pipeline import run_job


def item(title, level=1, places=((10.0, 12.0),)):
    return dict(level=level, title=title, cause="Ursache", advice="Rat", places=[list(p) for p in places])


class Daten(Fall):
    def setUp(self):
        super().setUp()
        p = mock.patch.dict(os.environ, APPDATA=self.path("daten"))
        p.start()
        self.addCleanup(p.stop)


class Begutachtung(Daten):
    def test_stand_notiz_und_veraenderung(self):
        f = self.path("Film.mkv")
        with open(f, "wb") as g:
            g.write(b"x" * 50)
        a = [item("An 3 Stellen fehlen Stimmen"), item("Links und rechts sind vertauscht")]
        self.assertIsNone(IS.changes(f, a, 80))
        x = IS.annotate(f, a)
        self.assertEqual([i["state"] for i in x], ["open", "open"])
        self.assertEqual(IS.left(x), 2)
        IS.mark(f, x[0]["id"], "wrong", "  nur  Atmen ", "An 3 Stellen fehlen Stimmen")
        b = IS.annotate(f, [item("An einer Stelle fehlen Stimmen"), item("Neues")])          # andere Zahl, derselbe Befund
        self.assertEqual([(i["state"], i["note"]) for i in b], [("wrong", "nur Atmen"), ("open", "")])
        c = IS.changes(f, b, 90)
        self.assertEqual(c, dict(was=80, new=["Neues"], gone=["Links und rechts sind vertauscht"]))
        self.assertEqual(IS.mistaken(), [("An 3 Stellen fehlen Stimmen", "nur Atmen")])
        os.makedirs(self.path("woanders"))
        os.rename(f, self.path("woanders", "Film.mkv"))                             # verschoben: der Stand bleibt
        self.assertEqual(IS.annotate(self.path("woanders", "Film.mkv"), b)[0]["state"], "wrong")
        self.assertRaises(ValueError, IS.mark, f, x[0]["id"], "egal")
        self.assertRaises(ValueError, IS.mark, f, "../x", "done")

    def test_paket(self):
        en, de = film(5)
        a = movie(self.path("bild.mkv"), en, 4)
        f = self.path("Film.mkv")
        ffmpeg("-i", write(self.path("d.flac"), de), "-i", a, "-map", "1:v", "-map", "0:a", "-map", "1:a", "-c", "copy", "-metadata:s:a:0", "language=ger", "-metadata:s:a:1", "language=eng", f)
        with open(self.path("p.dubsplice.json"), "w", encoding="utf-8") as g:
            json.dump(dict(job=dict(en_path=a, en_track=0, de_path=self.path("d.flac"), de_track=0), ratio=[1, 1], segs=[dict(src="de", a=0.0, b=150.0, d=0.5)]), g)
        with open(self.path("b.html"), "w", encoding="utf-8") as g:
            g.write(os.path.expanduser("~/geheim/film.mkv"))
        out = HO.pack(f, [item("Klang springt", places=((40.0, 41.0),)), item("Nur ein Hinweis", 0)], self.path("b.html"), self.path("p.dubsplice.json"), sources=True)
        with zipfile.ZipFile(out) as z:
            names = z.namelist()
            self.assertNotIn(os.path.expanduser("~"), z.read("b.html").decode())
            self.assertIn("Klang springt", z.read("Befunde.txt").decode())
            self.assertEqual(z.read("Ausschnitte/01_0-00-40.mp4")[4:8], b"ftyp")
            case = json.loads(z.read("Quellen/Stellen.json"))[0]
            with open(self.path("q.flac"), "wb") as g:
                g.write(z.read("Quellen/01_anzupassen.flac"))
        self.assertEqual((case["reference_start"], case["adjusted_start"]), (30.0, 30.5))
        self.assertAlmostEqual(len(ff.read_all_mono(self.path("q.flac"), 0, 8000)) / 8000, 20.0, delta=0.1)
        self.assertIn("Quellen/01_referenz.flac", names)
        self.assertEqual([n for n in os.listdir(self.dir) if n.endswith(".neu")], [])


class Spuren(Fall):
    def info(self, **k):
        a = dict(rel=0, codec="ac3", lang="ger", title="Deutsch", default=True, flags=["default"], channels=2)
        b = dict(a, rel=1, lang="eng", title="Englisch", default=False, flags=[])
        return dict(dict(audio=[a, b], subs=[], video=[], format_name="matroska,webm"), **k)

    def test_regeln(self):
        self.assertEqual(TRR.check(self.info()), [])
        i = self.info()
        i["audio"][0].update(flags=["default", "comment"], codec="flac")
        i["audio"][1].update(lang="und", default=True)
        i["subs"] = [dict(rel=0, codec="subrip", lang="ger", title="Forced", default=False, forced=False, flags=[])]
        t = "\n".join(x["title"] for x in TRR.check(i))
        for w in ("Kommentar", "2 Tonspuren sind Standard", "1 Spur ohne Sprachangabe", "ohne Kennzeichen", "FLAC"):
            self.assertIn(w, t)
        i = self.info()
        i["audio"][1].update(lang="ger", title="Deutsch")
        self.assertIn("heißen gleich", TRR.check(i)[0]["title"])

    def test_vorher_nachher(self):
        a = rich_file(self.path("a.mkv"), self.dir)
        self.assertEqual(MF.diff(a, a), [])
        ffmpeg("-i", self.path("a.mkv"), "-map", "0:v", "-map", "0:a:1", "-map", "0:a:0", "-map", "0:s:0", "-c", "copy", "-map_chapters", "-1", "-metadata:s:a:1", "title=Neu", "-metadata", "title=Anders", self.path("b.mkv"))
        t = "\n".join(MF.diff(a, ff.probe(self.path("b.mkv"))))
        for w in ("Tonspur 1 war vorher Tonspur 2", "heißt jetzt „Neu“", "Untertitel 2 fehlt", "Kapitel: 0 statt 2", "„Anders“ statt „Mein Film“"):
            self.assertIn(w, t)


class Untertitel(Fall):
    cues = [(i * 4.0, i * 4.0 + 2, "Das ist nicht der Weg und ich weiß es auch nicht") for i in range(1, 60)]

    def test_guter_text(self):
        self.assertEqual(SK.check(self.cues, 300.0, None, "de"), [])

    def test_maengel(self):
        t = lambda *a, **k: "\n".join(x["title"] for x in SK.check(*a, **k))
        self.assertIn("ist Deutsch, angegeben ist Englisch", t(self.cues, 300.0, None, "en"))
        self.assertIn("Sonderzeichen", t([(1.0, 2.0, "Gr\u00c3\u00bc\u00c3\u009fe")]))
        self.assertIn("hinter dem Ende", t(self.cues, 200.0))
        self.assertIn("überlappen", t([(a, b + 3, x) for a, b, x in self.cues]))
        self.assertIn("sehr kurz", t([(a, a + 0.4, x) for a, b, x in self.cues]))
        v = np.tile(np.r_[np.ones(40), np.zeros(20)], int(600 * CT.HZ / 60))
        with mock.patch.object(SK.SS, "align", return_value=None):
            hole = [x for x in SK.check(self.cues, 600.0, v) if "fehlen Untertitel" in x["title"]]
        self.assertEqual(len(hole), 1)
        self.assertAlmostEqual(hole[0]["places"][0][0], 241, delta=3)

    def test_alle_auf_einmal_lesen(self):
        i = rich_file(self.path("a.mkv"), self.dir)
        self.assertEqual({k: len(v) for k, v in SK.extract(i["path"], SK.tracks(i), self.dir).items()}, {0: 1, 1: 1, 2: 1})


class Kanaele(Fall):
    def test_filter(self):
        a = dict(channels=2, layout="stereo")
        self.assertEqual(JB.channel_filter("1,0", a), ["pan=stereo|c0=c1|c1=c0"])
        self.assertEqual(JB.channel_filter("", a), [])
        self.assertEqual(JB.channel_filter("1,0", dict(channels=6, layout="5.1(side)")), ["pan=5.1(side)|c0=c1|c1=c0|c2=c2|c3=c3|c4=c4|c5=c5"])
        for bad in ("2,0", "a", "1,0,1", "-1,0"):
            self.assertRaises(ValueError, JB.channel_filter, bad, a)

    def test_im_auftrag_mit_manifest(self):
        en, de = film(3)
        en, de = en[:70 * SR], de[:70 * SR]
        left = np.stack([de, de * 0], 1)
        e = write(self.path("e.flac"), en)
        ffmpeg("-f", "lavfi", "-i", "testsrc=s=160x120:r=25:d=70", "-i", e, "-map", "0", "-map", "1", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "copy", self.path("e.mkv"))
        r, log = run(job(self.path("e.mkv"), write(self.path("d.flac"), left), self.path("out"), mux_mkv=True, channel_map="1,0", manifest=True, checksum=True, out_name="x"))
        p = ff.run([ff.FFMPEG, "-v", "error", "-y", "-i", r["output"], "-map", "0:a:0", "-ac", "2", self.path("t.wav")])
        self.assertEqual(p.returncode, 0)
        l, rr = (ff.read_all_mono(self.path("t.wav"), 0, 8000, [f"pan=mono|c0=c{c}"]) for c in (0, 1))
        self.assertLess(np.abs(l).max(), 0.01)
        self.assertGreater(np.abs(rr).max(), 0.05)
        with open(self.path("out", "DubSplice", "x.manifest.json"), encoding="utf-8") as f:
            text = f.read()
        m = json.loads(text)
        self.assertNotIn(self.dir, text)
        self.assertEqual((m["sources"]["reference"]["name"], m["settings"]["channel_map"], len(m["output"]["sha256"])), ("e.mkv", "1,0", 64))
        self.assertTrue(m["check"]["ok"])
        self.assertIn("wiedererkannt", m["pieces"][0]["why"])
        self.assertTrue(any("ist neu" in x for x in m["changes"]))


class Robust(Daten):
    def test_beschaedigte_dateien(self):
        """Abgeschnitten, durchlöchert, Unsinn: Es kommt eine verständliche Meldung, kein Absturz."""
        rng = np.random.default_rng(3)
        ffmpeg("-f", "lavfi", "-i", "testsrc=s=160x120:d=20:r=25", "-f", "lavfi", "-i", "sine=d=20", "-c:v", "libx264", "-c:a", "ac3", self.path("gut.mkv"))
        with open(self.path("gut.mkv"), "rb") as f:
            good = f.read()
        holes = bytearray(good)
        for i in rng.integers(1000, len(good), 200):
            holes[i] = rng.integers(256)
        for n, b in dict(leer=b"", unsinn=rng.bytes(20000), halb=good[:len(good) // 2], loecher=bytes(holes), kopf=good[:300]).items():
            for ext in (".mkv", ".avi"):
                p = self.path(n + ext)
                with open(p, "wb") as f:
                    f.write(b)
                with self.subTest(n + ext):
                    for what in (lambda: WA.inspect(p), lambda: ff.read_all_mono(p, 0, 8000), lambda: AR.readable(p)):
                        try:
                            what()
                        except (WA.Problem, RuntimeError) as e:
                            self.assertTrue(str(e))
        os.makedirs(self.path("o"))
        self.assertIsInstance(AR.inspect(self.dir), list)

    def test_zweimal_dasselbe(self):
        """Gleiche Quellen, gleiche Schnittliste, bis auf die letzte Stelle."""
        en, de = film(9)
        a, b = write(self.path("en.flac"), en[:100 * SR]), write(self.path("de.flac"), np.concatenate([de[:40 * SR], de[47 * SR:100 * SR]]))
        got = [[(s["src"], s["a"], s["b"], s.get("d"), s.get("gain")) for s in GO.analyse(job(a, b, self.path("o"), review=True))[0]] for _ in range(2)]
        self.assertEqual(*got)
        self.assertGreater(len(got[0]), 2)


class Nachrechnen(Daten):
    def test_gleich_und_anders(self):
        en, de = film(3)
        en, de = en[:100 * SR], de[:100 * SR]
        a, b = write(self.path("en.flac"), en), write(self.path("de.flac"), np.concatenate([de[:30 * SR], de[34 * SR:]]))
        os.makedirs(self.path("out"))
        run(job(a, b, self.path("out"), save_project=True, out_name="x"))
        t = "\n".join(GO.run(self.path("out")))
        self.assertIn("100.00 %  x", t)
        self.assertRegex(t, r": 100\.0 % von")
        self.assertEqual(sorted(n for n in os.listdir(self.path("out")) if "tmp" in n), [])
        p = self.path("out", "DubSplice", "x.dubsplice.json")
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
        d["segs"][0]["d"] = 0.3                       # so, als hätte eine frühere Fassung etwas anderes gefunden
        with open(p, "w", encoding="utf-8") as f:
            json.dump(d, f)
        t = "\n".join(GO.run(self.path("out")))
        self.assertIn("zuletzt 100.00 %", t)
        self.assertIn("Schlechter als beim letzten Mal", t)
        old = [dict(src="de", a=0.0, b=50.0, d=0.0), dict(src="de", a=50.0, b=100.0, d=-2.0)]           # damals zusammengeschoben gezählt
        new = [dict(src="de", a=0.0, b=100.0, d=0.0)]
        self.assertLess(GO.compare(old, new, 100.0)["share"], 0.6)
        self.assertGreater(GO.compare(old, new, 100.0, [(48.0, 50.0)])["share"], 0.97)
        os.remove(b)
        self.assertIn("liegt nicht mehr dort", "\n".join(GO.run(self.path("out"))))


class Pruefsatz(Daten):
    def test_verschlechterung_wird_gemeldet(self):
        """Aufnehmen, nachts nachrechnen, danach Ruhe bis zur nächsten Änderung. Ein Rückschritt wird genannt."""
        en, de = film(3)
        a, b = write(self.path("en.flac"), en[:100 * SR]), write(self.path("de.flac"), np.concatenate([de[:30 * SR], de[34 * SR:100 * SR]]))
        os.makedirs(self.path("out"))
        j = job(a, b, self.path("out"), save_project=True, out_name="x")
        ST.add_history(j, run_job(j, lambda m: None, lambda d: None), 5)
        hid = ST.history()[0]["id"]
        self.assertRaisesRegex(ValueError, "Verlauf nicht", PS.add, "fehlt")
        PS.add(hid)
        PS.add(hid)
        self.assertEqual(len(PS.members()), 1)
        q = WA.Queue()
        self.addCleanup(setattr, q, "closing", True)
        q.hours = None
        day = lambda h: time.mktime((2026, 12, 26, h, 30, 0, 0, 0, -1))
        self.assertFalse(q.proof_due(day(14)))                           # tagsüber nicht
        WA._change(proof_auto=False)
        self.assertFalse(q.proof_due(day(3)))                            # ausgeschaltet
        WA._change(proof_auto=True)
        self.assertTrue(q.proof_due(day(3)))
        q.side_worker.join(120)
        self.assertIsNone(q.side["error"])
        self.assertIn("in Ordnung, 100,0 % gleich", q.side["result"]["lines"][0]["text"])
        self.assertFalse(q.proof_due(day(3)))                            # nichts geändert, nichts zu tun
        with open(PS.members()[0]["project"], encoding="utf-8") as f:
            d = json.load(f)
        for s in d["segs"]:
            s["d"] = (s.get("d") or 0) + 0.3
        with open(PS.members()[0]["project"], "w", encoding="utf-8") as f:
            json.dump(d, f)
        with mock.patch.object(PS, "stamp", return_value="neu"):
            x = PS.check(PS.due())                                       # anders, aber die gespeicherte Liste liegt daneben und die neue richtig
            self.assertIsNone(PS.due())
        self.assertFalse(PS.bad(x))
        self.assertIn("aber besser", PS.tell(x))
        with mock.patch.object(PS, "stamp", return_value="neuer"), mock.patch.object(PS.GO, "_fits", return_value=(0.5, 0.4)):
            x = PS.check(PS.due())
        self.assertTrue(PS.bad(x))
        self.assertIn("schlechter als am Anfang", PS.tell(x))
        self.assertTrue(WA._proof()["items"][0]["bad"])
        os.remove(b)
        x = PS.check(x)
        self.assertIn("liegt nicht mehr dort", PS.tell(x))
        self.assertIsNone(PS.due())                                      # fehlende Quelle: nicht jede Nacht wieder
        self.assertIsNotNone(PS.due(time.time() + 8 * 86400))
        PS.drop(hid)
        self.assertEqual(PS.members(), [])


class Bereiche(Fall):
    def test_immer_referenz(self):
        r = AN.apply([dict(src="de", a=0.0, b=100.0, d=1.0)], 20.0, 30.0, None)
        self.assertEqual([(s["src"], s["a"], s["b"]) for s in r], [("de", 0.0, 20.0), ("en", 20.0, 30.0), ("de", 30.0, 100.0)])
        self.assertTrue(r[1]["edited_src"])                                  # sonst würde eine zweite Fassung die Stelle wieder füllen
        self.assertNotIn("d", r[1])

    def test_im_browser(self):
        q = WA.Queue.__new__(WA.Queue)
        import threading
        q.review_lock, q.lock, q.pending = threading.RLock(), threading.RLock(), None
        SR8 = AN.TK.SR
        x = (np.sin(np.arange(100 * SR8) / 3) * 0.3).astype(np.float32)
        x[50 * SR8:] = 0

        class Hold:
            sound, voices = (x, x), None

            def __call__(self, segs):
                pass
        q.review = dict(segs=[dict(src="de", a=0.0, b=100.0, d=0.0)], res=dict(E_dur=100.0, G_dur=100.0, plan=[], picture=[item("Standbild")]), control=Hold(), frames={}, checks=[], rn="Englisch", an="Deutsch",
                        _dir=self.dir, job=job("a", "b", self.dir, loudness=False))
        v = q.edit(dict(what="src", src="en", a=20, b=30))
        self.assertEqual([s["src"] for s in v["segs"]], ["de", "en", "de"])
        self.assertEqual((v["undo"], v["small"]), (1, [10.0]))
        self.assertIn("Standbild", v["picture"][0])
        for bad in (dict(what="src", src="en", a=20, b=20.01), dict(what="gone", a=20, b=20.1), dict(what="gain", a=1, b=9, db=99), dict(what="src", src="x", a=1, b=9), dict(what="weg")):
            self.assertRaises(WA.Problem, q.edit, bad)
        r = q.lane(dict(a=0, b=100))
        self.assertEqual((len(r["ref"]), len(r["adj"])), (500, 500))
        self.assertGreater(min(r["ref"][:240]), 0.8)
        self.assertEqual(max(r["ref"][260:]), 0.0)
        # Die Quellspuren stehen still: Was anderswo geändert wird, bewegt sie nicht, und die Höhe hängt nicht am Ausschnitt
        q.edit(dict(what="slip", a=30, b=60, by=3.0))
        self.assertEqual(q.lane(dict(a=0, b=30)), dict(a=0, b=30, ref=q.lane(dict(a=0, b=30))["ref"], adj=q.lane(dict(a=0, b=30, d=0.0))["adj"]))
        q.undo()
        self.assertEqual(q.sound(10.0)[:4], b"RIFF")                       # auch weit weg von jedem Schnitt
        w = np.frombuffer(q.sound(10.0)[44:], "<i2")
        self.assertGreater(np.abs(w).max(), 5000)
        look = lambda v: [(p["src"], p["a"], p["b"], p["gain"]) for p in v["pieces"]]
        self.assertEqual(look(q.edit(dict(what="gain", a=0, b=20, db=3))), [("de", 0.0, 20.0, 3.0), ("en", 20.0, 30.0, 0.0), ("de", 30.0, 100.0, 0.0)])
        self.assertEqual(look(q.edit(dict(what="small", limit=5))), look(q.undo()))                     # zehn Sekunden sind nicht unter fünf
        self.assertEqual(look(q.edit(dict(what="small", limit=12))), [("de", 0.0, 20.0, 3.0), ("de", 20.0, 100.0, 0.0)])
        self.assertEqual(look(q.edit(dict(what="src", src="sil", a=50, b=60)))[2], ("sil", 50.0, 60.0, 0.0))
        self.assertEqual(look(q.edit(dict(what="straight"))), [("de", 0.0, 20.0, 3.0), ("de", 20.0, 100.0, 0.0)])
        for _ in range(5):
            v = q.undo()
        self.assertEqual((look(v), v["undo"]), ([("de", 0.0, 100.0, 0.0)], 0))
        self.assertRaises(WA.Problem, q.undo)

    def desk(self, **more):
        import threading
        q = WA.Queue.__new__(WA.Queue)
        q.review_lock, q.lock, q.pending, checked = threading.RLock(), threading.RLock(), None, []
        x = (np.sin(np.arange(100 * AN.TK.SR) / 3) * 0.3).astype(np.float32)

        class Hold:
            sound, voices = (x, x), None

            def __call__(self, segs, res=None):
                checked.append(len(segs))
                if res is not None:
                    res["silent"] = [(1.0, 2.0)]
        q.review = dict(dict(segs=[dict(src="de", a=0.0, b=40.0, d=0.0), dict(src="en", a=40.0, b=42.0), dict(src="de", a=42.0, b=90.0, d=1.0)], res=dict(E_dur=90.0, G_dur=100.0, plan=[]), control=Hold(), frames={}, checks=[],
                             rn="Englisch", an="Deutsch", _dir=self.dir, job=job("a", "b", self.dir, loudness=False)), **more)
        return q, checked
    look = staticmethod(lambda v: [(p["src"], p["a"], p["b"], p["d"], p["gain"]) for p in v["pieces"]])

    def test_editor_ziehen(self):
        """Kanten bleiben nach jeder Änderung beweglich, und keine Änderung verdrängt eine frühere. Vorher ging eine verschobene Kante bei der nächsten Änderung verloren"""
        q, checked = self.desk()
        v = q.edit(dict(what="slip", a=0, b=40, by=0.5, fast=1))
        self.assertEqual(self.look(v)[:2], [("en", 0.0, 0.5, None, 0.0), ("de", 0.5, 40.0, -0.5, 0.0)])         # vor dem Anfang der Fassung läuft die Referenz
        self.assertEqual((v["due"], checked), (True, []))                                        # sofort da, geprüft wird nachher
        q.undo()
        checked.clear()
        v = q.edit(dict(what="slip", a=0, b=40, by=-0.5, fast=1))
        self.assertEqual((self.look(v)[0], v["due"], checked), (("de", 0.0, 40.0, 0.5, 0.0), True, []))
        v = q.edit(dict(what="gain", a=0, b=40, db=3, fast=1))
        v = q.move(1, 30.0, True, 40.0)
        self.assertEqual(self.look(v), [("de", 0.0, 30.0, 0.5, 3.0), ("en", 30.0, 42.0, None, 0.0), ("de", 42.0, 90.0, 1.0, 0.0)])      # die Lautstärke geht mit
        v = q.edit(dict(what="src", a=60, b=70, src="sil", fast=1))
        self.assertEqual([p["a"] for p in v["pieces"]], [0.0, 30.0, 42.0, 60.0, 70.0])
        v = q.move(3, 55.0, True, 60.0)                                                          # Kante eines selbst geänderten Stücks
        self.assertEqual((v["pieces"][3]["a"], v["cuts"][2]["org"], v["cuts"][2]["moved"]), (55.0, 60.0, True))
        v = q.move(3, 50.0, True, 55.0)
        self.assertEqual(len(v["mine"]), 5)                                                      # zweimal am selben Schnitt ist eine Änderung
        self.assertIn("um 10,00 s früher", v["mine"][-1]["text"])
        v = q.move(1, 41.99, True, 30.0)
        v = q.drop_edit("e2")
        self.assertEqual(v["pieces"][0]["b"], 41.99)      # die spätere Verschiebung bleibt
        q, _ = self.desk()
        v = q.move(1, 60.0, True)                                                                # über das kurze Stück hinweg: Es verschwindet
        self.assertEqual(self.look(v), [("de", 0.0, 60.0, 0.0, 0.0), ("de", 60.0, 90.0, 1.0, 0.0)])
        self.assertEqual(self.look(q.undo(fast=True)), [("de", 0.0, 40.0, 0.0, 0.0), ("en", 40.0, 42.0, None, 0.0), ("de", 42.0, 90.0, 1.0, 0.0)])
        self.assertRaisesRegex(WA.Problem, "nichts zu verschieben", q.edit, dict(what="slip", a=40, b=42, by=1))
        self.assertRaisesRegex(WA.Problem, "keinen Ton mehr", q.edit, dict(what="slip", a=0, b=40, by=50))
        self.assertRaisesRegex(WA.Problem, "nicht mehr", q.move, 1, 30.0, True, 77.0)
        self.assertEqual(len(q.review.get("_edits") or []), 0)

    def test_editor_prueft_nachher(self):
        q, checked = self.desk()
        q.edit(dict(what="gain", a=0, b=9, db=1, fast=1))
        self.assertEqual(checked, [])
        v = q.recheck()["view"]
        self.assertEqual((checked, v["due"]), ([4], False))
        self.assertIn("Im Original wird hier gesprochen", str(v["spots"]))
        self.assertIsNone(q.recheck()["view"])
        self.assertFalse(q.edit(dict(what="gain", a=0, b=9, db=1))["due"])                       # ohne fast wie bisher alles auf einmal
        self.assertEqual(len(checked), 2)

    def test_editor_uebersteht_absturz(self):
        """Die Handarbeit liegt nach jeder Änderung auf der Platte. Beim nächsten Mal ist sie wieder da, aber nur für denselben Vorschlag"""
        with mock.patch.dict(os.environ, {"APPDATA": self.path("app")}):
            q, _ = self.desk()
            q._resume(q.review)
            q.edit(dict(what="slip", a=0, b=40, by=-0.5, fast=1))
            old = self.look(q.move(1, 30.0, True))
            self.assertNotIn(self.dir, open([os.path.join(r, f) for r, _, fs in os.walk(self.path("app")) for f in fs if f == "kontrollen.json"][0], encoding="utf-8").read())
            q, _ = self.desk()
            q._resume(q.review)
            v = q._review_view(q.review)
            self.assertEqual((self.look(v), v["resumed"], v["undo"]), (old, 2, 1))
            self.assertEqual(self.look(q.undo())[0], ("de", 0.0, 40.0, 0.0, 0.0))
            q.edit(dict(what="gain", a=0, b=9, db=1, fast=1))
            q, _ = self.desk(segs=[dict(src="de", a=0.0, b=90.0, d=0.0)])
            q._resume(q.review)
            self.assertEqual(q._review_view(q.review)["resumed"], 0)
            ST.drop_work(q.review["_key"])

    def test_pegel_angleichen(self):
        """Ein zu lautes eingesetztes Stück wird leiser, und das bleibt beim Schreiben so."""
        from unittest import mock
        from dubsplice import checks as CK
        segs = [dict(src="de", a=0.0, b=10.0, d=0.0), dict(src="en", a=10.0, b=20.0, gain=6.0), dict(src="de", a=20.0, b=30.0, d=0.0)]

        def fix(res, s, log=None):
            s[1]["gain"] -= 6.0
            return 1
        with mock.patch.object(CK, "level_fix", fix):
            self.assertEqual(WA.Queue._even({}, segs), 1)
        self.assertEqual((segs[1]["gain"], segs[1]["gain_manual"]), (0.0, True))
        self.assertNotIn("gain_manual", segs[0])

    def test_originalstelle_nicht_viel_lauter(self):
        """Zu weit angehobene Originalstellen werden leiser. Passende bleiben, auch laute Szenen, und lauter wird dabei nichts"""
        from dubsplice import checks as CK
        hz = CK.ENV_HZ
        eE = np.full(300 * hz, -35.0)
        eE[200 * hz:220 * hz] = -20.0                                        # im Original wirklich eine laute Szene
        eG = np.full(300 * hz, -20.0)                                         # die Synchronfassung ist überall 15 dB lauter
        make = lambda *g: [dict(src="de", a=0.0, b=100.0, d=0.0), dict(src="en", a=100.0, b=120.0, gain=g[0]), dict(src="de", a=120.0, b=200.0, d=0.0), dict(src="en", a=200.0, b=220.0, gain=g[1]), dict(src="de", a=220.0, b=300.0, d=0.0)]
        res = dict(envE=eE, envG=eG)
        segs = make(33.7, 15.0)
        self.assertEqual(CK.loud_guard(res, segs), 1)
        self.assertAlmostEqual(segs[1]["gain"], 15.0, delta=0.1)
        self.assertEqual(segs[3]["gain"], 15.0)
        for g in ((15.0, 15.0), (5.0, 2.0), (17.5, 17.5)):
            segs = make(*g)
            self.assertEqual(CK.loud_guard(res, segs), 0, g)
        segs = make(33.7, 15.0)
        segs[1]["gain_manual"] = True                                        # selbst eingestellt gilt
        self.assertEqual(CK.loud_guard(res, segs), 0)

    def test_geebneter_fernsehton(self):
        """Hebt die Fassung nur leise Szenen an, gilt das für eine laute Originalstelle nicht. Eine leise wird dort so angehoben wie die anderen leisen"""
        from dubsplice import checks as CK
        hz = CK.ENV_HZ
        eE = np.full(600 * hz, -45.0)
        eE[:100 * hz] = eE[300 * hz:320 * hz] = -25.0
        eG = np.full(600 * hz, -23.0)                                         # leise Szenen +22 dB, laute nur +2
        segs = [dict(src="de", a=0.0, b=300.0, d=0.0), dict(src="en", a=300.0, b=320.0, gain=20.0), dict(src="de", a=320.0, b=450.0, d=0.0), dict(src="en", a=450.0, b=470.0, gain=22.0), dict(src="de", a=470.0, b=600.0, d=0.0)]
        self.assertEqual(CK.loud_guard(dict(envE=eE, envG=eG), segs), 1)
        self.assertAlmostEqual(segs[1]["gain"], 2.0, delta=0.2)
        self.assertEqual(segs[3]["gain"], 22.0)

    def test_schnittliste(self):
        from dubsplice import edits as ED
        segs = [dict(src="de", a=0.0, b=40.0, d=1.0), dict(src="en", a=40.0, b=42.0), dict(src="de", a=42.0, b=90.0, d=3.0), dict(src="en", a=90.0, b=91.0, glitch=True), dict(src="de", a=91.0, b=99.0, d=3.0),
                dict(src="en", a=99.0, b=100.0)]
        out, n = ED.small_refs_to_de(segs, 3.0, 102.0)
        self.assertEqual((n, [s["src"] for s in out]), (1, ["de", "de", "en", "de", "en"]))                  # der Aussetzer bleibt gefüllt, am Ende fehlt der Ton
        self.assertEqual(out[0]["b"], 42.0)
        with self.assertRaises(ValueError):
            ED.set_range(segs, 99.0, 100.0, "de", 102.0)
        two = ED._cut_at(segs, 20.0)
        self.assertEqual((len(two), len(ED.tidy(two))), (7, 6))                                              # beim Schreiben ohne hörbare Naht

    def test_gerade(self):
        from dubsplice import edits as ED
        t = np.arange(0, 6000, 30.0)
        s, d0, off = ED.line([(x, 4.0 + 50e-6 * x + (9 if i % 7 == 0 else 0)) for i, x in enumerate(t)])
        self.assertAlmostEqual(s, 50e-6, delta=2e-6)
        self.assertAlmostEqual(d0, 4.0, delta=0.02)
        self.assertAlmostEqual(np.mean(np.abs(off) < 0.1), 6 / 7, delta=0.02)


class Archiv(Daten):
    def test_ordner_im_blick(self):
        d = self.path("a")
        os.makedirs(d)
        f = os.path.join(d, "Film.1080p.x265.DL.mkv")
        ffmpeg("-f", "lavfi", "-i", "testsrc=s=160x120:d=4:r=25", "-f", "lavfi", "-i", "sine=d=4", "-c:v", "libx264", "-c:a", "ac3", f)
        t = "\n".join(AR.inspect(d))
        for w in ("sagt 1080p", "sagt HEVC", "nur eine Tonspur"):
            self.assertIn(w, t)
        st = os.stat(f)
        with open(f, "r+b") as g:                       # ein gekipptes Byte, Größe und Datum bleiben
            g.seek(st.st_size // 2)
            b = g.read(1)
            g.seek(st.st_size // 2)
            g.write(bytes([b[0] ^ 255]))
        os.utime(f, (st.st_atime, st.st_mtime))
        with open(f + ".sha256", "w", encoding="utf-8") as g:
            g.write("0" * 64 + "  x\n")
        t = "\n".join(AR.inspect(d))
        self.assertIn("möglicher Schaden", t)
        self.assertIn("Prüfsumme daneben stimmt nicht", t)
        os.rename(f, os.path.join(d, "Film.mkv"))
        self.assertIn("umbenannt in Film.mkv", "\n".join(AR.inspect(d)))
        os.remove(os.path.join(d, "Film.mkv"))
        self.assertIn("nicht mehr da", "\n".join(AR.inspect(d)))

    def test_fehlende_sprache_und_bestand(self):
        d = self.path("a")
        os.makedirs(d)
        ffmpeg("-f", "lavfi", "-i", "testsrc=s=160x120:d=4:r=25", "-f", "lavfi", "-i", "sine=d=4", "-c:v", "libx264", "-metadata:s:a:0", "language=eng", os.path.join(d, "Mein Film.mkv"))
        self.assertRaises(ValueError, AR.catalog, d)
        self.assertIn("Deutsch fehlt", "\n".join(AR.inspect(d, expect=("de", "en"))))
        os.remove(os.path.join(d, "Mein Film.mkv"))                          # der Bestand lässt sich trotzdem durchsuchen
        self.assertIn("160 × 120 h264, Ton: Englisch", AR.catalog(d, "film engl")[0])
        self.assertEqual(AR.catalog(d, "deutsch"), ["Nichts gefunden."])

    def test_doppelte_filme(self):
        for n in ("A (1990).mkv", "B.1990.mkv", "C.1950.mkv"):
            with open(self.path(n), "w", encoding="utf-8"):
                pass
        seen = []
        with mock.patch.object(ff, "probe", return_value=dict(duration=6000.0)):
            r = AR.duplicates(self.dir, lambda a, b: seen.append(b) or dict(verdict="same"))
        self.assertEqual(r, ["Derselbe Film: A (1990).mkv und B.1990.mkv"])
        self.assertEqual(len(seen), 1)                                      # der dritte ist 40 Jahre älter und wird gar nicht gehört

    def test_werkzeuge(self):
        lines, good = AR.tools()
        self.assertTrue(good, "\n".join(lines))

    def test_was_passt_zusammen(self):
        r = AR.matrix(["r1.mkv", "r2.mkv"], ["t.avi"], lambda a, b: dict(verdict="same" if a == "r1.mkv" else "different", tempo=1.0, fit=dict(gesamt=90 if a == "r1.mkv" else 4)))
        self.assertEqual(r, ["t.avi", "   90 %  r1.mkv: derselbe Film", "    4 %  r2.mkv: ein anderer Film"])
        self.assertRaises(ValueError, AR.matrix, ["r"] * 30, ["a", "b"], None)

    def test_einstellungen_sichern(self):
        z = self.path("s.zip")
        self.assertRaises(ValueError, AR.backup, z)
        ST.save_profile("Mein", {})
        ST._write("medienserver.json", [dict(kind="plex", url="http://x", token="geheim")])
        self.assertEqual(AR.backup(z), ["profile.json"])                    # Schlüssel bleiben draußen
        ST.drop_profile("Mein")
        self.assertEqual(AR.restore(z), ["profile.json"])
        self.assertIn("Mein", ST.profiles())


class Reparieren(Daten):
    def test_versatz_und_aussetzer(self):
        en, de = film(5)
        late = np.concatenate([de[:60 * SR], np.zeros(int(0.35 * SR), np.float32), de[60 * SR:]])[:len(de)]           # ab einer Minute 350 ms zu spät
        late[100 * SR:103 * SR] = 0
        a = movie(self.path("bild.mkv"), en, 4)
        f = self.path("Film (1990).mkv")
        ffmpeg("-i", write(self.path("d.flac"), late), "-i", a, "-map", "1:v", "-map", "1:a", "-map", "0:a", "-c", "copy", "-metadata:s:a:0", "language=eng", "-metadata:s:a:0", "title=Original",
               "-metadata:s:a:1", "language=ger", "-metadata:s:a:1", "title=Synchron", "-disposition:a:0", "0", "-disposition:a:1", "default", f)
        with open(f, "rb") as g:
            before = g.read()
        items = [dict(item("An einer Stelle liegt der Ton daneben, bis zu 350 ms"), level=2)]
        self.assertEqual(len(RP.fixable(items)), 1)
        j = RP.job(f, items)
        self.assertEqual((j.en_track, j.de_track, j.video_match, j.out_name), (0, 1, False, "Film (1990) (repariert)"))
        j.review = j.dialog_check = j.speech_cuts = j.previews = False
        r, _ = run(j)
        i = ff.probe(r["output"])
        self.assertEqual([(x["title"], x["lang"], x["default"]) for x in i["audio"]], [("Original", "eng", False), ("Synchron", "ger", True)])
        D, O = (ff.read_all_mono(r["output"], k, 8000) for k in (1, 0))
        good = DO._agree(DO._offsets(D, O, 150.0, lambda f: None))
        self.assertTrue(good)
        self.assertLess(max(abs(o) for _, _, o, _ in good), 0.045)
        self.assertGreater(np.abs(D[int(100.5 * 8000):int(102.5 * 8000)]).max(), 0.01)                  # der Aussetzer ist gefüllt
        with open(f, "rb") as g:
            self.assertEqual(g.read(), before)
        ffmpeg("-i", f, "-map", "0:v", "-map", "0:a:1", "-c", "copy", self.path("eine.mkv"))
        self.assertRaises(RuntimeError, RP.job, self.path("eine.mkv"))


class Staffel(Daten):
    def test_tempo_der_uebrigen_folgen(self):
        en, de = film(6)
        en, de = en[:100 * SR], de[:100 * SR]
        for d in ("ref", "adj", "out"):
            os.makedirs(self.path(d))
        jobs = []
        for n in (1, 2, 3):
            write(self.path("ref", f"Serie S01E0{n}.flac"), en)
            ffmpeg("-f", "f32le", "-ar", str(SR), "-ac", "1", "-i", "pipe:0", "-af", f"asetrate={SR * (25 / (24000 / 1001) if n < 3 else 1)},aresample={SR}", self.path("adj", f"Serie S01E0{n}.flac"), data=np.asarray(de, np.float32).tobytes())
            jobs.append(job(self.path("ref", f"Serie S01E0{n}.flac"), self.path("adj", f"Serie S01E0{n}.flac"), self.path("out"), out_name=f"S01E0{n}", save_project=True))
        self.assertIsNone(ST.season_ratio(jobs[0]))
        r, _ = run(jobs[0])
        ST.add_history(jobs[0], r, 10)
        self.assertAlmostEqual(eval(ST.season_ratio(jobs[1])), 25 / (24000 / 1001), delta=2e-4)
        for k, words in ((1, "am Ton bestätigt"), (2, "läuft anders als die übrigen")):              # die dritte Folge läuft in normalem Tempo
            jobs[k]._season = ST.season_ratio(jobs[k])
            r, log = run(jobs[k])
            self.assertIn(words, "\n".join(log))
            self.assertAlmostEqual(float(r["res"]["ratio"]), 25 / (24000 / 1001) if k == 1 else 1.0, delta=2e-4)


class Sammlung(Daten):
    def test_werkzeuge_im_browser(self):
        q = WA.Queue()
        self.addCleanup(lambda: q.side_worker.join(30))
        d = self.path("filme")
        os.makedirs(d)
        ffmpeg("-f", "lavfi", "-i", "testsrc=s=160x120:d=4:r=25", "-f", "lavfi", "-i", "sine=d=4", "-c:v", "libx264", "-metadata:s:a:0", "language=eng", os.path.join(d, "Film.mkv"))
        for bad in (dict(what="archive"), dict(what="catalog", folder=d), dict(what="matrix", folder=d), dict(what="find", folder=d, text="x"), dict(what="archive", folder=d, text="xx"), dict(what="egal", folder=d)):
            self.assertRaises(WA.Problem, q.collection_start, bad)
        q.collection_start(dict(what="archive", folder=d, text="de"))
        q.side_worker.join(30)
        self.assertIn("Deutsch fehlt", "\n".join(q.side_state()["result"]["lines"]))
        self.assertIn("Film.mkv", q.collection_start(dict(what="catalog", folder=d))["lines"][0])


class Beenden(Fall):
    def test_datei_ersetzen_waehrend_jemand_liest(self):
        """Windows ersetzt eine offene Datei nicht. Dann wird gewartet, bis sie frei ist, statt aufzugeben."""
        import threading
        import time
        p = self.path("merk.json")
        for q, t in ((p, "alt"), (p + ".neu", "neu")):
            with open(q, "w", encoding="utf-8") as f:
                f.write(t)
        f = open(p, encoding="utf-8")
        threading.Thread(target=lambda: (time.sleep(0.3), f.close()), daemon=True).start()
        ff.swap_in(p + ".neu", p)
        with open(p, encoding="utf-8") as g:
            self.assertEqual(g.read(), "neu")

    def test_echtes_programm_statt_zwischenprogramm(self):
        """Chocolatey und Scoop: gleich das echte ffmpeg nehmen. Ist es nicht eindeutig zu finden, bleibt der gefundene Weg."""
        def file(*p, text=""):
            os.makedirs(os.path.dirname(self.path(*p)), exist_ok=True)
            with open(self.path(*p), "w", encoding="utf-8") as f:
                f.write(text)
            return self.path(*p)
        shim = file("Chocolatey", "bin", "ffmpeg.exe")
        self.assertEqual(ff.behind(shim), shim)
        real = file("Chocolatey", "lib", "ffmpeg-full", "tools", "ffmpeg", "bin", "ffmpeg.exe")
        self.assertEqual(ff.behind(shim), real)
        file("Chocolatey", "lib", "ffmpeg", "tools", "ffmpeg.exe")
        self.assertEqual(ff.behind(shim), shim)                 # zwei Pakete: welches gilt, ist unklar
        scoop, there = file("scoop", "shims", "ffmpeg.exe"), file("scoop", "apps", "ffmpeg", "bin", "ffmpeg.exe")
        file("scoop", "shims", "ffmpeg.shim", text=f'path = "{there}"\n')
        self.assertEqual(ff.behind(scoop), there)
        plain = file("ffmpeg", "bin", "ffmpeg.exe")
        self.assertEqual(ff.behind(plain), plain)

    def test_mit_allem_was_daraus_entstanden_ist(self):
        """Wie das Zwischenprogramm von Chocolatey: Python startet Python, das eine Datei offen hält."""
        import subprocess
        p = self.path("offen", "x.bin")
        os.makedirs(self.path("offen"))
        inner = f"import time; f=open({p!r},'wb'); f.write(b'1'); f.flush(); print('da', flush=True); time.sleep(60)"
        cmd = [sys.executable, "-c", f"import subprocess,sys; subprocess.run([sys.executable,'-c',{inner!r}])"] if os.name == "nt" else [sys.executable, "-c", inner]
        q = subprocess.Popen(cmd, stdout=subprocess.PIPE)
        self.assertEqual(q.stdout.readline().strip(), b"da")
        ff.kill(q)
        q.wait()
        q.stdout.close()
        ff.remove_tree(self.path("offen"))
        self.assertFalse(os.path.exists(self.path("offen")))


if __name__ == "__main__":
    main()
