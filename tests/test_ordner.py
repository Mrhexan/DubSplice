"""Viele Filme: Paare finden, Ordner überwachen, Zielordner, MP4, Prüfsummen, Medienserver, Warteschlange."""
import hashlib
import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest import main, mock

from hilfe import Fall, ffmpeg, rich_file
from dubsplice import branding as B, ff, library as LI, store as ST, webapp as WA


class Paare(Fall):
    A = {"/a/Der.lange.Film.1994.WEB-DL.mkv": 4700, "/a/Masterminds.1997.AMZN.WEB-DL.mkv": 6000, "/a/Anderer (1997).mkv": 6010, "/a/Ohne.Partner.2001.mkv": 5000}
    B = {"/b/Lan94.avi": 5600, "/b/Ma-DaDu97.avi": 5760, "/b/Fremd (1950).avi": 4990}
    TRUE = {("/a/Der.lange.Film.1994.WEB-DL.mkv", "/b/Lan94.avi"), ("/a/Masterminds.1997.AMZN.WEB-DL.mkv", "/b/Ma-DaDu97.avi")}

    def test_der_ton_entscheidet(self):
        asked = []

        def confirm(a, b):
            asked.append((a, b))
            return "same" if (a, b) in self.TRUE else "different"
        pairs, a, b = LI.pair(list(self.A), list(self.B), confirm, lambda p: {**self.A, **self.B}[p])
        self.assertEqual({(p["ref"], p["adj"]) for p in pairs}, self.TRUE)
        self.assertTrue(all(p["sure"] for p in pairs))
        self.assertEqual((sorted(map(os.path.basename, a)), b), (["Anderer (1997).mkv", "Ohne.Partner.2001.mkv"], ["/b/Fremd (1950).avi"]))
        self.assertNotIn("/b/Fremd (1950).avi", [y for _, y in asked])          # das Jahr schließt ihn aus, der Schnelltest bleibt erspart
        self.assertEqual(LI.pair(list(self.A), list(self.B), lambda a, b: "different", lambda p: {**self.A, **self.B}[p])[0], [])

    def test_unsicher_nur_mit_passendem_namen(self):
        dur = lambda p: 5000
        self.assertEqual(LI.pair(["/a/Star Quest (1994).mkv"], ["/b/Irgendwas.avi"], lambda a, b: "unsure", dur)[0], [])
        p = LI.pair(["/a/Star Quest (1994).mkv"], ["/b/Star.Quest.1994.German.avi"], lambda a, b: "unsure", dur)[0]
        self.assertEqual([x["sure"] for x in p], [False])

    def test_ordner_lesen_und_ueberwachen(self):
        for d in ("r", "r/sub", "g"):
            os.makedirs(self.path(d))
        big = b"x" * (2 << 20)
        for n in ("r/Film.mkv", "r/sub/Zwei.mkv", "r/Serie.S01E02.mkv", "r/Film.DE-angepasst.mkv", "r/Ton.flac"):
            with open(self.path(n), "wb") as f:
                f.write(big)
        self.assertEqual([os.path.basename(x) for x in LI.films(self.path("r"))], ["Film.mkv", "Zwei.mkv"])
        w = LI.Watch(self.path("r"), self.path("g"))
        self.assertEqual(w.look(), ([], [], False))                             # könnte noch kopiert werden
        a, _, fresh = w.look()
        self.assertEqual((len(a), fresh), (2, True))
        self.assertFalse(w.look()[2])
        with open(self.path("g/Neu.avi"), "wb") as f:
            f.write(big)
            f.flush()
            w.look()
            f.write(big)
        self.assertEqual(w.look()[1], [])                                       # wächst noch
        self.assertEqual([os.path.basename(x) for x in w.look()[1]], ["Neu.avi"])


class Ziel(Fall):
    def test_zielordner(self):
        for name, want in (("Masterminds (1997)", "Masterminds (1997)"), ("Star.Quest.1994.WEB-DL.DE-angepasst", "Star Quest (1994)"), ("Sta94Vo.DE-angepasst", "Sta94Vo")):
            self.assertEqual(LI.folder_for("/x", name, "film"), os.path.join("/x", want))
        self.assertEqual(LI.folder_for("/x/Lifepod (1993)", "Lifepod (1993)", "film"), "/x/Lifepod (1993)")
        self.assertEqual(LI.folder_for("/x", "Film", ""), "/x")

    def test_pruefsumme_und_mp4(self):
        i = rich_file(self.path("a.mkv"), self.dir)
        s = LI.checksum(i["path"])
        with open(i["path"], "rb") as f, open(s, encoding="utf-8") as g:
            self.assertEqual(g.read(), f"{hashlib.sha256(f.read()).hexdigest()}  a.mkv\n")
        self.assertEqual(LI.to_mp4(i["path"], self.path("a.mp4")), [])
        m = ff.probe(self.path("a.mp4"))
        self.assertEqual((len(m["audio"]), len(m["subs"]), len(m["chapters"]), m["audio"][0]["codec"]), (2, 3, 2, "ac3"))
        self.assertAlmostEqual(m["audio"][0]["start_time"] - m["video"][0]["start_time"], i["audio"][0]["start_time"] - i["video"][0]["start_time"], delta=0.03)
        ffmpeg("-i", i["path"], "-map", "0:v", "-map", "0:a:0", "-c:v", "copy", "-c:a", "pcm_s16le", self.path("pcm.mkv"))
        self.assertRaisesRegex(RuntimeError, "Tonspuren", LI.to_mp4, self.path("pcm.mkv"), self.path("b.mp4"))

    def test_medienserver(self):
        seen = []

        class H(BaseHTTPRequestHandler):
            def do_GET(self):
                n = int(self.headers.get("Content-Length") or 0)
                seen.append((self.command, self.path, dict(self.headers), self.rfile.read(n)))
                self.send_response(401 if "falsch" in str(self.headers) else 204)
                self.end_headers()
            do_POST = do_GET

            def log_message(self, *a):
                pass
        srv = HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        url = f"http://127.0.0.1:{srv.server_port}/"
        with mock.patch.object(B, "data_dir", return_value=self.dir):
            for kind in LI.SERVERS:
                ST.save_server(dict(kind=kind, url=url, token="geheim"))
            log = []
            ST.tell_servers("/pfad/zum/Film.mkv", "grün", "Alles gut.", 120, log.append)
            self.assertEqual(len(seen), 5)
            self.assertEqual([(m, p) for m, p, *_ in seen], [("POST", "/Library/Refresh")] * 2 + [("GET", "/library/sections/all/refresh"), ("POST", "/"), ("POST", "/")])
            self.assertEqual(seen[4][3].decode(), "Film.mkv: Alles gut. (2 min)")             # Handy: reiner Text
            self.assertNotIn(b"/pfad", seen[3][3])
            self.assertEqual(json.loads(seen[3][3])["file"], "Film.mkv")
            if os.name != "nt":                 # Windows kennt diese Rechte nicht, dort schützt der Benutzerordner
                self.assertEqual(oct(os.stat(self.path("medienserver.json")).st_mode)[-3:], "600")
            self.assertNotIn("geheim", json.dumps(WA.config()["servers"]))      # der Schlüssel geht nie an den Browser
            ST.save_server(dict(kind="plex", url=""))
            self.assertEqual([x["kind"] for x in ST.servers()], ["jellyfin", "emby", "webhook", "ntfy"])
        self.assertIn("abgelehnt", LI.notify(dict(kind="plex", url=url[:-1], token="falsch"), {}))
        self.assertIn("nicht erreichbar", LI.notify(dict(kind="plex", url="http://127.0.0.1:1", token="x"), {}, 2))
        for bad in (dict(kind="plex", url="file:///etc", token="x"), dict(kind="plex", url=url), dict(kind="ftp", url=url, token="x")):
            self.assertRaises(ValueError, LI.check_server, bad)


class Reihe(Fall):
    def setUp(self):
        super().setUp()
        p = mock.patch.object(B, "data_dir", return_value=self.dir)
        p.start()
        self.addCleanup(p.stop)

    def test_reihenfolge(self):
        q = WA.Queue()
        for n in "abc":
            q.jobs.append(q._entry(WA.Job(en_path=f"/{n}.mkv", en_track=0, de_path=f"/{n}.avi", de_track=0, out_dir=self.dir, out_name=n), "wartet"))
        ids = {j["name"]: j["id"] for j in q.jobs}
        q.shift(ids["c"], -1)
        q.shift(ids["a"], -1)                                                   # steht schon vorn
        self.assertEqual([j["name"] for j in q.jobs], ["a", "c", "b"])
        q.jobs[0]["status"] = "läuft"
        q.shift(ids["c"], -1)                                                   # nicht vor den laufenden
        self.assertEqual([j["name"] for j in q.jobs], ["a", "c", "b"])
        self.assertRaises(WA.Problem, q.shift, ids["a"], 1)
        self.assertRaises(WA.Problem, q.pause, True)

    def test_kurze_stoerung_wird_wiederholt(self):
        q, tries = WA.Queue(), []

        def job(*a, **k):
            tries.append(1)
            raise RuntimeError("ffmpeg-Fehler:\nx\n/Volumes/N/a.mkv: Input/output error")
        j = q._entry(WA.Job(en_path="/a.mkv", en_track=0, de_path="/a.avi", de_track=0, out_dir=self.dir, out_name="a"), "wartet")
        q.jobs.append(j)
        with mock.patch.object(WA, "run_job", job), mock.patch.object(ff.CANCEL, "wait"):
            q.start()
            q.worker and q.worker.join(10)
        self.assertEqual((len(tries), j["status"]), (2, "Fehler"))
        self.assertFalse(LI.transient("Invalid data found when processing input"))

    def test_pause(self):
        n = []

        def work():
            while not ff.CANCEL.is_set():
                n.append(1)
                time.sleep(0.005)
        t = threading.Thread(target=work, daemon=True)
        t.start()
        time.sleep(0.1)
        ff.CANCEL.pause(True)
        time.sleep(0.1)
        k = len(n)
        time.sleep(0.2)
        self.assertEqual(len(n), k)
        ff.CANCEL.pause(False)
        time.sleep(0.1)
        self.assertGreater(len(n), k)
        ff.CANCEL.pause(True)
        ff.CANCEL.set()                                                         # Abbrechen geht auch in der Pause
        t.join(2)
        self.assertFalse(t.is_alive() or ff.CANCEL.paused)

    def test_profile_austauschen(self):
        ST.save_profile("VHS", dict(boost="ref", restore="light"))
        d = json.loads(json.dumps(ST.export_profiles()))
        ST.drop_profile("VHS")
        self.assertEqual(ST.import_profiles(d), ["VHS"])
        self.assertEqual(ST.profiles()["VHS"]["restore"], "light")
        self.assertEqual(sorted(k for k in ST.offers() if k.startswith("Vorlage")), sorted(ST.TEMPLATES))
        for bad in ({}, [], dict(program="X", profiles=dict(a={}))):
            self.assertRaises(ValueError, ST.import_profiles, bad)
        self.assertRaises(ValueError, ST.save_profile, "Vorlage: Meine", {})


if __name__ == "__main__":
    main()
