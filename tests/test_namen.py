"""Kürzel im Dateinamen: Film finden, sauber benennen, Originaldatei auf Wunsch umbenennen und zurücknehmen."""
import gzip
import os
from unittest import main, mock

from hilfe import Fall, ffmpeg
from dubsync import imdb as IM, jobs as J, namesearch as N, store as ST, tidyname as TN, titles as TT, webapp as WA

NONE = "\\N"


class Namen(Fall):
    def setUp(self):
        super().setUp()
        p = mock.patch.dict(os.environ, APPDATA=self.path("daten"))
        p.start()
        self.addCleanup(p.stop)

    def file(self, name, size=10):
        with open(self.path(name), "wb") as f:
            f.write(b"x" * size)
        return self.path(name)

    def lists(self):
        def tsv(name, head, rows):
            with gzip.open(self.path(name), "wt", encoding="utf-8") as f:
                f.write("\n".join("\t".join(r) for r in [head, *rows]) + "\n")
        film = lambda i, t, y, m: [i, "movie", t, t, "0", str(y), NONE, str(m), "Action"]
        tsv("title.basics.tsv.gz", ["tconst", "titleType", "primaryTitle", "originalTitle", "isAdult", "startYear", "endYear", "runtimeMinutes", "genres"],
            [film("tt1", "Timber Valley War", 1989, 98), film("tt2", "Timber Tales", 1989, 98), film("tt3", "Wanted", 1989, 60), film("tt4", "Timber Valley War", 2015, 98)])
        tsv("title.akas.tsv.gz", ["titleId", "ordering", "title", "region", "language", "types", "attributes", "isOriginalTitle"],
            [["tt1", "1", "Die Wolfsjäger", "DE", NONE, "imdbDisplay", NONE, "0"]])

    def test_kuerzel(self):
        self.assertEqual(N.code_name("Di89Wo.avi"), (["Di"], 1989, ["Wo"]))
        self.assertEqual(N.code_name("Lif-UndeGra93.1993.576p.mkv")[1], 1993)
        for x in ("Area51.mkv", "Se7en.mkv", "Apollo13.avi", "Blade Runner 2049.mkv", "THX1138.avi", "Fargo.S01E02.mkv", "Super8.mkv", ""):
            self.assertIsNone(N.code_name(x), x)
        p = TT.guess("/x/Blade Runner 2049.mkv")                        # ein Jahr in der Zukunft gehört zum Titel
        self.assertEqual((p["title"], p["year"]), ("Blade Runner 2049", None))
        self.assertEqual(J.default_name("/x/timber valley", "de", "/y/Di89Wo.avi"), "Timber Valley (1989).DE-angepasst")

    def test_imdb_liste_zuerst(self):
        self.lists()
        self.assertEqual(IM.load(self.path("")), 4)
        secs = 97.4 * 60
        with mock.patch.object(TT, "search", side_effect=AssertionError("fragt das Internet")):
            self.assertEqual(TT.best("/x/timber valley", "/y/Di89Wo.avi", secs).ids["IMDB"], "tt1")            # Anfang des Titels und das Jahr aus dem Kürzel
            self.assertEqual(TT.best("/x/Di89Wo.avi", "", secs / 1.0427).title, "Die Wolfsjäger")       # nur das Kürzel, PAL-Tempo
        self.assertEqual({c.ids["IMDB"] for c in TT.offline("/x/timber", "", None)}, {"tt1", "tt4", "tt2"})

    def test_wikidata_wenn_keine_liste_da_ist(self):
        say = {"wbsearchentities": dict(search=[dict(id="Q1"), dict(id="Q2")]), "wbgetentities": dict(entities={
            "Q1": dict(labels=dict(en=dict(value="Timber Valley War")), claims=dict(P31=[dict(mainsnak=dict(datavalue=dict(value=dict(id="Q11424"))))], P345=[dict(mainsnak=dict(datavalue=dict(value="tt1")))],
                       P577=[dict(mainsnak=dict(datavalue=dict(value=dict(time="+1989-01-01T00:00:00Z"))))], P2047=[dict(mainsnak=dict(datavalue=dict(value=dict(amount="+98", unit="http://www.wikidata.org/entity/Q7727"))))])),
            "Q2": dict(labels=dict(en=dict(value="Timber Valley")), claims=dict(P31=[dict(mainsnak=dict(datavalue=dict(value=dict(id="Q47168"))))]))})}
        with mock.patch.object(N, "_get_json", lambda url, headers=None: say[url.split("action=")[1].split("&")[0]]), mock.patch.object(N, "wiki_search", return_value=[]):
            c = TT.best("/x/timber valley", "/y/Di89Wo.avi", 97.4 * 60)
            self.assertEqual((c.title, c.year, c.ids["IMDB"], c.source), ("Timber Valley War", 1989, "tt1", "Wikidata"))
            self.assertIsNone(TT.best("/x/timber valley", "/y/Di89Wo.avi", 60 * 60))            # Laufzeit passt nicht
            self.assertIsNone(TT.best("/x/timber valley", "/y/Di75Wo.avi", 97.4 * 60))          # Jahr passt nicht
            self.assertEqual(TT.best("/x/Timber Valley War (1989).mkv", "", 80 * 60).year, 1989)     # gekürzt, aber genau dieser Titel und dieses Jahr
            self.assertIsNone(TT.best("/x/Di89Wo.avi", "", 97.4 * 60))                           # nur ein Kürzel: nicht raten

    def test_umbenennen_und_zurueck(self):
        a = self.file("Di89Wo.avi", 20)
        self.file("Di89Wo.srt"), self.file("Di89Wob.avi")
        new = TN.proposal(a, "Timber Valley War", 1989, "de", tech=False, dots=False)
        self.assertEqual(new, "Timber Valley War (1989) GERMAN.avi")
        with self.assertRaisesRegex(TN.NameError_, "benutzt"):
            TN.rename(a, new, busy=[a])
        for bad in ("../x.avi", "a:b.avi", "", ".avi"):
            with self.assertRaises(TN.NameError_, msg=bad):
                TN.rename(a, bad)
        b = TN.rename(a, new, film=dict(id="tt1", title="Timber Valley War", year=1989))
        self.assertEqual(sorted(x for x in os.listdir(self.dir) if x != "daten"), ["Di89Wob.avi", new, new[:-4] + ".srt"])
        self.assertEqual(TN.film_of(b, 20)["id"], "tt1")
        self.assertIsNone(TN.film_of(b, 21))
        self.assertEqual(ST.job_from(dict(en_path="x", en_track=0, de_track=0, out_dir=self.dir, de_path=a)).de_path, b)                   # Projekte kennen noch den alten Namen
        self.assertEqual(TN.undo(b), a)
        self.assertEqual(sorted(x for x in os.listdir(self.dir) if x != "daten"), ["Di89Wo.avi", "Di89Wo.srt", "Di89Wob.avi"])
        self.file(new)
        with self.assertRaisesRegex(TN.NameError_, "schon eine Datei"):
            TN.rename(a, new)
        os.makedirs(self.path("VIDEO_TS"))
        self.assertFalse(TN.can(self.file("VIDEO_TS/VTS_01_1.VOB")))

    def test_technische_angaben(self):
        """Gemessen an der Datei, die Quelle aus dem alten Namen. Der neue Name lässt sich wieder richtig lesen."""
        p = self.path("Di89Wo.1989.WEB-DL.1080p.mkv")                    # 1080p im Namen stimmt nicht
        ffmpeg("-f", "lavfi", "-i", "color=s=720x576:r=25:d=1", "-f", "lavfi", "-i", "sine=d=1", "-ac", "2", "-c:v", "libx264", "-c:a", "ac3", p)
        self.assertTrue(TN.proposal(p, "Timber Valley War", 1989, "de", dots=False).startswith("Timber Valley War (1989) GERMAN"))
        new = TN.proposal(p, "Timber Valley War", 1989, "de")
        self.assertNotIn(" ", new)
        for x in ("Timber.Valley.War.1989.", "GERMAN", "576p", "WEB-DL", "DD2.0", "H.264"):
            self.assertIn(x, new)
        self.assertNotIn("1080p", new)
        back = N.parse_release(new)
        self.assertEqual((back["title"], back["year"]), ("Timber Valley War", 1989))
        self.assertTrue(TN.rename(p, new).endswith(new))

    def test_ganzer_ordner(self):
        """Eindeutiges wird vorgeschlagen, gleiche neue Namen und Unbekanntes nicht. Ein Knopf nimmt alles zurück."""
        self.lists()
        IM.load(self.path(""))
        os.makedirs(self.path("filme", "unter"))
        os.makedirs(self.path("filme", "VIDEO_TS"))
        clip = ("-f", "lavfi", "-i", "color=s=64x64:r=5:d=1", "-c:v", "libx264")
        old = ["timber valley 1989.mkv", "unter/timber valley war 1989 a.mkv", "unter/Timber.Valley.War.1989.b.mkv", "Urlaub.mkv", "Fargo.S01E02.mkv", "Wanted.1989.576p.H.264.mkv"]
        for n in old:
            ffmpeg(*clip, self.path("filme", n))
        self.file("filme/VIDEO_TS/x.mkv"), self.file("filme/notiz.txt")
        with mock.patch.object(IM, "TIME", 1e9), mock.patch.object(TT, "_fits", lambda c, text, year, secs: bool(year) and c.year == year and IM.norm(c.extra["orig"]).startswith(IM.norm(text)[:6])), \
                mock.patch.object(TT, "search", side_effect=AssertionError("fragt das Internet")):
            xs = {x["old"]: x for x in TN.scan(self.path("filme"), tech=False, online=False)}
        self.assertEqual(set(xs) & {"x.mkv", "notiz.txt"}, set())
        self.assertEqual(xs["timber valley 1989.mkv"]["film"]["id"], "tt1")
        self.assertEqual((xs["Urlaub.mkv"]["new"], xs["Fargo.S01E02.mkv"]["new"]), ("", ""))
        self.assertIn("denselben Namen", xs["Timber.Valley.War.1989.b.mkv"]["why"])
        q = WA.Queue()
        q.tidy = {x["path"]: x for x in xs.values()}
        with self.assertRaises(WA.Problem):
            q.tidy_do(dict(files=[dict(path="/etc/hosts", new="x.mkv")]))              # nur, was vorgeschlagen war
        a, b = xs["timber valley 1989.mkv"], xs["Wanted.1989.576p.H.264.mkv"]
        r = q.tidy_do(dict(files=[dict(path=x["path"], new=x["new"]) for x in (a, b)]))
        self.assertEqual((len(r["done"]), r["failed"]), (2, []))
        self.assertFalse(os.path.exists(a["path"]))
        self.assertEqual(q.tidy_do(dict(undo=r["batch"])), dict(done=2, failed=[]))
        self.assertTrue(os.path.exists(a["path"]) and os.path.exists(b["path"]))

    def test_liste_laden(self):
        """Laden, einlesen, die großen Dateien wieder löschen. Im Browser erst nach dem Einschalten, dann einmal im Monat."""
        from dubsync import download as DL
        self.lists()

        def fetch(url, dest, progress=None, **k):
            os.replace(self.path(os.path.basename(url)), dest)
            progress(1, 1, None, None)
        with mock.patch.object(DL, "fetch", fetch):
            self.assertEqual(IM.update(), 4)
        self.assertTrue(IM.state()["ready"])
        self.assertFalse(os.path.exists(os.path.join(os.path.dirname(IM._path()), "imdb_laden")))
        q = WA.Queue()
        with mock.patch.object(q, "imdb_start") as go:
            now = IM.state()["time"]
            self.assertFalse(q.imdb_due(now + 90 * 86400))              # nicht eingeschaltet
            q.set_titles(dict(what="imdb", on=True))
            self.assertFalse(q.imdb_due(now + 86400))
            self.assertTrue(q.imdb_due(now + 31 * 86400))
            self.assertFalse(q.imdb_due(now + 31 * 86400 + 60))         # ein Versuch am Tag
            self.assertEqual(go.call_count, 1)

    def test_browser_schlaegt_nur_auf_wunsch_nach(self):
        q = WA.Queue()
        ask = dict(en_path="/x/timber valley.mkv", de_path="/y/Di89Wo.avi")
        with mock.patch.object(TT, "best", side_effect=AssertionError("ungefragt")):
            self.assertEqual(q.name_auto(ask), dict(code="Di89Wo.avi"))
            self.assertEqual(q.name_auto(dict(en_path="/x/Ein Film.mkv", de_path="/y/Der Film.avi")), dict(code=None))


if __name__ == "__main__":
    main()
