"""Untertitel und Kapitel auf eine andere Zeitachse legen, fremde Untertitel am Sprechrhythmus ausrichten."""
import os
import struct
import subprocess
from unittest import main, mock

import numpy as np
from hilfe import Fall, ffmpeg, film, job, movie, run, write
from dubsplice import adjsubs as AS, control as CT, ff, output as O, subsync as SS, styled as SD


def words_sup(path, cues):
    """Blu-ray-Untertitel mit echtem Text: helle Schrift mit dunklem Rand auf durchsichtigem Grund"""
    from PIL import Image, ImageDraw, ImageFont

    def seg(t, kind, data):
        return b"PG" + struct.pack(">II", int(t * 90000), 0) + bytes([kind]) + struct.pack(">H", len(data)) + data
    out = []
    for n, (a, b, text) in enumerate(cues):
        im = Image.new("L", (640, 100), 3)
        ImageDraw.Draw(im).multiline_text((320, 50), text, fill=2, font=ImageFont.load_default(34), anchor="mm", align="center", stroke_width=2, stroke_fill=1)
        im = np.clip(np.asarray(im), 1, 3)
        rle = b"".join(r.tobytes() + b"\x00\x00" for r in im)
        win = b"\x01\x00" + struct.pack(">HHHH", 40, 360, 640, 100)
        pcs = lambda state, objs: struct.pack(">HHBHBBBB", 720, 480, 0x10, 2 * n, state, 0, 0, objs)
        colours = b"\x00\x00" + bytes([1, 16, 128, 128, 255, 2, 235, 128, 128, 255, 3, 16, 128, 128, 0])
        body = struct.pack(">HBB", 0, 0, 0xC0) + (len(rle) + 4).to_bytes(3, "big") + struct.pack(">HH", 640, 100) + rle
        out += [seg(a, 0x16, pcs(0x80, 1) + struct.pack(">HBBHH", 0, 0, 0, 40, 360)), seg(a, 0x17, win), seg(a, 0x14, colours)]
        out += [seg(a, 0x15, body), seg(a, 0x80, b""), seg(b, 0x16, pcs(0, 0)), seg(b, 0x17, win), seg(b, 0x80, b"")]
    with open(path, "wb") as f:
        f.write(b"".join(out))
    return path


def pgs(path, cues):
    """Kleine Blu-ray-Untertitel (SUP): je Eintrag ein Bild von 8×8 Punkten, das zur Endzeit gelöscht wird."""
    def seg(t, kind, data):
        return b"PG" + struct.pack(">II", int(t * 90000), 0) + bytes([kind]) + struct.pack(">H", len(data)) + data
    out, n = [], 0
    rle = b"".join(b"\x00\x88\x01" + b"\x00\x00" for _ in range(8)) + bytes(80)
    for a, b in cues:
        win = b"\x01\x00" + struct.pack(">HHHH", 20, 20, 8, 8)
        pcs = lambda state, objs: struct.pack(">HHBHBBBB", 160, 90, 0x10, n, state, 0, 0, objs)
        out += [seg(a, 0x16, pcs(0x80, 1) + struct.pack(">HBBHH", 0, 0, 0, 20, 20)), seg(a, 0x17, win), seg(a, 0x14, b"\x00\x00" + bytes([1, 200, 128, 128, 255])),
                seg(a, 0x15, b"\x00\x00\x00\xc0" + struct.pack(">I", len(rle) + 4)[1:] + struct.pack(">HH", 8, 8) + rle), seg(a, 0x80, b"")]
        n += 1
        out += [seg(b, 0x16, pcs(0x00, 0)), seg(b, 0x17, win), seg(b, 0x80, b"")]
        n += 1
    with open(path, "wb") as f:
        f.write(b"".join(out))


def times(path, rel=0):
    """Zeit und Größe aller Pakete einer Untertitelspur."""
    r = subprocess.run([ff.FFPROBE, "-v", "error", "-select_streams", f"s:{rel}", "-show_entries", "packet=pts_time,size", "-of", "csv=p=0", path], capture_output=True, text=True, check=True)
    return [(float(x.split(",")[0]), int(x.split(",")[1])) for x in r.stdout.split()]


class Bilder(Fall):
    SEGS = [dict(src="de", a=0.0, b=30.0, d=5.0), dict(src="en", a=30.0, b=40.0), dict(src="de", a=40.0, b=100.0, d=15.0)]        # 35 bis 55 s gibt es nur in der anderen Fassung

    def test_umrechnen(self):
        for ratio in (1.0, 25 / 24):
            sp = SS.spans(self.SEGS, ratio, 0.5)
            self.assertEqual(len(sp), 2)
            a, b, d = sp[0]
            self.assertAlmostEqual((a - 0.5) * ratio - d, 0.0, delta=0.001)
            self.assertAlmostEqual((b - 0.5) * ratio - d, 30.0, delta=0.001)

    def test_pakete_wandern_mit(self):
        pgs(self.path("u.sup"), [(0, 1), (10, 12), (34, 37), (45, 47), (60, 63)])
        ffmpeg("-copyts", "-i", self.path("u.sup"), "-map", "0:s", "-c", "copy", "-f", "matroska", self.path("u.mks"))
        before = times(self.path("u.mks"))
        n0, n1 = SS.move_images(self.path("u.mks"), 0, "hdmv_pgs_subtitle", self.SEGS, 1.0, 0.0, self.path("neu.mks"))
        self.assertEqual(n0, len(before))
        got = times(self.path("neu.mks"))
        self.assertEqual(n1, len(got))
        big = [round(t, 1) for t, s in got if s >= 80]
        self.assertEqual(big, [0.0, 5.0, 29.0, 45.0][len(big) == 3:], got)                           # der Text bei 45 s gehört zur fehlenden Szene
        gone = sorted({round(t, 1) for t, s in got if s < 80})
        self.assertIn(7.0, gone)
        self.assertTrue(any(29.5 <= t <= 30.05 for t in gone), gone)             # wird spätestens am Ende des Stücks gelöscht
        self.assertIn(48.0, gone)

    def test_kapitel(self):
        ch = [dict(start=t, title=n) for t, n in ((0.0, "Eins"), (20.0, "Zwei"), (45.0, "Fehlt"), (70.0, "Vier"))]
        got = SS.move_chapters(ch, self.SEGS, 1.0, 0.0)
        self.assertEqual([(round(t, 1), n) for t, n in got], [(0.0, "Eins"), (15.0, "Zwei"), (40.0, "Fehlt"), (55.0, "Vier")])
        self.assertEqual(SS.same_chapters([0, 15, 40], [0.5, 16, 90]), 2)

    def test_im_auftrag(self):
        """Der deutsche Ton liegt 2 s später: Untertitel und Kapitel müssen mitwandern."""
        en, de = film(4)
        a = movie(self.path("en.mkv"), en, 3)
        late = np.concatenate([np.zeros(2 * 48000, np.float32), de])[:len(de)]
        b = movie(self.path("de0.mkv"), late, 3)
        words_sup(self.path("u.sup"), [(30, 32, "Eins"), (80, 83, "Zwei")])
        with open(self.path("k.txt"), "w", encoding="utf-8") as f:
            f.write(";FFMETADATA1\n" + "".join(f"[CHAPTER]\nTIMEBASE=1/1\nSTART={x}\nEND={y}\ntitle={n}\n" for x, y, n in ((0, 62, "Anfang"), (62, 150, "Mitte"))))
        ffmpeg("-copyts", "-i", b, "-i", self.path("u.sup"), "-i", self.path("k.txt"), "-map", "0", "-map", "1", "-map_chapters", "2", "-c", "copy", "-metadata:s:s:0", "language=ger", self.path("de.mkv"))
        with mock.patch("dubsplice.ocr.engine", return_value="nachgebildet"), mock.patch("dubsplice.ocr.read", side_effect=lambda images, *k, **kw: ["Eins", "Zwei"][:len(images)]):
            r, log = run(job(a, self.path("de.mkv"), self.path("o"), mux_mkv=True, video_match=False, adj_subs_mode="track", adj_subs_track=0, subs_text=True, save_project=False))
        i = ff.probe(r["output"])
        self.assertEqual(sorted((s["codec"], s["lang"]) for s in i["subs"]), [("hdmv_pgs_subtitle", "ger"), ("subrip", "ger")], log[-30:])
        bild, text = (next(s["rel"] for s in i["subs"] if s["codec"] == c) for c in ("hdmv_pgs_subtitle", "subrip"))
        self.assertEqual([round(t) for t, s in times(r["output"], bild) if s >= 80], [28, 78])
        self.assertEqual([round(t) for t, _ in times(r["output"], text)], [28, 78])
        self.assertEqual([(round(c["start"]), c["title"]) for c in i["chapters"]][:2], [(0, "Anfang"), (60, "Mitte")])


class Gestaltet(Fall):
    HEAD = "[Script Info]\nPlayResX: 640\nPlayResY: 360\n\n[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour\nStyle: Rede,Eigene Schrift,20,&H00FFFFFF\nStyle: Schild,Eigene Schrift,30,&H0000FFFF\n\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"

    def ass(self, name, rows):
        with open(self.path(name), "w", encoding="utf-8") as f:
            f.write(self.HEAD + "".join(f"Dialogue: 0,{SD._time(a)},{SD._time(b)},{s},,0,0,0,,{t}\n" for a, b, s, t in rows))
        return self.path(name)

    def test_zeiten_und_aussehen(self):
        """Stile, Plätze und Zeilen von einem Bild Dauer bleiben. Fehlt der Anfang einer Zeile, fällt nur ihre Bewegung weg, denn die zählt ab Beginn"""
        p = self.ass("a.ass", [(10, 12, "Rede", "Hallo, du\\Nda"), (20, 24, "Schild", "{\\pos(100,50)\\k40}Bar"), (30, 30.04, "Schild", "{\\pos(1,2)}x"), (50, 52, "Rede", "weg"), (60, 61, "Schild", "{\\p1}m 0 0 l 9 9")])
        c = SD.read(p, 0, self.dir)
        self.assertEqual([str(t) for *_, t in c], ["Hallo, du\nda", "Bar", "x", "weg", ""])
        segs = [dict(src="de", a=0.0, b=18.0, d=2.0), dict(src="de", a=19.5, b=40.0, d=2.0), dict(src="de", a=45.0, b=80.0, d=10.0)]
        got = SD.moved(c, segs, 1.0, 0.0)
        self.assertEqual([(round(a, 2), round(b, 2)) for a, b, _ in got], [(8.0, 10.0), (19.5, 22.0), (28.0, 28.04), (50.0, 51.0)])
        self.assertEqual(got[1][2].fields["Text"], "{\\pos(100,50)}Bar")
        SD.write(got, self.path("b.ass"))
        with open(self.path("b.ass"), encoding="utf-8") as f:
            t = f.read()
        self.assertIn("Style: Schild,Eigene Schrift,30,&H0000FFFF", t)
        self.assertIn("Dialogue: 0,0:00:28.00,0:00:28.04,Schild,,0,0,0,,{\\pos(1,2)}x", t)
        self.assertEqual([x[:2] for x in SD.parse(t)], [(round(a, 2), round(b, 2)) for a, b, _ in got])
        self.assertEqual(SD.read(self.ass("c.ass", [(k, k + 1, "Rede", "Text") for k in range(20)]), 0, self.dir), [])          # nichts zu gestalten: einfacher Text wie bisher

    def test_im_auftrag_mit_schrift(self):
        """Die gestaltete Spur der anderen Fassung kommt als ASS in den Film, mit ihrer Schrift. Auf Wunsch als einfacher Text"""
        en, de = film(4)
        a, b = movie(self.path("en.mkv"), en, 3), movie(self.path("de0.mkv"), np.concatenate([np.zeros(2 * 48000, np.float32), de])[:len(de)], 3)
        s = self.ass("u.ass", [(30, 32, "Rede", "Eins"), (80, 83, "Schild", "{\\pos(9,9)}Zwei")])
        with open(self.path("Eigene.ttf"), "wb") as f:
            f.write(b"keine echte Schrift" * 40)
        ffmpeg("-i", b, "-i", s, "-map", "0", "-map", "1", "-c", "copy", "-attach", self.path("Eigene.ttf"), "-metadata:s:t", "mimetype=application/x-truetype-font", "-metadata:s:t", "filename=Eigene.ttf", "-metadata:s:s:0", "language=ger", self.path("de.mkv"))
        for plain, codec in ((False, "ass"), (True, "subrip")):
            r, log = run(job(a, self.path("de.mkv"), self.path("o"), mux_mkv=True, video_match=False, adj_subs_more=(("", 0, "de", ""),), plain_subs=plain, save_project=False, out_name=codec))
            x, = ff.probe(r["output"])["subs"]
            self.assertEqual((x["codec"], [round(t) for t, _ in times(r["output"])], ff.attached(r["output"])), (codec, [28, 78], [] if plain else ["Eigene.ttf"]), log[-20:])
        ffmpeg("-i", self.path("o", "ass.mkv"), "-map", "0:s", "-c", "copy", self.path("n.ass"))
        with open(self.path("n.ass"), encoding="utf-8") as f:
            self.assertIn("{\\pos(9,9)}Zwei", f.read())


class Mehrere(Fall):
    def test_name(self):
        for n, want in (("Film.de.forced.srt", ("de", "forced")), ("Film.1990.eng.SDH.srt", ("en", "sdh")), ("Film (1990) Deutsch.srt", ("de", "")), ("It Came From.srt", (None, "")), ("Film.srt", (None, ""))):
            self.assertEqual(AS.guess(n), want, n)

    def test_viele_auf_einmal(self):
        """Eine Spur der Datei und fünf eigene Dateien, Text und Bild: Alle wandern 2 s mit, jede behält Sprache und Art, Standard ist nur Forced in der Sprache der neuen Spur"""
        en, de = film(4)
        a, b = movie(self.path("en.mkv"), en, 3), movie(self.path("de0.mkv"), np.concatenate([np.zeros(2 * 48000, np.float32), de])[:len(de)], 3)
        names = ["Film.de.srt", "Film.de.forced.srt", "Film.de.sdh.srt", "Film.en.forced.srt"]
        for n in names:
            O.write_srt([(30, 32, n), (80, 83, "Zwei")], self.path(n))
        with open(self.path("Film.fr.srt"), "w", encoding="cp1252") as f:
            f.write("1\n00:00:30,000 --> 00:00:32,000\nÉté\n")
        words_sup(self.path("Film.it.sup"), [(30, 32, "Eins"), (80, 83, "Zwei")])
        ffmpeg("-i", b, "-i", self.path(names[0]), "-map", "0", "-map", "1", "-c", "copy", "-metadata:s:s:0", "language=ger", self.path("de.mkv"))
        self.assertEqual(len(AS.beside(self.path(names[0]))), 5)
        more = [("", 0, "de", "")] + [y for n in [*names, "Film.fr.srt", "Film.it.sup"] for y in AS.parse(self.path(n))]
        self.assertEqual([x[2:] for x in more[1:]], [("de", ""), ("de", "forced"), ("de", "sdh"), ("en", "forced"), ("fr", ""), ("it", "")])
        r, log = run(job(a, self.path("de.mkv"), self.path("o"), mux_mkv=True, video_match=False, adj_subs_more=tuple(more), save_project=False))
        subs = ff.probe(r["output"])["subs"]
        self.assertEqual([(s["lang"], s["title"], "forced" in s["flags"], "hearing_impaired" in s["flags"], s["default"]) for s in subs],
                         [("ger", "Deutsch", False, False, False), ("ger", "Deutsch", False, False, False), ("ger", "Deutsch (Forced)", True, False, True), ("ger", "Deutsch (SDH)", False, True, False),
                          ("eng", "Englisch (Forced)", True, False, False), ("fre", "Französisch", False, False, False), ("ita", "Italienisch", False, False, False)], log[-30:])
        for s in subs:
            got = [round(t) for t, _ in times(r["output"], s["rel"])]
            self.assertEqual(got[0], 28, (s["title"], got))

    def test_zweite_spur_derselben_sprache(self):
        """5.1 und Stereo auf derselben DVD: Die andere Spur wird genannt, Kommentare und andere Sprachen nicht"""
        a = lambda rel, lang, ch, title="", flags=(): dict(rel=rel, lang=lang, channels=ch, title=title, flags=list(flags))
        info = dict(audio=[a(0, "ger", 6), a(1, "ger", 2), a(2, "ger", 2, "Audiokommentar"), a(3, "eng", 2), a(4, "ger", 2, "", ["visual_impaired"])])
        self.assertEqual([x["rel"] for x in ff.twins(info, 0)], [1])
        self.assertEqual(ff.twins(info, 3), [])
        self.assertEqual(ff.twins(dict(audio=[a(0, "und", 6), a(1, "und", 2)]), 0), [])

    def test_angaben(self):
        O.write_srt([(1, 2, "x")], self.path("a.srt"))
        self.assertEqual(AS.parse(self.path("a.srt") + "#en-sdh")[0][2:], ("en", "sdh"))
        self.assertEqual(AS.parse(self.path("a.srt") + "#forced")[0][2:], ("", "forced"))
        with self.assertRaisesRegex(ValueError, "keine Angabe"):
            AS.parse(self.path("a.srt") + "#xx")
        with open(self.path("b.idx"), "w", encoding="utf-8") as f:
            f.write("# VobSub")
        with self.assertRaisesRegex(ValueError, "fehlt die SUB-Datei"):
            AS.look(self.path("b.idx"))


class Rhythmus(Fall):
    def talk(self, dur=1800, seed=1):
        rng, t, cues, v = np.random.default_rng(seed), 5.0, [], np.zeros(int(dur * CT.HZ))
        while t < dur - 10:
            n = rng.uniform(1, 4)
            cues.append((t, t + n, "x"))
            v[int((t + rng.uniform(-.2, .2)) * CT.HZ):int((t + n + rng.uniform(-.3, .2)) * CT.HZ)] = 1
            t += n + (rng.uniform(8, 25) if rng.random() < 0.1 else rng.uniform(0.3, 3))
        return cues, v

    def test_versatz_und_tempo(self):
        cues, v = self.talk()
        fit = SS.align(cues, v, CT.HZ)
        self.assertTrue(fit["sure"])
        self.assertEqual(SS.words(fit), "Die Untertitel passen zum Film.")
        for shift, tempo in ((12.4, 1.0), (-33.0, 1.0), (4.0, 25 / 24)):
            bad = [((a - shift) / tempo, (b - shift) / tempo, x) for a, b, x in cues]
            fit = SS.align(bad, v, CT.HZ)
            self.assertTrue(fit["sure"], fit)
            back = SS.corrected(bad, fit)
            k = len(back) // 2
            self.assertAlmostEqual(back[k][0], [c for c in cues if c[0] >= 0][len(cues) - len(back) + k][0], delta=0.4)

    def test_anderer_schnitt(self):
        """Dem Film, zu dem die Untertitel gehören, fehlt eine Szene, später hat er eine mehr."""
        for seed in (1, 2, 3):
            cues, v = self.talk(2400, seed)
            sub = [(a - k, b - k, x) for a, b, x in cues for k in [0 if a < 900 else 40 if a < 1700 else 28] if not 900 <= a < 940]
            fit = SS.align_cut(sub, v, CT.HZ, SS.align(sub, v, CT.HZ))
            self.assertEqual([round(s) for _, s in fit["parts"]], [0, 40, 28])
            self.assertIn("3 Abschnitte", SS.words(fit))
            true = np.array([a for a, *_ in cues if not 900 <= a < 940])
            back = SS.corrected(sub, fit)
            self.assertGreater(np.mean([np.abs(true - a).min() < 0.5 for a, *_ in back]), 0.97)
            self.assertTrue(all(x[0] <= y[0] for x, y in zip(back, back[1:])))
            self.assertIsNone(SS.align_cut(cues, v, CT.HZ, SS.align(cues, v, CT.HZ)))                       # passt schon: nichts erfinden
            _, other = self.talk(2400, seed + 50)
            self.assertIsNone(SS.align_cut(cues, other, CT.HZ, SS.align(cues, other, CT.HZ)))

    def test_fremde_untertitel(self):
        cues, _ = self.talk(seed=1)
        _, v = self.talk(seed=2)
        fit = SS.align(cues, v, CT.HZ)
        self.assertFalse(fit["sure"], fit)
        self.assertIn("nicht erkennbar", SS.words(fit))
        self.assertIsNone(SS.align(cues[:3], v, CT.HZ))


class BildUntertitel(Fall):
    CUES = [(1.0, 2.5, "Where have you been?"), (3.0, 4.0, "Nobody knows the answer.\nNot even your mother."), (6.0, 8.0, "Then we leave tonight.")]

    def test_bilder_zeiten_und_text(self):
        """Blu-ray- und DVD-Untertitel: Zeiten stimmen, die Schrift ist schwarz auf weiß, und wo es eine Texterkennung gibt, stimmt der Text."""
        from dubsplice import ocr as OC
        try:
            import av                                                       # noqa: F401
        except ImportError:
            self.skipTest("ohne PyAV")
        sup = words_sup(self.path("film.sup"), self.CUES)
        ffmpeg("-copyts", "-i", sup, "-c:s", "dvdsub", self.path("dvd.mkv"))
        for path in (sup, self.path("dvd.mkv")):
            pics = OC.pictures(path, 0)
            self.assertEqual(len(pics), 3, path)
            for (a, b, x), want in zip(pics, self.CUES):
                self.assertAlmostEqual(a, want[0], delta=0.05, msg=path)
                if path == sup:                                             # beim Umwandeln nach DVD kennt ffmpeg das Ende nicht
                    self.assertAlmostEqual(b, want[1], delta=0.05, msg=path)
                self.assertTrue(0.005 < (x < 128).mean() < 0.2, (path, (x < 128).mean()))
            if OC.engine():
                r = OC.convert(path, lang="en")
                with open(r["out"], encoding="utf-8") as f:
                    text = f.read()
                self.assertEqual((r["n"], r["empty"]), (3, 0))
                for _, _, t in self.CUES:
                    if OC.engine() == "windows":                             # diese enge Schrift liest Windows nicht auf den Buchstaben genau, Wörter darf es aber nicht zerteilen
                        import difflib
                        got = max((b.split("\n", 2)[2] for b in text.strip().split("\n\n")), key=lambda b: difflib.SequenceMatcher(None, b, t).ratio())
                        self.assertGreater(difflib.SequenceMatcher(None, got, t).ratio(), 0.9, path)
                        self.assertEqual(len(got.split()), len(t.split()), got)
                        continue
                    self.assertIn(t, text, path)

    def test_wortteile(self):
        """Windows trennte „tonight“ in „tonig ht“. Zusammen kommt nur, was in der kleinen Lesung wirklich ein Wort ist"""
        from dubsplice import ocr as OC
        self.assertEqual(OC._whole("Not even you r mother.\nThen we leave ton ig ht.", "Not even your mother.\nThen we leave tonight"), "Not even your mother.\nThen we leave tonight.")
        self.assertEqual(OC._whole("Is it in side or out?", "inside, in side"), "Is it in side or out?")          # beide Wörter gibt es auch einzeln
        self.assertEqual(OC._whole("It is ten thirty.", "-It Isten thirty. - It ten thirty."), "It is ten thirty.")
        self.assertEqual(OC._whole("No. Body here", "nobody here"), "No. Body here")
        self.assertEqual(OC._smaller(np.full((10, 20), 9, np.uint8), 0.7).shape, (7, 14))
        x = np.full((100, 50), 255, np.uint8)
        x[10:40, 5:9] = x[60:88, 5:9] = x[92:94, 5] = 0
        self.assertEqual((OC._tall(x), OC._tall(x * 0 + 255)), (29, 0))

    def test_ordnen(self):
        from dubsplice import ocr as OC
        # DVD: zeigen bei 0, löschen nach 176 Schritten zu 1024/90000 s
        d = struct.pack(">HHHH", 16, 4, 0, 10) + b"\x01\xff" + struct.pack(">HH", 176, 10) + b"\x02\xff"
        self.assertAlmostEqual(OC._spu_end(d), 2.0, delta=0.01)
        self.assertIsNone(OC._spu_end(d[:3]))
        self.assertEqual(OC.tidy("l'm here.\n- just watch.\n| know", "en"), "I'm here.\n-I just watch.\nI know")
        self.assertEqual(OC.join([(1, 2, "a"), (2.05, 3, "a"), (3, 5, "b"), (4, 6, ""), (4.5, 6, "c")]), [(1, 3, "a"), (3, 4.5, "b"), (4.5, 6, "c")])

    def test_ohne_bilder(self):
        from dubsplice import ocr as OC
        with self.assertRaisesRegex(ValueError, "keine Bild-Untertitel"):
            OC.convert(write(self.path("a.flac"), np.zeros(48000)))



class WindowsLesen(Fall):
    def windows(self, supported=(), profile=True):
        """Nachgebildete Texterkennung: liest aus dem Bild die Zahl im ersten Punkt, je Bild zwei Zeilen in falscher Reihenfolge"""
        from types import SimpleNamespace as NS

        class Engine:
            is_language_supported = staticmethod(lambda x: x in supported)
            try_create_from_language = staticmethod(lambda x: Engine())
            try_create_from_user_profile_languages = staticmethod(lambda: Engine() if profile else None)

            async def recognize_async(self, bitmap):
                word = lambda y: NS(bounding_rect=NS(x=5.0, y=y, width=40.0, height=20.0))
                return NS(lines=[NS(words=[word(40.0)], text="unten"), NS(words=[word(10.0)], text=f"oben {bitmap[0][0]}")])

        class Writer:
            def write_bytes(self, b):
                self.b = b

            def detach_buffer(self):
                return self.b
        return str, NS(GRAY8=0), NS(create_copy_from_buffer=lambda b, form, w, h: (b, w, h)), Engine, Writer

    def test_reihenfolge_und_sprachen(self):
        from dubsplice import ocr as OC
        pics = [np.full((30, 60), n, np.uint8) for n in (7, 9)]
        with mock.patch.object(OC, "_winrt", return_value=self.windows(("de-DE",))):
            self.assertEqual(OC._windows(pics, "de"), ["oben 7\nunten", "oben 9\nunten"])
            self.assertEqual(len(OC._windows(pics, "fr")), 2)                          # Französisch fehlt, eine andere lateinische Sprache liest es auch
            with self.assertRaisesRegex(ValueError, "Chinesisch noch nicht lesen"):
                OC._windows(pics, "zh")
        with mock.patch.object(OC, "_winrt", return_value=self.windows(profile=False)), self.assertRaisesRegex(ValueError, "Zeit und Sprache"):
            OC._windows(pics, "de")

    def test_wirklich_unter_windows(self):
        """Nur auf einem Windows-Rechner: ein Bild mit Schrift lesen, mit der Texterkennung, die Windows mitbringt"""
        import os
        if os.name != "nt":
            self.skipTest("nur unter Windows")
        from PIL import Image, ImageDraw, ImageFont
        from dubsplice import ocr as OC
        self.assertIsNotNone(OC._winrt())
        if not list(OC._winrt()[3].available_recognizer_languages):
            self.skipTest("in diesem Windows ist keine Sprache für die Texterkennung eingerichtet")
        im = Image.new("L", (900, 260), 255)
        d, f = ImageDraw.Draw(im), ImageFont.truetype("arial.ttf", 64)
        d.text((30, 30), "WELCOME HOME", fill=0, font=f)
        d.text((30, 140), "SECOND LINE", fill=0, font=f)
        got = OC.read([np.asarray(im)] * 3, "en", how="windows")
        self.assertEqual([x.upper().split("\n") for x in got], [["WELCOME HOME", "SECOND LINE"]] * 3)

if __name__ == "__main__":
    main()
