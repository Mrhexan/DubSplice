"""Untertitel und Kapitel auf eine andere Zeitachse legen, fremde Untertitel am Sprechrhythmus ausrichten."""
import os
import struct
import subprocess
from unittest import main, mock

import numpy as np
from hilfe import Fall, ffmpeg, film, job, movie, run, write
from dubsplice import control as CT, ff, subsync as SS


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
                    self.assertIn(t, text, path)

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


if __name__ == "__main__":
    main()
