"""Aus Rückmeldungen: sehr kurze Stücke löschen, Sprache der Referenz erkennen."""
import time
import types
import unittest
import unittest.mock

import hilfe
from dubsplice import edits as ED, quality as QL, refine as RF, store as ST, webapp as WA
from hilfe import Fall


def de(a, b, d=1.0):
    return dict(src="de", a=a, b=b, d=d)


class Kurz(Fall):
    def edit(self, segs, **q):
        w = WA.Queue()
        w.review = dict(segs=segs, _splits=[], res=dict(E_dur=100.0, G_dur=200.0))
        w._remember, w._anchor_done = lambda d: None, lambda d, fast=False: dict(edits=d["_edits"])
        return w.edit(q)["edits"]

    def test_ein_bild_genuegt(self):
        """Auch ein Stück von einem Bild Länge lässt sich löschen, aus dem Film schneiden erst ab 0,2 s"""
        segs = [de(0, 50), de(50, 50.04, 3.0), de(50.04, 100)]
        self.assertEqual(self.edit(segs, what="src", src="sil", a=50, b=50.04), [("src", 50.0, 50.04, "sil")])
        with self.assertRaises(WA.Problem):
            self.edit(segs, what="src", src="sil", a=50, b=50.01)
        with self.assertRaises(WA.Problem):
            self.edit(segs, what="gone", a=50, b=50.04)

    def test_nur_dieses_stueck(self):
        """Liegt daneben noch ein so kurzes Stück, bleibt es"""
        out = ED.set_range([de(0, 50), de(50, 50.04, 3.0), de(50.04, 50.08, 5.0), de(50.08, 100)], 50, 50.04, "sil")
        self.assertEqual([s["src"] for s in out], ["de", "sil", "de", "de"])


class Sprache(Fall):
    def run_it(self, heard, ref="en", adj="de"):
        job, warns = types.SimpleNamespace(en_path="x", ref_lang=ref, adj_lang=adj, whisper_model="small", whisper_device="auto"), []
        with unittest.mock.patch.object(QL, "language", return_value=heard):
            RF._own_language(job, dict(rel=0, duration=100.0), lambda t: None, warns)
        return job.ref_lang, len(warns)

    def test_gehoerte_sprache_gilt(self):
        """Eine MKV nennt den chinesischen Ton englisch: Die Mitschrift richtet sich nach dem, was gesprochen wird"""
        self.assertEqual(self.run_it(("zh", 0.95)), ("zh", 1))
        self.assertEqual(self.run_it(("yue", 0.9)), ("zh", 1))

    def test_unklar_bleibt(self):
        self.assertEqual(self.run_it(("zh", 0.5)), ("en", 0))
        self.assertEqual(self.run_it(("en", 0.99)), ("en", 0))
        self.assertEqual(self.run_it(None), ("en", 0))

    def test_klingt_wie_die_andere(self):
        """Klingt sie wie die Synchronfassung, ist eher die falsche Spur gewählt: nichts umstellen"""
        self.assertEqual(self.run_it(("de", 0.99)), ("en", 0))


class Schluessel(Fall):
    def test_platzhalter_ist_kein_schluessel(self):
        """Ältere Projekte nennen statt des Schlüssels drei Sterne. Damit fragte DubSplice bei DeepL an und bekam 403"""
        d = dict(en_path="a", de_path="b", en_track=0, de_track=0, out_dir="c", deepl_key="***")
        self.assertEqual(ST.job_from(d).deepl_key, "")
        self.assertEqual(ST.job_from(d, deepl_key="deepseek:x").deepl_key, "deepseek:x")

    def test_nacharbeit_nimmt_den_gewaehlten_dienst(self):
        """Auch ein nachbearbeiteter Film übersetzt mit dem eingetragenen Dienst"""
        q, seen = WA.Queue(), []
        job = ST.job_from(dict(en_path="a", de_path="b", en_track=0, de_track=0, out_dir=self.dir, deepl_key="***", out_name="x"))

        def run(j, *a, **k):
            seen.append(j.deepl_key)
            raise RuntimeError("genug")
        with unittest.mock.patch.object(WA, "_translator", return_value="deepseek:abc"), unittest.mock.patch.object(WA, "run_job", run):
            q.add({}, job)
            for _ in range(100):
                if seen:
                    break
                time.sleep(0.05)
            for _ in range(100):
                if not q.busy():
                    break
                time.sleep(0.05)
        self.assertEqual(seen, ["deepseek:abc"])


if __name__ == "__main__":
    unittest.main()
