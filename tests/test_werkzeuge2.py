"""Untertitel-Werkzeuge, HDR, Kommentare und Abläufe."""
import os
import time
from unittest import main, mock

import numpy as np

from hilfe import SR, Fall, ffmpeg, write
from dubsplice import ff, filetools as FT, flows as FW, output as O, subtools as ST

SRT = "1\n00:00:01,000 --> 00:00:02,000\n{}\n\n2\n00:00:03,000 --> 00:00:04,000\n{}\n\n3\n00:00:05,000 --> 00:00:06,000\n{}\n"


class Untertitel(Fall):
    def srt(self, name, *t):
        with open(self.path(name), "w", encoding="utf-8") as f:
            f.write(SRT.format(*t))
        return self.path(name)

    def test_zeile_saeubern(self):
        for t, lang, want in (("[Musik]\nHallo", "de", "Hallo"), ("- MANN: Komm her!\n- (seufzt)", "de", "- Komm her!"), ("lch gehe. lm Haus", "de", "Ich gehe. Im Haus"), ("(GUN SHOT)\nl don't know, l'm here", "en", "I don't know, I'm here"), ("Untertitel von www.example.com", "de", ""),
                              ("Er sagte (leise) ja.", "de", "Er sagte (leise) ja."), ("Es war 1990: ein Jahr", "de", "Es war 1990: ein Jahr"), ("♪ La la ♪", "de", "♪ La la ♪"), ("...und dann ...", "de", "...und dann ..."), ("Haus , ja !", "de", "Haus, ja!"), ("Quoi ?", "fr", "Quoi ?"), ("Um 3 Uhr lm Haus", "de", "Um 3 Uhr lm Haus")):
            self.assertEqual(ST.clean_text(t, lang), want)
        self.assertEqual(ST.clean_text("[Musik]", "de", sdh=False), "[Musik]")

    def test_saeubern(self):
        p = self.srt("Film.de.srt", "Hallo", "[Tür knallt]", "lch bin da")
        r = FT.run("subclean", p, {})
        self.assertEqual(([c[2] for c in O.parse_srt(O.read_text_file(r["out"]))], os.path.basename(r["out"])), (["Hallo", "Ich bin da"], "Film.de.sauber.srt"))
        self.assertIsNone(FT.run("subclean", r["out"], {})["out"])
        with self.assertRaises(ValueError):
            FT.run("subclean", self.srt("x.srt", "[a]", "[b]", "[c]"), {})

    def test_zwei_sprachen(self):
        a, b = self.srt("Film.de.srt", "Eins", "Zwei", "Drei"), self.srt("Film.en.srt", "One", "Two", "Three")
        r = FT.run("subtwo", a, dict(file=b))
        self.assertEqual((os.path.basename(r["out"]), O.parse_srt(O.read_text_file(r["out"]))[1][2]), ("Film.de-en.srt", "Zwei\n<i>Two</i>"))
        self.assertEqual(ST.merge([(1, 3, "A")], [(1.2, 2, "x"), (2, 2.9, "y"), (8, 9, "z")]), [(1, 3, "A\n<i>x y</i>"), (8, 9, "<i>z</i>")])

    def test_umwandeln(self):
        p = self.srt("Film.de.srt", "Eins", "Zwei", "Drei")
        a = FT.run("subconvert", p, dict(format="ass"))["out"]
        b = FT.run("subconvert", a, dict(format="srt"))["out"]
        self.assertEqual([c[2] for c in O.parse_srt(O.read_text_file(b))], ["Eins", "Zwei", "Drei"])
        self.assertNotIn("<font", O.read_text_file(b))

    def test_forced(self):
        """Nur die Zeilen, bei denen eine andere Sprache gesprochen wird"""
        from dubsplice import control as CT, dubs as DU
        write(self.path("t.flac"), np.zeros((8 * SR, 2), np.float32))
        p = self.srt("u.srt", "Eins", "Zwei", "Drei")
        ffmpeg("-i", self.path("t.flac"), "-i", p, "-map", "0", "-map", "1", "-c:a", "flac", "-c:s", "srt", "-metadata:s:a:0", "language=ger", "-metadata:s:s:0", "language=ger", self.path("Film.mkv"))
        with mock.patch.object(CT, "voice", return_value=np.ones(300)), mock.patch.object(DU, "language_map", return_value=[(2.5, "ja", 0.99), (60, "de", 0.99)]):
            with mock.patch.object(DU, "foreign_spans", return_value=[(2.5, 4.5, "ja")]):
                r = FT.run("subforced", self.path("Film.mkv"), {})
            self.assertEqual(([c[2] for c in O.parse_srt(O.read_text_file(r["out"]))], os.path.basename(r["out"])), (["Zwei"], "Film.de.forced.srt"))
            with mock.patch.object(DU, "foreign_spans", return_value=[]):
                self.assertIsNone(FT.run("subforced", self.path("Film.mkv"), {})["out"])

    def test_schriften(self):
        """Was fehlt, wird genannt und auf Wunsch eingebettet. Die Namen stehen in der Schriftdatei selbst"""
        name = "Probe Sans".encode("utf-16-be")
        table = b"\0\0\0\1\0\x12" + b"\0\3\0\1\4\x09\0\4" + len(name).to_bytes(2, "big") + b"\0\0" + name
        font = b"\0\1\0\0" + b"\0\1" + b"\0" * 6 + b"name" + b"\0" * 4 + (28).to_bytes(4, "big") + len(table).to_bytes(4, "big") + table
        os.mkdir(self.path("fonts"))
        with open(self.path("fonts", "probe.ttf"), "wb") as f:
            f.write(font)
        self.assertEqual(ST.font_names(self.path("fonts", "probe.ttf")), {"probe sans"})
        with open(self.path("a.ass"), "w", encoding="utf-8") as f:
            f.write("[Script Info]\nScriptType: v4.00+\n\n[V4+ Styles]\nFormat: Name, Fontname, Fontsize\nStyle: Default,Probe Sans,20\n\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\nDialogue: 0,0:00:01.00,0:00:02.00,Default,,0,0,0,,{\\fnGibt Es Nicht}Hallo\n")
        ffmpeg("-f", "lavfi", "-t", "4", "-i", "color=s=64x36:r=5", "-i", self.path("a.ass"), "-map", "0", "-map", "1", "-c:v", "libx264", "-c:s", "copy", self.path("Film.mkv"))
        with mock.patch.object(ST, "_font_dirs", return_value=[self.path("fonts")]):
            r = FT.run("fonts", self.path("Film.mkv"), {})
            self.assertEqual((r["out"], r["lines"]), (None, ["Gibt Es Nicht: fehlt auch auf diesem Rechner", "Probe Sans: liegt auf diesem Rechner"]))
            r = FT.run("fonts", self.path("Film.mkv"), dict(embed=True))
            self.assertEqual(FT.run("fonts", r["out"], {})["lines"], ["Gibt Es Nicht: fehlt auch auf diesem Rechner"])


class Bild(Fall):
    def test_hdr(self):
        """Mittleres Grau und Weiß landen an der richtigen Stelle, die neue Datei ist als SDR gekennzeichnet"""
        for name, y in (("weiss", 0x250), ("dunkel", 0x120)):
            ffmpeg("-f", "lavfi", "-t", "1", "-i", f"color=black:s=64x64:r=5,format=yuv420p10le,geq=lum={y}:cb=512:cr=512", "-c:v", "libx265", "-x265-params", "log-level=none:colorprim=bt2020:transfer=smpte2084:colormatrix=bt2020nc", "-color_trc", "smpte2084", "-color_primaries", "bt2020", "-colorspace", "bt2020nc", self.path(name + ".mkv"))
        got = {}
        for n in ("weiss", "dunkel"):
            self.assertIn("HDR", FT.run("hdr", self.path(n + ".mkv"), {})["text"])
            r = FT.run("hdr", self.path(n + ".mkv"), dict(sdr=True))
            got[n] = ff.run([ff.FFMPEG, "-v", "error", "-i", r["out"], "-frames:v", "1", "-vf", "signalstats,metadata=print:key=lavfi.signalstats.YAVG:file=-", "-f", "null", "-"]).stdout
            got[n] = float(got[n].split("YAVG=")[1].split()[0])
            self.assertIn("SDR", FT.run("hdr", r["out"], {})["text"])
        self.assertTrue(205 < got["weiss"] < 235, got)               # rund 200 cd/m², Papierweiß
        self.assertTrue(16 <= got["dunkel"] < 75, got)
        ffmpeg("-f", "lavfi", "-t", "1", "-i", "color=s=64x64:r=5", "-c:v", "libx264", self.path("sdr.mkv"))
        self.assertIsNone(FT.run("hdr", self.path("sdr.mkv"), dict(sdr=True))["out"])

    def test_kommentar(self):
        from dubsplice import control as CT, dubs as DU
        write(self.path("a.flac"), np.zeros((4 * SR, 2), np.float32))
        ffmpeg("-f", "lavfi", "-t", "4", "-i", "color=s=64x36:r=5", "-i", self.path("a.flac"), "-map", "0", "-map", "1", "-map", "1", "-c:v", "libx264", "-c:a", "flac", "-metadata:s:a:0", "language=eng", "-metadata:s:a:1", "language=eng", "-disposition:a:0", "default", "-disposition:a:1", "default", self.path("Film.mkv"))
        with mock.patch.object(CT, "voice", return_value=np.ones(9)), mock.patch.object(DU, "kind", return_value="commentary"):
            self.assertEqual(FT.run("comments", self.path("Film.mkv"), {})["lines"], ["Tonspur 1: Hauptspur", "Tonspur 2: Kommentar"])
            r = FT.run("comments", self.path("Film.mkv"), dict(mark=True))
            i = ff.probe(r["out"])["audio"]
            self.assertEqual([(a["title"], a["default"], "comment" in a["flags"]) for a in i], [("", True, False), ("Englisch Kommentar", False, True)])
            self.assertIsNone(FT.run("comments", r["out"], dict(mark=True))["out"])


class Ablauf(Fall):
    def setUp(self):
        super().setUp()
        p = mock.patch.dict(os.environ, APPDATA=self.path("daten"))
        p.start()
        self.addCleanup(p.stop)
        os.mkdir(self.path("F"))

    def film(self, name="Film.mkv"):
        ffmpeg("-f", "lavfi", "-t", "4", "-i", "testsrc=s=64x36:r=25", "-f", "lavfi", "-t", "4", "-i", "sine=300", "-c:v", "libx264", "-c:a", "flac", "-metadata:s:a:0", "language=ger", self.path("F", name))
        return self.path("F", name)

    def test_hintereinander(self):
        """Jeder Schritt baut auf dem vorigen auf, übrig bleibt eine Datei. Schritte ohne Befund werden übersprungen"""
        p = self.film()
        with self.assertRaises(ValueError):
            FW.save(dict(name="x", steps=[dict(tool="sheet")]))
        f = FW.save(dict(name="Mein: Ablauf", steps=[dict(tool="convert", q=dict(format="AC3", keep=False)), dict(tool="crop"), dict(tool="cover", q=dict(title="Titel")), dict(tool="sort", q=dict(first="de"))]))
        r = FW.run(f, p)
        i = ff.probe(r["out"])
        self.assertEqual((os.path.basename(r["out"]), [a["codec"] for a in i["audio"]], i["tags"]["TITLE"], i["audio"][0]["title"]), ("Film - Mein- Ablauf.mkv", ["ac3"], "Titel", "Deutsch Dolby Digital Mono"))
        self.assertIn("keine schwarzen Balken", r["lines"][1])
        self.assertEqual(sorted(os.listdir(self.path("F"))), ["Film - Mein- Ablauf.mkv", "Film.mkv"])
        r = FW.run(FW.save(dict(name="Nichts", steps=[dict(tool="crop")])), p)
        self.assertIsNone(r["out"])

    def test_fehler_laesst_nichts_liegen(self):
        p = self.film()
        f = FW.save(dict(name="A", steps=[dict(tool="convert", q=dict(format="AC3")), dict(tool="cover", q=dict(title="T"))]))
        with mock.patch.dict(FT.TOOLS["cover"], run=mock.Mock(side_effect=RuntimeError("kaputt"))):
            r = FW.run_many(f["id"], [p])
        self.assertEqual((r["outs"], os.listdir(self.path("F"))), ([], ["Film.mkv"]))
        self.assertIn("kaputt", r["lines"][0])

    def test_ordner_ueberwachen(self):
        """Nur neue Dateien, erst wenn sie nicht mehr wachsen, und jede nur einmal"""
        self.film("Alt.mkv")
        f = FW.save(dict(name="A", steps=[dict(tool="cover", q=dict(title="T"))]))
        FW.watch(self.path("F"), f["id"])
        self.assertEqual(FW.due(), [])
        p = self.film("Neu.mkv")
        self.assertEqual(FW.due(), [])                                           # gerade erst gesehen
        with open(p, "ab") as g:
            g.write(b"x")
        old = time.time() - 60
        os.utime(p, (old, old))
        self.assertEqual(FW.due(), [])                                           # seither gewachsen
        self.assertEqual(FW.due(), [(f["id"], p)])
        self.assertEqual(FW.due(), [])
        q = self.film("Neu - A.mkv")                                             # eigenes Ergebnis
        os.utime(q, (old, old))
        self.assertEqual((FW.due(), FW.due()), ([], []))
        FW.drop(f["id"])
        self.assertEqual((FW.watched(), FW.listed()), ([], []))


if __name__ == "__main__":
    main()
