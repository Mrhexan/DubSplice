"""Bildstörungen: eingebaute Fehler müssen gefunden werden, ein sauberer Film bleibt ohne Befund."""
import time
from fractions import Fraction
from unittest import TestCase, main, mock

import numpy as np
from hilfe import Fall, ffmpeg, film, job, movie, run, write
from dubsplice import align as AL, apart as AP, diagnose as DG, edits as ED, ff, oddtempo as OT, ownsync as OS, picture as PI, sharper as SHP, pipeline as PL, video as VID


def scenes(n, seed=0):
    """Fingerabdrücke eines Films: Szenen mit Struktur und langsamer Bewegung."""
    rng, out = np.random.default_rng(seed), []
    while len(out) < n:
        a, b = (rng.uniform(40, 200, (VID.H, VID.W)) for _ in range(2))
        k = int(rng.integers(40, 200))
        out += [a + (b - a) * i / k for i in range(k)]
    return np.array(out[:n]).round().astype(np.uint8)


class Bild(Fall):
    def fp(self, F):
        return dict(frames=F, times=np.arange(len(F)) / VID.VFPS)

    def test_bild_und_ton_der_quelle_laufen_auseinander(self):
        """Ab 300 s steht in der Datei 10 s mehr Bild, der Ton läuft durch. Das Bild muss danach wieder zum Ton passen, eine heile Datei bleibt unverändert"""
        F = scenes(15000)                                               # 600 s
        broken = np.concatenate([F[:7500], np.repeat(F[7500:7501], 250, 0), F[7500:]])
        track = lambda x: VID.VideoTrack(self.fp(x), 0.0)
        at = [(float(t), 0.0) for t in range(6, 590, 8)]                # am Ton gemessen: überall kein Versatz
        fixed, parts = OS.straighten(self.fp(broken), at, track(F), track(broken))
        self.assertEqual([round(p[2]) for p in parts], [0, 10])
        self.assertAlmostEqual(parts[1][0], 300, delta=2)
        self.assertGreater((fixed["frames"][7600:14900] == F[7600:14900]).all((1, 2)).mean(), 0.99)
        self.assertIn("um bis zu 10,0 s", OS.told(parts, "Deutsch"))
        same, none = OS.straighten(self.fp(F), at, track(F), track(F))
        self.assertEqual(none, [])
        self.assertIs(same["frames"], F)
        # eine einzelne umgestellte Szene ist kein Auseinanderlaufen
        moved = np.concatenate([F[:5000], F[5600:5900], F[5000:5600], F[5900:]])
        self.assertEqual(OS.straighten(self.fp(moved), at, track(F), track(moved))[1], [])

    def test_dasselbe_bild_nebeneinander(self):
        """Dieselben Bilder werden trotz Versatz gefunden, die weichgezeichnete Fassung als solche beschrieben, ohne Sieger"""
        F = scenes(2500)                                                # 100 s
        raw = np.repeat(np.repeat(F, 8, 1), 6, 2).tobytes()
        w, h = VID.W * 6, VID.H * 8
        ffmpeg("-f", "rawvideo", "-pix_fmt", "gray", "-s", f"{w}x{h}", "-r", "25", "-i", "pipe:0", "-vf", "scale=640:480", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "16", "-pix_fmt", "yuv420p", self.path("a.mkv"), data=raw)
        ffmpeg("-ss", "4", "-i", self.path("a.mkv"), "-vf", "gblur=sigma=5", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "16", self.path("b.mkv"))
        r = SHP.compare(ff.probe(self.path("a.mkv")), ff.probe(self.path("b.mkv")), names=("A", "B"))
        self.assertGreaterEqual(len(r["pairs"]), 3)
        for t, u in r["pairs"]:
            self.assertAlmostEqual(t - u, 4, delta=0.13)
        self.assertLess(r["sharp"], 0.85)
        self.assertIn("Kräftigere Kanten hat A", r["notes"][0])
        self.assertTrue(SHP.picture(self.path("a.mkv"), 5)[:2] == b"\xff\xd8")

    def test_sauberer_film(self):
        self.assertEqual(PI.faults(self.fp(scenes(6000))), [])
        F = scenes(6000)
        F[1000:1500] = 16 + F[1000:1500] // 14                          # 20 s Nachtszene: dunkel, aber etwas zu sehen
        self.assertEqual(PI.faults(self.fp(F)), [])

    def test_stoerungen(self):
        F = scenes(6000)
        F[1000:1300] = 16                                               # 12 s schwarz ab 40 s
        F[2500:2800] = F[2500]                                          # 12 s Standbild ab 100 s
        for i in range(100):
            F[4000 + i] = np.roll(F[4000 + i], i % VID.H, axis=0)       # 4 s durchlaufend ab 160 s
        got = {x["kind"]: x for x in PI.faults(self.fp(F))}
        for kind, a, b in (("black", 40, 52), ("still", 100, 112), ("roll", 160, 164)):
            self.assertAlmostEqual(got[kind]["a"], a, delta=0.6, msg=kind)
            self.assertAlmostEqual(got[kind]["b"], b, delta=0.8, msg=kind)

    def test_wortlaut(self):
        seen = [dict(kind="roll", a=200, b=204), dict(kind="black", a=5, b=20), dict(kind="black", a=300, b=303)]
        x = PI.findings("der Referenz", seen, None, True, 5000)
        self.assertEqual([(i["level"], i["places"]) for i in x], [(DG.LISTEN, [[200, 204]])])        # Vorspann und kurze Schwarzblenden sind normal
        self.assertEqual([i["level"] for i in PI.findings("der anzupassenden Fassung", seen, None, False, 5000)], [DG.INFO])
        r = dict(height=1080, shapes=[(10, 1000, 2.39), (1100, 1500, 1.78), (1600, 5000, 2.39)], detail=0.28, blocks=2.1, lost=12)
        self.assertEqual(len(PI.findings("der Referenz", (), r)), 4)
        self.assertEqual(PI.findings("der Referenz", (), dict(r, shapes=[(10, 5000, 2.39)], detail=0.45, blocks=1.3, lost=0)), [])

    def test_was_beide_zeigen_gehoert_zum_film(self):
        """Die andere Fassung läuft 5 s später und ab 300 s 65 s später."""
        segs = [dict(src="de", a=0.0, b=300.0, d=5.0), dict(src="de", a=300.0, b=900.0, d=65.0)]
        E = [dict(kind="roll", a=100, b=102), dict(kind="black", a=500, b=510)]
        G = [dict(kind="roll", a=105.5, b=107), dict(kind="roll", a=400, b=402), dict(kind="black", a=505, b=515)]
        e, g = PI.shared((E, G), segs, 1, (0.0, 0.0))
        self.assertEqual(([x["a"] for x in e], [x["a"] for x in g]), ([500], [400, 505]))

    def test_kapitel_an_szenenwechseln(self):
        """40 min mit fünf Schauplätzen, jeder mit vielen Einstellungen: Kapitel beginnen am Wechsel des Schauplatzes, nicht an irgendeinem Schnitt."""
        rng, out, orte = np.random.default_rng(2), [], [0, 9, 17, 24, 33, 40]
        for a, b in zip(orte, orte[1:]):
            platz, ziel = rng.uniform(30, 200, (VID.H, VID.W)), len(out) + (b - a) * 60 * VID.VFPS
            while len(out) < ziel:
                e = platz + rng.normal(0, 25, platz.shape)
                out += [e] * min(int(rng.integers(75, 250)), ziel - len(out))
        t = VID.VideoTrack(self.fp(np.clip(out, 16, 235).round().astype(np.uint8)), 0.0, 1)
        got = VID.chapters(t, None, 10, 2400.0)
        self.assertEqual([round(x / 60, 1) for x in got], [0.0, 9.0, 17.0, 24.0, 33.0])
        self.assertEqual(VID.chapters(t, None, 10, 500.0), [0.0])

    def test_tempo_am_bild(self):
        """Der Ton hat nichts Gemeinsames: Ein stark gekürzter Film in PAL-Tempo wird am Bild erkannt, ein fremder nicht."""
        from fractions import Fraction
        from types import SimpleNamespace
        from dubsplice.align import _tempo_by_picture
        j, r = SimpleNamespace(_ea_off=0.0, _da_off=0.0, tempo_auto=True, maxshift_min=5), Fraction(25025, 24000)
        F = scenes(15000)                                               # 10 min
        G = np.concatenate([F[1000:6000], F[8000:14000]])
        pal = dict(frames=G, times=np.arange(len(G)) / VID.VFPS / float(r))
        got = _tempo_by_picture(self.fp(F), pal, j, 600.0, len(G) / VID.VFPS / float(r), Fraction(1))
        self.assertEqual(got[0], r)
        self.assertIsNone(_tempo_by_picture(self.fp(F), self.fp(scenes(11000, 9)), j, 600.0, 440.0, Fraction(1)))

        # 24 → 25 und 23,976 → 25 passen beide ein wenig. Die Bildraten der Dateien entscheiden, sonst liefe der Ton über den Film um Sekunden davon
        from unittest import mock
        from dubsplice import align as AL
        hits = {c: n for c, n in ((Fraction(25025, 24000), 5), (Fraction(25, 24), 9))}
        for hint, want in ((r, r), (Fraction(25, 24), Fraction(25, 24)), (None, Fraction(25, 24)), (Fraction(1), Fraction(25, 24))):
            order = iter([Fraction(1)] + [c for c, _ in AL.A.TEMPO_CANDIDATES if c != 1])
            with mock.patch.object(AL.A, "pair_score", side_effect=lambda *a, o=order: (hits.get(next(o), 0), 45)), mock.patch.object(AL.A, "pair_verdict", return_value="same"):
                self.assertEqual(_tempo_by_picture(self.fp(F), pal, j, 600.0, 400.0, Fraction(1), hint)[0], want)

    def test_anderer_bildausschnitt(self):
        """Die andere Fassung ist seitlich beschnitten und hat helle Schrift im Bild. Aus sicheren Stellen gelernt, findet sich auch eine verschobene Szene."""
        from types import SimpleNamespace
        from dubsplice import refine as R
        F = scenes(15000).astype(float)
        for _ in range(3):                                              # echte Bilder ändern sich von Block zu Block nur allmählich
            F = (np.roll(F, 1, 2) + 2 * F + np.roll(F, -1, 2)) / 4
        F = np.clip((F - 120) * 1.8 + 120, 16, 235).round().astype(np.uint8)
        G = F.astype(float)[:, :, np.clip((np.arange(VID.W) * 0.7 + 2).round().astype(int), 0, VID.W - 1)]
        G[:, :, -2:] = 235
        G = np.concatenate([G[:7250], G[8000:]]).round().astype(np.uint8)       # 30 s fehlen mitten in der Lücke
        vE, vG = (VID.VideoTrack(self.fp(x), 0.0, 1) for x in (F, G))
        teile = [(a, a + 9.0, 0.0) for a in range(0, 270, 10)] + [(a, a + 9.0, -30.0) for a in range(340, 590, 10)]
        res = dict(vE=vE, vG=vG, plan=[dict(start=float(a), end=float(b), d=d, d_fine=d) for a, b, d in teile])
        log = []
        self.assertTrue(R._learn_framing(SimpleNamespace(_vfp=(self.fp(F), self.fp(G))), res, log.append))
        R._fill_by_picture(res, log.append)
        neu = [p for p in res["plan"] if p.get("by_picture")]
        self.assertGreater(sum(p["end"] - p["start"] for p in neu), 25, log)
        for p in neu:
            self.assertAlmostEqual(p["d_fine"], 0.0 if p["end"] < 292 else -30.0, delta=0.1)

    def test_gleicher_bildausschnitt_bleibt(self):
        from types import SimpleNamespace
        from dubsplice import refine as R
        F = scenes(8000)
        res = dict(vE=VID.VideoTrack(self.fp(F), 0.0, 1), vG=VID.VideoTrack(self.fp(F), 0.0, 1), plan=[dict(start=10.0 * k, end=10.0 * k + 9, d=0.0, d_fine=0.0) for k in range(30)])
        self.assertFalse(R._learn_framing(SimpleNamespace(_vfp=(self.fp(F), self.fp(F))), res, lambda t: None))

    def clip(self, name, vf, *codec):
        ffmpeg("-f", "lavfi", "-i", "mandelbrot=s=1280x720:r=2:start_scale=1.2:end_scale=0.02:end_pts=300", "-t", "60", "-vf", vf + ",format=yuv420p", *codec, self.path(name))
        return PI.look(self.path(name))

    def test_volle_groesse(self):
        x264 = ("-c:v", "libx264", "-crf", "12", "-preset", "ultrafast")
        noise = "noise=alls=24:allf=t"
        sharp = self.clip("scharf.mkv", noise, *x264)
        soft = self.clip("hoch.mkv", noise + ",scale=320:180,scale=1280:720:flags=lanczos", *x264)
        self.assertTrue(sharp["detail"] is None or sharp["detail"] > 0.4, sharp)
        self.assertLess(soft["detail"], 0.33)
        poor = self.clip("grob.avi", "gblur=8", "-c:v", "mpeg4", "-q:v", "31")
        self.assertGreater(poor["blocks"], 1.6)
        self.assertLess(sharp["blocks"], 1.3)
        two = self.clip("imax.mkv", "drawbox=0:0:iw:92:black:fill:enable='lt(t,30)',drawbox=0:ih-92:iw:92:black:fill:enable='lt(t,30)'", *x264)
        self.assertEqual([round(q, 1) for *_, q in two["shapes"]], [2.4, 1.8], two)


class Spiegel(Fall):
    def film(self, shots):
        """Einstellungen als bewegte Zufallsmuster, je 30 bis 60 Bilder"""
        out = []
        for n in shots:
            r = np.random.default_rng(n)
            a, b, k = r.uniform(20, 230, (9, 16)), r.uniform(-1.5, 1.5, (9, 16)), int(r.integers(30, 60))
            out.append(np.clip(a + b * np.arange(k)[:, None, None], 0, 255).astype(np.uint8))
        return out

    def test_spiegelverkehrte_einstellungen(self):
        """Genau die gespiegelten werden gefunden und umgedreht, auch wenn Szenen fehlen. Ohne gespiegelte bleibt alles, wie es ist"""
        fp = lambda xs: dict(frames=np.concatenate(xs), times=np.arange(sum(map(len, xs))) / VID.VFPS)
        ref, adj = self.film(range(40)), self.film([n for n in range(40) if n not in (7, 8, 20)])
        E, G = fp(ref), fp(adj)
        self.assertIs(VID.unmirror(E, G)[0], G)
        turned = [x[:, :, ::-1] if i in (3, 4, 25) else x for i, x in enumerate(adj)]
        F, spans = VID.unmirror(E, fp(turned))
        self.assertTrue((F["frames"] == G["frames"]).all())
        start = np.cumsum([0, *map(len, adj)]) / VID.VFPS
        self.assertEqual([round(a, 2) for a, _ in spans], [round(start[i], 2) for i in (3, 4, 25)])

    def test_fremdes_bild_bleibt(self):
        """Zwei verschiedene Filme: Zufällige Ähnlichkeit dreht nichts um"""
        fp = lambda xs: dict(frames=np.concatenate(xs), times=np.arange(sum(map(len, xs))) / VID.VFPS)
        self.assertEqual(VID.unmirror(fp(self.film(range(30))), fp(self.film(range(100, 130))))[1], [])

    def test_bilder_nebenher(self):
        """Das Lesen läuft neben der Tonanalyse: Bilder kommen in der richtigen Reihenfolge, Fehler und Abbruch kommen an."""
        def read(path, info, tell, hw, quit):
            for k in range(200):
                if quit.is_set():
                    raise ff.Cancelled()
                tell(k / 200)
                time.sleep(info)
            if path == "kaputt":
                raise RuntimeError("nicht lesbar")
            return path
        told = []
        with mock.patch.object(VID, "fingerprints", read):
            self.assertEqual(VID.Reading([("a", 0.003), ("b", 0.0)]).wait(told.append), ["a", "b"])
            self.assertTrue(told and all(0 <= x <= 1 for x in told))
            with self.assertRaisesRegex(RuntimeError, "nicht lesbar"):
                VID.Reading([("a", 0.0), ("kaputt", 0.0)]).wait()
            r = VID.Reading([("a", 0.05), ("b", 0.05)])
            r.stop()
            with self.assertRaises(ff.Cancelled):
                r.wait()


class Widerspruch(TestCase):
    def test_ton_und_bild_widersprechen_sich(self):
        """Ab 60 s läuft in einer der Dateien das Bild eine halbe Sekunde neben ihrem Ton. Nur diese Stücke werden genannt, und die Wahl rückt sie hin und zurück"""
        F, (en, de) = scenes(3750), film(4)
        x = np.arange(3750)
        vE = VID.VideoTrack(dict(frames=F, times=x / VID.VFPS), 0.0)
        vG = VID.VideoTrack(dict(frames=F[np.where(x < 1500, x, np.maximum(x - 12, 0))], times=x / VID.VFPS), 0.0)
        segs = [dict(src="de", a=a, b=b, d=0.0) for a, b in ((0.0, 30.0), (30.0, 59.0), (61.0, 100.0))] + [dict(src="en", a=100.0, b=110.0), dict(src="de", a=110.0, b=150.0, d=0.0)]
        got = AP.find(segs, vE, vG, (en[::6], de[::6]))
        self.assertEqual([(q["a"], q["b"], q["heard"]) for q in got], [(61.0, 100.0, True), (110.0, 150.0, True)])
        self.assertTrue(all(abs(q["picture"] - 0.48) < 0.03 for q in got), got)
        self.assertIn("an 2 Stellen", AP.told(got))
        self.assertEqual(AP.moves(got, segs, [(0, 150)], "sound"), [])
        way = AP.moves(got, segs, [(105, 150)], "picture")
        self.assertEqual([(a, b) for a, b, _ in way], [(110.0, 150.0)])
        new = ED.slip(segs, *way[0], 151.0)
        self.assertAlmostEqual(new[-1]["d"], got[1]["picture"], places=3)
        self.assertEqual([round(by, 3) for *_, by in AP.moves(got, new, [(0, 150)], "sound")], [round(got[1]["picture"], 3)])
        self.assertEqual(AP.find(segs, vE, vE, (en[::6], de[::6])), [])                     # gleiche Bilder: kein Widerspruch
        self.assertEqual(AP.find(segs, None, None, None), [])

    def test_schlag_in_beiden_spuren(self):
        """Gezeigt wird nur, was in beiden Spuren zugleich einsetzt, das Lauteste zuerst"""
        rng = np.random.default_rng(1)
        x, y = (rng.normal(0, 0.003, 60 * 8000).astype(np.float32) for _ in range(2))
        for t, amp, both in ((10.0, 0.2, True), (20.0, 0.6, True), (30.0, 0.9, False)):
            hit = (rng.normal(0, amp, 4000) * np.exp(-np.arange(4000) / 1500)).astype(np.float32)
            x[int(t * 8000):][:4000] += hit
            if both:
                y[int((t + 1.5) * 8000):][:4000] += hit
        got = AP.strikes((x, y), 5.0, 50.0, 1.5)
        self.assertEqual([round(t, 1) for t in got], [20.0, 10.0])
        self.assertEqual(AP.strikes((x, y), 35.0, 50.0, 1.5), [])

    def test_stichprobe_vor_dem_auftrag(self):
        """Nur wechselnder Abstand zählt. Liegt der Ton überall gleich weit neben dem Bild, gleicht das die Analyse aus"""
        F, (en, de) = scenes(11000), film(8)
        n = 440 * 8000
        sound = tuple(np.resize(x[::6], n) for x in (en, de))
        i = dict(path="", video=[dict(rel=0)], audio=[dict(start_time=0.0)], start_time=0.0)

        def run(late):
            def strip(path, v, starts):
                t = np.concatenate([a + np.arange(int(AP.WIN * VID.VFPS)) / VID.VFPS for a in starts])
                k = np.round(t * VID.VFPS).astype(int)
                return dict(times=t, frames=F[np.clip(k - (late(t) if path == "b" else 0 * k), 0, len(F) - 1)], crop=None)
            with mock.patch.object(AP, "_strip", strip), mock.patch.object(AP, "_heard", lambda *a: True):
                return AP.glance(dict(i, path="a"), 0, dict(i, path="b"), 0, 1.0, [(t, 0.0) for t in range(20, 420, 30)], sound)
        self.assertEqual(run(lambda t: 0 * t.astype(int))[0], 0)
        self.assertEqual(run(lambda t: np.full(len(t), 6))[0], 0)
        bad, seen, far = run(lambda t: np.where(t > 280, 10, 0))
        self.assertTrue(3 <= bad <= 5 and seen >= 12 and abs(far - 0.4) < 0.05, (bad, seen, far))
        self.assertEqual(AP.glance(i, 0, i, 0, 1.0, [], sound), (0, 0, 0.0))


class UngewoehnlichesTempo(Fall):
    def pair(self, r, seed=3, other=None):
        """Bilder eines Films und seiner Fassung, die um r schneller läuft. Dazwischen fehlt etwas, anderes ist zusätzlich"""
        F = scenes(18000, seed)
        G = scenes(18000, other) if other is not None else F
        k = np.concatenate([np.arange(0, 5000, r), np.arange(6200, 12000, r), np.arange(900, 1700, r), np.arange(12000, 17900, r)]).astype(int)
        fp = lambda x: dict(frames=x, times=np.arange(len(x)) / VID.VFPS)
        return fp(F), fp(G[k])

    def test_am_bild_gemessen(self):
        """Tempi, die keine bekannte Stufe sind, auf ein Zehntausendstel. Bekannte kommen genau heraus, ein fremder Film ergibt nichts"""
        for r in (30 / 29, 0.97):
            got = OT.find(*self.pair(r))
            self.assertAlmostEqual(float(got[0]), r, delta=1e-4)
        self.assertEqual(OT.find(*self.pair(1.0))[0], 1)
        self.assertEqual(OT.find(*self.pair(25 / 24))[0], Fraction(25, 24))
        self.assertIsNone(OT.find(*self.pair(30 / 29, other=8)))

    def test_ganzer_auftrag(self):
        """3,45 % schneller: Der Schnelltest erkennt den Film, und die neue Spur liegt am Ende so wie das Original"""
        en, de = film(4)
        r, SR = 30 / 29, 48000
        a = movie(self.path("a.mkv"), en, 3)
        w = write(self.path("t.flac"), np.interp(np.arange(0, len(de) - 1, r), np.arange(len(de)), de))
        ffmpeg("-i", a, "-i", w, "-filter:v", f"setpts=PTS/{r}", "-r", "25", "-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "copy", self.path("b.mkv"))
        x = AL.check_pair(a, 0, self.path("b.mkv"), 0)
        self.assertEqual((x["verdict"], x["sway"]), ("same", None), x["text"])
        self.assertRegex(x["text"], r"verschieden schnell \(3,[45] % schneller\)")
        res, _ = run(job(a, self.path("b.mkv"), self.path("o")))
        self.assertAlmostEqual(float(res["res"]["ratio"]), r, delta=2e-4)         # auf 150 s höchstens 30 ms, den Rest zieht der Feinabgleich nach
        y = ff.read_all_mono(res["output"], 0, 8000)
        z = np.asarray(de, np.float32)[::6]
        for t in (20, 75, 130):
            c = np.correlate(y[(t - 1) * 8000:(t + 5) * 8000], z[t * 8000:(t + 4) * 8000], "valid")
            self.assertLess(abs(int(c.argmax()) / 8000 - 1), 0.02)


class Quelle(TestCase):
    """Woher eine Aufnahme stammt: an gebauten Bildern mit genau den Merkmalen, die ein Videoband und ein Sender hinterlassen"""

    def shots(self, soft=0, switch=False, logo=False):
        rng, out = np.random.default_rng(4), []
        for _ in range(20):
            x = np.repeat(rng.normal(0, 1, (12, 720)), 48, 0).cumsum(1)                      # waagrecht viel Verlauf, senkrecht ähnlich
            x = 120 + 45 * (x - x.mean()) / x.std() + rng.normal(0, 3, (576, 720)) + rng.normal(0, 5, (1, 720))
            if soft:
                x = np.apply_along_axis(lambda r: np.convolve(r, np.hanning(soft) / np.hanning(soft).sum(), "same"), 1, x)
            if switch:
                x[-10:] = np.roll(x[-10:], 230, 1)[:, ::-1]
            if logo:
                x[40:80, 600:660:8] = 250
                x[40:80, 604:660:8] = 30
            out.append(np.clip(x, 0, 255).astype(np.float32))
        return out

    def test_vermutung(self):
        from dubsplice import origin as OG
        v = lambda codec="h264", h=576: dict(codec=codec, width=720, height=h)
        see = lambda **k: OG.measure(self.shots(**k))
        self.assertEqual(OG.judge(see(), v())[0], "")
        self.assertEqual(OG.judge(see(), v("mpeg2video"))[0], "DVD")
        self.assertEqual(OG.judge(see(switch=True), v("mpeg2video"))[0], "VHS")
        self.assertEqual(OG.judge(see(soft=25), v())[0], "VHS")
        self.assertEqual(OG.judge(see(soft=25), v(h=1080))[0], "")                         # ein weicher alter Film in HD ist kein Band
        self.assertEqual([OG.judge(see(logo=True), v(h=h))[0] for h in (576, 720)], ["TV", "HDTV"])
        self.assertIsNone(OG.measure(self.shots()[:5]))


if __name__ == "__main__":
    main()
