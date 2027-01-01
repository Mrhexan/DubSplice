"""Quellen fertiger Filme auf eine andere Platte auslagern: geprüft kopiert, erst dann gelöscht, Projekte finden sie dort."""
import json
import os
import shutil
from unittest import main, mock

from hilfe import Fall
from dubsplice import cleanup as CU, ff, offload as OFF, shelf as SH, store as ST, tidyname as TN


class Auslagern(Fall):
    def setUp(self):
        super().setUp()
        self.ziel = self.path("platte")
        os.makedirs(self.ziel)
        for p in (mock.patch.dict(os.environ, APPDATA=self.path("daten")), mock.patch.object(CU, "LEAST", 10), mock.patch.object(OFF, "SPARE", 0),
                  mock.patch.object(OFF, "_disk", lambda p: int(os.path.abspath(p).startswith(self.ziel)))):
            p.start()
            self.addCleanup(p.stop)
        self.en, self.de = self.datei("Q", "A (1990)", "bild.mkv", text="bild" * 50), self.datei("Q", "ton.avi", text="ton" * 50)
        self.srt = self.datei("Q", "ton.de.srt")
        out = self.datei("Fertig", "A", "A.mkv", text="fertig" * 9)
        plan = dict(job=dict(en_path=self.en, de_path=self.de), segs=[], E_dur=9.0, sources=dict(en=dict(path=self.en, size=200), de=dict(path=self.de, size=150)))
        ST._write("verlauf.json", [dict(id="1", clip=False, time=1.0, output=out, report="", project=self.datei("Fertig", "A", "DubSplice", "A.dubsplice.json", text=json.dumps(plan)))])
        self.frei = self.datei("Q", "anderer.mkv", text="frei" * 20)

    def datei(self, *p, text="x"):
        q = self.path(*p)
        os.makedirs(os.path.dirname(q), exist_ok=True)
        with open(q, "w", encoding="utf-8") as f:
            f.write(text)
        return q

    def los(self, paths=None, to=None, **more):
        found = CU.scan(self.path("Q"))
        return OFF.run(self.path("Q"), to or self.ziel, paths or [x["path"] for x in found if x.get("move")], found, **more)

    def test_projekt_findet_sie_dort(self):
        old = os.stat(self.de).st_mtime
        said = []
        r = self.los(say=lambda f, t="": said.append(f))
        self.assertEqual((r["n"], r["bytes"], r["bad"], r["stopped"]), (2, 350, [], False))
        neu = os.path.join(self.ziel, "ton.avi")
        self.assertEqual(TN.now(self.de), neu)
        self.assertEqual(TN.now(self.en), os.path.join(self.ziel, "A (1990)", "bild.mkv"))
        self.assertEqual(int(os.stat(neu).st_mtime), int(old))                       # sonst gälten gemerkte Messungen nicht mehr
        self.assertTrue(os.path.exists(os.path.join(self.ziel, "ton.de.srt")))
        self.assertFalse(os.path.exists(self.srt) or os.path.exists(self.path("Q", "A (1990)")))
        self.assertTrue(os.path.exists(self.frei))                                   # Ungebrauchtes bleibt
        self.assertEqual(SH.missing(), [])
        self.assertTrue(all(0 <= f <= 1 for f in said) and said == sorted(said))
        self.assertEqual({x["kind"] for x in CU.scan(self.ziel)}, {"used"})           # auch dort gilt sie als gebraucht

    def test_und_wieder_zurueck(self):
        self.los()
        found = CU.scan(self.ziel)
        with mock.patch.object(OFF, "_disk", lambda p: int(not os.path.abspath(p).startswith(self.ziel))):
            OFF.run(self.ziel, self.path("Q"), [x["path"] for x in found], found)
        self.assertEqual((TN.now(self.de), TN.now(self.en)), (self.de, self.en))
        self.assertTrue(os.path.exists(self.de) and os.path.exists(self.en))

    def test_platte_nicht_angeschlossen(self):
        """Gesagt wird, wo die Quelle jetzt liegt, nicht wo sie einmal war"""
        self.los()
        os.rename(self.ziel, self.ziel + "-weg")
        self.assertEqual(TN.now(self.de), self.de)
        self.assertEqual(TN.last(self.de), os.path.join(self.ziel, "ton.avi"))
        with mock.patch.object(TN, "drive", lambda p: "Archiv" if str(p).startswith(self.ziel) else None):
            self.assertIn("„Archiv“ ist nicht angeschlossen", TN.gone(self.de))
            self.assertEqual({x["drive"] for x in SH.missing()}, {"Archiv"})

    def test_wiedergefunden_dann_ausgelagert(self):
        alt = self.path("frueher", "ton.avi")
        TN.found(alt, self.de)
        self.los()
        self.assertEqual(TN.now(alt), os.path.join(self.ziel, "ton.avi"))

    def unversehrt(self):
        self.assertTrue(all(os.path.exists(p) for p in (self.en, self.de, self.srt)))
        self.assertEqual(TN.entries(), [])
        self.assertEqual(os.listdir(self.ziel), [])

    def test_kopie_beschaedigt(self):
        real = OFF._read
        with mock.patch.object(OFF, "_read", lambda p, step, out=None, fresh=False: b"falsch" if fresh else real(p, step, out)):
            r = self.los()
        self.assertEqual((r["n"], len(r["bad"])), (0, 2))
        self.unversehrt()

    def test_abbrechen(self):
        def say(f, t=""):
            ff.CANCEL.set()
        r = self.los(say=say)
        self.assertEqual((r["n"], r["stopped"]), (0, True))
        self.unversehrt()

    def test_loeschen_geht_nicht(self):
        real = os.remove

        def remove(p):
            if p in (self.en, self.de):
                raise PermissionError(13, "gesperrt")
            real(p)
        with mock.patch.object(os, "remove", remove):
            r = self.los()
        self.assertEqual((r["n"], len(r["bad"])), (0, 2))
        self.unversehrt()

    def test_auftrag_braucht_sie_inzwischen(self):
        r = self.los(busy=lambda: [self.en, self.de])
        self.assertEqual(r["n"], 0)
        self.unversehrt()

    def test_schon_dort(self):
        """Gleiche Datei am Ziel genügt, eine andere bleibt unangetastet"""
        shutil.copy(self.de, self.ziel)
        self.assertEqual(self.los([self.de])["n"], 1)
        fremd = self.datei("platte", "A (1990)", "bild.mkv", text="etwas")
        r = self.los([self.en])
        self.assertEqual((r["n"], os.path.getsize(fremd)), (0, 5))
        self.assertTrue(os.path.exists(self.en))

    def test_was_nicht_geht(self):
        for to, paths in (("", None), (self.path("gibtesnicht"), None), (self.path("Fertig"), None), (self.ziel, [self.frei])):
            with self.assertRaises(OFF.OffloadError):
                OFF.run(self.path("Q"), to, paths or [self.de], CU.scan(self.path("Q")))
        with mock.patch.object(shutil, "disk_usage", lambda p: mock.Mock(free=100)), self.assertRaises(OFF.OffloadError):
            self.los()
        self.unversehrt()

    def test_ruecknahme_sagt_wie(self):
        self.los()
        with self.assertRaises(TN.NameError_):
            TN.undo(os.path.join(self.ziel, "ton.avi"))

    def test_befehlszeile(self):
        from dubsplice import cli
        with mock.patch("builtins.print") as p:
            self.assertEqual(cli.main(["--offload", self.path("Q"), self.ziel]), 0)
        self.assertIn("2 ausgelagert", str(p.call_args_list[-1]))


if __name__ == "__main__":
    main()
