"""Untertitel im Editor: anlegen, ändern, teilen, zurücknehmen, speichern und in den fertigen Film schreiben."""
import json
import os
from fractions import Fraction
from unittest import main, mock

import numpy as np
from hilfe import SR, Fall, ff, film, job, run, write
from dubsplice import output as O, ownsubs as OSU, webapp as WA


class Baustein(Fall):
    def test_nur_brauchbares(self):
        """Unsinn aus fremden Projektdateien zählt nicht, Nummern kommen einmal vor"""
        self.assertIsNone(OSU.clean("kaputt"))
        self.assertIsNone(OSU.clean(dict(rows=3)))
        rows = [None, {}, dict(a="1", b=2), dict(a=5, b=5), dict(a=float("nan"), b=9), dict(id=1, a=9, b=11, text="B"), dict(id=1, a=1, b=3, text=" A \n\n  a "), dict(id=True, a=20, b=500, text="x" * 900)]
        s = OSU.clean(dict(lang="../de", only=1, rows=rows), 100.0)
        self.assertEqual((s["lang"], s["only"], [r["text"][:3] for r in s["rows"]]), ("", True, ["A\na", "B", "xxx"]))
        self.assertEqual(len({r["id"] for r in s["rows"]}), 3)
        self.assertEqual((s["rows"][2]["b"], len(s["rows"][2]["text"])), (80.0, 500))

    def test_zum_schreiben(self):
        """Leere Zeilen fallen weg, Überschneidungen enden vorher"""
        s = dict(lang="de", only=False, rows=[dict(id=1, a=1.0, b=4.0, text="eins", was=""), dict(id=2, a=3.0, b=5.0, text="zwei", was=""), dict(id=3, a=6.0, b=7.0, text="", was="")])
        self.assertEqual(OSU.cues(s), [(1.0, 2.96, "eins"), (3.0, 5.0, "zwei")])
        self.assertEqual(O.parse_srt(O.srt_text(OSU.cues(s))), OSU.cues(s))


class Editor(Fall):
    def queue(self, **k):
        q = WA.Queue()
        d = dict(segs=[dict(src="de", a=0.0, b=50.0, d=0.0), dict(src="en", a=50.0, b=60.0, d=0.0), dict(src="de", a=60.0, b=100.0, d=0.0)], job=job("a", "b", "c", ref_lang="en", adj_lang="de"), an="Deutsch", rn="Englisch",
                 res=dict(E_dur=100.0, G_dur=100.0, ratio=Fraction(1), plan=[]), frames=dict(en_off=0.5), checks=[])
        d["res"].update(k)
        q.review = d
        q._show = lambda d: dict(subs=d["res"].get("own_subs"), mine=WA.Queue._mine(d))
        return q

    def test_schreiben_teilen_zurueck(self):
        q = self.queue()
        self.assertRaises(WA.Problem, q.edit, dict(what="cue", a=1, b=2, text="zu früh"))                  # erst muss jemand beginnen
        q.edit(dict(what="cues", start="empty"))
        q.edit(dict(what="cue", a=10.0, b=14.0, text="Eins zwei drei vier"))
        s = q.edit(dict(what="cue", a=5.0, b=7.0, text="Davor"))["subs"]["rows"]
        self.assertEqual([(r["id"], r["text"]) for r in s], [(2, "Davor"), (1, "Eins zwei drei vier")])
        s = q.edit(dict(what="uncut", id=1, t=12.0))["subs"]["rows"]
        self.assertEqual([(r["a"], r["b"], r["text"]) for r in s[1:]], [(10.0, 12.0, "Eins zwei"), (12.0, 14.0, "drei vier")])
        self.assertRaises(WA.Problem, q.edit, dict(what="uncut", id=1, t=50.0))
        self.assertRaises(WA.Problem, q.edit, dict(what="cue", id=99, text="x"))
        self.assertRaises(WA.Problem, q.edit, dict(what="cue", id=1, a=8.0, b=8.0))
        x = q.edit(dict(what="uncue", id=2))
        self.assertEqual((len(x["subs"]["rows"]), x["mine"]), (2, []))                                      # sie stehen nicht einzeln unter „Änderungen“
        self.assertEqual(q.subs_text()["text"].splitlines()[1], "00:00:10,500 --> 00:00:12,460")          # Zeit der Videodatei
        with mock.patch.object(q, "_check_now"):
            self.assertEqual(len(q.undo()["subs"]["rows"]), 3)
            for _ in range(5):
                last = q.undo() if q.review["_undo"] else last
        self.assertIsNone(last["subs"])

    def test_anfaenge(self):
        """Aus den Stellen im Original, aus dem Film und aus einer Datei"""
        q = self.queue()
        self.assertRaises(WA.Problem, q.edit, dict(what="cues", start="said"))                             # noch nicht fertig mitgeschrieben
        q.review["_captions"] = {(50.0, 60.0): [dict(a=51.0, b=53.0, text="Hallo", was="Hello")]}
        s = q.edit(dict(what="cues", start="said"))["subs"]
        self.assertEqual((s["lang"], s["only"], s["rows"][0]["was"]), ("de", True, "Hello"))
        q.review.update(_subs=[(1.5, 3.5, "<i>Hi</i>")], _subs_lang="en")
        s = q.edit(dict(what="cues", start="film"))["subs"]
        self.assertEqual((s["lang"], s["only"], s["rows"][0]["a"], s["rows"][0]["text"]), ("en", False, 1.0, "<i>Hi</i>"))
        O.write_srt([(2.5, 4.5, "Aus der Datei")], self.path("x.srt"))
        self.assertEqual(q.edit(dict(what="cues", start="file", path=self.path("x.srt")))["subs"]["rows"][0]["a"], 2.0)
        self.assertIsNone(q.edit(dict(what="cues", start="off"))["subs"])


class Auftrag(Fall):
    def test_im_fertigen_film(self):
        """Die Zeilen stehen im Projekt und kommen als Spur in den Film, mit ihren Zeiten"""
        en, de = film(3)
        a, b = write(self.path("en.flac"), en), write(self.path("de.flac"), de)
        r = run(job(a, b, self.dir, ref_lang="en", adj_lang="de", save_project=True))
        p = next(self.path("DubSplice", n) for n in os.listdir(self.path("DubSplice")) if n.endswith(".dubsplice.json"))
        with open(p, encoding="utf-8") as f:
            x = json.load(f)
        self.assertIsNone(x["own_subs"])
        x["own_subs"] = dict(lang="de", only=False, rows=[dict(id=1, a=5.0, b=8.0, text="Grüße aus dem Editor", was="")])
        with open(p, "w", encoding="utf-8") as f:
            json.dump(x, f)
        run(job(a, b, self.dir, ref_lang="en", adj_lang="de", project_file=p, save_project=True, out_name="zwei"))
        srt = [n for n in os.listdir(self.dir) if n.endswith(".srt")]
        self.assertEqual(len(srt), 1, os.listdir(self.dir))
        got = O.parse_srt(O.read_text_file(self.path(srt[0])))
        self.assertEqual(got, [(5.0, 8.0, "Grüße aus dem Editor")])
        self.assertIsNotNone(r)


if __name__ == "__main__":
    main()
