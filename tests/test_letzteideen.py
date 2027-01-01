"""DVD-Untertitel ohne Verzeichniseintrag, Namen in der Übersetzung, Leiern am Zeilenton, Raumton, Nachprüfen, Vorspann, eigene Dubs."""
import json
import os
from unittest import main, mock

import numpy as np

from hilfe import SR, Fall, ffmpeg, film, job, movie, run, write
from dubsplice import dvd as D, ff, filetools as FT, moretools as MT, soundtools as TO, store as ST, subtools as SU, translate as TR
from test_tonwerkzeuge import speech, two


class Dvd(Fall):
    def sector(self, kind, sid=0, t=None):
        """Ein DVD-Sektor: Paketkopf, dann ein PES-Paket mit oder ohne Zeitstempel"""
        b = bytearray(2048)
        b[14:18] = bytes((0, 0, 1, kind))
        b[21] = 0x80 if t is not None else 0
        b[22] = 5
        if t is not None:
            v = round(t * 90000)
            b[23:28] = bytes((0x21 | (v >> 29) & 0x0E, (v >> 22) & 0xFF, 1 | (v >> 14) & 0xFE, (v >> 7) & 0xFF, 1 | (v << 1) & 0xFE))
        b[28] = sid
        return bytes(b)

    def test_untertitel_ohne_eintrag(self):
        """Läuft im Strom eine Untertitelspur mit, die das Verzeichnis nicht nennt, kommt sie mit. Einzelne Reste nicht"""
        S = [self.sector(0xE0, t=1.0), self.sector(0xBD, 0x80, 1.0)]
        S += [self.sector(0xBD, 0x20, 2.0 + k) for k in range(4)] + [self.sector(0xBD, 0x23, 10.0 + k) for k in range(5)] + [self.sector(0xBD, 0x25, 30.0)] + [self.sector(0xBD, 0x81, 31.0)]

        class V:
            def read(self, a, b):
                yield b"".join(S[a:b + 1])
        t = dict(cells=[(0, len(S) - 1, 40.0, True)], height=576, palette=["000000"] * 16, subs=[dict(id=0x20, lang="de", extra=0)])
        idx, found = D._subs(V(), t, self.path("."))
        self.assertEqual([(s["id"], s["lang"], s.get("unlisted", False)) for s in found], [(0x20, "de", False), (0x23, None, True)])
        with open(idx, encoding="ascii") as f:
            self.assertEqual(f.read().count("timestamp:"), 9)
        t["subs"] = []
        self.assertEqual([s["id"] for s in D._subs(V(), t, self.path("."))[1]], [0x20, 0x23])


class Namen(Fall):
    def test_namen_bleiben(self):
        src = ["Where is Willow?", "I saw Willow and Harper.", "But Harper left, and Willow cried.", "The big dog ran. I know Harper well."]
        self.assertEqual(TR.names_in(src, "en"), {"Willow", "Harper"})
        out = ["Wo ist Willo?", "Ich sah Weide und Harpar.", "Aber Harper ging, und Willow weinte.", "Der große Hund lief. Ich kenne Harpers gut."]
        self.assertEqual(TR.keep_names(src, out, "en"), ["Wo ist Willow?", "Ich sah Weide und Harper.", "Aber Harper ging, und Willow weinte.", "Der große Hund lief. Ich kenne Harpers gut."])
        self.assertEqual(TR.keep_names(["Das ist Haus und Haus und Haus."], ["That is Hous."], "de"), ["That is Hous."])


class Ton(Fall):
    def test_leiern(self):
        """Der Zeilenton zeigt das Leiern, danach ist er ruhig und die Sprache liegt richtig. Ohne Zeilenton passiert nichts"""
        sr, n = 48000, 100
        t = np.arange(n * sr) / sr
        clean = np.interp(t, np.arange(n * SR) / SR, speech(n)).astype(np.float32) + 0.01 * np.sin(2 * np.pi * 15625 * t)
        at = t + 0.0006 * np.sin(2 * np.pi * 1.1 * t)                              # Leiern mit 1,1 Hz, rund 0,4 %
        i = np.clip(at * sr, 1, len(t) - 3)
        k = i.astype(int)
        f = i - k
        y0, y1, y2, y3 = clean[k - 1], clean[k], clean[k + 1], clean[k + 2]
        bad = y1 + 0.5 * f * (y2 - y0 + f * (2 * y0 - 5 * y1 + 4 * y2 - y3 + f * (3 * (y1 - y2) + y3 - y0)))
        ffmpeg("-f", "f32le", "-ar", str(sr), "-ac", "1", "-i", "pipe:0", self.path("a.flac"), data=bad.astype(np.float32).tobytes())
        r = FT.run("steady", self.path("a.flac"), {})
        self.assertIn("Leiern geglättet", r["text"])
        size = lambda p: 100 * np.percentile(np.abs(TO.wobble(np.frombuffer(ff.run([ff.FFMPEG, "-v", "error", "-i", p, "-f", "s16le", "-ac", "1", "-y", self.path("w.raw")]).stdout.encode() or open(self.path("w.raw"), "rb").read(), np.int16) / 32768, sr, 15625)[0] - 1), 90)
        self.assertGreater(size(self.path("a.flac")), 0.3)
        self.assertLess(size(r["out"]), 0.08)
        self.assertIsNone(FT.run("steady", r["out"], {})["out"])
        ffmpeg("-f", "f32le", "-ar", str(sr), "-ac", "1", "-i", "pipe:0", self.path("ohne.flac"), data=np.random.default_rng(1).normal(size=70 * sr).astype(np.float32).__mul__(0.02).tobytes())
        self.assertIn("kein Zeilenton", FT.run("steady", self.path("ohne.flac"), {})["text"])
        weak = np.random.default_rng(3).normal(size=100 * sr) * 0.05 + 0.0025 * np.sin(2 * np.pi * 15625 * np.arange(100 * sr) / sr)          # schwacher, ruhiger Ton: Rauschen ist kein Leiern
        _, same = TO.wobble(weak, sr, 15625)
        self.assertLess(same, 0.5)

    def test_raumton(self):
        r = np.random.default_rng(2)
        hiss = np.convolve(r.normal(size=40 * SR + 31), np.hanning(32) / 8, "valid")[:40 * SR] * 0.004
        x = speech(40) * (np.arange(40 * SR) % (4 * SR) < 2.5 * SR) + hiss
        y = x.copy()
        for t in (7.0, 15.0, 23.0):
            y[int(t * SR):int((t + 0.6) * SR)] = 0
        write(self.path("a.flac"), two(y))
        g = FT.run("room", self.path("a.flac"), {})
        self.assertIn("3 Löcher", g["text"])
        ff.run([ff.FFMPEG, "-v", "error", "-i", g["out"], "-f", "f32le", "-y", self.path("r.raw")])
        z = np.fromfile(self.path("r.raw"), np.float32).reshape(-1, 2)[:, 0]
        e = lambda a: 20 * np.log10(np.sqrt((a ** 2).mean()) + 1e-9)
        self.assertLess(abs(e(z[int(7.15 * SR):int(7.45 * SR)]) - e(hiss)), 4)
        self.assertLess(np.abs(z[:6 * SR] - y[:6 * SR]).max(), 1e-4)
        write(self.path("b.flac"), two(x))
        self.assertIsNone(FT.run("room", self.path("b.flac"), {})["out"])

    def test_musik_erkennen(self):
        sr = 8000
        t = np.arange(20 * sr) / sr
        chord = sum(np.sin(2 * np.pi * f * t) for f in (220, 277, 330, 440, 554, 660, 880)) * 0.03
        r = np.random.default_rng(1)
        x = np.concatenate([r.normal(size=20 * sr) * 0.03, chord + r.normal(size=20 * sr) * 0.001, r.normal(size=10 * sr) * 0.03])
        got = SU.music(x, sr, np.zeros(int(50 * 31.25)), 31.25)
        self.assertEqual(len(got), 1)
        self.assertTrue(19 <= got[0][0] <= 22 and 38 <= got[0][1] <= 41, got)
        self.assertEqual(SU.music(x, sr, np.ones(int(50 * 31.25)), 31.25), [])


class Filme(Fall):
    def setUp(self):
        super().setUp()
        p = mock.patch.dict(os.environ, APPDATA=self.path("daten"))
        p.start()
        self.addCleanup(p.stop)
        os.mkdir(self.path("F"))

    def test_nachpruefen(self):
        """Eine Originalstelle, die viel stärker angehoben wurde als ähnlich laute Szenen, wird genannt. Neu geschrieben wird mit berichtigtem Projekt"""
        r = np.random.default_rng(1)
        o = r.normal(size=300 * SR) * 0.004
        o[100 * SR:130 * SR] *= 10                                                  # laute Szenen, die die Fassung kaum anhebt
        o[200 * SR:215 * SR] *= 10
        d = o * 5
        d[100 * SR:130 * SR] = o[100 * SR:130 * SR] * 1.2
        d[200 * SR:215 * SR] = o[200 * SR:215 * SR] * 5                              # eingesetzt mit der Anhebung der leisen Umgebung
        for n, x in (("d", d), ("o", o)):
            write(self.path(n + ".flac"), np.clip(x, -1, 1).astype(np.float32))
        ffmpeg("-f", "lavfi", "-t", "300", "-i", "color=s=64x36:r=1", "-i", self.path("d.flac"), "-i", self.path("o.flac"), "-map", "0", "-map", "1", "-map", "2", "-c:v", "libx264", "-c:a", "flac", self.path("F", "Film.mkv"))
        segs = [dict(src="de", a=0.0, b=200.0, d=0.0), dict(src="en", a=200.0, b=215.0, gain=14.0), dict(src="de", a=215.0, b=300.0, d=0.0)]
        with open(self.path("F", "Film.dubsplice.json"), "w", encoding="utf-8") as f:
            json.dump(dict(job=dict(en_path="x", en_track=0, de_path="y", de_track=0, out_dir=""), segs=segs), f)
        g = FT.run("review", self.path("F"), {})
        self.assertIn("Bei 1 lohnt sich ein neuer Lauf", g["text"])
        self.assertIn("bei 0:03:20", g["lines"][0])
        seen = {}

        def job(j, *a, **k):
            with open(j.project_file, encoding="utf-8") as f:
                seen.update(json.load(f), name=j.out_name)
            return dict(output=self.path("F", "Film neu.mkv"))
        with mock.patch("dubsplice.pipeline.run_job", job):
            FT.run("review", self.path("F"), dict(fix=True))
        self.assertEqual((seen["name"], seen["segs"][1]["gain_manual"]), ("Film neu", True))
        self.assertLess(seen["segs"][1]["gain"], 6)
        self.assertEqual(sorted(os.listdir(self.path("F"))), ["DubSplice", "Film.dubsplice.json", "Film.mkv"])
        self.assertEqual(os.listdir(self.path("F", "DubSplice")), ["Film neu.dubsplice.json"])
        segs[1]["gain_manual"] = True                                                # selbst eingestellt: bleibt
        self.assertEqual(MT.loud(self.path("F", "Film.mkv"), segs), [])

    def test_verlorener_synchronton(self):
        """Wegen einer kleinen Überschneidung lief das ganze Stück im Original: wird genannt und ohne neue Analyse zurückgeholt, außer jemand wollte es so"""
        base = [dict(src="de", a=0.0, b=60.0, d=0.0), dict(src="de", a=60.0, b=90.0, d=-0.6), dict(src="de", a=90.0, b=120.0, d=5.0)]
        d = dict(base=base, segs=[dict(base[0]), dict(src="en", a=60.0, b=90.0, gain=3.0), dict(base[2])], answers=[],
                 checks=[dict(id=1, kind="dup", a=60.0, b=90.0, default="en", choice="en", detail="Derselbe Teil von Deutsch (0.6 s) wird auch bei 0:00:00 verwendet; hier passt er schlechter")])
        self.assertEqual(MT.thrown(dict(d, answers=[["c1", dict(kind="check")]])), [])                      # selbst entschieden
        self.assertEqual(MT.thrown(dict(d, checks=[dict(d["checks"][0], detail="Derselbe Teil von Deutsch (20.0 s) wird auch …")])), [])
        with self.assertRaises(FileNotFoundError):                                                         # ohne Quellen kein Beleg
            MT.proven(dict(d, ratio=[1, 1], job=dict(en_path="weg.mkv", de_path="weg2.mkv")))
        self.assertAlmostEqual(MT.restore(d), 29.4, delta=0.01)
        self.assertEqual([(s["src"], round(s["a"], 2), round(s["b"], 2)) for s in d["segs"]], [("de", 0, 60), ("en", 60, 60.6), ("de", 60.6, 90), ("de", 90, 120)])
        self.assertEqual(MT.thrown(d), [])                                                                 # erledigt

    def test_antworten_auswerten(self):
        """Ein Vorschlag, den fast alle zurücknehmen, steht oben, eine nie geänderte Frage heißt unnötig, dasselbe Projekt zählt nur einmal"""
        opts = [dict(key="base", label="Deutsch behalten"), dict(key="en", label="Englisch-Ton nehmen")]
        for n in (1, 2):
            checks = [dict(id=k, title="Doppelt verwendet", a=10.0 * k, b=10.0 * k + 5, opts=opts, default="en", choice="base") for k in range(n + 1)]
            said = [[f"c{c['id']}", dict(kind="check", t=c["a"], title=c["title"])] for c in checks] + [[f"s{k}", dict(kind="ok", t=float(k), title=f"Die Lautstärke springt um {k} dB")] for k in range(6)]
            for name in (f"P{n}", f"P{n} Kopie"):
                with open(self.path("F", name + ".dubsplice.json"), "w", encoding="utf-8") as f:
                    json.dump(dict(segs=[1] * n, checks=checks, answers=said), f)
        r = FT.run("lessons", self.path("F"), {})
        self.assertIn("2 Projekte", r["text"])
        self.assertIn("Bei 1 Meldungen", r["text"])
        self.assertIn("Vorschlag: Englisch-Ton nehmen: 0 Mal so gelassen, 5 Mal geändert. Vorschlag meist falsch", r["lines"][0])
        self.assertIn("springt um … dB: 12 Mal so gelassen, 0 Mal geändert. Frage vermutlich unnötig", r["lines"][-1])

    def test_titel_im_vorspann(self):
        """Der gelesene Titel zählt nur mit passender Laufzeit, und nur, wenn er fast allein auf dem Bild steht"""
        from dubsplice import imdb as IM
        films = {"night harbor": dict(id="tt1", title="Night Harbor", orig="Night Harbor", de="Nachthafen", year=1991, mins=94), "paradise": dict(id="tt2", title="Paradise", orig="Paradise", de="", year=1982, mins=94)}
        with mock.patch.object(IM, "lookup", lambda x, y="", s=None: films.get(IM.norm(x))):
            shown = [(10.0, ["Acme Pictures presents"]), (30.0, ["NIGHT", "HARBOR"]), (60.0, ["John Miller", "Paradise", "Ann Lee", "Bob Ray", "Cy Dee"])]
            self.assertEqual(MT.by_title(shown, 94 * 60)[0]["id"], "tt1")
            self.assertEqual(MT.by_title(shown, 94 * 60 * 24 / 25)[0]["id"], "tt1")
            self.assertIsNone(MT.by_title(shown, 120 * 60))
            self.assertEqual(MT.by_title(shown, 94 * 60, 1990)[0]["id"], "tt1")
            self.assertIsNone(MT.by_title(shown, 94 * 60, 1975))                      # das Jahr im Kürzel widerspricht
            self.assertIsNone(MT.by_title([(900.0, ["Night Harbor"])], 94 * 60))

    def test_aus_eigenen_dubs_lernen(self):
        """Erst ab zwei Dubs, nur Arten der Abweichung, nie ein Name. Derselbe Vergleich zählt nicht doppelt"""
        row = lambda a, why: dict(a=a, b=a + 5.0, why=why)
        MT.learn(("Geheim A.mkv", "Geheim B.mkv"), [row(1, "A liegt 0,12 s früher"), row(9, "A liegt 0,30 s früher")], 5000)
        self.assertEqual(MT.habits(), [])
        MT.learn(("Geheim A.mkv", "Geheim B.mkv"), [row(1, "A liegt 0,12 s früher")], 5000)
        self.assertEqual(MT.habits(), [])
        MT.learn(("Zwei A.mkv", "Zwei B.mkv"), [row(1, "A liegt 0,08 s früher"), row(3, "Nur in A ist Sprache")], 5000)
        self.assertEqual(MT.habits(), ["In 2 von 2 deiner Dubs, zusammen 2 Mal (10 s): A liegt … s früher"])
        self.assertNotIn("Geheim", json.dumps(ST._read(MT.LEARN)))


class GleichLaut(Fall):
    def test_neue_spur_so_laut_wie_das_original(self):
        """Die Synchronfassung ist viel leiser. Ein Klick schreibt den Film daneben neu, der bisherige bleibt, und danach sind beide gleich laut"""
        en, de = film(4)
        a = movie(self.path("a.mkv"), en, 3)
        b = write(self.path("b.flac"), de * 0.1)
        r, _ = run(job(a, b, self.path("F"), mux_mkv=True, out_name="Film"))
        p = self.path("F", "DubSplice", "Film.dubsplice.json")
        size = os.path.getsize(r["output"])
        x = MT.level(p)
        self.assertEqual((os.path.basename(x["out"]), os.path.getsize(r["output"])), ("Film - gleich laut.mkv", size))
        self.assertLess(x["was"], -10)
        self.assertLess(abs(x["now"]), 1.5, x)
        self.assertRegex(MT.told_level(x), r"war die neue Spur \d+ dB leiser, jetzt ist sie")
        with self.assertRaisesRegex(ValueError, "gibt es schon"):
            MT.level(p)
        os.remove(b)
        os.remove(x["out"])
        with self.assertRaisesRegex(ValueError, "b.flac liegt nicht mehr"):
            MT.level(p)


if __name__ == "__main__":
    main()
