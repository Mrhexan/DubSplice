"""Tonhöhe, Leiern, schiefer Tonkopf, mehrteilige Quellen, Blu-ray, Dialnorm, Schrift im Bild, Schnittbericht, Rechenzeit, weitere Spuren."""
import json
import os
import struct
import threading
import time
from unittest import main, mock

import numpy as np
from hilfe import SR, Fall, ffmpeg, film, job, movie, run, write
from dubsplice import azimuth as AZ, bluray as BR, cutreport as CR, dvd, ff, output as O, parts as PA, pitch as PT, quality as QL, texts as TX, transcript as TS, webapp as WA


def tune(dur=120, seed=1, sr=8000, hold=2):
    """Einfache Musik: alle paar Sekunden ein neuer Akkord mit Obertönen"""
    rng, t, out = np.random.default_rng(seed), np.arange(sr * hold) / sr, []
    for _ in range(dur // hold):
        f = 220 * 2 ** (rng.choice([0, 2, 4, 5, 7, 9, 11, 12], 3, replace=False) / 12)
        out.append(sum(np.sin(2 * np.pi * x * k * t) / k for x in f for k in (1, 2, 3)) * np.minimum(1, np.minimum(t, t[::-1]) * 60))
    return np.concatenate(out).astype(np.float32) * 0.1


def bend(x, ratio=1.0, wow=0.0, sr=8000):
    """Tonhöhe ändern (die Zeit läuft mit) und leiern lassen"""
    i = np.arange(int(len(x) / ratio)) * ratio
    return np.interp(i + wow / (2 * np.pi * 0.9) * sr * np.sin(2 * np.pi * 0.9 * i / sr), np.arange(len(x)), x).astype(np.float32)


class Tonhoehe(Fall):
    def test_messen(self):
        x = tune()
        r = PT.compare(x, x)
        self.assertTrue(r["sure"])
        self.assertAlmostEqual(r["ratio"], 1.0, delta=0.001)
        self.assertLess(r["wow"], 0.1)
        self.assertGreater(PT.compare(bend(x, wow=0.006), x)["wow"], PT.WOW)
        k = 1.0427
        r = PT.compare(bend(x, k), x, lambda t: t / k - t)
        self.assertAlmostEqual(r["ratio"], k, delta=0.004)
        self.assertEqual(PT.words(k), "0,7 Halbtöne zu hoch")
        noise = np.random.default_rng(1).standard_normal(len(x)).astype(np.float32) * 0.1
        self.assertFalse(PT.compare(noise, noise * 0.5)["sure"])

    def test_mitte_zaehlt(self):
        """Anfang und Ende sind vom Original geliehen und klingen richtig, der Film dazwischen ist zu hoch."""
        x, k = tune(200), 1.0427
        n, high = len(x), bend(x, k)
        t = np.arange(0, n / 8000, 5.0)
        y = x.copy()
        for a in t[(t >= 20) & (t < 180)]:                                      # je 5 s zu hoch, an der richtigen Stelle
            i, j = int(a * 8000), int(a / k * 8000)
            y[i:i + 40000] = high[j:j + 40000]
        r = PT.compare(y, x, lambda t: 0.0 if (t % 5 < 0.9 and 20 <= t < 180 and t // 5 % 3 == 0) or t < 15 or t > 181 else None, 400)       # Musik fast nur am Anfang und Ende
        self.assertAlmostEqual(r["ratio"], k, delta=0.006)

    def test_schon_berichtigte_fassung(self):
        """Die Fassung läuft im PAL-Tempo, ihre Tonhöhe stimmt aber schon. Ohne Prüfung klänge sie nachher zu tief."""
        en, de = film(6)
        m = np.repeat(tune(150, 3), SR // 8000)
        en, de = en[:len(m)] * 0.4 + m[:len(en)], de[:len(m)] * 0.4 + m[:len(de)]
        k = 25 / (24000 / 1001)
        a = write(self.path("en.flac"), en)
        for name, flt, want in (("fertig.flac", f"atempo={k}", True), ("roh.flac", f"asetrate={SR * k},aresample={SR}", False)):
            ffmpeg("-f", "f32le", "-ar", str(SR), "-ac", "1", "-i", "pipe:0", "-af", flt, self.path(name), data=np.asarray(de, np.float32).tobytes())
            j = job(a, self.path(name), self.path("out"), out_name=name[:-5])
            r, log = run(j)
            self.assertEqual(j.keep_pitch, want, "\n".join(x for x in log if "Tonhöhe" in x))
            d = ff.read_all_mono(r["output"], 0, 8000)
            p = PT.compare(d, ff.read_all_mono(a, 0, 8000))
            self.assertAlmostEqual(p["ratio"], 1.0, delta=0.006)


class Tonkopf(Fall):
    def pieces(self, lag_us, stereo=False):
        rng, out = np.random.default_rng(2), []
        for _ in range(8):
            x = np.convolve(rng.standard_normal(4 * SR), np.ones(6) / 6, "same") * 0.2
            i = np.arange(len(x))
            y = np.convolve(rng.standard_normal(4 * SR), np.ones(6) / 6, "same") * 0.2 if stereo else x
            out.append(np.stack([np.interp(i - lag_us * 1e-6 * SR, i, x), y], 1).astype(np.float32))
        return out

    def test_messen(self):
        for us in (90, -140):
            self.assertAlmostEqual(AZ.skew(self.pieces(us), SR) * 1e6, us, delta=4)
        self.assertIsNone(AZ.skew(self.pieces(0), SR))
        self.assertIsNone(AZ.skew(self.pieces(90, stereo=True), SR))           # echtes Stereo bleibt, wie es ist

    def test_ausgleichen(self):
        x = np.concatenate(self.pieces(120) * 2)
        a = write(self.path("a.flac"), x)
        s = AZ.measure(a, ff.probe(a)["audio"][0])
        ffmpeg("-i", a, "-af", ",".join(AZ.filters(s) + [f"aresample={SR}"]), self.path("b.flac"))
        self.assertIsNone(AZ.measure(self.path("b.flac"), ff.probe(self.path("b.flac"))["audio"][0]))
        self.assertIn("Schiefer Tonkopf: links liegt 0.12 ms zurück", [m[1] for m in QL.judge(QL.measure(a))["minus"]])


class Mehrteilig(Fall):
    def test_finden_und_verbinden(self):
        for n, f in (("Film CD1.avi", 300), ("Film CD2.avi", 500)):
            ffmpeg("-f", "lavfi", "-i", "testsrc=s=160x120:d=6:r=25", "-f", "lavfi", "-i", f"sine={f}:d=6", "-c:v", "mpeg4", "-c:a", "ac3", self.path(n))
        a, b = self.path("Film CD1.avi"), self.path("Film CD2.avi")
        self.assertEqual(PA.siblings(b), [a, b])
        self.assertEqual(PA.siblings(self.path("Film.avi")), [])
        out = PA.join([a, b])
        self.assertEqual(os.path.basename(out), "Film (alle Teile).mkv")
        x = ff.read_all_mono(out, 0, 8000)
        self.assertAlmostEqual(len(x) / 8000, 12, delta=0.2)
        self.assertEqual([round(np.abs(np.fft.rfft(x[int(t * 8000):int(t * 8000) + 8000])).argmax(), -1) for t in (2, 9)], [300, 500])
        self.assertEqual(PA.join([a, b]), out)                              # schon da
        self.assertEqual(WA.inspect(a)["parts"], ["Film CD1.avi", "Film CD2.avi"])
        write(self.path("Film CD3.avi.flac"), np.zeros(SR))
        self.assertRaises(PA.PartError, PA.join, [a, self.path("Film CD3.avi.flac")])

    def test_namen(self):
        for n, m in (("X.Teil.1.avi", "X.Teil.2.avi"), ("X (Part 1).mkv", "X (Part 2).mkv"), ("X-cda.avi", "X-cdb.avi")):
            for f in (n, m):
                open(self.path(f), "w").close()
            self.assertEqual([os.path.basename(p) for p in PA.siblings(self.path(m))], [n, m])


class Bluray(Fall):
    def disc(self, scramble=False):
        d = self.path("Film", "BDMV")
        os.makedirs(os.path.join(d, "PLAYLIST"))
        os.makedirs(os.path.join(d, "STREAM"))
        items = b""
        for k, clip in enumerate(("00001", "00002")):
            p = os.path.join(d, "STREAM", clip + ".m2ts")
            ffmpeg("-f", "lavfi", "-i", "testsrc=s=160x120:d=40:r=25", "-f", "lavfi", "-i", f"sine={300 + 200 * k}:d=40", "-f", "lavfi", "-i", "sine=900:d=40", "-map", "0", "-map", "1", "-map", "2",
                   "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "ac3", "-mpegts_m2ts_mode", "1", p)
            if scramble:
                with open(p, "r+b") as f:
                    f.write(np.random.default_rng(1).bytes(os.path.getsize(p)))
            a = ff.probe(p)["start_time"] if not scramble else 0.0
            stream = lambda pid, coding: bytes([9, 1]) + struct.pack(">H", pid) + bytes(6) + coding
            audio = lambda lang: bytes([5, 0x81, 0x31]) + lang
            stn = bytes(2) + bytes([1, 2, 0, 0, 0, 0, 0]) + bytes(5) + stream(0x1011, bytes([5, 0x1B, 0x61]) + bytes(3)) + stream(0x1100, audio(b"eng")) + stream(0x1101, audio(b"deu"))
            it = clip.encode() + b"M2TS" + bytes([0, 1]) + bytes([0]) + struct.pack(">II", int(a * 45000), int((a + 40) * 45000)) + bytes(8) + bytes(4) + struct.pack(">H", len(stn)) + stn
            items += struct.pack(">H", len(it)) + it
        pl = struct.pack(">IHHH", 6 + len(items), 0, 2, 0) + items
        marks = b"".join(bytes([0, 1]) + struct.pack(">HIHI", i, int((ff.probe(os.path.join(d, "STREAM", c + ".m2ts"))["start_time"] if not scramble else 0) * 45000), 0xFFFF, 0) for i, c in enumerate(("00001", "00002")))
        pm = struct.pack(">IH", 2 + len(marks), 2) + marks
        with open(os.path.join(d, "PLAYLIST", "00800.mpls"), "wb") as f:
            f.write(b"MPLS0200" + struct.pack(">III", 40, 40 + len(pl), 0) + bytes(20) + pl + pm)
        return self.path("Film")

    def test_auslesen(self):
        d = self.disc()
        self.assertTrue(dvd.is_dvd(d))
        t = dvd.describe(d)
        self.assertEqual((len(t), round(t[0]["duration"]), t[0]["audio"], t[0]["chapters"]), (1, 80, ["Englisch", "Deutsch"], 2))
        out = dvd.convert(d)
        self.assertEqual(out, self.path("Film.mkv"))
        i = ff.probe(out)
        self.assertAlmostEqual(i["duration"], 80, delta=0.5)
        self.assertEqual([a["lang"] for a in i["audio"]], ["eng", "deu"])
        self.assertEqual(len(i["chapters"]), 2)
        x = ff.read_all_mono(out, 0, 8000)
        self.assertEqual([round(np.abs(np.fft.rfft(x[int(t * 8000):int(t * 8000) + 8000])).argmax(), -1) for t in (20, 60)], [300, 500])

    def test_kopierschutz_und_unsinn(self):
        d = self.disc(scramble=True)
        with self.assertRaisesRegex(dvd.DvdError, "kopiergeschützt"):
            dvd.convert(d)
        self.assertIsNone(BR.playlist(b"MPLS" + bytes(50)[:8]))
        self.assertIsNone(BR.root(self.dir))

    def test_grosse_dateien_sind_nicht_von_selbst_geschuetzt(self):
        p, unit = self.path("gross.m2ts"), (bytes(4) + b"\x47" + bytes(187)) * 32
        for size in (600 << 20, 700 << 20):                                     # dünn belegt: geschrieben wird nur die geprüfte Gegend
            with open(p, "wb") as f:
                f.truncate(size // 6144 * 6144)
                f.seek(((1 << 28) // 6144 - 100) * 6144)
                f.write(unit * 300)
            self.assertFalse(BR.locked(p))
        with open(p, "r+b") as f:
            f.seek(((1 << 28) // 6144 - 100) * 6144)
            f.write(np.random.default_rng(1).bytes(6144 * 300))
        self.assertTrue(BR.locked(p))


class Lautstaerke(Fall):
    def test_angabe_lesen_und_uebernehmen(self):
        en, de = film(3)
        en, de = en[:70 * SR], de[:70 * SR]
        for codec in ("ac3", "eac3"):
            p = write(self.path("a." + codec), np.stack([en, en], 1), "-c:a", codec, "-dialnorm", "-24")
            self.assertEqual(O.dialnorm(p, 0, codec), -24)
        self.assertIsNone(O.dialnorm(write(self.path("a.flac"), en), 0, "flac"))
        r, _ = run(job(self.path("a.ac3"), write(self.path("d.flac"), de), self.path("out"), fmt="AC3 (Dolby Digital)"))
        self.assertEqual(O.dialnorm(r["output"], 0, "ac3"), -24)


class Schrift(Fall):
    def frame(self, text=None, y=400, seed=0):
        g = np.kron(np.random.default_rng(seed).integers(30, 90, (48, 64)), np.ones((10, 10))).astype(np.uint8)
        if text is not None:                                # Zeile aus hellen Strichen, wie Buchstaben
            rng = np.random.default_rng(text)
            for x in range(150, 480, 9):
                if rng.random() < 0.85:
                    h = int(rng.integers(8, 18))
                    g[y + 18 - h:y + 18, x:x + 3] = 235
        return np.stack(TX.strokes(g))

    def test_untertitel_nur_in_einer_fassung(self):
        n = 40
        E = np.stack([self.frame(7 if 25 <= t < 30 else None, 200, t // 10) for t in range(n)])
        G = np.stack([self.frame(1 if 10 <= t < 15 else 7 if 25 <= t < 30 else None, 200 if t >= 25 else 400, t // 10) for t in range(n)])
        r = TX.find(E, G, [dict(src="de", a=0.0, b=39.0, d=0.0)], 1.0)
        self.assertEqual([(round(x["a"]), x["where"], x["kind"]) for x in r], [(10, "unten", "fehlt")])            # dieselbe Tafel in beiden zählt nicht
        G[25:30] = [self.frame(9, 200, t // 10) for t in range(25, 30)]
        self.assertEqual([x["kind"] for x in TX.find(E, G, [dict(src="de", a=0.0, b=39.0, d=0.0)], 1.0)], ["fehlt", "anders"])

    def test_schnittbericht(self):
        en, de = film(5)
        a = movie(self.path("a.mkv"), en, 4)
        p = self.path("x.dubsplice.json")
        with open(p, "w", encoding="utf-8") as f:
            json.dump(dict(job=dict(en_path=a, de_path=a, en_track=0, de_track=0), ratio=[1, 1], E_dur=150.0, G_dur=150.0,
                           segs=[dict(src="de", a=0.0, b=50.0, d=0.0), dict(src="en", a=50.0, b=62.0), dict(src="de", a=62.0, b=100.0, d=0.0), dict(src="de", a=100.0, b=130.0, d=20.0)]), f)
        r = CR.build(p, find_texts=True)
        self.assertEqual((r["missing"], r["extra"], r["texts"]), ([(50.0, 62.0)], [(50.0, 62.0), (100.0, 120.0)], []))
        with open(r["report"], encoding="utf-8") as f:
            t = f.read()
        self.assertEqual(t.count("<img src"), 15)                                  # je drei aus der Szene, dazu davor und danach
        self.assertNotIn(self.dir, t)


class Auftraege(Fall):
    def setUp(self):
        super().setUp()
        p = mock.patch.dict(os.environ, APPDATA=self.path("daten"))
        p.start()
        self.addCleanup(p.stop)

    def test_rechenzeit(self):
        q = WA.Queue()
        self.assertTrue(q.in_hours())
        q.set_hours(dict(on=True, **{"from": 23, "to": 7}))
        self.addCleanup(lambda: q.alarm and q.alarm.cancel())
        at = lambda h: time.mktime((2026, 12, 25, h, 30, 0, 0, 0, -1))
        self.assertEqual([q.in_hours(at(h)) for h in (22, 23, 3, 7)], [False, True, True, False])
        self.assertEqual(WA.Queue().hours, (23, 7))                         # gemerkt
        for bad in ((5, 5), (24, 7), ("x", 7)):
            self.assertRaises(WA.Problem, q.set_hours, dict(on=True, **{"from": bad[0], "to": bad[1]}))
        done = threading.Event()
        q.set_hours(dict(on=True, **{"from": (time.localtime().tm_hour + 2) % 24, "to": (time.localtime().tm_hour + 3) % 24}))
        q.jobs.append(dict(id=9, name="x", status="wartet", _job=None))
        with mock.patch.object(q, "_run", lambda j: (j.update(status="fertig"), done.set())), mock.patch.object(q, "_keep"):
            q.start()
            self.assertFalse(done.wait(0.3))
            self.assertFalse(q.busy())                                      # Prüfen und Vergleichen gehen weiter
            q.set_hours(dict(on=False))
            self.assertTrue(done.wait(5))
            q.worker and q.worker.join(5)

    def test_weitere_spuren_und_mitschrift(self):
        en, de = film(3)
        en, de = en[:70 * SR], de[:70 * SR]
        ffmpeg("-i", write(self.path("d.flac"), de), "-i", write(self.path("k.flac"), de * 0.5), "-map", "0", "-map", "1", "-c", "copy", self.path("d.mka"))
        a = write(self.path("e.flac"), en)
        j = WA.make_job(dict(en_path=a, de_path=self.path("d.mka"), out_dir=self.dir, extra_tracks=[0, 1]), keep=False)
        self.assertEqual(j.extra_tracks, (1,))
        self.assertRaises(WA.Problem, WA.make_job, dict(en_path=a, de_path=self.path("d.mka"), extra_tracks=[5]), False)
        with mock.patch.object(TS, "write", return_value=[(10.0, 12.0, "Guten Morgen"), (30.0, 31.5, "Bis bald")]):
            r, log = run(job(a, self.path("d.flac"), self.path("out"), dub_subs=True))
        srt = [f for f in os.listdir(self.path("out")) if f.endswith(".srt")]
        self.assertEqual(len(srt), 1)
        with open(self.path("out", srt[0]), encoding="utf-8-sig") as f:
            self.assertEqual([c[2] for c in O.parse_srt(f.read())], ["Guten Morgen", "Bis bald"])

    def test_wach_halten(self):
        with ff.awake() as w:
            p = w.p
            self.assertTrue(p is None or p.poll() is None)
        self.assertTrue(p is None or p.poll() is not None)


if __name__ == "__main__":
    main()
