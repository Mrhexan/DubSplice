"""Lange Fassung: Szenen aus der anderen Fassung samt Bild und Ton einsetzen."""
import contextlib
from fractions import Fraction
import io
import json
import os
import subprocess
from unittest import main, mock

import numpy as np
from hilfe import Fall, ffmpeg, film, SR, write
from dubsplice import cli, cutreport as CR, depth as DE, ff, longcut as LC

FPS = 25


class LangeFassung(Fall):
    def bilder(self, seed=4):
        """150 s Film: alle 2 bis 5 s eine andere Einstellung, mit etwas Bewegung. Rückgabe: (Bilder, erste Bilder der Einstellungen)"""
        rng, out, cuts = np.random.default_rng(seed), [], []
        while len(out) < 150 * FPS:
            cuts.append(len(out))
            a = rng.integers(40, 200, (6, 8)).astype(float)
            img = np.kron(a, np.ones((15, 20)))
            out += [np.roll(img, k // 3, 1).astype(np.uint8) for k in range(int(rng.integers(50, 125)))]
        return np.stack(out[:150 * FPS]), [c for c in cuts if c < 149 * FPS]

    def datei(self, name, frames, sounds, *more):
        wavs = [write(self.path(f"{name}{k}.flac"), s) for k, s in enumerate(sounds)]
        ffmpeg("-f", "rawvideo", "-pix_fmt", "gray", "-s", "160x90", "-r", str(FPS), "-i", "pipe:0", *sum((["-i", w] for w in wavs), []), *more, "-map", "0:v",
               *sum((["-map", f"{k + 1}:a"] for k in range(len(wavs))), []), *(["-map", f"{len(wavs) + 1}:s", "-map_chapters", str(len(wavs) + 2)] if more else []), "-c:v", "libx264", "-preset", "ultrafast",
               "-crf", "12", "-pix_fmt", "yuv420p", "-c:a", "flac", "-c:s", "srt", self.path(name), data=frames.tobytes())
        return self.path(name)

    def lesen(self, p):
        r = subprocess.run([ff.FFMPEG, "-v", "error", "-i", p, "-map", "0:v", "-vf", "scale=8:6:flags=area,format=gray", "-f", "rawvideo", "-"], capture_output=True, check=True)
        return np.frombuffer(r.stdout, np.uint8).reshape(-1, 48).astype(float)

    def test_zwei_szenen(self):
        """Die Referenz ist gekürzt. Ergebnis: jedes Bild und jeder Ton an seinem Platz, Untertitel und Kapitel verschoben, andere Farben angeglichen."""
        F, cuts = self.bilder()
        en, de = film(4)
        a0, a1 = cuts[8], cuts[10]                                     # zwei Lücken, jeweils ganze Einstellungen
        b0, b1 = cuts[24], cuts[25]
        weg = np.r_[a0:a1, b0:b1]
        kurz = np.delete(F, weg, 0)
        t = [x / FPS for x in (a0, a1, b0, b1)]
        s = [int(x * SR) for x in t]
        ab = lambda x: np.concatenate([x[:s[0]], x[s[1]:s[2]], x[s[3]:150 * SR]])
        ga, gb = t[1] - t[0], t[3] - t[2]
        with open(self.path("u.srt"), "w", encoding="utf-8") as f:
            f.write("1\n00:00:05,000 --> 00:00:06,000\nvorher\n\n2\n00:01:59,000 --> 00:02:00,000\nnachher\n")
        with open(self.path("k.txt"), "w", encoding="utf-8") as f:
            f.write(";FFMETADATA1\n[CHAPTER]\nTIMEBASE=1/1000\nSTART=0\nEND=110000\ntitle=Eins\n[CHAPTER]\nTIMEBASE=1/1000\nSTART=110000\nEND=120000\ntitle=Zwei\n")
        self.datei("Film.mkv", kurz, [ab(de), ab(en)], "-i", self.path("u.srt"), "-i", self.path("k.txt"))
        blass = (F.astype(float) * 0.7 + 40).round().astype(np.uint8)
        adj = self.datei("alt.mkv", blass, [de[:150 * SR]])
        dur = len(kurz) / FPS
        # Der Ton wechselt 0,4 s neben dem Bildschnitt, wie es die Sprechpausensuche tut
        segs = [dict(src="de", a=0.0, b=t[0] + 0.4, d=0.0), dict(src="de", a=t[0] + 0.4, b=t[2] - ga - 0.3, d=ga), dict(src="de", a=t[2] - ga - 0.3, b=dur, d=ga + gb)]
        with open(self.path("Film.dubsplice.json"), "w", encoding="utf-8") as f:
            json.dump(dict(job=dict(en_path="weg", en_track=0, de_path=adj, de_track=0, adj_lang="de"), ratio=[1, 1], E_dur=dur, G_dur=150.0, segs=segs), f)
        r = LC.build(self.path("Film.dubsplice.json"))
        self.assertEqual((r["scenes"], [round(w["at"], 1) for w in r["where"]]), (2, [round(t[0], 1), round(t[2], 1)]))
        self.assertIn("2 Szenen eingesetzt", LC.told(r))

        b = LC.build(self.path("Film.dubsplice.json"), around=1.0)
        i = ff.probe(b["out"])
        self.assertIn("eigene Datei", LC.told(b))
        self.assertAlmostEqual(i["duration"], ga + gb + 4, delta=0.2)
        self.assertEqual([c["title"] for c in i["chapters"]], [f"Szene 1, im Film bei {ff.fmt_time(t[0], ms=False)}", f"Szene 2, im Film bei {ff.fmt_time(t[2] - ga, ms=False)}"])

        X = self.lesen(r["out"])
        W = F.reshape(len(F), 90, 160)[:, :90, :].reshape(len(F), 6, 15, 8, 20).mean((2, 4)).reshape(len(F), 48)
        self.assertEqual(len(X), len(F))
        fehler = np.abs(X - W).mean(1)
        self.assertLess(np.quantile(fehler, 0.99), 6)                   # auch die blassen Szenen haben wieder die Helligkeit der Referenz
        self.assertLess(fehler[weg].mean(), 5)

        i = ff.probe(r["out"])
        self.assertEqual([len(i["audio"]), len(i["subs"]), len(i["chapters"])], [2, 1, 2])
        self.assertAlmostEqual(i["chapters"][1]["start"], 110 + ga + gb, delta=0.05)
        ffmpeg("-i", r["out"], "-map", "0:s", self.path("neu.srt"))
        with open(self.path("neu.srt"), encoding="utf-8") as f:
            u = f.read()
        self.assertIn("00:00:05,0", u)
        self.assertIn(ff.fmt_time(119 + ga + gb).replace(".", ",")[-9:-3], u)
        y = ff.read_all_mono(r["out"], 0, 8000)
        z = ff.read_all_mono(adj, 0, 8000)
        for at in (3, t[0] - 1, (t[0] + t[1]) / 2, t[1] + 0.5, t[2] - 1, t[3] + 0.5, 140):       # die Synchronspur läuft überall durch wie in der langen Fassung
            p, q = y[int(at * 8000):int((at + 2) * 8000)], z[int((at - 0.1) * 8000):int((at + 2.1) * 8000)]
            self.assertLess(abs(int(np.argmax(np.correlate(q, p, "valid"))) - 800), 120, at)

    def test_originaltext_neben_dem_film(self):
        """Auch wenn die Untertitel beim Anpassen entstehen, liegt der unübersetzte Text als SRT daneben"""
        from dubsplice import pipeline as PL
        from hilfe import film, job, movie, run
        en, de = film(6)
        movie(self.path("en.mkv"), en, 6)
        movie(self.path("de.mkv"), de[:120 * SR], 6)

        def subs(job, res, segs, log, T, warns):
            res["said"] = [(131.0, 133.0, "Where have you been?")]
            return dict(de=[(131.0, 133.0, "Wo bist du gewesen?")])
        with mock.patch.object(PL, "_auto_subs", side_effect=subs):
            r, log = run(job(self.path("en.mkv"), self.path("de.mkv"), self.dir, mux_mkv=True, subs_mode="auto", ref_lang="en", adj_lang="de", out_name="Film 1.5"))
        with open(self.path("Film 1.5.en.original.srt"), encoding="utf-8") as f:
            t = f.read()
        self.assertIn("Where have you been?", t)
        self.assertIn("00:02:11", t)
        self.assertNotIn("said", r["res"])

    def test_bild_einpassen(self):
        """Quelle in 4:3 mit eingebrannten Balken (Inhalt 16:9), Film einmal 16:9, einmal 4:3. Ganzes Bild: nichts fehlt, die Balken stimmen. Füllen: nichts bleibt schwarz"""
        ffmpeg("-f", "lavfi", "-i", "color=white:s=640x360:r=5:d=2", "-vf", "pad=640:480:0:60", "-c:v", "libx264", self.path("q.mkv"))
        ffmpeg("-f", "lavfi", "-i", "color=gray:s=640x360:r=5:d=2", "-c:v", "libx264", self.path("breit.mkv"))
        ffmpeg("-f", "lavfi", "-i", "color=gray:s=640x480:r=5:d=2", "-c:v", "libx264", self.path("schmal.mkv"))

        def light(film, fit):
            p = dict(adj=self.path("q.mkv"), ig=ff.probe(self.path("q.mkv")), ie=ff.probe(self.path(film)))
            v = p["ie"]["video"][0]
            w, h = v["width"], v["height"]
            raw = subprocess.run([ff.FFMPEG, "-v", "error", "-i", p["adj"], "-frames:v", "1", "-vf", LC._place(p, (0, 0, 1, 1), fit, w, h), "-pix_fmt", "gray", "-f", "rawvideo", "-"], capture_output=True, check=True).stdout
            return np.frombuffer(raw, np.uint8).reshape(h, w) > 128
        self.assertGreater(light("breit.mkv", "whole").mean(), 0.97)                    # derselbe Umriss: die Balken der Quelle fallen einfach weg
        self.assertGreater(light("schmal.mkv", "fill").mean(), 0.97)
        x = light("schmal.mkv", "whole")
        self.assertAlmostEqual(x.mean(), 0.75, delta=0.03)
        self.assertGreater(x[240].mean(), 0.97)
        self.assertEqual((x[10].any(), x[-10].any()), (False, False))

    def test_kurze_fassung(self):
        """Die Stelle im Original verschwindet samt Bild, geschnitten am Kamerawechsel."""
        F, cuts = self.bilder()
        en, de = film(4)
        a, b = cuts[9], cuts[12]
        self.datei("Film.mkv", F, [de[:150 * SR], en[:150 * SR]])
        adj = self.datei("alt.mkv", F[:50], [de[:2 * SR]])
        with open(self.path("Film.dubsplice.json"), "w", encoding="utf-8") as f:          # der Ton wechselt etwas neben dem Bild
            json.dump(dict(job=dict(en_path="weg", en_track=0, de_path=adj, de_track=0, adj_lang="de"), ratio=[1, 1], E_dur=150.0, G_dur=140.0,
                           segs=[dict(src="de", a=0.0, b=a / FPS + 0.3, d=0.0), dict(src="en", a=a / FPS + 0.3, b=b / FPS - 0.2), dict(src="de", a=b / FPS - 0.2, b=150.0, d=-5.0)]), f)
        r = LC.shorten(self.path("Film.dubsplice.json"))
        X, W = self.lesen(r["out"]), np.delete(F, np.r_[a:b], 0)
        W = W.reshape(len(W), 6, 15, 8, 20).mean((2, 4)).reshape(len(W), 48)
        self.assertEqual(len(X), len(W))
        self.assertLess(np.quantile(np.abs(X - W).mean(1), 0.99), 4)
        self.assertIn("1 Stelle herausgenommen", LC.told(r))
        y, z = ff.read_all_mono(r["out"], 0, 8000), ff.read_all_mono(self.path("Film.mkv"), 0, 8000)
        at, src = 100, 100 + (b - a) / FPS
        self.assertLess(abs(int(np.argmax(np.correlate(z[int((src - 0.1) * 8000):int((src + 2.1) * 8000)], y[at * 8000:(at + 2) * 8000], "valid"))) - 800), 80)            # 10 ms: je nach ffmpeg-Fassung weicht der Ton um bis zu 5,4 ms ab

    def test_bild_bleibt_unveraendert(self):
        """Ohne ganzes Neukodieren: jedes Bild an seinem Platz, weit weg vom Schnitt Bit für Bit wie im Film, auch bei offenen Bildgruppen."""
        n = 40 * FPS
        x, y = np.meshgrid(np.arange(160), np.arange(90))
        F = np.stack([(110 + 60 * np.sin((x + 3 * i) / 11) + 30 * np.sin((y - i) / 7)).round().astype(np.uint8) for i in range(n)])          # jedes Bild ist anders
        F[:, :10, :120] = np.kron((np.arange(n)[:, None] >> np.arange(12)) & 1, np.ones((1, 10)))[:, None, :] * 200 + 25                      # Bildnummer als Balken
        en, _ = film(4)
        gone, md5 = [(8.52, 15.0), (24.2, 27.88)], lambda p: [z.split(",")[-1].strip() for z in ff.run([ff.FFMPEG, "-v", "error", "-i", p, "-map", "0:V", "-f", "framemd5", "-"]).stdout.splitlines() if z[:1] != "#"]
        for name, extra, most, codec, pix in (("offen", "open-gop=1:keyint=48:min-keyint=48:scenecut=0:bframes=3", 23, "x264", "yuv420p"), ("zu", "keyint=60:bframes=2", 11, "x264", "yuv420p"),
                                              ("h265", "open-gop=1:keyint=48:min-keyint=48:scenecut=0:bframes=3", 11, "x265", "yuv420p"), ("h265tief", "open-gop=1:keyint=60:bframes=4", 14, "x265", "yuv420p10le"),
                                              ("dvd", ["-g", "12", "-bf", "2"], 3, "mpeg2", "yuv420p"), ("dvd_halb", ["-g", "15", "-bf", "2", "-flags", "+ilme+ildct"], 3, "mpeg2", "yuv420p")):          # offene Gruppen fangen nirgends neu an: hinter dem ersten Schnitt wird alles kodiert
            q = subprocess.run([ff.FFMPEG, "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "gray", "-s", "160x90", "-r", str(FPS), "-i", "pipe:0", *(["-c:v", "mpeg2video", "-q:v", "2", "-pix_fmt", pix, *extra] if codec == "mpeg2" else ["-c:v", "lib" + codec, "-crf", "12", "-pix_fmt", pix, f"-{codec}-params", extra + ":colorprim=bt709:transfer=bt709:colormatrix=bt709:range=" + ("tv" if codec == "x264" else "limited:log-level=error")]), self.path("bild.mkv")], input=F.tobytes())
            self.assertEqual(q.returncode, 0)
            ton = write(self.path("ton.flac"), en[:40 * SR])
            ff.run([ff.FFMPEG, "-v", "error", "-y", "-i", self.path("bild.mkv"), "-i", ton, "-c:v", "copy", "-c:a", "copy", self.path(f"{name}.mkv")])
            with open(self.path(f"{name}.dubsplice.json"), "w", encoding="utf-8") as f:
                json.dump(dict(job=dict(en_path="weg", en_track=0, de_path=self.path(f"{name}.mkv"), de_track=0, adj_lang="de"), ratio=[1, 1], E_dur=40.0, G_dur=40.0, segs=[dict(src="de", a=0.0, b=40.0, d=0.0)]), f)
            r = LC.shorten(self.path(f"{name}.dubsplice.json"), spans=gone, exact=True)
            self.assertIsNotNone(r["fresh"], name)
            self.assertLess(r["fresh"], most)
            self.assertEqual("Neu kodiert sind nur" in LC.told(r), name != "offen")
            want = np.delete(np.arange(n), np.concatenate([np.arange(round(a * FPS), round(b * FPS)) for a, b in gone]))
            raw = subprocess.run([ff.FFMPEG, "-v", "error", "-i", r["out"], "-map", "0:V", "-fps_mode", "passthrough", "-f", "rawvideo", "-pix_fmt", "gray", "-"], capture_output=True)
            self.assertEqual(raw.stderr, b"")
            X = np.frombuffer(raw.stdout, np.uint8).reshape(-1, 90, 160)
            got = ((X[:, 2:8, :120].reshape(len(X), 6, 12, 10).mean((1, 3)) > 120) << np.arange(12)).sum(1)
            self.assertEqual(got.tolist(), want.tolist(), name)
            film_ = np.frombuffer(subprocess.run([ff.FFMPEG, "-v", "error", "-i", self.path(f"{name}.mkv"), "-map", "0:V", "-fps_mode", "passthrough", "-f", "rawvideo", "-pix_fmt", "gray", "-"], capture_output=True).stdout, np.uint8).reshape(-1, 90, 160)
            self.assertLess(np.abs((X.astype(float) - film_[want]).mean((1, 2))).max(), 0.7, name)          # die neuen Teile sind so hell wie der Film: 0,2 Stufen daneben, 1,1 wären es, wenn ffmpeg die Farben umrechnet
            a, b = md5(self.path(f"{name}.mkv")), md5(r["out"])
            same = np.mean([a[k] == b[i] for i, k in enumerate(want)])
            self.assertGreater(same, 1 - most / 30, name)
        self.assertEqual((DE.kind(LC.shorten(self.path("h265tief.dubsplice.json"), spans=gone, exact=True, whole=True)["out"])["codec"], DE.kind(self.path("h265tief - ohne Werbung.mkv"))["deep"]), ("hevc", True))
        w = LC.shorten(self.path("zu.dubsplice.json"), out=self.path("ganz.mkv"), spans=gone, exact=True, whole=True)
        self.assertIsNone(w["fresh"])
        self.assertNotIn("Neu kodiert", LC.told(w))
        self.assertEqual(len(md5(w["out"])), len(want))

    def test_hdr_bleibt_hdr(self):
        """Ein Film in HDR10 bekommt eine Szene aus einer SDR-Fassung: Farbangaben und 10 Bit bleiben, und die Szene sieht aus wie der Film ringsum."""
        F, cuts = self.bilder()
        en, de = film(4)
        a, b = cuts[12], cuts[14]
        adj = self.datei("alt.mkv", F, [de[:150 * SR]])
        sdr, pq = dict(hdr=None, deep=False, matrix="smpte170m"), dict(hdr="pq", deep=True, matrix="bt2020nc")
        up = DE.bridge(sdr, pq)
        x265 = ["-c:v", "libx265", "-crf", "12", "-preset", "ultrafast", "-pix_fmt", "yuv420p10le", "-x265-params", "log-level=error:keyint=50:colorprim=bt2020:transfer=smpte2084:colormatrix=bt2020nc:range=limited:hdr10=1:repeat-headers=1:"
                "master-display=G(13250,34500)B(7500,3000)R(34000,16000)WP(15635,16450)L(10000000,50):max-cll=1000,400"]
        wav = write(self.path("t.flac"), np.delete(de[:150 * SR], np.r_[a * SR // FPS:b * SR // FPS]))
        raw = ["-f", "rawvideo", "-pix_fmt", "gray", "-s", "160x90", "-r", str(FPS), "-i", "pipe:0"]
        ffmpeg(*raw, "-i", wav, "-map", "0:v", "-map", "1:a", "-vf", "format=yuv420p," + up.rstrip(","), *x265, "-c:a", "copy", self.path("Film.mkv"), data=np.delete(F, np.r_[a:b], 0).tobytes())
        ffmpeg(*raw, "-vf", "format=yuv420p," + up.rstrip(","), *x265, self.path("ziel.mkv"), data=F.tobytes())
        ga, gap = a / FPS, (b - a) / FPS
        with open(self.path("Film.dubsplice.json"), "w", encoding="utf-8") as f:
            json.dump(dict(job=dict(en_path="weg", en_track=0, de_path=adj, de_track=0, adj_lang="de"), ratio=[1, 1], E_dur=150.0 - gap, G_dur=150.0,
                           segs=[dict(src="de", a=0.0, b=ga, d=0.0), dict(src="de", a=ga, b=150.0 - gap, d=gap)]), f)
        look = lambda p: np.frombuffer(subprocess.run([ff.FFMPEG, "-v", "error", "-i", p, "-map", "0:V", "-vf", "scale=16:9:flags=area,format=yuv444p10le", "-fps_mode", "passthrough", "-f", "rawvideo", "-"], capture_output=True, check=True).stdout, np.uint16).reshape(-1, 3, 144).astype(float)
        want = look(self.path("ziel.mkv"))
        for whole in (False, True):
            r = LC.build(self.path("Film.dubsplice.json"), whole=whole)
            self.assertEqual((r["scenes"], r["fresh"] is None), (1, whole))
            k, k0 = DE.kind(r["out"]), DE.kind(self.path("Film.mkv"))
            self.assertEqual({x: k[x] for x in ("codec", "deep", "hdr", "screen", "light", "marks")}, {x: k0[x] for x in ("codec", "deep", "hdr", "screen", "light", "marks")})
            self.assertEqual((k["hdr"], bool(k["screen"]), k["light"]), ("pq", True, "1000,400"))
            got = look(r["out"])
            self.assertEqual(len(got), len(want))
            self.assertLess(np.quantile(np.abs(got - want).mean((1, 2)), 0.98), 12)                 # von 1023
        # umgekehrt, von HDR nach SDR und zurück: Mitteltöne bleiben, wie sie waren
        ffmpeg("-i", self.path("ziel.mkv"), "-vf", DE.bridge(pq, sdr).rstrip(","), "-c:v", "libx264", "-crf", "10", self.path("zurueck.mkv"))
        self.assertLess(np.quantile(np.abs(self.lesen(self.path("zurueck.mkv")) - self.lesen(adj)).mean(1), 0.9), 8)

    def test_werbung_im_bild(self):
        """Ein Block mit schnellen Schnitten, der der Synchronfassung fehlt, ist verdächtig. Eine ruhige fehlende Szene ist es nicht."""
        from unittest import mock
        rng, F, marks = np.random.default_rng(9), [], []

        def shots(n, lo, hi):
            while n > 0:
                k = min(n, int(rng.integers(lo, hi)))
                F.extend([np.kron(rng.integers(40, 200, (6, 8)), np.ones((15, 20))).astype(np.uint8)] * k)
                n -= k
        for n, lo, hi in ((60 * FPS, 60, 150), (30 * FPS, 12, 30), (60 * FPS, 60, 150), (30 * FPS, 60, 150), (60 * FPS, 60, 150)):
            marks.append(len(F) / FPS)
            shots(n, lo, hi)
        en, de = film(4)
        ton = np.concatenate([de, de])[:240 * SR]
        self.datei("Film.mkv", np.stack(F), [ton, ton])
        adj = self.datei("alt.mkv", np.stack(F[:50]), [ton[:2 * SR]])
        with open(self.path("Film.dubsplice.json"), "w", encoding="utf-8") as f:
            json.dump(dict(job=dict(en_path="weg", en_track=0, de_path=adj, de_track=0, adj_lang="de"), ratio=[1, 1], E_dur=240.0, G_dur=180.0,
                           segs=[dict(src="de", a=0.0, b=60.0, d=0.0), dict(src="en", a=60.0, b=90.0), dict(src="de", a=90.0, b=150.0, d=-30.0), dict(src="en", a=150.0, b=180.0), dict(src="de", a=180.0, b=240.0, d=-60.0)]), f)
        with mock.patch.object(LC, "AD_LEAST", 20.0):
            got = LC.ads(self.path("Film.dubsplice.json"))
        self.assertEqual([(x["a"], x["b"]) for x in got], [(60.0, 90.0)])
        project = self.path("Film.dubsplice.json")
        with mock.patch.object(LC, "AD_LEAST", 20.0):
            row, = LC.ad_list(project)
        self.assertEqual((row["id"], row["raw"], row["secs"]), (1, [60.0, 90.0], 30.0))
        self.assertTrue(LC.seam_look(project, 1, spans=[row["raw"]], brief=True)["after"])
        self.assertAlmostEqual(LC.shorten(project, spans=[row["raw"]], trim={1: [25, 0]})["dur"], 211, delta=0.2)
        self.assertAlmostEqual(LC.shorten(project, spans=[(60.3, 90.0)], exact=True)["dur"], 210.3, delta=0.1)
        r = LC.shorten(self.path("Film.dubsplice.json"), spans=[(60.0, 90.0)])
        self.assertTrue(r["out"].endswith("ohne Werbung.mkv"))
        self.assertAlmostEqual(r["dur"], 210, delta=0.2)

    def test_fehlende_bilder_verschieben_nichts(self):
        """Der Quelle fehlen mitten im Film Bilder (die Zeitstempel springen). Danach muss trotzdem alles an seinem Platz sein."""
        F, _ = self.bilder()
        en, de = film(4)
        self.datei("ganz.mkv", F, [de[:150 * SR], en[:150 * SR]])
        ffmpeg("-i", self.path("ganz.mkv"), "-map", "0", "-vf", "select='not(between(n,1000,1024))'", "-fps_mode", "passthrough", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "12", "-c:a", "copy", self.path("Film.mkv"))
        adj = self.datei("alt.mkv", F[:50], [de[:2 * SR]])
        with open(self.path("Film.dubsplice.json"), "w", encoding="utf-8") as f:
            json.dump(dict(job=dict(en_path="weg", en_track=0, de_path=adj, de_track=0, adj_lang="de"), ratio=[1, 1], E_dur=150.0, G_dur=140.0,
                           segs=[dict(src="de", a=0.0, b=140.0, d=0.0), dict(src="en", a=140.0, b=150.0)]), f)
        X = self.lesen(LC.shorten(self.path("Film.dubsplice.json"))["out"])
        W = F.reshape(len(F), 6, 15, 8, 20).mean((2, 4)).reshape(len(F), 48)
        self.assertLess(np.abs(X[1100:3400] - W[1100:3400]).mean(), 3)

    def test_gestoertes_bild_ersetzen(self):
        """Das Bild der Referenz bleibt 12 s stehen, die andere Fassung läuft dort weiter (blasser und mit anderem Versatz)."""
        F, _ = self.bilder()
        en, de = film(4)
        kaputt = F.copy()
        kaputt[60 * FPS:72 * FPS] = F[60 * FPS]
        self.datei("Film.mkv", kaputt, [de[:150 * SR], en[:150 * SR]])
        blass = (np.concatenate([F[:50], F]).astype(float) * 0.7 + 40).round().astype(np.uint8)
        adj = self.datei("alt.mkv", blass, [np.concatenate([de[:2 * SR], de[:150 * SR]])])
        with open(self.path("Film.dubsplice.json"), "w", encoding="utf-8") as f:
            json.dump(dict(job=dict(en_path="weg", en_track=0, de_path=adj, de_track=0, adj_lang="de"), ratio=[1, 1], E_dur=150.0, G_dur=152.0, segs=[dict(src="de", a=0.0, b=150.0, d=2.0)]), f)
        r = LC.mend(self.path("Film.dubsplice.json"))
        (u, v), = r["spans"]
        self.assertAlmostEqual(u, 60, delta=0.6)
        self.assertAlmostEqual(v, 72, delta=0.6)
        X = self.lesen(r["out"])
        W = F.reshape(len(F), 6, 15, 8, 20).mean((2, 4)).reshape(len(F), 48)
        self.assertLessEqual(abs(len(X) - len(W)), 1)
        self.assertLess(np.quantile(np.abs(X[:len(W)] - W[:len(X)]).mean(1), 0.98), 7)
        self.assertIn("Der Ton ist unverändert", LC.told(r))

    def test_titel_uebernehmen(self):
        """Die andere Fassung zeigt an einer Stelle einen Titel. Gefunden wird er mit seiner Einstellung, ersetzt nur, was gewählt ist"""
        from dubsplice import texts as TX
        F, _ = self.bilder()
        en, de = film(4)
        self.datei("Film.mkv", F, [de[:150 * SR], en[:150 * SR]])
        T = np.concatenate([F[:50], F])
        T[62 * FPS:66 * FPS, 30:60, 40:120] = 255
        adj = self.datei("alt.mkv", T, [np.concatenate([de[:2 * SR], de[:150 * SR]])])
        p = self.path("Film.dubsplice.json")
        with open(p, "w", encoding="utf-8") as f:
            json.dump(dict(job=dict(en_path="weg", en_track=0, de_path=adj, de_track=0, adj_lang="de"), ratio=[1, 1], E_dur=150.0, G_dur=152.0, segs=[dict(src="de", a=0.0, b=150.0, d=2.0)]), f)
        with mock.patch("dubsplice.ocr.engine", return_value=None), mock.patch.object(TX, "maps", return_value=None), mock.patch.object(TX, "find", return_value=[dict(a=60.0, b=64.0, where="Bild", kind="fehlt"), dict(a=100.0, b=102.0, where="Bild", kind="fehlt")]):
            xs = LC.title_list(p)
            self.assertEqual(len(xs), 2)
            # Mit Texterkennung bleibt nur, wo wirklich etwas zu lesen ist
            from dubsplice import ocr as OC
            with mock.patch.object(OC, "engine", return_value="x"), mock.patch.object(OC, "read", side_effect=lambda P, *a, **k: [("Ein Titel" if q[300, 400] > 240 and q[300, 860] < 240 else "") for q in P]):
                self.assertEqual([y["text"] for y in LC.title_list(p)], ["Ein Titel"])
        x = xs[0]
        self.assertTrue(60 - LC.TITLE_SHOT <= x["raw"][0] <= 60.5 and 63.5 <= x["raw"][1] <= 64 + LC.TITLE_SHOT, x)
        self.assertAlmostEqual(x["other"] - x["shot"], 2.0, delta=0.05)
        self.assertFalse(x["on"])
        with self.assertRaises(ValueError):
            LC.titles(p, [])
        r = LC.titles(p, [x["raw"]])
        self.assertIn("das Bild der Synchronfassung", LC.told(r))
        X, W = self.lesen(r["out"]), F.reshape(len(F), 6, 15, 8, 20).mean((2, 4)).reshape(len(F), 48)
        d = np.abs(X[:len(W)] - W[:len(X)]).mean(1)
        self.assertGreater(d[61 * FPS:63 * FPS].mean(), 15)
        self.assertLess(max(d[:50 * FPS].mean(), d[95 * FPS:].mean()), 4)

    def test_untertitel_fuer_stellen_im_original(self):
        """Nur dort, wo der Film im Original läuft. Vorhandene deutsche Untertitel gehen vor, sonst wird der Originaltext übersetzt."""
        from unittest import mock
        from dubsplice import gapsubs as GS
        en, de = film(4)
        w = [write(self.path(n), x) for n, x in (("d.flac", de), ("e.flac", en))]

        def srt(name, word):
            with open(self.path(name), "w", encoding="utf-8") as f:
                f.write("\n".join(f"{k}\n00:0{k * 5 // 60}:{k * 5 % 60:02d},000 --> 00:0{k * 5 // 60}:{k * 5 % 60 + 2:02d},000\n{word} {k}\n" for k in range(1, 29)))
            return self.path(name)

        def movie(lang, word):
            ffmpeg("-i", w[0], "-i", w[1], "-i", srt("s.srt", word), "-f", "lavfi", "-t", "150", "-i", "color=s=64x36:r=5", "-map", "3:v", "-map", "0:a", "-map", "1:a", "-map", "2:s", "-c:v", "libx264", "-c:a", "flac",
                   "-c:s", "srt", "-metadata:s:a:0", "language=ger", "-metadata:s:a:1", "language=eng", "-metadata:s:s:0", "language=" + lang, self.path("Film.mkv"))
        segs = [dict(src="de", a=0.0, b=40.0, d=0.0), dict(src="en", a=40.0, b=51.0), dict(src="de", a=51.0, b=150.0, d=0.0)]
        p = self.path("Film.dubsplice.json")

        def project(s):
            with open(p, "w", encoding="utf-8") as f:
                json.dump(dict(job=dict(ref_lang="en", adj_lang="de"), segs=s), f)
        project(segs)
        movie("ger", "Zeile")
        r = GS.build(p)
        with open(r["out"], encoding="utf-8") as f:
            t = f.read()
        self.assertEqual((os.path.basename(r["out"]), r["lines"], [f"Zeile {k}" in t for k in (7, 8, 9, 10, 11)]), ("Film.de.forced.srt", 3, [False, True, True, True, False]))
        movie("eng", "Line")
        with mock.patch.object(GS.TR, "translate", side_effect=lambda x, *a, **k: ([y.replace("Line", "Übersetzt") for y in x], "Probe")) as m:
            r = GS.build(p)
        self.assertEqual(m.call_args.kwargs["source"], "en")
        with open(r["out"], encoding="utf-8") as f:
            self.assertIn("Übersetzt 9", f.read())
        self.assertIn("3 Untertitel für 1 Stelle", GS.told(r))
        # Der unübersetzte Text liegt mit denselben Zeiten daneben und gilt nicht als weitere Untertitel-Datei des Films
        with open(r["said"], encoding="utf-8") as f, open(r["out"], encoding="utf-8") as g:
            was, now = f.read(), g.read()
        self.assertEqual((os.path.basename(r["said"]), "Line 9" in was, [x for x in was.split("\n") if "-->" in x]), ("Film.en.original.srt", True, [x for x in now.split("\n") if "-->" in x]))
        self.assertIn("falls du ihn selbst übersetzen willst", GS.told(r))
        self.assertEqual(GS.look(self.path("Film.mkv"))["out"], r["out"])
        # Durchsehen und verbessern: Original daneben, leere Zeilen fallen weg, fremde Dateien bleiben unberührt
        k = r["look"]
        self.assertEqual((k["track"], [c["was"] for c in k["cues"]], k["cues"][0]["text"]), (1, ["Line 8", "Line 9", "Line 10"], "Übersetzt 8"))
        k["cues"][0]["text"], k["cues"][1]["text"] = "Besser --> so", " "
        self.assertEqual(GS.save(k["film"], k["out"], k["cues"]), 2)
        self.assertEqual([c["text"] for c in GS.look(k["film"])["cues"]], ["Besser  so", "Übersetzt 10"])
        for out, cues, why in ((self.path("s.srt"), k["cues"], "liegt nicht mehr"), (k["out"], [dict(k["cues"][0], text="")], "Mindestens ein")):
            with self.assertRaisesRegex(ValueError, why):
                GS.save(k["film"], out, cues)
        # Dasselbe ohne Projektdatei, für einen von Hand gemachten Dub: Die Stellen werden gemessen
        from dubsplice import control as CT
        fertig = p.replace(".dubsplice.json", ".mkv")
        os.remove(r["out"])
        with mock.patch.object(CT, "voice", return_value=np.ones(10)), mock.patch.object(GS.TR, "translate", side_effect=lambda x, *a, **k: ([y.replace("Line", "Übersetzt") for y in x], "Probe")):
            with mock.patch.object(CT, "same_voices", return_value=[tuple(x) for x in GS.spans(segs)]):
                q = GS.from_film(fertig)
            self.assertEqual((q["out"], q["lines"], q["spans"]), (r["out"], r["lines"], r["spans"]))
            with mock.patch.object(CT, "same_voices", return_value=[]), self.assertRaisesRegex(ValueError, "Keine Stelle"):
                GS.from_film(fertig)
        project(segs[:1])
        with self.assertRaisesRegex(ValueError, "Untertitel braucht er nicht"):
            GS.build(p)

    def test_abspann_ist_keine_szene(self):
        """Ein langsamer laufender Abspann und eine echte Szene: Als fehlend gilt nur die Szene. Dunkel mitten im Film bleibt eine Szene"""
        from dubsplice import longcut as LC, video as VID
        rng = np.random.default_rng(5)
        n = VID.VFPS

        def shots(secs, seed):
            g, out = np.random.default_rng(seed), []
            while len(out) < secs * n:
                a, b = (g.uniform(60, 200, (VID.H, VID.W)) for _ in range(2))
                k = int(g.integers(50, 150))
                out += [a + (b - a) * i / k for i in range(k)]
            return np.array(out[:secs * n])

        def titles(secs, seed):
            x = np.full((secs * n, VID.H, VID.W), 8.0)
            g = np.random.default_rng(seed)
            for i in range(0, len(x), 40):
                x[i:i + 40, g.integers(0, VID.H, 6), g.integers(0, VID.W, 6)] = g.uniform(60, 160)
            return x
        body, extra, night, end = shots(600, 1), shots(40, 2), titles(30, 3), titles(60, 4)
        film_, other = np.concatenate([body, end]), np.concatenate([body[:300 * n], extra, body[300 * n:400 * n], night, body[400 * n:], titles(50, 6), end])
        fp = lambda x: dict(frames=(x + rng.normal(0, 1, x.shape)).clip(0, 255).astype(np.uint8), times=np.arange(len(x)) / n)
        fE, fG = fp(film_), fp(other)
        vE, vG = VID.VideoTrack(fE, 0.0), VID.VideoTrack(fG, 0.0)
        segs = [dict(src="de", a=0.0, b=300.0, d=0.0), dict(src="de", a=300.0, b=400.0, d=40.0), dict(src="de", a=400.0, b=600.0, d=70.0), dict(src="de", a=600.0, b=660.0, d=120.0)]
        spans = [(300.0, 340.0), (440.0, 470.0), (670.0, 720.0)]
        self.assertEqual(LC.absent(segs, spans, fE, fG, vE, vG, 660.0, 780.0), [[300.0, 40.0], [400.0, 30.0]])
        self.assertEqual(LC.absent(segs, spans, fE, fG, None, None, 660.0, 780.0), [])
        xs = LC.credits([dict(at=600.0, u=670.0, v=720.0), dict(at=400.0, u=440.0, v=470.0), dict(at=300.0, u=300.0, v=340.0)], fE, fG, vE, vG, 660.0)
        self.assertEqual([x["credits"] for x in xs], [True, False, False])
        self.assertIn("vermutlich nur der Abspann", LC.list_text([dict(id=1, at=600.0, secs=50.0, known=None, maybe=None, edge="", credits=True, on=False)]))

    def test_vorhandene_forced_untertitel_ergaenzen(self):
        """Hat der Film schon Forced-Untertitel, bleiben ihre Zeilen stehen, und nur die fehlenden kommen dazu. Bilder liest die Texterkennung"""
        from unittest import mock
        from dubsplice import gapsubs as GS
        en, de = film(4)
        w = [write(self.path(n), x) for n, x in (("d.flac", de), ("e.flac", en))]
        stamp = lambda s: f"00:0{s // 60}:{s % 60:02d},000"
        for name, rows in (("voll.srt", [(k * 5, f"Line {k}") for k in range(1, 29)]), ("kurz.srt", [(10, "Schild am Tor"), (45, "Schon da")])):
            with open(self.path(name), "w", encoding="utf-8") as f:
                f.write("\n".join(f"{n}\n{stamp(a)} --> {stamp(a + 2)}\n{t}\n" for n, (a, t) in enumerate(rows, 1)))
        f = self.path("Film.mkv")
        ffmpeg("-i", w[0], "-i", w[1], "-i", self.path("voll.srt"), "-i", self.path("kurz.srt"), "-f", "lavfi", "-t", "150", "-i", "color=s=64x36:r=5", "-map", "4:v", "-map", "0:a", "-map", "1:a", "-map", "2:s", "-map", "3:s", "-c:v", "libx264", "-c:a", "flac",
               "-c:s", "srt", "-metadata:s:a:0", "language=ger", "-metadata:s:a:1", "language=eng", "-metadata:s:s:0", "language=eng", "-metadata:s:s:1", "language=ger", "-disposition:s:1", "forced", f)
        data = dict(job=dict(ref_lang="en", adj_lang="de"), segs=[dict(src="de", a=0.0, b=40.0, d=0.0), dict(src="en", a=40.0, b=51.0), dict(src="de", a=51.0, b=60.0, d=0.0), dict(src="en", a=60.0, b=71.0), dict(src="de", a=71.0, b=150.0, d=0.0)])
        p = self.path("Film.dubsplice.json")
        with open(p, "w", encoding="utf-8") as g:
            json.dump(data, g)
        self.assertEqual(GS.wanted(data, f), dict(n=1, secs=11.0, more=True))              # die erste Stelle ist schon abgedeckt
        self.assertIsNone(GS.wanted(dict(data, segs=data["segs"][:3]), f))
        there = GS._marked(f, GS.ff.probe(f), "de")
        self.assertEqual([s["rel"] for _, s in there], [1])
        with mock.patch.object(GS.TR, "translate", side_effect=lambda x, *a, **k: ([y.replace("Line", "Zeile") for y in x], "Probe")):
            r = GS.build(p)
            rows = lambda: [(round(a), t) for a, _, t in GS.O.parse_srt(GS.O.read_text_file(r["out"]))]
            self.assertEqual(rows(), [(10, "Schild am Tor"), (40, "Zeile 8"), (45, "Schon da"), (50, "Zeile 10"), (60, "Zeile 12"), (65, "Zeile 13"), (70, "Zeile 14")])
            self.assertEqual((r["lines"], r["kept"], r["seen"]), (5, 2, False))
            self.assertIn("2 vorhandene Forced-Untertitel stehen mit in der Datei", GS.told(r))
            # Als Bilder in der Datei: Der Text kommt aus der Texterkennung. Klappt sie nicht, stehen die neuen Zeilen allein da
            real = GS._marked
            with mock.patch.object(GS, "_marked", side_effect=lambda *a: [(x, dict(s, text=False)) for x, s in real(*a)]):
                from dubsplice import ocr as OCR
                with mock.patch.object(OCR, "cues", return_value=dict(cues=[(45.0, 47.0, "Schon da")])):
                    r = GS.build(p)
                self.assertEqual((r["kept"], r["seen"], len(rows())), (1, True, 6))
                self.assertIn("aus Bildern gelesen", GS.told(r))
                with mock.patch.object(OCR, "cues", side_effect=ValueError("keine Texterkennung")):
                    r = GS.build(p)
                self.assertEqual((r["kept"], len(rows())), (0, 6))

    def test_umgestellte_szene_kommt_nicht_doppelt(self):
        """Im Original steht eine Szene vor dem Vorspann, in der anderen Fassung danach. Vorn läuft der Originalton, eingesetzt wird sie trotzdem nicht noch einmal"""
        F, cuts = self.bilder()
        en, de = film(4)
        a, b = cuts[4], cuts[8]
        self.datei("Film.mkv", F, [de[:150 * SR], en[:150 * SR]])
        order = np.r_[a:b, 0:a, b:len(F)]
        s = lambda k: int(k / FPS * SR)
        adj = self.datei("alt.mkv", F[order], [np.concatenate([de[s(a):s(b)], de[:s(a)], de[s(b):150 * SR]])])
        ta, tb = a / FPS, b / FPS
        segs = [dict(src="en", a=0.0, b=ta), dict(src="de", a=ta, b=tb, d=-ta), dict(src="de", a=tb, b=150.0, d=0.0)]
        with open(self.path("Film.dubsplice.json"), "w", encoding="utf-8") as f:
            json.dump(dict(job=dict(en_path="weg", en_track=0, de_path=adj, de_track=0, adj_lang="de"), ratio=[1, 1], E_dur=150.0, G_dur=150.0, segs=segs), f)
        with self.assertRaisesRegex(ValueError, "1 Szene gibt es im Film schon"):
            LC.build(self.path("Film.dubsplice.json"))

    def test_szenen_aussuchen(self):
        """Liste mit allem, was der Schnittbericht nennt, auch ganz am Anfang. Eingesetzt wird genau die Wahl, und der Bericht nennt die Zeiten im neuen Film"""
        F, cuts = self.bilder()
        en, de = film(4)
        a, b, c = cuts[2], cuts[14], cuts[17]                               # vorn und in der Mitte fehlt dem Film etwas
        s = lambda k: int(k / FPS * SR)
        weg = np.r_[0:a, b:c]
        cut = lambda x: np.concatenate([x[s(a):s(b)], x[s(c):150 * SR]])
        self.datei("Film.mkv", np.delete(F, weg, 0), [cut(de), cut(en)])
        adj = self.datei("alt.mkv", F, [de[:150 * SR]])
        A, B, C = a / FPS, b / FPS, c / FPS
        E = 150.0 - A - (C - B)
        with open(self.path("Film.dubsplice.json"), "w", encoding="utf-8") as f:
            json.dump(dict(job=dict(en_path=adj, en_track=0, de_path=adj, de_track=0, adj_lang="de"), ratio=[1, 1], E_dur=E, G_dur=150.0,
                           segs=[dict(src="de", a=0.0, b=B - A, d=A), dict(src="de", a=B - A, b=E, d=A + C - B)]), f)
        xs = LC.listed(self.path("Film.dubsplice.json"))
        self.assertEqual([(x["edge"], x["on"], x["known"]) for x in xs], [("head", False, None), ("", True, None)])
        self.assertAlmostEqual(xs[0]["secs"], A, delta=0.1)
        self.assertAlmostEqual(xs[1]["at"], B - A, delta=0.1)
        self.assertIn("vor dem ersten", LC.list_text(xs))
        self.assertGreater(len(LC.clip(self.path("Film.dubsplice.json"), xs[1]["a"], xs[1]["b"])), 5000)
        r = LC.build(self.path("Film.dubsplice.json"), pick=[x["id"] for x in xs])
        self.assertAlmostEqual(r["dur"], 150.0, delta=0.1)
        self.assertEqual(r["where"][0]["at"], 0.0)
        self.assertAlmostEqual(r["where"][1]["at"], B, delta=2.5 / FPS)
        # Von Hand: 6 Bilder später hinein, 4 früher heraus
        x, p = xs[1], self.path("Film.dubsplice.json")
        h = LC.build(p, pick=[y["id"] for y in xs], trim={x["id"]: [6, -4, 0]})
        self.assertAlmostEqual(h["dur"], 150.0 - 10 / FPS, delta=1.6 / FPS)
        for edge in ("start", "end"):
            a, b = LC.seam_look(p, x["id"], edge), LC.seam_look(p, x["id"], edge, by=(30, -30, 0))
            self.assertTrue(a["before"] and a["after"])
            self.assertEqual([a[k] == b[k] for k in ("before", "after")], [edge == "start", edge == "end"])
            self.assertGreater(len(LC.seam_clip(p, x["id"], edge)), 5000)
        with self.assertRaisesRegex(ValueError, "bliebe nichts"):
            LC.build(p, pick=[x["id"]], trim={x["id"]: [100000, 0]})
        t = CR.build(self.path("Film.dubsplice.json"), inserted=r["where"])["report"]
        with open(t, encoding="utf-8") as f:
            t = f.read()
        self.assertEqual(t.count("In der Langfassung enthalten."), 2)
        self.assertIn(f"<h2>{ff.fmt_time(r['where'][1]['at'], ms=False)}</h2>", t)
        r = LC.build(self.path("Film.dubsplice.json"), pick=[xs[1]["id"]])
        self.assertAlmostEqual(r["dur"], 150.0 - A, delta=0.1)
        with open(CR.build(self.path("Film.dubsplice.json"), inserted=r["where"])["report"], encoding="utf-8") as f:
            self.assertEqual(f.read().count("Nicht eingesetzt."), 1)

    @staticmethod
    def bewegt(n, seed):
        """n Bilder, in denen sich etwas bewegt, float[n, 48, 64]"""
        r = np.random.default_rng(seed)
        big = np.kron(r.uniform(20, 235, (20, 60)), np.ones((6, 6)))
        return np.stack([big[20:68, 2 * k % 200:2 * k % 200 + 64] for k in range(n)]).astype(np.float32)

    def test_kanten_gemeinsam_am_bild(self):
        """Stelle, Anfang und Ende passen auf das Bild genau zusammen, auch bei falschem Startwert, anderem Tempo und mitten in einer Einstellung"""
        for r in (1.0, 25 / 24):
            dub = self.bewegt(75, 1), self.bewegt(100, 2), self.bewegt(75, 3)          # gemeinsam, nur in der anderen Fassung, gemeinsam
            G, tg = np.concatenate(dub), np.arange(250) / 25
            V, tv = np.concatenate([dub[0], dub[2]]), np.arange(150) / 25 * r
            for off in (0.0, 0.3, -0.45):
                at = 3.0 * r + off
                t, a, b = LC.seam(V, tv, (G, tg), (G, tg), r, at, 3.0 + off / r + 0.05, 7.0 + off / r - 0.04, None)
                self.assertAlmostEqual(t, 3.0 * r, delta=0.03)
                self.assertAlmostEqual(a, 3.0, delta=0.03)
                self.assertAlmostEqual(b, 7.0, delta=0.03)
        self.assertIsNone(LC.seam(self.bewegt(150, 8), tv, (G, tg), (G, tg), r, 3.1, 3.0, 7.0, None))          # zeigt etwas ganz anderes: lieber nach dem Ton

    def test_nur_der_ton_ist_anders(self):
        """Läuft im Film der Originalton, das Bild ist aber dasselbe, steht die Szene nicht doppelt da"""
        dub = self.bewegt(75, 1), self.bewegt(50, 2), self.bewegt(75, 3)
        G, tg, own = np.concatenate(dub), np.arange(200) / 25, self.bewegt(50, 4)
        for ref, want in (([dub[0], dub[1], dub[2]], (0.0,)), ([dub[0], own, dub[2]], (3.0, 5.0, 3.0, 5.0))):
            V = np.concatenate(ref)
            t, u, a, b = LC.stretch(V, np.arange(200) / 25, (G, tg), (G, tg), 1.0, 3.1, 4.9, 3.1, 4.9, None)
            if len(want) == 1:
                self.assertAlmostEqual(b - a, u - t, delta=0.05)
                self.assertAlmostEqual(b - a, 0.0, delta=0.05)
            else:
                for x, y in zip((t, u, a, b), want):
                    self.assertAlmostEqual(x, y, delta=0.05)

    def test_gespiegelte_szene_ist_nicht_neu(self):
        """Zeigt die andere Fassung eine Szene spiegelverkehrt, die der Film schon hat, wird sie erkannt"""
        from dubsplice import video as VID
        r = np.random.default_rng(5)
        n, shots = 60 * VID.VFPS, []
        for _ in range(n // 50 + 1):
            big = np.kron(r.uniform(20, 235, (VID.H // 8 + 1, VID.W // 4 + 40)), np.ones((8, 8)))[:VID.H]
            shots += [big[:, 2 * k:2 * k + VID.W] for k in range(50)]
        E = np.stack(shots[:n]).astype(np.uint8)
        fp = lambda x: dict(frames=x, times=np.arange(n) / VID.VFPS)
        G = E.copy()
        G[500:750] = E[1000:1250, :, ::-1]                                          # 20 bis 30 s zeigt gespiegelt, was der Film bei 40 s hat
        vE, vG, vM = (VID.VideoTrack(fp(x), 0.0, 1.0) for x in (E, G, G[:, :, ::-1]))
        xs = [dict(at=20.0, u=500 / VID.VFPS, v=750 / VID.VFPS)]
        self.assertIsNone(LC.known([dict(xs[0])], vE, vG, n / VID.VFPS)[0]["known"])
        got = LC.known(xs, vE, vG, n / VID.VFPS, vM=vM)[0]
        self.assertAlmostEqual(got["known"], 1000 / VID.VFPS, delta=0.2)
        self.assertTrue(got["turned"])

    def test_anfang_einer_avi(self):
        """Den ersten Bildern einer AVI fehlen die Zeiten, wenn ffmpeg dorthin springt. Eine Szene ganz vorn kommt trotzdem vollständig, ebenso die Vorschau"""
        F, cuts = self.bilder()
        en, de = film(4)
        a = cuts[2]
        s = int(a / FPS * SR)
        self.datei("Film.mkv", F[a:], [de[s:150 * SR], en[s:150 * SR]])
        self.datei("alt.mkv", F, [de[:150 * SR]])
        ffmpeg("-i", self.path("alt.mkv"), "-map", "0:v", "-map", "0:a", "-c:v", "libx264", "-preset", "medium", "-crf", "14", "-c:a", "ac3", "-ac", "2", self.path("alt.avi"))
        A = a / FPS
        with open(self.path("Film.dubsplice.json"), "w", encoding="utf-8") as f:
            json.dump(dict(job=dict(en_path=self.path("alt.avi"), en_track=0, de_path=self.path("alt.avi"), de_track=0, adj_lang="de"), ratio=[1, 1], E_dur=150.0 - A, G_dur=150.0, segs=[dict(src="de", a=0.0, b=150.0 - A, d=A)]), f)
        r = LC.build(self.path("Film.dubsplice.json"), pick=[1])
        self.assertAlmostEqual(r["dur"], 150.0, delta=0.15)
        got, want = self.lesen(r["out"]), self.lesen(self.path("alt.mkv"))
        self.assertLess(np.abs(got[5:a - 5] - want[5:a - 5]).mean(), 12)
        with open(self.path("c.mp4"), "wb") as f:
            f.write(LC.clip(self.path("Film.dubsplice.json"), 0.0, A))
        self.assertAlmostEqual(ff.probe(self.path("c.mp4"))["video"][0]["duration"], A, delta=0.1)

    def test_wie_viel_verwendet(self):
        """Szenen mittendrin zählen einzeln, Anfang und Ende getrennt. Doppelt benutzter Ton zählt einmal"""
        de = lambda a, b, d: dict(src="de", a=a, b=b, d=d)
        r = CR.used(dict(G_dur=110.0, segs=[de(0, 40, 5.0), de(40, 60, 13.0), dict(src="en", a=60, b=70), de(70, 90, 13.0), de(90, 92, 5.0)]))
        self.assertEqual((r["scenes"], r["secs"], r["edges"]), (2, 18.0, 12.0))
        self.assertAlmostEqual(r["share"], 80 / 110, delta=0.001)
        self.assertEqual(CR.used(dict(G_dur=50.0, segs=[de(0, 50, 0.0)])), dict(share=1.0, scenes=0, secs=0, edges=0))
        self.assertIsNone(CR.used(dict(G_dur=50.0, segs=[dict(src="en", a=0, b=50)])))

    def test_als_projekt_fuers_schnittprogramm(self):
        """Beide Projekte legen jedes Stück an dieselbe Stelle wie die fertige Langfassung, holen es an der richtigen Stelle aus den Dateien und nennen keinen Ordner"""
        import xml.etree.ElementTree as ET
        from dubsplice import longproject as LP
        F, cuts = self.bilder()
        en, de = film(4)
        A, B = cuts[2] / FPS, cuts[4] / FPS                                 # diese Szene fehlt dem Film
        lang = np.concatenate([de[:150 * SR]])
        self.datei("alt.mkv", F, [lang])
        k = np.r_[0:cuts[2], cuts[4]:len(F)]
        s = np.concatenate([de[:int(A * SR)], de[int(B * SR):150 * SR]])
        self.datei("Film.mkv", F[k], [s, s])
        E = 150.0 - (B - A)
        with open(self.path("Film.dubsplice.json"), "w", encoding="utf-8") as f:
            json.dump(dict(job=dict(en_path="weg", en_track=0, de_path=self.path("alt.mkv"), de_track=0, adj_lang="de", ref_lang="en"), ratio=[1, 1], E_dur=E, G_dur=150.0,
                           segs=[dict(src="de", a=0.0, b=A, d=0.0), dict(src="de", a=A, b=E, d=B - A)]), f)
        r = LP.build(self.path("Film.dubsplice.json"))
        self.assertEqual(r["scenes"], 1)
        fps = Fraction(FPS)
        want = [(0, round(A * FPS), 0), (round(B * FPS), round(150 * FPS), round(A * FPS))], [(round(A * FPS), round(B * FPS), round(A * FPS))]
        x = ET.parse(os.path.join(r["folder"], "Projekt.xml")).getroot()
        got = [[tuple(int(c.find(k).text) for k in ("start", "end", "in")) for c in t.findall("clipitem")] for t in x.findall(".//video/track")]
        for a, b in zip(got, want):
            for c, d in zip(a, b):
                for u, w in zip(c, d):
                    self.assertAlmostEqual(u, w, delta=2)
        m = ET.parse(os.path.join(r["folder"], "Projekt.mlt")).getroot()
        for n, b in enumerate(want, 1):
            e = m.findall(f"./playlist[@id='playlist{n}']/entry")
            self.assertEqual(len(e), len(b))
            for q, (u, w, i) in zip(e, b):
                self.assertAlmostEqual(int(q.get("in")), i, delta=2)
                self.assertAlmostEqual(int(q.get("out")) - int(q.get("in")) + 1, w - u, delta=3)
        for f in ("Projekt.xml", "Projekt.mlt", "Liesmich.txt"):
            with open(os.path.join(r["folder"], f), encoding="utf-8") as g:
                self.assertNotIn(self.path("")[:-1], g.read())
        for f in ("Film.mp4", "Andere Fassung.mp4"):
            self.assertEqual(Fraction(ff.probe(os.path.join(r["folder"], f))["video"][0]["fps"]), fps)

    def test_dialog_unter_laerm_wird_nachgelesen(self):
        """Wo der erste Durchgang nichts fand, wird noch einmal gelesen. Unsicheres, Wiederholungen und typische Erfindungen bleiben draußen"""
        from types import SimpleNamespace as NS
        from dubsplice import transcript as TS
        asked = []
        seg = lambda a, b, t, p=-0.3, n=0.1, c=1.2: NS(start=a, end=b, text=t, avg_logprob=p, no_speech_prob=n, compression_ratio=c)

        class Modell:
            def transcribe(self, y, **k):
                asked.append((round(len(y) / 16000, 1), k["vad_filter"]))
                return [seg(0.5, 2.0, " Get him down!"), seg(2.1, 3.0, "Get him down!"), seg(3.0, 4.0, "Thank you."), seg(4.0, 5.0, "Mumble mumble", p=-1.1), seg(5.0, 6.0, "[Music]"), seg(6.0, 6.3, "one two three four five")], None
        laut = lambda a, b: np.full(int((b - a) * 16000), 0.1, np.float32)
        with mock.patch.object(TS.SP, "full_model", lambda *a: Modell()):
            got = TS.missed(laut, "en", [(100.0, 104.0, "schon da")], 100.0, 112.0)
            self.assertEqual([t for *_, t in got], ["Get him down!"])
            self.assertAlmostEqual(got[0][0], 104.2, delta=0.05)
            self.assertEqual(asked, [(8.6, False)])
            self.assertEqual(TS.missed(lambda a, b: laut(a, b) * 0, "en", [], 0.0, 20.0), [])              # Stille wird nicht gelesen
            self.assertEqual(TS.missed(laut, "en", [(0.0, 9.5, "x")], 0.0, 10.0), [])                      # keine Lücke

    def test_untertitel_anbieten(self):
        """Laufen Szenen im Original, werden Untertitel angeboten. Nicht bei Kleinigkeiten, gleich gesungenen Liedern oder wenn es sie schon gibt"""
        from dubsplice import gapsubs as GS
        F, _ = self.bilder()
        en, de = film(4)
        f = self.datei("Film.mkv", F, [de[:150 * SR], en[:150 * SR]])
        data = lambda *en_: dict(job=dict(adj_lang="de"), segs=[dict(src="de", a=0.0, b=40.0, d=0.0), *(dict(src="en", a=a, b=b) for a, b in en_), dict(src="de", a=100.0, b=150.0, d=0.0)])
        self.assertEqual(GS.wanted(data((40.0, 48.0), (60.0, 72.0)), f), dict(n=2, secs=20.0))
        self.assertIsNone(GS.wanted(data((40.0, 41.5), (60.0, 63.0)), f))
        self.assertIsNone(GS.wanted(dict(data((40.0, 48.0)), songs=[[39.0, 50.0]]), f))
        self.assertIsNone(GS.wanted(data((40.0, 48.0)), self.path("weg.mkv")))
        self.assertIsNone(GS.wanted(dict(job=dict(adj_lang="de"), segs=[dict(src="en", a=0.0, b=9.0), dict(src="de", a=9.0, b=150.0, d=0.0)]), f))          # nur das Logo
        with open(self.path("Film.de.forced.srt"), "w", encoding="utf-8") as g:
            g.write("1\n00:00:41,000 --> 00:00:43,000\nHallo\n")
        self.assertIsNone(GS.wanted(data((40.0, 48.0)), f))

    def test_kurzfassung_mit_auswahl(self):
        F, _ = self.bilder()
        en, de = film(4)
        self.datei("Film.mkv", F, [de[:150 * SR], en[:150 * SR]])
        with open(self.path("Film.dubsplice.json"), "w", encoding="utf-8") as f:
            json.dump(dict(job=dict(en_path="weg", en_track=0, de_path=self.path("Film.mkv"), de_track=0, adj_lang="de"), ratio=[1, 1], E_dur=150.0, G_dur=150.0,
                           segs=[dict(src="en", a=0.0, b=12.0), dict(src="de", a=12.0, b=60.0, d=0.0), dict(src="en", a=60.0, b=80.0), dict(src="de", a=80.0, b=150.0, d=0.0)]), f)
        xs = LC.short_list(self.path("Film.dubsplice.json"))
        self.assertEqual([(x["id"], x["edge"], x["secs"], x["on"]) for x in xs], [(1, "head", 12.0, True), (2, "", 20.0, True)])
        r = LC.shorten(self.path("Film.dubsplice.json"), pick=[2])
        self.assertEqual(r["cut"], 1)
        self.assertAlmostEqual(r["dur"], 130.0, delta=1.5)
        self.assertGreater(len(LC.clip(self.path("Film.dubsplice.json"), xs[1]["a"], xs[1]["b"], film=True)), 5000)
        # Von Hand nachgestellt: Der Film läuft 10 Bilder länger und setzt 5 früher wieder ein. Die Feineinstellung zeigt genau diesen Übergang
        project = self.path("Film.dubsplice.json")
        self.assertAlmostEqual(LC.shorten(project, pick=[2], trim={2: [10, -5]})["dur"], r["dur"] + 15 / FPS, delta=1.1 / FPS)
        a, b = LC.seam_look(project, 2, brief=True), LC.seam_look(project, 2, by=(25, 0), brief=True)
        self.assertTrue(a["before"] and a["after"])
        self.assertNotEqual(a["before"], b["before"])
        self.assertEqual(a["after"], b["after"])
        self.assertIsNone(LC.seam_look(project, 1, brief=True)["before"])                  # ganz am Anfang gibt es kein Davor
        self.assertGreater(len(LC.seam_clip(project, 2, by=(3, 0), brief=True)), 5000)
        with self.assertRaisesRegex(ValueError, "nichts zum Weglassen"):
            LC.shorten(project, pick=[2], trim={2: [10000, 0]})
        before = sorted(os.listdir(self.path("")))
        for args, code, words in ((["--list"], 0, "2  bei 0:01:00, 20 s"), (["--pick", "7"], 1, "gibt es nicht: 7"), (["--pick"], 2, "--short-cut")):
            with contextlib.redirect_stdout(io.StringIO()) as said:
                self.assertEqual(cli.other_cut("--short-cut", [project, *args]), code)
            self.assertIn(words, said.getvalue())
        self.assertEqual(sorted(os.listdir(self.path(""))), before)

    def test_nichts_einzusetzen(self):
        F, _ = self.bilder()
        en, de = film(4)
        self.datei("Film.mkv", F, [de[:150 * SR], en[:150 * SR]])
        with open(self.path("Film.dubsplice.json"), "w", encoding="utf-8") as f:
            json.dump(dict(job=dict(en_path="weg", en_track=0, de_path=self.path("Film.mkv"), de_track=0, adj_lang="de"), ratio=[1, 1], E_dur=150.0, G_dur=150.0, segs=[dict(src="de", a=0.0, b=150.0, d=0.0)]), f)
        with self.assertRaisesRegex(ValueError, "keine zusätzlichen Szenen"):
            LC.build(self.path("Film.dubsplice.json"))
        os.remove(self.path("Film.mkv"))
        with self.assertRaisesRegex(ValueError, "liegt nicht mehr dort"):
            LC.build(self.path("Film.dubsplice.json"))


if __name__ == "__main__":
    main()
