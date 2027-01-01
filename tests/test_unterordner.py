"""Projekt, Bericht und Hörproben liegen je Film im Unterordner „DubSplice“. Alte Ordner gehen weiter auf."""
import json
import os
from unittest import main, mock

from hilfe import Fall
from dubsplice import cleanup as CU, projectfile as PF, shelf as SH, store as ST


class Unterordner(Fall):
    def setUp(self):
        super().setUp()
        p = mock.patch.dict(os.environ, APPDATA=self.path("daten"))
        p.start()
        self.addCleanup(p.stop)

    def datei(self, *p, text="x"):
        q = self.path(*p)
        os.makedirs(os.path.dirname(q), exist_ok=True)
        with open(q, "w", encoding="utf-8") as f:
            f.write(text)
        return q

    def alt(self, film="Film (1990)", folder="F"):
        """Ein fertiger Film, wie er bis 3.8.17 dalag"""
        out = self.datei(folder, film + ".mkv")
        self.datei(folder, film + "_Hoerproben", "a.wav")
        self.datei(folder, film + ".de.forced.srt")
        plan = json.dumps(dict(job=dict(en_path="/a", de_path="/b"), segs=[dict(src="de", a=0, b=9, d=0)], E_dur=9.0))
        return dict(output=out, report=self.datei(folder, film + "_Bericht.html"), project=self.datei(folder, film + ".dubsplice.json", text=plan))

    def namen(self, *p):
        return sorted(os.listdir(self.path(*p)))

    def test_hin_und_zurueck(self):
        base = self.path("F", "Film")
        new = PF.beside(base)
        self.assertEqual(new, self.path("F", "DubSplice", "Film.dubsplice.json"))
        self.assertEqual((PF.stem(new), PF.home(new), PF.stem(base + PF.END)), (base, self.path("F"), base))
        self.datei("F", "Film.dubsplice.json")
        self.assertEqual(PF.beside(base), base + PF.END)                            # alter Platz
        self.datei("F", "DubSplice", "Film.dubsplice.json")
        self.assertEqual(PF.beside(base), new)
        PF.written(new)
        self.assertFalse(os.path.exists(base + PF.END))

    def test_filmordner_der_selbst_so_heisst(self):
        self.datei("DubSplice", "Film.mkv")
        p = self.datei("DubSplice", "Film.dubsplice.json")
        self.assertEqual(PF.stem(p), self.path("DubSplice", "Film"))
        q = self.path("DubSplice", "DubSplice", "Film.dubsplice.json")
        self.assertEqual(PF.stem(q), self.path("DubSplice", "Film"))

    def test_gruppieren(self):
        """Verschoben wird nur, was DubSplice geschrieben hat. Verlauf und wartende Aufträge finden es danach"""
        e = self.alt()
        self.datei("F", "Brief.html")
        ST._write("verlauf.json", [dict(e, id="1", clip=False, time=1.0)])
        r = CU.group(self.path("F"))
        self.assertEqual(r, dict(n=3, films=1))
        self.assertEqual(self.namen("F"), ["Brief.html", "DubSplice", "Film (1990).de.forced.srt", "Film (1990).mkv"])
        self.assertEqual(self.namen("F", "DubSplice"), ["Film (1990).dubsplice.json", "Film (1990)_Bericht.html", "Film (1990)_Hoerproben"])
        x, = ST.history()
        self.assertEqual((x["there"], x["has_report"], x["has_project"]), (True, True, True))
        self.assertEqual(ST.job_from(dict(en_path="/a", en_track=0, de_path="/b", de_track=0, out_dir="/c", project_file=e["project"])).project_file, self.path("F", "DubSplice", "Film (1990).dubsplice.json"))
        self.assertEqual(CU.group(self.path("F")), dict(n=0, films=0))

    def test_ueberschreibt_nichts(self):
        self.alt()
        self.datei("F", "DubSplice", "Film (1990)_Bericht.html", text="neuer")
        CU.group(self.path("F"))
        with open(self.path("F", "DubSplice", "Film (1990)_Bericht.html"), encoding="utf-8") as f:
            self.assertEqual(f.read(), "neuer")
        self.assertTrue(os.path.exists(self.path("F", "Film (1990)_Bericht.html")))

    def test_verschieben_nimmt_den_unterordner_mit(self):
        e = self.alt()
        CU.group(self.path("F"))
        ST._write("verlauf.json", [dict(e, id="1", clip=False, time=1.0)])
        os.makedirs(self.path("Z"))
        SH.move("1", self.path("Z"))
        self.assertEqual(self.namen("F"), [])
        self.assertEqual(self.namen("Z"), ["DubSplice", "Film (1990).de.forced.srt", "Film (1990).mkv"])
        x, = ST.history()
        self.assertEqual((x["project"], x["has_report"]), (self.path("Z", "DubSplice", "Film (1990).dubsplice.json"), True))

    def test_zwei_filme_in_einem_ordner(self):
        """Nur der verschobene nimmt das Seine mit"""
        e = self.alt("A")
        self.alt("B")
        self.assertEqual(CU.group(self.path("F")), dict(n=6, films=2))
        ST._write("verlauf.json", [dict(e, id="1", clip=False, time=1.0)])
        os.makedirs(self.path("Z"))
        SH.move("1", self.path("Z"))
        self.assertEqual(self.namen("F", "DubSplice"), ["B.dubsplice.json", "B_Bericht.html", "B_Hoerproben"])

    def test_aufnehmen(self):
        """Fertige Filme eines Ordners in den Verlauf aufnehmen, aus beiden Arten"""
        self.alt("Alt", "A")
        self.alt("Neu", "N")
        CU.group(self.path("N"))
        self.assertEqual(sorted(ST.adopt(self.dir)), ["Alt", "Neu"])
        self.assertTrue(all(x["has_project"] and x["has_report"] and x["there"] for x in ST.history()))


if __name__ == "__main__":
    main()
