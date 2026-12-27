"""Kanäle, Formate und beschädigte Quellen."""
import os
import subprocess
from unittest import main, mock

import numpy as np
from hilfe import SR, Fall, O, ff, film, job, run, write
from dubsplice import webapp as WA
from dubsplice.loudness import track_loudness
from dubsplice.pipeline import valid_boost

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


class Lautheit(Fall):
    def rate(self, db, name="t.flac"):
        t = np.arange(20 * SR) / SR
        x = 10 ** (db / 20) * np.sin(2 * np.pi * 997 * t)
        return write(self.path(name), np.stack([x, x], 1))

    def test_messwert(self):
        # Normsignal nach EBU Tech 3341: 1-kHz-Ton in beiden Kanälen mit −23 dBFS hat −23 LUFS
        for db in (-23, -33):
            self.assertAlmostEqual(track_loudness(self.rate(db), 0), db, delta=0.2)
        self.assertIsNone(track_loudness(write(self.path("s.flac"), np.zeros((5 * SR, 2))), 0))

    def test_ziele(self):
        en, de = film(5)
        a, b = write(self.path("en.flac"), en * 0.5), write(self.path("de.flac"), de * 0.1)
        want = track_loudness(a, 0)
        for boost, aim in (("ref", want), ("lufs-30", -30.0), ("lufs-9", None)):
            with self.subTest(boost):
                r, log = run(job(a, b, self.path("o"), out_name=boost, boost=boost, save_project=False))
                got = track_loudness(r["output"], 0)
                self.assertAlmostEqual(r["res"]["loud"]["new"], got, delta=0.05)
                if aim is None:                         # geht nicht ohne Übersteuern: so weit wie möglich, und es wird gesagt
                    self.assertLess(got, -9.5)
                    self.assertLess(float(np.abs(ff.read_all_mono(r["output"], 0, SR)).max()), 0.86)
                    self.assertIn("Lautheitsziel", " ".join(r["warnings"]))
                else:
                    self.assertAlmostEqual(got, aim, delta=0.3)
        r, _ = run(job(a, b, self.path("o"), out_name="ohne", save_project=False))
        self.assertIn("leiser als der Originalton", " ".join(r["warnings"]))

    def test_angaben(self):
        for x in ("", "max", "ref", "lufs-23", "3", "-6.5"):
            self.assertTrue(valid_boost(x), x)
        for x in ("laut", "lufs", "lufs-5", "lufs-50", "25", "nan"):
            self.assertFalse(valid_boost(x), x)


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

    def _nach_dem_loch(self, quelle):
        """Wie weit liegt der Ton hinter der Lücke neben seinem Platz (s)?"""
        ganz = ff.read_all_mono(self.p, 0, 8000, expected_dur=60.0)
        x = ff.read_all_mono(quelle, 0, 8000, expected_dur=60.0, copy_to=self.path("kopie.mka"))
        noch = ff.PCMStream(ff.decode_cmd(quelle, 0, 8000, mono=True), 1, 1)       # alle späteren Durchgänge zählen genauso
        self.assertEqual(noch.read_rest(), len(x))
        noch.close()
        a, b = ganz[50 * 8000:54 * 8000], x[45 * 8000:59 * 8000]
        return int(np.argmax(np.correlate(b, a, "valid"))) / 8000 - 5.0

    def test_unlesbare_pakete_verschieben_nichts(self):
        """ffmpeg lässt unlesbare Pakete weg. Ohne Ausgleich läge alles dahinter zu früh."""
        q = self.path("defekt.mkv")
        ff.run([ff.FFMPEG, "-v", "error", "-y", "-i", self.p, "-c:a", "aac", "-bsf:a", "noise=amount='if(between(n,900,1050),1,0)'", q])
        self.assertLess(abs(self._nach_dem_loch(q)), 0.03)
        self.assertIn("durch Stille ersetzt", ff.read_note(q, 0))

    def test_fehlende_pakete_verschieben_nichts(self):
        q = self.path("loch.mkv")
        ff.run([ff.FFMPEG, "-v", "error", "-y", "-i", self.p, "-c:a", "copy", "-bsf:a", "noise=drop='between(n,900,1000)'", q])
        self.assertLess(abs(self._nach_dem_loch(q)), 0.03)

    def test_aac_aus_tv_aufnahme(self):
        q = self.path("tv.ts")
        ff.run([ff.FFMPEG, "-v", "error", "-y", "-i", self.p, "-c:a", "aac", q])
        self.assertTrue(ff.aac_in_ts(q, 0))
        self.assertFalse(ff.aac_in_ts(self.p, 0))
        self.assertGreater(len(ff.read_all_mono(q, 0, 8000, expected_dur=60.0, copy_to=self.path("k.mka"))) / 8000, 59)

    def test_aufnahme_vom_receiver(self):
        """.rec: Transportstrom mit Kopfdaten des Geräts davor. Verschlüsselt gespeicherte werden als solche benannt"""
        ff.run([ff.FFMPEG, "-v", "error", "-y", "-i", self.p, "-c:a", "mp2", "-muxrate", "2M", self.path("a.ts")])
        with open(self.path("a.ts"), "rb") as f:
            raw = f.read()
        q, z = self.path("Film.rec"), self.path("zu.rec")
        with open(q, "wb") as f:
            f.write(os.urandom(3760) + raw)
        self.assertIn(".rec", WA.MEDIA)
        self.assertGreater(len(ff.read_all_mono(q, 0, 8000, expected_dur=ff.probe(q)["duration"])) / 8000, 59)
        x = np.frombuffer(raw, np.uint8).copy()
        x[3::188] |= 0x80
        with open(z, "wb") as f:
            f.write(os.urandom(3760) + x.tobytes())
        self.assertFalse(ff.locked(q))
        with self.assertRaisesRegex(RuntimeError, "verschlüsselt gespeichert"):
            ff.probe(z)
        with self.assertRaisesRegex(WA.Problem, "verschlüsselt gespeichert"):
            WA.inspect(z)

    def test_aufnahme_beginnt_mitten_im_bild(self):
        """Fängt eine Aufnahme mitten in einer Bildgruppe an und beginnt eine nicht übernommene Spur früher als Bild und Ton, muss die neue Spur trotzdem genau zum Bild passen"""
        t, cut = self.path("t.ts"), self.path("Film.rec")
        ff.run([ff.FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=s=160x120:r=25:d=20", "-itsoffset", "-0.4", "-f", "lavfi", "-i", "sine=300:d=20", "-f", "lavfi", "-i", "sine=500:d=20", "-map", "0", "-map", "1", "-map", "2",
                "-c:v", "mpeg2video", "-g", "25", "-c:a", "mp2", t])
        with open(t, "rb") as f:
            raw = f.read()
        with open(cut, "wb") as f:
            f.write(raw[len(raw) // 188 // 3 * 188:])
        vi, new = ff.probe(cut), self.path("neu.flac")
        ff.run([ff.FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", "sine=700:d=8", new])
        want = ff.first_kept(vi) - vi["audio"][1]["start_time"]
        self.assertGreater(ff.first_kept(vi), vi["video"][0]["start_time"] + 0.01)
        audio, out = [(new, "ger", "Neu")], self.path("Fertig.mkv")
        plan = O.plan_tracks(vi, audio, tracks=[dict(kind="new"), dict(kind="audio", rel=1)])
        for lead in (0.0, 1.0):                      # 1: Ersatzweg mit neu verpacktem Bild
            info, pl = vi, plan
            if lead:
                ff.run([ff.FFMPEG, "-v", "error", "-y", "-i", cut, "-map", "0:V:0", "-c", "copy", self.path("nur.mkv")])
                info, pl = dict(ff.probe(self.path("nur.mkv")), lead=ff.first_kept(vi) - vi["start_time"]), (plan[0][:1], [])
            O.mux_mkv(info, audio, vi["audio"][1]["start_time"] - vi["start_time"], out, pl)
            got = ff.probe(out)
            for x in got["audio"]:
                self.assertAlmostEqual(got["video"][0]["start_time"] - x["start_time"], want, delta=0.03, msg=(lead, x["title"]))

    def test_wav_mit_16_bit(self):
        """16 Bit zum Muxen, 24 zum Weiterbearbeiten. Mit Rauschen gerundet, damit Leises nicht verzerrt"""
        x = (np.sin(np.arange(SR) * 0.05) * 1e-3).astype(np.float32)
        for bits in (16, 24):
            p = self.path(f"{bits}.wav")
            subprocess.run(O.writer_cmd(f"WAV (PCM {bits} Bit)", 1, SR, None, p), input=x.tobytes(), check=True)
            self.assertEqual(ff.probe(p)["audio"][0]["codec"], f"pcm_s{bits}le")
            y = ff.read_all_mono(p, 0, SR)
            self.assertEqual(len(y), len(x))
            self.assertLess(np.abs(y - x).max(), 1e-4)

    def test_videotext_passt_nicht_in_mkv(self):
        info = dict(audio=[], subs=[dict(rel=0, codec="dvb_teletext", lang="fin", title="", flags=[], default=False), dict(rel=1, codec="dvb_subtitle", lang="fin", title="", flags=[], default=False)])
        self.assertEqual([x["rel"] for x in O.plan_tracks(info, [("a", "ger", "Neu")])[1]], [1])
        self.assertEqual([x["rel"] for x in O.track_list(info)], [1])

    def test_scheitert_das_kopieren_wird_trotzdem_gelesen(self):
        x = ff.read_all_mono(self.p, 0, 8000, expected_dur=60.0, copy_to=self.path("gibt", "es", "nicht.mka"))
        self.assertLess(abs(len(x) - 60 * 8000), 800)

    def test_harmlose_meldung_ist_kein_schaden(self):
        with mock.patch.object(ff.PCMStream, "errors", return_value="[f32le @ 0x1] Application provided invalid, non monotonically increasing dts to muxer in stream 0: 5 >= 5\n"):
            ff.read_all_mono(self.p, 0, 8000, expected_dur=60.0)
        self.assertIsNone(ff.read_note(self.p, 0))

    def test_fast_nichts_gelesen(self):
        with self.assertRaisesRegex(RuntimeError, "nur 60.0 s"):
            ff.read_all_mono(self.p, 0, 8000, expected_dur=6000.0)


if __name__ == "__main__":
    main()
