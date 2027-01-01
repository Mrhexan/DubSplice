"""Ganze Aufträge mit Bild: Abbruch, Fehler, Mängel und die Schlusskontrolle."""
import json
import os
import shutil
from unittest import main, mock

import numpy as np
from hilfe import FLAC, SR, Fall, O, ff, ffmpeg, film, job, movie, run, run_job, write
from dubsplice import pipeline as PL, project as PJ


class Auftrag(Fall):
    def setUp(self):
        super().setUp()
        en, de = film(3)
        en, de = en[:70 * SR], de[:70 * SR]
        write(self.path("en.flac"), en)
        self.de = write(self.path("de.flac"), np.concatenate([de[:30 * SR], de[34 * SR:]]))
        with open(self.path("u.srt"), "w", encoding="utf-8") as f:
            f.write("1\n00:00:01,000 --> 00:00:02,000\nText\n")
        self.en = self.path("film.mkv")
        ffmpeg("-f", "lavfi", "-i", "testsrc=s=160x120:r=25:d=70", "-i", self.path("en.flac"), "-i", self.path("en.flac"), "-i",
               self.path("u.srt"), "-map", "0", "-map", "1", "-map", "2", "-map", "3", "-c:v", "libx264", "-preset", "ultrafast", "-c:a",
               "copy", "-disposition:a:1", "comment", "-disposition:s:0", "hearing_impaired", "-metadata:s:a:0", "language=eng",
               "-default_mode", "infer_no_subs", self.en)
        self.out = self.path("ziel")
        os.makedirs(self.out)
        run(self.job(out_name="plan"))              # einmal analysieren, danach nur noch schreiben
        self.plan = self.path("plan.dubsplice.json")
        os.replace(os.path.join(self.out, "DubSplice", "plan.dubsplice.json"), self.plan)
        shutil.rmtree(self.out)
        os.makedirs(self.out)
        self.old = os.path.join(self.out, "x.mkv")
        with open(self.old, "w", encoding="utf-8") as f:
            f.write("alt")

    def job(self, **k):
        return job(self.en, self.de, self.out, **dict(dict(mux_mkv=True, out_name="x"), **k))

    def alt_heil(self):
        with open(self.old, "rb") as f:
            self.assertEqual(f.read(3), b"alt")

    def test_abbruch_laesst_alles_wie_es_war(self):
        for step in ("Neue Tonspur", "MKV erstellen", "Fertige Datei"):
            with self.subTest(step):
                with self.assertRaises(ff.Cancelled):
                    run(self.job(project_file=self.plan), step)
                ff.CANCEL.clear()
                self.alt_heil()
                self.assertEqual([os.path.relpath(os.path.join(d, n), self.out) for d, ds, fs in os.walk(self.out) for n in ds + fs], ["x.mkv"])

    def test_schreibfehler(self):
        with mock.patch.object(O, "mux_mkv", side_effect=RuntimeError("Platte voll")), self.assertRaises(RuntimeError):
            run(self.job(project_file=self.plan))
        self.alt_heil()
        self.assertEqual(sorted(os.listdir(self.out)), ["x.ger.flac", "x.mkv"])                                    # die alte Datei bleibt, die fertige Tonspur ist gerettet

    def test_maengel_ersetzen_nichts(self):
        with mock.patch.object(PL, "_verify_output", return_value=dict(ok=False, lines=[], problems=["Test"])):
            r, _ = run(self.job(project_file=self.plan))
        self.alt_heil()
        self.assertEqual(os.path.basename(r["output"]), "x (neu).mkv")

    def test_kapitel_bleiben_wie_im_film(self):
        """Was wo eingesetzt wurde, gehört in den Schnittbericht und nicht zwischen die Kapitel"""
        with open(self.path("k.txt"), "w", encoding="utf-8") as f:
            f.write(";FFMETADATA1\n" + "".join(f"[CHAPTER]\nTIMEBASE=1/1000\nSTART={a}\nEND={b}\ntitle={n}\n" for a, b, n in ((0, 20000, "Auftakt"), (20000, 50000, "Mitte"), (50000, 70000, "Ende"))))
        ffmpeg("-i", self.en, "-i", self.path("k.txt"), "-map", "0", "-map_chapters", "1", "-c", "copy", self.path("mit.mkv"))
        for src, want in ((self.path("mit.mkv"), [("Auftakt", 0), ("Mitte", 20), ("Ende", 50)]), (self.en, [])):
            r, _ = run(self.job(en_path=src))
            self.assertTrue(any(s["src"] == "en" for s in json.load(open(os.path.join(self.out, "DubSplice", "x.dubsplice.json"), encoding="utf-8"))["segs"]))
            self.assertEqual([(c["title"], round(c["start"])) for c in ff.probe(r["output"])["chapters"]], want)

    def test_name_wie_quelle(self):
        with self.assertRaisesRegex(RuntimeError, "derselbe"):
            run(self.job(project_file=self.plan, out_dir=self.dir, out_name="film"))

    def test_fades_im_fertigen_film(self):
        """Fades aus dem Editor stehen im Projekt und sind im fertigen Film genau dort zu hören, wo sie gezogen wurden"""
        run(self.job(project_file=self.plan))
        plain = ff.read_all_mono(self.old, 0, 8000)
        with open(self.plan, encoding="utf-8") as f:
            d = json.load(f)
        d["own_fades"] = [[20.0, "in", 4.0], [16.0, "out", 2.0], ["x", "in", 1], [5.0, "quer", 1.0]]                   # Unsinn aus fremden Dateien zählt nicht
        with open(self.plan, "w", encoding="utf-8") as f:
            json.dump(d, f)
        r, _ = run(self.job(project_file=self.plan))
        self.assertTrue(r["res"]["final_check"]["ok"], r["res"]["final_check"]["problems"])
        now = ff.read_all_mono(self.old, 0, 8000)
        gain = lambda a, b: 20 * np.log10((np.sqrt((now[int(a * 8000):int(b * 8000)] ** 2).mean()) + 1e-9) / (np.sqrt((plain[int(a * 8000):int(b * 8000)] ** 2).mean()) + 1e-9))
        for a, b, want in ((10, 13.9, 0), (14.9, 15.1, -6), (15.75, 15.85, -20), (16.1, 19.9, 0), (21.9, 22.1, -6), (24.1, 28, 0)):
            self.assertAlmostEqual(gain(a, b), want, delta=1.5, msg=(a, b))
        self.assertLess(gain(20.0, 20.1), -30)
        self.assertEqual(r["res"]["own_fades"], [[20.0, "in", 4.0], [16.0, "out", 2.0]])
        again = self.path("nochmals.dubsplice.json")
        PJ.save_project(again, self.job(), r["res"], [], [])
        with open(again, encoding="utf-8") as f:
            self.assertEqual(json.load(f)["own_fades"], [[20.0, "in", 4.0], [16.0, "out", 2.0]])

    def test_fertige_datei(self):
        r, log = run(self.job(project_file=self.plan))
        self.assertTrue(r["res"]["final_check"]["ok"], r["res"]["final_check"]["problems"])
        self.assertEqual(r["output"], self.old)
        info = ff.probe(self.old)
        self.assertEqual([sorted(a["flags"]) for a in info["audio"]], [["default"], [], ["comment"]])
        self.assertEqual([s["flags"] for s in info["subs"]], [["hearing_impaired"]])

    def test_auswahl_neue_spur_hinten(self):
        """Steht die neue Spur nicht vorn, muss die Schlusskontrolle trotzdem die richtige prüfen."""
        r, _ = run(self.job(project_file=self.plan, tracks=(dict(kind="audio", rel=0), dict(kind="new", title="Neu", default=True))))
        self.assertTrue(r["res"]["final_check"]["ok"], r["res"]["final_check"]["problems"])
        self.assertEqual([(a["title"], a["default"]) for a in ff.probe(self.old)["audio"]], [("", False), ("Neu", True)])

    def test_nfo_und_spurdaten(self):
        opt = dict(group="GRP", video_source="BluRay", audio_source="VHS", dub_type="THEATRICAL")
        r, _ = run(self.job(project_file=self.plan, release=opt, out_name="Film.2026.BluRay.DL.GERMAN.AI-ADAPT-GRP"))
        base = r["output"][:-4]
        with open(base + ".release.json", encoding="utf-8") as f:
            d = json.load(f)
        new, ref, comment = d["audio"]
        self.assertEqual((new["language"], new["original_source"], new["dub_type"], new["processing_tag"]), ("German", "VHS", "THEATRICAL", "AI-ADAPT"))
        self.assertEqual(new["processing"], dict(ai_match=True, ai_sync=True, ai_edit=True, ai_voice=False, manual_corrections=False))
        self.assertEqual((ref["dub_type"], ref["original_source"], ref["processing_tag"]), ("Original", "BluRay", "Original"))
        self.assertEqual((comment["dub_type"], comment["flags"]), ("UNKNOWN", ["comment"]))
        self.assertEqual(new["synchronization_status"], "not_fully_checked")        # Dialog-Kontrolle war aus: nichts behaupten
        self.assertEqual((d["timing"]["inserted_segments"], d["timing"]["target_video_duration"]), (1, 70.0))
        with open(base + ".nfo", encoding="utf-8") as f:
            text = f.read()
        for part in ("AUDIO PROCESSING INFORMATION", "Original Audio Source:          VHS", "- Audio Cutting", "not checked"):
            self.assertIn(part, text)

    def test_ohne_regeln_keine_nfo(self):
        run(self.job(project_file=self.plan))
        self.assertFalse([n for n in os.listdir(self.out) if n.endswith((".nfo", ".release.json"))])

    def test_kontrolle_findet_fehler(self):
        """Absichtlich falsch geschriebene Dateien müssen auffallen."""
        mux = O.mux_mkv

        def spoil(change):
            def f(info, audios, off, path, plan, *a, **k):
                return mux(info, *change(audios, off, plan)[:2], path, change(audios, off, plan)[2], *a, **k)
            return f
        strip = lambda p: ([dict(x, flags=[f for f in x["flags"] if f == "default"]) for x in p[0]], p[1])
        silent = self.path("stumm.flac")
        ffmpeg("-i", self.path("en.flac"), "-af", "volume=0:enable='between(t,8,12)'", silent)
        for name, change, text in (("Kennzeichen", lambda a, o, p: (a, o, strip(p)), "Kennzeichen"),
                                   ("Spur fehlt", lambda a, o, p: (a, o, (p[0][:-1], p[1])), "statt 3"),
                                   ("falscher Ton", lambda a, o, p: ([(silent, *a[0][1:])], o, p), "Stumm|passt nicht")):
            with self.subTest(name), mock.patch.object(O, "mux_mkv", spoil(change)):
                r, _ = run(self.job(project_file=self.plan, out_name="y"))
                self.assertRegex("; ".join(r["res"]["final_check"]["problems"]), text)
                self.assertEqual(r["ampel"][0], "rot")


class Balken(Fall):
    """Der Balken läuft nie zurück, auch wenn die Analyse von vorn beginnt"""

    def test_zweiter_durchgang(self):
        from dubsplice.jobs import Tracker
        seen = []
        T = Tracker(lambda d: seen.append(d["overall"]), ["probe", "en", "de", "again", "build"])
        for k in ("probe", "en", "de", "again"):
            T.begin(k)
            T.update(1.0)
        T = Tracker(lambda d: seen.append(d["overall"]), ["probe", "en", "de", "again", "build"], start=T.shown())
        for k in ("probe", "en", "de", "again", "build"):
            T.begin(k)
            T.update(1.0)
        self.assertEqual(seen, sorted(seen))
        self.assertAlmostEqual(seen[-1], 1.0)

    def test_schritt_zurueck(self):
        """Beginnt sie mittendrin neu, bewegt sich der Balken trotzdem weiter"""
        from dubsplice.jobs import Tracker
        seen = []
        T = Tracker(lambda d: seen.append(d["overall"]), ["en", "de", "offs", "fine", "build"])
        for k in ("en", "de", "offs", "en", "offs", "fine", "build"):
            T.begin(k)
            T.update(1.0)
        self.assertEqual(seen, sorted(seen))
        self.assertGreater(seen[7], seen[5] + 0.01)
        self.assertAlmostEqual(seen[-1], 1.0)


class Note(Fall):
    def test_note(self):
        """Der fertige Film bekommt eine Note. Ist sie schlecht, steht das bei den Befunden, und ein Fehler dabei schadet dem Film nicht."""
        from unittest import mock

        from dubsplice import doctor as DO
        en, de = film(5)
        a, b = movie(self.path("a.mkv"), en, 1), write(self.path("b.flac"), de)
        seen = []
        r = run_job(job(a, b, self.path("out"), mux_mkv=True, grade=True), lambda m: None, seen.append, ask=lambda q: True)
        self.assertGreater(r["grade"]["total"], 70)
        self.assertEqual((seen[-1]["steps"][-1][0], len(r["grade"]["full"]["parts"])), ("Fertigen Film benoten (Dub Doctor)", 5))
        poor = dict(total=45, grade="schlecht", parts=[dict(name="Synchronität", points=20, text="Ton liegt daneben")])
        for out, what, note in (("b", dict(return_value=poor), 45), ("c", dict(side_effect=ValueError("kaputt")), None)):
            with mock.patch.object(DO, "check", **what):
                r, log = run(job(a, b, self.path(out), mux_mkv=True, grade=True))
            self.assertTrue(os.path.isfile(r["output"]))
            self.assertEqual((r["grade"] or {}).get("total"), note)
            self.assertEqual(any("45 von 100" in x["title"] for x in r["res"]["diagnose"]), note == 45)


class Testclip(Fall):
    def sources(self):
        """20 s Rauschen davor in der anzupassenden Fassung: Die Stelle liegt dort ganz woanders."""
        en, de = film(8)
        lead = np.random.default_rng(1).standard_normal(20 * SR).astype(np.float32) * 0.01
        a = movie(self.path("a.mkv"), en, 1)
        wav = write(self.path("b.flac"), np.concatenate([lead, de]))
        ffmpeg("-i", wav, "-c:a", "ac3", "-b:a", "192k", self.path("b.mka"))
        return a, self.path("b.mka"), en, de

    def test_clip(self):
        from dubsplice import clip as CL
        a, b, en, de = self.sources()
        base = job(a, b, self.path("out"), mux_mkv=True, fmt=O.SAME_AS_GERMAN, out_name="Film")
        log, seen = [], []
        r = run_job(CL.make(base, "Film", CL.parse("1:10"), 20), log.append, seen.append, ask=lambda q: True)
        self.assertTrue(all(p.get("steps") for p in seen))
        self.assertEqual([x[1] for x in seen[0]["steps"]], ["läuft", "offen", "offen"])
        self.assertEqual({x[1] for x in seen[-1]["steps"]} - {"entfällt"}, {"fertig"})                      # am Ende ist alles abgehakt
        self.assertTrue(all(sum(x[1] == "läuft" for x in p["steps"]) == 1 for p in seen[:-1]))
        self.assertEqual(os.listdir(self.path("out")), ["Film Testclip 0.01.10.mkv"])         # nur der Clip, keine Reste
        i = ff.probe(r["output"])
        self.assertEqual((len(i["video"]), len(i["audio"])), (1, 2))
        self.assertAlmostEqual(i["duration"], 20, delta=12)                                    # beginnt am Schlüsselbild davor
        # beide Tonspuren müssen dieselbe Filmstelle zeigen
        x, y = (ff.read_all_mono(r["output"], k, 8000) for k in (0, 1))
        e8, d8 = (ff.read_all_mono(p, 0, 8000) for p in (write(self.path("e.flac"), en), write(self.path("d.flac"), de)))

        def place(part, full):
            p = part[8000:13 * 8000]
            n = 1 << 21
            c = np.fft.irfft(np.fft.rfft(full, n) * np.conj(np.fft.rfft(p, n)), n)[:len(full)]
            return int(c.argmax()) / 8000 - 1
        # jede Spur beginnt an ihrer Paketgrenze, die Startzeiten gleichen das aus
        pe, pd = (place(p, q) - i["audio"][k]["start_time"] for p, q, k in ((y, e8, 1), (x, d8, 0)))
        self.assertAlmostEqual(pe, pd, delta=0.012)
        self.assertTrue(55 < pe < 71, pe)
        from dubsplice import store as ST
        self.assertEqual(r["report"], "")

    def test_stelle_waehlen_und_fehler(self):
        from dubsplice import clip as CL
        self.assertEqual([CL.parse(x) for x in ("", "90", "1:30", "1:02:03", "0:05,5")], [None, 90, 90, 3723, 5.5])
        for x in ("abc", "1:2:3:4", "-5"):
            self.assertRaises(ValueError, CL.parse, x)
        a, b, *_ = self.sources()
        base = job(a, b, self.path("out"), mux_mkv=True, out_name="Film")
        self.assertTrue(run(CL.make(base, "Film", None, 20))[0]["output"].endswith("Film Testclip.mkv"))
        with self.assertRaisesRegex(RuntimeError, "nur 0:02:30 lang"):
            run(CL.make(base, "Film", 900, 20))
        other = write(self.path("c.flac"), film(99)[1])
        with self.assertRaisesRegex(RuntimeError, "kein gemeinsamer Ton"):
            run(CL.make(job(a, other, self.path("out"), mux_mkv=True, out_name="Falsch"), "Falsch", 60, 20))
        self.assertEqual(os.listdir(self.path("out")), ["Film Testclip.mkv"])


if __name__ == "__main__":
    main()
