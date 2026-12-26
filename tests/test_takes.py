"""Fassungen aus anderen Aufnahmen: Sprechstücke einzeln setzen."""
from unittest import main

import numpy as np
from hilfe import Fall
from dubsplice import checks as CK, control as CT, cutlist as CL, takes as TA

HZ = CT.HZ


def talk(seed=1, n=150):
    """Sätze (von, bis) des Originals und dieselben in der anderen Fassung, deren Pausen mal kürzer, mal länger sind"""
    rng, a, b, t, u = np.random.default_rng(seed), [], [], 5.0, 25.0
    for _ in range(n):
        x, p = rng.uniform(0.8, 3.5), rng.uniform(0.7, 5.0)
        a.append((t, t + x))
        b.append((u, u + x * rng.uniform(0.9, 1.1)))
        t += x + p
        u += x + max(0.6, p + rng.normal(0, 0.8))
    p = [np.zeros(int((max(t, u) + 10) * HZ), np.float32) for _ in range(2)]
    for v, xs in zip(p, (a, b)):
        for x, y in xs:
            v[int(x * HZ):int(y * HZ)] = 0.95
    return a, b, *p, t


class Takes(Fall):
    def test_saetze_setzen(self):
        for seed in (1, 2):
            a, b, pE, pG, dur = talk(seed)
            true = [(x[0], y[0] - x[0]) for x, y in zip(a, b)]
            prior = lambda t: 20.0
            votes = TA.confirm([(t, d, 2.0) for t, d in true[::2]] + [(true[9][0], 55.0, 2.0)])            # jeder zweite Satz erkannt, dazu ein falscher
            self.assertFalse(any(abs(d - 55) < 1 for _, d, _ in votes))
            placed = TA.place(pE, pG, TA.follow(votes, prior), votes)
            new = TA.pieces(placed, [(0.0, dur, 20.0)], pG, dur)
            at = lambda t: next((d for u, v, d in new if u - 0.3 <= t < v), None)
            hidden = [(t, d, 1.0) for t, d in true[1::2]]                                                  # die übrigen kommen nur aus Rhythmus und Nachbarn
            self.assertGreater(TA.error(votes, at), 0.9)
            self.assertGreater(TA.error(hidden, at), 0.7)
            self.assertGreater(TA.error(hidden, at), TA.error(hidden, prior) + 0.25)
            self.assertTrue(all(x[1] <= y[0] + 1e-6 for x, y in zip(new, new[1:])))
            self.assertTrue(all(0 <= u < v <= dur for u, v, _ in new))

    def test_ehrlich_gemessen(self):
        votes = [(10.0 * k, float(k % 2), 1.0) for k in range(60)]                      # nur die eigene Hälfte passt
        self.assertEqual(TA.honest(votes, lambda v: [(0.0, 700.0, v[0][1])]), 0.0)
        self.assertEqual(TA.honest([(t, 3.0, w) for t, _, w in votes], lambda v: [(0.0, 700.0, v[0][1])]), 1.0)
        self.assertIsNone(TA.honest(votes[:20], lambda v: [(0.0, 700.0, 0.0)]))

    def test_ausreisser_fallen_weg(self):
        runs = [[10, 14, 0.0], [20, 26, 0.0], [30, 31, -300.0], [32, 38, 0.0]]
        self.assertEqual(TA._in_order(runs), [runs[0], runs[1], runs[3]])

    def test_erkennen(self):
        class V:
            def __init__(self, q):
                self.q = q

            def sim(self, other, t, u):
                return np.full(len(t), self.q)
        self.assertTrue(TA.suspect(V(0.75), V(0), [(0, 1000, 0.0)]))
        self.assertFalse(TA.suspect(V(0.9), V(0), [(0, 1000, 0.0)]))
        self.assertFalse(TA.suspect(V(0.75), V(0), [(0, 100, 0.0)]))                 # zu wenig für ein Urteil
        self.assertFalse(TA.suspect(None, None, []))

    def test_doppelt_gedreht(self):
        """Auf beiden Seiten bleibt viel übrig: andere Aufnahmen. Nur auf einer: gekürzt oder länger, das ist der Normalfall."""
        self.assertTrue(TA.doubled([(0, 750, 0.0)], 1000, 1000))
        self.assertFalse(TA.doubled([(0, 750, 0.0)], 1000, 760))
        self.assertFalse(TA.doubled([(0, 750, 0.0)], 760, 1000))
        votes = [(t, 5.0, 1.0) for t in range(0, 100, 4)]
        self.assertEqual(TA.covered(votes, [(0, 50, 5.1)]), 13 / 25)             # ohne Zuordnung zählt als falsch
        self.assertIsNone(TA.covered(votes[:5], [(0, 50, 5.1)]))

    def test_andere_sprache_braucht_englische_untertitel(self):
        from types import SimpleNamespace
        from unittest import mock
        a, b, pE, pG, dur = talk(3)
        res = dict(plan=[dict(start=0.0, end=dur * 0.5, d=20.0)], vE=object(), vG=object(), E_dur=dur, G_dur=dur)
        job, log = SimpleNamespace(ref_lang="it", adj_lang="de", whisper_model="small", en_path="x"), []
        text = [(x, y, "line") for x, y in a]
        raw = [(x[0], y[0] - x[0], 1.0) for x, y in zip(a, b)]
        P = mock.patch.object
        with P(TA.CT, "voice", side_effect=lambda x: x), P(TA, "listen", return_value=raw) as ear:
            with P(TA, "lines", return_value=[]):
                self.assertFalse(TA.rebuild(job, None, res, (pE, pG), 8000, log.append, ""))
            self.assertIn("englische Untertitel", log[-1])
            self.assertFalse(ear.called)
            with P(TA, "lines", return_value=text):
                self.assertTrue(TA.rebuild(job, None, res, (pE, pG), 8000, log.append, ""), log)
        self.assertGreater(sum(p["end"] - p["start"] for p in res["plan"]), dur * 0.7)

    def test_lautheit_vieler_kurzer_einsaetze(self):
        """Zwischen kurzen Stücken streut jede einzelne Messung. Gemessen wird deshalb über alle Stücke der Umgebung, und alle Einsätze klingen ähnlich laut."""
        rng, hz = np.random.default_rng(5), CL.ENV_HZ
        e = rng.normal(-28, 7, 400 * hz).clip(-50, -5)                 # laut und leise wechseln, in beiden Fassungen zu anderen Zeiten
        g = rng.normal(-28, 7, 400 * hz).clip(-50, -5) + 6             # die andere Fassung ist 6 dB lauter
        segs = [dict(a=float(t), b=float(t + 2), src="en" if k % 2 else "de", d=0.0, gain=0.0) for k, t in enumerate(range(0, 400, 2))]
        res = dict(envE=e, envG=g, G_dur=400.0, E_dur=400.0, takes=True, plan=[dict(start=0.0, end=400.0, d=0.0)])
        gains = [CL.seg_gain(res, segs, i) for i in range(1, 199, 2)]
        self.assertLess(max(abs(x - 6) for x in gains), 2.5)
        self.assertEqual(CK.level_fix(res, segs), 0)
        # gleiche Aufnahme, aber eine Hälfte 10 dB leiser abgemischt: Die Umgebung zählt, nicht der ganze Film
        g = e + np.where(np.arange(400 * hz) < 200 * hz, 6.0, -4.0)
        res = dict(res, envG=g, takes=False)
        self.assertAlmostEqual(CL.seg_gain(res, segs, 41), 6.0, delta=0.5)
        self.assertAlmostEqual(CL.seg_gain(res, segs, 161), -4.0, delta=0.5)

    def test_ton_fuer_untertitel_wird_nachgelesen(self):
        """Stellen, die erst nach dem Feinabgleich dazukommen, brauchen ihren Originalton, sonst fehlen dort die Untertitel. Vorhandener wird nicht noch einmal gelesen."""
        from types import SimpleNamespace
        from unittest import mock
        from dubsplice import listening as LI
        sr, asked = 48000, []
        res = dict(E_dur=100.0, speech_win={("sa", 1): dict(which="en", t0=8.0, t1=15.0, audio=np.ones(7 * 16000, np.float32))})
        segs = [dict(a=10.0, b=12.0, src="en"), dict(a=12.0, b=50.0, src="de"), dict(a=50.0, b=53.0, src="en"), dict(a=97.0, b=100.0, src="en")]

        def read(path, rel, pre, rate, layout, ch, req, handler, progress):
            asked.extend(req)
            for start, n, key in req:
                handler(key, np.ones((n, 2), np.float32))
        with mock.patch.object(LI, "_snippet_pass", read), mock.patch.object(LI, "en_pre", return_value=""):
            args = (SimpleNamespace(en_path="x"), dict(rel=0), res, segs, sr, "stereo", 2, mock.Mock())
            self.assertEqual(LI._fetch_insert_audio(*args), 2)
            self.assertGreater(min(r[0] for r in asked) / sr, 48)
            for a, b in ((9.0, 13.0), (49.0, 54.0), (96.0, 100.0)):
                self.assertGreater(CL._gather_en(res["speech_win"], a, b)[1], 0.99)
            self.assertEqual(LI._fetch_insert_audio(*args), 0)

    def test_kurze_einsaetze_mit_ruhigem_ton(self):
        """Ein Wechsel für eine halbe Sekunde stört mehr als eine Pause. Geräusche, Musik, ganze Wörter und Entschiedenes bleiben."""
        from dubsplice import losses as LS
        rng, n = np.random.default_rng(2), 1000
        e, g = rng.normal(-50, 1, n), rng.normal(-52, 1, n)
        pE, pG = np.zeros(int(100 * HZ)), np.zeros(int(100 * HZ))
        g[600:800] += 30                                        # hier läuft Musik in der anderen Fassung
        e[302:304] += 30                                        # ein Schlag, den nur das Original hat
        pE[int(40.1 * HZ):int(40.7 * HZ)] = 1                   # ein ganzes Wort
        pG[int(12 * HZ):int(18 * HZ)] = 1
        cuts = [(10.0, 0.4), (20.0, 0.9), (30.0, 0.5), (40.0, 0.9), (50.0, 3.0), (70.0, 0.4), (90.0, 0.4)]
        segs, at = [], 0.0
        for a, w in cuts:
            segs += [dict(a=at, b=a, src="de", d=0.0, gain=0.0), dict(a=a, b=a + w, src="en", d=0.0, gain=3.0)]
            at = a + w
        segs.append(dict(a=at, b=100.0, src="de", d=0.0, gain=0.0))
        segs[-2]["check"] = 1                                   # hat der Nutzer entschieden
        res = dict(envE=e.astype(np.float32), envG=g.astype(np.float32), voices=(pE, pG))
        self.assertEqual(LS.bridge(segs, res), 2)
        room = [s for s in segs if s.get("room")]
        self.assertEqual([s["a"] for s in room], [10.0, 20.0])
        for s in room:                                          # der ruhige Ton enthält keine Sprache
            x = int((s["a"] + s["d"]) * HZ)
            self.assertFalse(pG[x:x + int((s["b"] - s["a"]) * HZ)].any())
        self.assertEqual(LS.bridge(segs, dict(res, voices=None)), 0)


if __name__ == "__main__":
    main()
