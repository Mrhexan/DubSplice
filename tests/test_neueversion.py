"""Neue Version einspielen: finden, laden, prüfen, austauschen, Fehler zurückdrehen."""
import functools
import hashlib
import http.server
import json
import os
import subprocess
import sys
import threading
import time
import zipfile
from unittest import main, mock

from hilfe import Fall
from dubsplice import branding as B, store as ST, update as UP, webapp as WA

P = mock.patch.object


class Leise(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


class NeueVersion(Fall):
    def setUp(self):
        super().setUp()
        p = mock.patch.dict(os.environ, APPDATA=self.path("app"))
        p.start()
        self.addCleanup(p.stop)
        os.makedirs(B.data_dir(), exist_ok=True)
        os.makedirs(self.path("netz"))
        s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Leise, directory=self.path("netz")))
        threading.Thread(target=s.serve_forever, daemon=True).start()
        self.addCleanup(s.server_close)
        self.addCleanup(s.shutdown)
        self.url = f"http://127.0.0.1:{s.server_port}/"
        self.old = self.path("Mein DubSplice")
        self.fill(self.old, "alt", 100)
        for n in ("ffmpeg", "modelle"):
            os.makedirs(os.path.join(self.old, n))
            self.put(os.path.join(self.old, n, "eigen.txt"), "bleibt")
        for q in (P(B.M, "MAC", False), P(UP.ff, "app_dir", return_value=self.old), P(UP, "HOME", self.url), P(UP, "NEWS_URL", self.url + "news.json"), P(UP.V, "UPDATE_URL", self.url + "version.json")):
            q.start()
            self.addCleanup(q.stop)

    def put(self, p, text):
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            f.write(text)

    def text(self, *p):
        with open(os.path.join(self.old, *p), encoding="utf-8") as f:
            return f.read()

    def fill(self, to, what, when):
        for n in ("python/pythonw.exe", "dubsplice/web/app.js", "DubSplice.pyw", "DubSplice.bat"):
            self.put(os.path.join(to, *n.split("/")), what)
        self.put(os.path.join(to, "paket.json"), json.dumps(dict(system="windows", arch="amd64", commit="x", time=when)))

    def offer(self, when=200, sha=None, names=None):
        self.fill(self.path("bau", "DubSplice"), "neu", when)
        z = self.path("netz", "neu.zip")
        with zipfile.ZipFile(z, "w") as f:
            for d, _, ns in os.walk(self.path("bau")):
                for n in ns:
                    f.write(os.path.join(d, n), os.path.relpath(os.path.join(d, n), self.path("bau")))
            for n in names or ():
                f.writestr(n, "x")
        with open(z, "rb") as f:
            good = hashlib.sha256(f.read()).hexdigest()
        self.put(self.path("netz", "version.json"), json.dumps(dict(builds={"windows-amd64": dict(time=when, url=self.url + "neu.zip", sha256=sha or good, mb=1)})))
        self.put(self.path("netz", "news.json"), json.dumps([dict(time=50, de=["alt"], en=["old"]), dict(time=150, de=["Knopf"], en=["button"]), dict(time=900, de=["noch nicht gebaut"], en=[])]))

    def test_finden(self):
        self.offer()
        u = UP.check()
        self.assertEqual((u["new"], u["packaged"], [x["de"] for x in u["news"]]), (True, True, [["Knopf"]]))
        self.offer(when=100)
        self.assertEqual(UP.check(), dict(new=False))
        self.offer()
        with P(UP, "HOME", "https://github.com/Mrhexan/DubSplice/releases/download/"):       # nur von dort, sonst nie
            self.assertFalse(UP.check()["new"])
        os.remove(os.path.join(self.old, "paket.json"))                                       # Quelltext: Hinweis, aber kein Einspielen
        with P(UP, "news", return_value=[dict(time=60, de=[], en=[])]), P(UP, "build", return_value=None):
            u = UP.check()
        self.assertEqual((u["new"], u["packaged"]), (True, False))

    def test_laden_und_austauschen(self):
        self.offer(names=["DubSplice/modelle/fremd.txt", "DubSplice/ffmpeg/eigen.txt"])       # selbst wenn das Paket solche Ordner hätte
        app = UP.stage(UP.check()["build"])
        self.assertEqual(self.text("dubsplice", "web", "app.js"), "alt")                       # bis zum Neustart ändert sich nichts
        done = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(1)"])
        self.addCleanup(done.wait)
        t = time.time()
        with P(UP.ff, "app_dir", return_value=app), P(UP.subprocess, "Popen") as start:
            threading.Thread(target=done.wait, daemon=True).start()
            UP.swap(self.old, done.pid)
        self.assertGreater(time.time() - t, 0.5)                                              # hat auf das alte Programm gewartet
        self.assertEqual(start.call_args.args[0], [os.path.join(self.old, "python", "pythonw.exe"), os.path.join(self.old, "DubSplice.pyw")])
        self.assertEqual((self.text("dubsplice", "web", "app.js"), self.text("ffmpeg", "eigen.txt"), self.text("modelle", "eigen.txt")), ("neu", "bleibt", "bleibt"))
        self.assertIsNone(UP.after())
        self.assertEqual([n for n in os.listdir(self.old) if n.startswith(".DubSplice")], [])
        self.assertFalse(UP.check()["new"])

    def test_fehler_dreht_alles_zurueck(self):
        self.offer()
        app = UP.stage(UP.check()["build"])
        real = UP.shutil.copytree

        def fail(a, b, *more, **k):
            if os.path.basename(b) == "python":
                os.makedirs(b)                            # halb kopiert, dann Schluss
                raise OSError("voll")
            return real(a, b, *more, **k)
        with P(UP.ff, "app_dir", return_value=app), P(UP.subprocess, "Popen") as start, P(UP, "_gone", return_value=True), \
                P(UP.shutil, "copytree", side_effect=fail):
            UP.swap(self.old, 1)
        self.assertEqual((self.text("dubsplice", "web", "app.js"), self.text("python", "pythonw.exe"), self.text("DubSplice.bat")), ("alt", "alt", "alt"))
        self.assertTrue(start.called)                                                         # das alte startet wieder
        self.assertIn("die bisherige läuft weiter", UP.after())
        self.assertIsNone(UP.after())

    def test_verfaelschte_datei(self):
        self.offer(sha="0" * 64)
        self.assertRaisesRegex(RuntimeError, "nicht die erwartete", UP.stage, UP.check()["build"])
        for bad in ("../boese.txt", "/boese.txt", "C:/boese.txt", "a/../../boese.txt"):
            self.offer(names=[bad])
            self.assertRaisesRegex(RuntimeError, "fehlerhaft", UP.stage, UP.check()["build"])
        self.assertEqual([n for n in os.listdir(self.old) if n.startswith(".DubSplice")], [])
        self.assertRaisesRegex(RuntimeError, "noch nicht geladen", UP.hand_over)

    def test_was_ist_neu(self):
        """Beim allerersten Start nichts, nach einem Update einmal, danach nur noch auf Wunsch."""
        xs = [dict(time=100.0, de=["a"], en=["a"])]
        with P(UP, "news", return_value=xs):
            self.assertEqual(WA._news({})["new"], [])
            with P(ST, "history", return_value=[1]):
                self.assertEqual(WA._news({})["new"], xs)
            self.assertEqual(WA._news(dict(news_seen=50))["new"], xs)
            self.assertEqual((WA._news(dict(news_seen=150))["new"], WA._news(dict(news_seen=150))["all"]), ([], xs))
        # Von selbst sehen, ob es Neues gibt: nur eingeschaltet, höchstens einmal in der Woche
        with P(WA, "_data_file", lambda n: self.path("daten", n)), P(WA, "_update", return_value=dict(new=True)) as ask:
            self.assertFalse(WA._update_due())
            self.assertEqual(WA._update_auto(dict(on=True)), dict(new=True))
            self.assertFalse(WA._update_due())
            self.assertEqual(WA._update_auto(dict(on=False)), dict(new=False))
            self.assertEqual(ask.call_count, 1)
        for x in UP.news():
            self.assertEqual(len(x["in"]), len(x["de"]))                                      # und unter einer Rubrik
            self.assertEqual(len(x["de"]), len(x["en"]))                                      # jede Neuigkeit in beiden Sprachen


if __name__ == "__main__":
    main()
