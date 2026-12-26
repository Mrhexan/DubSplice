"""MCP-Server: Protokoll in beiden Fassungen, nur lesen, nur bekannte Filme."""
import hashlib
import json
import os
import subprocess
import sys
import threading
import time
from unittest import main, mock

import numpy as np

from hilfe import Fall, ffmpeg, job
from dubsplice import mcp as MC, selftest as SE, store as ST

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NEW = {MC.META + "protocolVersion": "2026-07-28", MC.META + "clientCapabilities": {}}


class Zugang(Fall):
    def setUp(self):
        super().setUp()
        self.app = self.path("heim", "app")
        self.env = dict(os.environ, APPDATA=self.app, HOME=self.path("heim"), USERPROFILE=self.path("heim"), PYTHONUTF8="1")
        p = mock.patch.dict(os.environ, self.env)
        p.start()
        self.addCleanup(p.stop)
        self.film = self.path("heim", "Übung.mkv")
        os.makedirs(os.path.dirname(ST._path("x")), exist_ok=True)

    def entry(self, **more):
        e = dict(id="abc123abc123", time=time.time(), secs=9, output=self.film, report="", project="", light="gelb", why="Gut, mit einem Punkt zum Nachhören.", ref="Original.mkv", adj="Synchron.mkv", ref_lang="en", adj_lang="de",
                 start=0, dur=60.0, grade=dict(total=84, grade="gut"), segs=[dict(src="de", a=0, b=54), dict(src="en", a=54, b=60)], clip=False, hints=[],
                 diag=[dict(level=1, title="Ein Übergang liegt mitten in einem Satz", cause="Keine Pause.", advice="Anhören.", places=[[24, 24]])])
        e.update(more)
        ST._write("verlauf.json", [e, *ST._read("verlauf.json")])

    def start(self):
        p = subprocess.Popen([sys.executable, os.path.join(ROOT, "DubSplice.pyw"), "--mcp"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=self.env, cwd=self.dir)
        threading.Thread(target=p.stderr.read, daemon=True).start()
        self.addCleanup(lambda: (p.kill(), p.wait(), p.stdin.close(), p.stdout.close()))
        return p

    def put(self, p, **m):
        p.stdin.write((json.dumps(dict(jsonrpc="2.0", **m)) + "\n").encode())
        p.stdin.flush()

    def ask(self, p, method, rid=1, **params):
        self.put(p, id=rid, method=method, params=params)
        return json.loads(p.stdout.readline())

    def tool(self, p, name, **given):
        r = self.ask(p, "tools/call", name=name, arguments=given)["result"]
        return r["isError"], r["content"][0]["text"]

    def test_neues_protokoll(self):
        p = self.start()
        r = self.ask(p, "server/discover", _meta=NEW)["result"]
        self.assertEqual((r["resultType"], r["supportedVersions"][0], r["_meta"][MC.META + "serverInfo"]["name"]), ("complete", "2026-07-28", "dubsplice"))
        r = self.ask(p, "tools/list", _meta=NEW)["result"]
        self.assertGreater(r["ttlMs"], 0)
        self.assertEqual([t["name"] for t in r["tools"]], ["search_library", "library_advice", "finished_films", "film_report", "place_details", "propose_change", "check_film"])
        self.assertEqual([t["name"] for t in r["tools"] if not t["annotations"]["readOnlyHint"]], ["propose_change"])
        self.assertFalse(any("run" in t or t["annotations"]["destructiveHint"] for t in r["tools"]))
        r = self.ask(p, "tools/call", _meta=NEW, name="finished_films")["result"]
        self.assertEqual((r["resultType"], r["isError"], r["content"][0]["text"]), ("complete", False, "Kein fertiger Film gefunden."))
        e = self.ask(p, "tools/list", _meta={MC.META + "protocolVersion": "1900-01-01"})["error"]
        self.assertEqual((e["code"], e["data"]["requested"]), (-32022, "1900-01-01"))

    def test_altes_protokoll_und_fehler(self):
        p = self.start()
        r = self.ask(p, "initialize", protocolVersion="2025-06-18", capabilities={}, clientInfo=dict(name="x", version="1"))["result"]
        self.assertEqual(r["protocolVersion"], "2025-06-18")
        self.put(p, method="notifications/initialized")                 # darauf folgt keine Antwort
        self.assertEqual(self.ask(p, "ping", 7), dict(jsonrpc="2.0", id=7, result={}))
        self.assertNotIn("resultType", self.ask(p, "tools/list")["result"])
        self.assertEqual(self.ask(p, "gibt/es/nicht")["error"]["code"], -32601)
        self.assertEqual(self.ask(p, "tools/call", name="delete_all")["error"]["code"], -32602)
        p.stdin.write(b"kein json\n[]\n")
        p.stdin.flush()
        self.assertEqual([json.loads(p.stdout.readline())["error"]["code"] for _ in "ab"], [-32700, -32600])
        for given, part in ((dict(limit=0), "Bereichs"), (dict(limit="3"), "falsche Art"), (dict(boese=1), "gibt es nicht")):
            bad, text = self.tool(p, "finished_films", **given)
            self.assertTrue(bad)
            self.assertIn(part, text)
        self.assertEqual(self.tool(p, "search_library")[0], True)       # ohne Bestand: ein Satz statt einer leeren Datei
        self.assertFalse(os.path.exists(os.path.join(ST.B.data_dir(), "filmbestand.sqlite")))
        p.stdin.close()
        self.assertEqual(p.wait(20), 0)
        p.stdin = open(os.devnull, "wb")

    def test_bericht_ohne_benutzernamen(self):
        self.entry()
        self.entry(id="def456def456", output=self.path("heim", "Zweiter.mkv"), grade=dict(total=40, grade="schwach"))
        p = self.start()
        self.assertLess(*(self.tool(p, "finished_films", worst_first=True)[1].index(x) for x in ("Zweiter", "Übung")))
        bad, text = self.tool(p, "film_report", film="übung")
        self.assertFalse(bad)
        for part in ("84 von 100", "Im Original geblieben: 0:00:06 (10 %)", "mitten in einem Satz (bei 0:00:24)", "Was tun: Anhören.", "Datei: ~"):
            self.assertIn(part, text)
        self.assertNotIn(self.path("heim"), text)
        self.assertIn("Mehrere Filme", self.tool(p, "film_report", film="mkv")[1])

    def test_nur_bekannte_filme(self):
        self.entry()
        with open(self.path("fremd.mkv"), "wb") as f:
            f.write(b"x")
        p = self.start()
        for x in (self.path("fremd.mkv"), "http://127.0.0.1:1/a.mkv", os.path.join(self.path("heim"), "..", "fremd.mkv")):
            self.assertIn("nur Filme aus dem Bestand", self.tool(p, "check_film", path=x)[1])
        self.assertIn("nicht erreichbar", self.tool(p, "check_film", path=self.film)[1])

    def two_tracks(self):
        en, de = SE.sample(self.path("probe"))
        ffmpeg("-i", en, "-i", de, "-map", "0:v", "-map", "1:a", "-map", "0:a", "-c", "copy", self.film)
        self.entry()

    def test_pruefen_liest_nur(self):
        self.two_tracks()
        look = lambda: (hashlib.sha256(open(self.film, "rb").read()).hexdigest(), sorted(x for x in os.listdir(os.path.dirname(self.film)) if x != "Library"), hashlib.sha256(open(ST._path("verlauf.json"), "rb").read()).hexdigest(), os.path.exists(ST._path("begutachtung.json")))
        old = look()
        p = self.start()
        self.put(p, id=5, method="tools/call", params=dict(name="check_film", arguments=dict(path="~/Übung.mkv"), _meta=dict(progressToken="t")))
        steps = []
        while "id" not in (m := json.loads(p.stdout.readline())):
            steps.append(m["params"]["progress"])
        self.assertFalse(m["result"]["isError"], m)
        self.assertRegex(m["result"]["content"][0]["text"], r"Übung.mkv: \d+ von 100")
        self.assertTrue(steps and steps == sorted(set(steps)), steps)
        self.assertEqual(look(), old)

    def test_versatz_messen(self):
        r = np.random.default_rng(1)
        x = r.normal(0, 0.1, 20 * 8000).astype(np.float32)
        late, sure = MC._lag(np.concatenate([np.zeros(800, np.float32), x[:-800]]), x)
        self.assertAlmostEqual(late, 0.1, 3)
        self.assertGreater(sure, 0.9)
        self.assertLess(MC._lag(r.normal(0, 0.1, len(x)).astype(np.float32), x)[1], 0.1)
        self.assertEqual([MC._when(t) for t in ("0:18:15", "18:15", "1095", "1:00:00,5")], [1095, 1095, 1095, 3600.5])
        for t in ("abc", "1:2:3:4", "-5", ""):
            self.assertRaises(MC.Refused, MC._when, t)

    def test_stelle_und_vorschlag(self):
        """Einzelheiten mit Bildern, dann ein Vorschlag: Er ändert nichts, bis der Benutzer ihn annimmt."""
        from dubsplice import tips as TP, webapp as WA
        from dubsplice.pipeline import run_job
        en, de = SE.sample(self.path("probe"))
        j = job(en, de, self.path("heim"), mux_mkv=True, save_project=True, out_name="Übung", film_folder=False)
        ST.add_history(j, run_job(j, lambda m: None, lambda d: None, ask=lambda q: True), 5)
        p = self.start()
        r = self.ask(p, "tools/call", name="place_details", arguments=dict(film="übung", time="0:00:10", pictures=True))["result"]
        self.assertFalse(r["isError"], r)
        text = r["content"][0]["text"]
        for part in ("Zu hören: ", "Deutsch", "Lautstärke je 2 Sekunden (neue Spur / Original)", "Bild 2: Bild der anderen Fassung"):
            self.assertIn(part, text)
        self.assertEqual([c["mimeType"] for c in r["content"][1:]], ["image/jpeg"] * 2)
        self.assertIn("reicht von", self.tool(p, "place_details", film="übung", time="2:00:00")[1])
        for bad in (dict(places=["quatsch"]), dict(places=["0:00:20-0:00:10"]), dict(settings=dict(loudness="lauter")), dict(settings=dict(out_dir="/")), dict()):
            self.assertTrue(self.tool(p, "propose_change", film="übung", reason="weil", **bad)[0], bad)
        self.assertEqual(TP.pending(), [])
        before = sorted(os.listdir(self.path("heim")))
        for _ in "ab":                                                  # zweimal derselbe Vorschlag zählt einmal
            bad, text = self.tool(p, "propose_change", film="übung", reason="Dort fehlt <b>Text</b>", places=["0:00:10-0:00:12"], settings=dict(loudness="original"))
            self.assertFalse(bad, text)
        self.assertIn("geändert ist noch nichts", text)
        self.assertEqual(sorted(os.listdir(self.path("heim"))), before)
        q = WA.Queue()
        self.addCleanup(setattr, q, "closing", True)
        self.assertEqual(q.state()["tips"], 1)
        t = WA._history()["items"][0]["tips"][0]
        self.assertEqual(t["what"], ["Von 0:00:10 bis 0:00:12 den Originalton nehmen", "Die neue Spur so laut machen wie den Originalton"])
        with mock.patch.object(q, "add", return_value=7) as add:
            self.assertEqual(q.tip(dict(id=t["id"], on=True))["id"], 7)
            new = add.call_args.kwargs["job"]
            self.assertEqual((new.boost, new.out_name), ("ref", "Übung (ergänzt)"))
            with open(new.project_file, encoding="utf-8") as f:
                self.assertTrue(any(s["src"] == "en" and s["a"] <= 10 and s["b"] >= 12 for s in json.load(f)["segs"]))
            self.assertEqual(q.state()["tips"], 0)
            self.assertRaises(WA.Problem, q.tip, dict(id=t["id"], on=True))
            TP.add(ST.history()[0], [], dict(declip="on"), "x")
            q.tip(dict(id=TP.pending()[0]["id"]))                       # ablehnen
            self.assertEqual((add.call_count, TP.pending()), (1, []))

    def test_abbrechen(self):
        """Eine abgebrochene Prüfung antwortet nicht mehr, die nächste Frage geht trotzdem."""
        self.two_tracks()
        p = self.start()
        self.put(p, id=5, method="tools/call", params=dict(name="check_film", arguments=dict(path=self.film)))
        self.put(p, id=6, method="tools/call", params=dict(name="finished_films"))
        self.put(p, method="notifications/cancelled", params=dict(requestId=5))
        self.assertEqual(json.loads(p.stdout.readline())["id"], 6)

    def test_eintrag_fuer_das_ki_programm(self):
        r = subprocess.run([sys.executable, os.path.join(ROOT, "DubSplice.pyw"), "--mcp", "--config"], capture_output=True, text=True, encoding="utf-8", env=self.env)
        d = json.loads(r.stdout)["mcpServers"]["dubsplice"]
        self.assertTrue(os.path.isfile(d["command"]) and os.path.isfile(d["args"][0]))
        self.assertEqual(d["args"][1:], ["--mcp"])


if __name__ == "__main__":
    main()
