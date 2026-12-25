"""Synchronfassungen: gleiche oder andere Stimmen, Art der Spur, Einsatzzeiten, fremde Sprache."""
from unittest import TestCase, main

import numpy as np
from hilfe import ff                                        # setzt den Suchpfad  # noqa: F401
from dubsync import control as CT, dubs as DU

SR = DU.SR


def voice(seed, dur=400, on=lambda t: t % 10 < 7):
    """„Stimme“: Silben mit wechselndem Klang; dazu die Sprechwahrscheinlichkeit."""
    rng, n = np.random.default_rng(seed), dur * SR
    t = np.arange(n) / SR
    x = np.zeros(n, np.float32)
    step = SR // 6
    for i in range(0, n - step, step):
        if on(i / SR):
            f = rng.uniform(300, 3000, 3)
            x[i:i + step] = (np.sin(2 * np.pi * f[:, None] * t[None, i:i + step]) * rng.uniform(0.05, 0.4, 3)[:, None]).sum(0) * np.hanning(step)
    p = np.array([1.0 if on(i / CT.HZ) else 0.0 for i in range(int(dur * CT.HZ))])
    return x, p


class Stimmen(TestCase):
    def test_gleiche_und_andere_stimmen(self):
        rng = np.random.default_rng(9)
        (a, p), (b, _) = voice(1), voice(2)
        music = rng.standard_normal(len(a)).astype(np.float32) * 0.01
        poor = np.convolve(a, np.ones(4) / 4, "same") * 0.3 + rng.standard_normal(len(a)) * 0.004           # dumpf, leise, verrauscht
        self.assertTrue(DU.same_voices(a + music, poor.astype(np.float32), p)["same"])
        self.assertIs(DU.same_voices(a + music, b + music, p)["same"], False)                              # nur die Musik ist gleich
        late = np.concatenate([np.zeros(3 * SR, np.float32), a])
        self.assertTrue(DU.same_voices(a, late, p, lambda t: 3.0)["same"])
        self.assertIsNone(DU.same_voices(a[:SR * 60], a[:SR * 60], p)["same"])                             # zu kurz für ein Urteil

    def test_art_der_spur(self):
        film = lambda t: t % 20 < 8
        a, pa = voice(1, on=film)
        extra, pe = voice(3, on=lambda t: 9 < t % 20 < 18)
        talk, pt = voice(4, on=lambda t: t % 20 < 18.5)
        other, po = voice(5, on=film)
        self.assertEqual(DU.kind(a, a * 0.5, pa, pa), "same")
        self.assertEqual(DU.kind(a, a + extra, pa, np.maximum(pa, pe)), "described")
        self.assertEqual(DU.kind(a, talk + a * 0.1, pa, pt), "commentary")
        self.assertEqual(DU.kind(a, other, pa, po), "other")

    def test_einsatzzeiten(self):
        rng = np.random.default_rng(3)
        p, q, t = np.zeros(int(900 * CT.HZ)), np.zeros(int(900 * CT.HZ)), 5.0
        while t < 880:
            n = rng.uniform(1, 3)
            p[int(t * CT.HZ):int((t + n) * CT.HZ)] = 1
            u = t + 0.2 + rng.uniform(-0.1, 0.1)
            q[int(u * CT.HZ):int((u + n) * CT.HZ)] = 1
            t += n + rng.uniform(1.5, 4)
        r = DU.timing(p, q)
        self.assertAlmostEqual(r["start"], 0.2, delta=0.05)
        self.assertGreater(r["near"], 0.95)
        self.assertIn("später", DU.timing_words(r))
        self.assertAlmostEqual(DU.timing(p, q, 0.2)["start"], 0.0, delta=0.05)
        self.assertIsNone(DU.timing(p[:500], q[:500]))

    def test_fremde_sprache(self):
        found = [(0.0, "de", 0.95), (120.0, "en", 0.97), (240.0, "en", 0.5), (360.0, "nl", 0.9)]
        self.assertEqual(DU.foreign_spans(found, "de"), [(120.0, 145.0, "en")])          # unsicher und leicht verwechselbar zählt nicht


if __name__ == "__main__":
    main()
