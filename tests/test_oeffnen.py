"""Gespeicherte Filme schnell öffnen: Prüfton und Ergebnisse vom letzten Mal, Herrichten im Hintergrund."""
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from unittest import main, mock

import numpy as np
from hilfe import Fall, film, SR, write
from dubsplice import cache as CA, ff


class Pruefton(Fall):
    def test_genau_dieselben_werte(self):
        p = write(self.path("a.flac"), film(2)[0])
        x = np.random.default_rng(1).normal(size=8000 * 601).astype(np.float32)
        self.assertIsNone(CA.sound(p, 0, ["volume=1"], 8000))
        with mock.patch.object(CA.shutil, "disk_usage", return_value=mock.Mock(free=1e12)):
            CA.keep_sound(x, p, 0, ["volume=1"], 8000)
            CA.keep_sound(x[:8000], p, 1, [], 8000)                                  # zu kurz, lohnt nicht
        np.testing.assert_array_equal(CA.sound(p, 0, ["volume=1"], 8000), x)
        for other in ((p, 1, ["volume=1"], 8000), (p, 0, [], 8000), (p, 0, ["volume=1"], 8000, True)):
            self.assertIsNone(CA.sound(*other))
        os.utime(p, (1, 1))                                                          # die Quelle hat sich geändert
        self.assertIsNone(CA.sound(p, 0, ["volume=1"], 8000))

    def test_nicht_bei_wenig_platz_und_nicht_bei_schaeden(self):
        p, x = write(self.path("b.flac"), film(2)[0]), np.zeros(8000 * 601, np.float32)
        with mock.patch.object(CA.shutil, "disk_usage", return_value=mock.Mock(free=1e9)):
            CA.keep_sound(x, p, 0, [], 8000)
        with mock.patch.object(CA.shutil, "disk_usage", return_value=mock.Mock(free=1e12)), mock.patch.dict(ff.GAPS, {ff._cache_key(p, 0): 1.0}):
            CA.keep_sound(x, p, 0, [], 8000)
        self.assertIsNone(CA.sound(p, 0, [], 8000))

    def test_grenzen_je_art(self):
        """Der Ton verdrängt keine Messungen"""
        os.makedirs(CA.folder(), exist_ok=True)
        for k, n in enumerate(("1.ton", "2.ton", "3.npz")):
            q = os.path.join(CA.folder(), "probe" + n)
            with open(q, "wb") as f:
                f.write(b"x" * 1000)
            os.utime(q, (1000 + k, 1000 + k))
        have = sum(x[1] for x in CA._all() if x[2].endswith(".ton"))
        with mock.patch.object(CA, "SOUND", have - 500):
            CA.tidy()
        left = {n for n in os.listdir(CA.folder()) if n.startswith("probe")}
        self.assertEqual(left, {"probe2.ton", "probe3.npz"})
        for n in left:
            os.remove(os.path.join(CA.folder(), n))

    def test_ergebnis_nur_einmal(self):
        n = []
        make = lambda: n.append(1) or [[1.25, 2.5]]
        self.assertEqual([CA.worked_out("k" * 32, "probe", make) for _ in range(3)], [[[1.25, 2.5]]] * 3)
        self.assertEqual(len(n), 1)

    def test_je_datei(self):
        """Was nur an der Datei hängt, wird einmal gemessen. Was JSON verändern würde, wird nicht aufgehoben"""
        p, n = write(self.path("c.flac"), film(2)[0]), []
        self.assertEqual([CA.of_file(p, "probe", lambda: n.append(1) or dict(a=1.5, b=None)) for _ in range(2)], [dict(a=1.5, b=None)] * 2)
        self.assertEqual([CA.of_file(p, "paar", lambda: n.append(1) or dict(a=(1, 2))) for _ in range(2)], [dict(a=(1, 2))] * 2)
        self.assertEqual(len(n), 3)

    def test_bild_wird_wirklich_angesehen(self):
        from dubsplice import picture as PI
        from hilfe import ffmpeg
        ffmpeg("-f", "lavfi", "-i", "testsrc2=s=320x240:r=25:d=6", "-c:v", "libx264", self.path("v.mkv"))
        i = ff.probe(self.path("v.mkv"))
        for _ in range(2):
            out, th = PI.look_both(i, i)
            th.join(60)
            self.assertEqual((out[0]["height"], out[0] == out[1]), (240, True))


class Spaeter(Fall):
    def test_leser_wartet(self):
        """Wird die Spur noch hergerichtet, wartet jeder Leser, nur der nicht, der sie herrichtet"""
        p, go, done = write(self.path("a.flac"), film(2)[0]), threading.Event(), []

        def work():
            with ff.settling():
                ff.cached_audio(p, 0)
                go.wait(5)
                ff.AUDIO_CACHE[ff._cache_key(p, 0)] = p
                done.append("fertig")
        with ThreadPoolExecutor(1) as ex:
            ff.LATER[ff._cache_key(p, 0)] = ex.submit(work)
            try:
                t = threading.Thread(target=lambda: done.append(ff.decode_cmd(p, 0, SR)[0]))
                t.start()
                time.sleep(0.15)
                self.assertEqual(done, [])
                ff.cached_audio(p, 1)                                                # eine andere Spur wartet nicht
                go.set()
                t.join(5)
                self.assertEqual(done[0], "fertig")
                self.assertEqual(len(done), 2)
            finally:
                go.set()
                ff.LATER.clear()
                ff.AUDIO_CACHE.clear()

    def test_umrechnen_laesst_sich_abbrechen(self):
        p, q = write(self.path("a.flac"), film(4)[0]), threading.Event()
        q.set()
        with mock.patch.object(ff.shutil, "disk_usage", return_value=mock.Mock(free=1e12)):
            self.assertFalse(ff.prepare(p, 0, ["aresample=50050", "asetrate=48000"], SR, self.path("t.flac"), quit=q))
        self.assertEqual(ff.READY, {})

    def test_herrichten_hoert_auf(self):
        """Der Editor ist schon wieder zu: Dann wird nichts mehr fertig gerechnet"""
        from dubsplice import losses as LS
        q = threading.Event()
        with ff.settling(q):
            LS._stop()
            q.set()
            with self.assertRaises(ff.Cancelled):
                LS._stop()
        LS._stop()


if __name__ == "__main__":
    main()
