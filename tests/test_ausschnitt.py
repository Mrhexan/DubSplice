"""Stellen ganz aus dem Film nehmen: Rechnen mit Zeiten, Schnitt ohne Neukodieren, fertiger Film, Liste „Fertig“ und Editor."""
import json
import os
from unittest import main, mock

import numpy as np
from hilfe import SR, Fall, ff, ffmpeg, film, job, run, write
from dubsplice import cli, cutout as CO, longcut as LC, refill as RF, store as ST, webapp as WA

HZ = 8000


class Zeiten(Fall):
    def test_ordnen_und_zuruecknehmen(self):
        self.assertEqual(CO.clean([[50, 60], [10, 20], [15, 30], [90, 120], [5, 5.1], ["a", 3], [1], None], 100), [[10.0, 30.0], [50.0, 60.0], [90.0, 100.0]])
        self.assertEqual(CO.without([[10, 30], [50, 60]], 15, 55, 100), [[10.0, 15.0], [55.0, 60.0]])
        self.assertEqual(CO.clean("kaputt", 100), [])

    def test_hin_und_zurueck(self):
        xs = [[0.0, 10.0], [50.0, 60.0]]
        self.assertEqual([CO.file_time(xs, t) for t in (5, 10, 30, 55, 60, 70)], [0, 0, 20, 40, 40, 50])
        for t in (0.0, 20.0, 39.0, 45.0):
            self.assertAlmostEqual(CO.file_time(xs, CO.film_time(xs, t)), t)
        self.assertEqual((CO.file_time(None, 7.0), CO.film_time([], 7.0)), (7.0, 7.0))

    def test_anzeige_und_befunde(self):
        segs = [dict(src="de", a=0.0, b=30.0), dict(src="en", a=30.0, b=40.0)]
        self.assertEqual([(s["src"], s["a"], s["b"]) for s in CO.shown(segs, [[10.0, 35.0]])], [("de", 0.0, 10.0), ("gone", 10.0, 35.0), ("en", 35.0, 40.0)])
        items = [dict(title="a", places=[[12.0, 13.0], [36.0, 37.0]]), dict(title="b", places=[[20.0, 20.0]]), dict(title="c", places=[])]
        self.assertEqual([(i["title"], len(i["places"])) for i in CO.left_over(items, [[10.0, 35.0]])], [("a", 1), ("c", 0)])

    def test_vorn_zugeschnitten(self):
        e = dict(start=5.0, gone=[[2.0, 8.0], [20.0, 30.0]])             # die ersten 5 s fehlen schon, bis 8 s kommt der eigene Schnitt dazu
        self.assertEqual([ST.file_time(e, t) for t in (5.0, 8.0, 10.0, 40.0)], [0.0, 0.0, 2.0, 22.0])


class Schnitt(Fall):
    def movie(self, *codec, secs=40):
        """Jede Sekunde ein eigener Ton, jedes Bild trägt seine Zeit als Helligkeit"""
        x = np.concatenate([0.4 * np.sin(2 * np.pi * (300 + 40 * k) * np.arange(HZ) / HZ) for k in range(secs)]).astype(np.float32)
        x = x + np.random.default_rng(1).normal(0, 0.004, len(x)).astype(np.float32)          # damit kein Paket dem anderen gleicht
        raw = self.path("ton.f32")
        x.tofile(raw)
        p, meta = self.path("film.mkv"), self.path("k.txt")
        with open(meta, "w", encoding="utf-8") as f:
            f.write(";FFMETADATA1\n" + "".join(f"[CHAPTER]\nTIMEBASE=1/1\nSTART={a}\nEND={b}\ntitle=Teil {a}\n" for a, b in ((0, 10), (10, 25), (25, secs))))
        srt = self.path("s.srt")
        with open(srt, "w", encoding="utf-8") as f:
            f.write("1\n00:00:02,000 --> 00:00:03,000\nvorn\n\n2\n00:00:30,000 --> 00:00:31,000\nhinten\n")
        ffmpeg("-f", "lavfi", "-i", f"color=black:s=64x48:r=25:d={secs}", "-f", "f32le", "-ar", str(HZ), "-ac", "1", "-i", raw, "-i", srt, "-i", meta, "-map", "0:v", "-map", "1:a", "-map", "1:a", "-map", "2:s", "-map_metadata", "3",
               "-vf", "geq=lum='16+floor(N/5)+mod(N*(X+3*Y)\,5)':cb=128:cr=128", *codec, "-c:a", "ac3", "-ar", "48000", "-c:s", "srt", "-metadata:s:a:0", "language=ger", "-metadata:s:a:1", "language=eng", "-metadata:s:a:1", "title=Original", "-disposition:a:0", "default", "-disposition:a:1", "0", p)
        return p

    def pitch(self, p, t, rel=0):
        x = ff.read_all_mono(p, rel, HZ)
        x = x[int((t - 0.2) * HZ):int((t + 0.2) * HZ)]
        return np.abs(np.fft.rfft(x * np.hanning(len(x)))).argmax() * HZ / len(x)

    def packets(self, p, k):
        r = ff.run([ff.FFPROBE, "-v", "error", "-show_data_hash", "md5", "-select_streams", k, "-show_entries", "packet=pts_time,data_hash", "-of", "csv=p=0", p]).stdout.split()
        return [(x.split(",")[1], float(x.split(",")[0])) for x in r if x[0].isdigit()]

    def light(self, p, t):
        import subprocess
        x = subprocess.run([ff.FFMPEG, "-v", "error", "-i", p, "-map", "0:V:0", "-vf", "fps=25", "-f", "rawvideo", "-pix_fmt", "gray", "-"], capture_output=True, check=True).stdout
        return float(np.frombuffer(x, np.uint8).reshape(-1, 64 * 48)[int(t * 25)].mean())

    def test_bild_ton_untertitel_und_kapitel(self):
        for codec in (("-c:v", "libx264", "-g", "50", "-bf", "2"), ("-c:v", "mpeg2video", "-g", "12", "-bf", "2", "-q:v", "2")):
            p, out = self.movie(*codec), self.path("neu.mkv")
            xs = [list(CO.snap(p, a, b, 40.0)) for a, b in ((0.1, 6.02), (14.3, 20.5))]
            self.assertEqual(xs[0][0], 0.0)
            self.assertTrue(4.0 <= xs[0][1] <= 6.05 and 18.0 <= xs[1][1] <= 20.76, xs)
            n = CO.cut(p, out, xs)
            self.assertAlmostEqual(n, 40 - CO.seconds(xs), delta=0.1)
            for t in (1.5, 5.5, 11.5, 15.5, 22.5):                      # Ton und Bild zeigen denselben Augenblick
                was = CO.film_time(xs, t)
                if min(was % 1, 1 - was % 1) < 0.25:
                    was, t = was + 0.4, t + 0.4
                self.assertAlmostEqual(self.pitch(out, t), 300 + 40 * int(was), delta=6)
                self.assertAlmostEqual(self.pitch(out, t, 1), 300 + 40 * int(was), delta=6)
                self.assertAlmostEqual(self.light(out, t), self.light(p, was), delta=2.1)
            # Jedes Paket wiedererkannt: Ton und Bild sind um genau gleich viel gerückt, vor der Naht steht kein fremdes Bild und danach fehlt keines
            at = {k: {h: t for h, t in x if sum(h == y for y, _ in x) == 1} for k in ("V:0", "a:0") for x in [self.packets(p, k)]}
            for a, b in CO.kept(xs, 40.0):
                mid = CO.file_time(xs, (a + b) / 2)
                by = [np.median([at[k][h] - t for h, t in self.packets(out, k) if h in at[k] and abs(t - mid) < 2]) for k in ("V:0", "a:0")]
                self.assertAlmostEqual(by[0], by[1], delta=0.002)
            self.assertFalse([t for h, t in self.packets(out, "V:0") if h in at["V:0"] and any(a + 0.03 < at["V:0"][h] - 0.09 and at["V:0"][h] < b - 0.09 for a, b in xs)])
            self.assertEqual(ff.run([ff.FFMPEG, "-v", "error", "-i", out, "-f", "null", "-"]).stderr.strip(), "")
            a, b = ff.probe(p), ff.probe(out)
            self.assertEqual([(x["lang"], x["title"], bool(x["default"])) for x in b["audio"]], [(x["lang"], x["title"], bool(x["default"])) for x in a["audio"]])
            self.assertEqual([c["title"] for c in b["chapters"]], ["Teil 0", "Teil 10", "Teil 25"])
            self.assertAlmostEqual(b["chapters"][2]["start"], CO.file_time(xs, 25.0), delta=0.1)
            r = ff.run([ff.FFPROBE, "-v", "error", "-select_streams", "s:0", "-show_entries", "packet=pts_time", "-of", "csv=p=0", out]).stdout.split()
            self.assertEqual(len(r), 1)
            self.assertAlmostEqual(float(r[0].strip(",")), CO.file_time(xs, 30.0), delta=0.15)

    def test_grenzen(self):
        p = self.movie("-c:v", "libx264", "-g", "250", "-sc_threshold", "0")
        self.assertRaisesRegex(CO.CutError, "Schlüsselbild", CO.snap, p, 12.0, 18.0, 40.0)
        self.assertEqual(CO.snap(p, 35.0, 39.9, 40.0), (35.0, 40.0))
        self.assertRaisesRegex(CO.CutError, "nichts übrig", CO.cut, p, self.path("x.mkv"), [[0.0, 38.0]])
        self.assertFalse(os.path.exists(self.path("x.mkv")))


class Editor(Fall):
    def queue(self, **frames):
        from fractions import Fraction
        q = WA.Queue()
        segs = [dict(src="de", a=0.0, b=10.0, d=0.0), dict(src="en", a=10.0, b=20.0), dict(src="de", a=20.0, b=40.0, d=0.0)]
        q.review = dict(job=mock.Mock(mux_mkv=True, loudness=False), res=dict(E_dur=40.0, G_dur=40.0, ratio=Fraction(1), plan=[]), _plain=segs, segs=[dict(s) for s in segs], frames=dict(en_video="film.mkv", en_off=0.0, **frames), rn="Englisch", an="Deutsch", _dir=self.dir)
        q.review["_key"] = None
        return q

    def test_mehrere_bloecke(self):
        """Zwei Blöcke auf einmal, das Ende rückt aufs Schlüsselbild, ein Schritt zurück nimmt alles zurück"""
        q = self.queue()
        with mock.patch("dubsplice.filetools.keyframes", lambda p, a, b: [k for k in (0.0, 9.0, 19.0, 25.0, 33.0) if a <= k <= b]):
            v = q.edit(dict(what="gone", spans=[[0.0, 10.0], [10.0, 20.0]]))
            self.assertEqual((v["gone"], v["took"]), ([[0.0, 19.0]], dict(a=0.0, b=19.0, short=1.0)))
            self.assertIn("herausgeschnitten", v["mine"][0]["text"])
            self.assertEqual(q.undo()["gone"], [])
            v = q.edit(dict(what="gone", a=0.0, b=20.0, after=1))
            self.assertEqual((v["gone"], v["took"]["short"]), ([[0.0, 25.0]], -5.0))
            v = q.edit(dict(what="back", a=0.0, b=25.0))
            self.assertEqual((v["gone"], len(v["mine"])), ([], 2))
            self.assertEqual(q.edit(dict(what="gone", a=26.0, b=32.8))["gone"], [[26.0, 33.0]])          # gleich dahinter: das nächste
            self.assertRaisesRegex(WA.Problem, "nichts übrig", q.edit, dict(what="gone", a=0.0, b=40.0))
            self.assertRaisesRegex(WA.Problem, "Schlüsselbild", q.edit, dict(what="gone", a=10.0, b=18.0))
        self.assertEqual([p["src"] for p in q.edit(dict(what="src", src="sil", spans=[[0.0, 10.0], [20.0, 40.0]]))["pieces"]], ["sil", "en", "sil"])
        for bad in ([], [[1]], [[5.0, 5.1]]):
            self.assertRaises(WA.Problem, q.edit, dict(what="gone", spans=bad))
        q.review["job"].mux_mkv = False
        self.assertRaisesRegex(WA.Problem, "ganzen Film", q.edit, dict(what="gone", a=0.0, b=9.0))


class Fertig(Fall):
    def test_film_ohne_intro(self):
        """Im Projekt gemerkt, erst am Schluss geschnitten; Liste, Zeiten und Werkzeuge kommen damit zurecht, und zurückholen geht"""
        p = mock.patch.dict(os.environ, APPDATA=self.path("daten"))
        p.start()
        self.addCleanup(p.stop)
        en, de = film(3)
        en, de = en[:70 * SR], de[:70 * SR]
        write(self.path("en.flac"), en)
        b, a, out = write(self.path("de.flac"), np.concatenate([de[:30 * SR], de[34 * SR:]])), self.path("film.mkv"), self.path("ziel")
        ffmpeg("-f", "lavfi", "-i", "testsrc=s=160x120:r=25:d=70", "-i", self.path("en.flac"), "-map", "0", "-map", "1", "-c:v", "libx264", "-preset", "ultrafast", "-g", "25", "-c:a", "copy", a)
        os.makedirs(out)
        run(job(a, b, out, mux_mkv=True, out_name="ganz"))
        j = job(a, b, out, mux_mkv=True, out_name="kurz", cut_out=((0.0, 10.0), (50.0, 55.0)))
        r, _ = run(j)
        whole, short = os.path.join(out, "ganz.mkv"), os.path.join(out, "kurz.mkv")
        self.assertAlmostEqual(ff.probe(short)["duration"], 55.0, delta=0.2)
        x, y = ff.read_all_mono(whole, 0, HZ), ff.read_all_mono(short, 0, HZ)
        for t in (12.0, 40.0, 60.0):
            at = CO.file_time(r["res"]["gone"], t)
            w, v = x[int(t * HZ):int((t + 1.5) * HZ)], y[int((at - 0.05) * HZ):int((at + 1.6) * HZ)]
            k = np.correlate(v, w, "valid")
            self.assertAlmostEqual(k.argmax() / HZ - 0.05, 0.0, delta=0.06)
        with open(os.path.join(out, "DubSplice", "kurz.dubsplice.json"), encoding="utf-8") as f:
            pj = json.load(f)
        self.assertEqual((pj["own_gone"], list(pj["job"]["cut_out"])), ([[0.0, 10.0], [50.0, 55.0]], []))
        self.assertTrue(any("Herausgeschnitten: 2 Stellen" in w for w in r["warnings"]), r["warnings"])
        # Liste: Werkzeuge, die auf die Zeit der Projektdatei bauen, sind aus. Der Editor bleibt
        ST.add_history(j, r, 1)
        e, = ST.history()
        self.assertEqual((e["has_project"], e["editable"], e["dur"], [s for s in e["segs"] if s["src"] == "gone"]), (False, True, 70.0, [dict(src="gone", a=0.0, b=10.0), dict(src="gone", a=50.0, b=55.0)]))
        self.assertAlmostEqual(ST.file_time(e, 60.0), 45.0)
        for f in (lambda: LC.load(e["project"]), lambda: RF.job(short, [(20.0, 22.0)])):
            self.assertRaisesRegex(ValueError, "herausgeschnitten", f)
        # Aus dem Projekt neu geschrieben, ohne neue Analyse, gilt es weiter
        run(job(a, b, out, mux_mkv=True, out_name="noch", project_file=e["project"]))
        self.assertAlmostEqual(ff.probe(os.path.join(out, "noch.mkv"))["duration"], 55.0, delta=0.2)

    def test_kommandozeile(self):
        with self.assertRaises(SystemExit):
            cli.main(["--en", "a.mkv", "--de", "b.mkv", "--out", self.dir, "--cut-out", "5-3"])


if __name__ == "__main__":
    main()
