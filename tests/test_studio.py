"""Paket fürs Tonstudio: Stücke auf den Abtastwert an ihrem Platz, Projekte lesbar und ohne Pfade."""
import json
import os
import re
import unittest
import zipfile
import xml.etree.ElementTree as ET

import numpy as np

from hilfe import Fall, ffmpeg
from dubsplice import ff, studio as SD


class Studio(Fall):
    def test_spuren_mit_ueberstand(self):
        """Nahtlose Stücke mit gleichem Versatz werden eines, Nachbarn einer Spur überschneiden sich nie"""
        s = [dict(src="de", a=0, b=5, d=1.0), dict(src="de", a=5, b=9, d=1.0), dict(src="de", a=9, b=9.5, d=1.2), dict(src="en", a=9.5, b=12, gain=2.0), dict(src="de", a=12, b=20, d=0.5), dict(src="en", a=20, b=21, alt=True)]
        de, en, alt = SD.clips(s)
        self.assertEqual((de[0], len(de), en, alt), ([0, 9, 1.0], 3, [[9.5, 12, 2.0]], [[20, 21]]))
        for lane in SD.lanes(de, 21.0):
            for c, n in zip(lane, lane[1:]):
                self.assertLessEqual(c["hi"], n["lo"])
            for c in lane:
                self.assertTrue(0 <= c["lo"] <= c["a"] < c["b"] <= c["hi"] <= 21)

    def test_paket(self):
        """Ein ganzes Paket: beide Synchronspuren enthalten die Quelle genau dort, wo sie hingehört, alle Dateien sind gleich lang, und nichts verrät den Ordner"""
        r = np.random.default_rng(3)
        x = (r.normal(size=(48000 * 12, 1)) * 0.1).astype(np.float32)
        en, de = self.path("en.mkv"), self.path("de.wav")
        for p, y in ((self.path("en.f32"), x), (self.path("de.f32"), np.concatenate([np.zeros((4801, 1), np.float32), x]))):
            y.tofile(p)
        ffmpeg("-f", "lavfi", "-i", "color=s=64x64:r=25:d=12", "-f", "f32le", "-ar", "48000", "-ac", "1", "-i", self.path("en.f32"), "-c:v", "libx264", "-c:a", "flac", en)
        ffmpeg("-f", "f32le", "-ar", "48000", "-ac", "1", "-i", self.path("de.f32"), "-c:a", "pcm_f32le", de)
        d = 4801 / 48000
        segs = [dict(src="de", a=0.0, b=3.013, d=d), dict(src="en", a=3.013, b=5.0, gain=6.0), dict(src="de", a=5.0, b=8.0, d=d), dict(src="de", a=8.0, b=12.0, d=d + 0.1)]
        pj = self.path("Film (1990).dubsplice.json")
        with open(pj, "w") as f:
            json.dump(dict(job=dict(en_path=en, de_path=de, en_track=0, de_track=0, ref_lang="en", adj_lang="de"), ratio=[1, 1], E_dur=12.0, G_dur=12.1, segs=segs), f)
        got = SD.build(pj, "", self.path(""), [dict(level=1, title="Hier <hören>", cause="", advice="", places=[[6.0, 7.0]])], [dict(t=7.5, note="Tür")])
        files = sorted(os.listdir(got["folder"]))
        self.assertEqual(files, ["Bild.mp4", "Liesmich.txt", "Marker.csv", "Original Englisch.wav", "Projekt 1 Spur.mlt", "Projekt.dawproject", "Projekt.edl", "Projekt.mlt", "Projekt.rpp", "Projekt.xml", "Prüfliste.html", "Readme.txt", "Synchron Deutsch A.wav", "Synchron Deutsch B.wav"])
        wav = {k: ff.read_all_mono(os.path.join(got["folder"], f"Synchron Deutsch {k}.wav"), 0, 48000) for k in "AB"}
        self.assertEqual({len(w) for w in wav.values()}, {576000})
        for k, a, b, shift in (("A", 0, 3.0, 0), ("B", 5.0, 8.0, 0), ("A", 8.1, 11.8, 4800)):
            i, j = int(a * 48000), int(b * 48000)
            self.assertLess(np.abs(wav[k][i:j] - x[i + shift:j + shift, 0]).max(), 1e-4, (k, a))
        texts = {}
        for n in files:
            if n.endswith((".rpp", ".xml", ".csv", ".txt")):
                with open(os.path.join(got["folder"], n), encoding="utf-8") as f:
                    texts[n] = f.read()
        self.assertIn("The whole original audio", texts["Readme.txt"])
        for t in texts.values():
            self.assertNotIn(os.path.dirname(pj), t)
        root = ET.fromstring(texts["Projekt.xml"])
        clips = root.findall(".//audio/track/clipitem")
        self.assertTrue(all(c.find("start").text == c.find("in").text for c in clips))
        self.assertEqual(len(root.findall(".//sequence/marker")), 3)
        self.assertIn("1/1 Hier <hören>", [m.find("name").text for m in root.findall(".//sequence/marker")])
        self.assertAlmostEqual(float(root.find(".//parameter/value").text), 1.9953, places=3)
        with open(os.path.join(got["folder"], "Projekt.edl"), encoding="utf-8") as f:
            rows = [r.split() for r in f.read().splitlines() if re.match(r"\s+\d+\s+\d+\s+\d+\s", r)]
        self.assertEqual(len(rows), 5)                          # drei Stücke, ein Original-Einsatz, das ganze Original
        self.assertTrue(all(r[2] == r[4] and r[3] == r[5] for r in rows))
        self.assertIn(["240000", "384000"], [r[2:4] for r in rows])
        # Shotcut: jeder Clip steht in der Datei dort, wo er auf der Zeitleiste steht
        mlt = ET.parse(os.path.join(got["folder"], "Projekt.mlt")).getroot()
        self.assertEqual({c.find("property[@name='resource']").text for c in mlt.findall("chain")}, {n for n in files if n.endswith((".wav", ".mp4"))})
        for pl in mlt.findall("playlist"):
            at = 0
            for x in pl:
                if x.tag == "blank":
                    at += int(x.get("length"))
                elif x.tag == "entry":
                    self.assertEqual(int(x.get("in")), at)
                    at = int(x.get("out")) + 1
        self.assertEqual([t.get("hide") for t in mlt.findall("tractor/track")][-1], "both")       # das ganze Original ist stumm
        # Dasselbe mit nur einer Tonspur: alle Stücke lückenlos hintereinander, jedes aus seiner eigenen Datei
        one = ET.parse(os.path.join(got["folder"], "Projekt 1 Spur.mlt")).getroot()
        tracks, src = one.findall("tractor/track"), {c.get("id"): c.find("property[@name='resource']").text for c in one.findall("chain")}
        self.assertEqual(len(tracks), 3)                        # Hintergrund, Bild und die eine Tonspur
        row = one.find(f"playlist[@id='{tracks[-1].get('producer')}']")
        self.assertEqual([(src[x.get("producer")], int(x.get("in")), int(x.get("out")) + 1) for x in row.findall("entry")],
                         [("Synchron Deutsch A.wav", 0, 75), ("Original Englisch.wav", 75, 125), ("Synchron Deutsch B.wav", 125, 200), ("Synchron Deutsch A.wav", 200, 300)])
        self.assertIsNone(row.find("blank"))
        self.assertEqual((tracks[-1].get("hide"), SD.one_track([])), ("video", []))
        # Nuendo und Cubase: dieselben Clips in Sekunden, die Dateien liegen daneben
        with zipfile.ZipFile(os.path.join(got["folder"], "Projekt.dawproject")) as z:
            self.assertEqual(sorted(z.namelist()), ["metadata.xml", "project.xml"])
            daw = ET.fromstring(z.read("project.xml"))
        clips = daw.findall(".//Clip")
        self.assertEqual(len(clips), 5)
        self.assertTrue(all(c.get("time") == c.get("playStart") for c in clips))
        self.assertTrue(all(os.path.isfile(os.path.join(got["folder"], f.get("path"))) and f.get("external") == "true" for f in daw.findall(".//File")))
        ids = {e.get("id") for e in daw.iter()}
        self.assertLessEqual({e.get("track") for e in daw.iter("Lanes") if e.get("track")} | {e.get("parameter") for e in daw.iter("Target")} | {e.get("destination") for e in daw.iter("Channel") if e.get("destination")}, ids)
        self.assertAlmostEqual(float(daw.find(".//RealPoint").get("value")), 1.9953, places=3)
        rpp = texts["Projekt.rpp"]
        self.assertEqual(len(re.findall(r"^\s*<", rpp, re.M)), len(re.findall(r"^\s*>$", rpp, re.M)))

    def test_zwei_befunde_an_derselben_stelle(self):
        """Damit brach das Paket fürs Tonstudio ab: '<' not supported between instances of 'dict' and 'dict'"""
        f = lambda t: dict(title=t, level=2, places=[[12.0, 15.0]], cause="", advice="")
        self.assertEqual([m["name"][4:] for m in SD.checklist([f("Eins"), f("Zwei")])], ["Zuerst ansehen: Eins", "Zuerst ansehen: Zwei"])
        self.assertEqual(SD.checklist(None), [])

    def test_pruefliste(self):
        """Offene Befunde nummeriert nach Zeit, Dringendes rot, Abgehaktes fehlt, der Hinweis kommt mit"""
        f = lambda title, level, at, **k: dict(level=level, title=title, cause="", advice="", places=[[at, at + 2]], **k)
        m = SD.checklist([dict(f("Spät", 1, 50), advice="Hinhören."), f("Früh", 2, 10, state="later"), f("Passt", 1, 20, state="wrong"), f("Fertig", 2, 30, state="done"), f("Nur so", 0, 5)], [dict(t=40, note="Tür")], [[60, 70, 0.0], [80, 80.5, 0.0]], shift=1.0)
        self.assertEqual([(x["a"], x["name"]) for x in m], [(11, "1/2 Zuerst ansehen: Früh"), (41, "Lesezeichen: Tür"), (51, "2/2 Spät"), (60, "Nicht synchronisiert, 10 s")])
        self.assertEqual((m[0]["color"], m[2]["color"], m[2]["note"], m[2]["b"]), (SD.RED, SD.YELLOW, "Hinhören.", 53))
        for t in (SD.xmeml("x", 25, 90, [], m, (64, 64)), SD.shotcut("x", 25, 90, [], m, (64, 64)), SD.dawproject("x", [dict(name="Bild", file="Bild.mp4", ch=2, on=True, secs=90.0, clips=[(0.0, 90.0, 0.0, "Bild")])], m)[0]):
            ET.fromstring(t.encode())
            self.assertIn("1/2 Zuerst ansehen: Früh", t)

    def test_ohne_quelle(self):
        pj = self.path("x.dubsplice.json")
        with open(pj, "w") as f:
            json.dump(dict(job=dict(en_path="/fehlt.mkv", de_path="/fehlt.avi")), f)
        with self.assertRaises(SD.StudioError):
            SD.build(pj)


if __name__ == "__main__":
    unittest.main()
