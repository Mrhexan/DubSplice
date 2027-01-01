"""Womit ein Bild kodiert wurde, steht im technischen Vergleich."""
from unittest import main

from hilfe import Fall, ffmpeg
from dubsplice import techinfo as TI


class Kodiert(Fall):
    def clip(self, name, *how):
        ffmpeg("-f", "lavfi", "-i", "testsrc2=s=128x96:r=25:d=1", "-pix_fmt", "yuv420p", *how, self.path(name))
        return self.path(name)

    def test_x264_sagt_wie(self):
        self.assertEqual(TI.made_with(self.clip("a.mkv", "-c:v", "libx264", "-crf", "18")), "x264, CRF 18")
        self.assertEqual(TI.made_with(self.clip("b.mp4", "-c:v", "libx264", "-crf", "20.5")), "x264, CRF 20,5")
        self.assertEqual(TI.made_with(self.clip("c.mkv", "-c:v", "libx264", "-b:v", "900k")), "x264, ein Durchgang, 900 kbit/s")

    def test_ohne_angabe(self):
        p = self.clip("d.mkv", "-c:v", "mpeg2video")
        self.assertEqual((TI.made_with(p), TI.made_with(self.path("fehlt"))), ("", ""))
        rows = {r["label"]: (r["a"], r["b"]) for r in TI.compare(TI.read(p), TI.read(self.clip("e.mkv", "-c:v", "libx264", "-crf", "22")))["rows"]}
        self.assertEqual(rows["Bild kodiert mit"], ("keine Angabe", "x264, CRF 22"))
        self.assertNotIn("Bild kodiert mit", [r["label"] for r in TI.compare(TI.read(p), TI.read(p))["rows"]])


if __name__ == "__main__":
    main()
