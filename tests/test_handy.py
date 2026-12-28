"""Kontrolle am Handy: Der Zugang ist aus, bis man ihn einschaltet, und dann eng begrenzt."""
import json
import os
import threading
import urllib.error
import urllib.request
from unittest import main, mock

from hilfe import Fall
from dubsplice import phone as PH, webapp as WA


class Handy(Fall):
    def setUp(self):
        super().setUp()
        self.srv = WA.make_server(18799)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.stop)
        with mock.patch.object(PH, "address", return_value="127.0.0.1"):
            self.r = WA._phone(self.srv, dict(on=True))

    def stop(self):
        WA._phone(self.srv, dict(on=False))
        self.srv.shutdown()
        self.srv.server_close()

    def ask(self, path, key=None, data=None, **head):
        base, own = self.r["url"].split("/#")
        rq = urllib.request.Request(f"{base}/api/{path}", data=None if data is None else json.dumps(data).encode(), headers={"X-DubSplice": key or own, **head})
        try:
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(rq, timeout=10) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def test_aus_bis_man_ihn_einschaltet(self):
        self.assertEqual(WA._phone(self.srv, dict(on=False)), dict(on=False, url="", code=[]))
        with self.assertRaises(OSError):
            self.ask("state")
        old = self.r["url"]
        with mock.patch.object(PH, "address", return_value="127.0.0.1"):
            self.assertNotEqual(WA._phone(self.srv, dict(on=True))["url"].split("#")[1], old.split("#")[1])
        with mock.patch.object(PH, "address", return_value=None), self.assertRaisesRegex(WA.Problem, "WLAN"):
            WA._phone(self.srv, dict(on=True))

    def test_nur_die_kontrolle(self):
        self.assertEqual(self.ask("state")[0], 200)
        for p in ("browse", "search", "inspect", "tech", "setup", "bugreport", "project", "stock", "phone"):
            self.assertEqual(self.ask(p)[0], 403, p)
        for p in ("add", "quit", "key", "setup", "open", "history_open", "history_drop", "update_load", "report_send", "clean_drop", "phone", "server"):
            self.assertEqual(self.ask(p, data={})[0], 403, p)
        # Auch eine Ablehnung liest die Anfrage zu Ende: Windows brach die Verbindung sonst manchmal ab, und niemand sah die Begründung
        for n in (1000, 200000):
            self.assertEqual(self.ask("add", data=dict(x="y" * n))[0], 403)
        self.assertLessEqual({k for k in WA.ON_PHONE}, {k for _, k in WA.ROUTES})
        self.assertEqual(self.ask("state", key=self.srv.key)[0], 403)            # der Schlüssel des Rechners gilt dort nicht
        self.assertEqual(self.ask("state", Host="boese.test")[0], 403)

    def test_ohne_ordner_und_zugaenge(self):
        c = self.ask("config")[1]
        self.assertTrue(c["phone"])
        self.assertEqual((c["last_dir"], c["keys"], c["servers"], c["profiles"], c["home"]["out"]), ("", [], [], {}, ""))
        self.assertEqual(WA._no_folders(dict(a="/Users/x/Filme/a.mkv", b=["C:\\Filme\\b.mkv", "Anfang/Ende"], n=3)), dict(a="a.mkv", b=["b.mkv", "Anfang/Ende"], n=3))

    def test_beide_geraete_auf_demselben_stand(self):
        q = self.srv.queue
        q.review, q.pending = dict(_no=4), dict(id=7, kind="review", job=1, view=dict(no=4, stand=None))
        said = [["a:1", dict(kind="ok", t=1.0, title="x")]]
        self.assertEqual(self.ask("stand", data=dict(id=7, said=said, later=[], marks=[2.5], notes=[dict(t=3.0, text="Satz fehlt")])), (200, dict(no=5)))
        self.assertEqual((q.pending["view"]["no"], q.pending["view"]["stand"]), (5, dict(said=said, later=[], marks=[2.5], notes=[dict(t=3.0, text="Satz fehlt")])))
        self.assertEqual(self.ask("stand", data=dict(id=6, said=said, later=[], marks=[]))[0], 400)       # eine andere Kontrolle
        self.assertEqual(self.ask("stand", data=dict(id=7, said="x", later=[], marks=[]))[0], 400)
        q.review = q.pending = None

    def test_schaltet_sich_ab(self):
        self.srv.phone._asked -= WA.PHONE_IDLE + 1
        p = self.srv.phone
        p.service_actions()
        self.assertIsNone(self.srv.phone)

    def test_code(self):
        m = PH.code("http://192.168.178.123:8819/#" + "x" * 24)
        self.assertEqual({len(r) for r in m} | {len(m)}, {37})
        self.assertLessEqual({b for r in m for b in r}, {0, 1})
        self.assertEqual([r[:7] for r in m[:2]], [[1] * 7, [1, 0, 0, 0, 0, 0, 1]])
        with self.assertRaises(ValueError):
            PH.code("x" * 200)


class ImNetz(Fall):
    def test_nur_unter_dem_eigenen_namen(self):
        """Ein Server ohne Bildschirm antwortet nur unter seinem Namen, und ohne Namen startet er gar nicht erst"""
        self.assertIsNone(WA.net_server(["--browser"]))
        with mock.patch.dict(os.environ, DUBSPLICE_NAME=""), self.assertRaisesRegex(WA.Problem, "--name"):
            WA.net_server(["--listen", "127.0.0.1"])
        with mock.patch.object(WA, "PORT", 18801):
            srv = WA.net_server(["--listen", "127.0.0.1", "--name", "NAS.local"])
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(lambda: (srv.shutdown(), srv.server_close()))

        def ask(host, key=srv.key):
            rq = urllib.request.Request(f"http://127.0.0.1:{srv.server_port}/api/state", headers={"X-DubSplice": key, "Host": host})
            try:
                return urllib.request.build_opener(urllib.request.ProxyHandler({})).open(rq, timeout=10).status
            except urllib.error.HTTPError as e:
                return e.code
        self.assertEqual([ask(h) for h in ("nas.local:9000", "nas.local", "127.0.0.1:18801")], [200, 200, 200])
        self.assertEqual([ask("boese.test"), ask("nas.local.boese.test:9000"), ask("nas.local", "falsch")], [403, 403, 403])


class Rechtsklick(Fall):
    def test_eintrag_im_finder(self):
        """Anlegen, wiederfinden, nach einem Umzug anpassen, entfernen. Der echte Ordner des Benutzers bleibt unberührt"""
        from dubsplice import rightclick as RC
        if not RC.M.MAC:
            return
        f, prog = self.path("Mit DubSplice prüfen.workflow"), self.path("Programm mit Leerzeichen")
        with open(prog, "w", encoding="utf-8"):
            pass
        with mock.patch.object(RC, "folder", return_value=f), mock.patch.object(RC, "command", return_value=[prog, "--check"]):
            self.assertFalse(RC.state())
            RC.set_to(True)
            self.assertTrue(RC.state())
            self.assertEqual(RC._entry()[:3], [prog, "--check", "$1"])
            with mock.patch.object(RC, "command", return_value=["/neu/DubSplice", "--check"]):
                RC.refresh()                                            # das alte gibt es noch: nichts ändern
                self.assertEqual(RC._entry()[0], prog)
                os.remove(prog)
                RC.refresh()
                self.assertEqual(RC._entry()[0], "/neu/DubSplice")
            RC.set_to(False)
            self.assertFalse(os.path.exists(f))

    def test_eintrag_im_explorer(self):
        import sys
        from dubsplice import rightclick as RC
        if sys.platform != "win32":
            return
        was = RC.state()
        self.addCleanup(RC.set_to, was)
        RC.set_to(True)
        self.assertTrue(RC.state())
        self.assertTrue(all(os.path.exists(x) for x in RC._entry() if x != "%1"), RC._entry())
        RC.set_to(False)
        self.assertFalse(RC.state())

    def test_datei_wird_uebergeben(self):
        """Läuft DubSplice schon, bekommt die nächste Seite die Datei, und zwar einmal"""
        f = self.path("Film.mkv")
        with open(f, "wb") as x:
            x.write(b"x")
        srv = WA.make_server(18799)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(lambda: (srv.shutdown(), srv.server_close()))
        with mock.patch.object(WA, "_running", return_value=srv.url), mock.patch.object(WA.webbrowser, "open") as show:
            WA.main(["--browser", "--check", f])
        show.assert_called_once_with(srv.url)
        rq = urllib.request.Request(f"http://127.0.0.1:{srv.server_port}/api/config", headers={"X-DubSplice": srv.key})
        ask = lambda: json.loads(urllib.request.build_opener(urllib.request.ProxyHandler({})).open(rq, timeout=20).read())["want"]
        self.assertEqual((ask(), ask()), (os.path.abspath(f), None))


if __name__ == "__main__":
    main()
