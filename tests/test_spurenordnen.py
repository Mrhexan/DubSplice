"""Spuren vieler Dateien ordnen: weglassen, benennen, Reihenfolge. Nie ohne Ton, Originale nur nach geprüfter neuer Datei ersetzen."""
import os
from unittest import main, mock

from hilfe import Fall, ffmpeg
from dubsplice import cleanup as CU, ff, tracksort as TS


class Spuren(Fall):
    def film(self, name="Film.mkv", twice=False, *more):
        for n, k in (("voll", 400), ("wenig", 5)):
            with open(self.path(n + ".srt"), "w", encoding="utf-8") as f:
                f.write("\n".join(f"{i}\n00:00:0{i // 100},{i % 100 * 10:03d} --> 00:00:0{i // 100},{i % 100 * 10 + 5:03d}\nZeile {i}\n" for i in range(1, k)))
        ffmpeg("-f", "lavfi", "-t", "4", "-i", "color=s=64x36:r=5", "-f", "lavfi", "-t", "4", "-i", "sine=300", "-f", "lavfi", "-t", "4", "-i", "sine=500", "-i", self.path("voll.srt"), "-i", self.path("wenig.srt"),
               "-map", "0", "-map", "1", "-map", "2", "-map", "1", *(["-map", "1"] if twice else []), "-map", "3", "-map", "4", "-c:v", "libx264", "-c:a", "ac3", "-c:s", "srt", "-ac", "2", "-metadata", "title=Geladen von irgendwo.example",
               "-metadata:s:a:0", "language=eng", "-metadata:s:a:0", "title=blub", "-metadata:s:a:1", "language=ger", "-metadata:s:a:2", "language=eng", "-metadata:s:a:2", "title=Director Commentary",
               *(["-metadata:s:a:3", "language=eng", "-metadata:s:a:3", "title=blub"] if twice else []), "-metadata:s:s:0", "language=ger", "-metadata:s:s:1", "language=ger", "-metadata:s:s:0", "NUMBER_OF_FRAMES=399", "-metadata:s:s:1", "NUMBER_OF_FRAMES=4",
               "-disposition:a:0", "default", self.path(name))
        return self.path(name)

    def test_plan(self):
        """Deutsch nach vorn, Kommentar erkannt, die kurze Spur ist Forced"""
        p = TS.plan(self.film(), TS.options(dict(first="de", clean=True)))
        self.assertEqual([x["name"] for x in p["rows"]], ["Deutsch Dolby Digital Stereo", "Englisch Dolby Digital Stereo", "Englisch Kommentar Dolby Digital Stereo", "Deutsch", "Deutsch Forced"])
        self.assertEqual([x["default"] for x in p["rows"]], [True, False, False, False, True])
        self.assertTrue(all(x["keep"] for x in p["rows"]))
        self.assertEqual(p["clean"], ["title"])
        with self.assertRaises(TS.SortError):
            TS.options(dict(audio="klingonisch"))

    def test_keine_standardspur(self):
        """Dann entscheidet der Player. In der neuen Datei ist wirklich keine Spur Standard, „Originalsprache“ und Forced bleiben"""
        src = self.film()
        ffmpeg("-i", src, "-map", "0", "-c", "copy", "-disposition:a:0", "default+original", self.path("Neu.mkv"))
        os.replace(self.path("Neu.mkv"), src)
        o = TS.options(dict(first="de", nodefault=True))
        r = TS.run([TS.plan(src, o)])
        self.assertEqual(r["bad"], [])
        i = ff.probe(self.path("Film - Spuren.mkv"))
        self.assertFalse(any(x["default"] for x in i["audio"] + i["subs"]))
        self.assertEqual((["original" in x["flags"] for x in i["audio"]].count(True), sum(s["forced"] for s in i["subs"])), (1, 1))

    def test_nie_ohne_ton(self):
        p = TS.plan(self.film(), TS.options(dict(audio="fr", comments=False, subs_mode="none")))
        self.assertEqual([x["keep"] for x in p["rows"]], [True, True, False, False, False])
        self.assertIn("deshalb bleiben alle", p["notes"][0])
        # Bleibt in der gewählten Sprache nur ein Kommentar, zählt das nicht als Ton
        with mock.patch.object(TS, "TALK", TS.re.compile("blub|Commentary")):
            p = TS.plan(self.path("Film.mkv"), TS.options(dict(audio="en")))
        self.assertTrue(all(x["keep"] for x in p["rows"] if x["kind"] == "audio"))

    def test_schreiben(self):
        """Die neue Datei folgt dem Plan, danach ist nichts mehr zu tun. Das Original bleibt oder kommt in den Papierkorb."""
        src = self.film()
        o = TS.options(dict(audio="de", subs="de", subs_mode="forced", first="de", video="en", clean=True))
        size = os.path.getsize(src)
        r = TS.run(TS.scan(self.path("."), o))
        self.assertEqual((r["bad"], [os.path.basename(x) for x in r["done"]], os.path.getsize(src)), ([], ["Film - Spuren.mkv"], size))
        i = ff.probe(r["done"][0])
        self.assertEqual([(a["title"], a["default"]) for a in i["audio"]], [("Deutsch Dolby Digital Stereo", True)])
        self.assertEqual([(s["title"], s["forced"], s["default"]) for s in i["subs"]], [("Deutsch Forced", True, True)])
        self.assertEqual((i["video"][0]["lang"], i["tags"].get("TITLE")), ("eng", None))
        self.assertTrue(TS.plan(r["done"][0], o)["same"])
        self.assertEqual(len(TS.find(self.path("."))), 1)                       # Geschriebenes kommt nicht noch einmal dran
        os.remove(r["done"][0])
        gone = []
        with mock.patch.object(CU, "trash", lambda p: (gone.append(p), os.remove(p))):
            r = TS.run(TS.scan(self.path("."), o), replace=True)
        self.assertEqual((r["done"], gone, len(ff.probe(src)["audio"])), ([src], [src], 1))

    def test_original_bleibt_bei_fehler(self):
        """Weicht die neue Datei vom Plan ab, wird sie verworfen und nichts ersetzt"""
        src = self.film()
        plans = TS.scan(src, TS.options(dict(first="de")))
        real = ff.probe
        with mock.patch.object(TS.ff, "probe", lambda p: dict(real(p), audio=[]) if p.endswith(".neu.mkv") else real(p)), mock.patch.object(CU, "trash") as bin_:
            r = TS.run(plans, replace=True)
        self.assertIn("Original ist unverändert", r["bad"][0])
        bin_.assert_not_called()
        self.assertEqual(sorted(x for x in os.listdir(self.path(".")) if x.endswith(".mkv")), ["Film.mkv"])

    def test_doppelte_spur(self):
        """Weg fällt nur, was wirklich dieselben Daten hat"""
        p = TS.plan(self.film(twice=True), TS.options({}))
        self.assertEqual([x["why"] for x in p["rows"] if x["kind"] == "audio"], ["", "", "", "Doppelt vorhanden"])


if __name__ == "__main__":
    main()
