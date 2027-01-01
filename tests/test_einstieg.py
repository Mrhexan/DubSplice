"""ffmpeg auf Knopfdruck, Beispielfilm für den Einstieg."""
import functools
import hashlib
import http.server
import os
import shutil
import threading
import unittest
import urllib.request
import zipfile
from unittest import main, mock

from hilfe import Fall
from dubsplice import download as DL, ff, getff as GF, getgpu as GG, selftest as SE, store as ST, webapp as WA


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
            with mock.patch.object(GF, "_here", return_value=("darwin", "arm64")):
                self.assertRaisesRegex(RuntimeError, "Oben auf der Seite", ff.check_tools)
            with mock.patch.object(GF, "_here", return_value=("linux", "x86_64")):
                self.assertRaisesRegex(RuntimeError, "selbst in diesen Ordner", ff.check_tools)

    def test_fertiges_programm_mit_python(self):
        """Unter Windows liegt Python bei und paket.json kennzeichnet das fertige Programm: Dann gilt der Knopf, nicht die Startdatei des Quelltexts."""
        from dubsplice import branding as B
        with mock.patch.object(ff, "app_dir", return_value=self.dir), mock.patch.object(ff, "FFMPEG", None):
            self.assertFalse(B.packaged())
            self.assertRaisesRegex(RuntimeError, "starten", ff.check_tools)
            open(self.path("paket.json"), "w").close()
            self.assertTrue(B.packaged())
            self.assertRaisesRegex(RuntimeError, "Oben auf der Seite|selbst in diesen Ordner", ff.check_tools)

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

    def test_startdateien_fuer_windows(self):
        """Ohne die Zeilenenden von Windows überspringt cmd in Startdateien manche Sprungmarken"""
        import glob
        found = glob.glob(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "*.bat"))
        self.assertTrue(found)
        for p in found:
            with open(p, "rb") as f:
                b = f.read()
            self.assertEqual(b.count(b"\n"), b.count(b"\r\n"), p)

    def test_kein_fremdes_programm_zum_laden(self):
        """Ein unsigniertes Programm, das verdeckt curl oder PowerShell startet, hält der Virenschutz für Schadsoftware. Geladen wird deshalb nur mit eigenen Mitteln."""
        import glob
        for p in glob.glob(os.path.join(os.path.dirname(DL.__file__), "*.py")):
            with open(p, encoding="utf-8") as f:
                self.assertNotRegex(f.read().lower(), r"""["'](curl|curl\.exe|powershell|powershell\.exe|bitsadmin|certutil)["']""", p)

    @unittest.skipUnless(os.name == "nt" and os.environ.get("CI"), "braucht Windows und Netz")
    def test_windows_prueft_selbst(self):
        self.assertIn("truststore", type(DL._certs()).__module__)
        with DL.open_url(urllib.request.Request(GF.SOURCES["win32", "x86_64"][2][0][0], headers=DL.UA)) as r:
            self.assertEqual((r.status, r.read(4)), (200, b"PK\x03\x04"))
        for bad in ("wrong.host", "self-signed", "untrusted-root", "expired"):
            self.assertRaises(OSError, DL.open_url, urllib.request.Request(f"https://{bad}.badssl.com/"))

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
    def test_dateifenster_schliesst_bei_langen_aufgaben(self):
        """Früher blieb das Fenster offen, bis die ganze Aufgabe fertig war"""
        with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "dubsplice", "web", "app.js"), encoding="utf-8") as f:
            js = f.read()
        self.assertIn("setTimeout(close, 700)", js[js.index("async function take(path)"):][:900])

    def test_fertiger_film_oeffnet_den_editor(self):
        """„Im Editor öffnen“ startet den Film auch. Nur das Formular auszufüllen ließ Leute unter „Neuer Film“ stehen"""
        with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "dubsplice", "web", "app.js"), encoding="utf-8") as f:
            js = f.read()
        self.assertNotIn('openProject(x.project); openMode("adapt")', js)
        self.assertEqual(js.count("intoEditor(x.project)"), 3)
        self.assertIn("await begin(null)", js[js.index("async function intoEditor"):][:500])

    def test_jeder_text_hat_eine_uebersetzung(self):
        """Neue Texte der Oberfläche brauchen eine Zeile in dubsplice/web/en.json. Was fehlt, zeigt: python tools/texte.py --offen"""
        import texte
        same = {"use strict", "X-DubSplice", "Content-Type", "light gelb", "strip blank", "Enter", "Escape", "spot tlbox", "spot quick", "grün", "Audacity", "Mbit/s", "IMDb", "Blu-ray.com", "DVDCompare", "Files", "Notification", "English", "Deutsch", "DubSplice-Profile.json", "DubSplice-Zuordnung.json", "DubSplice-Stelle.json", "DaVinci Resolve (EDL)", "DubSplice_Fehlerbericht_{}.zip"}
        have = texte.known()
        self.assertEqual([t for t in texte.collect() if t not in have and t not in same], [])

    def test_hilfe_nennt_nur_was_es_gibt(self):
        """Umbenannte Knöpfe fallen in der Hilfe sonst niemandem auf"""
        import glob
        import re
        root = os.path.dirname(WA.__file__)
        read = lambda f: open(f, encoding="utf-8").read()
        js = read(os.path.join(root, "web", "app.js"))
        i, j = js.index("const HELP = ["), js.index("let helpAt")
        rest = js[:i] + js[j:] + read(os.path.join(root, "web", "index.html")) + "".join(map(read, glob.glob(os.path.join(root, "*.py"))))
        names = {x for x in re.findall("„([^“]+)“", js[i:j]) if "…" not in x}
        self.assertGreater(len(names), 60)
        self.assertEqual(sorted(x for x in names if x not in rest), [])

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


class Namen(unittest.TestCase):
    def test_jedes_werkzeug_steht_in_einem_regal(self):
        """Die Rubrik Werkzeuge zeigt Regale. Was dort in keinem oder in zweien steht, sucht man vergeblich oder sieht es doppelt"""
        import re
        import dubsplice.webapp  # noqa: F401  lädt alle Werkzeuge
        from dubsplice import filetools
        web = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "dubsplice", "web")
        with open(os.path.join(web, "app.js"), encoding="utf-8") as f:
            js = f.read()
        block, alone = re.search(r"const SHELVES = \[(.*?)\n\];", js, re.S)[1], re.findall(r'"([\w-]+)"', re.search(r"const ALONE = \[(.*?)\]", js)[1])
        other = re.findall(r'"([\w-]+)": \[', re.search(r"const PLACED = \{(.*?)\};", js)[1])              # stehen unter „Prüfen“ oder „Sammlung“
        for x in alone:                         # ohne Regal, dafür selbst im Menü
            self.assertRegex(js, rf'go\("[^"]+", "{x}"')
        with open(os.path.join(web, "index.html"), encoding="utf-8") as f:
            page = f.read()
        fixed = re.findall(r'<section class="place" id="([\w-]+)"', page[page.index('<section class="tools">'):])
        listed = [x for ids in re.findall(r'\["[^"]*", \[(.*?)\]\]', block) for x in re.findall(r'"([\w-]+)"', ids)]
        self.assertEqual(sorted(listed + other), sorted(["ft-" + k for k in filetools.TOOLS] + [x for x in fixed if x not in alone]))

    def test_hilfe_fuehrt_zu_vorhandenen_stellen(self):
        """„Zeig mir die Stelle“ braucht ein Ziel: Ein umbenanntes Feld oder Werkzeug ließe den Knopf ins Leere laufen"""
        import re
        import dubsplice.webapp  # noqa: F401  lädt alle Werkzeuge
        from dubsplice import filetools
        web = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "dubsplice", "web")
        with open(os.path.join(web, "app.js"), encoding="utf-8") as f:
            js = f.read()
        with open(os.path.join(web, "index.html"), encoding="utf-8") as f:
            ids = set(re.findall(r'id="([\w-]+)"', f.read())) | set(re.findall(r'\bid: "([\w-]+)"', js)) | {"ft-" + k for k in filetools.TOOLS} | {"lane-en", "lane-de", "lane-de2"}
        block = js[js.index("const HELP = ["):js.index("function showSpot(")]
        goals = re.findall(r'", "(adapt|jobs|compare|tools|collection|program)", "([\w-]+)", "', block)
        self.assertGreater(len(goals), 70)
        self.assertEqual(sorted({t for _m, t in goals if t not in ids}), [])

    def test_funktionen_nicht_doppelt_belegt(self):
        """Zwei Funktionen mit demselben Namen: Die spätere gilt überall, ohne dass JavaScript etwas sagt"""
        import re
        with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "dubsplice", "web", "app.js"), encoding="utf-8") as f:
            names = re.findall(r"^(?:async )?function\*? ?(\w+)", f.read(), re.M)
        self.assertGreater(len(names), 200)
        self.assertEqual(sorted({n for n in names if names.count(n) > 1}), [])

    def test_klassen_nicht_doppelt_belegt(self):
        """Zwei Bauteile mit derselben Klasse: Das jüngere verstellt das ältere, wie der dunkle Balken auf der Startseite. Grundregeln einer Klasse stehen deshalb nur an einer Stelle"""
        import collections
        import re
        with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "dubsplice", "web", "app.css"), encoding="utf-8") as f:
            s = re.sub(r"/\*.*?\*/", "", f.read(), flags=re.S)
        s = re.sub(r"@[^{};]*\{(?:[^{}]*\{[^{}]*\})*[^{}]*\}", "", s)
        seen = collections.defaultdict(list)
        for sel, body in re.findall(r"([^{}]+)\{([^{}]*)\}", s):
            if "," not in sel and re.fullmatch(r"\s*\.[\w-]+\s*", sel):
                for prop, value in re.findall(r"(?:^|;)\s*([\w-]+)\s*:\s*([^;]+)", body):
                    seen[sel.strip(), prop].append(value.strip())
        self.assertEqual({f"{a} {b}": v for (a, b), v in seen.items() if len(set(v)) > 1}, {})

    def test_kennungen_sind_eindeutig(self):
        """Zwei Elemente mit derselben id: Dann greift ein Knopf ins falsche"""
        import collections
        import re
        with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "dubsplice", "web", "index.html"), encoding="utf-8") as f:
            ids = re.findall(r'\bid="([^"]+)"', f.read())
        self.assertEqual([k for k, n in collections.Counter(ids).items() if n > 1], [])

    def test_ansicht_einfach(self):
        """In „Einfach“ bleibt der Weg von zwei Fassungen zum fertigen Film. Was dort fehlt, holt ein Sprung aus der Hilfe von selbst zurück"""
        import re
        web = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "dubsplice", "web")
        page, code = (open(os.path.join(web, f), encoding="utf-8").read() for f in ("index.html", "app.js"))
        self.assertEqual(re.findall(r'id="mode-(\w+)" class="pro"', page), ["compare", "tools", "collection"])
        for x in ("lane-en", "lane-de", "go", "pair", "past", "attention", "set-general", "ask-help"):
            tag = re.search(rf'<[^>]*id="{x}"[^>]*>', page).group(0)
            self.assertNotRegex(tag, r'class="[^"]*\bpro\b', x)
        self.assertRegex(code, r"function openMode\(m\) \{\n  needPro\(")
        self.assertIn("const reveal = e => { needPro(e);", code)

    def test_keine_python_funktion_doppelt(self):
        """Zwei Funktionen mit demselben Namen in einer Klasse: Die zweite verdrängt die erste, und Python sagt nichts"""
        import ast
        import glob
        twice = []
        for f in glob.glob(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "dubsplice", "*.py")):
            with open(f, encoding="utf-8") as fh:
                t = ast.parse(fh.read())
            for n in [t, *(x for x in ast.walk(t) if isinstance(x, ast.ClassDef))]:
                names = [x.name for x in n.body if isinstance(x, (ast.FunctionDef, ast.ClassDef)) and not any(isinstance(d, ast.Attribute) for d in x.decorator_list)]
                twice += [f"{os.path.basename(f)}: {x}" for x in set(names) if names.count(x) > 1]
        self.assertEqual(twice, [])

    def test_kein_name_doppelt_vergeben(self):
        """Eine zweite Festlegung am Ende einer Datei überschreibt die erste, ohne dass es jemand merkt"""
        import ast
        folder, bad = os.path.dirname(WA.__file__), []
        for n in sorted(x for x in os.listdir(folder) if x.endswith(".py")):
            with open(os.path.join(folder, n), encoding="utf-8") as f:
                body = ast.parse(f.read()).body
            seen = set()
            for x in body:
                names = [x.name] if isinstance(x, (ast.FunctionDef, ast.ClassDef)) else [y.id for t in x.targets for y in ast.walk(t) if isinstance(y, ast.Name) and isinstance(y.ctx, ast.Store)] if isinstance(x, ast.Assign) else []
                bad += [f"{n}: {y}" for y in names if y in seen]
                seen.update(names)
        self.assertEqual(bad, [])


class Knoepfe(unittest.TestCase):
    def test_jede_adresse_nur_einmal(self):
        """Eine doppelt vergebene Adresse verdrängte den Prüfsatz, und die Seite „Fertig“ blieb leer. Python meldet doppelte Schlüssel nicht"""
        import ast
        with open(WA.__file__, encoding="utf-8") as f:
            tree = ast.parse(f.read())
        bad = []
        for d in ast.walk(tree):
            if isinstance(d, ast.Dict):
                keys = [ast.unparse(k) for k in d.keys if isinstance(k, (ast.Constant, ast.Tuple))]
                bad += [k for k in set(keys) if keys.count(k) > 1]
        self.assertEqual(bad, [])

    def test_kein_knopf_ohne_wirkung(self):
        """Beim Umbau gingen zwei Knöpfe verloren: Sie standen da, aber ein Klick tat nichts"""
        import re
        web = os.path.join(os.path.dirname(WA.__file__), "web")
        with open(os.path.join(web, "index.html"), encoding="utf-8") as f:
            ids = re.findall(r'<button[^>]*\bid="([^"]+)"', f.read())
        with open(os.path.join(web, "app.js"), encoding="utf-8") as f:
            js = f.read()
        many = r"(mode|ui|tab|view|save|test|drop|nt|sv|wh|hear|simple-tv)-\w+|past-(list|wall)|vs-[ab]|wz-(de|en)|start|update|selftest|bugreport"      # in Schleifen oder als Absenden verbunden
        self.assertGreater(len(ids), 100)
        self.assertEqual([i for i in ids if f'$("{i}").addEventListener' not in js and f'$("{i}").onclick' not in js and not re.fullmatch(many, i)], [])


if __name__ == "__main__":
    main()
