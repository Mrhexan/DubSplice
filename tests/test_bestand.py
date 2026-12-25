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
        q = mock.patch.object(S, "SHORT", 60)
        q.start()
        self.addCleanup(q.stop)

    def movie(self, folder, name, sound, lang, height=90, tempo=1.0):
        """Kleiner Film mit stehendem Bild. tempo > 1: läuft schneller (PAL)"""
        os.makedirs(self.path(folder), exist_ok=True)
        wav = write(self.path("t.flac"), sound)
        ffmpeg("-f", "lavfi", "-i", f"color=s=160x{height}:r=5", "-i", wav, "-map", "0", "-map", "1", *(["-af", f"asetrate={round(SR * tempo)},aresample={SR}"] if tempo != 1 else []),
               "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "ac3", "-metadata:s:a:0", f"language={lang}", "-shortest", self.path(folder, name))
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
        self.assertEqual([os.path.basename(p) for p in S.find(self.path("o"))], ["DVD", "Film.mkv"])
        r = S.read([self.path("o")], langs=False)                       # beides unlesbar: gemeldet, nicht abgebrochen
        self.assertEqual((r["new"], len(r["bad"])), (2, 2))
        self.assertEqual(S.pairs("de"), [])

    def test_fremde_filme(self):
        a, b = (np.round(np.random.default_rng(k).standard_normal((30000, 8)) * 20).astype(np.int8) for k in (1, 2))
        self.assertLess(S.compare(a, b)[0], S.MAYBE)
        self.assertGreater(S.compare(a, a[500:])[0], 40)

    def test_browser_meldet_statt_abzustuerzen(self):
        with self.assertRaises(WA.Problem):
            WA._told(S.forget, "/gibt/es/nicht")


if __name__ == "__main__":
    main()
