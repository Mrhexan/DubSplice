"""Warteschlange, Verlauf und Projekte: Was bleibt über das Programmende hinaus erhalten?"""
import json
import os
import time
from unittest import main, mock

import numpy as np
from hilfe import FLAC, SR, Fall, ff, film, job, write
from dubsplice import cli, store as ST, webapp as WA


class Merken(Fall):
    def setUp(self):
        super().setUp()
        env = mock.patch.dict(os.environ, APPDATA=self.path("app"))
        env.start()
        self.addCleanup(env.stop)

    def test_tasten_und_ansicht(self):
        """Gelten in jedem Browser, lassen andere Einstellungen in Ruhe und nehmen nichts Fremdes an"""
        WA._change(limit=3.0)
        self.assertEqual(WA._look(), dict(look={}))
        WA._look(dict(keys='{"play":"q"}', lanes="1.5"))
        self.assertEqual(WA._look(dict(lanes=None, nobar="1")), dict(look=dict(keys='{"play":"q"}', lanes=None, nobar="1")))
        self.assertIn("lanes", WA._look()["look"])                            # Gelöschtes bleibt gemerkt
        self.assertEqual((WA._look()["look"]["nobar"], WA._read_json(WA._data_file("browser_einstellungen.json"))["limit"]), ("1", 3.0))
        for bad in (dict(key="geheim"), dict(keys=5), dict(theme="x" * 20001)):
            self.assertRaises(WA.Problem, WA._look, bad)
        WA._change(look="kaputt")
        self.assertEqual(WA._look(), dict(look={}))

    def films(self):
        en, de = film(3)
        en, de = en[:70 * SR], de[:70 * SR]
        return write(self.path("en.flac"), en), write(self.path("de.flac"), np.concatenate([de[:30 * SR], de[34 * SR:]]))

    def wait(self, q, *states, secs=60):
        end = time.time() + secs
        while time.time() < end:
            if q.jobs and q.jobs[0]["status"] in states:
                return q.jobs[0]
            time.sleep(0.05)
        self.fail(f"{q.jobs and q.jobs[0]['status']} statt {states}")

    def data(self, en, de, **k):
        return dict(dict(en_path=en, de_path=de, out_dir=self.dir, out_name="x", fmt=FLAC, speech_cuts=False, review=False, dialog_check=False,
                         tv_recording=False), **k)

    def test_fruehere_schnittplaene(self):
        """Neu angepasst: Der alte Schnittplan bleibt, mit Note und Unterschieden, und lässt sich zurückholen."""
        from dubsplice import plans as PN
        pj, film_ = self.path("Film.dubsplice.json"), self.path("Film.mkv")
        en, de = self.films()
        de_ = lambda a, b, d: dict(src="de", a=a, b=b, d=d, gain=0.0)
        first = [de_(0.0, 30.0, 0.0), dict(src="en", a=30.0, b=34.0, d=0.0, gain=0.0), de_(34.0, 70.0, -4.0)]

        def save(segs, when):
            with open(pj, "w", encoding="utf-8") as g:
                json.dump(dict(created=when, job=dict(en_path=en, de_path=de, en_track=0, de_track=0, out_dir=self.dir), segs=segs, E_dur=70.0), g)
        PN.keep(pj)                                                         # noch nichts da: kein Fehler
        save(first, "2026-01-01 10:00:00")
        PN.graded(pj, dict(total=58, full=dict(parts=[dict(name="Klang", points=90)])))
        PN.keep(pj)
        PN.keep(pj)                                                         # derselbe Stand zählt nur einmal
        save([de_(0.0, 30.0, 0.0), dict(src="en", a=30.0, b=40.0, d=0.0, gain=0.0), de_(40.0, 70.0, -4.01)], "2026-01-02 10:00:00")
        now, old = PN.listing(pj)
        self.assertEqual((now["now"], now["grade"], old["grade"], old["parts"]), (True, None, 58, dict(Klang=90)))
        self.assertEqual((old["places"], old["secs"]), ([(34.0, 40.0)], 6.0))       # 10 ms anderer Versatz zählt nicht
        self.assertEqual((old["orig"], now["orig"]), (4.0, 10.0))
        self.assertIn("Note 58", PN.words(old))
        write(film_ + ".flac", np.zeros(SR, np.float32))
        j = PN.job(film_, pj, old["id"])
        self.assertEqual((j.out_name, j.review), ("Film (früherer Schnitt)", False))
        with open(j.project_file, encoding="utf-8") as g:
            self.assertEqual(json.load(g)["segs"], first)
        for bad in ("", "../../etc/passwd", "1-abc"):
            with self.assertRaises(PN.PlanError):
                PN.fetch(pj, bad)
        for k in range(PN.MOST + 3):
            save(first, f"Lauf {k}")
            PN.keep(pj)
        self.assertEqual(len(PN.listing(pj)), PN.MOST + 1)

    def test_neu_anpassen_behaelt_den_alten_plan(self):
        from dubsplice import plans as PN
        from dubsplice.pipeline import run_job
        en, de = self.films()
        d = dict(speech_cuts=False, save_project=True, out_name="Film")
        for _ in range(2):
            run_job(job(en, de, self.dir, **d), lambda m: None, lambda d: None, ask=lambda q: True)
        got = PN.listing(self.path("DubSplice", "Film.dubsplice.json"))
        self.assertEqual(([x["now"] for x in got], got[1]["places"]), ([True, False], []))

    def test_pruefsatz_auch_ohne_verlauf(self):
        from dubsplice import proofset as PS
        p = self.path("Alt.dubsplice.json")
        with self.assertRaises(ValueError):
            PS.add_project(p)
        with open(p, "w", encoding="utf-8") as g:
            g.write("{}")
        PS.add_project(p), PS.add_project(p)
        self.assertEqual([x["name"] for x in PS.members()], ["Alt"])

    def test_auftrag_kommt_unveraendert_zurueck(self):
        j = job("a.mkv", "b.mkv", self.dir, tracks=(dict(kind="new", rel=0, title="T"),), mkv_ids=(("IMDB", "tt1"),), extra_tracks=(1, 2),
                release=dict(group="G"), shift_ms=-40.0, deepl_key="geheim")
        ST.save_queue("test", [(j, None)])
        with open(os.path.join(self.path("app"), os.listdir(self.path("app"))[0], "warteschlange_test.json"), encoding="utf-8") as f:
            self.assertNotIn("geheim", f.read())
        (k,) = ST.load_queue("test", deepl_key="neu")
        self.assertEqual(k.deepl_key, "neu")
        k.deepl_key = j.deepl_key
        self.assertEqual(j, k)

    def test_kaputte_datei_stoert_nicht(self):
        ST.save_queue("test", [])
        folder = os.path.join(self.path("app"), os.listdir(self.path("app"))[0])
        for text in ("{", "3", '[{"job": 5}, {"job": {"en_path": "a", "unbekannt": 1}}]'):
            with open(os.path.join(folder, "warteschlange_test.json"), "w", encoding="utf-8") as f:
                f.write(text)
            self.assertEqual(ST.load_queue("test"), [])

    def test_unterbrochen_und_fortgesetzt(self):
        en, de = self.films()
        q = WA.Queue()
        q.add(self.data(en, de))
        self.wait(q, "läuft")
        q.closing = True                    # Programm wird mitten im Auftrag beendet
        ff.CANCEL.set()
        self.wait(q, "abgebrochen")
        q2 = WA.Queue()                     # nächster Start
        self.assertEqual([j["status"] for j in q2.jobs], ["gemerkt"])
        time.sleep(0.3)
        self.assertEqual(q2.jobs[0]["status"], "gemerkt")       # startet nicht von selbst
        q2.resume()
        done = self.wait(q2, "fertig", "Fehler")
        self.assertEqual((done["status"], done["error"]), ("fertig", None))
        q2.worker and q2.worker.join(10)                        # gemerkt wird einen Augenblick nach „fertig“
        self.assertEqual(WA.Queue().jobs, [])

        (h,) = ST.history()
        self.assertTrue(h["there"] and h["has_report"] and h["has_project"])
        self.assertEqual({s["src"] for s in h["segs"]}, {"de", "en"})
        # Projekt: neu schreiben ohne neue Analyse
        p = WA.project(h["project"])
        self.assertEqual((p["en_path"], p["de_path"], p["out_name"]), (en, de, "x"))
        t = time.time()
        q2.add(self.data(en, de, out_name="y", project_file=p["path"]))
        while q2.jobs[-1]["status"] not in ("fertig", "Fehler") and time.time() - t < 60:
            time.sleep(0.05)
        self.assertEqual(q2.jobs[-1]["status"], "fertig", q2.jobs[-1]["error"])
        self.assertNotIn("Versatzkurve", "\n".join(t for _, t in q2.log[-40:]))
        self.assertEqual(len(ST.history()), 2)
        os.remove(self.path("x.flac"))
        self.assertEqual([x["there"] for x in ST.history()], [True, False])
        ST.drop_history(h["id"])
        self.assertEqual(len(ST.history()), 1)
        with self.assertRaisesRegex(WA.Problem, "anderen Dateien"):
            q2.add(self.data(de, en, out_name="z", project_file=p["path"]))

    def test_fertige_analyse_wird_weiterverwendet(self):
        en, de = self.films()
        j = job(en, de, self.dir, out_name="x")
        with open(self.path("x.dubsplice.json"), "w", encoding="utf-8") as f:
            f.write("{}")
        ST.save_queue("test", [(j, time.time() - 5)])
        self.assertEqual(ST.load_queue("test")[0].project_file, self.path("x.dubsplice.json"))
        ST.save_queue("test", [(j, time.time() + 5)])           # Projekt ist älter als der Auftrag: gehört nicht dazu
        self.assertEqual(ST.load_queue("test")[0].project_file, "")

    def test_profile(self):
        self.assertEqual(ST.profiles(), {})
        ST.save_profile("  VHS  auf DVD ", dict(boost="ref", review=False, fmt=FLAC, en_path="/geheim", loudness="ja", release=dict(group="G", title="Film")))
        ST.save_profile("Alt", dict(sensitivity="tolerant", boost="7.5"))
        p = ST.profiles()
        self.assertEqual(list(p), ["Alt", "VHS auf DVD"])
        # nur bekannte Felder mit passendem Typ, nichts vom einzelnen Film
        self.assertEqual(p["VHS auf DVD"], dict(boost="ref", review=False, fmt=FLAC, release=dict(group="G", template="")))
        self.assertNotIn("boost", WA.config()["profiles"]["Alt"])           # 7,5 dB kennt die Auswahl im Browser nicht
        ST.drop_profile("Alt")
        self.assertEqual(list(ST.profiles()), ["VHS auf DVD"])
        with self.assertRaises(WA.Problem):
            WA._profile_save(dict(name=" ", values={}))

    def test_profil_in_der_kommandozeile(self):
        ST.save_profile("P", dict(boost="ref", keep_orig=False, sensitivity="tolerant", fmt=FLAC, release=None))
        seen = []
        with mock.patch.object(cli, "run_job", lambda j, *a, **k: seen.append(j)):
            cli.main(["--en", "a.mkv", "--de", "b.mkv", "--out", self.dir, "--profile", "P"])
            cli.main(["--en", "a.mkv", "--de", "b.mkv", "--out", self.dir, "--profile", "P", "--boost", "max"])
        self.assertEqual((seen[0].boost, seen[0].keep_orig, seen[0].sensitivity, seen[0].fmt), ("ref", False, "tolerant", FLAC))
        self.assertEqual(seen[1].boost, "max")

    def test_projekt_pruefen(self):
        p = self.path("p.dubsplice.json")
        for d, text in (({}, "kein DubSplice-Projekt"), (dict(segs=[1], job=dict(en_path="/fehlt.mkv", de_path="/x")), "nicht mehr am alten Ort")):
            with open(p, "w", encoding="utf-8") as f:
                json.dump(d, f)
            with self.assertRaisesRegex(WA.Problem, text):
                WA.project(p)
        self.assertEqual([x["name"] for x in WA.browse(self.dir)["projects"]], ["p.dubsplice.json"])
        self.assertEqual([x["name"] for x in WA.search(self.dir, "p", "project")["files"]], ["p.dubsplice.json"])


if __name__ == "__main__":
    main()
