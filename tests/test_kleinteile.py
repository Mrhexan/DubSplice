"""Dialog-Kontrolle, Auffrischen, DVD-Zeiten und die Browser-Schnittstelle."""
import json
import os
import re
import threading
import urllib.error
import urllib.request
from unittest import main, mock

import numpy as np
from hilfe import SR, Fall, film, rich_file
from dubsync import control as CT, dvd, restore as RS, webapp as WA


def talk(seed=0, dur=600):
    """Verlauf „spricht jemand?“ mit Szenen und Sätzen."""
    rng, p, t = np.random.default_rng(seed), np.zeros(int(dur * CT.HZ), np.float32), 2.0
    while t < dur - 5:
        n = rng.uniform(0.5, 3.0)
        p[int(t * CT.HZ):int((t + n) * CT.HZ)] = 0.95
        t += n + (rng.uniform(5, 15) if rng.random() < 0.08 else rng.uniform(0.3, 2.0))
    return p


class Dialoge(Fall):
    whole = [dict(src="de", a=0.0, b=600.0, d=0.0)]

    def test_guter_film_ohne_meldung(self):
        p = talk()
        self.assertEqual(CT.dialogs(p, np.roll(p, 4), self.whole), [])          # Sprecher setzen 0,13 s später ein: normal

    def test_versetzter_dialog(self):
        p = talk()
        for lag in (0.8, -0.8):
            with self.subTest(lag):
                segs = [dict(src="de", a=0.0, b=200.0, d=0.0), dict(src="de", a=200.0, b=245.0, d=-lag), dict(src="de", a=245.0, b=600.0, d=0.0)]
                r = CT.dialogs(p, p, segs)
                self.assertEqual(len(r), 1)
                self.assertAlmostEqual(r[0]["lag"], lag, delta=0.1)
                self.assertTrue(r[0]["a"] < 222 < r[0]["b"])

    def test_fehlende_stimmen(self):
        p, q = talk(), talk()
        p[int(300 * CT.HZ):int(330 * CT.HZ)] = 0.95
        q[int(300 * CT.HZ):int(330 * CT.HZ)] = 0
        self.assertEqual(len(CT.silent(p, q, self.whole)), 1)


class Luecken(Fall):
    """Eine Szene von 20 s fehlt; ihr Ton kommt in der anderen Fassung noch einmal vor."""

    def setUp(self):
        super().setUp()
        x = film(9)[0][::6]                                     # 8 kHz
        self.E = x
        cut = lambda a, b: x[int(a * 8000):int(b * 8000)]
        self.far = np.concatenate([cut(60, 80), cut(0, 60), cut(80, 150)])       # derselbe Ton an ganz anderer Stelle
        self.segs = [dict(src="de", a=0.0, b=60.0, d=20.0), dict(src="en", a=60.0, b=80.0), dict(src="de", a=80.0, b=150.0, d=0.0)]

    def find(self, G, segs, picture=None):
        return CT._find((self.E, G), len(G) / 8000, segs, 60.0, 80.0, picture)

    def test_gleiche_musik_in_anderer_szene(self):
        self.assertIsNone(self.find(self.far, self.segs))                         # ohne Bild: kein Beweis
        self.assertIsNone(self.find(self.far, self.segs, lambda a, b, d: 0.1))    # Bild widerspricht

    def test_bild_bestaetigt(self):
        a, b, d = self.find(self.far, self.segs, lambda a, b, d: 0.9)
        self.assertAlmostEqual(d, -60.0, delta=0.002)
        self.assertGreater(b - a, 15)

    def test_genau_in_der_luecke(self):
        a, b, d = self.find(self.E, [dict(s, d=0.0) if s["src"] == "de" else s for s in self.segs])
        self.assertAlmostEqual(d, 0.0, delta=0.002)
        self.assertEqual((a, b), (60.0, 80.0))


class Auffrischen(Fall):
    def test_kein_versatz_und_weniger_rauschen(self):
        rng, t = np.random.default_rng(0), np.arange(30 * SR) / SR
        on = np.sin(2 * np.pi * 0.2 * t)
        s = 0.2 * np.sin(2 * np.pi * 440 * t) * (on > 0)
        x = (s + rng.standard_normal(len(t)) * 0.003).astype(np.float32)[:, None]
        for level, least in (("light", 5), ("strong", 9)):
            y = RS.denoise(x, SR, level)
            self.assertEqual(x.shape, y.shape)
            db = lambda m: 20 * np.log10(y[m].std() / x[m].std())
            self.assertLess(abs(db(on > 0.3)), 0.2)
            self.assertLess(db(on < -0.3), -least)
            a, b = x[SR:9 * SR, 0], y[SR:9 * SR, 0]
            c = np.fft.irfft(np.fft.rfft(b) * np.conj(np.fft.rfft(a)))
            self.assertEqual(int(np.argmax(c)), 0)


class Dvd(Fall):
    def test_zeitangaben(self):
        self.assertAlmostEqual(dvd._time(bytes([0x01, 0x30, 0x15, 0x52])), 5415 + 12 / 25)
        self.assertAlmostEqual(dvd._time(bytes([0x01, 0x30, 0x15, 0xD2])), (5415 + 12 / 30) * 1.001)

    def test_kein_dvd_ordner(self):
        self.assertFalse(dvd.is_dvd(self.dir))
        with self.assertRaises(dvd.DvdError):
            dvd.convert(self.dir)


class Browser(Fall):
    def setUp(self):
        super().setUp()
        env = mock.patch.dict(os.environ, APPDATA=self.path("app"))
        env.start()
        self.addCleanup(env.stop)
        self.srv = WA.make_server(0)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)

    def ask(self, path, data=None, **head):
        rq = urllib.request.Request(f"http://127.0.0.1:{self.srv.server_port}/api/{path}", None if data is None else json.dumps(data).encode(),
                                    dict({"X-DubSync": self.srv.key}, **head))
        try:
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(rq, timeout=20) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def test_schutz(self):
        self.assertEqual(self.ask("config")[0], 200)
        self.assertEqual(self.ask("config", **{"X-DubSync": "falsch"})[0], 403)
        self.assertEqual(self.ask("config", Host="boese.example")[0], 403)

    def test_bild_fuer_den_filmstreifen(self):
        q = self.path("q.mkv")
        rich_file(q, self.dir)
        self.assertEqual(WA.still(q, 2)[:2], b"\xff\xd8")             # JPEG
        for path, t in ((q, 999), (q, "x"), (self.path("fehlt.mkv"), 1)):
            with self.assertRaises(WA.Problem):
                WA.still(path, t)

    def test_oberflaeche_vollstaendig(self):
        """Jedes Element, das app.js anspricht, muss es in der Seite genau einmal geben."""
        read = lambda n: open(os.path.join(WA.WEB, n), encoding="utf-8").read()
        ids = re.findall(r'id="([^"]+)"', read("index.html"))
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(set(re.findall(r'\$\("([\w-]+)"\)', read("app.js"))) - set(ids), set())

    def test_suche(self):
        os.makedirs(self.path("Filme", "Tief"))
        open(self.path("Filme", "Tief", "The.Hit.Man.1991.mkv"), "w").close()
        r = self.ask("search?q=hit%20man&path=" + urllib.request.pathname2url(self.path("Filme")))[1]
        self.assertEqual([(f["name"], f["where"]) for f in r["files"]], [("The.Hit.Man.1991.mkv", "Tief")])

    def test_ungueltige_auftraege(self):
        q = self.path("q.mkv")
        rich_file(q, self.dir)
        for d, text in ((dict(en_path=q, de_path=q), "dieselbe"), (dict(en_path=q, de_path=self.path("x.mkv")), "gibt es nicht"),
                        (dict(en_path=q, de_path=q, de_track=1, fmt="xx"), "Ungültige")):
            code, r = self.ask("add", d)
            self.assertEqual(code, 400)
            self.assertIn(text, r["error"])


if __name__ == "__main__":
    main()
