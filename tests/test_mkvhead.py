"""Namen, Sprachen und Kennzeichen direkt im Kopf einer MKV ändern."""
import os
from unittest import main, mock

from hilfe import Fall, ffmpeg
from dubsplice import ff, mkvhead as MH, tracksort as TSO


class Kopf(Fall):
    def film(self, name="Film.mkv", *more):
        with open(self.path("s.srt"), "w", encoding="utf-8") as f:
            f.write("1\n00:00:01,000 --> 00:00:02,000\nHallo\n\n2\n00:00:05,000 --> 00:00:06,000\nDu\n")
        ffmpeg("-f", "lavfi", "-i", "testsrc2=s=128x96:r=25:d=8", "-f", "lavfi", "-i", "sine=300:d=8", "-f", "lavfi", "-i", "sine=500:d=8", "-i", self.path("s.srt"), "-map", "0", "-map", "1", "-map", "2", "-map", "3", "-c:v", "libx264", "-c:a", "aac", "-c:s", "srt",
               "-metadata:s:a:0", "title=X", "-metadata:s:a:0", "language=eng", "-metadata:s:a:1", "language=ger", *more, self.path(name))
        return self.path(name)

    WANT = {("audio", 0): dict(name="Englisch AAC", lang="en", flags=[]), ("audio", 1): dict(name="Deutsch – Größe", lang="de", flags=["default", "original"]), ("sub", 0): dict(name="Deutsch Forced", lang="de", flags=["forced"])}

    def data(self, p):
        return ff.run([ff.FFMPEG, "-v", "error", "-i", p, "-map", "0", "-c", "copy", "-f", "md5", "-"]).stdout

    def test_aendern_ohne_neu_zu_schreiben(self):
        p = self.film()
        size, was, node = os.path.getsize(p), self.data(p), os.stat(p).st_ino
        MH.change(p, self.WANT)
        i = ff.probe(p)
        self.assertEqual([(a["title"], a["lang"], a["default"]) for a in i["audio"]], [("Englisch AAC", "eng", False), ("Deutsch – Größe", "ger", True)])
        self.assertIn("original", i["audio"][1]["flags"])
        self.assertEqual((i["subs"][0]["title"], i["subs"][0]["forced"]), ("Deutsch Forced", True))
        self.assertEqual((os.path.getsize(p), os.stat(p).st_ino, self.data(p)), (size, node, was))
        self.assertEqual([x for x in os.listdir(self.dir) if "kopf" in x], [])
        for n in ("A", "Ein längerer Name als zuvor", "B"):          # mehrmals hintereinander
            MH.change(p, {**self.WANT, ("audio", 0): dict(name=n, lang="fr", flags=["comment"])})
            self.assertEqual((ff.probe(p)["audio"][0]["title"], self.data(p)), (n, was))

    def test_kein_platz(self):
        p = self.film()
        with open(p, "rb") as f:
            was = f.read()
        with self.assertRaises(MH.NoRoom):
            MH.change(p, {**self.WANT, ("audio", 0): dict(name="x" * 5000, lang="en", flags=[])})
        with self.assertRaises(MH.NoRoom):
            MH.change(p, {("audio", 0): self.WANT["audio", 0]})              # Plan nennt nicht alle Spuren
        with open(p, "rb") as f:
            self.assertEqual(f.read(), was)
        with open(self.path("x.mkv"), "wb") as f:
            f.write(b"kein Film" * 99)
        with self.assertRaises(MH.NoRoom):
            MH.change(self.path("x.mkv"), self.WANT)

    def test_zurueck_wenn_etwas_nicht_stimmt(self):
        p = self.film()
        with open(p, "rb") as f:
            was = f.read()
        with mock.patch.object(MH, "_fits", return_value=False), self.assertRaises(MH.NoRoom):
            MH.change(p, self.WANT)
        with open(p, "rb") as f:
            self.assertEqual(f.read(), was)
        with mock.patch.object(MH, "_fits", side_effect=KeyboardInterrupt), mock.patch.object(MH, "restore"), self.assertRaises(KeyboardInterrupt):
            MH.change(p, self.WANT)                                          # mitten drin abgewürgt
        self.assertTrue(MH.restore(p))
        with open(p, "rb") as f:
            self.assertEqual(f.read(), was)

    def test_im_ordnen(self):
        """Ersetzen und nur andere Angaben: derselbe Film bleibt liegen. Fällt etwas weg, wird wie bisher neu geschrieben"""
        p = self.film()
        node = os.stat(p).st_ino
        with mock.patch.object(TSO.CU, "trash") as bin_:
            r = TSO.run([TSO.plan(p, TSO.options(dict(names=True)))], replace=True)
            self.assertEqual((r, os.stat(p).st_ino, bin_.call_count), (dict(done=[p], bad=[], direct=1), node, 0))
            self.assertTrue(TSO.plan(p, TSO.options(dict(names=True)))["same"])
            bin_.side_effect = os.remove
            TSO.run([TSO.plan(p, TSO.options(dict(audio=["de"])))], replace=True)
            self.assertEqual((bin_.call_count, len(ff.probe(p)["audio"])), (1, 1))


if __name__ == "__main__":
    main()
