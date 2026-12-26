"""Dub Doctor: eingebaute Schäden müssen gefunden werden, ein guter Film bleibt ohne Befund."""
from unittest import main, mock

import numpy as np
from hilfe import SR, Fall, ffmpeg, film, write
from dubsplice import control as CT, doctor as DO, ff

HZ = CT.HZ


def pair():
    """(Original, Synchronfassung): gleiche Geräusche, aber deutlich hörbare eigene Stimmen."""
    out = []
    for k, x in enumerate(film(5)):
        rng = np.random.default_rng(100 + k)
        n = rng.standard_normal(len(x) // 6 + 1).repeat(6)[:len(x)] * np.repeat(rng.random(len(x) // 4800 + 1), 4800)[:len(x)]
        out.append(((x + n * x.std() * 1.6) * 0.25).astype(np.float32))
    return out


class Doctor(Fall):
    def movie(self, name, dub, orig, langs=("ger", "eng")):
        a, b = write(self.path(name + "1.flac"), dub), write(self.path(name + "2.flac"), orig)
        ffmpeg("-i", a, "-i", b, "-map", "0:a", "-map", "1:a", "-c", "copy", "-metadata:s:a:0", "language=" + langs[0], "-metadata:s:a:1", "language=" + langs[1],
               self.path(name + ".mka"))
        return self.path(name + ".mka")

    def check(self, path, talk=lambda t: True, **k):
        """Die künstlichen Stimmen erkennt keine Spracherkennung: talk(t) sagt, wo gesprochen wird."""
        v = lambda x: np.array([float(talk(i / HZ)) for i in range(int(len(x) / 8000 * HZ))], np.float32)
        with mock.patch.object(CT, "voice", v), mock.patch.object(CT, "dialogs", return_value=[]):
            return DO.check(path, **k)

    def test_stimmen_bleiben_klar(self):
        """Vor der Spracherkennung wird auf 8 kHz verkleinert: Zischlaute müssen bleiben, was darüber liegt, darf nicht zurückklappen."""
        db = lambda f: 20 * np.log10(abs((DO._lowpass() * np.exp(-2j * np.pi * f * np.arange(95) / DO.FINE)).sum()) + 1e-9)
        for f in (300, 1000, 2000, 3000):
            self.assertGreater(db(f), -1, f)
        self.assertLess(db(5000), -50)

    def test_guter_film(self):
        en, de = pair()
        r = self.check(self.movie("gut", de, en))
        self.assertEqual([x["title"] for x in r["items"] if x["level"]], [])
        self.assertGreaterEqual(r["total"], 95)
        self.assertEqual((r["dub"], r["orig"], r["dub_name"], r["orig_name"]), (0, 1, "Deutsch", "Englisch"))
        self.assertIn("sehr gut", DO.lines(r)[0])
        with open(DO.write_report(r), encoding="utf-8") as f:
            self.assertIn("Synchronität", f.read())

    def test_lied_in_beiden_fassungen(self):
        """Läuft auch in der Synchronfassung selbst der Originalton, etwa bei einem Lied, kostet das keine Punkte. Ohne Projektdatei lässt sich das nicht wissen."""
        import json
        en, de = pair()
        x = de.copy()
        x[60 * SR:100 * SR] = en[60 * SR:100 * SR]
        path = self.movie("lied", x, en)
        points = lambda r: next(p["points"] for p in r["parts"] if p["name"] == "Vollständigkeit")
        got = []
        for src in (None, "de", "en"):
            if src:
                with open(path[:-4] + ".dubsplice.json", "w", encoding="utf-8") as f:
                    json.dump(dict(E_dur=len(x) / SR, segs=[dict(src="de", a=0, b=50), dict(src=src, a=50, b=110), dict(src="de", a=110, b=len(x) / SR)]), f)
            r = self.check(path)
            got.append((points(r) == 100, any("schon in der anderen Fassung" in i["title"] for i in r["items"]), any("mitsamt" in i["title"] for i in r["items"])))
        self.assertEqual(got, [(False, False, True), (True, True, False), (False, False, True)])

    def test_schaeden(self):
        en, de = pair()
        x, T = de.copy(), lambda t: int(t * SR)
        x[T(20):T(24)] = en[T(20):T(24)] * 0.5          # Originalton eingesetzt
        x[T(40):T(42)] = 0                              # Aussetzer
        x[T(59):T(61)] *= 0.05
        x[T(60):T(60) + 4] = 0.9                        # Knackser
        x[T(80):T(120)] = de[T(80) - T(0.3):T(120) - T(0.3)]        # 0,3 s zu spät
        r = self.check(self.movie("kaputt", x, en))
        hit = {}
        for i in r["items"]:
            for k in ("Originalton", "Aussetzer", "Knackser", "daneben"):
                if k in i["title"]:
                    hit[k] = i["places"]
        near = lambda k, a, b, tol: self.assertTrue(any(abs(p[0] - a) < tol and abs(p[1] - b) < tol for p in hit.get(k, [])), (k, hit.get(k)))
        near("Originalton", 20, 24, 1.5)
        near("Aussetzer", 40, 42, 0.3)
        near("Knackser", 60, 60, 0.1)
        near("daneben", 80, 120, 14)
        self.assertLess(r["total"], 78)

    def test_ganze_spur_versetzt_und_sonderfaelle(self):
        en, de = pair()
        r = self.check(self.movie("spaet", np.roll(de, int(0.4 * SR)), en))
        self.assertIn("400 ms zu spät", r["items"][0]["title"])
        self.assertEqual(r["grade"], "schwach")
        one = self.check(write(self.path("allein.flac"), de))                       # ohne Originalton: nur, was sich messen lässt
        self.assertIsNone(one["parts"][0]["points"])
        self.assertIn("nur eine Tonspur", " ".join(one["notes"]))
        i = ff.probe(self.movie("andersrum", en, de, ("eng", "ger")))
        self.assertEqual(DO.tracks(i), (1, 0))                                      # Deutsch steht hinten
        self.assertTrue(DO.clip(self.path("spaet.mka"), 0, 20.0).startswith(b"\x00\x00\x00"))


class UeberMinuten(Fall):
    def test_schwacher_ton_mit_versatz(self):
        """Kaum gemeinsame Geräusche: Kurze Stücke ergeben nichts, über Minuten zeigt sich der Versatz in der Mitte des Films."""
        r, n = np.random.default_rng(8), 600 * 8000
        gemeinsam, a, b = (np.convolve(r.standard_normal(n), [1, -0.6], "same").astype(np.float32) for _ in range(3))
        O, D = 0.17 * gemeinsam + a, b.copy()
        for u, w, d in ((0, 200, 0), (200, 400, 1200), (400, 600, 0)):
            u, w = u * 8000, w * 8000
            D[u + d:w + d] += 0.17 * gemeinsam[u:w][:len(D[u + d:w + d])]
        self.assertEqual(DO._agree(DO._offsets(D, O, 200.0, lambda f: None)), [])
        got = DO._over_minutes(D, O, 600.0, [])
        self.assertTrue(any(abs(o - 0.15) < 0.003 and 180 <= u and w <= 420 for u, w, o, _ in got), got)
        self.assertTrue(all(min(abs(o), abs(o - 0.15)) < 0.003 for _, _, o, _ in got), got)
        self.assertEqual(DO._over_minutes(D, b[::-1].copy(), 600.0, []), [])


if __name__ == "__main__":
    main()
