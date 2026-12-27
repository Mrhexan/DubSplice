"""Homebrew und Scoop zeigen auf dieselbe Fassung wie die Update-Suche."""
import json
import os
import re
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
        self.assertEqual([re.search(rf'^  {k} "([^"]+)"', c, re.M)[1] for k in ("version", "sha256", "url")], [v["version"], b["mac-arm64"]["sha256"], b["mac-arm64"]["url"]])


if __name__ == "__main__":
    unittest.main()
