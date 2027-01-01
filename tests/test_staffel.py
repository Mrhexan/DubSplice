"""Ganze Staffel: Folgen am Ton zuordnen, von der Scheibe auslesen, einreihen."""
import os
from unittest import main, mock

import numpy as np

from hilfe import Fall, film, write
from dubsplice import dvd as D, ff, series as S


class Zuordnen(Fall):
    def test_deutlichstes_paar_zuerst(self):
        M = np.array([[3, 57, 2], [50, 3, 0], [0, 2, 9]])
        self.assertEqual(sorted(S.assign(M)), [(0, 1, True), (1, 0, True), (2, 2, True)])

    def test_gleicher_vorspann_genuegt_nicht(self):
        """In jeder Folge läuft dieselbe Titelmusik. Ein paar Treffer überall sind kein Beweis"""
        self.assertEqual(S.assign(np.full((2, 2), 3)), [])
        self.assertEqual([s for *_, s in S.assign(np.array([[6, 5], [5, 6]]))], [False, False])

    def test_leer(self):
        self.assertEqual(S.assign(np.zeros((0, 3), int)), [])

    def test_folgen_der_referenz(self):
        """Zwei Ordner, jede Folge einmal, was DubSplice schrieb oder nur ein Ausschnitt ist, zählt nicht"""
        for p in ("a/x.S01E02.mkv", "a/x.S01E10.mkv", "b/x.S01E02.mkv", "b/x.1x01.avi", "b/Extras.mkv", "b/sample.S01E05.mkv", "b/Folgen/S01E07.mkv"):
            os.makedirs(os.path.dirname(self.path(p)), exist_ok=True)
            with open(self.path(p), "w") as f:
                f.write("x")
        self.assertEqual([(x["key"], os.path.relpath(x["path"], self.dir).replace(os.sep, "/")) for x in S.episodes([self.path("a"), self.path("b")])],
                         [((1, 1), "b/x.1x01.avi"), ((1, 2), "a/x.S01E02.mkv"), ((1, 10), "a/x.S01E10.mkv")])

    def test_scheiben_der_reihe_nach(self):
        with mock.patch.object(D, "is_dvd", lambda p: os.path.basename(p).startswith("DVD")):
            for n in (10, 2, 1):
                os.makedirs(self.path("S", f"DVD{n}"))
            self.assertEqual([os.path.basename(p) for p in S.discs(self.path("S"))], ["DVD1", "DVD2", "DVD10"])

    def test_nur_was_so_lang_ist_wie_eine_folge(self):
        refs = [dict(dur=2673.0)]
        self.assertTrue(S._fits(2564, refs))                # PAL
        self.assertTrue(S._fits(2673, refs))
        self.assertFalse(S._fits(600, refs) or S._fits(15400, refs))


class AnEchtemTon(Fall):
    def setUp(self):
        super().setUp()
        self.refs, self.dubs = self.path("ref"), self.path("dub")
        os.makedirs(self.refs)
        os.makedirs(self.dubs)
        for n, name in ((1, "zwei"), (2, "eins"), (3, "drei")):                 # die Namen verraten nichts
            a, b = film(n)
            write(os.path.join(self.refs, f"Serie S01E{n:02d}.mkv"), a, "-c:a", "flac")
            write(os.path.join(self.dubs, name + ".mkv"), b, "-c:a", "flac")

    def test_dateien_ohne_nummer(self):
        said = []
        r = S.plan(self.dubs, [self.refs], say=lambda f, t="": said.append(f))
        self.assertEqual([(x["code"], x["name"], x["title"]) for x in r["rows"]], [("S01E01", "zwei.mkv", None), ("S01E02", "eins.mkv", None), ("S01E03", "drei.mkv", None)])
        self.assertEqual((r["left"], r["missing"]), ([], []))
        self.assertTrue(said == sorted(said) and said[-1] <= 1)
        got = S.read(self.dubs, r["rows"], self.path("ziel"))
        self.assertEqual([os.path.basename(p["adj"]) for p in got["pairs"]], ["zwei.mkv", "eins.mkv", "drei.mkv"])
        self.assertFalse(os.path.exists(os.path.join(self.dubs, S.SUB)))        # Dateien brauchen kein Auslesen

    def test_was_fehlt_wird_genannt(self):
        os.remove(os.path.join(self.dubs, "eins.mkv"))
        r = S.plan(self.dubs, [self.refs])
        self.assertEqual((len(r["rows"]), r["missing"]), (2, ["S01E02"]))

    def test_vertauschte_ordner(self):
        """DVDs im Feld der Referenz: DubSplice dreht es um, statt einen Fehler zu melden"""
        r = S.plan(self.refs, [self.dubs])
        self.assertEqual((r["swapped"], r["folder"], r["refs"], len(r["rows"])), (True, self.dubs, [self.refs], 3))
        self.assertTrue(r["rows"][0]["ref"].startswith(self.refs))

    def test_falsche_ordner(self):
        for a, b in (("", [self.refs]), (self.dubs, []), (self.dubs, [self.dubs]), (self.path("leer"), [self.refs])):
            with self.assertRaises(S.SeriesError):
                S.plan(a, b)


class Auslesen(Fall):
    def rows(self, n=3):
        return [dict(code=f"S01E{k:02d}", ref=f"/r{k}.mkv", path=self.path("DVD1"), title=k) for k in range(1, n + 1)]

    def lesen(self, convert, free=1e12):
        with mock.patch.object(S, "_bytes", lambda x: 1000), mock.patch.object(D, "convert", convert), mock.patch("shutil.disk_usage", lambda p: mock.Mock(free=free)):
            return S.read(self.dir, self.rows(), self.dir)

    def test_nummer_steht_im_namen(self):
        r = self.lesen(lambda p, log, say, out, title: out)
        self.assertEqual([os.path.basename(x["adj"]) for x in r["pairs"]][0], "S01E01 (DVD1, Titel 1).mkv")
        from dubsplice.season import episode_key
        self.assertEqual(episode_key(r["pairs"][1]["adj"]), (1, 2))             # so lernt jede Folge von der vorigen

    def test_eine_kaputte_haelt_nicht_auf(self):
        def convert(p, log, say, out, title):
            if title == 2:
                raise D.DvdError("beschädigt")
            return out
        r = self.lesen(convert)
        self.assertEqual((len(r["pairs"]), r["bad"], r["stopped"]), (2, ["S01E02: beschädigt"], False))

    def test_abbrechen_behaelt_fertige(self):
        def convert(p, log, say, out, title):
            if title == 2:
                raise ff.Cancelled()
            return out
        r = self.lesen(convert)
        self.assertEqual((len(r["pairs"]), r["stopped"]), (1, True))

    def test_zu_wenig_platz(self):
        with self.assertRaises(S.SeriesError):
            self.lesen(lambda *a: "", free=2000)


class Benennen(Fall):
    def rows(self, *names):
        return [dict(code=f"S01E{k:02d}", ref=self.path(n)) for k, n in enumerate(names, 1)]

    def serie(self):
        from dubsplice import namesearch as N
        c = N.Candidate("TVmaze", "Timber Tales", 1998, "tv", 7, {}, "", {})
        c.episodes = [N.Episode("S", 1, 1, "Anfang"), N.Episode("S", 1, 2, "Mitte")]
        return c

    def test_name_und_ordner(self):
        from dubsplice import seriesname as SN
        rows = self.rows("timber.tales.s01e01.mkv", "timber.tales.s01e02.mkv", "timber.tales.s01e03.mkv")
        with mock.patch.object(SN, "find", lambda *a: (self.serie(), "")):
            self.assertEqual(S.named(rows), [])
        self.assertEqual([x.get("name_new") for x in rows], ["Timber Tales - S01E01 - Anfang", "Timber Tales - S01E02 - Mitte", None])       # die dritte kennt die Liste nicht
        for top, want in (("Ziel", ("Ziel", "Timber Tales (1998)", "Season 01")), ("Timber Tales (1998)", ("Timber Tales (1998)", "Season 01"))):
            os.makedirs(self.path(top), exist_ok=True)
            self.assertEqual(S.home(rows[0], self.path(top)), self.path(*want))
            self.assertTrue(os.path.isdir(self.path(*want)))

    def test_serie_unbekannt(self):
        from dubsplice import seriesname as SN
        rows = self.rows("timber.tales.s01e01.mkv")
        with mock.patch.object(SN, "find", lambda *a: (None, "keine Serie gefunden")):
            self.assertEqual(len(S.named(rows)), 1)
        self.assertNotIn("name_new", rows[0])

    def test_auftrag_bekommt_namen_und_ordner(self):
        import dataclasses
        from dubsplice import webapp as WA
        job, got = WA.Job(en_path="/r.mkv", en_track=0, de_path="/a.mkv", de_track=0, out_dir="/alt", out_name=""), []
        with mock.patch.object(WA, "auto_job", lambda r, a, out, s: dataclasses.replace(job, out_dir=out)), mock.patch.object(WA.Queue, "add", lambda me, d, job=None: got.append((job.out_dir, job.out_name))):
            WA.Queue().pairs_add([dict(ref="/r.mkv", adj="/a.mkv", season=True, name="Serie - S01E01 - Anfang", out="/neu"), dict(ref="/r.mkv", adj="/a.mkv", season=True)], "/ziel", {})
        self.assertEqual(got, [("/neu", "Serie - S01E01 - Anfang"), ("/ziel", "r.DE-angepasst")])


class ImProgramm(Fall):
    def test_erst_zuordnen(self):
        from dubsplice.webapp import Problem, Queue
        q = Queue()
        with self.assertRaises(Problem):
            q.season_start(dict(what="read", codes=["S01E01"]))
        q.season = (self.dir, [dict(code="S01E01")])
        for more in (dict(out=""), dict(out=self.dir, codes=[])):
            with self.assertRaises(Problem):
                q.season_start(dict(what="read", **more))


if __name__ == "__main__":
    main()
