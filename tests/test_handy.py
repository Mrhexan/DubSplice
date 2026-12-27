"""Kontrolle am Handy: Der Zugang ist aus, bis man ihn einschaltet, und dann eng begrenzt."""
import json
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
        self.assertEqual(self.ask("stand", data=dict(id=7, said=said, later=[], marks=[2.5])), (200, dict(no=5)))
        self.assertEqual((q.pending["view"]["no"], q.pending["view"]["stand"]), (5, dict(said=said, later=[], marks=[2.5])))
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


if __name__ == "__main__":
    main()
