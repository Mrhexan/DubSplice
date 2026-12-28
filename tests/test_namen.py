"""Kürzel im Dateinamen: Film finden, sauber benennen, Originaldatei auf Wunsch umbenennen und zurücknehmen."""
import gzip
import json
import os
from unittest import main, mock

from hilfe import Fall, ffmpeg
from dubsplice import imdb as IM, jobs as J, namesearch as N, store as ST, tidyname as TN, titles as TT, webapp as WA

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

    def test_nfo_neben_dem_film(self):
        """IMDb-Nummer, Titel und Jahr aus der .nfo. Nur wenn klar ist, dass sie zu diesem Film gehört"""
        from dubsplice import nfo as NF
        with open(self.path("eins.nfo"), "w", encoding="utf-8") as f:
            f.write("<?xml version='1.0'?><movie><title>Timber &amp; Tal</title><year>1989</year><uniqueid type='tmdb'>5</uniqueid><uniqueid type='imdb'>tt0000011</uniqueid></movie>\nhttps://www.imdb.com/title/tt0000099/")
        film = self.file("eins.mkv")
        self.assertEqual(NF.of(film), dict(id="tt0000011", title="Timber & Tal", year=1989))
        c = TT.best(film, "", None, online=False)                       # ohne IMDb-Listen genügt, was in der Datei steht
        self.assertEqual((c.title, c.year, c.ids["IMDB"]), ("Timber & Tal", 1989, "tt0000011"))
        with mock.patch.object(IM, "by_id", return_value=dict(id="tt0000011", title="Timber", de="Holz", orig="Timber", year=1989, mins=98)):
            self.assertEqual(TT.best(film, "", 97 * 60, online=False).title, "Holz")
            self.assertNotEqual(getattr(TT.best(film, "", 20 * 60, online=False), "title", None), "Holz")      # falsche Laufzeit
        zwei = self.file("zwei.mkv")
        self.assertEqual(NF.of(zwei)["id"], "")                         # gehört zum anderen Film
        for text, want in (("Link: http://imdb.com/title/tt0000012/ Gruß", "tt0000012"), ("tt0000012 und tt0000013", ""), ("<episodedetails><uniqueid type='imdb'>tt0000014</uniqueid></episodedetails>", ""), ("<movie><title>kaputt</movie> tt0000015", "tt0000015")):
            with open(self.path("zwei.nfo"), "w", encoding="cp1252") as f:
                f.write(text)
            self.assertEqual(NF.of(zwei)["id"], want, text)

    def test_vorsatz_vor_dem_titel(self):
        """„uncut“ und „CUT“ vor dem Titel stören nicht, „Uncut Gems“ bleibt trotzdem „Uncut Gems“"""
        both = TT.tries("/x/uncut A.Killer.Within.2004.1080p.WEB.H264-X.mkv", "/y/CUT Der Mann in dir (2004) WS 720p.mkv")
        self.assertLessEqual({("A Killer Within", 2004), ("Der Mann in dir", 2004)}, set(both))
        self.assertEqual(TT.tries("/x/Uncut Gems (2019).mkv")[0], ("Uncut Gems", 2019))
        self.assertEqual(TT.clean("/x/Uncut Gems (2019).mkv"), ("Uncut Gems", 2019))
        c = N.Candidate("TMDB", "A Killer Within", 2004, "movie", 1, {"IMDB": "tt7"}, "", dict(mins=95))
        asked = []
        with mock.patch.object(TT, "offline", return_value=[]), mock.patch.object(TT, "search", side_effect=lambda t, *k: (asked.append(t), ([c] if t == "A Killer Within" else [], []))[1]):
            self.assertIs(TT.best("/x/uncut A.Killer.Within.2004.1080p.WEB.H264-X.mkv", "", 95 * 60), c)
        self.assertEqual(asked, ["uncut A Killer Within", "A Killer Within"])

    def test_sauberer_titel(self):
        """Titel und Jahr aus dem, was Dateien wirklich heißen. Hilft der Dateiname nicht, dann der Ordner"""
        for name, want in (("Das Tal.rec", ("Das Tal", None)), ("Timber Valley (Made in Italy) (Verleih).mkv", ("Timber Valley", None)), ("Timber Valley [ENGLISH.mkv", ("Timber Valley", None)), ("Ein Mann im Tal VHS2DVD.mkv", ("Ein Mann im Tal", None)),
                           ("Timber.Valley.1989.German.DL.1080p.BluRay.x264-GRP.mkv", ("Timber Valley", 1989)), ("Timber Valley (1989) neu.mkv", ("Timber Valley", 1989)), ("Il Tale 1080p [0B78146D].mkv", ("Il Tale", None)), ("Blade Runner 2049.mkv", ("Blade Runner 2049", None)),
                           ("Das Tal_USA 1991.vhsrip.x.mkv", ("Das Tal", 1991)), ("Das Tal der Wölfe_F-BRD 1980.vhsrip.x.mkv", ("Das Tal der Wölfe", 1980)), ("Made in USA (1987).mkv", ("Made in USA", 1987))):
            self.assertEqual(TT.clean("/gibt/es/nicht/" + name), want, name)
        d = self.path("Timber Valley (1989)")
        os.makedirs(d)
        with open(os.path.join(d, "Di89Wo.avi"), "wb") as f:
            f.write(b"x")
        self.assertEqual(TT.clean(os.path.join(d, "Di89Wo.avi")), ("Timber Valley", 1989))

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

    def test_projekt_findet_verschobene_quelle(self):
        """„Projekt öffnen“ und „Stelle korrigieren“ gehen auch, wenn eine Quelle umbenannt und danach in einen Ordner gelegt wurde"""
        import json
        en, de, to = self.file("a.mkv"), self.file("b.mkv"), self.path("Quellen")
        os.makedirs(to)
        with open(self.path("x.dubsplice.json"), "w", encoding="utf-8") as f:
            json.dump(dict(job=dict(en_path=en, de_path=de), segs=[1]), f)
        now = TN.move(TN.rename(de, "Der Film.mkv"), to)
        self.assertEqual(WA.project(self.path("x.dubsplice.json"))["de_path"], now)
        os.remove(now)
        with self.assertRaisesRegex(WA.Problem, "liegt nicht mehr"):
            WA.project(self.path("x.dubsplice.json"))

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

    def test_angaben_einzeln_waehlen(self):
        """Jede Angabe lässt sich abwählen, der Gruppenname vom Ende des alten Namens auf Wunsch behalten"""
        p = self.path("Timber.Valley.1989.Uncut.German.720p.BluRay.x264-GRP.mkv")
        ffmpeg("-f", "lavfi", "-i", "color=s=720x576:r=25:d=1", "-f", "lavfi", "-i", "sine=d=1", "-ac", "2", "-c:v", "libx264", "-c:a", "ac3", p)
        name = lambda x, **k: TN.proposal(p, "Timber Valley War", 1989, "de", parts=TN.check_parts(x), **k)
        self.assertNotIn("GRP", TN.proposal(p, "Timber Valley War", 1989, "de"))
        full = name(TN.PARTS)
        self.assertTrue(full.endswith("-GRP.mkv"), full)
        self.assertEqual(N.parse_release(full)["group"], "GRP")
        self.assertEqual(name([]), "Timber.Valley.War.1989.mkv")
        self.assertEqual(name("group"), "Timber.Valley.War.1989-GRP.mkv")
        self.assertEqual(name("language, resolution"), "Timber.Valley.War.1989.GERMAN.576p.mkv")
        self.assertTrue(name("group", minutes=98).endswith("98min-GRP.mkv"))
        self.assertEqual(name(None, template="{title} [{group}]"), "Timber Valley War [GRP].mkv")
        with self.assertRaises(TN.NameError_):
            TN.check_parts("farbe")
        os.rename(p, p := p.replace("-GRP", "-GRP[seite]"))
        self.assertEqual(name("group"), "Timber.Valley.War.1989-GRP.mkv")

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

    def test_eigene_vorlage(self):
        """Leere Felder verschwinden samt Klammern, unbekannte Felder und Schrägstriche werden abgelehnt"""
        p = self.path("alt.Uncut.BluRay.mkv")
        ffmpeg("-f", "lavfi", "-i", "color=s=1920x1080:r=25:d=1", "-f", "lavfi", "-i", "sine=d=1", "-ac", "2", "-c:v", "libx264", "-c:a", "ac3", p)
        f = lambda t, **k: TN.proposal(p, "Der Tote am See", 1989, "de", template=TN.check_template(t), original="Lake: Dead", **k)
        self.assertEqual(f("{title} ({year}) {edition} [{resolution} {audio}]"), "Der Tote am See (1989) Uncut [1080p DD2.0].mkv")
        self.assertEqual(f("{original} [{year}] {source}"), "Lake Dead [1989] BluRay.mkv")
        self.assertEqual(f("{title}.{year}.{language}", minutes=96), "Der.Tote.am.See.1989.GERMAN.96min.mkv")
        self.assertEqual(TN._fill("{title} ({year}) {edition} [{resolution} {audio}]", dict(title="A")), "A")
        self.assertEqual(TN._fill("{title} ({year}) {edition} [{resolution} {audio}]", dict(title="A", audio="DTS")), "A [DTS]")
        q = self.path("alt.1989.mpg")
        ffmpeg("-f", "lavfi", "-i", "color=s=720x576:r=25:d=1", "-f", "lavfi", "-i", "sine=d=1", "-ac", "2", "-ar", "48000", "-c:v", "mpeg2video", "-c:a", "mp2", q)
        self.assertEqual(TN.proposal(q, "Alt", None, "de", template="{title} ({year}) {audio}"), "Alt (1989).mpg")          # MP2 hat kein Kennzeichen, das Jahr kommt aus dem alten Namen
        for bad in ("{year}", "{title}/{year}", "{title} {quatsch}", "{title} {"):
            with self.assertRaises(TN.NameError_):
                TN.check_template(bad)

    def test_laenge_und_sprache(self):
        """PAL-Tempo ist keine Kürzung, und gesprochene Sprache geht vor falscher Kennzeichnung"""
        self.assertEqual(TN.length_note(96 / 1.0427 * 60, 96), "")
        self.assertIn("kürzer", TN.length_note(84 * 60, 96))
        self.assertIn("länger", TN.length_note(110 * 60, 96))
        self.assertEqual(TN.length_note(0, 96), "")
        a, b = self.path("Film.1989.GERMAN.mkv"), self.path("Film.1989.mkv")
        for p, tag in ((a, []), (b, ["-metadata:s:a:0", "language=ger"])):
            ffmpeg("-f", "lavfi", "-i", "sine=d=1", "-c:a", "flac", *tag, p)
        self.assertEqual(TN.heard(b, lambda p: ("de", 0.95)), ("de", "", False))
        for p in (a, b):
            code, note, wrong = TN.heard(p, lambda p: ("fr", 0.95))
            self.assertEqual((code, wrong), ("fr", True))
            self.assertIn("gesprochen wird Französisch", note)
        self.assertEqual(TN.heard(a, lambda p: ("de", 0.95))[0], "de")
        self.assertFalse(TN.heard(a, lambda p: ("fr", 0.5))[2])               # zu unsicher

    def test_bild_zum_film(self):
        """Cover aus der Datei, auf Wunsch das Plakat von TMDB, sonst ein Standbild. Ohne Einschalten oder Schlüssel geht nichts ins Netz."""
        import json
        from dubsplice import poster as PO
        film, pj = self.path("film.mkv"), self.path("film.dubsplice.json")
        ffmpeg("-f", "lavfi", "-i", "color=c=red:s=160x120:r=5:d=4,pad=160:180:0:30:black", "-c:v", "libx264", film)
        with open(pj, "w", encoding="utf-8") as g:
            json.dump(dict(job=dict(en_path=film, de_path=film, mkv_ids=[["IMDB", "tt0098508"]])), g)
        e, asked = dict(output=film, project=pj, dur=4.0), []
        self.assertEqual(PO.film_id(e), "tt0098508")
        with mock.patch.object(PO, "from_tmdb", side_effect=AssertionError("ungefragt")):
            pic = PO.picture(e)                                                     # Standbild, ohne die schwarzen Balken
            self.assertEqual(PO.picture(e, "", True), pic)
            self.assertEqual(PO.picture(e, "schluessel", False), pic)
        with open(self.path("s.jpg"), "wb") as g:
            g.write(pic)
        v = PO.ff.probe(self.path("s.jpg"))["video"][0]
        self.assertAlmostEqual(v["width"] / v["height"], 160 / 120, delta=0.05)
        with mock.patch.object(PO, "from_tmdb", lambda i, key: asked.append((i, key))):
            PO.picture(e, "schluessel", True), PO.picture(e, "schluessel", True)     # nichts gefunden: erst nach einem Monat wieder
        self.assertEqual(asked, [("tt0098508", "schluessel")])
        os.remove(PO._file(film, ".keins"))
        with mock.patch.object(PO, "from_tmdb", return_value=b"\xff\xd8plakat"):
            self.assertEqual(PO.picture(e, "schluessel", True), b"\xff\xd8plakat")
        self.assertEqual(PO.picture(e), b"\xff\xd8plakat")                          # liegt danach auf dem Rechner
        # Erst nicht erkannt und deshalb ohne Plakat, später erkannt: Die Notiz „keines da“ gilt dann nicht mehr
        none = self.path("notiz.keins")
        with open(none, "w", encoding="utf-8"):
            pass
        with mock.patch.object(PO, "film_id", return_value=None):
            self.assertTrue(PO._none_yet(none, e))
        with mock.patch.object(PO, "film_id", return_value="tt7"):
            self.assertFalse(PO._none_yet(none, e))
            with open(none, "w", encoding="utf-8") as f:
                f.write("tt7")
            self.assertTrue(PO._none_yet(none, e))
        self.assertFalse(PO._none_yet(self.path("fehlt.keins"), e))
        ffmpeg("-f", "lavfi", "-i", "color=c=blue:s=60x90", "-frames:v", "1", self.path("cover.png"))
        ffmpeg("-i", film, "-i", self.path("cover.png"), "-map", "0", "-map", "1", "-c", "copy", "-disposition:v:1", "attached_pic", self.path("mit.mp4"))
        x = PO.cover(self.path("mit.mp4"))
        self.assertEqual(x[:2], b"\xff\xd8")
        with mock.patch.object(N, "_tmdb", return_value=dict(movie_results=[dict(id=1, poster_path=None)], tv_results=[])):
            self.assertIsNone(PO.from_tmdb("tt1", "k"))
        hit = lambda t, y, p="/a.jpg": dict(title=t, release_date=f"{y}-01-01", poster_path=p)
        with mock.patch.object(PO, "_load", lambda p: p):                           # über den Titel: nur wenn genau ein Film genau so heißt
            with mock.patch.object(N, "_tmdb", return_value=dict(results=[hit("Das Tal der Wölfe", 1990), hit("Das Tal der Wölfe 2", 1994)])):
                self.assertEqual(PO.by_title(["Das Tal der Wölfe [ ENGLISH.mkv"], "k"), "/a.jpg")
                self.assertIsNone(PO.by_title(["Das.Tal.der.Woelfe.1985.mkv", "Anderes Tal.mkv"], "k"))
            with mock.patch.object(N, "_tmdb", return_value=dict(results=[hit("Das Tal", 1990), hit("Das Tal", 1994)])):
                self.assertIsNone(PO.by_title(["Das Tal.mkv"], "k"))
            with mock.patch.object(N, "_tmdb", return_value=dict(results=[hit("Ganz anders", 1990), hit("Noch anders", 1970)])):      # unter einem anderen Titel geführt
                self.assertEqual(PO.by_title(["Das Tal (1990).mkv"], "k"), "/a.jpg")
                self.assertIsNone(PO.by_title(["Das Tal (1971).mkv"], "k"))

    def test_originalplakat(self):
        """Das Plakat in der Originalsprache zählt, davon das beste. Fehlt es, bleibt das übliche."""
        from dubsplice import poster as PO
        film = dict(id=5, original_language="it", poster_path="/deutsch.jpg")
        pics = [dict(iso_639_1="de", file_path="/de.jpg", vote_average=9), dict(iso_639_1="it", file_path="/a.jpg", vote_average=5), dict(iso_639_1="it", file_path="/b.jpg", vote_average=6)]
        with mock.patch.object(N, "_tmdb", return_value=dict(posters=pics)):
            self.assertEqual(PO._original("movie", film, "k"), "/b.jpg")
            self.assertEqual(PO._original("movie", dict(film, original_language="fr"), "k"), "/deutsch.jpg")
        with mock.patch.object(N, "_tmdb", side_effect=OSError):
            self.assertEqual(PO._original("movie", film, "k"), "/deutsch.jpg")

    def test_direkt_zum_film_bei_ofdb(self):
        """Die Nummer kommt aus Wikidata und wird gemerkt. Ist sie dort nicht bekannt oder das Netz weg, bleibt die Suche"""
        from dubsplice import poster as PO
        asked = []

        def web(url, *a, **k):
            asked.append(url)
            return dict(query=dict(search=[dict(title="Q1")])) if "list=search" in url else dict(claims=dict(P3138=[dict(mainsnak=dict(datavalue=dict(value="2239")))]))
        with mock.patch.object(PO.N, "_get_json", web):
            self.assertEqual((PO.ofdb_number("tt0000001"), PO.ofdb_number("tt0000001"), len(asked)), ("2239", "2239", 2))
            # Viele Filme zugleich: Keiner verdrängt den anderen, und niemand stolpert über die Zwischendatei des anderen
            from concurrent.futures import ThreadPoolExecutor
            ids = [f"tt9{n:06d}" for n in range(40)]
            with ThreadPoolExecutor(8) as ex:
                self.assertEqual(len(list(ex.map(PO.ofdb_number, ids))), 40)
            with open(os.path.join(PO.B.data_dir(), "ofdb.json"), encoding="utf-8") as f:
                self.assertLessEqual(set(ids), set(json.load(f)))
        with mock.patch.object(PO.N, "_get_json", side_effect=OSError):
            self.assertIsNone(PO.ofdb_number("tt0000002"))
        self.assertFalse(any("ofdb.de" in x for x in asked))

    def test_seiten_im_netz(self):
        """Links zu TMDB und IMDb. Ohne Einschalten wird nicht gefragt, und nur Nummern in der erwarteten Form werden zu Adressen."""
        from dubsplice import filmfacts as FF, poster as PO
        film = self.path("Das Tal (1990).mkv")
        with open(film, "wb") as f:
            f.write(b"x")
        e, more = dict(output=film, project="", dur=5400), dict(ofdb="https://www.ofdb.de/suchergebnis/?Das+Tal", dubs="https://www.synchronkartei.de/suche?q=Das+Tal", cuts="https://www.schnittberichte.com/svds.php?Page=Suche&String=Das+Tal",
                                                                       discs="https://www.blu-ray.com/movies/search.php?keyword=Das+Tal&submit=Search&action=search", runs="https://www.dvdcompare.net/comparisons/search.php?param=Das+Tal&searchtype=text")
        with mock.patch.object(N, "_tmdb", side_effect=AssertionError("ungefragt")):
            self.assertEqual(PO.pages(e, "k"), dict(**more))
        with mock.patch.object(TT, "best", return_value=None), mock.patch.object(PO, "_by_title", return_value=dict(id=7)):
            self.assertEqual(PO.pages(e, "k", True, True), dict(tmdb="https://www.themoviedb.org/movie/7", **more))
        TT.remember(N.Candidate("IMDb-Listen", "Das Tal", 1990, "movie", 1, {"IMDB": "tt0000001"}), film)
        with mock.patch.object(FF, "details", return_value=dict(tmdb=9)), mock.patch.object(PO, "ofdb_number", return_value="77"):
            self.assertEqual(PO.pages(e, "k", True, True)["ofdb"], "https://www.ofdb.de/film/77")
        with mock.patch.object(FF, "details", return_value=dict(tmdb=9)), mock.patch.object(PO, "ofdb_number", return_value=None):
            self.assertEqual(PO.pages(e, "k", True, True), dict(tmdb="https://www.themoviedb.org/movie/9", imdb="https://www.imdb.com/title/tt0000001/", **dict(more, ofdb="https://www.ofdb.de/suchergebnis/?tt0000001", tapes="https://videotapes.io/?q=tt0000001")))
        TT.remember(N.Candidate("TMDB", "Das Tal", 1990, "movie", 1, {"TMDB": "movie/7?x=1"}), film)
        with mock.patch.object(PO, "ofdb_number", return_value=None):
            self.assertEqual(PO.pages(e, "k", True), dict(**more))
        self.assertNotIn("cuts", PO.pages(dict(output=self.path("Di89Wo.avi"), project="", dur=1), "k"))        # ein Kürzel ist kein Titel

    def test_eigene_links(self):
        """Platzhalter werden gefüllt, was nicht bekannt ist, entfällt. Andere Adressen als http(s) sind nicht möglich."""
        from dubsplice import poster as PO
        rows = [["Suche", "https://beispiel.de/?q={titel}&j={jahr}"], ["Nummer", "https://beispiel.de/{imdb}"], ["", ""]]
        own = PO.check_links(rows)
        self.assertEqual(len(own), 2)
        got = PO.pages(dict(output=self.path("Das & Tal (1990).mkv"), project="", dur=1), own=own)
        self.assertEqual(got["own"], [["Suche", "https://beispiel.de/?q=Das+%26+Tal&j=1990"]])
        for bad in (["X", "javascript:alert({titel})"], ["X", "https://beispiel.de/"], ["", "https://beispiel.de/{titel}"], ["X", "https://{titel}.de/"], ["X", "https://beispiel.de/{pfad}{titel}"], ["X", "https://a.de/ {titel}"]):
            with self.assertRaises(ValueError):
                PO.check_links([bad])
        with self.assertRaises(ValueError):
            PO.check_links([["X", "https://a.de/{titel}"]] * 9)

    def test_dateien_fuer_medienserver(self):
        """NFO mit Titel und Nummern, Plakat daneben. Fremde Dateien bleiben, und ohne sicheren Film entsteht nichts."""
        from xml.etree import ElementTree as X
        from dubsplice import mediafiles as MD, poster as PO
        film, src = self.path("Das Tal (1990)", "Das Tal (1990).mkv"), self.path("quelle.mkv")
        os.makedirs(os.path.dirname(film))
        for p in (film, src):
            with open(p, "wb") as f:
                f.write(b"x")
        with mock.patch.object(TT, "best", return_value=None):
            self.assertEqual(MD.write(film, (src,), 5400), [])
        TT.remember(N.Candidate("TMDB", "Das Tal & der Berg", 1990, "movie", 1, {"IMDB": "tt0000001", "TMDB": "movie/7"}, "", dict(mins=89.6)), src)
        with mock.patch.object(PO, "picture", return_value=b"\xff\xd8bild"):
            got = MD.write(film, (src,), 5400, own_folder=True)
        self.assertEqual([os.path.basename(p) for p in got], ["movie.nfo", "poster.jpg"])
        r = X.parse(got[0]).getroot()
        self.assertEqual((r.tag, r.findtext("title"), r.findtext("year"), r.findtext("runtime")), ("movie", "Das Tal & der Berg", "1990", "90"))
        self.assertEqual({u.get("type"): u.text for u in r.findall("uniqueid")}, {"imdb": "tt0000001", "tmdb": "7"})
        with open(got[0], "w", encoding="utf-8") as f:
            f.write("<movie><title>Von Hand</title></movie>")
        with mock.patch.object(PO, "picture", return_value=b"neu"):
            self.assertEqual(MD.write(film, (src,), 5400, own_folder=True), [])           # von Hand geschrieben und schon da: bleibt
            self.assertEqual([os.path.basename(p) for p in MD.write(film, (src,), 5400)], ["Das Tal (1990).nfo", "Das Tal (1990)-poster.jpg"])

    def test_einmal_erkannt(self):
        """Steht fest, welcher Film eine Datei ist, wird nicht noch einmal gesucht, auch nicht nach dem Verschieben. Was der Nutzer wählt, gilt."""
        a, b = self.path("a.mkv"), self.path("b.avi")
        for p, n in ((a, 5), (b, 7)):
            with open(p, "wb") as f:
                f.write(b"x" * n)
        c = N.Candidate("TMDB", "Das Tal", 1990, "movie", 1, {"IMDB": "tt0000001"}, "", dict(mins=90))
        with mock.patch.object(TT, "best", return_value=c) as ask:
            self.assertEqual(TT.which(a, b).title, "Das Tal")
            os.makedirs(self.path("neu"))
            os.rename(b, self.path("neu", "b.avi"))
            x = TT.which("", self.path("neu", "b.avi"))
        self.assertEqual((x.year, x.ids, x.extra["mins"], ask.call_count), (1990, {"IMDB": "tt0000001"}, 90, 1))
        TT.remember(N.Candidate("TMDB", "Anderes Tal", 1991, "movie", 2, {"IMDB": "tt0000002"}), a)
        self.assertEqual(TT.known(a).title, "Anderes Tal")
        self.assertIsNone(TT.known(self.path("fehlt.mkv")))

    def test_nachsehen_merkt_nichts(self):
        """Ein Klick in der Trefferliste zeigt nur Vorschläge. Gemerkt wird der Film erst mit „Übernehmen“."""
        a, b = self.file("bild.mkv", 5), self.file("ton.avi", 7)
        look = lambda p: dict(path=p, video=False, audio=[dict(lang="de", codec="ac3", channels=2)])
        right, wrong = (N.Candidate("TMDB", t, y, "movie", n, {"IMDB": f"tt000000{n}"}) for t, y, n in (("Das Tal", 1990, 1), ("Der Berg", 1944, 2)))
        q = WA.Queue.__new__(WA.Queue)
        q.titles = dict(hits=[right, wrong], parsed=TT.guess(a, b))
        ask = dict(en_path=a, de_path=b, i=1)
        with mock.patch.object(WA, "inspect", look), mock.patch.object(WA.ff, "probe", look):
            TT.remember(right, a, b)
            self.assertIn("1944", q.name_pick(ask)["names"][0])
            self.assertEqual((TT.known(a).title, TT.known(b).title), ("Das Tal", "Das Tal"))
            q.name_keep(ask)
            self.assertEqual((TT.known(a).title, TT.known(b).title), ("Der Berg", "Der Berg"))
            self.assertRaises(WA.Problem, q.name_keep, dict(ask, i=9))

    def test_probe_und_schnelltest_lassen_alles_wie_es_ist(self):
        """Eine Vergleichsprobe mit anderem Profil ändert die eigenen Einstellungen nicht, und der Schnelltest macht Platz, sobald jemand etwas anderes startet."""
        q = WA.Queue.__new__(WA.Queue)
        with mock.patch.object(WA, "make_job", side_effect=WA.Problem("x")) as m:
            for d in (dict(), dict(once=True)):
                self.assertRaises(WA.Problem, q.add, d)
        self.assertEqual([c.kwargs["keep"] for c in m.call_args_list], [True, False])
        with mock.patch.object(WA, "inspect", return_value=dict(path="x", audio=[{}])), mock.patch.object(q, "_side_start") as m:
            q.pair_start(dict())
        self.assertTrue(m.call_args.kwargs["yields"])

    def test_fertige_filme_aufnehmen(self):
        """Ein Ordner mit fertigen Filmen kommt in den Verlauf, aber nur, was noch seinen Film hat, und nur einmal."""
        import json
        from dubsplice import store as ST
        d = self.path("Fertig", "Film (1990)")
        os.makedirs(d)
        p = dict(job=dict(en_path="/x/bild.mkv", de_path="/x/ton.avi", ref_lang="en", adj_lang="de"), E_dur=100.0, segs=[dict(src="de", a=0.0, b=60.0), dict(src="de", a=60.0, b=100.0)], warns=["Hinweis"], ampel=["gelb", "Bitte prüfen"])
        for n in ("Film (1990).mkv", "Allein (1991).txt"):
            open(os.path.join(d, n), "wb").close()
        for n in ("Film (1990)", "Allein (1991)"):
            with open(os.path.join(d, n + ".dubsplice.json"), "w", encoding="utf-8") as f:
                json.dump(p, f)
        with mock.patch.dict(os.environ, APPDATA=self.path("daten")):
            self.assertEqual(ST.adopt(self.path("Fertig")), ["Film (1990)"])
            self.assertEqual(ST.adopt(self.path("Fertig")), [])
            e, = ST.history()
        self.assertEqual((e["light"], e["adj"], e["there"], e["has_project"], e["segs"]), ("gelb", "ton.avi", True, True, [dict(src="de", a=0.0, b=100.0)]))

    def test_schluessel_pruefen(self):
        """Gut, abgelehnt oder nicht erreichbar: Jeder Fall bekommt einen eigenen Satz. Der Schlüssel selbst steht in keiner Antwort."""
        import urllib.error
        with self.assertRaises(WA.Problem):
            WA._key_test("tmdb")
        WA._keys_save(dict(kind="tmdb", value=" geheim123 ")), WA._keys_save(dict(kind="deepl", value="auchgeheim:fx"))
        no = lambda code: urllib.error.HTTPError("https://x/?api_key=geheim123", code, "nein", {}, None)
        for kind, answer, ok, part in (("tmdb", {}, True, "funktioniert"), ("tmdb", no(401), False, "lehnt diesen"), ("tmdb", no(503), False, "Fehler 503"), ("tmdb", OSError("weg"), False, "nicht erreichbar"),
                                       ("deepl", dict(character_limit=500000, character_count=1000), True, "noch 499.000 Zeichen"), ("deepl", no(403), False, "DeepL lehnt")):
            with mock.patch.object(N, "_get_json", side_effect=answer if isinstance(answer, Exception) else None, return_value=answer) as ask:
                r = WA._key_test(kind)
            self.assertEqual((r["ok"], part in r["text"]), (ok, True), r)
            self.assertNotIn("geheim", r["text"])
            self.assertTrue(ask.call_args[0][0].startswith("https://api.themoviedb.org/3/configuration" if kind == "tmdb" else "https://api-free.deepl.com/"))
        self.assertEqual(WA._keys()["tmdb"], "geheim123")

    def test_originalsprache_und_laufzeit(self):
        from dubsplice import filmfacts as FF
        info = lambda mins, fps, *langs: dict(duration=mins * 60, video=[dict(fps=fps)], audio=[dict(rel=k, lang=x) for k, x in enumerate(langs)])
        self.assertIsNone(FF.length(96 * 60, 25, 100))                              # PAL-Tempo, nichts fehlt
        self.assertAlmostEqual(FF.length(96 * 60 - 480, 25, 100), -8.3, delta=0.2)
        self.assertAlmostEqual(FF.length(92 * 60, 23.976, 100), -8, delta=0.01)
        self.assertAlmostEqual(FF.length(110 * 60, 23.976, 100), 10, delta=0.01)
        self.assertIsNone(FF.length(98 * 60, 23.976, 100))
        film = dict(lang="zh", mins=100)
        say = lambda en, de, t=0, ref="en": [(n["text"], n["pick"]) for n in FF.notes(film, en, de, t, ref)]
        full = info(100, "24000/1001", "eng", "chi")
        x, = say(full, info(96, "25/1", "ger"))
        self.assertIn("gewählt ist Englisch", x[0])
        self.assertEqual(x[1], (1, "zh"))
        self.assertEqual(say(full, info(96, "25/1", "ger"), 1, "zh"), [])
        x, = say(info(100, "24000/1001", "eng"), info(96, "25/1", "ger"))
        self.assertIn("selbst eine Synchronfassung", x[0])
        x, = say(info(100, "24000/1001", "und"), info(96, "25/1", "ger"))
        self.assertEqual(x[1], (0, "zh"))
        x, = say(full, info(85, "25/1", "ger"), 1, "zh")
        self.assertIn("anzupassende Fassung ist rund 11 Minuten kürzer", x[0])
        calls = []

        def tmdb(key, path, **k):
            calls.append(path)
            return dict(movie_results=[dict(id=7)]) if path.startswith("/find") else dict(original_language="cn", runtime=100, title="T", release_date="1997-01-01")
        with mock.patch.object(N, "_tmdb", tmdb):
            for _ in range(2):
                self.assertEqual(FF.details("tt1234567", "k"), dict(lang="zh", mins=100, title="T", year=1997, tmdb=FF.details("tt1234567", "k")["tmdb"]))
            self.assertIsNone(FF.details("../x", "k"))
        self.assertEqual(calls, ["/find/tt1234567", "/movie/7"])                    # beim zweiten Mal aus dem Gedächtnis

    def test_liste_laden(self):
        """Laden, einlesen, die großen Dateien wieder löschen. Im Browser erst nach dem Einschalten, dann einmal im Monat."""
        from dubsplice import download as DL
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



class Filmkarte(Fall):
    def tmdb(self, key, path, **q):
        self.asked.append(path)
        film = lambda n, y="1990-05-01": dict(id=n, title=f"Teil {n}", release_date=y)
        if path.startswith("/find/"):
            return dict(movie_results=[dict(id=int(path[-1]))])
        if path.startswith("/collection/"):
            return dict(parts=[film(3, "1994-01-01"), film(1), film(2, "1992-01-01"), film(4, "2999-01-01"), dict(id=5, title="Geplant")])
        if path.endswith("/images"):
            return dict(posters=[dict(file_path="/en.jpg", iso_639_1="en", vote_average=9), dict(file_path="/de.jpg", iso_639_1="de", vote_average=1), dict(file_path="/../x.jpg"), dict(file_path="/x.png")])
        n = int(path.rsplit("/", 1)[1])
        return dict(film(n), original_title="Part", runtime=90, overview="" if q["language"] == "de-DE" else "Plot", genres=[dict(name="Drama")], belongs_to_collection=dict(id=77, name="Reihe") if n in (1, 2) else None,
                    credits=dict(cast=[dict(name=f"D{i}") for i in range(9)], crew=[dict(name="R", job="Director"), dict(name="K", job="Editor")]), release_dates=dict(results=[dict(iso_3166_1="DE", release_dates=[dict(certification=""), dict(certification="12")])]))

    def test_kurzinfos_reihen_plakate(self):
        """Einmal laden, danach vom Rechner. Fehlende Teile einer Reihe, aber keine, die es noch nicht gibt."""
        from dubsplice import filmcard as FC, namesearch as N, poster as PO
        self.asked = []
        with mock.patch.dict(os.environ, APPDATA=self.path("daten")), mock.patch.object(N, "_tmdb", self.tmdb):
            self.assertIsNone(FC.info("tt0000001", "k"))                    # nicht eingeschaltet: keine Frage ins Netz
            self.assertEqual(self.asked, [])
            x = FC.info("tt0000001", "k", True)
            self.assertEqual((x["director"], len(x["cast"]), x["genres"], x["plot"], x["age"], x["series"]), (["R"], 5, ["Drama"], "Plot", "12", [77, "Reihe"]))
            n = len(self.asked)
            self.assertEqual((FC.info("tt0000001", "k", True), FC.info("tt0000001")), (x, x))
            self.assertEqual(len(self.asked), n)
            self.assertIsNone(FC.info("../../etc", "k", True))
            ids = {"a": "tt0000001", "b": "tt0000002", "c": "tt0000009"}
            with mock.patch.object(PO, "film_id", lambda e, *a: ids[e["output"]]):
                (r,) = FC.series([dict(output=k, dur=1) for k in "abc"], "k")
            self.assertEqual((r["have"], r["gone"]), (["Teil 1", "Teil 2"], [("Teil 3", 1994)]))
            self.assertIn("Es fehlen Teil 3 (1994)", FC.tell_series(r))
            self.assertEqual([p["path"] for p in FC.posters(1, "k")], ["/de.jpg", "/en.jpg"])
            self.assertRaises(ValueError, FC.thumb, "/../x.jpg")


class Vorspann(Fall):
    SHOWN = [(5.0, ["NOBEL FILMS", "presents"]), (20.0, ["TRAPPER", "COUNTY", "WAR"]), (40.0, ["Starring", "ROBERT ESTES"]), (45.0, ["Michael Killan RICHARD GRIECO"]),
             (50.0, ["COURTNEY", "B. VANCE"]), (170.0, ["Dirested by,", "WORTH KEETER"]), (300.0, ["Come on, keep it."]), (5000.0, ["Driver", "John Miller"])]

    def test_namen_aus_der_schrift(self):
        """Regie zuerst, trotz Lesefehler. Firmen, Berufe und Untertitel sind keine Personen, der Name unter der Rolle zählt"""
        from dubsplice import credits as CR
        n = CR.people(self.SHOWN)
        self.assertEqual(n[0], "WORTH KEETER")
        self.assertLessEqual({"ROBERT ESTES", "RICHARD GRIECO", "COURTNEY B. VANCE"}, set(n))
        self.assertLess(n.index("ROBERT ESTES"), n.index("John Miller"))
        self.assertFalse([x for x in n if "NOBEL" in x or "Killan" in x or "Come" in x])

    def find(self, films, mins):
        """films: {Nummer: (Titel, Namen)}"""
        from dubsplice import credits as CR, namesearch as NS
        who = sorted({x for _, ns in films.values() for x in ns})

        def tmdb(key, path, **q):
            if path == "/search/person":
                return dict(results=[dict(id=i, name=x) for i, x in enumerate(who) if x.lower() == q["query"].lower()])
            if path.startswith("/person/"):
                x = who[int(path.split("/")[2])]
                return dict(cast=[dict(id=k, title=t, original_title=t, release_date="1989-01-01") for k, (t, ns) in films.items() if x in ns], crew=[])
            return dict(runtime=mins.get(int(path.split("/")[2]), 0))
        with mock.patch.object(NS, "_tmdb", tmdb):
            return [c.title for c, _ in CR.find(CR.people(self.SHOWN), self.SHOWN, "k", 95 * 60)]

    def test_lieber_keiner_als_ein_falscher(self):
        war, other = ("Trapper County War", ["Worth Keeter", "Robert Estes"]), ("Ganz anderer Film", ["Worth Keeter", "Robert Estes"])
        self.assertEqual(self.find({1: war, 2: ("Noch einer", ["Worth Keeter"])}, {1: 98}), ["Trapper County War"])
        self.assertEqual(self.find({2: other}, {2: 140}), [])                      # zwei Namen allein beweisen nichts
        self.assertEqual(self.find({1: war, 2: other}, {1: 98, 2: 95})[0], "Trapper County War")
        self.assertEqual(self.find({3: ("Vierer", ["Worth Keeter", "Robert Estes", "Richard Grieco", "Courtney B. Vance"])}, {}), ["Vierer"])


class Sichtbar(Fall):
    def test_ausgeblendetes_merken(self):
        """Nur Bekanntes wird gemerkt, und die Einstellung überlebt den Neustart"""
        with mock.patch.dict(os.environ, APPDATA=self.path("daten")):
            self.assertEqual(WA.config()["film_info_off"], [])
            self.assertEqual(WA._film_info(dict(off=["own", "data", "quatsch"])), dict(off=["data", "own"]))
            self.assertEqual(WA.config()["film_info_off"], ["data", "own"])
            self.assertEqual(WA._film_info(dict(off="x")), dict(off=[]))


if __name__ == "__main__":
    main()
