"""ffmpeg auf Knopfdruck, Beispielfilm für den Einstieg."""
import functools
import hashlib
import http.server
import os
import shutil
import ssl
import threading
import unittest
import urllib.error
import urllib.request
import zipfile
from unittest import main, mock

from hilfe import Fall
from dubsync import download as DL, ff, getff as GF, getgpu as GG, selftest as SE, store as ST, webapp as WA


class Laden(Fall):
    def setUp(self):
        super().setUp()
        os.makedirs(self.path("netz"))
        self.addCleanup(ff.find_again)
        h = functools.partial(http.server.SimpleHTTPRequestHandler, directory=self.path("netz"))
        h.log_message = lambda *a: None
        with mock.patch.object(http.server.SimpleHTTPRequestHandler, "log_message", lambda *a: None):
            s = http.server.HTTPServer(("127.0.0.1", 0), h)
        threading.Thread(target=s.serve_forever, daemon=True).start()
        self.addCleanup(s.shutdown)
        self.url = f"http://127.0.0.1:{s.server_port}/"

    def source(self, text="#!/bin/sh\necho ffmpeg\n", right=True):
        exe = ".exe" if os.name == "nt" else ""
        names = tuple(n + exe for n in ("ffmpeg", "ffprobe"))
        with zipfile.ZipFile(self.path("netz", "a.zip"), "w") as z:
            for n in names:
                z.writestr("ffmpeg-9/bin/" + n, text)
            z.writestr("ffmpeg-9/doc/anleitung.txt", "x")
        with open(self.path("netz", "a.zip"), "rb") as f:
            good = hashlib.sha256(f.read()).hexdigest()
        return {GF._here(): ("probe", 1, [(self.url + "a.zip", good if right else "0" * 64, names)])}

    def test_laden_pruefen_starten(self):
        with mock.patch.object(ff, "data_root", return_value=self.dir), mock.patch.object(GF, "SOURCES", self.source()), mock.patch.object(ff, "FFMPEG", None), mock.patch.object(ff, "FFPROBE", None):
            self.assertEqual(GF.offer(), dict(source="probe", mb=1, folder=self.path("ffmpeg", "bin")))
            if os.name == "nt":                         # ein Textskript ist dort kein Programm: Das muss auffallen
                self.assertRaisesRegex(RuntimeError, "startet aber nicht", GF.install)
                return
            self.assertEqual(GF.install(), self.path("ffmpeg", "bin", "ffmpeg"))
            self.assertIsNone(GF.offer())
        self.assertEqual(sorted(os.listdir(self.path("ffmpeg", "bin"))), ["ffmpeg", "ffprobe"])

    def test_windows_auf_arm(self):
        """Windows auf ARM nennt ARM64, auch für ein übersetztes Programm. Der Knopf muss trotzdem erscheinen."""
        with mock.patch.object(ff, "FFMPEG", None), mock.patch.object(GF.sys, "platform", "win32"), mock.patch.object(GF.platform, "machine", return_value="ARM64"):
            self.assertIn("GyanD", GF.offer()["source"])

    def test_meldung_passt_zum_knopf(self):
        """„Oben auf der Seite“ steht nur da, wenn es den Knopf dort gibt."""
        with mock.patch.object(ff, "FFMPEG", None), mock.patch.object(ff.sys, "frozen", True, create=True):
            self.assertRaisesRegex(RuntimeError, "Oben auf der Seite", ff.check_tools)
            with mock.patch.object(GF.platform, "machine", return_value="riscv64"):
                self.assertRaisesRegex(RuntimeError, "selbst in diesen Ordner", ff.check_tools)

    def test_falsche_pruefsumme(self):
        with mock.patch.object(ff, "data_root", return_value=self.dir), mock.patch.object(GF, "SOURCES", self.source(right=False)):
            self.assertRaisesRegex(RuntimeError, "nicht die erwartete", GF.install)
        self.assertFalse(os.path.exists(self.path("ffmpeg")))

    def test_kein_netz(self):
        s = {GF._here(): ("probe", 1, [("http://127.0.0.1:1/a.zip", "0", ("ffmpeg",))])}
        with mock.patch.object(ff, "data_root", return_value=self.dir), mock.patch.object(GF, "SOURCES", s):
            self.assertRaisesRegex(RuntimeError, "nicht von probe laden", GF.install)

    def test_nvidia_auf_knopfdruck(self):
        """Der Knopf erscheint nur mit NVIDIA-Treiber und ohne Bibliotheken. Geladen wird mit fester Prüfsumme, danach ist er weg."""
        with zipfile.ZipFile(self.path("netz", "a.whl"), "w") as z:
            for n in GG.NEED:
                z.writestr("nvidia/teil/bin/" + n, "dll")
            z.writestr("nvidia/teil/bin/__init__.py", "")
        with open(self.path("netz", "a.whl"), "rb") as f:
            files = [(self.url + "a.whl", hashlib.sha256(f.read()).hexdigest(), GG.NEED)]
        P = mock.patch.object
        with P(ff, "data_root", return_value=self.dir), P(ff, "app_dir", return_value=self.dir), P(GG, "FILES", files), P(GG, "WINDOWS", True), P(GG.platform, "machine", return_value="AMD64"), P(GG.SP, "whisper_available", return_value=True), \
                P(GG.SP, "cuda_libs_ok", return_value=(True, "")), P(GG, "_card", return_value=True) as card:
            card.return_value = False
            self.assertIsNone(GG.offer())
            card.return_value = True
            self.assertEqual(GG.offer()["folder"], self.path("cuda"))
            with P(GG.platform, "machine", return_value="ARM64"):       # dort gibt es keine NVIDIA-Karten
                self.assertIsNone(GG.offer())
            with P(GG.shutil, "disk_usage", return_value=mock.Mock(free=1e9)):
                self.assertRaisesRegex(RuntimeError, "3,5 GB", GG.install)
            with P(GG, "SPACE", 0):
                with P(GG, "FILES", [(files[0][0], "0" * 64, GG.NEED)]):
                    self.assertRaisesRegex(RuntimeError, "nicht die erwartete", GG.install)
                self.assertEqual(os.listdir(self.path("cuda")), [])
                GG.install()
            self.assertEqual(sorted(os.listdir(self.path("cuda"))), sorted(GG.NEED))
            self.assertIsNone(GG.offer())
        for url, want, names in GG.FILES:
            self.assertTrue(url.startswith("https://files.pythonhosted.org/") and len(want) == 64 and names)

    def test_laden_ueber_curl(self):
        """Der Ersatzweg liefert dasselbe wie urllib: Inhalt, Länge, Umleitung, Fehler."""
        exe = shutil.which("curl")
        if not exe:
            self.skipTest("ohne curl")
        with open(self.path("netz", "b.bin"), "wb") as f:
            f.write(bytes(range(256)) * 9000)
        get = lambda name: DL._by_system(exe, urllib.request.Request(self.url + name, headers={"X-Probe": 'a "b" \\ c'}), 10, "=http,https")
        with get("b.bin") as r:
            self.assertEqual((r.status, int(r.headers["Content-Length"])), (200, 2304000))
            got = b""
            while x := r.read(100000):
                got += x
        self.assertEqual(got, bytes(range(256)) * 9000)
        with self.assertRaises(OSError):
            get("fehlt.bin")
        with self.assertRaises(OSError):                               # nur https, wenn nichts anderes verlangt ist
            DL._by_system(exe, urllib.request.Request(self.url + "b.bin"), 10)

    def test_fehlendes_zertifikat(self):
        """„unable to get issuer certificate“: Dann übernimmt curl, und nur dann."""
        bad = urllib.error.URLError(ssl.SSLCertVerificationError("unable to get issuer certificate"))
        q = urllib.request.Request("https://example.org/x")
        with mock.patch.object(DL.urllib.request, "urlopen", side_effect=bad), mock.patch.object(DL, "_by_system", return_value="gut") as way:
            with mock.patch.object(DL, "_curl", return_value="curl.exe"):
                self.assertEqual(DL.open_url(q), "gut")
                self.assertRaises(urllib.error.URLError, DL.open_url, urllib.request.Request("https://example.org/x", b"daten"))
            with mock.patch.object(DL, "_curl", return_value=None):
                self.assertRaises(urllib.error.URLError, DL.open_url, q)
        with mock.patch.object(DL.urllib.request, "urlopen", side_effect=urllib.error.URLError("kein Netz")), mock.patch.object(DL, "_curl", return_value="curl.exe"):
            self.assertRaises(urllib.error.URLError, DL.open_url, q)
        self.assertEqual(way.call_count, 1)

    @unittest.skipUnless(os.name == "nt" and os.environ.get("CI"), "braucht Windows und Netz")
    def test_windows_ohne_zertifikate(self):
        """Python kennt kein einziges Zertifikat, Windows schon: Die echte Quelle von ffmpeg muss trotzdem erreichbar sein, eine falsch ausgewiesene Seite nicht."""
        with mock.patch.object(DL, "_certs", return_value=ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)):
            with DL.open_url(urllib.request.Request(GF.SOURCES["win32", "x86_64"][2][0][0], headers=DL.UA)) as r:
                self.assertEqual((r.status, r.read(4)), (200, b"PK\x03\x04"))
            self.assertRaises(OSError, DL.open_url, urllib.request.Request("https://wrong.host.badssl.com/"))

    def test_quellen_sind_festgelegt(self):
        """Jede Datei hat eine feste Fassung und eine vollständige Prüfsumme"""
        for _, _, files in GF.SOURCES.values():
            for url, digest, names in files:
                self.assertTrue(url.startswith("https://") and "latest" not in url)
                self.assertRegex(digest, r"^[0-9a-f]{64}$")


class Beispiel(Fall):
    def test_erzeugen_und_wieder_loeschen(self):
        with mock.patch.dict(os.environ, APPDATA=self.dir):
            en, de = SE.sample(WA._data_file("Beispiel"))
            a, b = ff.probe(en), ff.probe(de)
            self.assertEqual((a["audio"][0]["lang"], b["audio"][0]["lang"]), ("eng", "ger"))
            self.assertAlmostEqual(a["duration"], 60, delta=0.5)
            self.assertLess(b["duration"], 56)                       # kürzer und schneller
            t = os.path.getmtime(en)
            SE.sample(WA._data_file("Beispiel"))
            self.assertEqual(os.path.getmtime(en), t)                  # nicht jedes Mal neu
            ST._write("verlauf.json", [dict(id="1", output=en, time=0), dict(id="2", output=self.path("eigener.mkv"), time=0)])
            WA._sample_drop()
            self.assertFalse(os.path.exists(en))
            self.assertEqual([e["id"] for e in ST._read("verlauf.json")], ["2"])


class Englisch(Fall):
    def test_jeder_text_hat_eine_uebersetzung(self):
        """Neue Texte der Oberfläche brauchen eine Zeile in dubsync/web/en.json. Was fehlt, zeigt: python tools/texte.py --offen"""
        import texte
        same = {"use strict", "X-DubSync", "Content-Type", "light gelb", "strip blank", "Enter", "Escape", "spot tlbox", "spot quick", "grün", "Audacity", "Mbit/s", "Files", "Notification", "English", "Deutsch", "DubSplice-Profile.json", "DaVinci Resolve (EDL)", "DubSplice_Fehlerbericht_{}.zip"}
        have = texte.known()
        self.assertEqual([t for t in texte.collect() if t not in have and t not in same], [])

    def test_meldungen_aus_dem_programm(self):
        """Auch Fehler, Ursachen, Empfehlungen und Schritte brauchen ihre Zeile in en.json."""
        import shutil
        import texte
        if not shutil.which("node"):
            self.skipTest("ohne Node")
        self.assertGreater(len(texte.messages()), 1200)          # findet die Suche sie überhaupt noch?
        self.assertEqual([f"{f}: {t} -> {e}" for f, t, e in texte.german()], [])

    def test_platzhalter_passen(self):
        import re
        import texte
        for de, en in texte.known().items():
            n = de.count("{}")
            self.assertEqual(len(re.findall(r"\{\d?\}", en)), n, de)

    def test_beide_skripte_vertragen_sich(self):
        """Im Browser teilen sich lang.js und app.js die Namen: Ein doppelter lässt die ganze Seite stehen."""
        import shutil
        import subprocess
        node = shutil.which("node")
        if not node:
            self.skipTest("ohne Node")
        with open(self.path("both.js"), "w", encoding="utf-8") as out:
            for n in ("lang.js", "app.js"):
                with open(os.path.join(WA.WEB, n), encoding="utf-8") as f:
                    out.write(f.read() + "\n")
        r = subprocess.run([node, "--check", self.path("both.js")], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr[-600:])

    def test_uebersetzung_im_browser(self):
        """Die Übersetzungsschicht läuft in Node, ohne Browser."""
        import json
        import shutil
        import subprocess
        node = shutil.which("node")
        if not node:
            self.skipTest("ohne Node")
        with open(os.path.join(WA.WEB, "lang.js"), encoding="utf-8") as f:
            js = f.read()
        want = {"Neuer Film": "New film", "Noch 3 Stellen zum Anhören": "3 passages left to listen to", "Deine Antwort: ": "Your answer: ", "An 6 Stellen fehlen Stimmen": "Missing voices in 6 places", "0:00:12,5": "0:00:12.5",
                "Weg zu Dir.mkv": "Weg zu Dir.mkv", "Reise zu den Sternen": "Reise zu den Sternen", "Hier Englisch nehmen": "Use English here", "Stelle 1 von 3, bei 0:00:33": "Passage 1 of 3, at 0:00:33",
                "Das ist derselbe Film. 40 von 60 geprüften Stellen passen zusammen.": "This is the same film. 40 of 60 passages checked match.", "Etwas ganz Neues": "Etwas ganz Neues", "82 %: MKV erstellen": "82 %: Create MKV"}
        run = js + "\nlearnWords(" + json.dumps(WA._english()) + ");console.log(JSON.stringify(" + json.dumps(list(want)) + ".map(tr)));"
        with open(self.path("t.js"), "w", encoding="utf-8") as f:
            f.write("const localStorage={getItem:()=>'en'}; const document={}, window={}; class MutationObserver{};\n" + run)
        r = subprocess.run([node, self.path("t.js")], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr[-600:])
        self.assertEqual(dict(zip(want, json.loads(r.stdout))), want)


if __name__ == "__main__":
    main()
