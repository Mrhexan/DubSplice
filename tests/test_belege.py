"""Belege: Geräusche und Bild bestätigen unabhängig voneinander, wo die Synchronfassung richtig liegt"""
from types import SimpleNamespace
from unittest import TestCase, main, mock

import numpy as np

from hilfe import *                                                     # noqa: F401, F403 – setzt den Suchpfad
from dubsplice import control as CT, evidence as EV, video as V

S = lambda a, b, d=0.0, **k: dict(src="de", a=float(a), b=float(b), d=float(d), **k)
VOICE = (None, np.ones(int(600 * CT.HZ)))


def motion(seed=1, still=()):
    """Bewegung im Bild je Zeitpunkt, 300 s. still: hier steht das Bild"""
    x = np.random.default_rng(seed).random((300 * V.VFPS, 4)) ** 4
    for a, b in still:
        x[int(a * V.VFPS):int(b * V.VFPS)] = 0
    return SimpleNamespace(x=x)


def look(track, t):
    i = np.clip(np.round(np.asarray(t) * V.VFPS).astype(int), 0, len(track.x) - 1)
    return track.x[i]


class Belege(TestCase):
    def setUp(self):
        p = mock.patch.object(V, "_motion", look)
        p.start()
        self.addCleanup(p.stop)

    def known(self, segs, times):
        return {EV._key(s): t for s, t in zip(EV.pieces(segs), times)}

    def test_bild_schliesst_luecken_der_geraeusche(self):
        """Geräusche belegen 0 bis 150 s, danach wird nur gesprochen. Das Bild bestätigt den Rest, außer dort, wo es steht"""
        segs, film = [S(0, 300)], motion(still=[(200, 240)])
        memo = self.known(segs, [list(np.arange(5.0, 150.0, 1.0))])
        shown = EV.pictures(segs, memo, film, film)
        r = EV.gather(segs, memo, shown, VOICE)
        self.assertEqual(len(r["open"]), 1)
        self.assertAlmostEqual(r["open"][0][0], 200, delta=11)
        self.assertAlmostEqual(r["open"][0][1], 240, delta=11)
        self.assertEqual({k for *_, k in r["good"]}, {"t", "p"})
        self.assertEqual(EV.gather(segs, memo, shown, (None, VOICE[1] * 0))["open"], [])                 # niemand spricht dort

    def test_falsche_lage_wird_nicht_bestaetigt(self):
        """Ab 150 s liegt der Ton eine Sekunde daneben: Das Bild passt bei einem anderen Versatz, also gibt es keinen Beleg"""
        film = motion()
        segs = [S(0, 150), S(150, 300, 1.0)]
        shown = EV.pictures(segs, self.known(segs, [list(np.arange(5.0, 150.0, 1.0)), []]), film, film)
        self.assertEqual([x for x in shown if x[0] >= 150], [])

    def test_bild_zaehlt_nur_wenn_es_den_geraeuschen_recht_gibt(self):
        segs, one, two = [S(0, 300)], motion(1), motion(1)
        two.x[: 60 * V.VFPS] = np.roll(one.x, 8, 0)[: 60 * V.VFPS]                                       # in der ersten Minute läuft das Bild anders als der Ton
        memo = self.known(segs, [list(np.arange(5.0, 150.0, 1.0))])
        self.assertEqual(EV.pictures(segs, memo, one, two), [])
        self.assertEqual(EV.pictures(segs, memo, None, None), [])

    def test_nach_einer_aenderung_gilt_der_beleg_nicht_mehr(self):
        segs, shown = [S(0, 100)], [(0.0, 100.0, 0.0)]
        memo = self.known(segs, [[]])
        self.assertEqual(EV.gather(segs, memo, shown, VOICE)["share"], 1.0)
        moved = [S(0, 100, 0.5)]
        self.assertEqual(EV.gather(moved, self.known(moved, [[]]), shown, VOICE)["share"], 0.0)
        cut = [S(0, 50), S(50, 100, 1.0)]
        self.assertTrue(EV.around([(10, 50, "t"), (50, 90, "p")], cut, 50.0))
        self.assertFalse(EV.around([(10, 30, "t"), (55, 90, "p")], cut, 50.0))                           # davor liegt der letzte Beleg zu weit weg
        short = [S(0, 50), S(50, 51.5, 1.0), S(51.5, 100)]
        self.assertFalse(EV.around([(10, 50, "t"), (52, 90, "t")], short, 50.0))                         # belegt sind nur die Nachbarn, nicht das kurze Stück
        self.assertIn("zusammen 1,7 min", EV.told(dict(open=[[0, 100]], share=0.5)))


if __name__ == "__main__":
    main()
