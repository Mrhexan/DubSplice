"""Jeder Befehl der Kommandozeile läuft wirklich, und kein Programmteil benutzt einen Namen, den es nicht gibt."""
import ast
import builtins
import contextlib
import glob
import io
import os
import re
import shutil
from unittest import main, mock

import numpy as np
from hilfe import ROOT, SR, Fall, ffmpeg, film, movie, rich_file, write
from test_fassungen import voice
from dubsplice import cli, control as CT, dubs as DU, transcript as TS


class Namen(Fall):
    def test_nichts_ist_undefiniert(self):
        """Python meldet einen fehlenden Import erst, wenn die Zeile läuft. Hier fällt er sofort auf."""
        bad = []
        for p in glob.glob(os.path.join(ROOT, "dubsplice", "*.py")) + glob.glob(os.path.join(ROOT, "tools", "*.py")):
            with open(p, encoding="utf-8") as f:
                t = ast.parse(f.read())
            known = set(dir(builtins)) | {"__file__", "__path__"}
            for n in ast.walk(t):
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    known.add(n.name)
                elif isinstance(n, ast.arg):
                    known.add(n.arg)
                elif isinstance(n, (ast.Import, ast.ImportFrom)):
                    known |= {(a.asname or a.name).split(".")[0] for a in n.names}
                elif isinstance(n, ast.Name) and isinstance(n.ctx, (ast.Store, ast.Del)):
                    known.add(n.id)
                elif isinstance(n, ast.ExceptHandler) and n.name:
                    known.add(n.name)
                elif isinstance(n, (ast.Global, ast.Nonlocal)):
                    known |= set(n.names)
            bad += [f"{os.path.basename(p)}:{n.lineno} {n.id}" for n in ast.walk(t) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load) and n.id not in known]
        self.assertEqual(bad, [])


class Befehle(Fall):
    def setUp(self):
        super().setUp()
        p = mock.patch.dict(os.environ, APPDATA=self.path("daten"))
        p.start()
        self.addCleanup(p.stop)

    def call(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cli.main(list(argv))
        return code or 0, out.getvalue()

    def two(self):
        """Fertiger Film mit deutscher und englischer Spur."""
        en, de = film(5)
        a = movie(self.path("bild.mkv"), en, 4)
        ffmpeg("-i", write(self.path("d.flac"), de), "-i", a, "-map", "1:v", "-map", "0:a", "-map", "1:a", "-c", "copy", "-metadata:s:a:0", "language=ger", "-metadata:s:a:1", "language=eng", self.path("Film (1990).mkv"))
        return self.path("Film (1990).mkv")

    def test_ohne_angaben_kommt_hilfe_statt_absturz(self):
        for cmd in ("--doctor-folder", "--pair-folders", "--sync-subs", "--transcript", "--find-text", "--find-sound", "--same-dub"):
            with self.subTest(cmd):
                code, text = self.call(cmd)
                self.assertEqual(code, 2)
                self.assertIn(cmd, text)

    def test_ordner_und_marker(self):
        f = self.two()
        os.makedirs(self.path("alle"))
        shutil.move(f, self.path("alle"))
        code, text = self.call("--doctor-folder", self.path("alle"))
        self.assertEqual(code, 0)
        self.assertIn("Film (1990).mkv", text)
        self.assertTrue(os.path.isfile(self.path("alle", "dubsplice-noten.json")))
        code, text = self.call("--doctor", self.path("alle", "Film (1990).mkv"), "--markers", "csv", "--report")
        self.assertIn("von 100", text)
        self.assertTrue(os.path.isfile(self.path("alle", "Film (1990).marker.csv")))
        os.makedirs(self.path("andere"))
        shutil.copy(self.path("d.flac"), self.path("andere"))                       # kein Film: es gibt nichts zuzuordnen
        code, text = self.call("--pair-folders", self.path("alle"), self.path("andere"))
        self.assertEqual(code, 0)
        self.assertIn("kein Gegenstück", text)

    def test_suche_und_mitschrift(self):
        x, _ = voice(1, 320)
        a = write(self.path("a.flac"), np.repeat(x, SR // DU.SR))
        clip = write(self.path("k.flac"), np.repeat(x[90 * DU.SR:96 * DU.SR], SR // DU.SR))
        os.makedirs(self.path("filme"))
        ffmpeg("-i", a, "-c", "copy", "-metadata:s:a:0", "language=ger", self.path("filme", "x.mkv"))
        code, text = self.call("--find-sound", clip, self.path("filme"))
        self.assertIn("0:01:30", text)
        with mock.patch.object(CT, "voice", return_value=np.ones(int(320 * CT.HZ))):
            code, text = self.call("--same-dub", a, self.path("filme", "x.mkv"))
        self.assertIn("dieselbe Sprachaufnahme", text)
        lines = [(1.0, 3.0, "Guten Morgen Herr Kapitän")]
        with mock.patch.object(TS, "write", return_value=lines):
            code, text = self.call("--find-text", "guten morgen kapitän", self.path("filme"))
            self.assertIn("0:00:01", text)
            code, text = self.call("--transcript", self.two())
            self.assertEqual(code, 0)
        with open(self.path("Film (1990)_Mitschrift.html"), encoding="utf-8") as f:
            self.assertIn("Guten Morgen", f.read())

    def test_untertitel(self):
        f = self.two()
        with open(self.path("u.srt"), "w", encoding="utf-8") as g:
            g.write("".join(f"{i}\n00:00:{i:02d},000 --> 00:00:{i:02d},900\nText\n\n" for i in range(1, 30)))
        with mock.patch.object(CT, "voice", return_value=np.tile([1.0, 0.0], int(75 * CT.HZ))):
            code, text = self.call("--sync-subs", f, self.path("u.srt"))
        self.assertEqual(code, 0)
        self.assertRegex(text, r"u\.srt: ")

    def test_neue_befehle(self):
        f = self.two()
        self.assertEqual(self.call("--meta-diff", f, f)[1].strip(), "Keine Unterschiede.")
        self.assertIn("Nichts als", self.call("--mistakes")[1])
        self.assertIn("keine Projektdateien", self.call("--golden", self.dir)[1])
        self.assertEqual(self.call("--golden")[0], 2)
        self.assertIn("noch kein Film", self.call("--proof-set")[1])
        self.assertEqual((self.call("--proof-set", "--add", "x")[0], self.call("--proof-set", "--quatsch")[0]), (1, 2))
        self.assertIn("✓ Film (1990).mkv", self.call("--archive", self.dir)[1])
        self.assertIn("derselbe Film", self.call("--fit-matrix", f, self.path("bild.mkv"))[1])
        self.assertEqual(self.call("--backup", self.path("s.zip"))[0], 1)
        self.assertEqual(self.call("--restore-backup", self.path("fehlt.zip"))[0], 2)

    def test_versionsangabe(self):
        self.assertEqual(cli._version("film.avi#2"), ("film.avi", 2))
        self.assertEqual(cli._version("film.avi"), ("film.avi", 0))


if __name__ == "__main__":
    main()
