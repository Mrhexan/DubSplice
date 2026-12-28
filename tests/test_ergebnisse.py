"""Wo fehlt die Synchronfassung, und worin unterscheiden sich zwei Ergebnisse?"""
import json
from unittest import main

import numpy as np

from hilfe import SR, Fall, write
from dubsplice import resultlist as RL

S = lambda src, a, b, **k: dict(src=src, a=float(a), b=float(b), **k)


class Ergebnisse(Fall):
    def project(self, name, segs, **k):
        p = self.path(name + ".dubsplice.json")
        with open(p, "w", encoding="utf-8") as f:
            json.dump(dict(version=1, job=dict(en_path=self.path("film.flac"), de_path=self.path("dub.flac"), en_track=0, ref_lang="en", adj_lang="de"), segs=segs, E_dur=60.0, **k), f)
        return p

    def test_fehlende_stellen(self):
        segs = [S("de", 0, 10, d=0.0), S("en", 10, 14), S("de", 14, 14.1, d=0.0), S("en", 14.1, 20), S("de", 20, 30, d=0.0), S("en", 30, 30.4), S("de", 30.4, 40, d=0.0), S("en", 40, 45, glitch=True), S("sil", 50, 52), S("en", 55, 58, calm=True)]
        self.assertEqual(RL.gaps(segs), [(10.0, 20.0, False), (50.0, 52.0, False), (55.0, 58.0, True)])
        r = RL.missing(self.project("a", segs))                                # die Quelle fehlt: Dann steht nur Zeit und Länge da
        self.assertEqual((len(r["rows"]), r["total"], r["rows"][0]["said"]), (3, 15.0, None))
        write(self.path("film.flac"), np.zeros((SR * 60, 2), np.float32))
        r = RL.missing(self.project("a", segs))
        self.assertEqual(r["rows"][0]["said"], 0.0)
        self.assertIn("0:00:10 bis 0:00:20, 10 s, kein Dialog", RL.missing_text(r))

    def test_zwei_ergebnisse(self):
        one = [S("de", 0, 20, d=1.0), S("de", 20, 30, d=1.0), S("en", 30, 35, gain=0.0), S("de", 35, 60, d=2.0)]
        two = [S("de", 0, 20.1, d=1.003), S("de", 20.1, 30, d=1.5), S("en", 30, 35, gain=-4.0), S("de", 35, 50, d=2.0), S("en", 50, 60, calm=True)]
        rows = RL.differ(one, two)
        self.assertEqual([(r["a"], r["b"], r["was"], r["now"]) for r in rows], [(20.1, 30.0, "de", "de"), (30.0, 35.0, "en", "en"), (50.0, 60.0, "de", "calm")])
        self.assertEqual([RL.told(r, "Englisch", "Deutsch") for r in rows], ["Deutsch aus einer anderen Stelle der Aufnahme, 0,50 s weiter hinten", "4 dB leiser", "vorher Deutsch, jetzt Englisch ohne Stimme"])
        r = RL.compare(self.project("alt", one), self.project("neu", two))
        self.assertEqual((r["cuts"], r["missing"]), ((3, 4), (5.0, 15.0)))
        self.assertEqual(RL.differ(one, one), [])
        p = self.project("fremd", one)
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
        d["job"]["en_path"] = "anderer.mkv"
        with open(p, "w", encoding="utf-8") as f:
            json.dump(d, f)
        self.assertRaises(RL.ResultError, RL.compare, self.project("alt", one), p)


if __name__ == "__main__":
    main()
