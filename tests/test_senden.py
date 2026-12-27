"""Bericht senden: Zugangscode, Ansicht vor dem Senden, Stückeln und Zusammensetzen. Ins Netz geht dabei nichts."""
import io
import os
import unittest
import urllib.error
import zipfile
from unittest import mock

from hilfe import Fall
from dubsplice import reportsend as RS, webapp as WA
from dubsplice.jobs import Job

KEY = "github_pat_" + "A1b2C3d4" * 5
CODE = "jemand/berichte:" + KEY


def pack(**files):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        for n, v in files.items():
            z.writestr(n.replace("_", "."), v)
    return b.getvalue()


class Senden(Fall):
    def test_zugangscode(self):
        self.assertEqual(RS.parse(f"  {CODE} "), ("jemand", "berichte", KEY))
        for bad in ("", KEY, "jemand/berichte", "jemand/berichte:geheim", f"../x/y:{KEY}", f"jemand/be richte:{KEY}", f"https://github.com/jemand/berichte:{KEY}"):
            with self.assertRaises(RS.SendError):
                RS.parse(bad)

    def test_hin_und_zurueck(self):
        """Ein großer Bericht kommt in Teilen an und lässt sich genau so wieder zusammensetzen. Niemand wird angeschrieben, der Schlüssel steht nirgends"""
        data, seen = pack(system_txt="Mac", protokoll_txt=os.urandom(120000).hex()), []

        def ask(path, token, body=None):
            self.assertEqual(token, KEY)
            seen.append((path, body))
            return dict(private=True) if body is None else dict(number=7)
        with mock.patch.object(RS, "_ask", ask):
            r = RS.send(CODE, data, "Ton @alle daneben", "Kim")
        self.assertEqual((r["number"], r["left"]), (7, []))
        issue, parts = seen[1][1], [b["body"] for p, b in seen[2:]]
        self.assertGreater(len(parts), 1)
        self.assertTrue(all(len(p) < 65000 for p in parts))
        self.assertIn("Kim", issue["title"])
        self.assertNotIn("@alle", issue["body"])
        self.assertNotIn(KEY, str([b for _, b in seen]))
        self.assertEqual(RS.join(parts[::-1] + ["danke!"]), data)
        with self.assertRaises(RS.SendError):
            RS.join(parts[1:])

    def test_wunsch(self):
        """Ein Wunsch geht als ein Eintrag hinaus, nur mit dem eigenen Text"""
        seen = []

        def ask(path, token, body=None):
            seen.append(body)
            return dict(private=True) if body is None else dict(number=9)
        with mock.patch.object(RS, "_ask", ask):
            self.assertEqual(RS.wish(CODE, " Dunkle\nKarte ", "Bitte @team", "Kim"), dict(number=9))
            with self.assertRaises(RS.SendError):
                RS.wish(CODE, " ")
        self.assertEqual(len(seen), 2)
        self.assertEqual((seen[1]["title"], seen[1]["labels"]), ("Wunsch: Dunkle Karte", ["Wunsch"]))
        self.assertNotIn("@team", seen[1]["body"])
        self.assertNotIn("DubSplice", seen[1]["body"])

    def test_protokoll_nach_neustart(self):
        """Nach einem Neustart steht der letzte Auftrag noch im Bericht, ohne Filmnamen und Ordner"""
        film = self.path("Geheimer Titel (1999).mkv")
        with open(self.path("Geheimer Titel (1999)_Bericht.html"), "w", encoding="utf-8") as f:
            f.write("<p>Befund</p>")
        q = WA.Queue()
        q.say("Geheimer Titel (1999).mkv: Fehler beim Lesen")
        q._remember_log(dict(_job=Job(en_path=film, en_track=0, de_path=self.path("x.avi"), de_track=0, out_dir=self.path(""), out_name="Geheimer Titel (1999)")))
        files = {f["name"]: f["text"] for f in RS.contents(WA.Queue().bugreport())}
        self.assertIn("Fehler beim Lesen", files["protokoll.txt"])
        self.assertTrue(any(n.endswith("_Bericht.html") for n in files))
        for t in [*files, *files.values()]:
            self.assertNotIn("Geheimer", t)
            self.assertNotIn(self.dir, t)

    def test_nur_an_private(self):
        with mock.patch.object(RS, "_ask", return_value=dict(private=False)) as m, self.assertRaises(RS.SendError):
            RS.send(CODE, pack(system_txt="x"))
        self.assertEqual(m.call_count, 1)                       # es wurde nichts eingetragen

    def test_zu_grosses_faellt_weg(self):
        """Das Protokoll bleibt, der größte Anhang geht zuerst"""
        data, left = RS.shrink(pack(system_txt="s", protokoll_txt="p" * 1000, gross_json=os.urandom(700000).hex(), klein_json="{}"))
        self.assertEqual(left, ["gross.json"])
        self.assertEqual([f["name"] for f in RS.contents(data)], ["system.txt", "protokoll.txt", "klein.json"])

    def test_fehler_verstaendlich(self):
        for code, word in ((401, "gilt nicht mehr"), (404, "nicht zu erreichen"), (500, "500")):
            with mock.patch.object(RS, "open_url", side_effect=urllib.error.HTTPError("u", code, "x", {}, None)), self.assertRaises(RS.SendError) as c:
                RS.test(CODE)
            self.assertIn(word, str(c.exception))
            self.assertNotIn(KEY, str(c.exception))


class Abbruch(Fall):
    def test_protokoll_nennt_schritt_und_dauer(self):
        """„Abgebrochen.“ allein sagt nichts: Wann war es, und wobei?"""
        from unittest import mock
        from dubsplice import ff, webapp as WA
        q = WA.Queue()
        j = dict(id=1, name="x", status="läuft", _job=mock.Mock(out_name="x"), progress=None)

        def run(job, log, progress, **k):
            progress(dict(step="Beide Tonspuren vergleichen", overall=0.42))
            raise ff.Cancelled()
        with mock.patch.object(WA, "run_job", side_effect=run), mock.patch.object(WA.ST, "season_ratio", return_value=None), mock.patch.object(q, "_guard"), mock.patch.object(q, "_remember_log"):
            q._run(j)
        log = "\n".join(t for _, t in q.log)
        self.assertRegex(log, r"=== x ===\n\d\d\.\d\d\.\d{4} \d\d:\d\d:\d\d")
        self.assertIn("Abgebrochen nach 0 s, bei „Beide Tonspuren vergleichen“ (42 %).", log)
        self.assertEqual(j["status"], "abgebrochen")


if __name__ == "__main__":
    unittest.main()
