"""Folgen einer Serie benennen: Folgentitel, Ordner je Staffel, fertige Folgen samt Projekt, alles rückgängig."""
import json
import os
from unittest import main, mock

from hilfe import Fall, ffmpeg
from dubsplice import namesearch as N, seriesname as SN, store as ST, tidyname as TN, titles as TT


def show(source="TVmaze", title="Timber Tales", year=1998, eps=((1, 1, "Anfang"), (1, 2, "Mitte"), (1, 3, "Ende: Teil 1")), sid=7):
    return N.Candidate(source, title, year, "tv", sid, {}, "", {}), [N.Episode("S", *x) for x in eps]


class Serien(Fall):
    def setUp(self):
        super().setUp()
        self.shows = [show()]
        for p in (mock.patch.dict(os.environ, APPDATA=self.path("daten")), mock.patch.object(TT, "search", lambda *a, **k: ([c for c, _ in self.shows], [])),
                  mock.patch.object(TT, "episodes", self.load)):
            p.start()
            self.addCleanup(p.stop)
        ffmpeg("-f", "lavfi", "-i", "color=s=64x48:d=1", "-f", "lavfi", "-i", "anullsrc", "-t", "1", "-c:v", "libx264", "-c:a", "ac3", "-metadata:s:a:0", "language=ger", self.path("leer.mkv"))

    def load(self, cand, parsed, key=""):
        cand.episodes = next(e for c, e in self.shows if c is cand)
        return cand.episodes, None

    def film(self, *p):
        q = self.path("S", *p)
        os.makedirs(os.path.dirname(q), exist_ok=True)
        with open(self.path("leer.mkv"), "rb") as a, open(q, "wb") as b:
            b.write(a.read())
        return q

    def scan(self, **more):
        return {x["old"]: x for x in TN.scan(self.path("S"), **{**dict(tech=False, dots=False), **more})}

    def test_titel_und_ordner(self):
        self.film("timber.tales.s01e03.dvdrip.x264-abc.mkv")
        self.film("Timber Tales", "Staffel 1", "S01E01.mkv")                     # der Titel steht nur im Ordner
        x = self.scan(seasons=True)
        a, b = x["timber.tales.s01e03.dvdrip.x264-abc.mkv"], x["S01E01.mkv"]
        self.assertEqual(a["new"], "Timber Tales - S01E03 - Ende Teil 1 GERMAN.mkv")
        self.assertEqual((a["where"], b["where"]), (os.path.join("Timber Tales (1998)", "Season 01"), os.path.join("Timber Tales", "Season 01")))         # den vorhandenen Serienordner weiter benutzen
        self.assertEqual(self.scan(dots=True)["S01E01.mkv"]["new"], "Timber.Tales.S01E01.Anfang.GERMAN.mkv")
        self.assertNotIn("to", self.scan()["S01E01.mkv"])

    def test_was_nicht_eindeutig_ist(self):
        self.film("timber.tales.s01e01.mkv")
        self.film("timber.tales.s09e01.mkv")
        x = self.scan()
        self.assertEqual([v["new"] for v in x.values()], ["", ""])                # eine Folge von zweien fehlt: eher eine andere Serie
        os.remove(self.path("S", "timber.tales.s09e01.mkv"))
        self.shows.append(show(year=2015, sid=8))
        self.assertIn("1998, 2015", self.scan()["timber.tales.s01e01.mkv"]["why"])
        self.film("timber.tales.2015.s01e01.mkv")
        self.assertTrue(self.scan()["timber.tales.2015.s01e01.mkv"]["new"])
        self.assertIn("Internet", self.scan(online=False)["timber.tales.s01e01.mkv"]["why"])

    def test_erste_quelle_geht_vor(self):
        self.shows.insert(0, show("Wikipedia DE", eps=((1, 1, "Falsch"),)))
        self.shows.append(show("TMDB", eps=((1, 1, "Der Anfang"),)))
        self.film("timber.tales.s01e01.mkv")
        self.assertIn("Der Anfang", self.scan()["timber.tales.s01e01.mkv"]["new"])

    def test_doppelfolge(self):
        p = N.parse_release("x.S01E01E02.mkv")
        c, e = show()
        c.episodes = e
        self.assertEqual(SN.title_of(c, p), "Anfang + Mitte")
        self.assertEqual(SN.build(c, p, dots=False), "Timber Tales - S01E01-E02 - Anfang + Mitte.mkv")

    def test_fertige_folge_samt_projekt(self):
        """Projekt, Bericht, Hörproben und Untertitel gehen mit, der Verlauf findet alles, und ein Klick nimmt es zurück"""
        film = self.film("timber.tales.s01e02.DE-angepasst.mkv")
        base = os.path.splitext(film)[0]
        sub = self.path("S", "DubSplice")
        os.makedirs(os.path.join(sub, os.path.basename(base) + "_Hoerproben"))
        files = [base + ".de.srt", *(os.path.join(sub, os.path.basename(base) + e) for e in (".dubsplice.json", "_Bericht.html"))]
        for q in files:
            with open(q, "w", encoding="utf-8") as f:
                json.dump({}, f)
        ST._write("verlauf.json", [dict(id="1", clip=False, time=1.0, output=film, project=files[1], report=files[2])])
        x = self.scan(seasons=True)[os.path.basename(film)]
        r = TN.rename_all([(x["path"], x["new"], x["film"], x["to"])])
        self.assertEqual(r["failed"], [])
        e = ST.history()[0]
        new = os.path.join(self.path("S"), "Timber Tales (1998)", "Season 01", "Timber Tales - S01E02 - Mitte GERMAN.mkv")
        self.assertEqual(e["output"], new)
        self.assertTrue(e["there"] and e["has_report"] and e["editable"])
        self.assertTrue(os.path.isdir(os.path.join(os.path.dirname(new), "DubSplice", "Timber Tales - S01E02 - Mitte GERMAN_Hoerproben")))
        self.assertEqual(TN.now(film), new)
        self.assertEqual(os.listdir(self.path("S")), ["Timber Tales (1998)"])
        self.assertEqual(TN.undo_all(r["batch"]), dict(done=1, failed=[]))
        e = ST.history()[0]
        self.assertTrue(e["output"] == film and e["there"] and e["has_report"] and e["editable"])
        self.assertTrue(all(os.path.exists(q) for q in files))
        self.assertFalse(os.path.exists(self.path("S", "Timber Tales (1998)")))

    def test_ueberschreibt_nichts(self):
        a = self.film("timber.tales.s01e01.mkv")
        x = self.scan(seasons=True)[os.path.basename(a)]
        self.film(x["where"], x["new"])
        r = TN.rename_all([(x["path"], x["new"], None, x["to"])])
        self.assertEqual((r["done"], len(r["failed"])), ([], 1))
        self.assertTrue(os.path.exists(a))


if __name__ == "__main__":
    main()
