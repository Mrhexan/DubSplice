"""Homebrew und Scoop zeigen auf dieselbe Fassung wie die Update-Suche."""
import json
import os
import re
import subprocess
import sys
import unittest

HOME = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Pakete(unittest.TestCase):
    def test_gleicher_stand(self):
        """Nach jeder Veröffentlichung müssen beide mitziehen, sonst installieren sie Altes"""
        with open(os.path.join(HOME, "version.json"), encoding="utf-8") as f:
            v = json.load(f)
        with open(os.path.join(HOME, "bucket", "dubsplice.json"), encoding="utf-8") as f:
            s = json.load(f)
        with open(os.path.join(HOME, "Casks", "dubsplice.rb"), encoding="utf-8") as f:
            c = f.read()
        b = v["builds"]
        self.assertEqual((s["version"], s["architecture"]["64bit"]["url"], s["architecture"]["64bit"]["hash"], s["architecture"]["arm64"]["url"], s["architecture"]["arm64"]["hash"]),
                         (v["version"], b["windows-amd64"]["url"], b["windows-amd64"]["sha256"], b["windows-arm64"]["url"], b["windows-arm64"]["sha256"]))
        mac = re.search(r"/v([\d.]+)-", b["mac-arm64"]["url"])[1]                      # die Mac-Fassung kann später kommen als die für Windows
        self.assertEqual([re.search(rf'^  {k} "([^"]+)"', c, re.M)[1] for k in ("version", "sha256", "url")], [mac, b["mac-arm64"]["sha256"], b["mac-arm64"]["url"]])


class Module(unittest.TestCase):
    def test_jedes_modul_laedt_fuer_sich(self):
        """Importieren sich zwei gegenseitig, kommt es darauf an, welches zuerst dran ist. Es muss in jeder Reihenfolge gehen"""
        for m in ("filetools", "moretools", "soundtools", "subtools", "flows", "tracksort"):
            r = subprocess.run([sys.executable, "-W", "ignore", "-c", f"from dubsplice import {m}, filetools as F; print(len(F.TOOLS) > 35)"], cwd=HOME, capture_output=True, text=True)
            self.assertEqual(r.stdout.strip(), "True", m + r.stderr[-300:])


if __name__ == "__main__":
    unittest.main()
