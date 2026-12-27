"""Der Bericht: Ergebnis zuerst, Befunde mit Hörprobe, Einzelheiten zugeklappt, auch auf Englisch."""
import json
import os
import re
import unittest
from fractions import Fraction
from html.parser import HTMLParser
from unittest import mock

from hilfe import Fall
from dubsplice import issues as IS, oldreport as OR, overview as OV, report as RP, wording as WO

SR = 48000


class Bericht(Fall):
    def data(self, **res):
        seg = lambda a, b, src, **k: dict(k, src=src, a=a, b=b, n0=int(a * SR), n1=int(b * SR), gain=k.get("gain", 0.0), xf=0.02)
        segs = [seg(0, 600, "de", d=0.0, run=0), seg(600, 660, "en", gain=2.5, moved_in=dict(de_speech=True, moved=0.12)), seg(660, 661, "sil"), seg(661, 1200, "de", d=-60.0, run=1, level_jump=6.0)]
        plan = [dict(n_anchor=9, ncc=0.9, d_spread_ms=0.4), dict(n_anchor=0, ncc=0.1)]
        base = dict(plan=plan, ratio=Fraction(1), tempo_name="gleich", E_dur=1200.0, G_dur=1140.0, checks=[dict(id=1, a=600.0, b=660.0, title="Szene fehlt", detail="nichts gefunden", opts=[dict(key="en", label="Original"), dict(key="de", label="Synchron")], choice="de", default="en")],
                    dialog=[], silent=[(700.0, 703.0)], errors=[], final_check=dict(lines=["Länge stimmt."], problems=["Eine Spur fehlt."]), ampel=("gelb", "Gut, mit einem Punkt zum Nachhören."),
                    diagnose=[dict(level=1, title="Eine Stelle <liegt> daneben", cause="Weil.", advice="Anhören.", places=[[601.0, 640.0], [900.0, 901.0]]), dict(level=0, title="Nur zur Kenntnis", cause="", advice="", places=[])],
                    grade=dict(total=71, grade="brauchbar", full=dict(parts=[dict(name="Klang", points=62, text="etwas dumpf"), dict(name="Bild", points=None, text="")])))
        return dict(job=dict(en_path="/a/Film.mkv", de_path="/a/DE.avi"), rn="Englisch", an="Deutsch", ea="AC3", da="MP3", fmt="AC3", layout="stereo", sr=SR, bitrate="192k", res=dict(base, **res), segs=segs, warns=["Hinweis & mehr"],
                    previews=[(1, self.path("Film (1989)_Hoerproben/001.wav"))], out="/a/Film (1989).mkv", n_out=1200 * SR, n_forced=0, secs=90.0)

    def page(self, d):
        p = self.path("Film_Bericht.html")
        RP.write(p, d)
        with open(p, encoding="utf-8") as f:
            return p, f.read()

    def balanced(self, s):
        class P(HTMLParser):
            open_ = []

            def handle_starttag(self, t, a):
                if t not in WO._Page.VOID:
                    self.open_.append(t)

            def handle_endtag(self, t):
                assert self.open_ and self.open_[-1] == t, (t, self.open_[-3:], self.getpos())
                self.open_.pop()
        q = P()
        q.open_ = []
        q.feed(s)
        self.assertEqual(q.open_, [])

    def test_aufbau(self):
        """Note und Befund mit Hörprobe stehen vorn, Nummern der Leiste führen zu ihnen, Fremdes ist maskiert"""
        p, s = self.page(self.data())
        self.balanced(s)
        self.assertIn("<strong>71</strong>", s)
        self.assertIn("Eine Stelle &lt;liegt&gt; daneben", s)
        self.assertLess(s.index("id='b1'"), s.index("id='schnitt'"))
        self.assertIn("href='#b1'", s)
        self.assertIn("href='#c4'", s)                       # Stelle ohne Hörprobe führt zur Zeile der Schnittliste
        self.assertIn("data-src='Film (1989)_Hoerproben/001.wav'", s)
        self.assertIn("mitten in Sprache (Deutsch)!", s)
        self.assertIn("Vorschlag war: Original", s)
        self.assertEqual(len(re.findall(r"<tr id=.c\d+. data-k=", s)), 4)
        self.assertIn("Hinweis &amp; mehr", s)
        ids = re.findall(r" id='([^']+)'", s)
        self.assertEqual(len(ids), len(set(ids)))
        self.assertLessEqual(set(re.findall(r"href='#([^']+)'", s)), set(ids))
        with open(WO.report(p), encoding="utf-8") as f:
            t = f.read()
        self.balanced(t)
        for x in ("To do", "Cut list", "Speech in the original, none in the new track"):
            self.assertIn(x, t)

    def test_alter_bericht(self):
        """Ein Bericht im alten Aussehen wird aus sich, Projekt und Verlauf neu gezeichnet. Passt das Projekt nicht dazu, bleibt er, wie er ist."""
        row = lambda n, a, b, text, wav="": f"<tr class='de'><td>{n}</td><td>Deutsch</td><td>{a}</td><td>{b}</td><td>1 s</td><td>{text}</td><td></td><td class='ok'>hoch</td><td>{wav}</td></tr>"
        old = ("<!DOCTYPE html><html><head><title>DubSync 2.9 – Bericht</title></head><body><dl><dt>Ergebnis</dt><dd>x</dd><dt>Referenz (Englisch)</dt><dd>/a/en.mkv<br>AC3 5.1</dd><dt>Angepasst (Deutsch)</dt><dd>/a/de.avi<br>MP3 Stereo</dd>"
               "<dt>Zielformat</dt><dd>AC3 (Dolby Digital), stereo, 48000 Hz, 192k</dd><dt>Länge</dt><dd>-</dd><dt>Lautheit</dt><dd>neue Spur -24,1 LUFS · Englisch -23,0 LUFS</dd><dt>Eingefügt (Englisch)</dt><dd>1 Stück, zusammen 2 s</dd><dt>Dauer der Verarbeitung</dt><dd>2.5 min</dd></dl>"
               "<h2>Kontrolle der fertigen Datei</h2><ul><li class='ok'>✓ Alles da &amp; gut</li></ul><h2>Dialog-Kontrolle</h2><table><tr><th>von</th></tr><tr><td>0:00:05</td><td>0:00:07</td><td>Dialog zu spät</td><td></td></tr></table>"
               "<h2>Nicht verwendete Teile der angepassten Fassung</h2><p>Keine</p><h2>Schnittliste</h2><table><tr><th>#</th></tr>" + row(1, "0:00:00.000", "0:00:10.000", "erstes") + row(2, "0:00:10.000", "0:00:20.000", "zweites<br><b>bitte anhören</b>", '<audio src="h/2.wav"></audio>') + "</table></body></html>")
        os.makedirs(self.path("h"))
        p, pj = self.path("Alt_Bericht.html"), self.path("Alt.dubsplice.json")
        for f, t in ((p, old), (self.path("h/2.wav"), "x")):
            with open(f, "w", encoding="utf-8") as g:
                g.write(t)

        def project(*ab):
            with open(pj, "w", encoding="utf-8") as f:
                json.dump(dict(job=dict(en_path="/a/en.mkv", de_path="/a/de.avi", ref_lang="en", adj_lang="de"), ratio=[1, 1], plan=[], E_dur=20.0, G_dur=20.0, segs=[dict(src="de", a=a, b=b, d=0.0) for a, b in ab]), f)
        e = dict(report=p, project=pj, output="/a/Alt (1980).mkv", diag=[dict(level=2, title="Zu tun", cause="", advice="", places=[[11.0, 12.0]])], grade=dict(total=55, grade="schwach"), light="rot", why="x")
        project((0.0, 9.0), (9.0, 20.0))
        self.assertFalse(OR.refresh(e))
        with open(p, encoding="utf-8") as f:
            self.assertEqual(f.read(), old)
        project((0.0, 10.0), (10.0, 20.0))
        self.assertTrue(OR.refresh(e))
        with open(p, encoding="utf-8") as f:
            s = f.read()
        self.balanced(s)
        for x in ("<strong>55</strong>", "Alles da &amp; gut", "Dialog zu spät", "zweites", "data-src='h/2.wav'", "-24,1 LUFS", "AC3 5.1", "Alt <span>1980</span>"):
            self.assertIn(x, s)
        self.assertFalse(OR.refresh(e))                       # schon neu

    def test_vorher_nachher(self):
        """Derselbe Befund mit anderen Zahlen gilt nicht als neu. Hat sich nichts geändert, fehlt der Abschnitt"""
        d = self.data()
        t = d["res"]["diagnose"][0]["title"] = "An 3 Stellen fehlen Stimmen"
        d["before"] = dict(total=54, titles=["An einer Stelle fehlen Stimmen", "Die Spur rauscht deutlich"], time="26.12.2026, 21:19")
        _, s = self.page(d)
        self.balanced(s)
        box = s[s.index("id='vorher'"):s.index("id='note'")]
        for x in ("<span>54</span><b>71</b>", "Behoben", "Die Spur rauscht deutlich"):
            self.assertIn(x, box)
        self.assertNotIn("Neu dazugekommen", box)
        d["before"] = dict(total=71, titles=[t], time="x")
        self.assertNotIn("id='vorher'", self.page(d)[1])

    def test_lesezeichen(self):
        """Lesezeichen kommen in den fertigen Bericht, werden ersetzt statt verdoppelt und verschwinden wieder ganz"""
        p, s = self.page(self.data())
        read = lambda: open(p, encoding="utf-8").read()
        RP.pins(p, [dict(t=75.0, note="Tür <klemmt>")])
        RP.pins(p, [dict(t=75.0, note="Tür <klemmt>"), dict(t=90.0, note="")])
        t = read()
        self.balanced(t)
        self.assertEqual((t.count("id='pins'"), t.count("Tür &lt;klemmt&gt;"), t.count("0:01:30")), (1, 1, 1))
        RP.pins(p, [])
        self.assertEqual(read(), s)
        f = self.path("Film.mkv")
        with open(f, "w") as g:
            g.write("x")
        with mock.patch.object(IS.ST, "_read", lambda n: box), mock.patch.object(IS.ST, "_write", lambda n, x: box.__setitem__(slice(None), x)):
            box = []
            self.assertEqual(IS.pins(f, [dict(t=9, note=" b  c "), dict(t=3)]), [dict(t=3.0, note=""), dict(t=9.0, note="b c")])
            self.assertEqual((IS.seen(f, 61.26), IS.seen(f), len(IS.pins(f))), (61.3, 61.3, 2))
            self.assertEqual((IS.seen(f, 0), IS.memo(f)), (0, ""))

    def test_uebersicht(self):
        """Offenes zuerst, dann die schwächste Note. Ordner stehen nicht auf der Seite, Testclips und fehlende Dateien auch nicht"""
        rows = []
        for i, (n, total, level) in enumerate((("Gut (1990).mkv", 90, 0), ("Offen (1980).mkv", 85, 1), ("Schwach (1970).mkv", 40, 0), ("Weg (1960).mkv", 50, 0), ("Clip.mkv", None, 0))):
            p = self.path(n)
            if "Weg" not in n:
                open(p, "w").close()
            rows.append(dict(id=str(i), output=p, clip="Clip" in n, there="Weg" not in n, time=1e9, dur=100.0, adj_lang="de", grade=dict(total=total, grade="x") if total else None, segs=[dict(a=0, b=25, src="en"), dict(a=25, b=100, src="de")], diag=[dict(level=level, title="Ein <Befund>", cause="", advice="", places=[])]))
        with mock.patch.object(OV.ST, "history", lambda: rows):
            r = OV.write(self.path("alle.html"))
        self.assertEqual((r["films"], r["open"]), (3, 1))
        with open(r["report"], encoding="utf-8") as f:
            s = f.read()
        self.balanced(s)
        self.assertLess(s.index("Offen"), s.index("Schwach</b>"))
        self.assertLess(s.index("Schwach</b>"), s.index("Gut</b>"))
        self.assertIn("Ein &lt;Befund&gt;", s)
        self.assertIn("25 %", s)
        self.assertNotIn(os.path.dirname(r["report"]), s)
        with mock.patch.object(OV.ST, "history", lambda: []), self.assertRaises(ValueError):
            OV.write(self.path("leer.html"))

    def test_wenig_daten(self):
        """Ohne Note, Befunde, Prüfpunkte und Kontrolle bleibt die Seite vollständig"""
        d = self.data(grade=None, diagnose=[], checks=[], final_check=None, silent=[], ampel=("grün", "Alles in Ordnung, nichts zu tun."))
        d["warns"], d["previews"] = [], []
        _, s = self.page(d)
        self.balanced(s)
        self.assertNotIn("id='note'", s)
        self.assertIn("Alle Dialoge passen zum Original.", s)
        self.assertIn("Alles in Ordnung", s)


if __name__ == "__main__":
    unittest.main()
