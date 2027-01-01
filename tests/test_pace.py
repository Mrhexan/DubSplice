"""Tempo, das von Szene zu Szene wechselt: am Bild messen und begradigen, ohne die Stimmen höher oder tiefer zu machen."""
import json
import dataclasses
import os
import tempfile
from unittest import main

import numpy as np

from hilfe import Fall
from dubsplice import pace as P, video as VID, warp as W


def film(secs=900, seed=1):
    """Szenen mit Bewegung, 25 Bilder/s, in der Größe der Fingerabdrücke"""
    rng, out, n = np.random.default_rng(seed), [], 0
    while n < secs * 25:
        k = int(rng.integers(40, 160))
        a, b = (rng.integers(20, 235, (VID.H // 3, VID.W // 4)).astype(np.float32) for _ in "ab")
        w = np.linspace(0, 1, k)[:, None, None]
        x = a * (1 - w) + b * w
        out.append(np.repeat(np.repeat(x, 3, 1), 4, 2)[:, :VID.H, :VID.W])
        n += k
    f = np.concatenate(out)[:secs * 25]
    return np.pad(f, ((0, 0), (0, VID.H - f.shape[1]), (0, VID.W - f.shape[2])), mode="edge").astype(np.uint8)


def reading(frames):
    return dict(times=np.arange(len(frames)) / 25, frames=frames, crop=None)


def recorded(frames, parts):
    """Die Aufnahme dazu. parts: [(Beginn, Ende, Zeit der Aufnahme je Zeit der Referenz)]. Rückgabe: (Bilder, wahre Kurve)"""
    at, t, true = [], 0.0, []
    for a, b, r in parts:
        n = int((b - a) * r * 25)
        at.append(a + np.arange(n) / 25 / r)
        true.append((t, a))
        t += n / 25
    at = np.concatenate(at)
    return frames[np.clip((at * 25).round().astype(int), 0, len(frames) - 1)], at


class AmBild(Fall):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.ref = film()

    def lage(self, parts):
        rec, at = recorded(self.ref, parts)
        r = P.measure(reading(self.ref), reading(rec))
        return r, at

    def test_zwei_stufen(self):
        edge = [0, 70, 150, 190, 300, 380, 420, 520, 610, 700, 800, 900]
        parts = [(a, b, (0.959, 1.066)[i % 2]) for i, (a, b) in enumerate(zip(edge, edge[1:]))]
        r, at = self.lage(parts)
        self.assertIsNotNone(r)
        self.assertEqual([round(x, 2) for x in sorted(r["levels"])], [0.94, 1.04])
        t = np.arange(40, len(at) / 25 - 40, 1.0)
        off = np.interp(t, r["t"], r["w"]) - at[(t * 25).astype(int)]
        self.assertLess(np.percentile(np.abs(off - np.median(off)), 95), 0.25)           # liegt danach überall gleich

    def test_schnitt_bleibt_schnitt(self):
        """Was nur in der Aufnahme ist, wird nicht zusammengestaucht"""
        edge = [0, 100, 200, 300, 400, 500, 600, 700, 800, 900]
        parts = [(a, b, (0.959, 1.066)[i % 2]) for i, (a, b) in enumerate(zip(edge, edge[1:]))]
        rec, at = recorded(self.ref, parts)
        k = int(np.searchsorted(at, 450))
        r = P.measure(reading(self.ref), reading(np.concatenate([rec[:k], film(30, 9), rec[k:]])))
        v = np.diff(r["w"]) / np.diff(r["t"])
        self.assertTrue((v > 0.85).all() and (v < 1.2).all(), v)

    def test_gleichmaessig(self):
        for parts in ([(0, 900, 0.959)], [(0, 900, 1.0)], [(0, 300, 0.959), (320, 640, 0.959), (650, 900, 0.959)]):
            self.assertIsNone(self.lage(parts)[0], parts)

    def test_fremder_film(self):
        self.assertIsNone(P.measure(reading(self.ref), reading(film(seed=5))))

    def test_nur_bei_verdacht(self):
        class Job:
            _vfp = (reading(self.ref), reading(self.ref))
        self.assertIsNone(P.suspect(Job, [0] * 10, 900, print))
        self.assertIsNone(P.suspect(Job, [0] * 100, 900, print))                       # viele Stücke, aber gleiches Tempo


class Tonhoehe(Fall):
    def test_hoehe_bleibt(self):
        """Ein Ton von 440 Hz bleibt 440 Hz, auch wo die Aufnahme 10 % gekürzt wird, und nichts knackt"""
        sr, secs = W.SR, 20
        x = (np.sin(2 * np.pi * 440 * np.arange(secs * sr) / sr) * 12000).astype(np.int16)
        with tempfile.TemporaryDirectory() as td:
            raw = os.path.join(td, "x.roh")
            np.repeat(x[:, None], 2, 1).tofile(raw)
            t, w = np.array([0.0, 10.0, 20.0]), np.array([0.0, 10.0, 19.0])
            y = np.concatenate(list(W._stretched(raw, 2, 1.0, t, w, 19 * sr)))[:, 0]
        self.assertEqual(len(y), 19 * sr)
        for a in (2, 12):
            s = np.abs(np.fft.rfft(y[a * sr:(a + 4) * sr] * np.hanning(4 * sr)))
            self.assertAlmostEqual(float(s.argmax()) / 4, 440, delta=1.0)
        self.assertLess(np.abs(np.diff(y)).max(), 0.03)                                 # höchster Sprung eines sauberen Sinus: 0,021
        self.assertLess(np.abs(y[:9 * sr] - x[:9 * sr] / 32768).max(), 1e-4)            # im natürlichen Tempo bleibt der Ton unberührt



class Knopf(Fall):
    """„Begradigen und neu anpassen“: der alte Auftrag geht erst, wenn der neue bereitsteht"""

    def queue(self, out):
        from unittest import mock
        from dubsplice import webapp as WA
        for n in ("r.mkv", "a.avi"):
            with open(self.path(n), "w") as f:
                f.write("x")
        q = WA.Queue()
        job = WA.Job(en_path=self.path("r.mkv"), en_track=0, de_path=self.path("a.avi"), de_track=2, out_dir=self.dir, out_name="Film", project_file=self.path("x.json"))
        q.jobs.append(q._entry(job, "gemerkt"))
        got = []
        for p in (mock.patch.object(q, "add", lambda d, job=None: got.append(job)), mock.patch.object(q, "_keep", lambda: None), mock.patch.object(W, "ready", lambda p: None),
                  mock.patch.object(W, "straighten", lambda *a, **k: dict(out=out, low=0.94, high=1.04, how="Bild", turns=3, share=1)), mock.patch.object(WA.threading, "Timer", lambda s, f, a=(): mock.Mock(start=lambda: f(*a)))):
            p.start()
            self.addCleanup(p.stop)
        q._side_start = lambda what, fn, **k: setattr(q, "res", fn(lambda f, t="": None))
        return q, got

    def test_ersetzt_den_auftrag(self):
        q, got = self.queue("/neu.mkv")
        q.even_start(dict(job=q.jobs[0]["id"]))
        self.assertTrue(q.res["started"])
        self.assertEqual((q.jobs, got[0].de_path, got[0].de_track, got[0].project_file, got[0].out_name), ([], "/neu.mkv", 0, "", "Film"))

    def test_gleichmaessig_laesst_alles(self):
        q, got = self.queue(None)
        q.even_start(dict(job=q.jobs[0]["id"]))
        self.assertEqual((q.res["started"], len(q.jobs), got), (False, 1, []))

    def test_fertiger_film(self):
        from unittest import mock
        from dubsplice import webapp as WA
        q, got = self.queue("/neu.mkv")
        old = q.jobs[0]["_job"]
        pj = self.path("Film.dubsplice.json")
        with open(pj, "w", encoding="utf-8") as f:
            json.dump(dict(job=dataclasses.asdict(old)), f)
        with mock.patch.object(WA, "_past", lambda d: dict(has_project=True, project=pj)):
            q.even_start(dict(id="x"))
        self.assertEqual((len(q.jobs), got[0].de_path, got[0].de_track, got[0].out_dir, got[0].out_name), (1, "/neu.mkv", 0, self.dir, "Film"))
        with mock.patch.object(WA, "_past", lambda d: dict(has_project=False)), self.assertRaises(WA.Problem):
            q.even_start(dict(id="x"))

    def test_nur_geschlossene(self):
        from dubsplice.webapp import Problem
        q, _ = self.queue("/neu.mkv")
        q.jobs[0]["status"] = "läuft"
        with self.assertRaises(Problem):
            q.even_start(dict(job=q.jobs[0]["id"]))


if __name__ == "__main__":
    main()
