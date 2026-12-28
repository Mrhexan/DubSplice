"""Kleine Werkzeuge für einzelne Dateien: Jedes schreibt eine neue Datei und lässt die Quelle, wie sie ist."""
import builtins
import hashlib
import json
import os
from unittest import main, mock

import numpy as np

from hilfe import SR, Fall, ffmpeg, write
from dubsplice import ff, filetools as FT, soundfix as SX


def noise(secs, seed=1):
    r = np.random.default_rng(seed)
    x = r.standard_normal(int(secs * SR)) * np.repeat(r.uniform(0.01, 0.2, int(secs * 4) + 1), SR // 4)[:int(secs * SR)]
    return np.stack([x, x], 1).astype(np.float32)


class Werkzeuge(Fall):
    def setUp(self):
        super().setUp()
        self.ton = noise(20)
        write(self.path("a.flac"), self.ton)
        write(self.path("b.flac"), noise(20, 2))
        with open(self.path("u.srt"), "w", encoding="utf-8") as f:
            f.write("1\n00:00:02,000 --> 00:00:04,000\nHallo\n\n2\n00:00:12,000 --> 00:00:14,000\nTschüss\n")
        ffmpeg("-f", "lavfi", "-t", "20", "-i", "testsrc=s=160x90:r=25", "-i", self.path("a.flac"), "-i", self.path("b.flac"), "-i", self.path("u.srt"), "-map", "0", "-map", "1", "-map", "2", "-map", "3", "-c:v", "libx264", "-g", "25", "-pix_fmt", "yuv420p",
               "-c:a", "flac", "-c:s", "srt", "-metadata:s:a:0", "language=ger", "-metadata:s:a:1", "language=eng", "-metadata:s:s:0", "language=ger", self.path("Film.mkv"))
        self.film = self.path("Film.mkv")
        with open(self.film, "rb") as f:
            self.mark = hashlib.md5(f.read()).hexdigest()

    def tearDown(self):
        with open(self.film, "rb") as f:
            self.assertEqual(hashlib.md5(f.read()).hexdigest(), self.mark, "Die Quelle wurde verändert")
        self.assertEqual([x for x in os.listdir(self.path(".")) if ".neu" in x or x.startswith("_")], [])
        super().tearDown()

    def go(self, tool, **q):
        return FT.run(tool, self.film, q)

    def lag(self, path, rel=0, ref=None):
        """So viele Millisekunden kommt der Ton später als in der Quelle"""
        x, y = SX._mono(path, rel, 8000)[:, 0], (SX._mono(ref or self.film, 0, 8000)[:, 0])
        n = 1 << 19
        c = np.fft.irfft(np.fft.rfft(x, n) * np.conj(np.fft.rfft(y, n)))
        k = int(c.argmax())
        return (k if k < n // 2 else k - n) / 8

    def test_kapitel(self):
        r = self.go("chapters", chapters="0:00 Anfang\n0:07.5 Mitte = gut; #1\n\n0:15 Ende")
        self.assertEqual([(c["start"], c["title"]) for c in ff.probe(r["out"])["chapters"]], [(0.0, "Anfang"), (7.5, "Mitte = gut; #1"), (15.0, "Ende")])
        self.assertEqual(FT.chapters_read(r["out"], "read").splitlines(), ["0:00:00 Anfang", "0:00:07.5 Mitte = gut; #1", "0:00:15 Ende"])
        x = self.go("chapters", chapters="0:07.3 eins\n0:07.6 zwei")["out"]          # dicht beieinander, wie an eingesetzten Stellen
        self.assertEqual(len(ff.probe(FT.run("chapters", x, dict(chapters=FT.chapters_read(x, "read")))["out"])["chapters"]), 2)
        c = ff.probe(FT.run("trim", r["out"], dict(start="0:05", end="0:14"))["out"])["chapters"]        # Kapitel wandern mit, was abgeschnitten ist, fällt weg
        self.assertEqual([(round(k["start"], 1), k["title"]) for k in c], [(0.0, "Anfang"), (2.5, "Mitte = gut; #1")])
        self.assertEqual(len(ff.probe(self.go("chapters", chapters="")["out"])["chapters"]), 0)
        for bad in ("Unsinn", "9:00:00 Zu spät", "0:01 a\n0:01 b"):
            with self.assertRaises(ValueError):
                self.go("chapters", chapters=bad)

    def test_kapitel_vorschlagen(self):
        with mock.patch.object(FT.ff, "probe", lambda p, real=ff.probe: dict(real(p), duration=2000.0)):
            self.assertEqual(FT.chapters_read(self.film, "every").splitlines(), ["0:00:00 Kapitel 1", "0:10:00 Kapitel 2", "0:20:00 Kapitel 3", "0:30:00 Kapitel 4"])
            self.assertEqual(len(FT.chapters_read(self.film, "scenes").splitlines()), 4)

    def test_ton_verschieben(self):
        """Auf die Millisekunde, nach vorn und nach hinten, nur die gewählte Spur"""
        for ms in (250, -120):
            r = self.go("shift", track=1, ms=ms)
            i = ff.probe(r["out"])
            late = (i["audio"][0]["start_time"] - i["video"][0]["start_time"]) * 1000
            self.assertAlmostEqual(late, ms, delta=2)
            self.assertAlmostEqual((i["audio"][1]["start_time"] - i["video"][0]["start_time"]) * 1000, 0, delta=2)
        with self.assertRaises(ValueError):
            self.go("shift", ms="viel")

    def test_umwandeln(self):
        r = self.go("convert", track=2, format="AC3")
        i = ff.probe(r["out"])
        self.assertEqual([(a["codec"], a["lang"], a["default"]) for a in i["audio"]], [("ac3", "eng", True), ("flac", "ger", False), ("flac", "eng", False)])
        self.assertEqual((i["audio"][0]["title"], len(i["subs"])), ("Englisch Dolby Digital Stereo", 1))
        self.assertAlmostEqual(self.lag(r["out"], 0, self.path("b.flac")), 0, delta=0.3)
        self.assertEqual(len(ff.probe(self.go("convert", track=2, format="AAC", keep=False)["out"])["audio"]), 2)
        self.assertTrue(self.go("convert", format="MP3", alone=True)["out"].endswith("Film - MP3.mp3"))

    def test_verzoegerung_des_encoders(self):
        """Was die Messung ergibt, wird vorn abgeschnitten. Neue ffmpeg gleichen selbst aus, dann ist nichts zu tun"""
        FT._late.clear()
        self.assertEqual(FT.on_time("FLAC", 2, 48000), [])
        FT._late["AC3", 2, SR] = 256 / SR
        self.assertIn("atrim=start=", FT.on_time("AC3", 2, SR)[0])
        r = self.go("convert", track=2, format="AC3")
        moved = self.lag(r["out"], 0, self.path("b.flac"))
        FT._late.clear()
        real = FT.on_time("AC3", 2, SR)
        self.assertAlmostEqual(abs(moved), 0 if real else 256 / SR * 1000, delta=0.5)

    def test_einpassen(self):
        """Eine PAL-schnelle Tonspur wird verlangsamt und liegt danach richtig"""
        ffmpeg("-i", self.path("a.flac"), "-af", f"asetrate={round(SR * FT.PAL)},aresample={SR}", self.path("schnell.flac"))
        r = self.go("fit", file=self.path("schnell.flac"), lang="de")
        self.assertIn("verlangsamt", r["text"])
        self.assertLess(abs(self.lag(r["out"])), 3)
        write(self.path("kurz.flac"), self.ton[:12 * SR])
        with self.assertRaisesRegex(ValueError, "fehlen Szenen"):
            self.go("fit", file=self.path("kurz.flac"))

    def test_gleich_laut(self):
        os.mkdir(self.path("serie"))
        for n, g in (("1", 1.0), ("2", 0.2)):
            write(self.path("t.flac"), noise(12) * g)
            ffmpeg("-f", "lavfi", "-t", "12", "-i", "color=s=64x36:r=5", "-i", self.path("t.flac"), "-map", "0", "-map", "1", "-c:v", "libx264", "-c:a", "flac", self.path("serie", f"Folge {n}.mkv"))
        r = FT.run("louder", self.path("serie"), dict(lufs=-26))
        lauf = lambda p: float(FT.re.findall(r"I:\s+(-?[\d.]+) LUFS", ff.run([ff.FFMPEG, "-hide_banner", "-i", p, "-map", "0:a:0", "-af", "ebur128", "-f", "null", "-"]).stderr)[-1])
        self.assertTrue(r["outs"])
        for p in r["outs"]:
            self.assertAlmostEqual(lauf(p), -26, delta=1.2)
        self.assertEqual(FT.run("louder", self.path("serie"), dict(lufs=-26, look=True))["outs"], [])

    def test_herausziehen_und_einsetzen(self):
        a, s = self.go("extract", kind="audio", track=2)["out"], self.go("extract", kind="subs", track=1)["out"]
        self.assertEqual((os.path.basename(a), os.path.basename(s)), ("Film.en.flac", "Film.de.srt"))
        i = ff.probe(self.go("add", file=a, title="Neu")["out"])
        self.assertEqual([(x["lang"], x["title"]) for x in i["audio"]][:1], [("eng", "Neu")])
        os.rename(s, self.path("Film.fr.forced.srt"))
        i = ff.probe(self.go("add", file=self.path("Film.fr.forced.srt"))["out"])
        self.assertEqual([(x["lang"], x["forced"]) for x in i["subs"]], [("ger", False), ("fre", True)])
        with self.assertRaises(ValueError):
            self.go("extract", track=9)

    def test_schneiden(self):
        """Der Anfang liegt auf einem Schlüsselbild davor, Bild und Ton bleiben zusammen"""
        r = self.go("trim", start="0:05.6", end="0:15")
        i = ff.probe(r["out"])
        self.assertAlmostEqual(i["duration"], 10.0, delta=0.4)
        self.assertAlmostEqual((i["audio"][0]["start_time"] - i["video"][0]["start_time"]) * 1000, -self.lag(r["out"]) - 5000, delta=3)
        with self.assertRaises(ValueError):
            self.go("trim")
        self.assertEqual([round(FT.landing(self.film, t), 2) for t in (0, 5.6, 6.0, 99)], [0.0, 5.0, 6.0, 19.0])

    def test_tonkurve(self):
        """Stille ist flach, Lautes hoch, und die Zeiten stimmen"""
        x = np.zeros((20 * SR, 2), np.float32)
        x[5 * SR:10 * SR] = 0.5
        write(self.path("k.flac"), x * np.sin(np.arange(20 * SR) / 20)[:, None].astype(np.float32))
        v = FT.peaks(self.path("k.flac"), 0, 20, 20)
        self.assertTrue(min(v[5:10]) > 0.8 and max(v[:4] + v[11:]) == 0, v)                # an der Kante klingt der Filter einen Augenblick nach
        self.assertEqual(max(FT.peaks(self.path("k.flac"), 10.1, 19, 50)), 0)
        self.assertEqual(FT.peaks(self.path("k.flac"), 90, 99, 10), [0] * 10)

    def test_teilen_und_verbinden(self):
        r = self.go("split", at="0:10")
        self.assertEqual(len(r["outs"]), 2)
        self.assertAlmostEqual(sum(ff.probe(p)["duration"] for p in r["outs"]), 20.0, delta=0.5)
        j = FT.run("join", r["outs"][0], dict(file=r["outs"][1]))
        self.assertAlmostEqual(ff.probe(j["out"])["duration"], 20.0, delta=0.5)

    def test_clip_und_uebersicht(self):
        i = ff.probe(self.go("snippet", start="0:05", secs=3)["out"])
        self.assertEqual((i["video"][0]["codec"], i["audio"][0]["codec"], round(i["duration"])), ("h264", "aac", 3))
        with open(self.go("sheet", count=4)["out"], encoding="utf-8") as f:
            t = f.read()
        self.assertEqual((t.count("<figure>"), "160 × 90" in t, "http" in t.replace("http-equiv", "")), (4, True, False))

    def test_balken(self):
        """Eingebrannte Ränder verschwinden ohne Neukodieren, ohne Ränder passiert nichts"""
        ffmpeg("-f", "lavfi", "-t", "6", "-i", "testsrc=s=160x64:r=10", "-vf", "pad=160:120:0:28:black", "-c:v", "libx264", "-pix_fmt", "yuv420p", self.path("Balken.mkv"))
        r = FT.run("crop", self.path("Balken.mkv"), {})
        v = ff.probe(r["out"])["video"][0]
        self.assertEqual((v["width"], v["height"]), (160, 64))
        with self.assertRaisesRegex(ValueError, "keine schwarzen Balken"):
            self.go("crop")

    def test_halbbilder(self):
        ffmpeg("-f", "lavfi", "-t", "12", "-i", "mandelbrot=s=320x240:r=25", "-c:v", "libx264", "-pix_fmt", "yuv420p", self.path("Voll.mkv"))
        self.assertIn("Lauter Vollbilder", FT.run("fields", self.path("Voll.mkv"), {})["text"])
        ffmpeg("-f", "lavfi", "-t", "12", "-i", "testsrc2=s=320x240:r=50", "-vf", "tinterlace=interleave_top,fieldorder=tff", "-c:v", "libx264", "-flags", "+ildct+ilme", "-x264opts", "tff=1", "-pix_fmt", "yuv420p", self.path("Halb.mkv"))
        r = FT.run("fields", self.path("Halb.mkv"), dict(fix=True))
        self.assertIn("Halbbildern", r["text"])
        self.assertIn("Lauter Vollbilder", FT.run("fields", r["out"], {})["text"])

    def test_vergleich_und_geraet(self):
        r = self.go("compare", file=self.path("a.flac"))
        self.assertEqual(r["table"]["head"][1:], ["Film.mkv", "a.flac"])
        r = self.go("device", device="tv")
        self.assertIn("haken", r["text"])
        self.assertTrue(any("Tonspur 1 (FLAC)" in x and "läuft beim Öffnen" in x for x in r["lines"]))

    def test_pruefsummen(self):
        """Kopie prüfen: Verändertes und Fehlendes wird genannt, die Liste führt nie aus dem Ordner hinaus"""
        os.mkdir(self.path("ordner"))
        for n in ("a", "b", "c"):
            with open(self.path("ordner", n + ".bin"), "wb") as f:
                f.write(n.encode() * 1000)
        FT.run("sums", self.path("ordner"), {})
        self.assertIn("Alle 3", FT.run("sums", self.path("ordner"), dict(mode="check"))["text"])
        with open(self.path("ordner", "a.bin"), "ab") as f:
            f.write(b"x")
        os.remove(self.path("ordner", "b.bin"))
        with open(self.path("ordner", "dubsplice-pruefsummen.sha256"), "a", encoding="utf-8") as f:
            f.write("0" * 64 + "  ../Film.mkv\n")
        self.assertEqual(FT.run("sums", self.path("ordner"), dict(mode="check"))["lines"], ["Verändert oder beschädigt: a.bin", "Fehlt: b.bin"])

    def test_notfall(self):
        """Unlesbare Blöcke werden mit Nullen gefüllt und genannt, der Rest bleibt gleich"""
        self.assertIn("vollständig", self.go("rescue")["text"])
        real, bad = builtins.open, (40960, 45056)

        def broken(p, *a, **k):
            f = real(p, *a, **k)
            if p != self.film or "b" not in (a[0] if a else ""):
                return f

            class X:
                def __enter__(s): return s
                def __exit__(s, *e): f.close()
                def seek(s, n): f.seek(n)
                def read(s, n):
                    at = f.tell()
                    if at < bad[1] and at + n > bad[0]:
                        raise OSError(5, "E/A-Fehler")
                    return f.read(n)
            return X()
        with mock.patch.object(builtins, "open", broken):
            r = self.go("rescue")
        self.assertIn("1 Stellen", r["text"])
        with open(self.film, "rb") as f, open(r["out"], "rb") as g:
            a, b = f.read(), g.read()
        self.assertEqual((len(a), a[:bad[0]], b[bad[0]:bad[1]], a[bad[1]:]), (len(b), b[:bad[0]], b"\0" * 4096, b[bad[1]:]))

    def test_plakat(self):
        """Das Plakat ist ein Anhang, keine Bildspur"""
        ffmpeg("-f", "lavfi", "-i", "color=red:s=20x30", "-frames:v", "1", self.path("p.jpg"))
        r = self.go("cover", file=self.path("p.jpg"), title="Mein Film")
        i = ff.probe(r["out"])
        self.assertEqual((len(i["video"]), i["tags"]["TITLE"], i["covers"] + ff.run([ff.FFPROBE, "-v", "error", "-show_entries", "stream=codec_type:stream_tags=filename", "-of", "csv", r["out"]]).stdout.count("cover.jpg") > 0), (1, "Mein Film", True))

    def test_zuletzt_geschrieben(self):
        """Zurücknehmen legt nur Geschriebenes in den Papierkorb, und nur, wenn es niemand geändert hat"""
        gone = []
        with mock.patch.dict(os.environ, APPDATA=self.path("daten")), mock.patch.object(FT.CU, "trash", lambda p: (gone.append(p), os.remove(p))):
            a, b = self.go("shift", ms=100)["out"], self.go("shift", ms=200)["out"]
            with open(b, "ab") as f:
                f.write(b"x")
            r = FT.recent()
            self.assertEqual([(e["name"], e["outs"][0]["there"]) for e in r], [("Ton verschieben", False), ("Ton verschieben", True)])
            self.assertEqual((FT.undo(r[1]["id"]), gone), (1, [a]))
            for e in r:
                with self.assertRaises(ValueError):
                    FT.undo(e["id"])
        self.assertTrue(os.path.isfile(self.film))

    def test_plakat_von_tmdb(self):
        """Film suchen füllt alles aus, das gewählte Plakat und die Kennungen stehen danach in der Datei"""
        from dubsplice import filmcard as FC, namesearch as N, poster as PO
        ffmpeg("-f", "lavfi", "-i", "color=red:s=20x30", "-frames:v", "1", self.path("p.jpg"))
        with open(self.path("p.jpg"), "rb") as f:
            jpg = f.read()
        asked = []

        def tmdb(key, what, **k):
            asked.append((what, k.get("query"), k.get("year")))
            return {"/search/movie": dict(results=[dict(id=7)]), "/movie/7": dict(title="Der Probefilm", original_title="Probe", release_date="1990-05-01", imdb_id="tt0123456")}[what]
        with mock.patch.object(N, "_tmdb", tmdb), mock.patch.object(PO, "_by_title", return_value=None), mock.patch.object(FC, "posters", return_value=[dict(path="/a.jpg", lang="de")]):
            r = FT.cover_find(self.film, "Probe (1990)", "k")
            self.assertEqual((asked[0], r["title"], r["year"], r["imdb"], len(r["posters"])), (("/search/movie", "Probe", "1990"), "Der Probefilm", "1990", "tt0123456", 1))
            FT.cover_find(self.film, "", "k")
            self.assertEqual(asked[2][1], "Film")
        with self.assertRaisesRegex(ValueError, "TMDB-Schlüssel"):
            FT.cover_find(self.film, "", "")
        with mock.patch.object(FC, "_image", return_value=jpg) as get:
            o = self.go("cover", title=r["title"], year=r["year"], imdb=r["imdb"], tmdb=r["tmdb"], poster="/a.jpg")["out"]
        self.assertTrue(get.call_args[0][0].endswith("w780"))
        t = ff.probe(o)["tags"]
        self.assertEqual((t["TITLE"], t["DATE_RELEASED"], t["IMDB"], t["TMDB"]), ("Der Probefilm", "1990", "tt0123456", "movie/7"))
        for bad in (dict(imdb="nm12"), dict(year="90"), {}):
            with self.assertRaises(ValueError):
                self.go("cover", **bad)

    def test_beschreibung(self):
        """Jedes Werkzeug hat Namen, Erklärung und bekannte Feldarten. Unbekanntes wird abgelehnt."""
        S = FT.spec()
        self.assertEqual(len({x["name"] for x in S}), len(S))
        self.assertLessEqual({f["kind"] for x in S for f in x["fields"]}, {"text", "number", "flag", "choice", "track", "file", "dir", "subs", "lang", "lines"})
        with open(os.path.join(os.path.dirname(FT.__file__), "web", "en.json"), encoding="utf-8") as f:
            words = json.load(f)
        said = [y for x in S for y in (x["name"], x["group"], x["text"], x["go"], *[z for g in x["fields"] for z in (g["name"], g.get("hint") or "", *[o[1] for o in g.get("options", []) + g.get("fill", [])])])]
        self.assertEqual([y for y in said if any(c.islower() for c in y) and not y.startswith("tt0") and y not in words], [])
        for bad in (("gibts nicht", self.film), ("sheet", self.path("weg.mkv"))):
            with self.assertRaises(ValueError):
                FT.run(*bad, {})


if __name__ == "__main__":
    main()
