"""Einrichtung in fünf Schritten: Browser und Befehlszeile speichern dasselbe."""
import contextlib
import io
import json
import os
from unittest import main, mock

from hilfe import Fall
from dubsplice import cli, firstsetup as FS, stock as SO, store as ST, webapp as WA


class Einrichten(Fall):
    def setUp(self):
        super().setUp()
        for p in (mock.patch.object(WA, "_data_file", lambda n: self.path("daten", n)), mock.patch.object(SO, "places", return_value=[]), mock.patch.object(ST, "history", return_value=[])):
            p.start()
            self.addCleanup(p.stop)
        os.makedirs(self.path("Ziel"))

    def saved(self):
        with open(self.path("daten", FS.FILE), encoding="utf-8") as f:
            return json.load(f)

    def run_cli(self, *argv, answers=None):
        out, a = io.StringIO(), iter(answers or ())
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out), mock.patch("builtins.input", lambda t="": next(a)), mock.patch.object(cli.sys, "stdin", mock.Mock(isatty=lambda: answers is not None)):
            try:
                code = cli.main(["--setup", *argv])
            except SystemExit as e:
                code = e.code
        return code, out.getvalue()

    def test_speichern(self):
        """Geändert wird nur, was gesagt ist. Einen Ordner, den es nicht gibt, nimmt DubSplice nicht an."""
        self.assertEqual(FS.home(), dict(lang="", out="", there=False, seen=False))
        FS.save(dict(lang="fr", out=self.path("Ziel")))
        FS.save(dict(auto=True))
        n = FS.now()
        self.assertEqual((n["lang"], n["out"], n["there"], n["auto"], n["poster"], n["imdb"], n["seen"]), ("fr", self.path("Ziel"), True, True, False, False, False))
        self.assertRaisesRegex(ValueError, "gibt es nicht", FS.save, dict(out=self.path("nirgends")))
        self.assertRaisesRegex(ValueError, "kennt DubSplice nicht", FS.save, dict(lang="xx"))
        self.assertEqual(WA.config()["settings"]["adj_lang"], "fr")
        FS.save(dict(lang="en"))                                        # Referenz und gewünschte Sprache dürfen nicht gleich sein
        self.assertEqual((self.saved()["ref_lang"], self.saved()["adj_lang"]), ("de", "en"))

    def test_festplatte_fehlt(self):
        """Ist der feste Ordner gerade nicht da, bleibt er gemerkt, wird aber nicht vorgeschlagen."""
        FS.save(dict(out=self.path("Ziel")))
        os.rmdir(self.path("Ziel"))
        self.assertEqual(FS.save(dict(out=self.path("Ziel"), auto=True))["there"], False)
        self.assertEqual(FS.home()["out"], self.path("Ziel"))
        self.assertEqual(FS.save(dict(out=""))["out"], "")

    def test_fragen(self):
        """Falsche Antworten werden noch einmal gefragt, Enter lässt alles stehen."""
        with mock.patch.object(FS.GF, "offer", return_value=None):
            code, out = self.run_cli(answers=["quatsch", "fr", self.path("nirgends"), self.path("Ziel"), "", "vielleicht", "ja"])
            self.assertEqual(code, 0, out)
            self.assertIn("Französisch", out)
            self.assertEqual((FS.home()["lang"], FS.home()["out"], FS.home()["seen"], self.saved()["titles_auto"]), ("fr", self.path("Ziel"), True, True))
            before = self.saved()
            self.assertEqual(self.run_cli(answers=["", "", "", ""])[0], 0)
            self.assertEqual(self.saved(), before)

    def test_ohne_fragen(self):
        self.assertEqual(self.run_cli()[0], 2)                          # niemand da, der antworten könnte
        self.assertEqual(self.run_cli("--dub-lang", "it", "--lookup", "on", "--out", self.path("Ziel"))[0], 0)
        self.assertEqual((FS.home()["lang"], self.saved()["titles_auto"]), ("it", True))
        self.run_cli("--lookup", "off")
        self.assertEqual((FS.home()["lang"], self.saved()["titles_auto"]), ("it", False))
        self.assertEqual(self.run_cli("--out", self.path("nirgends"))[0], 1)

    def test_vorgaben_gelten(self):
        """Ohne --out und --adj-lang gilt, was eingerichtet ist. Wer sie angibt, hat Vorrang."""
        seen = []

        def stop(job, *a, **k):
            seen.append((job.out_dir, job.adj_lang))
            raise RuntimeError("genug")
        base = ["--en", "a.mkv", "--de", "b.mkv"]

        def run(*more):
            with mock.patch.object(cli.dvd, "resolve", lambda p, *a, **k: p), mock.patch.object(cli, "run_job", stop), contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()) as err:
                try:
                    cli.main(base + list(more))
                except (RuntimeError, SystemExit):
                    pass
            return err.getvalue()
        self.assertIn("dubsplice --setup", run())
        FS.save(dict(lang="fr", out=self.path("Ziel")))
        run()
        run("--adj-lang", "de", "--out", self.dir)
        self.assertEqual(seen, [(self.path("Ziel"), "fr"), (self.dir, "de")])


if __name__ == "__main__":
    main()
