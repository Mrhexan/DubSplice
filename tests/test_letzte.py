"""Kapitel, beiseitegelegte Kontrolle, mehrere Sprachen, neue Referenz, Schilder, Meldungen, Schwellen."""
import dataclasses
import http.server
import json
import os
import threading
import time
from unittest import main, mock

import numpy as np
from hilfe import SR, Fall, ffmpeg, film, job, movie, write
from dubsplice import doctor as DO, ff, library as LI, ocr as OC, pipeline as PL, refill as RF, signs as SG, store as ST, webapp as WA


class Daten(Fall):
    def setUp(self):
        super().setUp()
        p = mock.patch.dict(os.environ, APPDATA=self.path("daten"))
        p.start()
        self.addCleanup(p.stop)


class Kleines(Daten):
    def test_kapitel_lesen(self):
        self.assertEqual(WA._chapters("0:00 Anfang\n\n 1:02:03,5 Die Flucht\n12:30", 5000), [(0.0, "Anfang"), (750.0, "Kapitel 3"), (3723.5, "Die Flucht")])
        for bad in ("Die Flucht", "2:00:00 zu spät", "1:2:3:4 x"):
            self.assertRaises(WA.Problem, WA._chapters, bad, 5000)

    def test_schwellen(self):
        self.assertEqual(DO.limits(), (78, 60))
        self.assertEqual(WA._marks(dict(good=85, weak=70)), dict(marks=[85, 70]))
        self.assertEqual(DO.limits(), (85, 70))
        self.assertRaises(WA.Problem, WA._marks, dict(good=60, weak=70))

    def test_weitere_sprachen_pruefen(self):
        for n in ("fr", "de"):
            write(self.path(n + ".flac"), np.zeros(SR), "-metadata:s:a:0", "language=" + {"fr": "fre", "de": "ger"}[n])
        j = job("a", "b", self.dir, mux_mkv=True)
        self.assertEqual(WA._more_langs([dict(path=self.path("fr.flac"), lang="fr")], j), [(self.path("fr.flac"), 0, "fr")])
        self.assertRaises(WA.Problem, WA._more_langs, [dict(path=self.path("de.flac"), lang="de")], j)
        self.assertRaises(WA.Problem, WA._more_langs, [dict(path=self.path("fr.flac"), lang="fr")] * 2, j)
        self.assertRaises(WA.Problem, WA._more_langs, [dict(path=self.path("fr.flac"), lang="fr")], dataclasses.replace(j, mux_mkv=False))
        self.assertEqual(WA._more_langs(None, j), [])

    def test_untertitel_berichtigen(self):
        q = WA.Queue()
        self.assertRaises(WA.Problem, q.ocr_list, {})
        x = np.full((20, 60), 255, np.uint8)
        q.ocr = dict(cues=[(1.0, 2.0, "Gut"), (3.0, 4.0, "Fa1sch"), (5.0, 6.0, "Müll")], shots=[(x, 1.0), (x, 0.3), (x, 0.5)], out=self.path("a.srt"))
        self.assertEqual([r["text"] for r in q.ocr_list({})["rows"]], ["Fa1sch", "Müll", "Gut"])
        self.assertEqual(q.ocr_pic(1)[:4], b"\x89PNG")
        q.ocr_fix(dict(i=1, text="Falsch"))
        q.ocr_fix(dict(i=2, text=""))
        with open(self.path("a.srt"), encoding="utf-8") as f:
            t = f.read()
        self.assertTrue("Falsch" in t and "Müll" not in t and "Gut" in t)
        self.assertRaises(WA.Problem, q.ocr_fix, dict(i=9, text="x"))

    def test_meldung_aufs_handy(self):
        got = []

        class H(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                got.append((self.path, self.headers.get("Title"), self.rfile.read(int(self.headers["Content-Length"])).decode()))
                self.send_response(200)
                self.end_headers()

            def log_message(self, *a):
                pass
        s = http.server.HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=s.serve_forever, daemon=True).start()
        self.addCleanup(s.shutdown)
        ST._write("medienserver.json", [LI.check_server(dict(kind="ntfy", url=f"http://127.0.0.1:{s.server_port}/film"))])
        ST.tell_waiting("Mein Film")
        ST.tell_servers("/x/Mein Film.mkv", "grün", "Alles passt.", 600)
        self.assertEqual(got, [("/film", "DubSplice wartet auf dich", "Mein Film: Eine Entscheidung wartet."), ("/film", "Film fertig", "Mein Film.mkv: Alles passt. (10 min)")])

        # Nur, was gewünscht ist. In der Ruhezeit wird gesammelt
        got.clear()
        h = time.localtime().tm_hour
        with mock.patch.object(WA, "_data_file", ST._path):
            os.makedirs(os.path.dirname(ST._path("x")), exist_ok=True)
            self.assertRaises(WA.Problem, WA._tell_rules, {"done": True, "quiet": True, "from": 5, "to": 5})
            WA._tell_rules(dict(done=False, error=True, waiting=False, progress=True))
            ST.tell_waiting("A")
            ST.tell_servers("/x/A.mkv", "grün", "gut", 60)
            ST.tell_progress("A", 0.5, 1200)
            ST.tell_error("A", "Datei fehlt.")
            self.assertEqual([x[2] for x in got], ["A: 50 % geschafft, noch etwa 20 min.", "A: Der Auftrag ist fehlgeschlagen. Datei fehlt."])
            got.clear()
            WA._tell_rules({"done": True, "error": True, "progress": True, "quiet": True, "from": h, "to": (h + 2) % 24})
            ST.tell_servers("/x/B.mkv", "grün", "Alles passt.", 60)
            ST.tell_progress("B", 0.5, None)
            ST.tell_held()
            self.assertEqual(got, [])
            WA._tell_rules(dict(done=True))
            ST.tell_held()
            ST.tell_held()
            self.assertEqual([x[2] for x in got], ["In der Ruhezeit: B.mkv: Alles passt."])

    def test_einstellungen_gleichzeitig(self):
        """Viele Klicks auf einmal: Keine Änderung geht verloren, keine Datei bleibt liegen."""
        with mock.patch.object(WA, "_data_file", ST._path):
            ts = [threading.Thread(target=WA._change, kwargs={f"k{i}": i}) for i in range(40)]
            for t in ts:
                t.start()
            for t in ts:
                t.join()
            self.assertEqual(WA._read_json(ST._path(WA.SETTINGS)), {f"k{i}": i for i in range(40)})
            self.assertEqual([n for n in os.listdir(os.path.dirname(ST._path("x"))) if n.endswith(".neu")], [])

    def test_nur_am_strom(self):
        """Ohne Strom beginnt nichts Neues und Laufendes hält an, mit Strom geht es von selbst weiter."""
        from dubsplice import power as PW
        q = WA.Queue()
        q.mains, battery = True, [True]
        with mock.patch.object(PW, "on_battery", lambda: battery[0]), mock.patch.object(q, "busy", return_value=True):
            self.assertFalse(q.in_hours())
            q.power_check()
            self.assertTrue(ff.CANCEL.paused and q.unplugged)
            q.set_mains(dict(anyway=True))
            self.assertFalse(ff.CANCEL.paused or q.unplugged)
            self.assertTrue(q.in_hours())
            battery[0] = False
            q.power_check()
            battery[0] = True
            q.power_check()
            self.assertTrue(ff.CANCEL.paused)                   # „Trotzdem“ gilt nur bis zum nächsten Einstecken
            battery[0] = False
            q.power_check()
            self.assertFalse(ff.CANCEL.paused)

    def test_eigene_aenderungen_wandern_mit(self):
        """Die neue Referenz beginnt 10 s später und hat ab 60 s eine Lücke von 5 s: Die von Hand gewählte Stelle landet trotzdem beim selben Satz."""
        old = dict(job={}, segs=[dict(src="de", a=0.0, b=70.0, d=2.0), dict(src="en", a=70.0, b=73.0, edited_src=True), dict(src="de", a=73.0, b=100.0, d=2.0), dict(src="en", a=100.0, b=110.0)])
        with open(self.path("alt.dubsplice.json"), "w") as f:
            json.dump(old, f)
        new = [dict(src="en", a=0.0, b=10.0), dict(src="de", a=10.0, b=60.0, d=-8.0, gain=0.0), dict(src="de", a=60.0, b=115.0, d=-3.0, gain=0.0)]
        segs, n = RF.carry(self.path("alt.dubsplice.json"), new)
        self.assertEqual((n, [(s["src"], s["a"], s["b"]) for s in segs if s["src"] == "en"]), (1, [("en", 0.0, 10.0), ("en", 75.0, 78.0)]))


class Schilder(Daten):
    def test_nur_was_neu_ist(self):
        self.assertEqual(SG.new_lines("SHERIFF\nDrei Wochen später\nTV 1", "SHERIFF\nThree weeks later"), "Drei Wochen später")

    def test_ablesen(self):
        """Von 20 bis 26 s zeigt nur die Synchronfassung eine übersetzte Tafel."""
        from PIL import Image, ImageDraw, ImageFont
        im = Image.new("RGBA", (640, 480), (0, 0, 0, 0))
        ImageDraw.Draw(im).text((320, 240), "Drei Wochen danach", fill="white", font=ImageFont.load_default(44), anchor="mm")
        im.save(self.path("s.png"))
        wav = write(self.path("t.flac"), film(5)[0][:40 * SR])
        src = ["-f", "lavfi", "-i", "color=0x203040:s=640x480:r=25:d=40"]
        ffmpeg(*src, "-i", wav, "-c:v", "libx264", "-preset", "ultrafast", self.path("en.mkv"))
        ffmpeg(*src, "-i", wav, "-i", self.path("s.png"), "-filter_complex", "[0:v][2:v]overlay=enable='between(t,20,26)'[v]", "-map", "[v]", "-map", "1:a", "-c:v", "libx264", "-preset", "ultrafast", self.path("de.mkv"))
        p = self.path("Film.dubsplice.json")
        with open(p, "w") as f:
            json.dump(dict(job=dataclasses.asdict(job(self.path("en.mkv"), self.path("de.mkv"), self.dir)), ratio=[1, 1], segs=[dict(src="de", a=0.0, b=40.0, d=0.0)]), f)
        if OC.engine():
            r = SG.build(p)
        else:
            with mock.patch.object(OC, "engine", return_value="x"), mock.patch.object(OC, "read", side_effect=lambda xs, *a, **k: ["Drei Wochen danach"] * (len(xs) // 2) + [""] * (len(xs) // 2)):
                r = SG.build(p)
        self.assertEqual(r["n"], 1, r)
        with open(r["out"], encoding="utf-8") as f:
            t = f.read()
        self.assertIn("Drei Wochen danach", t)
        self.assertRegex(t, r"00:00:(19|20|21),\d+ --> 00:00:2[5-7]")
        self.assertIn("1 Texte abgelesen", SG.told(r))


class Weg(Daten):
    def wait(self, q, fn, secs=60):
        end = time.time() + secs
        while time.time() < end:
            if fn():
                return
            time.sleep(0.1)
        self.fail(f"Zu lange: {[(j['name'], j['status'], j.get('error')) for j in q.jobs]} {[t for _, t in q.log][-12:]}")

    @staticmethod
    def stop(q):
        """Auch nach einem Fehlschlag nichts laufen lassen"""
        ff.CANCEL.set()
        for j in list(q.jobs):
            q.cancel(j["id"])
        if q.worker:
            q.worker.join(20)
        ff.CANCEL.clear()

    def test_beiseitelegen_kapitel_zweite_sprache(self):
        """Kontrolle öffnen, beiseitelegen, der nächste Auftrag läuft. Fortsetzen mit denselben Antworten, eigenen Kapiteln und danach Französisch."""
        en, de = film(3)
        fr = film(3)[1] * 0.9
        a, b = movie(self.path("a.mkv"), en, 3), movie(self.path("b.mkv"), de, 3)
        ffmpeg("-i", a, "-c", "copy", "-metadata:s:a:0", "language=eng", self.path("en.mkv"))
        ffmpeg("-i", write(self.path("f0.flac"), fr), "-c", "copy", "-metadata:s:a:0", "language=fre", self.path("fr.flac"))
        q = WA.Queue()
        self.addCleanup(self.stop, q)
        j = job(self.path("en.mkv"), b, self.path("o"), mux_mkv=True, review=True, out_name="Film", ref_lang="en", adj_lang="de")
        with mock.patch.object(WA.SO, "add"):
            q.add(dict(then=[dict(path=self.path("fr.flac"), lang="fr")]), j)
            self.wait(q, lambda: q.pending)
            self.assertRaises(WA.Problem, q.aside)                    # nichts wartet, also gibt es keinen Grund
            q.add({}, dataclasses.replace(j, review=False, out_name="Zweiter", mux_mkv=False))
            said = [["s1.0", dict(kind="ok", t=1.0, title="t")]]
            q.aside(said)
            self.wait(q, lambda: q.jobs[1]["status"] == "fertig")
            first = q.jobs[0]
            self.assertEqual((first["status"], first["aside"]), ("gemerkt", True))
            q.resume(first["id"])
            self.wait(q, lambda: q.pending)
            self.assertEqual(q.pending["view"]["said"], said)
            q.accept(said, "0:00 Los\n1:00 Mitte")
            self.wait(q, lambda: len(q.jobs) == 3 and q.pending)                     # auch die nächste Sprache bekommt ihre Kontrolle
            self.assertEqual(q.pending["job"], q.jobs[1]["id"])
            q.accept()
            self.wait(q, lambda: q.jobs[1]["status"] == "fertig")
        self.assertEqual([c["title"] for c in ff.probe(self.path("o", "Film.mkv"))["chapters"]], ["Los", "Mitte"])
        i = ff.probe(self.path("o", "Film + Französisch.mkv"))
        self.assertEqual(sorted(x["lang"] for x in i["audio"]), ["eng", "fre", "ger"])


if __name__ == "__main__":
    main()
