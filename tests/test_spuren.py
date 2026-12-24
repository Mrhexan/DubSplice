"""Spuren, Kennzeichen, Namen, Kapitel: Beim Zusammenfügen darf nichts verloren gehen."""
import json
import subprocess
from unittest import main

from hilfe import Fall, O, ff, ffmpeg, rich_file
from dubsync import cli, filecheck as FC


def tracks(path, kind="audio"):
    return [(x["lang"], x["title"], sorted(x["flags"])) for x in ff.probe(path)[kind]]


class Spuren(Fall):
    def setUp(self):
        super().setUp()
        self.info = rich_file(self.path("q.mkv"), self.dir)
        ffmpeg("-f", "lavfi", "-i", "sine=440:d=8", "-c:a", "flac", self.path("neu.flac"))
        self.new = [(self.path("neu.flac"), "ger", "Deutsch")]

    def mux(self, subs=(), **k):
        plan = O.plan_tracks(self.info, self.new, subs, **k)
        O.mux_mkv(self.info, self.new, 0.0, self.path("z.mkv"), plan, subs)
        return self.path("z.mkv")

    def test_alles_bleibt(self):
        z = self.mux()
        self.assertEqual(tracks(z), [("ger", "Deutsch", ["default"]), ("eng", "", []), ("eng", "Regisseur", ["comment"])])
        self.assertEqual(tracks(z, "subs"), [("ger", "", ["forced"]), ("eng", "", ["hearing_impaired"]), ("fre", "", [])])
        info = ff.probe(z)
        self.assertEqual([(c["title"], round(c["start"], 1)) for c in info["chapters"]], [("Eins", 0.0), ("Zwei", 4.0)])
        d = json.loads(subprocess.run([ff.FFPROBE, "-v", "error", "-show_format", "-show_streams", "-of", "json", z],
                                      capture_output=True, check=True).stdout)
        self.assertEqual(d["format"]["tags"]["title"], "Mein Film")
        self.assertEqual(d["format"]["tags"]["DATE"], "1991")
        self.assertIn("attachment", [s["codec_type"] for s in d["streams"]])

    def test_neue_forced_spur_wird_standard(self):
        z = self.mux([(self.path("u.srt"), "ger", "Forced", True)])
        self.assertEqual([x[2] for x in tracks(z, "subs")], [["default", "forced"], ["forced"], ["hearing_impaired"], []])

    def test_ohne_originale(self):
        z = self.mux(keep_orig=False)
        self.assertEqual((len(tracks(z)), len(tracks(z, "subs"))), (1, 0))

    def test_original_als_standard(self):
        self.assertEqual([x[2] for x in tracks(self.mux(default_audio=2))], [[], [], ["comment", "default"]])

    def test_auswahl_reihenfolge_und_namen(self):
        z = self.mux(tracks=(dict(kind="audio", rel=1, title="Audiokommentar", default=True), dict(kind="new", title="Synchro"),
                             dict(kind="sub", rel=2, lang="ger", flags=["forced"], default=True)))
        self.assertEqual(tracks(z), [("eng", "Audiokommentar", ["comment", "default"]), ("ger", "Synchro", [])])
        self.assertEqual(tracks(z, "subs"), [("ger", "", ["default", "forced"])])

    def test_auswahl_ohne_neue_spur_behaelt_sie(self):
        A, S = O.plan_tracks(self.info, self.new, tracks=(dict(kind="audio", rel=0), dict(kind="audio", rel=0), dict(kind="sub", rel=9)))
        self.assertEqual([(x["new"], x["rel"]) for x in A], [(0, None), (None, 0)])       # doppelte und falsche Angaben fallen weg
        self.assertEqual((A[0]["flags"], S), (["default"], []))

    def test_name_loeschen(self):
        self.assertEqual(tracks(self.mux(tracks=(dict(kind="new"), dict(kind="audio", rel=1, title=""))))[1][1], "")

    def test_auswahl_wird_geprueft(self):
        ok = O.clean_tracks([dict(kind="new"), dict(kind="sub", rel=0, lang="de", title="  a\n b ", flags=["comment"])], self.info)
        self.assertEqual((ok[1]["lang"], ok[1]["title"], ok[1]["flags"]), ("ger", "a b", ["comment"]))
        for bad in ([dict(kind="audio", rel=0)], [dict(kind="new"), dict(kind="audio", rel=5)], [dict(kind="new")] * 2,
                    [dict(kind="new", flags=["x"])], [dict(kind="new", lang="xx")], [dict(kind="video")]):
            with self.assertRaises(ValueError):
                O.clean_tracks(bad, self.info)

    def test_kommandozeile(self):
        self.assertEqual([(t["kind"], t["rel"], t["default"], t["title"]) for t in cli.parse_tracks("a0=Englisch, neu*,s2=")],
                         [("audio", 0, False, "Englisch"), ("new", 0, True, None), ("sub", 2, False, "")])
        with self.assertRaises(ValueError):
            cli.parse_tracks("neu,b1")

    def test_reparatur_behaelt_kennzeichen(self):
        z = self.mux([(self.path("u.srt"), "ger", "Forced", True)])
        FC.remux(z, self.path("r.mkv"), sep_audio=[1])
        for kind in ("audio", "subs"):
            self.assertEqual(tracks(self.path("r.mkv"), kind), tracks(z, kind))


if __name__ == "__main__":
    main()
