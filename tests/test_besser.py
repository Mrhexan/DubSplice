"""Nie schlechter: Die besser benotete Fassung bleibt, und nichts geht dabei verloren."""
import json
import os
from unittest import main, mock

from hilfe import Fall, job
from dubsplice import better as BT, plans as PN, proofset as PS


def note(total, sync=90, full=90):
    return dict(total=total, parts=[dict(name="Synchronität", points=sync), dict(name="Vollständigkeit", points=full), dict(name="Klang", points=80)])


class Besser(Fall):
    def setUp(self):
        super().setUp()
        p = mock.patch.dict(os.environ, APPDATA=self.path("daten"))
        p.start()
        self.addCleanup(p.stop)
        self.base = self.path("Film")
        self.put(self.base + ".mkv", "alt")
        self.put(self.base + "_Bericht.html", "alter Bericht")
        os.makedirs(self.base + "_Hoerproben")
        self.put(self.base + ".dubsplice.json", self.plan("alt"))
        self.job = job("/x/a.mkv", "/x/b.mkv", self.dir, save_project=True, mux_mkv=True, grade=True)

    def plan(self, tag):
        return json.dumps(dict(job=dict(en_path="/x/a.mkv", de_path="/x/b.mkv", en_track=0, de_track=0), segs=[], tag=tag))

    def put(self, p, text):
        with open(p, "w", encoding="utf-8") as f:
            f.write(text)

    def read(self, end):
        with open(self.base + end, encoding="utf-8") as f:
            return f.read()

    def redo(self):
        g = BT.watch(self.job, "Film")
        self.put(self.base + ".dubsplice.json", self.plan("neu"))
        g.aside(self.base + ".mkv")
        self.put(self.base + ".mkv", "neu")
        self.put(self.base + "_Bericht.html", "neuer Bericht")
        return g

    def test_die_alte_ist_besser(self):
        g = self.redo()
        with mock.patch.object(BT.DO, "check", return_value=note(90)) as c:
            self.assertIn("90 Punkte gegen 80", g.settle(note(80)))
        self.assertTrue(c.call_args[0][0].endswith(".mkv.vorher"))
        self.assertEqual((self.read(".mkv"), self.read("_Bericht.html"), json.loads(self.read(".dubsplice.json"))["tag"]), ("alt", "alter Bericht", "alt"))
        self.assertEqual([n for n in os.listdir(self.dir) if "vorher" in n], [])
        self.assertEqual(PN.fetch(self.base + ".dubsplice.json", PN.listing(self.base + ".dubsplice.json")[1]["id"])["tag"], "neu")        # der neue Plan ist nicht verloren

    def test_die_neue_ist_besser_oder_gleich(self):
        for new in (note(95), note(90), note(88)):
            g = self.redo()
            with mock.patch.object(BT.DO, "check", return_value=note(90)):
                self.assertIsNone(g.settle(new))
            self.assertEqual((self.read(".mkv"), json.loads(self.read(".dubsplice.json"))["tag"]), ("neu", "neu"))
            self.assertEqual([n for n in os.listdir(self.dir) if "vorher" in n], [])

    def test_wichtige_teilnote_faellt(self):
        self.assertIn("Synchronität 95 → 80", BT.worse(note(90, 95), note(89, 80)))
        self.assertIsNone(BT.worse(note(80, 95), note(92, 80)))                 # insgesamt klar besser
        self.assertIsNone(BT.worse(note(90, None), note(90, 50)))

    def test_abbruch_und_fehler(self):
        g = BT.watch(self.job, "Film")
        g.aside(self.base + ".mkv")
        g.leave()                                                               # abgebrochen, bevor die neue da war
        self.assertEqual(self.read(".mkv"), "alt")
        g = self.redo()
        with mock.patch.object(BT.DO, "check", side_effect=RuntimeError("unlesbar")):
            self.assertIsNone(g.settle(note(50)))                               # nicht vergleichbar: wie früher gilt die neue
        self.assertEqual(self.read(".mkv"), "neu")

    def test_nur_dieselben_quellen(self):
        for k, v in dict(en_path="/x/anders.mkv", de_track=1, keep_better=False, project_file="x", clip=(1.0, 2.0)).items():
            j = job("/x/a.mkv", "/x/b.mkv", self.dir, **{**dict(save_project=True, mux_mkv=True, grade=True), k: v}) if k != "en_path" else job(v, "/x/b.mkv", self.dir, save_project=True, mux_mkv=True, grade=True)
            self.assertIsNone(BT.watch(j, "Film"), k)
        self.assertIsNone(BT.watch(self.job, "Anderer Film"))

    def test_anders_ist_nicht_schlechter(self):
        """Prüfsatz: Weicht die Schnittliste ab, zählt, welche besser zu den Geräuschen passt."""
        x = dict(name="F", share=95.0, first=99.0)
        self.assertTrue(PS.bad(x))
        self.assertTrue(PS.bad(dict(x, fit=[0.5, 0.4])))
        self.assertFalse(PS.bad(dict(x, fit=[0.5, 0.52])))
        self.assertIn("aber besser", PS.tell(dict(x, fit=[0.5, 0.52])))
        self.assertIn("ebenso gut", PS.tell(dict(x, fit=[0.5, 0.5])))


if __name__ == "__main__":
    main()
