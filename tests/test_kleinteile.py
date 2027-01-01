"""Dialog-Kontrolle, Auffrischen, DVD-Zeiten und die Browser-Schnittstelle."""
import json
import os
import re
import subprocess
import threading
import time
import urllib.error
import urllib.request
from fractions import Fraction
from unittest import TestCase, main, mock

import numpy as np
from hilfe import SR, Fall, film, rich_file
from dubsplice import analysis as A, pipeline as PL
from dubsplice import anchor as AN, control as CT, dvd, ff, restore as RS, webapp as WA


class Zwischenordner(Fall):
    def test_liegengebliebenes_verschwindet(self):
        """Nach einem Absturz bleiben Zwischendateien liegen. Weg kommen nur eigene, an denen sich seit Tagen nichts tat."""
        d, long = self.path("tmp"), time.time() - 9 * 86400
        for n in ("dubsplice_alt", "dubsplice_lebt", "fremd_alt"):
            os.makedirs(os.path.join(d, n))
            for f in (os.path.join(d, n, "ton.flac"), os.path.join(d, n)):
                if f.endswith(".flac"):
                    open(f, "w").close()
                os.utime(f, (long, long))
        os.utime(os.path.join(d, "dubsplice_lebt", "ton.flac"))
        open(os.path.join(d, "dubsplice_ton_x.mka"), "w").close()
        with mock.patch.object(ff.tempfile, "gettempdir", return_value=d):
            self.assertEqual(ff.sweep(), 1)
        self.assertEqual(sorted(os.listdir(d)), ["dubsplice_lebt", "dubsplice_ton_x.mka", "fremd_alt"])

    def test_haengendes_programm_haelt_nichts_fest(self):
        """Nach einem Abbruch wartet ffmpeg auf einen Leser, den es nicht mehr gibt. Unter Windows bliebe damit der Zwischenordner liegen"""
        from dubsplice import ff
        d = self.path("ordner")
        os.makedirs(d)
        with ff.workdir("_probe_", d) as td:
            x = os.path.join(td, "x.wav")
            ff.run([ff.FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", "sine=d=60", x])
            s = ff.PCMStream([ff.FFMPEG, "-v", "error", "-i", x, "-f", "f32le", "pipe:1"], 1, 1000)
            s.read(0, 1000)
            self.assertEqual(ff.children(td), [s.p])
        self.assertIsNotNone(s.p.poll())
        self.assertEqual(os.listdir(d), [])

    def test_abbruch_gibt_offene_dateien_frei(self):
        """Die Datei steckt in der Fehlerkette, während aufgeräumt wird. Der Mac löscht sie trotzdem, Windows nicht"""
        import weakref
        from dubsplice import ff
        held = []

        def work(td):
            f = open(os.path.join(td, "x"), "wb")       # noqa: SIM115 – bleibt mit Absicht offen
            held.append(weakref.ref(f))
            try:
                raise OSError("Platte")
            except OSError as e:
                raise ff.Cancelled() from e
        with self.assertRaises(ff.Cancelled), ff.workdir("_probe_", self.dir) as td:
            work(td)
        self.assertIsNone(held[0]())
        self.assertFalse(os.path.exists(td))


class Start(Fall):
    def run_with(self, *args, app=False):
        from dubsplice import branding as B, launcher as LA
        with mock.patch.object(LA.sys, "argv", ["DubSplice", *args]), mock.patch.object(WA, "main") as web, \
                mock.patch.object(B, "frozen", return_value=app), mock.patch.object(B.M, "MAC", app), mock.patch.object(LA.subprocess, "Popen") as child:
            LA.main()
        return web.call_args and web.call_args[0][0], child.call_args and child.call_args[0][0][1:]

    def test_was_sich_oeffnet(self):
        hidden = ["--browser", "--idle-end"]
        self.assertEqual(self.run_with(), (hidden, None))
        self.assertEqual(self.run_with("--browser"), (["--browser"], None))          # mit Konsole: bleibt, bis man sie schließt
        self.assertEqual(self.run_with(app=True), (None, hidden))                      # die Mac-App startet nur den Dienst
        self.assertEqual(self.run_with(*hidden, app=True), (hidden, None))

    def test_beendet_sich_wenn_vergessen(self):
        srv = WA.make_server()
        try:
            q = srv.queue
            q.jobs, q.watch, q.hours = [], None, None
            self.assertFalse(srv.forgotten(60))
            srv.asked -= 100
            self.assertTrue(srv.forgotten(60))
            q.watch = {}
            q.watch["ref"] = "x"
            self.assertFalse(srv.forgotten(60))                                               # der überwachte Ordner braucht das Programm
            q.watch = None
            with mock.patch.object(q, "busy", return_value=True):
                self.assertFalse(srv.forgotten(60))
            q.jobs = [dict(status="wartet")]
            with mock.patch.object(q, "in_hours", return_value=False):
                self.assertFalse(srv.forgotten(60))                                           # wartet auf seine Uhrzeit
            q.jobs = []
        finally:
            srv.server_close()


class Gleichstand(Fall):
    """Browser und Kommandozeile müssen alles einstellen können, was ein Auftrag kennt."""
    INNER = {"cut_out",                                                       # im Browser: „Herausschneiden“ im Editor, steht dann im Projekt (--cut-out)
             "ts_gapfill", "save_project", "clip", "carry",                    # Technik bzw. eigener Knopf und Schalter (--new-ref)
             "adj_subs_mode", "adj_subs_track", "adj_subs_file"}                  # nur noch für früher gespeicherte Aufträge, heute adj_subs_more

    def test_jedes_feld_erreichbar(self):
        import dataclasses

        from dubsplice import cli
        names = {f.name for f in dataclasses.fields(PL.Job)} - self.INNER

        def read(m):
            with open(m.__file__, encoding="utf-8") as f:
                return f.read()
        set_by = lambda src, n: re.search(rf"\b{n}\s*=[^=]", src) or re.search(rf'kw\["{n}"\]', src) or re.search(rf"job\.{n}\b", src) or re.search(rf'"{n}"', src)
        self.assertEqual([n for n in sorted(names) if not set_by(read(WA), n)], [])
        self.assertEqual([n for n in sorted(names) if not set_by(read(cli), n)], [])

    def test_alle_einstellungen_haben_ein_feld(self):
        with open(os.path.join(WA.WEB, "index.html"), encoding="utf-8") as f:
            page = f.read()
        for k in (*WA.KEEP, "shift_ms", "keep_langs", "channel_map", "video_path", "track_title", "mkv_title", "subs_track", "subs_file", "subs_langs"):
            if k not in ("ref_lang", "adj_lang"):                                                             # die stehen bei den Dateien
                self.assertIn(f'id="{k}"', page)

    def test_zahlen_und_schluessel(self):
        self.assertEqual(WA._number("12,5", 0, 200), 12.5)
        for bad in ("abc", 999, None, float("nan")):
            with self.assertRaises(WA.Problem):
                WA._number(bad, 0, 200)
        self.assertEqual(WA._ids([["IMDB", "tt0211181"], ["IMDB", "<b>"], ["X", "1"], 5]), (("IMDB", "tt0211181"),))
        with mock.patch.dict(os.environ, APPDATA=self.dir):
            WA._keys_save(dict(kind="deepl", value="geheim"))
            c = WA.config()
            self.assertEqual(c["keys"], ["deepl"])
            self.assertNotIn("geheim", json.dumps(c))
            self.assertEqual(WA._keys_save(dict(kind="deepl", value=""))["keys"], [])

    def test_huellkurve(self):
        p = self.path("ton.mkv")
        rich_file(p, self.dir)
        v = WA.levels(p, 0, n=12)["levels"]
        self.assertEqual(len(v), 12)
        self.assertTrue(all(0 <= x <= 1 for x in v))
        with self.assertRaises(WA.Problem):
            WA.levels(self.path("fehlt.mkv"), 0)

    def test_schritte(self):
        from dubsplice.jobs import Tracker
        seen = []
        T = Tracker(seen.append, ["probe", "speech", "build", "mux"])
        T.begin("probe")
        T.begin("build")
        self.assertEqual([x[1] for x in seen[-1]["steps"]], ["fertig", "entfällt", "läuft", "offen"])
        self.assertEqual(seen[-1]["steps"][2][0], seen[-1]["step"])

    def test_namen(self):
        from dubsplice import namesearch as N, titles as TT
        p = TT.guess("The.Wog.Boy.2000.1080p.WEB-DL.DDP5.1.H.264-X.mkv")
        marks = TT.tags("", p, "FLAC (verlustfrei)", 2, "de", ["en"])
        self.assertEqual(TT.name("The Wog Boy", 2000), ("The Wog Boy (2000)", "The Wog Boy (2000)"))
        self.assertEqual(TT.name("The Wog Boy", 2000, None, "release", marks)[0], "The.Wog.Boy.2000.GERMAN.DL.1080p.WEB-DL.FLAC2.0.H.264")
        self.assertEqual(TT.name("Dark", 2017, N.Episode("S", 1, 2, "Lügen"))[0], "Dark S01E02 Lügen")
        with mock.patch.object(N, "wiki_search", side_effect=OSError("timed out")), mock.patch.object(N, "tvmaze_search", return_value=[N.Candidate("TVmaze", "Dark", 2017)]):
            hits, notes = TT.search("Dark", None, "tv")
        self.assertEqual([c.title for c in hits], ["Dark"])
        self.assertIn("Wikipedia DE: keine Antwort", notes)


class Tonformat(Fall):
    def test_passend_zum_geraet_und_zur_quelle(self):
        from dubsplice import output as O
        q = lambda c, n=2, p="": dict(codec=c, channels=n, profile=p)
        self.assertEqual([O.FORMATS[O.resolve_format(d, q("mp2"))]["codec"] for d in O.DEVICES], ["ac3", "flac", "aac"])
        auto = lambda *a: O.FORMATS[O.resolve_format(O.SAME_AS_GERMAN, q(*a))]["codec"]
        self.assertEqual([auto("mp2"), auto("wmav2"), auto("truehd", 8), auto("eac3", 6), auto("pcm_s16le")], ["ac3", "ac3", "flac", "eac3", "pcm_s24le"])
        self.assertEqual([auto("dts", 6, p) for p in ("DTS-HD MA", "DTS-HD MA + DTS:X", "DTS", "")], ["flac", "flac", "dca", "dca"])      # verlustfrei bleibt verlustfrei
        self.assertEqual({auto(c) for c in ("tta", "ape", "wavpack", "alac", "wmalossless")}, {"flac"})
        self.assertTrue({".mk3d", ".mxf", ".asf", ".qt", ".divx", ".evo", ".rmvb", ".dv", ".dvr-ms"} <= WA.MEDIA)
        self.assertTrue(set(O.DEVICES) <= set(WA.CHOICES["fmt"]))


class Drift(Fall):
    def test_zufall_ist_keine_drift(self):
        """Umgeschnittener Film: Jedes Stück hat seinen eigenen Versatz, dazwischen gibt es keine echte Steigung."""
        r = np.random.default_rng(3)
        kurve = [(k * A.STEP, int(d), 0.9) for k, d in enumerate(np.repeat(r.integers(-6000, 6000, 120), 5))]
        self.assertEqual(A.estimate_drift(kurve)[0], 0.0)

    def test_echte_drift(self):
        kurve = [(k * A.STEP, round(k * A.STEP * 0.001) + (400 if k > 300 else 0), 0.9) for k in range(600)]
        self.assertAlmostEqual(A.estimate_drift(kurve)[0], 0.001, delta=5e-5)


class Selbsttest(Fall):
    def test_besteht(self):
        from dubsplice import selftest
        ok, lines = selftest.run(lambda m: None)
        self.assertTrue(ok, "\n".join(lines))

    def test_schluss_wird_mit_durchsucht(self):
        """Endet der Ton knapp vor einem Rasterpunkt, fehlten der Szenensuche sonst die letzten Sekunden."""
        x = np.random.default_rng(1).standard_normal((6, 4 * A.CHUNK + A.STEP - 1)).astype(np.float32)
        got = [e for e, *_ in A.coarse_offsets(x, x, 2000, lambda f: None)]
        self.assertEqual(got[-1], x.shape[1] - A.CHUNK)
        self.assertEqual(len(got), len(set(got)))

    def test_schnitt_am_rand_der_aufnahme(self):
        """Liegt ein Schnitt kurz vor dem Ende der anderen Fassung, darf die Überblendung nicht darüber hinaus nachsehen."""
        from dubsplice import checks as CK, cutlist as CL
        segs = [dict(src="en", a=0.0, b=80.0), dict(src="de", a=80.0, b=90.0, d=30.0)]
        quiet = np.zeros(int(100 * CT.HZ), np.float32)
        levels = iter([-20.0, -40.0, -20.0, -20.0])
        with mock.patch.object(CK, "_lev", lambda *a: next(levels)):
            CL._soft_cuts(dict(envE=1, envG=1, voices=(quiet, quiet)), segs)
        self.assertNotIn("xf", segs[1])


class Netz(Fall):
    def test_zertifikate(self):
        """Fehlen Python die Zertifikate, gelten die von macOS. Geprüft wird die Gegenstelle immer."""
        import ssl

        from dubsplice import download as D
        if os.name == "nt":                                 # dort prüft Windows selbst
            self.assertIn("truststore", type(D._certs()).__module__)
            self.assertEqual(D._certs().verify_mode, ssl.CERT_REQUIRED)
            return
        for have, loads in ((0, 1), (120, 0)):
            c = mock.Mock(cert_store_stats=lambda: {"x509_ca": have})
            with mock.patch.object(ssl, "create_default_context", return_value=c), mock.patch.object(D.os.path, "exists", return_value=True):
                self.assertIs(D._certs(), c)
            self.assertEqual(c.load_verify_locations.call_count, loads)
        self.assertEqual(D._certs().verify_mode, ssl.CERT_REQUIRED)


def talk(seed=0, dur=600):
    """Verlauf „spricht jemand?“ mit Szenen und Sätzen."""
    rng, p, t = np.random.default_rng(seed), np.zeros(int(dur * CT.HZ), np.float32), 2.0
    while t < dur - 5:
        n = rng.uniform(0.5, 3.0)
        p[int(t * CT.HZ):int((t + n) * CT.HZ)] = 0.95
        t += n + (rng.uniform(5, 15) if rng.random() < 0.08 else rng.uniform(0.3, 2.0))
    return p


class Tempo(Fall):
    def test_zweite_analyse_nur_wenn_sie_hilft_und_schnell_bleibt(self):
        """Ein krummer Faktor hatte ffmpeg über 356 kHz umrechnen lassen: gleiches Ergebnis, vielfache Rechenzeit."""
        pal = Fraction(25 * 1001, 24000)
        for ratio in (Fraction(1), pal, 1 / pal, Fraction(1001, 960)):
            for ppm in (-48.3, -20, 20, 80, 400):
                r = PL._better_tempo(ratio, ppm * 1e-6)
                if r is None:
                    continue
                self.assertLess(abs(float(r) * (1 + ppm * 1e-6) / float(ratio) - 1), abs(ppm) * 0.5e-6)
                rates = [int(x) for f in A.tempo_filters(r, 48000, False) for x in re.findall(r"(?:aresample|asetrate)=(\d+)", f)]
                self.assertLess(max(rates), 100000, (ratio, ppm, r))
        self.assertIsNotNone(PL._better_tempo(pal, -48.3e-6))
        self.assertIsNone(PL._better_tempo(Fraction(1), -11e-6))


class Dialoge(Fall):
    whole = [dict(src="de", a=0.0, b=600.0, d=0.0)]

    def test_guter_film_ohne_meldung(self):
        p = talk()
        self.assertEqual(CT.dialogs(p, np.roll(p, 4), self.whole), [])          # Sprecher setzen 0,13 s später ein: normal

    def test_versetzter_dialog(self):
        p = talk()
        for lag in (0.8, -0.8):
            with self.subTest(lag):
                segs = [dict(src="de", a=0.0, b=200.0, d=0.0), dict(src="de", a=200.0, b=245.0, d=-lag), dict(src="de", a=245.0, b=600.0, d=0.0)]
                r = CT.dialogs(p, p, segs)
                self.assertEqual(len(r), 1)
                self.assertAlmostEqual(r[0]["lag"], lag, delta=0.1)
                self.assertTrue(r[0]["a"] < 222 < r[0]["b"])

    def test_fehlende_stimmen(self):
        p, q = talk(), talk()
        p[int(300 * CT.HZ):int(330 * CT.HZ)] = 0.95
        q[int(300 * CT.HZ):int(330 * CT.HZ)] = 0
        self.assertEqual(len(CT.silent(p, q, self.whole)), 1)


class Saetze(Fall):
    """Töne statt Stimmen: 500 Hz heißt „hier spricht jemand“. Leise Stellen überhört das erste Anhören."""

    def sound(self, says, dur=60, quiet=()):
        t = np.arange(dur * 8000) / 8000
        x = np.random.default_rng(3).standard_normal(len(t)) * 0.0003
        for a, b in says:
            m = (t >= a) & (t < b)
            x[m] += np.sin(2 * np.pi * 500 * t[m]) * (0.004 if (a, b) in quiet else 0.2)
        return x.astype(np.float32)

    @staticmethod
    def voice(x):
        f = np.abs(np.fft.rfft(x[:len(x) // 256 * 256].reshape(-1, 256)))
        return ((f[:, 16] > 0.4 * f.sum(1)) & (f[:, 16] > 128 * 0.01)).astype(np.float32)

    def missing(self, en, de, segs=None, quiet=()):
        E, G = self.sound(en), self.sound(de, quiet=quiet)
        with mock.patch.object(CT, "voice", self.voice):
            return CT.missing(CT.voice(E), CT.voice(G), segs or [dict(src="de", a=0.0, b=60.0, d=0.0)], (E, G))

    def test_fehlender_satz(self):
        en = [(5, 7), (20, 22), (30, 30.5), (40, 42)]
        r = self.missing(en, [(5.2, 7), (40, 42.3)])
        self.assertEqual(len(r), 1, r)                                  # der Ausruf bei 30 s ist zu kurz für eine Aussage
        self.assertAlmostEqual(r[0][0], 20, delta=0.1)
        self.assertAlmostEqual(r[0][1], 22, delta=0.1)
        self.assertEqual(self.missing(en, en), [])

    def test_leiser_satz_fehlt_nicht(self):
        en = [(5, 7), (20, 22)]
        self.assertEqual(self.missing(en, en, quiet=[(20, 22)]), [])

    def test_versatz_und_referenzton(self):
        en = [(5, 7), (20, 22), (40, 42)]
        segs = [dict(src="de", a=0.0, b=15.0, d=2.0), dict(src="en", a=15.0, b=25.0), dict(src="de", a=25.0, b=58.0, d=2.0)]
        self.assertEqual(self.missing(en, [(7, 9), (42, 44)], segs), [])    # dort läuft der Originalton, es fehlt nichts
        self.assertEqual(len(self.missing(en, [(7, 9)], segs)), 1)

    def test_schnitt_mitten_im_wort(self):
        p = self.voice(self.sound([(10, 12), (12.6, 20)]))
        cut = lambda t, jump, **k: [dict(src="de", a=0.0, b=t, d=0.0), dict(dict(src="de", a=t, b=60.0, d=jump), **k)]
        s = cut(11.5, 0.12)
        self.assertEqual(CT.chopped(s, p), [11.5])
        self.assertEqual(CT.whole_words(s, p, 0.2), 1)
        self.assertTrue(12.0 < s[0]["b"] < 12.5 and s[0]["b"] == s[1]["a"], s)      # in der Pause, für beide Stücke
        self.assertEqual(CT.chopped(s, p), [])
        far = cut(17, 0.12)
        self.assertEqual((CT.whole_words(far, p, 0.2), far[0]["b"], CT.chopped(far, p)), (0, 17, [17.0]))       # keine Pause in der Nähe: melden
        for s in (cut(11.5, 0.02), cut(12.3, 0.12), cut(11.5, 0.12, keep_short=True)):
            self.assertEqual((CT.whole_words(s, p, 0.2), CT.chopped(s, p)), (0, []))
        self.assertEqual(CT.whole_words(cut(11.5, 0.12, check=1), p, 0.2), 0)       # vom Benutzer entschieden
        self.assertEqual(CT.whole_words(cut(11.5, 5.0), p, 0.2), 0)                 # große Sprünge folgen dem Bild
        en = [dict(src="de", a=0.0, b=11.5, d=0.0), dict(src="en", a=11.5, b=30.0)]
        self.assertEqual(CT.chopped(en, p), [11.5])

    def test_hoerprobe_in_voller_guete(self):
        """Der Ton der Kontrolle kommt aus den Quellen, auch wenn eine schneller läuft. Passt die Datei nicht zum groben Ton, bleibt es beim groben"""
        import wave
        from types import SimpleNamespace as NS
        from dubsplice import clearsound as CS
        r = np.random.default_rng(6)
        x = np.convolve(r.standard_normal(40 * 48000), np.hanning(12) / 5, "same").astype(np.float32) * 0.2 * (1 + np.sin(np.arange(40 * 48000) / 9000)).astype(np.float32)
        two = np.stack([x, x * 0.5], 1)
        for k, name in ((0, "e.wav"), (1, "g.wav")):
            with wave.open(self.path(name), "wb") as f:
                f.setnchannels(2), f.setsampwidth(2), f.setframerate(48000)
                y = two if k == 0 else np.stack([np.interp(np.arange(int(len(x) / 1.04)) * 1.04, np.arange(len(x)), two[:, c]) for c in (0, 1)], 1)      # läuft 4 % schneller
                f.writeframes((np.clip(y, -1, 1) * 32767).astype("<i2").tobytes())
        low = two.mean(1)[:len(x) // 6 * 6].reshape(-1, 6).mean(1)
        job = NS(en_path=self.path("e.wav"), en_track=0, de_path=self.path("g.wav"), de_track=0)
        for src, d, start in (("en", 0.0, 20.0), ("de", -2.0, 18.0)):
            c = CS.Clear(job, 1.04, (low, low))
            CS.render(c, [dict(src=src, a=0.0, b=40.0, d=d)], 20.0, 22.0, self.path("o.wav"))
            with wave.open(self.path("o.wav")) as f:
                self.assertEqual((f.getnchannels(), f.getframerate()), (2, 48000))
                y = np.frombuffer(f.readframes(f.getnframes()), "<i2").reshape(-1, 2).astype(np.float32)
            want = two[int(start * 48000):int(start * 48000) + len(y)]
            self.assertGreater(np.corrcoef(y[:, 0], want[:, 0])[0, 1], 0.97 if src == "en" else 0.8, src)          # umgerechnet liegt er auf ein Zehntel einer Millisekunde richtig
            self.assertAlmostEqual(float(np.abs(y[:, 1]).mean() / np.abs(y[:, 0]).mean()), 0.5, delta=0.02)          # Stereo bleibt Stereo
        other = r.standard_normal(len(low)).astype(np.float32) * 0.1
        c = CS.Clear(job, 1.04, (low, other))
        self.assertIsNone(c._read("de", 8.0))
        self.assertEqual(c.take("de", 9.0, 4800).shape, (4800, 2))

    def test_aussetzer_ohne_echo(self):
        """Ein Aussetzer mitten im Wort: Der Ton daneben darf nicht noch einmal laufen, sonst klingt es wie ein Echo"""
        from dubsplice import losses as LS
        r, SR = np.random.default_rng(3), LS.SR
        G = np.convolve(r.standard_normal(4 * SR), np.hanning(9) / 4, "same").astype(np.float32) * 0.1
        t = np.arange(len(G)) / SR
        G += (0.2 * np.sign(np.sin(2 * np.pi * 120 * t)) * (1 + 0.5 * np.sin(2 * np.pi * 3.7 * t))).astype(np.float32)
        G[2 * SR:int(2.13 * SR)] = 0
        whole = dict(src="de", a=1.0, b=5.0, d=-1.0)                        # der Film läuft eine Sekunde später
        for sound, eased in ((None, False), (G, True)):
            segs, errs = LS.fill_holes([dict(whole)], dict(spans=[(2.0, 2.13)]), 0.2, sound)
            self.assertEqual((segs[0]["a"], segs[-1]["b"], segs[-1]["d"], len(errs)), (1.0, 5.0, -1.0, 1))
            self.assertTrue(all(abs(x["b"] - y["a"]) < 1e-9 and x["b"] > x["a"] for x, y in zip(segs, segs[1:])))
            back = [(x["b"] + x["d"]) - (y["a"] + y["d"]) for x, y in zip(segs, segs[1:])]      # so viel läuft an jedem Schnitt noch einmal
            self.assertEqual(max(back) < 0.023, eased, back)
            if eased:
                self.assertLess(max(abs(s["d"] + 1.0) for s in segs), 0.07)       # nie mehr als die halbe Lücke neben dem Bild
                self.assertLess(sum(max(0.0, min(s["b"] + s["d"], 2.13) - max(s["a"] + s["d"], 2.0)) for s in segs), 0.015)       # vom Loch selbst bleibt fast nichts

    def test_luecke_nach_sprechrhythmus(self):
        """Zwischen denselben Nachbarn liegt ungenutzter Ton, gleich lang und mit Sprache zur gleichen Zeit: Er füllt die Lücke. Alles andere bleibt Original"""
        def talk(xs, n=100):
            p = np.zeros(int(n * CT.HZ), np.float32)
            for a, b in xs:
                p[int(a * CT.HZ):int(b * CT.HZ)] = 1
            return p
        segs = lambda free, **k: [dict(src="de", a=0.0, b=40.0, d=2.0), dict(dict(src="en", a=40.0, b=48.0), **k), dict(src="de", a=48.0, b=90.0, d=2.0 + free - 8)]
        en = talk([(41, 43), (44.5, 47)])
        de = talk([(43, 45), (46.5, 49)])
        got = CT.settle(segs(8.0), en, de)
        self.assertEqual([(s["src"], s["a"], s["b"]) for s in got], [("de", 0.0, 40.0), ("de", 40.0, 48.0), ("de", 48.0, 90.0)])
        self.assertAlmostEqual(got[1]["d"], 2.0, delta=0.05)
        self.assertGreater(got[1]["guess"], 0.9)
        short = CT.settle(segs(7.4), en, talk([(42.6, 44.6), (46.1, 48.6)]))                 # etwas kürzer: Der Rest bleibt Original
        self.assertEqual([s["src"] for s in short if s["b"] - s["a"] > 0.02].count("de"), 3)
        self.assertLess(sum(s["b"] - s["a"] for s in short if s["src"] == "en"), 0.7)
        same = lambda x, e, g: self.assertEqual([s["src"] for s in CT.settle(x, e, g)], ["de", "en", "de"])
        same(segs(8.0), en, talk([(45.2, 46.3)]))                                            # andere Szene: Es wird zu anderer Zeit gesprochen
        same(segs(8.0), talk([]), de)                                                        # im Original spricht niemand
        same(segs(3.0), en, de)                                                              # viel zu wenig Ton
        same(segs(0.0), en, de)
        same(segs(8.0, check=3), en, de)                                                     # von dir entschieden

    def test_laeuft_ohne_bild_durch(self):
        """Quelle ohne Bild: Liegt der Ton vor und nach einer Lücke gleich, läuft sie durch, in kleinen Stufen. Hoben sich zwei Schnitte auf, verrät es der Sprechrhythmus"""
        rng = np.random.default_rng(5)
        p = np.convolve(np.repeat((rng.random(900) > .5).astype(float), int(CT.HZ * .4)), np.ones(9) / 9, "same")
        segs = lambda d1: [dict(src="de", a=0.0, b=100.0, d=5.0), dict(src="en", a=100.0, b=180.0), dict(src="de", a=180.0, b=300.0, d=d1)]
        dub = lambda late: np.concatenate([np.zeros(int(5 * CT.HZ)), p[:int(100 * CT.HZ)], np.zeros(int(late * CT.HZ)), p[int(100 * CT.HZ):]])
        got = CT.through(segs(4.8), p, dub(0))
        self.assertEqual({s["src"] for s in got}, {"de"})
        self.assertTrue(all(abs(x["b"] - y["a"]) < 1e-9 and abs(x["d"] - y["d"]) <= .041 for x, y in zip(got, got[1:])))
        self.assertEqual(sum("guess" in s for s in got), 1)                                       # eine Frage, nicht eine je Stufe
        src = lambda x, e, g: [s["src"] for s in CT.through(x, e, g)]
        self.assertEqual(src(segs(5.0), p, dub(2)), ["de", "en", "de"])                           # dort liegt der Ton in Wahrheit 2 s später
        self.assertEqual(src(segs(3.0), p, dub(0)), ["de", "en", "de"])                           # davor und danach verschieden: Dort fehlt etwas
        self.assertEqual(src(segs(5.0), 0 * p, 0 * dub(0)), ["de", "de", "de"])                   # niemand spricht: Die gleiche Lage genügt

    def test_laufwerke_ohne_sie_anzusprechen(self):
        """Windows: Beim Öffnen eines Ordners darf kein schlafendes oder getrenntes Laufwerk geweckt werden"""
        from unittest import mock
        from dubsplice import webapp as WA
        real, asked = os.path.exists, []
        with mock.patch.object(os, "name", "nt"), mock.patch.object(os, "listdrives", lambda: ["C:\\", "Z:\\"], create=True), mock.patch.object(os.path, "exists", lambda p: asked.append(str(p)) or real(p)):
            got = [p["path"] for p in WA.places()]
        self.assertEqual(got[-2:], ["C:\\", "Z:\\"])
        self.assertFalse([p for p in asked if p[1:2] == ":"])

    def test_splitscreen(self):
        """Rechts läuft das Bild der anderen Fassung an der richtigen Stelle, auch nach einem Sprung, bei anderem Tempo und bevor sie anfängt"""
        import subprocess
        import wave
        from types import SimpleNamespace as NS
        from hilfe import ffmpeg
        from dubsplice import clearsound as CS, ff
        with wave.open(self.path("q.wav"), "wb") as f:
            f.setnchannels(2), f.setsampwidth(2), f.setframerate(48000)
            f.writeframes(np.zeros((40 * 48000, 2), "<i2").tobytes())
        # Die Helligkeit sagt, welche Sekunde der Datei zu sehen ist
        ffmpeg("-f", "lavfi", "-i", "color=black:s=64x36:r=25:d=40,format=yuv420p,geq=lum='20+T*5':cb=128:cr=128", "-c:v", "libx264", "-qp", "4", "-g", "25", self.path("links.mkv"))
        ffmpeg("-f", "lavfi", "-i", "color=black:s=64x48:r=25:d=40,format=yuv420p,geq=lum='20+T*5':cb=128:cr=128", "-c:v", "libx264", "-qp", "4", "-g", "25", self.path("rechts.mkv"))
        job, low = NS(en_path=self.path("q.wav"), en_track=0, de_path=self.path("q.wav"), de_track=0), np.zeros(40 * 8000, np.float32)
        box = CS.split_box(16 / 9)
        self.assertEqual(box, (640, 360))
        self.assertEqual(CS.split_box(None), box)

        def light(data, kind):
            """(links, rechts, ganz rechts) je Bild als Sekunde der Datei"""
            out = subprocess.run([ff.FFMPEG, "-v", "error", *kind, "-i", "pipe:0", "-f", "rawvideo", "-pix_fmt", "gray", "pipe:1"], input=data, capture_output=True).stdout
            x = np.frombuffer(out, np.uint8).reshape(-1, box[1], 2 * box[0]).astype(float)
            return [(x[:, 180, c] * 219 / 255 - 4) / 5 for c in (320, 960, 1270)]
        segs = [dict(src="de", a=0.0, b=8.0, d=-4.0), dict(src="de", a=8.0, b=40.0, d=6.0)]
        for ratio in (1.0, 25 / 24):
            parts = [(2.0, 8.0, -4.0), (8.0, 14.0, 6.0)]
            data = b"".join(CS.play(CS.Clear(job, 1.0, (low, low)), segs, (self.path("links.mkv"), 0), 0.0, 2.0, 12.0, False, dict(path=self.path("rechts.mkv"), off=0.0, ratio=ratio, parts=parts, box=box)))
            left, right, edge = light(data, ["-f", "mp4"])
            self.assertAlmostEqual(len(left), 300, delta=3)
            for t, want in ((0.5, -0.8), (1.5, -0.8), (3.0, 1 / ratio), (5.0, 3 / ratio), (6.5, 14.5 / ratio), (11.0, 19 / ratio)):
                self.assertAlmostEqual(left[int(t * 25)], 2 + t, delta=0.35)
                self.assertAlmostEqual(right[int(t * 25)], want, delta=0.35, msg=f"{ratio} bei {t}")
            self.assertAlmostEqual(right[-1], 20 / ratio, delta=0.35)
            self.assertLess(edge.max(), 0)                                          # 4:3 neben 16:9: schwarzer Rand statt verzerrt
        # Beide liegen nie genau auf demselben Raster: Trotzdem ist das rechte Bild vom ersten Augenblick an da
        data = b"".join(CS.play(CS.Clear(job, 1.0, (low, low)), segs, (self.path("links.mkv"), 0), 0.0, 10.0, 2.0, False, dict(path=self.path("rechts.mkv"), off=0.013, ratio=1.0, parts=[(10.0, 12.0, 6.0)], box=box)))
        self.assertAlmostEqual(light(data, ["-f", "mp4"])[1][0], 16.0, delta=0.35)
        for at, want in ((12.0, 12.0), (12.013, 12.0), (12.027, 12.0), (-3.0, -0.8), (90.0, -0.8)):                 # davor und dahinter gibt es kein Bild
            left, right, _ = light(CS.split_still((self.path("links.mkv"), 5.0 if at != 12.027 else 5.04), (self.path("rechts.mkv"), at), box), ["-f", "image2pipe", "-c:v", "mjpeg"])
            self.assertAlmostEqual(left[0], 5.0, delta=0.8)
            self.assertAlmostEqual(right[0], want, delta=0.8)

    def test_fortlaufend_abspielen(self):
        """Bild und neuer Ton als Strom. Wer aufhört zuzuhören, lässt nichts weiterlaufen"""
        import subprocess
        import wave
        from types import SimpleNamespace as NS
        from hilfe import ffmpeg
        from dubsplice import clearsound as CS, ff
        r, n = np.random.default_rng(1), 30 * 48000
        x = np.repeat(np.convolve(r.standard_normal(n), np.hanning(30) / 9, "same")[:, None], 2, 1).astype(np.float32) * 0.2
        with wave.open(self.path("q.wav"), "wb") as f:
            f.setnchannels(2), f.setsampwidth(2), f.setframerate(48000)
            f.writeframes((x.clip(-1, 1) * 32767).astype("<i2").tobytes())
        ffmpeg("-f", "lavfi", "-i", "testsrc=s=128x96:r=25:d=30", "-c:v", "libx264", self.path("v.mkv"))
        low = x[:, 0].reshape(-1, 6).mean(1)
        job = NS(en_path=self.path("q.wav"), en_track=0, de_path=self.path("q.wav"), de_track=0)
        segs = [dict(src="en", a=0.0, b=12.0), dict(src="de", a=12.0, b=30.0, d=-3.0)]
        play = lambda **k: CS.play(CS.Clear(job, 1.0, (low, low)), segs, (self.path("v.mkv"), 0), 0.0, 10.0, 6.0, **k)
        # Fürs eigene Fenster ein größeres Bild. Die Bildrate bleibt die des Films, sonst ruckelt es
        ffmpeg("-f", "lavfi", "-i", "testsrc=s=1920x800:r=24000/1001:d=17", "-c:v", "libx264", "-preset", "ultrafast", self.path("gross.mkv"))
        for big, want in ((False, (960, 400)), (True, (1280, 534))):
            with open(self.path("g.mp4"), "wb") as f:
                for part in CS.play(CS.Clear(job, 1.0, (low, low)), segs, (self.path("gross.mkv"), 0), 0.0, 10.0, 2.0, big):
                    f.write(part)
            got = subprocess.run([ff.FFPROBE, "-v", "error", "-select_streams", "v", "-show_entries", "stream=width,height,r_frame_rate", "-of", "csv=p=0", self.path("g.mp4")], capture_output=True, text=True, check=True).stdout
            self.assertEqual(got.strip(), f"{want[0]},{want[1]},24000/1001")
        with open(self.path("s.mp4"), "wb") as f:
            for part in play():
                f.write(part)
        info = ff.probe(self.path("s.mp4"))
        self.assertAlmostEqual(info["duration"], 6.0, delta=0.15)
        self.assertEqual((len(info["video"]), info["audio"][0]["channels"]), (1, 2))
        y = ff.read_all_mono(self.path("s.mp4"), 0, 8000)
        lag = lambda t, src: max(range(-600, 601), key=lambda k: float(np.dot(y[int(t * 8000) + k:int(t * 8000) + k + 4000], low[int(src * 8000):int(src * 8000) + 4000]))) / 8000
        self.assertLess(abs(lag(1.0, 11.0)), 0.03)                              # erst die Referenz, dann die andere Fassung mit ihrem Versatz
        self.assertLess(abs(lag(4.0, 11.0)), 0.03)
        gen, made = play(), []
        real = subprocess.Popen
        with mock.patch.object(subprocess, "Popen", side_effect=lambda *a, **k: made.append(real(*a, **k)) or made[-1]):
            next(gen)
            gen.close()
        self.assertIsNotNone(made[0].poll())

    def test_bild_springt_mit(self):
        """Beide Bilder nebeneinander: Springt der Ton an einem Schnitt, muss das Bild der anderen Fassung mitspringen"""
        from dubsplice import webapp as WA
        segs = [dict(src="de", a=0.0, b=10.0, d=1.0), dict(src="de", a=10.0, b=10.02, d=0.99, eased=True), dict(src="de", a=10.02, b=20.0, d=1.0), dict(src="en", a=20.0, b=21.0),
                dict(src="de", a=21.0, b=60.0, d=5.5)]
        self.assertEqual(WA.Queue._beside(segs, 7.0, 6.0), [(7.0, 13.0, 1.0)])               # winzige Dehnstellen zählen nicht
        self.assertEqual(WA.Queue._beside(segs, 18.0, 6.0), [(18.0, 21.0, 1.0), (21.0, 24.0, 5.5)])
        self.assertEqual(WA.Queue._beside(segs, 30.0, 6.0), [(30.0, 36.0, 5.5)])

    def test_kein_wort_doppelt(self):
        """An beiden Schnittkanten ist es still, dazwischen liegt aber ein ganzes kurzes Wort: Es liefe zweimal oder gar nicht"""
        p = self.voice(self.sound([(5, 9), (11.0, 11.3), (13, 20)]))
        said = lambda s: float((p[int((s[0]["b"] + min(s[0]["d"], s[1]["d"])) * CT.HZ):int((s[0]["b"] + max(s[0]["d"], s[1]["d"])) * CT.HZ)] > .5).sum() / CT.HZ)
        for d0, d1, t in ((0.0, -0.5, 11.4), (0.0, 0.5, 10.9)):            # zurück: doppelt, vor: verschluckt
            s = [dict(src="de", a=0.0, b=t, d=d0), dict(src="de", a=t, b=60.0, d=d1)]
            self.assertEqual(CT.chopped(s, p), [])                          # die alte Prüfung sieht nichts
            self.assertGreater(said(s), 0.2)
            self.assertEqual(CT.whole_words(s, p), 1)
            self.assertEqual(said(s), 0.0)
            self.assertLess(abs(s[0]["b"] - t), 1.0)
            self.assertEqual(CT.whole_words(s, p), 0)                       # ein zweites Mal ändert nichts


class Luecken(Fall):
    """Eine Szene von 20 s fehlt; ihr Ton kommt in der anderen Fassung noch einmal vor."""

    def setUp(self):
        super().setUp()
        x = film(9)[0][::6]                                     # 8 kHz
        self.E = x
        cut = lambda a, b: x[int(a * 8000):int(b * 8000)]
        self.far = np.concatenate([cut(60, 80), cut(0, 60), cut(80, 150)])       # derselbe Ton an ganz anderer Stelle
        self.segs = [dict(src="de", a=0.0, b=60.0, d=20.0), dict(src="en", a=60.0, b=80.0), dict(src="de", a=80.0, b=150.0, d=0.0)]

    def find(self, G, segs, picture=None):
        return CT._find((self.E, G), len(G) / 8000, segs, 60.0, 80.0, picture)

    def test_gleiche_musik_in_anderer_szene(self):
        self.assertIsNone(self.find(self.far, self.segs))                         # ohne Bild: kein Beweis
        self.assertIsNone(self.find(self.far, self.segs, lambda a, b, d: 0.1))    # Bild widerspricht

    def test_bild_bestaetigt(self):
        a, b, d = self.find(self.far, self.segs, lambda a, b, d: 0.9)
        self.assertAlmostEqual(d, -60.0, delta=0.002)
        self.assertGreater(b - a, 15)

    def test_genau_in_der_luecke(self):
        a, b, d = self.find(self.E, [dict(s, d=0.0) if s["src"] == "de" else s for s in self.segs])
        self.assertAlmostEqual(d, 0.0, delta=0.002)
        self.assertEqual((a, b), (60.0, 80.0))


class Satzliste(Fall):
    def test_zustand_je_satz(self):
        """Fünf Sätze: richtig, zu spät, ohne Stimme, im Original, von Hand zugeordnet."""
        hz = 100
        pE, pG = np.zeros(100 * hz, np.float32), np.zeros(100 * hz, np.float32)
        for a in (10, 25, 40, 55, 70):
            pE[a * hz:(a + 3) * hz] = 1
        for a in (12.0, 28.0, 73.5):                                    # Versatz 2 s, der zweite Satz setzt 1 s zu spät ein
            pG[int(a * hz):int((a + 3) * hz)] = 1
        segs = [dict(src="de", a=0.0, b=50.0, d=2.0), dict(src="en", a=50.0, b=65.0), dict(src="de", a=65.0, b=100.0, d=3.5, anchor=True)]
        r = AN.sentences((pE, pG), segs, hz)
        self.assertEqual([x["state"] for x in r], ["good", "late", "missing", "orig", "hand"])
        self.assertAlmostEqual(r[1]["gap"], 1.0, delta=0.05)
        self.assertAlmostEqual(r[1]["a"], 25.0, delta=0.05)


class Anker(Fall):
    segs = [dict(src="de", a=0.0, b=50.0, d=0.0), dict(src="en", a=50.0, b=60.0), dict(src="de", a=60.0, b=100.0, d=-8.0, moved_in=dict(x=1))]

    def check(self, segs):
        self.assertEqual((segs[0]["a"], segs[-1]["b"]), (0.0, 100.0))
        for x, y in zip(segs, segs[1:]):
            self.assertAlmostEqual(x["b"], y["a"])
            self.assertGreater(y["b"], y["a"])

    def test_zuordnung_einsetzen(self):
        for a, b, want in ((20, 30, "de de de en de"), (48, 62, "de de de"), (50, 60, "de de de"), (0, 5, "de de en de"), (95, 100, "de en de de"),
                           (49.98, 60.01, "de de de"), (0, 100, "de")):
            with self.subTest((a, b)):
                r = AN.apply(self.segs, float(a), float(b), 3.0)
                self.check(r)
                self.assertEqual(" ".join(s["src"] for s in r), want)
                s = next(s for s in r if s.get("anchor"))
                self.assertEqual((s["a"], s["b"], s["d"]), (a, b, 3.0))
        self.assertEqual(len(self.segs), 3)                 # die alte Liste bleibt unberührt

    def test_satz_finden(self):
        p = np.zeros(int(60 * CT.HZ), np.float32)
        for a, b in ((10, 11), (11.3, 12), (14, 15)):       # kurze Pause gehört dazu, lange trennt
            p[int(a * CT.HZ):int(b * CT.HZ)] = 1
        for t in (10.5, 11.1, 8):
            a, b = AN.sentence(p, t, 60.0)
            self.assertAlmostEqual(a, 9.8, delta=0.1)
            self.assertAlmostEqual(b, 12.25, delta=0.1)
        self.assertEqual(AN.sentence(p, 40, 60.0), (38.5, 41.5))        # dort spricht niemand

    def test_sprechrhythmus(self):
        p = talk(1, 200)
        q = np.roll(p, int(7 * CT.HZ))
        r = AN.rhythm(p, q, 100.0, 108.0, 2.0)
        self.assertAlmostEqual(r[0][0], 7.0, delta=0.05)
        self.assertEqual(AN.rhythm(p * 0, q, 100.0, 108.0, 2.0), [])

    def test_vorschau_und_bild(self):
        rich_file(self.path("q.mkv"), self.dir)             # 8 s Testbild
        src = AN.Source(self.path("q.mkv"), 0.0)
        x = np.sin(np.arange(8 * 8000) / 5).astype(np.float32) * 0.2
        v = AN.clip(src, (x, x), [dict(src="de", a=0.0, b=8.0, d=0.0)], 3.0, 5.0, -1.0)
        self.assertEqual(v[4:8], b"ftyp")
        track = src.window(1.0, 7.0)
        self.assertAlmostEqual(AN.candidates(track, src.window(0.0, 8.0), 3.0, 5.0, -2.0, 2.0)[0][0], 0.0, delta=0.05)


class Auffrischen(Fall):
    def test_kein_versatz_und_weniger_rauschen(self):
        rng, t = np.random.default_rng(0), np.arange(30 * SR) / SR
        on = np.sin(2 * np.pi * 0.2 * t)
        s = 0.2 * np.sin(2 * np.pi * 440 * t) * (on > 0)
        x = (s + rng.standard_normal(len(t)) * 0.003).astype(np.float32)[:, None]
        for level, least in (("light", 5), ("strong", 9)):
            y = RS.denoise(x, SR, level)
            self.assertEqual(x.shape, y.shape)
            db = lambda m: 20 * np.log10(y[m].std() / x[m].std())
            self.assertLess(abs(db(on > 0.3)), 0.2)
            self.assertLess(db(on < -0.3), -least)
            a, b = x[SR:9 * SR, 0], y[SR:9 * SR, 0]
            c = np.fft.irfft(np.fft.rfft(b) * np.conj(np.fft.rfft(a)))
            self.assertEqual(int(np.argmax(c)), 0)


class Dvd(Fall):
    def test_zeitangaben(self):
        self.assertAlmostEqual(dvd._time(bytes([0x01, 0x30, 0x15, 0x52])), 5415 + 12 / 25)
        self.assertAlmostEqual(dvd._time(bytes([0x01, 0x30, 0x15, 0xD2])), (5415 + 12 / 30) * 1.001)

    def test_abbild(self):
        """Ein Abbild muss genau dieselben Bytes liefern wie der Ordner."""
        rng = np.random.default_rng(1)
        data = {"VTS_01_0.IFO": rng.bytes(5000), "VTS_01_1.VOB": rng.bytes(6 * 2048), "VTS_01_2.VOB": rng.bytes(3 * 2048)}
        os.makedirs(self.path("DVD", "VIDEO_TS"))
        for n, b in data.items():
            with open(self.path("DVD", "VIDEO_TS", n), "wb") as f:
                f.write(b)
        both = lambda n, big: n.to_bytes(4, "little") + n.to_bytes(4, "big")

        def rec(name, sector, size, flags=0):
            r = bytes([0, 0]) + both(sector, 1) + both(size, 1) + bytes(7) + bytes([flags]) + bytes(6) + bytes([len(name)]) + name
            r += bytes(len(r) % 2)
            return bytes([len(r)]) + r[1:]
        pad = lambda b: b + bytes(-len(b) % 2048)
        pos, files, body = 20, [], b""
        for n, b in data.items():
            files.append(rec(n.encode() + b";1", pos, len(b)))
            body += pad(b)
            pos += len(pad(b)) // 2048
        pvd = b"\x01CD001\x01\0" + bytes(148) + rec(b"\0", 18, 2048, 2)
        iso = self.path("Film.iso")
        with open(iso, "wb") as f:
            f.write(bytes(16 * 2048) + pad(pvd) + pad(b"\xffCD001") + pad(rec(b"\0", 18, 2048, 2) + rec(b"\1", 18, 2048, 2) + rec(b"VIDEO_TS", 19, 2048, 2)) + pad(b"".join(files)) + body)
        self.assertTrue(dvd.is_dvd(iso))
        a, b = dvd._Vobs(self.path("DVD", "VIDEO_TS"), "01"), dvd._Vobs(iso, "01")
        self.assertEqual((a.total, b.total), (9, 9))
        self.assertEqual(b"".join(a.read(4, 7)), b"".join(b.read(4, 7)))              # über die Grenze zweier VOB-Dateien
        self.assertEqual(b"".join(b.read(0, 8)), data["VTS_01_1.VOB"] + data["VTS_01_2.VOB"])
        self.assertEqual(dvd.target(iso), self.path("Film.mkv"))
        with open(self.path("Daten.iso"), "wb") as f:
            f.write(bytes(40000))
        self.assertFalse(dvd.is_dvd(self.path("Daten.iso")))
        self.assertRaises(WA.Problem, WA.browse, self.path("Daten.iso"))
        self.assertEqual(WA.browse(iso)["up"], self.dir)
        self.assertIn("Film.iso", [x["name"] for x in WA.browse(self.dir)["files"]])

    def test_kein_dvd_ordner(self):
        self.assertFalse(dvd.is_dvd(self.dir))
        with self.assertRaises(dvd.DvdError):
            dvd.convert(self.dir)


class Browser(Fall):
    def setUp(self):
        super().setUp()
        env = mock.patch.dict(os.environ, APPDATA=self.path("app"))
        env.start()
        self.addCleanup(env.stop)
        self.srv = WA.make_server(0)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)

    def ask(self, path, data=None, **head):
        rq = urllib.request.Request(f"http://127.0.0.1:{self.srv.server_port}/api/{path}", None if data is None else json.dumps(data).encode(),
                                    dict({"X-DubSplice": self.srv.key}, **head))
        try:
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(rq, timeout=20) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def test_schutz(self):
        self.assertEqual(self.ask("config")[0], 200)
        self.assertEqual(self.ask("config", **{"X-DubSplice": "falsch"})[0], 403)
        self.assertEqual(self.ask("config", Host="boese.example")[0], 403)

    def test_avi_mit_kaputtem_verzeichnis(self):
        """Hört das Durchlesen vorzeitig auf, wird der erweiterte Teil des Verzeichnisses übergangen. Gesunde Dateien und andere Formate bleiben, wie sie sind."""
        from dubsplice import ff
        for n in ("krank.avi", "gesund.avi", "kurz.avi", "film.mkv"):
            with open(self.path(n), "wb") as f:
                f.write(n.encode())
        reach = {"krank.avi": (1212.0, 5681.0), "gesund.avi": (5684.0, 5684.0), "kurz.avi": (3000.0, 3000.0)}         # die dritte ist wirklich abgeschnitten
        with mock.patch.object(ff, "probe", return_value=dict(duration=5685.0)), mock.patch.object(ff, "_reaches", side_effect=lambda p, *o: reach[os.path.basename(p)][bool(o)]) as r:
            self.assertEqual(ff.inp(self.path("krank.avi")), ["-use_odml", "0", "-i", self.path("krank.avi")])
            n = r.call_count
            ff.inp(self.path("krank.avi"))
            self.assertEqual(r.call_count, n)                           # nur einmal geprüft
            for x in ("gesund.avi", "kurz.avi", "film.mkv", "fehlt.avi"):
                self.assertEqual(ff.inp(self.path(x)), ["-i", self.path(x)])

    def test_einstellungsordner_zieht_um(self):
        """Der Ordner hieß früher anders. Er wird mit allem umbenannt; geht das nicht, wird dort weitergearbeitet."""
        from dubsplice import branding as B
        base = self.path("umzug")
        old, new = os.path.join(base, B.OLD_DATA), os.path.join(base, B.DATA_NAME)
        os.makedirs(old)
        with open(os.path.join(old, "verlauf.json"), "w") as f:
            f.write("[1]")
        with mock.patch.dict(os.environ, APPDATA=base):
            with mock.patch.object(B.os, "rename", side_effect=PermissionError):
                self.assertEqual(B.data_dir(), old)
            self.assertEqual(B.data_dir(), new)
            with open(os.path.join(B.data_dir(), "verlauf.json")) as f:
                self.assertEqual(f.read(), "[1]")
            self.assertFalse(os.path.exists(old))
            os.makedirs(old)                                            # eine ältere Version legt ihn neu an: bleibt unbeachtet
            self.assertEqual(B.data_dir(), new)

    def test_alte_namen_gelten_weiter(self):
        """Projektdateien und Merkzettel von früher werden gefunden, neue bekommen den neuen Namen."""
        from dubsplice import projectfile as PF
        base = self.path("Film")
        self.assertEqual(PF.beside(base), os.path.join(os.path.dirname(base), "DubSplice", os.path.basename(base) + ".dubsplice.json"))
        for p in (base + PF.OLD, self.path("dubsync-noten.json")):
            open(p, "w").close()
        self.assertEqual((PF.beside(base), PF.stem(base + PF.OLD), PF.stem(base + PF.END), PF.stem(base + ".mkv")), (base + PF.OLD, base, base, base + ".mkv"))
        self.assertTrue(PF.is_project("Film.dubsync.json") and PF.is_project("Film.dubsplice.json") and not PF.is_project("Film.json"))
        self.assertEqual(PF.memo(self.dir, "dubsplice-noten.json"), self.path("dubsplice-noten.json"))
        self.assertFalse(os.path.exists(self.path("dubsync-noten.json")))
        PF.written(base + PF.END)                                       # die neue fehlt noch: Die alte bleibt
        self.assertTrue(os.path.exists(base + PF.OLD))
        open(base + PF.END, "w").close()
        PF.written(base + PF.END)
        self.assertEqual((PF.beside(base), os.path.exists(base + PF.OLD)), (base + PF.END, False))

    def test_schnittplaene_ueberstehen_die_neue_endung(self):
        from dubsplice import plans as PN
        old, new = self.path("Film.dubsync.json"), self.path("Film.dubsplice.json")
        with open(old, "w", encoding="utf-8") as f:
            json.dump(dict(segs=[dict(src="de", a=0.0, b=9.0)]), f)
        PN.keep(old)
        self.assertEqual(PN._folder(old), PN._folder(new))

    def test_neuigkeiten_auch_am_alten_ort(self):
        """Die ersten Beta-Fassungen fragen dort nach, ob es Neues gibt."""
        root = os.path.dirname(os.path.dirname(WA.WEB))
        read = lambda d: open(os.path.join(root, d, "web", "news.json"), encoding="utf-8").read()
        self.assertEqual(read("dubsync"), read("dubsplice"))

    def test_schluessel_uebersteht_neustart(self):
        """Offene Seiten sollen nach einem Neustart weiter gelten. Nach drei Monaten gibt es einen neuen Schlüssel."""
        now = 1_800_000_000
        a = WA._access(now)
        self.assertGreaterEqual(len(a), 32)
        self.assertEqual(WA._access(now + 80 * 86400), a)
        self.assertNotEqual(WA._access(now + 91 * 86400), a)
        if os.name != "nt":
            self.assertEqual(os.stat(WA._data_file("zugang.json")).st_mode & 0o077, 0)
        WA._write_json(WA._data_file("zugang.json"), dict(key="kurz", time=now))
        self.assertGreaterEqual(len(WA._access(now)), 32)

    def test_bild_fuer_den_filmstreifen(self):
        q = self.path("q.mkv")
        rich_file(q, self.dir)
        self.assertEqual(WA.still(q, 2)[:2], b"\xff\xd8")             # JPEG
        for path, t in ((q, 999), (q, "x"), (self.path("fehlt.mkv"), 1)):
            with self.assertRaises(WA.Problem):
                WA.still(path, t)

    def test_kapitel_pruefen(self):
        from dubsplice import filecheck as FC
        c = lambda *ts: dict(duration=600.0, chapters=[dict(start=float(t), end=float(t) + 1, title="") for t in ts])
        self.assertEqual(FC.chapter_problems(c(0, 100, 300)), [])
        self.assertEqual(FC.chapter_problems(dict(duration=600.0, chapters=[])), [])
        t = " | ".join(FC.chapter_problems(c(120, 120.2, 300, 200, 700)))
        for x in ("1 Kapitel beginnen erst nach dem Filmende", "1 Kapitel stehen doppelt", "nicht in der Reihenfolge", "Vor 0:02:00"):
            self.assertIn(x, t)

    def test_titel_aus_dateinamen(self):
        """Die Liste zeigt Titel und Jahr statt Punkten und Technik."""
        for n, want in (("Ein.Alter.Film.1972.XviD-GRP.DE-angepasst.mkv", ("Ein Alter Film", 1972)), ("Film - Zweiter Teil (1980) FR-EN.mkv", ("Film - Zweiter Teil", 1980)), ("2001 Odyssee (1968).mkv", ("2001 Odyssee", 1968)), ("Ohne Jahr.mkv", ("Ohne Jahr", None))):
            self.assertEqual(WA.TT.label(n), want)

    def test_oberflaeche_vollstaendig(self):
        """Jedes Element, das app.js anspricht, muss es in der Seite genau einmal geben."""
        read = lambda n: open(os.path.join(WA.WEB, n), encoding="utf-8").read()
        ids = re.findall(r'id="([^"]+)"', read("index.html"))
        self.assertEqual(len(ids), len(set(ids)))
        js = read("app.js")
        ids += re.findall(r'id: "([\w-]+)"', js)              # diese entstehen erst beim Zeichnen
        self.assertEqual(set(re.findall(r'\$\("([\w-]+)"\)', js)) - set(ids), set())

    def test_suche(self):
        os.makedirs(self.path("Filme", "Tief"))
        open(self.path("Filme", "Tief", "The.Hit.Man.1991.mkv"), "w").close()
        r = self.ask("search?q=hit%20man&path=" + urllib.parse.quote(self.path("Filme")))[1]
        self.assertEqual([(f["name"], f["where"]) for f in r["files"]], [("The.Hit.Man.1991.mkv", "Tief")])

    def test_ungueltige_auftraege(self):
        q = self.path("q.mkv")
        rich_file(q, self.dir)
        for d, text in ((dict(en_path=q, de_path=q), "dieselbe"), (dict(en_path=q, de_path=self.path("x.mkv")), "gibt es nicht"),
                        (dict(en_path=q, de_path=q, de_track=1, fmt="xx"), "Ungültige")):
            code, r = self.ask("add", d)
            self.assertEqual(code, 400)
            self.assertIn(text, r["error"])



class DeepSeek(TestCase):
    def answer(self, *replies):
        """Nachgebildeter Dienst: liefert der Reihe nach diese Antworten und merkt sich die Anfragen"""
        import io
        import json
        self.sent, left = [], list(replies)

        def web(req, timeout=60):
            self.sent.append((req.full_url, dict(req.header_items()), json.loads(req.data)))
            say = left.pop(0)
            asked = json.loads(self.sent[-1][2]["messages"][1]["content"])
            return io.BytesIO(json.dumps(dict(choices=[dict(message=dict(content=say(asked)))])).encode())
        return mock.patch("dubsplice.download.open_url", web)

    def test_uebersetzt_in_paketen(self):
        """Je 40 Zeilen, in der richtigen Reihenfolge. Fehlt eine, wird noch einmal gefragt. Der Schlüssel steht nur im Kopf der Anfrage"""
        import json
        from dubsplice import translate as TR
        lines = [f"line {n}" for n in range(50)]
        good = lambda d: json.dumps({k: v.replace("line", "Zeile") for k, v in reversed(d.items())})
        with self.answer(lambda d: '{"1": "nur eine"}', good, good):
            out, who = TR.translate(lines, "de", TR.DEEPSEEK + "geheim", print, source="zh")
        self.assertEqual((out, who), ([f"Zeile {n}" for n in range(50)], "DeepSeek"))
        self.assertEqual(len(self.sent), 3)
        url, head, body = self.sent[0]
        self.assertTrue(url.startswith("https://api.deepseek.com/"))
        self.assertEqual(head["Authorization"], "Bearer geheim")
        self.assertNotIn("geheim", json.dumps(body))
        self.assertIn("from Chinese to German", body["messages"][0]["content"])

    def test_geht_es_nicht_rechnet_der_eigene_rechner(self):
        from dubsplice import translate as TR
        log = []
        with self.answer(lambda d: "kein JSON", lambda d: "{}"), mock.patch.object(TR, "_argos", return_value=["Hallo"]):
            self.assertEqual(TR.translate(["hello"], "de", TR.DEEPSEEK + "geheim", log.append), (["Hallo"], "offline (Argos)"))
        self.assertIn("DeepSeek nicht möglich", log[0])
        self.assertNotIn("geheim", log[0])

    def test_welcher_dienst(self):
        """Der zuletzt eingetragene übersetzt, wechseln geht jederzeit, ein gelöschter fällt weg"""
        from dubsplice import translate as TR, webapp as WA
        have = {}
        with mock.patch.object(WA, "_read_json", lambda p: dict(have)), mock.patch.object(WA, "_change", lambda **k: have.update(k)):
            have["keys"] = {}
            self.assertEqual(WA._translator(), "")
            WA._keys_save(dict(kind="deepl", value="eins"))
            self.assertEqual(WA._keys_save(dict(kind="deepseek", value="zwei"))["translates"], "deepseek")
            self.assertEqual(WA._translator(), TR.DEEPSEEK + "zwei")
            self.assertEqual(WA._translate_with(dict(kind="deepl"))["translates"], "deepl")
            self.assertEqual(WA._translator(), "eins")
            WA._keys_save(dict(kind="deepl", value=""))
            self.assertEqual(WA._translates(), "deepseek")
            self.assertRaises(WA.Problem, WA._translate_with, dict(kind="deepl"))

if __name__ == "__main__":
    main()
