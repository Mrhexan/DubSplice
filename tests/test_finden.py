"""Stille Stellen, Lesetempo, Szene nach Bild, kleine Fassung fürs Handy."""
import unittest

import numpy as np

from hilfe import Fall
from dubsplice import ff, filetools as FT, findtools as FI, output as O


class Finden(Fall):
    def test_stille(self):
        lv = np.full(200, -20.0)
        lv[50:80] = -90
        lv[60] = -30                                    # ein Knacks
        lv[150:155] = -90
        self.assertEqual([(round(a, 1), round(b, 1)) for a, b in FI.quiet_spans(lv, 2.0)], [(5.0, 8.0)])
        self.assertEqual(len(FI.quiet_spans(lv, 0.4)), 2)
        self.assertEqual(FI.quiet_spans(np.full(50, -20.0), 1.0), [])

    def test_lesetempo(self):
        cues = [(0.0, 3.0, "Kurz."), (5.0, 6.0, "x" * 60), (10.0, 11.0, "y" * 60), (11.5, 14.0, "Danach.")]
        new, told = FI.slower(cues, 20)
        self.assertEqual([round(t[0]) for t in told], [5, 10])
        self.assertEqual(new[1][:2], (5.0, 8.0))                                      # genug Platz
        self.assertAlmostEqual(new[2][1], 11.42)                                      # nur bis vor die nächste Zeile
        self.assertEqual(new[3], cues[3])
        p = self.path("a.de.srt")
        O.write_srt(cues, p)
        r = FI.pace(p, dict(fix=True), lambda *a: None)
        self.assertTrue(r["out"].endswith(".lesbar.srt"))
        self.assertIn("2 Zeilen stehen jetzt länger. 1 ", r["text"])
        self.assertIsNone(FI.pace(p, {}, lambda *a: None)["out"])

    def test_szene_und_handy(self):
        film, pic = self.path("film.mkv"), self.path("bild.png")
        ff.run([ff.FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", "mandelbrot=s=640x360:r=25:start_scale=2:end_scale=0.0005:end_pts=600", "-f", "lavfi", "-i", "sine=300", "-t", "24", "-c:v", "libx264", "-preset", "ultrafast", "-g", "50", "-c:a", "aac", film])
        ff.run([ff.FFMPEG, "-v", "error", "-y", "-ss", "9.3", "-i", film, "-frames:v", "1", "-vf", "eq=brightness=0.05:contrast=0.9,scale=480:-2,pad=480:360:0:45", pic])          # anders hell, mit Balken
        r = FI.scene(film, dict(picture=pic), lambda *a: None)
        t = r["lines"][0].split(":")
        self.assertAlmostEqual(int(t[0]) * 3600 + int(t[1]) * 60 + int(t[2]), 9, delta=1)
        self.assertRaises(FT.ToolError, FI.scene, film, {}, lambda *a: None)
        out = FI.phone(film, dict(start="0:00:04", mins=0.1), lambda *a: None)["out"]
        i = ff.probe(out)
        self.assertAlmostEqual(i["duration"], 6.0, delta=0.3)
        self.assertEqual((i["video"][0]["codec"], len(i["audio"])), ("h264", 1))


if __name__ == "__main__":
    unittest.main()
