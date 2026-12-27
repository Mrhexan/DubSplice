"""Der Bericht: Ergebnis zuerst, Befunde mit Hörprobe, Einzelheiten zugeklappt, auch auf Englisch."""
import re
import unittest
from fractions import Fraction
from html.parser import HTMLParser

from hilfe import Fall
from dubsplice import report as RP, wording as WO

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
        self.assertIn("data-src='Film (1989)_Hoerproben/001.wav'", s)
        self.assertIn("mitten in Sprache (Deutsch)!", s)
        self.assertIn("Vorschlag war: Original", s)
        self.assertEqual(len(re.findall(r"<tr data-k=", s)), 4)
        self.assertIn("Hinweis &amp; mehr", s)
        ids = re.findall(r" id='([^']+)'", s)
        self.assertEqual(len(ids), len(set(ids)))
        self.assertLessEqual(set(re.findall(r"href='#([^']+)'", s)), set(ids))
        with open(WO.report(p), encoding="utf-8") as f:
            t = f.read()
        self.balanced(t)
        for x in ("To do", "Cut list", "Speech in the original, none in the new track"):
            self.assertIn(x, t)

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
