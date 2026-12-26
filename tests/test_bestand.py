"""Filmbestand: einlesen, wiedererkennen, Paare vorschlagen."""
import os
import shutil
from unittest import main, mock

import numpy as np
from hilfe import Fall, ffmpeg, film, SR, write
from dubsync import stock as S, webapp as WA


class Bestand(Fall):
    def setUp(self):
        super().setUp()
        p = mock.patch.dict(os.environ, APPDATA=self.path("app"), HOME=self.path("heim"))
        p.start()
        self.addCleanup(p.stop)
        for name, v in (("SHORT", 60), ("LONGER", 20)):
            q = mock.patch.object(S, name, v)
            q.start()
            self.addCleanup(q.stop)

    def movie(self, folder, name, sound, lang, height=90, tempo=1.0):
        """Kleiner Film mit stehendem Bild. tempo > 1: läuft schneller (PAL)"""
        os.makedirs(self.path(folder), exist_ok=True)
        wav = write(self.path("t.flac"), sound)
        ffmpeg("-f", "lavfi", "-i", f"color=s=160x{height}:r=5", "-i", wav, "-map", "0", "-map", "1", *(["-af", f"asetrate={round(SR * tempo)},aresample={SR}"] if tempo != 1 else []),
               "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "ac3", "-metadata:s:a:0", f"language={lang}", "-t", f"{len(sound) / SR / tempo:.2f}", self.path(folder, name))
        return os.path.realpath(self.path(folder, name))

    def test_paar_ueber_zwei_platten(self):
        en, de = film(5)
        klein = self.movie("a", "Some.Movie.1990.mkv", en, "eng")
        gross = self.movie("a", "Some.Movie.1990.HD.mkv", en, "eng", 720)
        self.movie("a", "Other.Film.1991.mkv", film(6)[0], "eng")
        dub = self.movie("b", "Ein.anderer.Titel.mkv", de, "ger", tempo=S.PAL)
        said = []
        r = S.read([self.path("a"), self.path("b")], lambda f, t: said.append(t), langs=False)
        self.assertEqual(said[-1], "4 von 4 gelesen")
        self.assertTrue(any(gross in t.split("\n")[1:] for t in said))    # was gerade gelesen wird
        self.assertEqual((r["new"], r["kept"], r["bad"]), (4, 0, []))
        p, = S.pairs("de")
        self.assertEqual((p["ref"], p["adj"], p["more"], p["sure"], p["langs"], p["name"]), (gross, dub, [klein], True, ["de", "en"], "Some Movie (1990)"))
        self.assertAlmostEqual(p["tempo"], S.PAL, delta=1e-4)
        self.assertEqual(S.pairs("fr"), [])

        # nichts Neues; verschoben und umbenannt: Messung bleibt, nichts wird neu gelesen
        self.assertEqual(S.read([self.path("a")], langs=False)["kept"], 3)
        os.rename(gross, self.path("a", "Neu.1990.mkv"))
        with mock.patch.object(S, "_read_one", side_effect=AssertionError("neu gelesen")):
            r = S.read([self.path("a")], langs=False)
        self.assertEqual((r["new"], r["kept"], r["gone"]), (0, 3, 1))

        # Festplatte abgezogen: bleibt durchsuchbar, der Vorschlag sagt es
        shutil.move(self.path("b"), self.path("weg"))
        self.assertEqual([x["here"] for x in S.places()], [True, False])
        self.assertFalse(S.search("anderer deutsch")[0]["here"])
        self.assertFalse(S.pairs("de")[0]["here"])
        with self.assertRaisesRegex(ValueError, "nicht angeschlossen"):
            S.read([self.path("b")])
        self.assertEqual(S.forget(self.path("a")), 3)
        self.assertEqual(S.pairs("de"), [])

    def test_schon_fertig(self):
        en, de = film(5)
        self.movie("a", "Film.1990.mkv", en, "eng")
        self.movie("a", "Dub.1990.mkv", de, "ger")
        beide = self.path("a", "Fertig (1990).mkv")
        ffmpeg("-i", self.path("a", "Film.1990.mkv"), "-i", self.path("a", "Dub.1990.mkv"), "-map", "0", "-map", "1:a", "-c", "copy", beide)
        S.read([self.path("a")], langs=False)
        p, = S.pairs("de")                                              # die fertige Datei selbst ist kein Vorschlag
        self.assertEqual((os.path.basename(p["adj"]), p["done"]), ("Dub.1990.mkv", os.path.realpath(beide)))

    def test_disc_ordner_und_ausnahmen(self):
        for p in ("DVD/VIDEO_TS/VTS_01_1.VOB", "Serie.S01E02.mkv", "._Film.mkv", "x_tmp/a.txt", "Film.mkv"):
            os.makedirs(os.path.dirname(self.path("o", p)), exist_ok=True)
            with open(self.path("o", p), "wb") as f:
                f.write(b"x")
        self.assertEqual([os.path.basename(p) for p in S.find(self.path("o"))], ["DVD", "Film.mkv", "Serie.S01E02.mkv"])
        r = S.read([self.path("o")], langs=False)                       # alles unlesbar: gemeldet, nicht abgebrochen
        self.assertEqual((r["new"], len(r["bad"])), (3, 3))
        self.assertEqual(S.pairs("de"), [])

    def test_folgen_einer_serie(self):
        """Folgen sind gleich lang und heißen gleich: Nur dieselbe Folge wird verglichen."""
        for k in (5, 6):
            en, de = film(k)
            self.movie("a", f"Show.S01E0{k}.1080p.mkv", en, "eng")
            self.movie("b", f"Die.Show.1x0{k}.mkv", de, "ger")
        S.read([self.path("a"), self.path("b")], langs=False)
        with mock.patch.object(S, "_compare", wraps=S._compare) as c:
            ps = S.pairs("de")
        self.assertEqual({(os.path.basename(p["ref"]), os.path.basename(p["adj"])) for p in ps}, {("Show.S01E05.1080p.mkv", "Die.Show.1x05.mkv"), ("Show.S01E06.1080p.mkv", "Die.Show.1x06.mkv")})
        self.assertEqual(c.call_count, 2)

    def test_fassungen_vergleichen(self):
        """Die längere Fassung hat das schlechtere Bild, eine Datei ist abgeschnitten."""
        en, de = film(5)
        scharf = self.movie("a", "Film.1990.1080p.mkv", en[:120 * SR], "eng", 720)
        lang = self.movie("a", "Film.1990.VHS.mkv", de, "ger")
        self.movie("a", "Anderer.1991.mkv", film(6)[0], "eng")
        kaputt = self.movie("b", "Film.1990.defekt.mkv", en, "eng")
        os.truncate(kaputt, os.path.getsize(kaputt) // 2)
        shutil.copy2(scharf, self.path("b", "Kopie (1990).mkv"))
        r = S.read([self.path("a"), self.path("b")], langs=False)
        self.assertEqual([n for n, w in r["bad"] if w.startswith(S.DAMAGED)], ["Film.1990.defekt.mkv"])
        g, = S.versions()
        by = {x["path"]: x for x in g["films"]}
        self.assertEqual(set(by), {scharf, lang, kaputt} if scharf in by else {os.path.realpath(self.path("b", "Kopie (1990).mkv")), lang, kaputt})
        self.assertIn("bestes Bild", next(x for p, x in by.items() if p not in (lang, kaputt))["best"])
        self.assertTrue(by[lang]["best"][0].startswith("am längsten"))
        self.assertTrue(any("Lange Fassung" in t for t in g["tips"]))
        self.assertTrue(any("defekt" in t and "Besser" in t for t in g["tips"]))
        self.assertIn("Dieselbe Datei noch einmal", S.tell_versions(g))
        self.assertEqual(S.versions(), [g])                             # beim zweiten Mal aus dem Gedächtnis

    def test_neues_und_nachtlauf(self):
        en, de = film(5)
        self.movie("a", "Film.1990.mkv", en, "eng")
        self.assertFalse(S.add(self.path("a", "Film.1990.mkv")))        # ohne Bestand passiert nichts
        S.read([self.path("a")], langs=False)
        self.assertEqual(S.news("de"), [])
        self.movie("a", "Dub.1990.mkv", de, "ger")
        p, = S.news("de")
        self.assertEqual(S.news("de"), [])                              # nur einmal gemeldet

        def work(x, out):
            if x["name"] == "kaputt":
                raise RuntimeError("geht nicht")
            f = os.path.join(out, "Fertig (1990).mkv")
            ffmpeg("-i", x["ref"], "-i", x["adj"], "-map", "0", "-map", "1:a", "-c", "copy", f)
            return dict(output=f, grade=dict(total=91), why="Alles in Ordnung")
        os.makedirs(self.path("fertig"))
        u = S.night([p, dict(p, name="kaputt"), dict(p, sure=False), dict(p, done="x")], self.path("fertig"), work, spare=0, say=lambda t: None)
        with open(u, encoding="utf-8") as f:
            page = f.read()
        self.assertIn("1 von 2 Filmen fertig", page)
        self.assertIn(">91<", page)
        self.assertIn("geht nicht", page)
        self.assertTrue(S.add(self.path("fertig", "Fertig (1990).mkv")))
        self.assertTrue(S.pairs("de")[0]["done"])
        u = S.night([p], self.path("fertig"), work, spare=1e18, say=lambda t: None)
        with open(u, encoding="utf-8") as f:
            self.assertIn("Speicherplatz wird knapp", f.read())

    def test_titel_aus_den_imdb_listen(self):
        """Zwei Dateien mit ganz verschiedenen Namen sind laut Liste derselbe Film."""
        import gzip
        from dubsync import imdb
        os.makedirs(self.path("imdb"))

        def tsv(name, head, rows):
            with gzip.open(self.path("imdb", name), "wt", encoding="utf-8") as f:
                f.write("\n".join("\t".join(r) for r in [head, *rows]) + "\n")
        N = "\\N"
        with self.assertRaisesRegex(ValueError, "title.basics.tsv.gz"):
            imdb.load(self.path("imdb"))
        tsv("title.basics.tsv.gz", ["tconst", "titleType", "primaryTitle", "originalTitle", "isAdult", "startYear", "endYear", "runtimeMinutes", "genres"],
            [["tt1", "movie", "The Apostate", "Michael Angel", "0", "1998", N, "94", "Thriller"], ["tt2", "tvEpisode", "The Apostate", "The Apostate", "0", "2001", N, "45", "Drama"],
             ["tt3", "movie", "Apostate", "Apostate", "0", "2015", N, "80", "Horror"]])
        tsv("title.akas.tsv.gz", ["titleId", "ordering", "title", "region", "language", "types", "attributes", "isOriginalTitle"],
            [["tt1", "1", "Im Namen des Mörders", "DE", N, "imdbDisplay", N, "0"], ["tt1", "2", "Az aposztata", "HU", N, "imdbDisplay", N, "0"]])
        self.assertIsNone(imdb.lookup("The Apostate", "1998"))
        self.assertEqual(imdb.load(self.path("imdb")), 2)
        self.assertEqual(imdb.lookup("The Apostate", "2000", 94 * 60)["id"], "tt1")
        self.assertEqual(imdb.lookup("Michael Angel - Im Namen des Mörders", "1998")["id"], "tt1")
        self.assertEqual(imdb.lookup("im namen des moerders", "")["de"], "Im Namen des Mörders")
        self.assertIsNone(imdb.lookup("Ganz anderer Film", "1998"))
        en, de = film(5)
        self.movie("a", "The.Apostate.2000.mkv", en, "eng")
        self.movie("b", "Im.Namen.des.Mörders.1998.mkv", de, "ger")
        S.read([self.path("a"), self.path("b")], langs=False)
        with mock.patch.object(imdb, "TIME", 1.0):
            p, = S.pairs("de")
        self.assertEqual(p["name"], "The Apostate (1998)")
        self.assertIn("Im Namen des Mörders", p["also"])

    def test_fremde_filme(self):
        a, b = (np.round(np.random.default_rng(k).standard_normal((30000, 8)) * 20).astype(np.int8) for k in (1, 2))
        self.assertLess(S.compare(a, b)[0], S.MAYBE)
        self.assertGreater(S.compare(a, a[500:])[0], 40)

    def test_browser_meldet_statt_abzustuerzen(self):
        with self.assertRaises(WA.Problem):
            WA._told(S.forget, "/gibt/es/nicht")


if __name__ == "__main__":
    main()
