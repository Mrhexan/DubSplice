"""Dateinamen nach den „DL / Multi Audio Release Rules“."""
import unittest

import hilfe                            # noqa: F401 – setzt den Suchpfad
from dubsplice import release as R

HD = dict(width=1920, height=1080, codec_name="h264")


def info(*langs, flags=()):
    return dict(path="", tags={}, subs=[], video=[{}], audio=[dict(rel=i, lang=x, title="", flags=list(flags) if i else []) for i, x in enumerate(langs)])


def name(ref, langs, adj="", opt=None, **k):
    return R.suggest(ref, adj, info(*langs), dict(dict(group="GROUP"), **(opt or {})), stream=HD, **k)


class Namen(unittest.TestCase):
    def test_beispiele_des_regelwerks(self):
        for ref, langs, want in (
                ("Movie.Title.2026.1080p.BluRay.x264-ALT.mkv", ["eng"], "Movie.Title.2026.1080p.BluRay.x264.DL.GERMAN.AI-ADAPT-GROUP"),
                ("Movie.Title.2026.1080p.WEB-DL.mkv", ["eng"], "Movie.Title.2026.1080p.WEB-DL.H.264.DL.GERMAN.AI-ADAPT-GROUP"),
                ("Movie.Title.2026.1080p.BluRay.x264.mkv", ["eng", "ger"], "Movie.Title.2026.MULTi.1080p.BluRay.x264.DL.AI-ADAPT-GROUP")):
            with self.subTest(want):
                r = name(ref, langs)
                self.assertEqual((r["name"], r["missing"]), (want, []))

    def test_nichts_erfinden(self):
        r = name("Mein Film.mkv", ["eng"], opt=dict(group=""))
        self.assertEqual(r["name"], "Mein.Film.1080p.H.264.DL.GERMAN.AI-ADAPT")
        self.assertEqual(r["missing"], ["Videoquelle", "Gruppe", "Jahr"])

    def test_angaben_von_hand_gehen_vor(self):
        r = name("x.1999.WEB.mkv", ["eng"], opt=dict(title="Müllers Büro", year="1986", video_source="DVD", edition="Directors Cut"))
        self.assertEqual(r["name"], "Muellers.Buero.1986.Directors.Cut.1080p.DVD.H.264.DL.GERMAN.AI-ADAPT-GROUP")

    def test_sprachen(self):
        self.assertIn(".GERMAN.AI-ADAPT", name("F.2000.DVD.mkv", ["eng"], keep_orig=False)["name"])
        self.assertNotIn(".DL.", name("F.2000.DVD.mkv", ["eng"], keep_orig=False)["name"])
        r = R.suggest("F.2000.DVD.mkv", "", info("eng", "eng", flags=["comment"]), {}, stream=HD)      # Kommentar zählt nicht als Fassung
        self.assertEqual((r["parts"]["multi"], r["parts"]["dl"]), ("", "DL"))
        r = name("F.2000.DVD.mkv", ["eng", "fre"], tracks=(dict(kind="new", rel=0), dict(kind="audio", rel=1)))
        self.assertEqual((r["parts"]["multi"], r["parts"]["dl"]), ("", "DL"))

    def test_quellen(self):
        for f, v, a in (("F.1998.VHSRip.avi", "VHS", "VHS"), ("F.1998.DVDRip.avi", "DVDRip", "DVD"), ("F.1998.BluRay.REMUX.mkv", "BluRay.REMUX", ""),
                        ("F.1998.WEB-DL.mkv", "WEB-DL", "WEB"), ("F.mkv", "", "")):
            with self.subTest(f):
                self.assertEqual((R.video_source(f), R.audio_source(f)), (v, a))
        self.assertEqual(R.video_source("F.mkv", dict(tags=dict(SOURCE_MEDIUM="DVD"))), "DVD")

    def test_bearbeitung(self):
        for args, tag in (((True, False, False), "AI-MATCH"), ((False, True, False), "AI-SYNC"), ((False, False, True), "AI-EDIT"),
                          ((True, True, False), "AI-ADAPT"), ((True, True, True), "AI-ADAPT"), ((True, True, True, True), "AI-VOICE")):
            self.assertEqual(R.process_tag(*args), tag)

    def test_vorlage(self):
        self.assertEqual(name("F.2000.DVD.mkv", ["eng"], opt=dict(template="{title} {year} [{source}]-{group}"))["name"], "F.2000.[DVD]-GROUP")
        for bad in ("{year}", "{title}.{unsinn}", "{title}/{year}", "{title}.{"):
            with self.subTest(bad), self.assertRaises(ValueError):
                R.check(dict(template=bad))
        for bad in (dict(video_source="CAM"), dict(year="99"), dict(dub_type="x")):
            with self.subTest(bad), self.assertRaises(ValueError):
                R.check(bad)


if __name__ == "__main__":
    unittest.main()
