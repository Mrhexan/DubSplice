"""Film im Editor schließen und später genau dort weitermachen."""
import json
import time
from unittest import main, mock

from hilfe import Fall, film, job, movie
from dubsplice import webapp as WA


class Schliessen(Fall):
    def wait(self, q, ok, secs=90):
        end = time.time() + secs
        while not ok():
            if time.time() > end:
                self.fail("Dauert zu lange: " + "\n".join(t for _, t in q.log[-8:]))
            time.sleep(0.05)

    def test_alles_ist_wieder_da(self):
        """Schließen ohne wartenden Auftrag. Danach sind Änderungen, Lesezeichen, Antworten und Rückgängig wie vorher, auch nach einem Neustart"""
        en, de = film(5)
        j = job(movie(self.path("a.mkv"), en, 5), movie(self.path("b.mkv"), de, 5), self.path("o"), mux_mkv=True, review=True, out_name="Film", ref_lang="en", adj_lang="de")
        q = WA.Queue()
        with mock.patch.object(WA.SO, "add"):
            q.add({}, j)
            self.wait(q, lambda: q.pending)
            q.edit(dict(what="src", src="sil", a=30, b=33))
            v = q.edit(dict(what="gone", a=100, b=125))
            want, segs = v["mine"], [(s["a"], s["b"], s["src"]) for s in v["segs"]]
            q.stand(dict(id=q.pending["id"], said=[], later=[], marks=[12.5], notes=[]))
            q.aside([])
            self.wait(q, lambda: q.jobs[0]["status"] == "gemerkt" and not q.busy())
            again = WA.Queue()                              # wie nach einem Neustart des Programms
            self.assertEqual([(x["name"], x["status"], x["aside"]) for x in again.jobs], [("Film", "gemerkt", True)])
            again.resume(again.jobs[0]["id"])
            self.wait(again, lambda: again.pending)
            v = again.pending["view"]
            self.assertEqual(([m["text"] for m in v["mine"]], v["stand"]["marks"], len(v["gone"])), ([m["text"] for m in want], [12.5], 1))
            self.assertEqual([(s["a"], s["b"], s["src"]) for s in v["segs"]], segs)
            self.assertEqual(again.undo()["gone"], [])
            self.assertEqual(len(again.undo()["mine"]), 0)
            again.undo(again=True)
            again.accept()
            self.wait(again, lambda: again.jobs[0]["status"] == "fertig")
        with open(self.path("o", "DubSplice", "Film.dubsplice.json"), encoding="utf-8") as f:
            pj = json.load(f)
        self.assertNotIn("left", pj)
        self.assertIn("sil", [s["src"] for s in pj["segs"]])

    def test_offener_film_kommt_zuerst(self):
        """„Weiter bearbeiten“ öffnet sofort und reiht sich deshalb vor wartende Analysen"""
        q = WA.Queue()
        q.start = lambda: None
        q.jobs = [dict(id=1, status="läuft"), dict(id=2, status="wartet"), dict(id=3, status="gemerkt", aside=True), dict(id=4, status="gemerkt", aside=False)]
        q.resume(3)
        self.assertEqual([(x["id"], x["status"]) for x in q.jobs], [(1, "läuft"), (3, "wartet"), (2, "wartet"), (4, "gemerkt")])
        q.resume(4)
        self.assertEqual([x["id"] for x in q.jobs], [1, 3, 2, 4])


if __name__ == "__main__":
    main()
