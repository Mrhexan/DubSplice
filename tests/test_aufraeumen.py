"""Aufräumen: was noch gebraucht wird, Papierkorb, Ordner je Titel, Suchliste."""
import json
import os
from unittest import main, mock

from hilfe import Fall
from dubsplice import advice as AD, cleanup as CU, dvd as D, shelf as SH, store as ST, tidyname as TN


class Aufraeumen(Fall):
    def setUp(self):
        super().setUp()
        for p in (mock.patch.dict(os.environ, APPDATA=self.path("daten")), mock.patch.object(CU, "LEAST", 1), mock.patch.object(CU, "trash", self.bin)):
            p.start()
            self.addCleanup(p.stop)
        self.binned = []

    def bin(self, p):
        self.binned.append(p)
        os.rename(p, self.path("bin" + str(len(self.binned))))

    def datei(self, *p):
        q = self.path("F", *p)
        os.makedirs(os.path.dirname(q), exist_ok=True)
        with open(q, "wb") as f:
            f.write(b"x" * 100)
        return q

    def fertig(self, out, *src, hid="a"):
        pj = os.path.splitext(out)[0] + ".dubsplice.json"
        with open(pj, "w", encoding="utf-8") as f:
            json.dump(dict(job={}, sources={}), f)
        ST._write("verlauf.json", ST._read("verlauf.json") + [dict(id=hid, output=out, project=pj, report="", ref="", adj="", ref_lang="en", adj_lang="de", dur=100.0, segs=[], sources=[dict(path=p, size=100) for p in src])])

    def test_was_noch_gebraucht_wird(self):
        """Quellen, wartende Dateien und weitere Fassungen bleiben. In den Papierkorb kommt nur Freies, und nur aus der letzten Suche."""
        a, b, free, wait = (self.datei("Quellen", n) for n in ("a.mkv", "b.avi", "frei.mkv", "wartet.mkv"))
        out, more = self.datei("Fertig", "Film (1990)", "Film (1990).mkv"), self.datei("Fertig", "Film (1990)", "Film - Langfassung.mkv")
        own = self.datei("Fertig", "Film (1990)", "Eigener Schnitt.mkv")
        os.symlink(self.path("fehlt.mkv"), self.path("F", "Quellen", "tot.mkv"))
        self.fertig(out, a, b)
        got = CU.scan(self.path("F"), busy=[wait])
        self.assertEqual({os.path.basename(x["path"]): x["kind"] for x in got}, {"a.mkv": "used", "b.avi": "used", "wartet.mkv": "used", "Film - Langfassung.mkv": "used", "Eigener Schnitt.mkv": "used", "frei.mkv": "free"})
        n, size, bad = CU.drop([free, a, more, own, self.path("fremd.mkv")], got)
        self.assertEqual((n, size, len(bad), self.binned), (1, 100, 4, [free]))
        self.assertRaises(CU.CleanError, CU.scan, self.path("gibt es nicht"))

    def test_wofuer_der_platz_draufgeht(self):
        """Jede Datei zählt genau einmal, was sich neu erzeugen lässt, steht für sich"""
        a, _ = self.datei("Quellen", "a.mkv"), self.datei("Quellen", "frei.mkv")
        out = self.datei("Fertig", "Film (1990)", "Film (1990).mkv")
        for n in ("Bild.mkv", "Ton.wav"):
            self.datei("Fertig", "Film (1990)", "Film (1990) - Tonstudio 2", n)
        self.datei("Fertig", "Film (1990)", "Film (1990)_Hoerproben", "1.mp3")
        self.datei("notiz.txt")
        os.symlink(a, self.path("F", "Quellen", "verweis.mkv"))
        self.fertig(out, a)
        s = CU.space(self.path("F"), CU.scan(self.path("F")))
        got = {x["kind"]: (x["n"], x["size"]) for x in s["parts"]}
        pj = os.path.getsize(os.path.splitext(out)[0] + ".dubsplice.json")
        self.assertEqual(got, dict(done=(1, 100), used=(1, 100), free=(1, 100), remake=(3, 300), rest=(2, 100 + pj)))
        self.assertEqual(s["total"], 700 + pj)
        self.assertGreater(s["free"], 0)

    def test_dvd_ausgelesen(self):
        """Ein DVD-Ordner gilt nur als ausgelesen, wenn die MKV daneben so lang ist wie der Hauptfilm."""
        d = os.path.dirname(os.path.dirname(self.datei("Die DVD", "VIDEO_TS", "VTS_01_1.VOB")))
        mkv = self.datei("Die DVD.mkv")
        for secs, kind in ((5400.5, "dvd"), (5000.0, "free")):
            with mock.patch.object(D, "video_ts", lambda p: os.path.join(p, "VIDEO_TS")), mock.patch.object(D, "target", return_value=mkv), mock.patch.object(D, "titles", return_value=[dict(duration=5400.0), dict(duration=60.0)]), mock.patch.object(CU.ff, "probe", return_value=dict(video=[1], audio=[1], duration=secs)):
                self.assertEqual({x["path"]: x["kind"] for x in CU.scan(self.path("F"))}, {d: kind, mkv: "free"})

    def test_quellen_nicht_faelschlich_frei(self):
        """Steht ein fertiger Film nicht in der Liste, verrät ihn der gleichnamige Ordner. Ist die ausgelesene MKV gelöscht, ist der DVD-Ordner die Quelle."""
        out = self.datei("Fertig", "Film (1990)", "Film (1990).mkv")
        self.datei("Fertig", "Alt (1980)", "Alt (1980).mkv")                                    # nicht in der Liste
        alt, neu = self.datei("Quellen", "Alt (1980)", "alt.avi"), self.datei("Quellen", "Neu (2001)", "neu.avi")
        d = os.path.dirname(os.path.dirname(self.datei("Quellen", "Film (1990)", "Die DVD", "VIDEO_TS", "VTS_01_1.VOB")))
        kaputt = os.path.dirname(os.path.dirname(self.datei("Quellen", "Leer", "VIDEO_TS", "VTS_01_1.VOB")))         # ohne Verzeichnis: darf die Suche nicht abbrechen
        with mock.patch.object(D, "video_ts", lambda p: None if p == kaputt else os.path.join(p, "VIDEO_TS")):
            self.fertig(out, D.target(d))
            got = {x["path"]: (x["kind"], x["why"]) for x in CU.scan(self.path("F", "Quellen"))}
        self.assertEqual(got.pop(kaputt)[0], "free")
        self.assertEqual({p: k for p, (k, _) in got.items()}, {alt: "used", neu: "free", d: "used"})
        self.assertIn("nicht mehr da", got[d][1])
        self.assertIn("Alt (1980)", got[alt][1])

    def test_quellen_aus_projektdateien(self):
        """Der Verlauf ist leer, etwa nach einer Neueinrichtung: Dann sagen die Projektdateien, was noch gebraucht wird"""
        big = CU.LEAST + 10
        for n in ("Quellen/a.mkv", "Quellen/b.avi", "Quellen/frei.mkv", "woanders/c.avi", "Fertig/Film/Film.mkv", "Fertig/Film/DubSplice/x"):
            p = self.path("F", *n.split("/"))
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "wb") as f:
                f.truncate(big)
        q = lambda *n: self.path("F", "Quellen", *n)
        with open(self.path("F", "Fertig", "Film", "DubSplice", "Film.dubsplice.json"), "w", encoding="utf-8") as f:
            json.dump(dict(job=dict(en_path=q("a.mkv"), de_path=q("b.avi"), de2_path=q("c.avi")), segs=[], sources=dict(x=dict(path=q("c.avi"), size=big))), f)
        got = {os.path.basename(x["path"]): (x["kind"], x["why"]) for x in CU.scan(self.path("F"))}
        self.assertEqual({k: v[0] for k, v in got.items()}, {"a.mkv": "used", "b.avi": "used", "c.avi": "used", "frei.mkv": "free", "Film.mkv": "used"})
        self.assertEqual(got["a.mkv"][1], "Quelle von: Film")
        self.assertEqual(got["c.avi"][1], "Quelle von: Film")                            # von Hand verschoben, erkannt an Name und Größe

    def test_ueberholte_fassungen(self):
        """Mehrere fertige Filme aus denselben Quellen: Der beste bleibt, die anderen werden samt Projekt und Bericht vorgeschlagen"""
        a, b, c = (self.datei("Q", n) for n in ("a.mkv", "b.avi", "c.avi"))

        def film(name, src, note, when):
            f = self.datei("F1", name + ".mkv")
            with open(f[:-4] + ".dubsplice.json", "w", encoding="utf-8") as x:
                json.dump(dict(job=dict(en_path=a, de_path=src, ref_lang="en", adj_lang="de", de_track=0), segs=[1], grade=dict(total=note) if note else None), x)
            self.datei("F1", name + "_Bericht.html")
            os.utime(f, (when, when))
            return f
        alt, gut, neu, fremd = film("Film alt", b, 60, 1000), film("Film gut", b, 90, 2000), film("Film neu", b, 85, 3000), film("Film andere Quelle", c, 40, 1500)
        got = CU.scan(self.path("F", "F1"))
        old = {x["path"]: x for x in got if x["kind"] == "old"}
        self.assertEqual(set(old), {alt, neu})
        self.assertIn("Note 90 statt 60", old[alt]["why"])
        n, _, bad = CU.drop([alt], got)
        self.assertEqual((n, bad, len(self.binned)), (1, [], 3))                                # Film, Projekt und Bericht
        self.assertTrue(os.path.exists(gut) and os.path.exists(neu) and os.path.exists(fremd))
        os.remove(gut)
        n, _, bad = CU.drop([neu], got)
        self.assertEqual((n, len(bad)), (0, 1))                                                 # der bessere ist weg: nichts anfassen
        film("Film gut", b, None, 2000)
        self.assertEqual({x["path"] for x in CU.outdated(self.path("F", "F1"))}, {gut})          # ohne Noten zählt das Alter

    def test_ordner_je_titel(self):
        """Lose Filme wandern samt Untertiteln in ihren Ordner, der Verlauf und Projekte finden sie, und es lässt sich zurücknehmen."""
        src, sub, out = self.datei("Alter.Film.1985.German.avi"), self.datei("Alter.Film.1985.German.srt"), self.datei("Neuer Film (1999).mkv")
        self.datei("Schon da (2000)", "Schon da (2000).mkv")
        self.fertig(out, src)
        rows = CU.sort_plan(self.path("F"))
        self.assertEqual([(x["name"], x["to"], bool(x["id"])) for x in rows], [("Alter.Film.1985.German.avi", "Alter Film (1985)", False), ("Neuer Film (1999).mkv", "Neuer Film (1999)", True)])
        self.assertEqual(CU.sort_do(self.path("F"), rows), (2, []))
        new = self.path("F", "Alter Film (1985)", "Alter.Film.1985.German.avi")
        self.assertEqual((TN.now(src), TN.now(sub)), (new, new[:-3] + "srt"))
        (e,) = ST.history()
        self.assertEqual((e["output"], e["project"]), tuple(self.path("F", "Neuer Film (1999)", "Neuer Film (1999)" + x) for x in (".mkv", ".dubsplice.json")))
        self.assertEqual([x["output"] for x in SH.needed_by(new)], [e["output"]])           # weiter als Quelle bekannt
        self.assertEqual(CU.sort_plan(self.path("F")), [])
        self.assertEqual(TN.undo(new), src)
        self.assertTrue(os.path.exists(sub))
        self.datei("Alter Film (1985)", "Alter.Film.1985.German.avi")                          # Ziel belegt: nichts überschreiben
        n, bad = CU.sort_do(self.path("F"), rows[:1])
        self.assertEqual((n, len(bad), os.path.exists(src)), (0, 1, True))

    def test_suchliste(self):
        x = dict(name="n", path="/x/Film.mkv", text="", title="Film; mit Strichpunkt", year=1990, dur=6000.0, langs=["en"])
        with mock.patch.object(AD, "missing", return_value=[x]):
            t = AD.wishlist("de").splitlines()
        self.assertEqual(t[1], '"Film; mit Strichpunkt";1990;100;96;Englisch;Film.mkv')

    def test_muster(self):
        d = lambda t, l=1: dict(title=t, level=l)
        hist = [dict(id=str(i), diag=[d(f"An {i} Schnitten ändert sich die Lautstärke deutlich"), d("Nur hier" if i == 0 else "Nr " + "abcd"[i])], output="x") for i in range(4)]
        with mock.patch.object(ST, "history", return_value=hist):
            got, n = AD.patterns()
        self.assertEqual((n, len(got)), (4, 1))
        self.assertIn("bei 4 von 4 Filmen. Dagegen hilft oft: Eingefügte Stellen in der Lautstärke angleichen.", got[0]["text"])


if __name__ == "__main__":
    main()
