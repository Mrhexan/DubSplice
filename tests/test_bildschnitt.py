"""Bild nach dem Schnitt der Synchronfassung, beide Fassungen nebeneinander."""
import json
import os
import subprocess
from unittest import main, mock

import numpy as np
from hilfe import Fall, ffmpeg, film, SR, write
from dubsplice import ff, recut as RC, webapp as WA

FPS = 25


def szene(rng, n, w=160, h=120):
    """Eine Einstellung: eigene Kulisse, darin bewegt sich etwas auf eigener Bahn"""
    back = np.kron(rng.integers(40, 170, (6, 8)).astype(float), np.ones((20, 20)))
    x, y, v = rng.uniform(20, 100), rng.uniform(20, 80), rng.uniform(-1.5, 1.5, 2)
    out = []
    for k in range(n):
        f = back.copy()
        a, b = int(np.clip(x + v[0] * k + 12 * np.sin(k / 9), 0, w - 24)), int(np.clip(y + v[1] * k + 9 * np.cos(k / 7), 0, h - 24))
        f[b:b + 24, a:a + 24] = 235
        out.append(f.astype(np.uint8))
    return np.stack(out)


class Bildschnitt(Fall):
    def datei(self, name, frames, sounds, fps):
        wavs = [write(self.path(f"{name}{k}.flac"), s) for k, s in enumerate(sounds)]
        ffmpeg("-f", "rawvideo", "-pix_fmt", "gray", "-s", f"{frames.shape[2]}x{frames.shape[1]}", "-r", fps, "-i", "pipe:0", *sum((["-i", w] for w in wavs), []), "-map", "0:v", *sum((["-map", f"{k + 1}:a"] for k in range(len(wavs))), []),
               "-c:v", "libx264", "-preset", "ultrafast", "-crf", "12", "-pix_fmt", "yuv420p", "-c:a", "flac", self.path(name), data=frames.tobytes())
        return self.path(name)

    def aufbau(self):
        """Referenz: Szenen 0..19 mit 23,976 Bildern. Synchronfassung (25 Bilder, blasser, mit schwarzem Rand): ohne 4 und 5, mit zwei eigenen Szenen, zwei vertauscht."""
        rng = np.random.default_rng(3)
        S = [szene(rng, int(rng.integers(60, 120))) for _ in range(22)]
        order = [0, 1, 2, 3, 20, 6, 7, 9, 8, 10, 11, 12, 21, 13, 14, 15, 16, 17, 18, 19]
        E, at = np.concatenate(S[:20]), np.cumsum([0] + [len(x) for x in S[:20]])
        want = np.concatenate([np.arange(len(S[k])) + at[k] if k < 20 else np.full(len(S[k]), -1) for k in order])
        G = np.concatenate([S[k] for k in order])
        rand = np.full((len(G), 144, 200), 0, np.uint8)
        rand[:, 12:132, 20:180] = (G * 0.7 + 30).astype(np.uint8)
        en, de = film(2)
        r = 1001 / 960
        e = self.datei("Film.mkv", E, [de[:int(len(E) * 1001 / 24000 * SR)], en[:int(len(E) * 1001 / 24000 * SR)]], "24000/1001")
        g = self.datei("alt.mkv", rand, [de[:int(len(G) / 25 * SR)]], "25")
        segs, pos = [], 0
        for k in order[:4]:                                     # der Ton weiß nur vom Anfang, wo es liegt
            segs.append(dict(src="de", a=pos * 1001 / 24000, b=(pos + len(S[k])) * 1001 / 24000, d=0.0))
            pos += len(S[k])
        segs.append(dict(src="en", a=segs[-1]["b"], b=len(E) * 1001 / 24000))
        for i, k in enumerate(order):                           # und von zwei Szenen weiter hinten
            if k in (13, 17):
                a = at[k] * 1001 / 24000
                segs.append(dict(src="de", a=a, b=a + len(S[k]) * 1001 / 24000, d=(sum(len(S[q]) for q in order[:i]) - at[k]) * 1001 / 24000))
        with open(self.path("Film.dubsplice.json"), "w", encoding="utf-8") as f:
            json.dump(dict(job=dict(en_path="weg", en_track=0, de_path=g, de_track=0, adj_lang="de"), ratio=[1001, 960], E_dur=len(E) * 1001 / 24000, G_dur=len(G) / 25 * r, segs=segs), f)
        return self.path("Film.dubsplice.json"), E, G, want, g

    def test_bild_fuer_bild(self):
        """Jede Szene kommt aus der Referenz, auf das Bild genau, auch umgestellte. Eigene Szenen bleiben, der Ton ist unverändert."""
        p, E, G, want, g = self.aufbau()
        x = RC.build(p)
        own = want < 0
        self.assertEqual(x["n"], len(G))
        self.assertAlmostEqual(x["share"], 1 - own.mean(), delta=0.02)
        got = np.full(len(G), -1)
        for a, b, o, _ in x["line"]:
            if o is not None:
                got[a:b] = np.arange(a, b) + o
        self.assertGreater(float(((got == want) | (own & (got < 0))).mean()), 0.97)
        self.assertIn("% des Bildes kommen aus der Referenz", RC.told(x))
        r = subprocess.run([ff.FFMPEG, "-v", "error", "-i", x["out"], "-map", "0:v", "-vf", "scale=40:30:flags=area,format=gray", "-f", "rawvideo", "-"], capture_output=True, check=True)
        X = np.frombuffer(r.stdout, np.uint8).reshape(-1, 1200).astype(float)
        self.assertEqual(len(X), len(G))
        soll = E[np.clip(want, 0, None)].reshape(len(G), 30, 4, 40, 4).mean((2, 4)).reshape(len(G), -1)
        d = abs(X - soll).mean(1)[~own]
        self.assertLess(float(np.percentile(d, 97)), 6)         # Helligkeit und Ausschnitt der Referenz, nicht die blasse Kopie mit Rand
        md5 = lambda f, k: subprocess.run([ff.FFMPEG, "-v", "error", "-i", f, "-map", f"0:a:{k}", "-c", "copy", "-f", "md5", "-"], capture_output=True, check=True).stdout
        self.assertEqual(md5(x["out"], 0), md5(g, 0))
        self.assertEqual([n for n in os.listdir(self.dir) if n.startswith("_schnitt_")], [])

        y = RC.plan(p, RC.spans(["0:00-0:06"]))                 # Vorspann behalten: ohne neue Analyse
        self.assertEqual(y["line"][0][:3], [0, 150, None])
        self.assertIn("So liefe", RC.told(y))
        z = RC.build(p, self.path("vorspann.mkv"), RC.spans(["0:00-0:06"]))        # dort das ganze Bild der Synchronfassung, ohne ihren schwarzen Rand
        r = subprocess.run([ff.FFMPEG, "-v", "error", "-ss", "3", "-i", z["out"], "-frames:v", "1", "-vf", "scale=40:30:flags=area,format=gray", "-f", "rawvideo", "-"], capture_output=True, check=True)
        a, b = np.frombuffer(r.stdout, np.uint8).reshape(30, 40).astype(float), G[75].reshape(30, 4, 40, 4).mean((1, 3))
        self.assertGreater(float(np.corrcoef(a.ravel(), b.ravel())[0, 1]), 0.94)

        e = dict(output=self.path("Film.mkv"), project=p, has_project=True, there=True, dur=50, id="x")
        with mock.patch.object(WA, "_past", return_value=e):    # beide nebeneinander, Ton links und rechts gleichzeitig
            with open(self.path("paar.mp4"), "wb") as f:
                f.write(WA._history_clip(dict(id="x", t="6", which="pair")))
        i = ff.probe(self.path("paar.mp4"))
        self.assertEqual((i["video"][0]["width"], i["audio"][0]["channels"]), (1280, 2))
        self.assertAlmostEqual(i["duration"], 10, delta=0.3)

    def test_anderer_film(self):
        """Zeigen beide etwas anderes, wird nichts geschrieben."""
        p, *_ = self.aufbau()
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
        rng = np.random.default_rng(77)
        G = np.concatenate([szene(rng, 100) for _ in range(16)])
        d["job"]["de_path"] = self.datei("anders.mkv", G, [film(5)[0][:int(len(G) / 25 * SR)]], "25")
        with open(self.path("Fremd.dubsplice.json"), "w", encoding="utf-8") as f:
            json.dump(d, f)
        os.link(self.path("Film.mkv"), self.path("Fremd.mkv"))
        self.assertRaises(ValueError, RC.build, self.path("Fremd.dubsplice.json"))
        self.assertEqual([n for n in os.listdir(self.dir) if "Schnitt der" in n or n.startswith("_schnitt_")], [])

    def test_ablauf(self):
        """Kurzes Aufblitzen fällt weg, kleine Lücken überbrückt ein stehendes Bild, Knappes zählt nur im Zusammenhang."""
        s = lambda a, b, o, q=0.9, m=0.9: [a, b, o, q, m]
        self.assertEqual(RC.decide([s(0, 100, None), s(100, 106, 50), s(106, 200, None)]), [[0, 200, None, 0]])
        self.assertEqual(RC.decide([s(0, 100, 5), s(100, 104, None), s(104, 200, 90)]), [[0, 104, 5, 4], [104, 200, 90, 0]])
        self.assertEqual(RC.decide([s(0, 100, 5), s(100, 150, 6, 0.55, 0.0)]), [[0, 100, 5, 0], [100, 150, 6, 0]])
        self.assertEqual(RC.decide([s(0, 100, 5), s(100, 150, 900, 0.55, 0.0)]), [[0, 100, 5, 0], [100, 150, None, 0]])
        self.assertEqual(RC.decide([s(0, 100, 5)], [(20, 40)]), [[0, 20, 5, 0], [20, 40, None, 0], [40, 100, 5, 0]])
        self.assertEqual(RC.decide([s(0, 100, None)], [(20, 40)]), [[0, 20, None, 0], [20, 40, None, 0], [40, 100, None, 0]])
        self.assertRaises(ValueError, RC.spans, ["5-3"])


if __name__ == "__main__":
    main()
