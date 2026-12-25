"""Lange Fassung: Szenen aus der anderen Fassung samt Bild und Ton einsetzen."""
import json
import os
import subprocess
from unittest import main

import numpy as np
from hilfe import Fall, ffmpeg, film, SR, write
from dubsync import ff, longcut as LC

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
        with open(self.path("Film.dubsync.json"), "w", encoding="utf-8") as f:
            json.dump(dict(job=dict(en_path="weg", en_track=0, de_path=adj, de_track=0, adj_lang="de"), ratio=[1, 1], E_dur=dur, G_dur=150.0, segs=segs), f)
        r = LC.build(self.path("Film.dubsync.json"))
        self.assertEqual((r["scenes"], [round(w["at"], 1) for w in r["where"]]), (2, [round(t[0], 1), round(t[2], 1)]))
        self.assertIn("2 Szenen eingesetzt", LC.told(r))

        b = LC.build(self.path("Film.dubsync.json"), around=1.0)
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

    def test_nichts_einzusetzen(self):
        F, _ = self.bilder()
        en, de = film(4)
        self.datei("Film.mkv", F, [de[:150 * SR], en[:150 * SR]])
        with open(self.path("Film.dubsync.json"), "w", encoding="utf-8") as f:
            json.dump(dict(job=dict(en_path="weg", en_track=0, de_path=self.path("Film.mkv"), de_track=0, adj_lang="de"), ratio=[1, 1], E_dur=150.0, G_dur=150.0, segs=[dict(src="de", a=0.0, b=150.0, d=0.0)]), f)
        with self.assertRaisesRegex(ValueError, "keine zusätzlichen Szenen"):
            LC.build(self.path("Film.dubsync.json"))
        os.remove(self.path("Film.mkv"))
        with self.assertRaisesRegex(ValueError, "liegt nicht mehr dort"):
            LC.build(self.path("Film.dubsync.json"))


if __name__ == "__main__":
    main()
