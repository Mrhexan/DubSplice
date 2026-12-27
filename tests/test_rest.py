"""Leiern glätten, Gewohnheiten, englischer Bericht, Datei von innen, Blindtest, Ereignisse."""
import ast
import json
import os
import re
import subprocess
import sys
from unittest import main, mock

import numpy as np
from hilfe import ROOT, SR, Fall, ffmpeg, film, movie, write
from dubsplice import compare as CP, english as EN, ff, flutter as FL, packets as PK, store as ST


class EigenerDub(Fall):
    def test_nur_abweichungen(self):
        """Eigener Dub gegen den Vorschlag: nur die Stelle, an der er abweicht, ohne Urteil. Stimmen beide überein, steht nichts da"""
        _, de = film(9)
        other = de.copy()
        i, j, k = 60 * SR, 80 * SR, int(0.2 * SR)
        other[i:j] = de[i - k:j - k]                                    # hier liegt der Vorschlag 200 ms später
        a, b = movie(self.path("meiner.mkv"), de, 9), movie(self.path("vorschlag.mkv"), other, 9)
        r = CP.compare(a, b, out=self.path("v"), own=True)
        self.assertEqual((r["better"], {x["better"] for x in r["rows"]}, r["tracks"]), ("", {""}, (0, 0)))
        self.assertTrue(r["rows"] and all(50 <= x["a"] and x["b"] <= 90 for x in r["rows"]), r["rows"])
        self.assertTrue(any("ms später" in x["why"] for x in r["rows"]), r["rows"])
        self.assertIn("deinem Dub (A)", r["summary"])
        self.assertNotIn("besser", r["summary"])
        same = CP.compare(a, movie(self.path("gleich.mkv"), de, 9), out=self.path("w"), own=True)
        self.assertEqual((same["rows"], "stimmen überein" in same["summary"]), ([], True))


class Leiern(Fall):
    def movie(self, amp):
        """Synchronfassung, die gegen das Original um amp Sekunden hin und her wandert (0,7-mal je Sekunde)"""
        en, de = film(5)
        t = np.arange(len(de)) / SR
        de = np.interp(t + amp * np.sin(2 * np.pi * 0.7 * t), t, de).astype(np.float32)
        a, b = write(self.path("d.flac"), de), write(self.path("o.flac"), en)
        ffmpeg("-i", a, "-i", b, "-map", "0", "-map", "1", "-c", "copy", "-metadata:s:a:0", "language=ger", "-metadata:s:a:0", "title=Deutsch", "-metadata:s:a:1", "language=eng", self.path("Film.mka"))
        return self.path("Film.mka")

    def test_ruhiger_ton_bleibt(self):
        r = FL.steady(self.movie(0.0))
        self.assertIsNone(r["out"])
        self.assertIn("läuft ruhig", FL.told(r))

    def test_glaetten(self):
        r = FL.steady(self.movie(0.0006), out=self.path("ruhig.mka"))
        self.assertGreater(r["before"], 0.0004)
        self.assertLess(r["after"], 0.55 * r["before"])
        i = ff.probe(r["out"])
        self.assertEqual([(a["lang"], a["title"]) for a in i["audio"]], [("ger", "Deutsch"), ("eng", "")])
        D, O = (ff.read_all_mono(r["out"], k, 8000) for k in (0, 1))
        self.assertAlmostEqual(len(D) / 8000, len(O) / 8000, delta=0.05)
        whole = FL.measure(D, O)
        self.assertLess(abs(float(np.median(whole[1][whole[2] > 0.6]))), 0.001)                       # im Ganzen verschiebt sich nichts

    def test_ohne_original(self):
        with self.assertRaises(ValueError):
            FL.steady(write(self.path("x.flac"), np.zeros(SR)))


class Gewohnheit(Fall):
    def test_erst_wenn_es_oft_genug_gleich_war(self):
        with mock.patch.dict(os.environ, APPDATA=self.dir):
            check = dict(id=3, kind="head", choice="de")
            for k in range(4):
                ST.learn_answers([["c3", dict(kind="check")], [f"s{k}", dict(kind="ok", title="Am Schnitt wird gesprochen")]], [check])
            self.assertIsNone(ST.habit("check:head"))
            ST.learn_answers([["c3", dict(kind="check")], ["s9", dict(kind="ok", title="Am Schnitt wird gesprochen")]], [check])
            self.assertEqual(ST.habit("check:head"), ("de", 5, 5))
            self.assertEqual(ST.habit("stelle:Am Schnitt wird gesprochen"), ("ok", 5, 5))
            for _ in range(2):                                           # wird es uneinheitlich, gilt es nicht mehr
                ST.learn_answers([["c3", dict(kind="check")]], [dict(check, choice="en")])
            self.assertIsNone(ST.habit("check:head"))
            with open(ST._file("gewohnheiten.json") if hasattr(ST, "_file") else os.path.join(self.dir, "DubSplice", "gewohnheiten.json"), encoding="utf-8") as f:
                self.assertNotIn("s9", f.read())


class Englisch(Fall):
    def test_muster(self):
        for de, en in (("An 6 Stellen fehlen Stimmen", "Missing voices in 6 places"), ("An einer Stelle fehlen Stimmen", "Missing voices in 1 place"),
                       ("Die ganze Spur liegt 120 ms zu spät", "The whole track is 120 ms late"), ("An 2 Stellen liegt der Ton leicht daneben, bis zu 90 ms", "Audio slightly out of sync in 2 places, up to 90 ms"),
                       ("Klang nur bis 8,5 kHz", "Treble ends at 8.5 kHz"), ("Stimmen nur bis 4,9 kHz, Musik und Geräusche bis 17,3 kHz", "Voices only up to 4.9 kHz, music and effects up to 17.3 kHz"), ("An 3 Stellen wird Englisch und Russisch gesprochen", "English and Russian is spoken in 3 places"),
                       ("Untertitel 2 (Deutsch): 12 Untertitel überlappen sich", "Subtitles 2 (German): 12 subtitles overlap"), ("Eine Stelle ist übersteuert", "Clipping in 1 place"),
                       ("Ein deutlicher Knackser", "1 loud click"), ("Klötzchen im Bild in diesem Film", "Compression blocks in this film"), ("3 deutliche Knackser", "3 loud clicks"), ("3 Mal wechselt der Ton zwischen Mono und Stereo", "Switches between mono and stereo 3 times"),
                       ("Eine Stelle ist bis zu 12 dB lauter als der übrige Film", "1 place up to 12 dB louder than the rest of the film")):
            self.assertEqual(EN.title(de), en)
        self.assertIsNone(EN.title("Etwas ganz Neues"))

    def test_jeder_befund_hat_ein_muster(self):
        """Die festen Wörter aller Befundtitel im Programm müssen in den Mustern vorkommen."""
        have = re.sub(r"\\|\(\?:|[()?|]", "", " ".join(p for p, _ in EN.RULES)).lower()
        known = lambda w: w.lower() in have
        lost = []
        for name in ("doctor", "picture", "trackrules", "subcheck", "quality"):
            with open(os.path.join(ROOT, "dubsplice", name + ".py"), encoding="utf-8") as f:
                tree = ast.parse(f.read())
            for n in ast.walk(tree):
                if not isinstance(n, ast.Call):
                    continue
                at = getattr(n.func, "id", getattr(n.func, "attr", ""))
                pick = [k.value for k in n.keywords if k.arg == "title"]
                if at == "add" and len(n.args) > 3:
                    pick.append(n.args[3] if name == "doctor" else n.args[1])
                if name == "quality" and at == "append" and n.args and isinstance(n.args[0], ast.Tuple) and len(n.args[0].elts) == 3:
                    pick.append(n.args[0].elts[1])
                for x in pick:
                    for c in ast.walk(x):
                        if isinstance(c, ast.Constant) and isinstance(c.value, str):
                            lost += [(name, c.value) for w in re.findall(r"[A-Za-zÄÖÜäöüß]{5,}", c.value) if not known(w)]
        fine = {"ohne Sprache", "ratio", "title", "bitrate", "sides"}                 # Schlüssel, keine Texte
        self.assertEqual([x for x in lost if x[1] not in fine], [])

    def test_ganzer_bericht(self):
        r = dict(name="F.mkv", total=92, grade="sehr gut", dub_name="Deutsch", orig_name="Englisch", notes=[], parts=[dict(name="Klang", points=91, text="x"), dict(name="Übergänge", points=None, text="")],
                 items=[dict(level=1, title="An 2 Stellen fehlen Stimmen", places=[[5, 9], [60, 61]], cause="", advice="")])
        t = "\n".join(EN.lines(r))
        self.assertIn("F.mkv: 92/100 (very good), checked: German, original: English", t)
        self.assertIn("Missing voices in 2 places (at 0:00:05", t)


class VonInnen(Fall):
    def test_datenrate_und_bilddauer(self):
        ffmpeg("-f", "lavfi", "-i", "testsrc2=s=320x240:r=25:d=40", "-f", "lavfi", "-i", "sine=d=40", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "ac3", self.path("a.mkv"))
        r = PK.read(self.path("a.mkv"))
        self.assertEqual(len(r["video"]["rates"]), 4)
        self.assertFalse(r["video"]["variable"])
        self.assertTrue(0 < r["overhead"] < 0.05)
        self.assertAlmostEqual(sum(s["bytes"] for s in r["streams"]), r["size"] * (1 - r["overhead"]), delta=10)
        self.assertIn("gleich lang (40 ms)", " ".join(PK.told(r)))
        ffmpeg("-i", self.path("a.mkv"), "-vf", "select='lt(t,20)+not(mod(n,3))'", "-fps_mode", "vfr", "-c:v", "libx264", "-preset", "ultrafast", self.path("b.mkv"))
        r = PK.read(self.path("b.mkv"))
        self.assertTrue(r["video"]["variable"])
        self.assertIn("Bilddauer wechselt", " ".join(PK.told(r)))


class Kleines(Fall):
    def test_blindtest_im_vergleich(self):
        s = [dict(a=5.0, wavA="01_A.wav", wavB="01_B.wav"), dict(a=65.0, wavA="02_A.wav", wavB="02_B.wav")]
        t = CP._blind(s)
        self.assertIn('["02_A.wav", "02_B.wav", "0:01:05"]', t)
        self.assertEqual(CP._blind(s[:1]), "")

    def test_ereignisse_als_json(self):
        en, de = film(3)
        a, b = movie(self.path("a.mkv"), en, 3), movie(self.path("b.mkv"), de, 3)
        r = subprocess.run([sys.executable, "-m", "dubsplice", "--en", a, "--de", b, "--out", self.path("o"), "--out-name", "F", "--no-mkv", "--not-tv", "--no-grade", "--no-dialog-check", "--no-speech", "--no-previews", "--events"], cwd=ROOT,
                           capture_output=True, text=True, encoding="utf-8", env=dict(os.environ, APPDATA=self.dir, PYTHONIOENCODING="utf-8"))
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        es = [json.loads(x) for x in r.stdout.splitlines()]
        self.assertEqual({e["event"] for e in es}, {"progress", "log", "finished"})
        self.assertTrue(os.path.isfile(es[-1]["output"]))
        over = [e["overall"] for e in es if e["event"] == "progress"]
        self.assertEqual(over, sorted(over))


class Kuerzel(Fall):
    def test_jedes_kuerzel_nur_einmal(self):
        """Zwei Programmteile mit demselben Kürzel: Der zweite verdrängt den ersten still, und es fällt erst beim Benutzen auf"""
        import ast
        import glob
        import importlib
        import os
        import re
        import types
        import dubsplice
        for p in sorted(glob.glob(os.path.join(os.path.dirname(dubsplice.__file__), "*.py"))):
            name = os.path.basename(p)[:-3]
            with open(p, encoding="utf-8") as f:
                text = f.read()
            used = [a.asname for n in ast.parse(text).body if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names if a.asname]
            self.assertEqual(sorted({x for x in used if used.count(x) > 1}), [], name)
            if name.startswith("__"):
                continue
            m = importlib.import_module("dubsplice." + name)
            own = set(re.findall(r"^\s+from \. import .*?\bas (\w+)|^\s+from \. import .*, \w+ as (\w+)", text, re.M))        # nur in einer Funktion geladen
            local = {x for pair in own for x in pair if x}
            for a, b in sorted(set(re.findall(r"\b([A-Z][A-Z0-9]{1,4})\.([a-zA-Z_]\w*)", text))):
                o = getattr(m, a, None)
                if isinstance(o, types.ModuleType) and o.__name__.startswith("dubsplice") and a not in local:
                    self.assertTrue(hasattr(o, b), f"{name}: {a}.{b} gibt es nicht, {a} ist {o.__name__}")


if __name__ == "__main__":
    main()
