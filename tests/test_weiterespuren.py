"""Weitere Tonspuren der anzupassenden Datei: Jede liegt richtig, auch wenn nur die erste kleine Sprünge hat."""
from unittest import main

import numpy as np
from hilfe import Fall, ffmpeg, film, FLAC, movie, SR, write
from dubsplice import extratrack as XT, ff
from dubsplice.pipeline import Job, run_job

HOLES = ((40.0, 0.12), (75.0, 0.15), (110.0, 0.10))        # hier fehlt der deutschen Spur Ton, danach ist sie wieder am Platz


def holed(x):
    """Deutsche Spur: fehlt etwas, läuft der Rest früher, bis 15 s später Stille das wieder ausgleicht"""
    out, pos = [], 0
    for t, n in HOLES:
        a, b = int(t * SR), int((t + 15) * SR)
        out += [x[pos:a], x[a + int(n * SR):b], np.zeros(int(n * SR), x.dtype)]
        pos = b
    return np.concatenate([*out, x[pos:]])


class WeitereSpuren(Fall):
    def test_jede_spur_fuer_sich(self):
        """Die deutschen Schnitte gleichen ihre Lücken aus. Die englische hat keine und darf sie nicht mitmachen."""
        en, de = film(4)
        segs, pos = [], 0.0
        for t, n in HOLES:
            segs += [dict(src="de", a=pos, b=t, d=0.0, gain=0.0), dict(src="de", a=t, b=t + 15, d=-n, gain=0.0)]
            pos = t + 15
        segs.append(dict(src="de", a=pos, b=150.0, d=0.0, gain=0.0))
        h8, x8 = holed(de)[::6].astype(np.float32), en[::6].astype(np.float32)
        self.assertIs(XT.fit(segs, XT.lines(h8, h8))[0], segs)                           # liegt wie die erste
        way = XT.lines(x8, h8)
        new, moved, far = XT.fit(segs, way)
        self.assertGreater(moved, 35)
        self.assertAlmostEqual(far, 0.15, delta=0.01)
        self.assertLess(max(abs(s["d"]) for s in new), 0.02)
        self.assertEqual(len(XT.joined(new)), 1)
        self.assertEqual((new[0]["a"], new[-1]["b"]), (0.0, 150.0))
        # Von Hand verschoben: Die weitere Spur macht das genauso mit
        hand = XT.fit([dict(s, d=s["d"] - 0.7) for s in segs], way)[0]
        self.assertLess(max(abs(s["d"] + 0.7) for s in hand), 0.02)
        self.assertEqual(XT.lines(film(9)[1][::6].astype(np.float32), h8), [])           # ein anderer Film: nichts zu messen, nichts zu ändern

    def test_ganzer_auftrag(self):
        """Eine Datei mit löchriger deutscher und heiler zweiter Spur: Beide sitzen im fertigen Film."""
        en, de = film(4)
        a = movie(self.path("a.mkv"), en, 3)
        one, two = write(self.path("1.flac"), holed(de)), write(self.path("2.flac"), en * 0.7)
        ffmpeg("-i", one, "-i", two, "-map", "0:a", "-map", "1:a", "-c", "copy", "-metadata:s:a:0", "language=ger", "-metadata:s:a:1", "language=eng", self.path("d.mka"))
        log = []
        r = run_job(Job(en_path=a, de_path=self.path("d.mka"), en_track=0, de_track=0, out_dir=self.path("aus"), fmt=FLAC, extra_tracks=(1,), review=False, grade=False, previews=False), log.append, lambda d: None)
        E = ff.read_all_mono(a, 0, 8000)
        tracks = [k for k, t in enumerate(ff.probe(r["output"])["audio"]) if "angepasst" in (t.get("title") or "")]
        self.assertEqual(len(tracks), 2, [t.get("title") for t in ff.probe(r["output"])["audio"]])
        X = ff.read_all_mono(r["output"], tracks[1], 8000)
        for t in (20, 45, 50, 80, 86, 100, 114, 120, 140):
            u, w = E[t * 8000:(t + 3) * 8000], X[int((t - 0.3) * 8000):int((t + 3.3) * 8000)]
            at = int(np.argmax(np.correlate(w, u, "valid"))) / 8 - 300
            self.assertLess(abs(at), 12, f"{t} s: {at:.0f} ms")
        self.assertTrue(any("rückt dort nach" in x for x in log), log[-30:])

    def test_handarbeit_gilt_fuer_alle(self):
        """Ein eingefügtes Stück aus dem Editor steht auf jeder Spur, jede mit ihrem eigenen Ton"""
        en, de = film(4)
        a = movie(self.path("a.mkv"), en, 3)
        one, two = write(self.path("1.flac"), de), write(self.path("2.flac"), en * 0.7)
        ffmpeg("-i", one, "-i", two, "-map", "0:a", "-map", "1:a", "-c", "copy", self.path("d.mka"))
        def review(d):
            d["res"]["own_clips"] = [dict(id=1, a=100.0, b=104.0, src="de", x=20.0, y=24.0, how="once", db=0.0, under=False, fi=0.0, fo=0.0)]
            return d["segs"]
        r = run_job(Job(en_path=a, de_path=self.path("d.mka"), en_track=0, de_track=0, out_dir=self.path("aus"), fmt=FLAC, extra_tracks=(1,), review=True, grade=False, previews=False), lambda x: None, lambda d: None, review=review)
        tracks = [k for k, t in enumerate(ff.probe(r["output"])["audio"]) if "angepasst" in (t.get("title") or "")]
        self.assertEqual(len(tracks), 2)
        for k, src in zip(tracks, (de, en)):
            X, w = ff.read_all_mono(r["output"], k, 8000)[int(100.5 * 8000):int(103.5 * 8000)], src[::6]
            alike = lambda t: float(np.corrcoef(X, w[int(t * 8000):int(t * 8000) + len(X)])[0, 1])
            self.assertGreater(alike(20.5), 0.8, k)
            self.assertLess(alike(100.5), 0.4, k)


if __name__ == "__main__":
    main()
