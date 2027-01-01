"""Fertige Analysen ungeschriebener Filme, DVDs mit mehreren Filmen, zwei verschiedene Filme, stotternder Ton."""
import io
import json
import os
import time
import zipfile
from fractions import Fraction
from unittest import main, mock

import numpy as np
from hilfe import SR, Fall, ff, ffmpeg, film, job, movie, run, write
from dubsplice import branding as B, control as CT, dvd as D, store as ST, twin as TW, webapp as WA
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
        self.assertTrue(os.path.isfile(self.path("aus", "DubSplice", "film.dubsplice.json")))

    def test_geoeffnetes_projekt_behaelt_neue_aenderungen(self):
        """Projekt öffnen, ändern, Film neu schreiben: Beim nächsten Öffnen ist die Änderung noch da"""
        en, de = film(4)
        a, b = write(self.path("en.flac"), en), write(self.path("de.flac"), de)
        q, out = WA.Queue(), self.path("aus")
        os.makedirs(out)
        q.say = lambda t: None
        p = os.path.join(out, "DubSplice", "film.dubsplice.json")
        for n, k in enumerate((dict(), dict(project_file=p)), 1):
            j = dict(id=n, _job=job(a, b, out, ref_lang="en", adj_lang="de", review=True, dialog_check=True, out_name="film", **k), name="film", status="wartet", ref="", adj="", error=None, result=None, progress=None)
            with q.lock:
                q.jobs.append(j)
            q.start()
            self.until(lambda: q.pending)
            if k:
                q.edit(dict(what="src", src="sil", a=10.0, b=12.0))
                q.edit(dict(what="cues", start="empty"))
                q.edit(dict(what="cue", a=5.0, b=7.0, text="Neu"))
            q.accept([], None, [])
            self.until(lambda: j["status"] in ("fertig", "Fehler"))
            self.assertEqual(j["status"], "fertig", j.get("error"))
        with open(p, encoding="utf-8") as f:
            x = json.load(f)
        self.assertIn("sil", [s["src"] for s in x["segs"]])
        self.assertEqual(x["own_subs"]["rows"][0]["text"], "Neu")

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


class MitBild(Fall):
    def test_dieselbe_aufnahme_mit_bild(self):
        """Eine reine Tondatei: Vorgeschlagen wird nur die Videodatei mit demselben Ton, nicht der gleich lange Film in der anderen Sprache"""
        en, de = film(4)
        ton = write(self.path("Film Ton.flac"), de)
        self.assertIsNone(TW.find(ton))
        for name, x in (("Film Original.mkv", en), ("Aufnahme.mkv", de)):
            ffmpeg("-i", write(self.path("x.flac"), x), "-f", "lavfi", "-i", f"color=s=64x48:r=5:d={len(x) / SR}", "-map", "1:v", "-map", "0:a", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "ac3", "-b:a", "192k", self.path(name))
        got = TW.find(ton)
        self.assertEqual((got["name"], got["track"]), ("Aufnahme.mkv", 0))
        self.assertIsNone(TW.find(self.path("Aufnahme.mkv")))                                    # hat schon ein Bild
        os.remove(self.path("Aufnahme.mkv"))
        self.assertIsNone(TW.find(ton))


class Melden(Fall):
    def zip(self, **k):
        """Der Tester sitzt an einem anderen Rechner: Sein Benutzername ist hier unbekannt und muss trotzdem weg"""
        j = job("C:\\\\Users\\\\benutzer7\\\\Desktop\\\\Meine Filme\\\\Der Kanal (1991).mkv".replace("\\\\", "\\"), "/home/benutzer7/Ton/kanal ton.mka", "/home/benutzer7/Aus", ref_lang="en", adj_lang="de", out_name="Der Kanal (1991)", deepl_key="geheim-123")
        q = WA.Queue()
        q.log = [(1, "Quelle: C:\\Users\\benutzer7\\Desktop\\Meine Filme\\Der Kanal (1991).mkv"), (2, "Geschrieben: /home/benutzer7/Aus/x.flac"), (3, "Tempo 24000/1001, 25 fps")]
        q.review = dict(segs=[dict(src="de", a=0.0, b=50.0, d=1.0), dict(src="en", a=50.0, b=60.0), dict(src="de", a=60.0, b=100.0, d=-2.5)], job=j, an="Deutsch", rn="Englisch", frames={}, checks=[],
                        _edits=[("src", 50.0, 60.0, "en")], res=dict(E_dur=100.0, G_dur=100.0, ratio=Fraction(1), plan=[]))
        with zipfile.ZipFile(io.BytesIO(q.problem(dict(dict(t=55, kind="late", note="Ab hier kommt alles später", marks=[12.0], notes=[dict(t=70, text="Stimme leise")]), **k)))) as z:
            return {n: z.read(n).decode() for n in z.namelist()}

    def test_nichts_persoenliches(self):
        x = self.zip(names=True)
        self.assertEqual(set(x), {"meldung.txt", "projekt.dubsplice.json", "protokoll.txt", "system.txt"})
        for n, t in x.items():
            for bad in ("benutzer7", "Desktop", "Meine Filme", "geheim-123"):
                self.assertNotIn(bad, t, n)
        self.assertIn("Der Kanal (1991).mkv", x["protokoll.txt"])
        self.assertIn("24000/1001", x["protokoll.txt"])
        p = json.loads(x["projekt.dubsplice.json"])
        self.assertEqual((p["job"]["en_path"], p["job"]["out_dir"], len(p["segs"])), ("Der Kanal (1991).mkv", "", 3))
        for part in ("Der Kanal (1991)", "Stelle: 0:00:55", "Ton kommt zu spät", "Ab hier kommt alles später", "Versatz -2.500 s", "0:00:12", "Stimme leise", "0:00:50 bis 0:01:00: Englisch"):
            self.assertIn(part, x["meldung.txt"])

    def test_auch_ohne_filmnamen(self):
        self.assertNotIn("Kanal", "".join(self.zip().values()))
        self.assertRaises(WA.Problem, self.zip, kind="quatsch")


class Stottern(Fall):
    def test_wiederholungen(self):
        """Derselbe kurze Ton viermal hintereinander: Nur das erste Stück bleibt. Zweimal, oder kleine Nachbesserungen am Band, bleiben unberührt"""
        chain = lambda n: [dict(src="de", a=0.0, b=20.0, d=0.0)] + [dict(src="de", a=20.0 + 1.5 * k, b=21.5 + 1.5 * k, d=-1.5 * (k + 1)) for k in range(n)] + [dict(src="de", a=20.0 + 1.5 * n, b=60.0, d=5.0)]
        got = CT.stutter(chain(4))
        self.assertEqual([(s["src"], s["a"], s["b"]) for s in got], [("de", 0.0, 20.0), ("en", 20.0, 26.0), ("de", 26.0, 60.0)])
        self.assertEqual(CT.stutter(chain(1)), chain(1))
        drift = [dict(src="de", a=2.0 * k, b=2.0 * k + 2, d=-.03 * k) for k in range(9)]
        self.assertEqual(CT.stutter(drift), drift)

    def test_durch_den_ganzen_auftrag(self):
        """Mit Spracherkennung an den Übergängen: Dem eingesetzten Original fehlte die Kennung, und der Auftrag brach mit „key“ ab"""
        en, de = film(6)
        real, made = CT.stutter, []

        def chained(base, log=lambda m: None):
            k = max((k for k, s in enumerate(base) if s["src"] == "de"), key=lambda k: base[k]["b"] - base[k]["a"])
            s, m = base[k], (base[k]["a"] + base[k]["b"]) / 2
            bits = [dict(s, a=m + 1.5 * n, b=m + 1.5 * (n + 1), d=s["d"] - 1.5 * (n + 1)) for n in range(4)]
            out = real([*base[:k], dict(s, b=m), *bits, dict(s, a=m + 6.0), *base[k + 1:]], log)
            made.extend(x for x in out if x["src"] == "en" and abs(x["b"] - m - 6.0) < 0.01)
            return out
        j = job(movie(self.path("a.mkv"), en, 6), movie(self.path("b.mkv"), de, 6), self.path("o"), speech_cuts=True, dialog_check=True, out_name="x")
        # Meist findet die Nachsuche für so eine Stelle doch noch Synchronton. Hier nicht, dann bleibt das Original stehen
        with mock.patch.object(CT, "stutter", chained), mock.patch.object(CT, "refill", lambda res, segs, *a, **k: segs):
            r, log = run(j)
        self.assertTrue(made)
        self.assertTrue(os.path.isfile(r["output"]), log[-5:])
        self.assertTrue(any("Wiederholungen entfernt" in t for t in log))


if __name__ == "__main__":
    main()
