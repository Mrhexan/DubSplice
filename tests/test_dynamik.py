"""Leise Dialoge, Begrenzer, Übersteuerung und Klang je Stelle."""
from unittest import main

import numpy as np
from hilfe import SR, Fall, film, job, run, write
from dubsplice.pipeline import run_job
from dubsplice import control as CT, dynamics as DY, ff, restore as RS, scenes as SC


def speechy(levels, every=6.0, length=3.0):
    """(Pegel je 10 ms, Sprechwahrscheinlichkeit): Äußerungen mit den genannten Pegeln in dB."""
    dur = every * len(levels)
    rms, v = np.full(int(dur / DY.HOP), 1e-3), np.zeros(int(dur * CT.HZ))
    for i, x in enumerate(levels):
        a = i * every + 1
        rms[int(a / DY.HOP):int((a + length) / DY.HOP)] = 10 ** (x / 20)
        v[int(a * CT.HZ):int((a + length) * CT.HZ)] = 1
    return rms, v


class Kurve(Fall):
    def test_nur_leise_stimmen_werden_lauter(self):
        rms, v = speechy([-25] * 10 + [-37] + [-25] * 10)
        g, n = DY.lift(rms, v, CT.HZ, "speech")
        self.assertEqual(n, 1)
        at = lambda k: g[int((k * 6 + 2.5) / DY.HOP)]
        self.assertTrue(6 < at(10) <= DY.LIFT_MAX, at(10))
        self.assertLess(max(abs(at(3)), abs(at(17))), 0.3)
        self.assertLess(np.abs(np.diff(g)).max(), 0.3)                          # kein hörbarer Sprung
        self.assertEqual(DY.lift(*speechy([-25] * 20), CT.HZ, "speech")[1], 0)

    def test_nachtmodus_senkt_laute_stellen(self):
        rms, v = speechy([-28] * 20)
        rms[int(60.2 / DY.HOP):int(60.9 / DY.HOP)] = 0.5
        rms = np.concatenate([rms, np.full(2000, 0.5)])
        v = np.concatenate([v, np.zeros(int(20 * CT.HZ))])
        self.assertLess(DY.lift(rms, v, CT.HZ, "night")[0][-1000], -7)
        self.assertGreater(DY.lift(rms, v, CT.HZ, "speech")[0][-1000], -0.1)

    def test_begrenzer_haelt_die_grenze(self):
        rng = np.random.default_rng(1)
        peak = rng.uniform(0.01, 0.3, 5000)
        peak[[700, 703, 2500, 4999]] = 1.0
        red = DY.limit(peak, np.full(5000, 6.0), -1.5)
        self.assertLessEqual((DY.db(peak) + 6 - red).max(), -1.5 + 1e-6)
        self.assertGreater(red[2500 - 5], 5)                                    # senkt schon vor der Spitze ab
        self.assertLess(red[1500], 0.01)
        self.assertGreater(DY.headroom(peak, np.zeros(5000), -1.5), 6)
        c = DY.Curve(np.linspace(0, -10, 100), 48000)
        self.assertAlmostEqual(float(20 * np.log10(c.at(47990, 20)[10])), -10, delta=0.1)

    def test_uebersteuerung(self):
        t = np.arange(SR * 4) / SR
        clean = 1.6 * np.sin(2 * np.pi * 220 * t) * (0.6 + 0.4 * np.sin(2 * np.pi * 0.7 * t))
        p = write(self.path("hart.wav"), np.clip(clean, -0.99, 0.99).astype(np.float32))
        self.assertGreater(RS.declip(p, 0, ff.probe(p)["audio"][0], self.path("neu.mka")), 0)
        y = ff.read_all_mono(self.path("neu.mka"), 0, SR)
        self.assertEqual(len(y), len(t))
        err = lambda x: float(np.sqrt(np.mean((x[SR:-SR] - clean[SR:-SR]) ** 2)))
        self.assertLess(err(y), 0.5 * err(np.clip(clean, -0.99, 0.99)))          # näher am Original, nicht verschoben


class Stellen(Fall):
    def sound(self, dur=400, seed=0):
        """Rauschen mit Höhen, je zehn Sekunden vier Sekunden „Stimme“."""
        rng, n = np.random.default_rng(seed), dur * SR
        x = rng.standard_normal((n, 2)).astype(np.float32) * 0.01
        t = np.arange(n) / SR
        say = (t % 10 >= 3) & (t % 10 < 7)
        x[say] += (rng.standard_normal(say.sum()) * 0.08)[:, None]
        return x, np.array([1.0 if 3 <= (i / CT.HZ) % 10 < 7 else 0.0 for i in range(int(dur * CT.HZ))])

    def measure(self, x, v, name="a.flac"):
        return SC.measure(write(self.path(name), x), 0, v)

    def test_stellen(self):
        x, v = self.sound()
        good = self.measure(x, v)
        self.assertGreater(np.nanmin(SC.points(good)), 70)
        self.assertEqual((SC.unclear(good, good), SC.distorted(good), SC.width_changes(good), SC.timbre_changes(good, good), SC.better(good, good)), ([], [], [], [], []))
        y = x.copy()
        T = lambda s: s * SR
        y[T(50):T(80)] += np.random.default_rng(5).standard_normal((T(30), 2)).astype(np.float32) * 0.2       # Stimmen gehen unter
        y[T(120):T(150)] = np.clip(y[T(120):T(150)] * 20, -1, 1)                                             # übersteuert
        y[T(200):] = y[T(200):].mean(1, keepdims=True)                                                      # ab hier mono
        k = np.ones(16, np.float32) / 16
        y[T(300):] = np.stack([np.convolve(y[T(300):, c], k, "same") for c in (0, 1)], 1)                    # ab hier dumpf
        d = self.measure(y, v, "b.flac")
        self.assertEqual(SC.unclear(d, good), [(50.0, 80.0)])
        self.assertEqual(SC.distorted(d), [(120.0, 150.0)])
        self.assertEqual(SC.width_changes(d), [200.0])
        self.assertEqual([round(t, -1) for t, _ in SC.timbre_changes(d, good)], [300.0])
        got = SC.better(d, good)
        self.assertTrue(any(a <= 120 and b >= 140 for a, b, _ in got), got)


class Auftrag(Fall):
    def test_dritte_fassung_fuellt_den_rest(self):
        """Der ersten Fassung fehlen zwei Szenen, der zweiten nur eine davon nicht, die dritte hat alles."""
        en, de = film(5)
        T = lambda s: int(s * SR)
        cut = lambda *gaps: np.concatenate([de[T(a):T(b)] for a, b in gaps])
        a = write(self.path("en.flac"), en)
        b = write(self.path("de.flac"), cut((0, 40), (55, 100), (112, 150)))
        c = write(self.path("de2.flac"), cut((0, 100), (112, 150)))
        d = write(self.path("de3.flac"), np.concatenate([np.zeros(T(1.3), np.float32), de]))
        r, log = run(job(a, b, self.path("o"), out_name="drei", save_project=False, previews=False, de2_path=c, de_more=((d, 0),)))
        got = {int(s["alt"]): (round(s["a"]), round(s["b"])) for s in r["segments"] if s.get("alt")}
        self.assertEqual(set(got), {1, 2}, [x for x in log if "Fassung" in x])
        self.assertTrue(39 <= got[1][0] <= 41 and 54 <= got[1][1] <= 56, got)
        self.assertTrue(99 <= got[2][0] <= 101 and 111 <= got[2][1] <= 113, got)
        y = ff.read_all_mono(r["output"], 0, SR)
        for x in (44, 104):
            self.assertGreater(float(np.corrcoef(y[T(x):T(x + 6)], de[T(x):T(x + 6)])[0, 1]), 0.95)

    def test_aussetzer_aus_der_zweiten_fassung(self):
        """Ein kurzes und ein langes Loch im Ton der ersten Fassung: Die zweite hat beides sauber, also kommt es von dort"""
        en, de = film(5)
        T, bad = lambda s: int(s * SR), de.copy()
        for x, y in ((30, 30.8), (80, 86)):
            bad[T(x):T(y)] = 0
        two = np.concatenate([np.zeros(T(0.7), np.float32), de])
        a, b, c = (write(self.path(n), x) for n, x in (("en.flac", en), ("de.flac", bad), ("de2.flac", two)))
        r, log = run(job(a, b, self.path("o"), out_name="loch", save_project=False, previews=False, de2_path=c))
        y = ff.read_all_mono(r["output"], 0, SR)
        for x, z in ((30.1, 30.7), (81, 85)):
            self.assertGreater(float(np.corrcoef(y[T(x):T(z)], de[T(x):T(z)])[0, 1]), 0.95, (x, [q for q in r["segments"] if q["a"] < 90 and q["b"] > 29]))
        self.assertTrue(any("Aussetzer der ersten Fassung" in q for q in log))

    def test_je_szene_die_beste_von_dreien(self):
        """Die erste ist zwei Minuten lang schlecht, die zweite dort mäßig, die dritte sauber: Es kommt die dritte, nicht die erstbeste"""
        en, de = film(5)
        T = lambda s: int(s * SR)
        k, bad, fair = np.ones(24, np.float32) / 24, de.copy(), de.copy()
        bad[T(50):T(120)] = np.clip(np.convolve(de[T(50):T(120)], k, "same") * 12, -1, 1) * 0.99
        f = np.fft.rfft(de[T(50):T(120)])
        f[int(6500 * 70):] = 0                                                                    # nur etwas dumpf, über 6,5 kHz ist nichts
        fair[T(50):T(120)] = np.fft.irfft(f, T(70))
        p = [write(self.path(n), x) for n, x in (("en.flac", en), ("de.flac", bad), ("de2.flac", fair), ("de3.flac", de))]
        r, log = run(job(p[0], p[1], self.path("o"), out_name="drei", save_project=False, previews=False, de2_better=True, de2_path=p[2], de_more=((p[3], 0),)))
        got = [(s["alt"], round(s["a"]), round(s["b"])) for s in r["segments"] if s.get("better")]
        self.assertTrue(got and {g[0] for g in got} == {2}, (got, [x for x in log if "Bessere" in x]))
        y = ff.read_all_mono(r["output"], 0, SR)
        part = lambda x: x[T(75):T(105)] - x[T(75):T(105)].mean()
        self.assertGreater(float(np.corrcoef(part(y), part(de[:len(y)]))[0, 1]), 0.95)

    def test_lautes_logo_bremst_den_film_nicht(self):
        """„So laut wie möglich“: Ein brüllend lautes Verleih-Logo am Anfang darf den Film nicht leise halten und selbst nicht übersteuern."""
        en, de = (x[:100 * SR].copy() for x in film(4))
        k = 0.35 / max(np.abs(en).max(), np.abs(de).max())
        en, de = en * k, de * k
        t = np.arange(3 * SR) / SR
        for x in (en, de):
            x[:3 * SR] = (0.97 * np.sin(2 * np.pi * 300 * t)).astype(np.float32)
        r, _ = run(job(write(self.path("en.flac"), en), write(self.path("de.flac"), de), self.path("out"), boost="max"))
        new = np.abs(ff.read_all_mono(r["output"], 0, SR))
        db = lambda x: 20 * np.log10(x.max())
        self.assertGreater(db(new[10 * SR:90 * SR]), -3.0)           # vorher um -9 dB
        self.assertLess(db(new[:int(2.4 * SR)]), -1.0)

    def test_bessere_stelle_aus_zweiter_fassung(self):
        """Die erste Fassung ist eine Minute lang dumpf und übersteuert, die zweite dort sauber, aber 0,7 s versetzt."""
        en, de = film(5)
        T, bad = lambda s: int(s * SR), de.copy()
        k = np.ones(24, np.float32) / 24
        bad[T(60):T(120)] = np.clip(np.convolve(de[T(60):T(120)], k, "same") * 12, -1, 1) * 0.99
        two = np.concatenate([np.zeros(T(0.7), np.float32), de])
        a, b, c = (write(self.path(n), x) for n, x in (("en.flac", en), ("de.flac", bad), ("de2.flac", two)))
        kw = dict(save_project=False, previews=False, de2_path=c)
        r, log = run(job(a, b, self.path("o"), out_name="besser", de2_better=True, **kw))
        got = r["res"].get("better")
        self.assertEqual(len(got or []), 1, log[-1500:] if isinstance(log, str) else got)
        self.assertTrue(55 <= got[0][0] <= 75 and 105 <= got[0][1] <= 125, got)
        y = ff.read_all_mono(r["output"], 0, SR)
        part = lambda x: x[T(80):T(100)] - x[T(80):T(100)].mean()
        self.assertGreater(float(np.corrcoef(part(y), part(de[:len(y)]))[0, 1]), 0.95)         # sauber und an der richtigen Stelle
        asked = []
        r = run_job(job(a, b, self.path("o"), out_name="nein", de2_better=True, **dict(kw, review=True)), lambda m: None, lambda d: None, ask=lambda q: asked.append(q) or False, review=lambda d: d["segs"])
        self.assertIn("Diese Stelle daraus nehmen?", asked[-1])                   # mit Kontrolle wird gefragt, und Nein gilt
        self.assertIsNone(r["res"].get("better"))
        r, _ = run(job(a, b, self.path("o"), out_name="ohne", **kw))
        self.assertIsNone(r["res"].get("better"))


if __name__ == "__main__":
    main()
