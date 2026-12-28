"""Wo fehlt die Synchronfassung, und worin unterscheiden sich zwei Ergebnisse?"""
import json
from unittest import main

import numpy as np

from hilfe import SR, Fall, write
from dubsplice import resultlist as RL

S = lambda src, a, b, **k: dict(src=src, a=float(a), b=float(b), **k)


class Ergebnisse(Fall):
    def project(self, name, segs, **k):
        p = self.path(name + ".dubsplice.json")
        with open(p, "w", encoding="utf-8") as f:
            json.dump(dict(version=1, job=dict(en_path=self.path("film.flac"), de_path=self.path("dub.flac"), en_track=0, ref_lang="en", adj_lang="de"), segs=segs, E_dur=60.0, **k), f)
        return p

    def test_fehlende_stellen(self):
        segs = [S("de", 0, 10, d=0.0), S("en", 10, 14), S("de", 14, 14.1, d=0.0), S("en", 14.1, 20), S("de", 20, 30, d=0.0), S("en", 30, 30.4), S("de", 30.4, 40, d=0.0), S("en", 40, 45, glitch=True), S("sil", 50, 52), S("en", 55, 58, calm=True)]
        self.assertEqual(RL.gaps(segs), [(10.0, 20.0, False), (50.0, 52.0, False), (55.0, 58.0, True)])
        r = RL.missing(self.project("a", segs))                                # die Quelle fehlt: Dann steht nur Zeit und Länge da
        self.assertEqual((len(r["rows"]), r["total"], r["rows"][0]["said"]), (3, 15.0, None))
        write(self.path("film.flac"), np.zeros((SR * 60, 2), np.float32))
        r = RL.missing(self.project("a", segs))
        self.assertEqual(r["rows"][0]["said"], 0.0)
        self.assertIn("0:00:10 bis 0:00:20, 10 s, kein Dialog", RL.missing_text(r))

    def test_zwei_ergebnisse(self):
        one = [S("de", 0, 20, d=1.0), S("de", 20, 30, d=1.0), S("en", 30, 35, gain=0.0), S("de", 35, 60, d=2.0)]
        two = [S("de", 0, 20.1, d=1.003), S("de", 20.1, 30, d=1.5), S("en", 30, 35, gain=-4.0), S("de", 35, 50, d=2.0), S("en", 50, 60, calm=True)]
        rows = RL.differ(one, two)
        self.assertEqual([(r["a"], r["b"], r["was"], r["now"]) for r in rows], [(20.1, 30.0, "de", "de"), (30.0, 35.0, "en", "en"), (50.0, 60.0, "de", "calm")])
        self.assertEqual([RL.told(r, "Englisch", "Deutsch") for r in rows], ["Deutsch aus einer anderen Stelle der Aufnahme, 0,50 s weiter hinten", "4 dB leiser", "vorher Deutsch, jetzt Englisch ohne Stimme"])
        r = RL.compare(self.project("alt", one), self.project("neu", two))
        self.assertEqual((r["cuts"], r["missing"]), ((3, 4), (5.0, 15.0)))
        self.assertEqual(RL.differ(one, one), [])
        p = self.project("fremd", one)
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
        d["job"]["en_path"] = "anderer.mkv"
        with open(p, "w", encoding="utf-8") as f:
            json.dump(d, f)
        self.assertRaises(RL.ResultError, RL.compare, self.project("alt", one), p)


class SeitDemLetztenMal(Ergebnisse):
    def test_neu_gerechnet(self):
        """Nach dem Neurechnen steht von selbst da, was es gebracht hat"""
        import gzip
        old = self.project("alt", [S("de", 0, 20, d=0.0), S("en", 20, 40), S("de", 40, 60, d=0.0)])
        new = self.project("neu", [S("de", 0, 60, d=0.0)])
        with open(old, "rb") as f, gzip.open(self.path("alt.json.gz"), "wb") as g:                # so liegen frühere Schnittpläne
            g.write(f.read())
        r = RL.since(self.path("alt.json.gz"), new)
        self.assertEqual(r["text"], "20 s mehr Deutsch, 2 Schnitte weniger, eine Stelle ist anders")
        self.assertEqual((r["rows"][0]["a"], r["rows"][0]["b"]), (20.0, 40.0))
        self.assertIsNone(RL.since(new, new))

    test_fehlende_stellen = test_zwei_ergebnisse = None


class AltGegenNeu(Fall):
    def test_was_als_schlechter_gilt(self):
        """tools/vergleich.py: mehr Synchronton ist nur gut, wenn dabei kein Dialog verrutscht"""
        import os
        import sys
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
        import vergleich as V
        old = dict(segs=[S("de", 0, 50, d=0.0), S("en", 50, 90)], missing=2, late=1)
        new = dict(segs=[S("de", 0, 90, d=0.0)], missing=2, late=1)
        self.assertEqual(V.compare(old, new), (["40 s", "1 → 0", "40 → 0 s", "2 → 2", "1 → 1"], []))
        self.assertEqual(V.compare(old, dict(new, late=5))[1], ["mehr versetzte Dialoge"])
        self.assertEqual(V.compare(new, dict(old, missing=3))[1], ["mehr fehlende Sätze", "mehr Original"])


class NurUntertitel(Fall):
    def test_wandern_ohne_ton(self):
        """Untertitel einer Fassung, der eine Szene fehlt: Text und Bild landen im anderen Film an der richtigen Stelle, geschrieben wird nur eine Datei daneben"""
        import os
        from dubsplice import filetools as FT, output as O, practice as PRA
        from hilfe import ffmpeg
        from dubsplice import ff
        from test_untertitel import words_sup
        film, other = PRA.build(self.dir)
        scenes = [k for k in range(9) if k != PRA.MISSING]
        lines = [(i * PRA.SCENE + 3, i * PRA.SCENE + 5, f"Szene {k + 1}") for i, k in enumerate(scenes)]
        want = [k * PRA.SCENE + 3 for k in scenes]
        O.write_srt(lines, self.path("andere.de.srt"))
        before = set(os.listdir(self.dir))
        r = FT.TOOLS["submove"]["run"](film, dict(other=other, subs=self.path("andere.de.srt")), lambda f, t="": None)
        self.assertEqual(set(os.listdir(self.dir)) - before, {os.path.basename(r["out"])})
        self.assertTrue(r["out"].endswith(".de.srt"))
        got = O.parse_srt(O.read_text_file(r["out"]))
        self.assertEqual([t for _, _, t in got], [t for _, _, t in lines])
        for (a, _, _), b in zip(got, want):
            self.assertAlmostEqual(a, b, delta=0.06)
        words_sup(self.path("b.sup"), lines)
        ffmpeg("-copyts", "-i", other, "-i", self.path("b.sup"), "-map", "0", "-map", "1", "-c", "copy", "-metadata:s:s:0", "language=ger", self.path("mit.mkv"))
        r = FT.TOOLS["submove"]["run"](film, dict(other=self.path("mit.mkv")), lambda f, t="": None)
        rows = [x.split(",") for x in ff.run([ff.FFPROBE, "-v", "error", "-show_entries", "packet=pts_time,size", "-of", "csv=p=0", r["out"]]).stdout.split()]
        big = [float(t) for t, n in rows if int(n) > 2000]
        self.assertEqual(len(big), len(want))
        for a, b in zip(big, want):
            self.assertAlmostEqual(a, b, delta=0.06)
        self.assertRaises(FT.ToolError, FT.TOOLS["submove"]["run"], film, dict(other=other), lambda f, t="": None)          # er hat gar keine

    def test_ganze_staffel(self):
        """Zwei Ordner: Folgen finden sich an ihrer Nummer, die Untertitel liegen neben der Folge, eine fehlende hält nichts auf"""
        import os
        import shutil
        from dubsplice import filetools as FT, output as O, practice as PRA
        for d in ("a", "b", "u"):
            os.makedirs(self.path(d))
        film, other = PRA.build(self.path("u"))
        shutil.copy(film, self.path("a", "Serie S01E01.mkv"))
        shutil.copy(film, self.path("a", "Serie S01E02.mkv"))
        shutil.copy(film, self.path("a", "Serie S01E03.mkv"))
        shutil.copy(other, self.path("b", "Die Serie 1x01.mkv"))
        shutil.copy(other, self.path("b", "Die Serie 1x02.mkv"))
        O.write_srt([(59.0, 61.0, "Hallo")], self.path("b", "Die Serie 1x01.de.srt"))            # Szene 6, im anderen Film eine Szene später
        r = FT.run("subseason", self.path("a"), dict(other=self.path("b")), lambda f, t="": None)
        self.assertEqual(len(r["outs"]), 1, r)
        self.assertEqual(os.path.basename(r["outs"][0]), "Serie S01E01.de.srt")
        self.assertAlmostEqual(O.parse_srt(O.read_text_file(r["outs"][0]))[0][0], 73.0, delta=0.06)
        self.assertEqual([x[:6] for x in r["lines"]], ["S01E01", "S01E02", "S01E03"])
        self.assertRaises(FT.ToolError, FT.run, "subseason", self.path("a"), dict(other=self.path("u")), lambda f, t="": None)


class Sammelbericht(Ergebnisse):
    def test_ohne_namen(self):
        import zipfile
        from dubsplice import sharing as SC
        p = self.project("Geheimer Titel", [S("de", 0, 60, d=0.0)], notes=[dict(t=12.0, text="Hier spricht Geheimer Titel zu spät")], checks=[dict(a=5.0, b=6.0, title="Pegelsprung", detail="")], proof=dict(good=[[0, 30, "t"]], open=[[30.0, 60.0]], share=0.5, shown=[]))
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
        d["job"].update(en_path=self.path("Geheimer Titel.mkv"), de_path=self.path("Geheimer Titel dub.mkv"), out_name="Geheimer Titel")
        with open(p, "w", encoding="utf-8") as f:
            json.dump(d, f)
        out = SC.bundle(p, self.path("s.zip"))
        with zipfile.ZipFile(out) as z:
            self.assertEqual(sorted(z.namelist()), ["Bericht.txt", "Projekt.json", "System.txt"])
            all_ = "".join(z.read(n).decode("utf-8") for n in z.namelist())
            text = z.read("Bericht.txt").decode("utf-8")
        self.assertNotIn("Geheimer", all_)
        self.assertNotIn(self.dir, all_)
        self.assertRegex(text, r"0:00:12  Hier spricht Film \d+ zu spät")
        self.assertIn("Pegelsprung", text)
        self.assertIn("Belegt sind 50 % der Synchronfassung", text)
        self.assertIn("0:00:30 bis 0:01:00", text)

    test_fehlende_stellen = test_zwei_ergebnisse = None


if __name__ == "__main__":
    main()
