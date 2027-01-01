"""Spuren, Kennzeichen, Namen, Kapitel: Beim Zusammenfügen darf nichts verloren gehen."""
import json
import subprocess
from unittest import main, mock

import numpy as np
from hilfe import Fall, O, ff, ffmpeg, rich_file
from dubsplice import aspect as AP, cli, filecheck as FC, pipeline as PL, techinfo as TI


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

    def test_zusammenfuegen_scheitert(self):
        """Erst ohne die Untertitel der Quelle, dann mit neu verpacktem Bild. Geht auch das nicht, bleibt die fertige Tonspur."""
        from types import SimpleNamespace as N
        echt, plan, log, warns = O.mux_mkv, O.plan_tracks(self.info, self.new, ()), [], []
        args = (N(out_dir=self.dir), self.info, self.new, 0.0, self.path("z.mkv"), plan, (), None, N(update=lambda *a: None), None, None, self.dir, "Film", log.append, warns)
        fehler = RuntimeError("ffmpeg-Fehler:\nkaputt")
        with mock.patch.object(O, "mux_mkv", side_effect=[fehler, mock.DEFAULT], wraps=echt):
            PL._join(*args)
        i = ff.probe(self.path("z.mkv"))
        self.assertEqual((len(i["audio"]), len(i["subs"])), (3, 0))                 # Originalton bleibt
        self.assertIn("Untertitel der Quelle", warns.pop())
        with mock.patch.object(O, "mux_mkv", side_effect=[fehler, fehler, mock.DEFAULT], wraps=echt):
            klein = PL._join(*args)
        i = ff.probe(self.path("z.mkv"))
        self.assertEqual((len(i["video"]), len(i["audio"]), len(klein[0])), (1, 1, 1))
        self.assertIn("neu verpackt", warns[0])
        with mock.patch.object(O, "mux_mkv", side_effect=fehler), self.assertRaisesRegex(RuntimeError, "Tonspur ist gerettet"):
            PL._join(*args)
        self.assertEqual(ff.probe(self.path("Film.ger.flac"))["audio"][0]["codec"], "flac")

    def test_gestrecktes_bild(self):
        """Dasselbe Bild mit anderer Kennzeichnung ist gestreckt, ein oben und unten beschnittenes nicht"""
        rng = np.random.default_rng(5)
        full = [np.kron(rng.integers(20, 235, (9, 12)), np.ones((8, 8))).astype(np.float32) for _ in range(8)]
        blur = lambda x: (x + np.roll(x, 1, 0) + np.roll(x, 1, 1) + np.roll(x, 2, 0) + np.roll(x, 2, 1)) / 5
        full = [blur(x) for x in full]
        self.assertTrue(AP.stretched([(x, x + rng.normal(0, 6, x.shape)) for x in full], 16 / 9, 4 / 3)["stretched"])
        cut = [(AP._part(x, 0.75, 0.5, True), x) for x in full]
        self.assertFalse(AP.stretched(cut, 16 / 9, 4 / 3)["stretched"])
        self.assertFalse(AP.stretched([(b, a) for a, b in cut], 4 / 3, 16 / 9)["stretched"])
        self.assertIsNone(AP.stretched(cut, 1.33, 1.37))
        self.assertIsNone(AP.stretched([(x, y) for x, y in zip(full, full[1:])], 16 / 9, 4 / 3))

    def test_seitenverhaeltnis_berichtigen(self):
        for codec, name in (("mpeg2video", "a.mkv"), ("libx264", "b.mkv")):
            ffmpeg("-f", "lavfi", "-i", "testsrc=s=720x576:r=25:d=2", "-f", "lavfi", "-i", "sine=d=2", "-vf", "setdar=16/9", "-c:v", codec, "-c:a", "ac3", self.path(name))
            out = AP.fix(self.path(name), "4:3")
            i, j = ff.probe(self.path(name)), ff.probe(out)
            self.assertAlmostEqual(i["video"][0]["dar"], 16 / 9, places=2)
            self.assertAlmostEqual(j["video"][0]["dar"], 4 / 3, places=2)
            self.assertEqual((j["video"][0]["codec"], len(j["audio"])), (i["video"][0]["codec"], 1))
        info = dict(self.info, aspect="16:9")
        O.mux_mkv(info, self.new, 0.0, self.path("z.mkv"), O.plan_tracks(info, self.new))
        self.assertAlmostEqual(ff.probe(self.path("z.mkv"))["video"][0]["dar"], 16 / 9, delta=0.01)
        with self.assertRaises(ValueError):
            AP.value("breit")

    def test_zuschneiden(self):
        """Fremder Anfang fällt weg, ohne Neukodieren und ohne den Ton zu verschieben."""
        sys_ = lambda a, b, src, **k: dict(src=src, a=a, b=b, **k)
        segs = [sys_(0, 600, "en"), sys_(600, 620, "en", check=1), sys_(620, 5000, "de", d=1.0), sys_(5000, 5030, "en", check=2)]
        self.assertEqual(PL._foreign_ends(segs, 5030), (600.0, 5030.0))
        self.assertEqual(PL._foreign_ends(segs[2:], 5030), (0.0, 5030.0) if segs[2]["a"] < 60 else (620.0, 5030.0))
        self.assertEqual(PL._foreign_ends([sys_(0, 30, "en"), sys_(30, 900, "de", d=0.0)], 900), (0.0, 900.0))
        # alle 2 s ein Schlüsselbild; ab 5 s ein Piepton und ein weißes Bild
        ffmpeg("-f", "lavfi", "-i", "color=black:s=64x64:r=25:d=12", "-f", "lavfi", "-i", "sine=1000:d=12:r=48000", "-vf", "drawbox=c=white:t=fill:enable='gte(t,7)'",
               "-af", "volume=0:enable='lt(t,7)'", "-c:v", "libx264", "-g", "50", "-bf", "2", "-c:a", "ac3", self.path("lang.mkv"))
        at = O.trim(self.path("lang.mkv"), self.path("kurz.mkv"), 5.0, 11.0)
        self.assertAlmostEqual(at, 4.0, delta=0.05)
        i = ff.probe(self.path("kurz.mkv"))
        self.assertAlmostEqual(i["duration"], 7.0, delta=0.3)
        x = ff.read_all_mono(self.path("kurz.mkv"), 0, 8000)
        tone = next(k for k in range(len(x)) if abs(x[k]) > 0.02) / 8000 + i["audio"][0]["start_time"]
        raw = subprocess.run([ff.FFMPEG, "-v", "error", "-i", self.path("kurz.mkv"), "-vf", "format=gray,scale=1:1", "-f", "rawvideo", "pipe:1"], capture_output=True, check=True).stdout
        white = next(k for k, b in enumerate(raw) if b > 128) / 25          # ffmpeg füllt bis zum ersten Bild auf
        self.assertAlmostEqual(tone, white, delta=0.05)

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

    def test_keine_spur_als_standard(self):
        """Auch die erste Tonspur nicht, die ffmpeg sonst von sich aus dazu erklärt. „Originalsprache“ lässt sich setzen"""
        from dubsplice import cli
        t = O.clean_tracks(cli.parse_tracks("neu,a0!"), self.info)
        plan = O.without_default(O.plan_tracks(self.info, self.new, tracks=t))
        O.mux_mkv(self.info, self.new, 0.0, self.path("k.mkv"), plan)
        i = ff.probe(self.path("k.mkv"))
        self.assertFalse(any(x["default"] for x in i["audio"]))
        self.assertEqual(["original" in x["flags"] for x in i["audio"]], [False] * len(self.new) + [True])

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


class Technik(Fall):
    def test_rollen_bei_zwei_dateien(self):
        """Beide Dateien auf einmal hineingezogen: die Reihenfolge spielt keine Rolle, und ohne Anhaltspunkt sagt DubSplice das"""
        f = lambda langs, lines=576, tv=False: dict(langs=langs, lines=lines, tv=tv)
        for ref, adj, sure in ((f(["en"], 480), f(["de"], 1080), True),             # nur eine hat Deutsch: das entscheidet, auch bei schlechterem Bild
                               (f([""], 480), f([""], 0), True), (f(["en"]), f([""]), False), (f([""]), f([None], tv=None) | dict(tv=True), False),
                               (f(["en", "de"], 1080), f(["de"], 576), False)):
            self.assertEqual((TI.roles(ref, adj, "de")[0], TI.roles(adj, ref, "de")[0]), (0, 1), (ref, adj))
            self.assertEqual(TI.roles(ref, adj, "de")[2], sure)
            self.assertTrue(TI.roles(ref, adj, "de")[1])
        self.assertEqual(TI.roles(f(["de"]), f(["de"]), "de"), (0, "", False))

    def make(self, name, size, rate, *extra):
        ffmpeg("-f", "lavfi", "-i", f"testsrc=s={size}:d=2:r={rate}", "-f", "lavfi", "-i", "sine=d=2", "-c:v", "libx264", "-preset", "ultrafast", "-c:a",
               "ac3", "-b:a", "448k", "-pix_fmt", "yuv420p", *extra, self.path(name))
        return TI.read(self.path(name))

    def test_vergleich(self):
        a, b = self.make("a.mkv", "640x480", "24000/1001", "-ac", "6"), self.make("b.mp4", "1920x1080", "25", "-ac", "1")
        c = TI.compare(a, b)
        row = {r["label"]: (r["a"], r["b"]) for r in c["rows"]}
        self.assertEqual(row["Auflösung"], ("640 × 480", "1920 × 1080"))
        self.assertEqual(row["Bilder je Sekunde"], ("23,976", "25"))
        self.assertEqual(row["Dateiformat"], ("MKV", "MP4/MOV"))
        text = " ".join(c["notes"])
        for part in ("vertauscht", "Laufzeiten aber fast gleich", "Seitenverhältnis", "weniger Kanäle"):
            self.assertIn(part, text)
        a["duration"], b["duration"] = 6000.0, 6000.0 * 24000 / 1001 / 25           # PAL: 25 Bilder/s und 4 % kürzer
        self.assertIn("Die anzupassende Fassung läuft wegen der PAL", " ".join(TI.compare(a, b)["notes"]))
        same = TI.compare(a, a)
        self.assertTrue(all(r["same"] for r in same["rows"]))
        self.assertEqual(same["notes"], [])

    def test_hdr_verlust_faellt_auf(self):
        hdr = self.make("h.mkv", "320x240", "25", "-color_trc", "smpte2084", "-color_primaries", "bt2020", "-colorspace", "bt2020nc", "-x264-params",
                        "transfer=smpte2084:colorprim=bt2020:colormatrix=bt2020nc")
        sdr = self.make("s.mkv", "320x240", "25")
        self.assertEqual(hdr["video"]["hdr"], ["HDR"])
        i = ff.probe(self.path("h.mkv"))                    # beim Zusammenfügen bleibt HDR10 erhalten
        new = [(self.path("s.mkv"), "ger", "Neu")]
        O.mux_mkv(i, new, 0.0, self.path("z.mkv"), O.plan_tracks(i, new))
        self.assertEqual(TI.lost_hdr(hdr, TI.read(self.path("z.mkv"))), [])
        self.assertEqual((TI.lost_hdr(hdr, hdr), TI.lost_hdr(hdr, sdr), TI.lost_hdr(sdr, hdr)), ([], ["HDR"], []))


if __name__ == "__main__":
    main()
