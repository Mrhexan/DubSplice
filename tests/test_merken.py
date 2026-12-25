"""Warteschlange, Verlauf und Projekte: Was bleibt über das Programmende hinaus erhalten?"""
import json
import os
import time
from unittest import main, mock

import numpy as np
from hilfe import FLAC, SR, Fall, ff, film, job, write
from dubsync import cli, store as ST, webapp as WA


class Merken(Fall):
    def setUp(self):
        super().setUp()
        env = mock.patch.dict(os.environ, APPDATA=self.path("app"))
        env.start()
        self.addCleanup(env.stop)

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
        with open(self.path("x.dubsync.json"), "w", encoding="utf-8") as f:
            f.write("{}")
        ST.save_queue("test", [(j, time.time() - 5)])
        self.assertEqual(ST.load_queue("test")[0].project_file, self.path("x.dubsync.json"))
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
        p = self.path("p.dubsync.json")
        for d, text in (({}, "kein DubSplice-Projekt"), (dict(segs=[1], job=dict(en_path="/fehlt.mkv", de_path="/x")), "nicht mehr am alten Ort")):
            with open(p, "w", encoding="utf-8") as f:
                json.dump(d, f)
            with self.assertRaisesRegex(WA.Problem, text):
                WA.project(p)
        self.assertEqual([x["name"] for x in WA.browse(self.dir)["projects"]], ["p.dubsync.json"])
        self.assertEqual([x["name"] for x in WA.search(self.dir, "p", "project")["files"]], ["p.dubsync.json"])


if __name__ == "__main__":
    main()
