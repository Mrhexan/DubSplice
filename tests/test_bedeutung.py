"""Sätze nach der Bedeutung zuordnen: ohne Whisper prüfbar, weil Mitschriften nur Listen sind."""
from unittest import TestCase, main, mock

import numpy as np
from hilfe import job
from dubsplice import control as CT, meaning as MN, pipeline as PL

EN = [(10.0, 12.0, "The captain locked the airlock before the explosion"), (13.0, 14.0, "Where is Doctor Banks?"), (16.0, 18.0, "She took the medicine from the cargo bay"),
      (20.0, 21.0, "I don't know."), (24.0, 26.0, "We have oxygen for five days")]
DE = [(14.2, 16.0, "Before the explosion the captain had the airlock locked"), (17.1, 18.0, "Doctor Banks, where is she?"), (20.3, 22.0, "She stole medicine out of the cargo hold"),
      (24.1, 25.0, "No idea."), (28.0, 30.0, "The oxygen lasts five days")]


class Bedeutung(TestCase):
    def test_versatz_aus_mehreren_saetzen(self):
        got = MN.offsets(EN, DE, 15)
        self.assertAlmostEqual(got[0][0], 4.15, delta=0.2)
        self.assertGreaterEqual(got[0][2], 3)

    def test_fremder_text(self):
        other = [(5.0, 7.0, "Pass me the salt please"), (9.0, 11.0, "Grandma bakes on Sundays"), (15.0, 16.0, "The train leaves at nine")]
        self.assertFalse(MN.sure(MN.offsets(EN, other, 15)))
        self.assertEqual(MN.offsets(EN, [], 15), [])
        self.assertFalse(MN.sure([(1.0, 2.5, 3), (5.0, 2.2, 3)]))              # zwei gleich gute Stellen: keine Entscheidung

    def test_mitschrift_auch_mit_amd_und_intel_karten(self):
        """whisper.cpp kennt nur einzelne Wörter. Mitschrift und Bedeutung brauchen ganze Sätze und nehmen dann den Prozessor, statt aufzugeben"""
        from dubsplice import speech as SP
        card, cpu, asked = object(), mock.Mock(detect_language=1), []

        def get(name, log, device="auto", progress=None):
            asked.append(device)
            return cpu if device == "cpu" else card
        with mock.patch.object(SP, "get_model", get):
            self.assertIs(SP.full_model("small", None), cpu)
        self.assertEqual(asked, ["auto", "cpu"])
        with mock.patch.object(SP, "get_model", return_value=cpu) as g:
            self.assertIs(SP.full_model("small", None), cpu)
            g.assert_called_once()

    def test_untertitel_nur_als_zugabe(self):
        """Mit Untertiteln der Referenz kommt höchstens ein Vorschlag dazu, die bisherigen bleiben, wie sie sind"""
        x, wrong = np.zeros(8000 * 200, np.float32), [(a + 40, b + 40, "Nothing in common here") for a, b, _ in EN]
        for said in (EN, wrong):
            with mock.patch.object(MN.SP, "whisper_available", return_value=True), mock.patch.object(MN.SP, "get_model", return_value=mock.Mock(detect_language=1)), \
                    mock.patch.object(MN, "write_down", side_effect=lambda m, y, lang, t0: said if lang == "en" else DE):
                go = lambda **k: MN.find(x, x, 8000, 8, 30, 0.0, "en", "de", **k)
                old, new = go(), go(cues=EN)
            self.assertEqual(new[:len(old[:2])], old[:2])
            self.assertLessEqual(len(new), 3)
            self.assertAlmostEqual(min(abs(o[0] - 4.15) for o in new), 0, delta=0.2)

    def test_rhythmus_legt_fein(self):
        rng = np.random.default_rng(2)
        p = np.repeat(rng.random(400) > 0.5, 20).astype(float)
        q = np.roll(p, int(3.2 * CT.HZ))
        d, c = MN.settle((p, q), CT.HZ, 60, 90, 4.4)
        self.assertAlmostEqual(d, 3.2, delta=0.04)
        self.assertGreater(c, 0.95)

    def test_gegenprobe_im_auftrag(self):
        """Eine Stelle liegt nach der Bedeutung richtig, eine kommt 1,2 s zu früh (sie gehört zu 3,8 s Versatz, liegt aber bei 5), über die dritte weiß man nichts."""
        spots = [dict(a=x, b=x + 10, lag=0.8, sure=False) for x in (100.0, 200.0, 300.0)]
        res, log = dict(dialog=spots), []
        found = iter(([(5.05, 6.0, 4)], [(3.8, 6.0, 4)], []))
        with mock.patch.object(MN, "find", side_effect=lambda *a, **k: next(found)), mock.patch.object(PL.SP, "whisper_available", return_value=True):
            PL._by_meaning(job("a", "b", "c"), res, [dict(src="de", a=0.0, b=900.0, d=5.0)], (0, 0), None, log.append, PL._NoTracker())
        self.assertEqual([(x["a"], x["lag"], x["sure"]) for x in res["dialog"]], [(200.0, -1.2, True), (300.0, 0.8, False)])
        self.assertIn("1 von 3", log[0])
        self.assertIn("4 Sätze", CT.text(res["dialog"][0], "Deutsch"))
        self.assertIn("zu früh", CT.text(res["dialog"][0], "Deutsch"))

    def test_gleiche_richtung_wie_der_rhythmus(self):
        """Rhythmus und Bedeutung nennen dieselbe Richtung: Der Ton gehört zu Versatz 0 und liegt 0,8 s daneben"""
        rng = np.random.default_rng(3)
        p = np.convolve(np.repeat((rng.random(2000) > .55).astype(float), int(CT.HZ * .35)), np.ones(9) / 9, "same")
        for d in (0.8, -0.8):
            segs = [dict(src="de", a=1.0, b=len(p) / CT.HZ - 3, d=d)]
            lag = CT.dialogs(p, p, segs)[0]["lag"]
            res = dict(dialog=[dict(a=100.0, b=110.0, lag=lag, sure=False)])
            with mock.patch.object(MN, "find", return_value=[(0.0, 6.0, 4)]), mock.patch.object(PL.SP, "whisper_available", return_value=True):
                PL._by_meaning(job("a", "b", "c"), res, segs, (0, 0), None, lambda m: None, PL._NoTracker())
            self.assertAlmostEqual(res["dialog"][0]["lag"], lag, delta=0.1)
            self.assertEqual(lag < 0, d > 0)

    def test_bleibt_nach_aenderung_und_zurueck(self):
        """Nach einer Änderung prüft nur noch der Rhythmus. Was die Bedeutung ergab, gilt weiter, solange der Ton dort gleich liegt"""
        from dubsplice.webapp import Queue
        x, d = dict(a=100.0, b=110.0, lag=-0.6, sure=True, meant=4, at=5.0), {}
        d["res"] = dict(dialog=[x])
        seg = lambda v: [dict(src="de", a=0.0, b=900.0, d=v)]
        Queue._meant(d)
        other = dict(a=300.0, b=310.0, lag=0.9, sure=False)
        self.assertEqual(Queue._meant(d, seg(5.6), [other]), [other])                       # verschoben: erledigt
        self.assertEqual(Queue._meant(d, seg(5.0), [dict(x, sure=False), other]), [x, other])         # zurückgenommen: wieder da


if __name__ == "__main__":
    main()
