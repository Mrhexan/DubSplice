"""Kanäle, Formate und beschädigte Quellen."""
import os
import subprocess
from unittest import main

import numpy as np
from hilfe import SR, Fall, O, ff, film, write

TONES = {1: [200], 2: [200, 400], 6: [200, 400, 800, 50, 1600, 3200], 8: [200, 400, 800, 50, 1600, 3200, 600, 1200]}


class Kanaele(Fall):
    def test_jeder_kanal_bleibt_an_seinem_platz(self):
        t = np.arange(4 * SR) / SR
        for fmt, spec in O.FORMATS.items():
            for ch in (1, 2, 6, 8):
                if ch > spec["maxch"]:
                    continue
                with self.subTest(f"{fmt}, {ch} Kanäle"):
                    raw = np.stack([0.2 * np.sin(2 * np.pi * f * t) for f in TONES[ch]], 1).astype(np.float32)
                    p = self.path("t." + spec["ext"])
                    subprocess.run(O.writer_cmd(fmt, ch, SR, O.default_bitrate(fmt, ch), p), input=raw.tobytes(), check=True)
                    got = subprocess.run(ff.decode_cmd(p, 0, SR, layout=O.LAYOUTS[ch]), capture_output=True, check=True).stdout
                    x = np.frombuffer(got, np.float32).reshape(-1, ch)[SR:2 * SR]
                    self.assertEqual([int(np.abs(np.fft.rfft(x[:, c])).argmax()) for c in range(ch)], TONES[ch])


class Lesefehler(Fall):
    def setUp(self):
        super().setUp()
        self.p = write(self.path("q.ac3"), film(4)[0][:60 * SR], "-c:a", "ac3", "-b:a", "192k")

    def test_heile_datei(self):
        ff.read_all_mono(self.p, 0, 8000, expected_dur=60.0)
        self.assertIsNone(ff.read_note(self.p, 0))

    def test_beschaedigte_stelle(self):
        n = os.path.getsize(self.p)
        with open(self.p, "r+b") as f:
            f.seek(n // 2)
            f.write(os.urandom(6000))
        ff.read_all_mono(self.p, 0, 8000, expected_dur=60.0)
        self.assertIn("beschädigte Stelle", ff.read_note(self.p, 0))

    def test_abgeschnitten(self):
        os.truncate(self.p, os.path.getsize(self.p) // 2)
        ff.read_all_mono(self.p, 0, 8000, expected_dur=60.0)
        self.assertIn("unvollständig", ff.read_note(self.p, 0))


if __name__ == "__main__":
    main()
