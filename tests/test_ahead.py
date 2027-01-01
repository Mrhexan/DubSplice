"""Schritte, die nebeneinander laufen: Ergebnisse, Fehler und Abbruch kommen an der richtigen Stelle an."""
import threading
import time
from unittest import main

import numpy as np
from hilfe import Fall, film, SR, write
from dubsplice import ahead as AH, control as CT, scenes as SC
from unittest import mock


class Voraus(Fall):
    def test_abholen_und_fehler(self):
        a, seen = AH.Ahead(), []
        a.start("x", lambda tell: (tell(0.5), time.sleep(0.15), 7)[-1])
        a.start("x", lambda tell: 8)                                     # gibt es schon
        self.assertIn("x", a)
        self.assertEqual(a.take("x", seen.append), 7)
        self.assertIn(0.5, seen)
        self.assertNotIn("x", a)
        a.start("y", lambda tell: 1 / 0)
        with self.assertRaises(ZeroDivisionError):
            a.take("y")
        a.start("y", lambda tell: 1 / 0)
        a.forget("y")                                                    # wird nicht gebraucht, also auch kein Fehler
        a.forget("gab es nie")
        a.stop()

    def test_stop_wartet_auf_laufendes(self):
        a, done, go = AH.Ahead(), [], threading.Event()
        for k in range(AH.MOST + 2):
            a.start(k, lambda tell, k=k: (go.wait(5), done.append(k)))
        threading.Timer(0.1, go.set).start()
        a.stop()
        self.assertEqual(sorted(done), list(range(AH.MOST)))             # was noch nicht dran war, fängt nicht mehr an

    def test_dieselben_stimmen_nur_einmal(self):
        """Zwei Schritte hören dieselbe Spur zugleich: Gerechnet wird einmal"""
        x, n = np.random.default_rng(3).normal(size=8000 * 61).astype(np.float32), []

        def slow(y):
            n.append(1)
            time.sleep(0.2)
            return np.ones(5, np.float32)
        out = []
        with mock.patch.object(CT, "_voice", side_effect=slow):
            ts = [threading.Thread(target=lambda: out.append(CT.voice(x))) for _ in range(3)]
            for t in ts:
                t.start()
            for t in ts:
                t.join()
        self.assertEqual((len(n), [len(v) for v in out]), (1, [5, 5, 5]))

    def test_stimmen_duerfen_nachkommen(self):
        """Klang je Stelle: gleiche Werte, ob die Stimmen am Anfang feststehen oder erst am Ende geliefert werden"""
        en, _ = film(2)
        p = write(self.path("a.flac"), en)
        v = (np.sin(np.arange(int(len(en) / SR * 31.25)) / 20) > 0).astype(np.float32)
        a, b = SC.measure(p, 0, v), SC.measure(p, 0, lambda: v)
        self.assertTrue(np.isfinite(a["clear"]).any())
        for k in a:
            np.testing.assert_array_equal(a[k], b[k])
        self.assertTrue(np.isnan(SC.measure(p)["speech"]).all())


if __name__ == "__main__":
    main()
