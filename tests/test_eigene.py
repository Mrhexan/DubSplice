"""Eigene Tonstücke aus dem Editor: dehnen, wiederholen, kopieren, dazumischen. Vorschau und fertiger Film müssen gleich klingen."""
import json
import os
import re
from unittest import main

import numpy as np
from hilfe import SR, Fall, ff, ffmpeg, film, job, run, write
from dubsplice import clearsound as CS, ownclips as OC, webapp as WA

HZ = 8000


def tone(f, secs, sr=HZ, amp=0.5):
    return (amp * np.sin(2 * np.pi * f * np.arange(int(secs * sr)) / sr)).astype(np.float32)[:, None]


def pitch(x, sr=HZ):
    x = np.asarray(x, float).reshape(len(x), -1)[:, 0]
    return float(np.abs(np.fft.rfft(x * np.hanning(len(x)))).argmax()) * sr / len(x)


def level(x):
    return float(20 * np.log10(np.sqrt((np.asarray(x, float) ** 2).mean()) + 1e-9))


def clip(**k):
    return dict(dict(id=1, a=10.0, b=12.0, src="de", x=30.0, y=32.0, how="once", db=0.0, under=False, fi=0.0, fo=0.0), **k)


class Baustein(Fall):
    def test_nur_brauchbares(self):
        """Unsinn aus fremden Projektdateien zählt nicht"""
        bad = [None, 3, {}, clip(src="x"), clip(how="rückwärts"), clip(a="1"), clip(b=10.0), clip(y=float("nan")), clip(x=0.0, y=500.0), clip(how="stretch", b=15.0), clip(how="stretch", b=10.5), clip(a=-1.0), clip(a=True)]
        self.assertEqual(OC.clean(bad), [])
        self.assertEqual(OC.clean("kaputt"), [])
        c, = OC.clean([clip(db=99, fi=50, under=1, extra="weg")], 11.0)
        self.assertEqual(c, clip(b=11.0, db=24.0, fi=1.0, under=True))

    def test_wiederholen_ohne_knacksen(self):
        """Die Nähte dürfen weder Löcher noch Spitzen haben"""
        rng = np.random.default_rng(1)
        x = (rng.standard_normal((HZ, 2)) * 0.1).astype(np.float32)
        y = OC.repeat(x, int(5.3 * HZ), int(0.05 * HZ))
        self.assertEqual(y.shape, (int(5.3 * HZ), 2))
        e = [level(y[k:k + 400]) for k in range(400, len(y) - 800, 400)]
        self.assertLess(max(e) - min(e), 2.5)
        self.assertTrue(np.array_equal(OC.repeat(x, 100, 40), x[:100]))

    def test_dehnen_haelt_die_tonhoehe(self):
        for n in (1.3, 0.7):
            y = OC.stretched(tone(440, 2.0), int(2 * n * HZ), HZ)
            self.assertEqual(len(y), int(2 * n * HZ))
            self.assertAlmostEqual(pitch(y), 440, delta=3)
            self.assertAlmostEqual(level(y[800:-800]), level(tone(440, 2.0)), delta=1.0)

    def test_dehnen_mit_sechs_kanaelen(self):
        """Bei 5.1 bleibt jeder Kanal an seinem Platz"""
        y = OC.stretched(np.concatenate([tone(200 + 100 * k, 1.5) for k in range(6)], 1), 2 * HZ, HZ)
        self.assertEqual([round(pitch(y[:, k:k + 1]), -2) for k in range(6)], [200, 300, 400, 500, 600, 700])

    def layer(self, *cs, **k):
        src = dict(de=tone(500, 100), en=tone(300, 100))
        return OC.Layer(OC.clean(list(cs)), HZ, lambda w, i, n: src[w][i:i + n], **k)

    def test_ersetzen_und_dazumischen(self):
        base = tone(1000, 100, amp=0.25)
        y = self.layer(clip()).mix(base, 0)
        self.assertEqual([round(pitch(y[int(t * HZ):int((t + 1) * HZ)]), -1) for t in (8, 10.5, 13)], [1000, 500, 1000])
        self.assertTrue(np.array_equal(y[:10 * HZ], base[:10 * HZ]) and np.array_equal(y[12 * HZ:], base[12 * HZ:]))
        y = self.layer(clip(under=True, db=-6.0)).mix(base, 0)[int(10.5 * HZ):int(11.5 * HZ), 0]
        s = np.abs(np.fft.rfft(y * np.hanning(len(y))))
        self.assertAlmostEqual(20 * np.log10(s[500] / s[1000]), 0.0, delta=0.3)              # 0,5 um 6 dB leiser ist so laut wie 0,25
        y = self.layer(clip(fi=1.0)).mix(np.zeros_like(base), 0)
        self.assertAlmostEqual(level(y[int(10.45 * HZ):int(10.55 * HZ)]) - level(y[int(11.4 * HZ):int(11.6 * HZ)]), -6, delta=0.7)

    def test_dazu_kommt_zuletzt(self):
        """Ein unterlegtes Stück bleibt zu hören, auch wenn an derselben Stelle eines ersetzt"""
        y = self.layer(clip(under=True, src="en"), clip(id=2, a=9.0, b=13.0, x=30.0, y=34.0), clip(id=3, a=10.5, b=12.5)).mix(tone(1000, 100), 0)[11 * HZ:12 * HZ, 0]
        s = np.abs(np.fft.rfft(y * np.hanning(len(y))))
        self.assertGreater(min(s[300], s[500]), 100 * s[1000])

    def test_in_teilen_wie_am_stueck(self):
        """Der fertige Film wird in Blöcken geschrieben, das darf man nicht hören"""
        base, cs = tone(1000, 100, amp=0.25), (clip(how="stretch", b=13.0), clip(id=2, a=20.0, b=27.0, how="loop", src="en", under=True, fi=1.0, fo=1.0))
        whole, part = self.layer(*cs).mix(base, 0), []
        for k in range(0, len(base), 12345):
            part.append(self.layer(*cs).load().mix(base[k:k + 12345], k))
        self.assertTrue(np.allclose(np.concatenate(part), whole, atol=1e-6))
        moved = self.layer(*cs, shift=0.5).mix(base, 0)
        self.assertAlmostEqual(pitch(moved[int(10.0 * HZ):int(10.4 * HZ)]), 1000, delta=5)

    def test_ruhige_stelle(self):
        rng = np.random.default_rng(3)
        x = (rng.standard_normal(100 * HZ) * 0.2).astype(np.float32)
        x[40 * HZ:45 * HZ] *= 0.01
        x[70 * HZ:80 * HZ] = 0                                  # digitale Stille ist kein Grundrauschen
        a, b = OC.quiet_place(x, HZ, 10, 90, 60)
        self.assertTrue(40 <= a < b <= 45.01, (a, b))
        self.assertIsNone(OC.quiet_place(tone(50, 0.5)[:, 0], HZ, 0, 1, 0))


class Kontrolle(Fall):
    def queue(self):
        t = np.arange(100 * HZ) / HZ
        E, G = (np.sin(2 * np.pi * f * t).astype(np.float32) * 0.5 for f in (300, 500))

        class Hold:
            sound, voices = (E, G), None

            def __call__(self, segs):
                pass
        q = WA.Queue()
        q.review = dict(segs=[dict(src="de", a=0.0, b=50.0, d=0.0), dict(src="en", a=50.0, b=100.0)], res=dict(E_dur=100.0, G_dur=100.0, ratio=1.0, plan=[], dialog=[], silent=[]), control=Hold(), frames=dict(en_video="x"),
                        checks=[], rn="Englisch", an="Deutsch", job=job("a", "b", self.dir), rebuild=lambda *a: None, _dir=self.dir)
        return q

    def heard(self, q, t):
        """Tonhöhe der Hörprobe um t"""
        import io
        import wave
        with wave.open(io.BytesIO(q.sound(t))) as f:
            x = np.frombuffer(f.readframes(f.getnframes()), "<i2").reshape(-1, f.getnchannels())
            sr = f.getframerate()
        m = len(x) // 2
        return round(pitch(x[m - sr // 4:m + sr // 4], sr), -1)

    def test_kopieren_und_zuruecknehmen(self):
        q = self.queue()
        v = q.edit(dict(what="clip", a=10.0, b=14.0, at=60.0))
        c, = v["clips"]
        self.assertEqual((c["a"], c["b"], c["src"], c["x"], c["y"], c["how"], c["under"]), (60.0, 64.0, "de", 10.0, 14.0, "once", False))
        self.assertEqual((self.heard(q, 62.0), self.heard(q, 70.0)), (500, 300))
        v = q.edit(dict(what="reclip", id=c["id"], a=80.0, b=84.0, db=-3.0))
        self.assertEqual([(x["a"], x["b"], x["db"]) for x in v["clips"]], [(80.0, 84.0, -3.0)])
        self.assertEqual((self.heard(q, 62.0), self.heard(q, 82.0)), (300, 500))
        self.assertEqual([x["text"] for x in q._mine(q.review)], ["0:01:00 bis 0:01:04: Deutsch eingefügt", "Eigenes Tonstück geändert"])
        self.assertEqual(q.edit(dict(what="unclip", id=c["id"]))["clips"], [])
        self.assertEqual(len(q.undo()["clips"]), 1)
        self.assertRaises(WA.Problem, q.edit, dict(what="reclip", id=99, db=1))
        q.drop_edit("e0")                                        # die spätere Änderung am weggenommenen Stück schadet nicht
        self.assertEqual(q.review["res"]["own_clips"], [])

    def test_dehnen_und_verlaengern(self):
        q = self.queue()
        q.edit(dict(what="src", a=20.0, b=24.0, src="en"))
        v = q.edit(dict(what="stretch", t0=24.0, t=25.0, side="left"))
        c, = v["clips"]
        self.assertEqual((c["a"], c["b"], c["x"], c["y"], c["src"], c["how"]), (20.0, 25.0, 20.0, 24.0, "en", "stretch"))
        self.assertEqual((self.heard(q, 24.6), self.heard(q, 27.0)), (300, 500))
        v = q.edit(dict(what="stretch", t0=24.0, t=23.0, side="left"))      # noch einmal: ersetzt das erste, und der Nachbar füllt die Lücke
        self.assertEqual([(x["a"], x["b"]) for x in v["clips"]], [(20.0, 23.0)])
        self.assertEqual([(s["src"], s["a"], s["b"]) for s in v["pieces"]][1:3], [("en", 20.0, 23.0), ("de", 23.0, 50.0)])
        with self.assertRaisesRegex(WA.Problem, "Doppelte"):
            q.edit(dict(what="stretch", t0=23.0, t=40.0, side="left"))
        with self.assertRaisesRegex(WA.Problem, "Schere"):
            q2 = self.queue()
            q2.review["res"].update(E_dur=400.0, G_dur=400.0)
            q2.review["segs"] = [dict(src="de", a=0.0, b=300.0, d=0.0), dict(src="en", a=300.0, b=400.0)]
            q2.edit(dict(what="stretch", t0=300.0, t=310.0, side="left"))
        q = self.queue()
        c, = q.edit(dict(what="extend", t0=50.0, t=75.0, side="left"))["clips"]
        self.assertEqual((c["a"], c["b"], c["x"], c["y"], c["how"]), (50.0, 75.0, 40.0, 50.0, "loop"))
        self.assertEqual((self.heard(q, 70.0), self.heard(q, 80.0)), (500, 300))
        c, = [x for x in q.edit(dict(what="extend", t0=50.0, t=47.0, side="right"))["clips"] if x["src"] == "en"]
        self.assertEqual((c["a"], c["b"], c["x"], c["y"], c["how"]), (47.0, 50.0, 50.0, 53.0, "once"))
        self.assertRaises(WA.Problem, q.edit, dict(what="extend", t0=50.0, t=48.0, side="left"))

    def test_letztes_stueck(self):
        """Der Browser rundet auf Tausendstel und kann damit knapp hinter dem Filmende landen"""
        q = self.queue()
        q.review["res"]["E_dur"] = q.review["segs"][-1]["b"] = 99.9996
        self.assertEqual([p["src"] for p in q.edit(dict(what="src", a=50.0, b=100.0, src="sil"))["pieces"]], ["de", "sil"])
        q.undo()
        self.assertEqual([p["src"] for p in q.edit(dict(what="src", a=60.0, b=99.9, src="sil"))["pieces"]], ["de", "en", "sil"])
        self.assertRaises(WA.Problem, q.edit, dict(what="src", a=60.0, b=100.5, src="sil"))

    def test_block_verschieben(self):
        """Teilstück löschen, den Nachbarn in die Lücke ziehen, den Rest mit dem Original füllen: der Ton zieht mit, Lautstärke und Blende auch"""
        q = self.queue()
        for t in (10.0, 20.0, 30.0):
            q.edit(dict(what="split", t=t))
        q.edit(dict(what="gain", a=20.0, b=30.0, db=-3.0))
        q.edit(dict(what="fade", t=20.0, side="in", secs=1.0))
        v = q.edit(dict(what="src", a=10.0, b=20.0, src="sil"))
        self.assertEqual([(p["src"], p["a"], p["b"]) for p in v["pieces"]][:4], [("de", 0.0, 10.0), ("sil", 10.0, 20.0), ("de", 20.0, 30.0), ("de", 30.0, 50.0)])
        v = q.edit(dict(what="move", t=25.0, by=-10.0))
        self.assertEqual([(p["src"], p["a"], p["b"], p["d"], p["gain"]) for p in v["pieces"]][:4], [("de", 0.0, 10.0, 0.0, 0.0), ("de", 10.0, 20.0, 10.0, -3.0), ("sil", 20.0, 30.0, None, 0.0), ("de", 30.0, 50.0, 0.0, 0.0)])
        self.assertEqual(v["fades"], [[10.0, "in", 1.0]])
        self.assertIn("nach links", v["mine"][-1]["text"])
        v = q.edit(dict(what="src", a=20.0, b=30.0, src="en"))
        self.assertEqual((self.heard(q, 15.0), self.heard(q, 25.0)), (500, 300))
        self.assertEqual([p["src"] for p in q.undo()["pieces"]][2], "sil")
        # Über den Nachbarn hinweg: Er weicht. Am Rand des Films ist Schluss, das Original bleibt beim Bild
        v = q.edit(dict(what="move", t=15.0, by=3.0))
        self.assertEqual([(p["src"], p["a"], p["b"]) for p in v["pieces"]][:4], [("de", 0.0, 10.0), ("sil", 10.0, 13.0), ("de", 13.0, 23.0), ("sil", 23.0, 30.0)])
        self.assertEqual(q.edit(dict(what="move", t=5.0, by=100.0))["pieces"][-1]["src"], "de")
        self.assertRaisesRegex(WA.Problem, "nur Blöcke", self.queue().edit, dict(what="move", t=70.0, by=1.0))
        self.assertRaisesRegex(WA.Problem, "nicht weiter", self.queue().edit, dict(what="move", t=5.0, by=-1.0))

    def test_vorher_anhoeren(self):
        """„Vorher“ ist der Stand vor der letzten Änderung. Mehrere kleine Schritte am selben Stück zählen als eine, an anderer Stelle nicht"""
        q = self.queue()
        self.assertRaisesRegex(WA.Problem, "Noch ist nichts", q.sound, 10.0, "old")
        q.edit(dict(what="src", a=0.0, b=20.0, src="en"))
        for by in (0.1, 0.1, 0.2):
            q.edit(dict(what="slip", a=30.0, b=40.0, by=by))
        d = lambda x, t: next((s["src"], round(s.get("d") or 0, 2)) for s in x["segs"] if s["a"] <= t < s["b"])
        old = q._before(q.review)
        self.assertEqual((d(old, 35.0), d(q.review, 35.0), d(old, 10.0)), (("de", 0.0), ("de", -0.4), ("en", 0.0)))
        self.assertEqual(self.heard(q, 10.0), 300)
        q.edit(dict(what="src", a=5.0, b=15.0, src="de"))
        before = [dict(s) for s in q.review["segs"]]
        import io
        import wave
        with wave.open(io.BytesIO(q.sound(10.0, "old"))) as f:
            x = np.frombuffer(f.readframes(f.getnframes()), "<i2").reshape(-1, f.getnchannels())
            sr = f.getframerate()
        self.assertEqual((round(pitch(x[len(x) // 2 - sr // 4:len(x) // 2 + sr // 4], sr), -1), self.heard(q, 10.0)), (300, 500))
        self.assertEqual(q.review["segs"], before)                      # das Anhören ändert nichts
        q.edit(dict(what="clip", a=30.0, b=34.0, at=60.0, under=False))
        self.assertEqual((len(q._before(q.review)["res"].get("own_clips") or []), len(q.review["res"]["own_clips"])), (0, 1))

    def test_luecke_schliessen(self):
        """Nach dem Verschieben bleibt eine Lücke. Eine Kante bis an ihr anderes Ende gezogen schließt sie, von links wie von rechts"""
        look = lambda v: [(p["src"], p["a"], p["b"], p["d"]) for p in v["pieces"]][:4]
        for side, want in ((0, [("de", 0.0, 15.0, 0.0), ("de", 15.0, 35.0, -5.0)]), (1, [("de", 0.0, 10.0, 0.0), ("de", 10.0, 35.0, -5.0)])):
            q = self.queue()
            for t in (10.0, 30.0):
                q.edit(dict(what="split", t=t))
            v = q.edit(dict(what="move", t=20.0, by=5.0))
            self.assertEqual(look(v)[1], ("sil", 10.0, 15.0, None))
            cut = v["cuts"][side]
            self.assertLessEqual(cut["least"], 10.0)
            self.assertGreaterEqual(cut["most"], 15.0)
            self.assertEqual(look(q.move(cut["i"], 15.0 if side == 0 else 10.0, True, cut["t"]))[:2], want)

    def test_nach_ton_oder_bild(self):
        """Widersprechen sich Ton und Bild, richtet ein Klick das Stück nach dem einen oder dem anderen, ein zweiter nimmt es zurück"""
        q = self.queue()
        q.review["res"]["apart"] = [dict(a=0.0, b=50.0, sound=0.0, picture=0.52, heard=True)]
        d = lambda v: [p["d"] for p in v["pieces"] if p["src"] == "de"]
        v = q.edit(dict(what="follow", to="picture", spans=[[0.0, 50.0]]))
        self.assertEqual((d(v), v["apart"][0]["picture"]), ([0.52], 0.52))
        self.assertRaisesRegex(WA.Problem, "schon alles so", q.edit, dict(what="follow", to="picture"))
        self.assertEqual(d(q.edit(dict(what="follow", to="sound"))), [0.0])
        self.assertRaises(WA.Problem, q.edit, dict(what="follow", to="x"))

    def test_wer_hat_recht_zeigt_beide_bilder(self):
        """Zu einem Schlag gibt es je einen Bildstreifen aus beiden Dateien. Ohne Schlag oder ohne Bild steht da, warum nicht"""
        import base64
        q = self.queue()
        for n in "ab":
            ffmpeg("-f", "lavfi", "-i", "testsrc=s=160x90:r=25:d=40", self.path(n + ".mkv"))
        q.review["res"]["apart"] = [dict(a=0.0, b=30.0, sound=0.0, picture=0.4, heard=True)]
        self.assertRaisesRegex(WA.Problem, "brauchen beide", q.strike, dict(t=10))
        q.review["frames"] = dict(en_video=self.path("a.mkv"), de_video=self.path("b.mkv"), ratio=1.0)
        q.review["control"].sound = tuple(x * 0.001 for x in q.review["control"].sound)
        self.assertRaisesRegex(WA.Problem, "keinen deutlichen", q.strike, dict(t=10))
        for x in q.review["control"].sound:
            x[12 * HZ:12 * HZ + HZ // 2] *= 900
        r = q.strike(dict(t=10))
        self.assertEqual((round(r["t"]), r["n"], r["frames"], r["step"]), (12, 1, 13, 0.08))
        self.assertTrue(all(base64.b64decode(r[k])[:2] == b"\xff\xd8" for k in ("ref", "adj")))

    def test_welle_zeigt_das_eigene_stueck(self):
        """Gedehntes und Wiederholtes steht in der Zeitleiste so, wie es klingt, egal in welche Richtung gezogen wurde"""
        q = self.queue()
        q.review["control"].sound[1][:int(40 * HZ)] *= 0.2                       # vor 40 s leise, danach laut
        for t in (30.0, 45.0):
            q.edit(dict(what="split", t=t))
        self.assertNotIn("own", q.lane(dict(a=0, b=100)))
        q.edit(dict(what="src", a=20.0, b=30.0, src="sil"))
        q.edit(dict(what="split", t=45.0)) if len(q.review.get("_splits") or []) < 1 else None
        q.edit(dict(what="src", a=45.0, b=50.0, src="sil"))
        q.edit(dict(what="stretch", t0=30.0, t=22.5, side="right"))              # 30 bis 45 s, von rechts nach links auf das Anderthalbfache
        own = q.lane(dict(a=0, b=100))["own"]                                    # laut wird es jetzt nach zwei Dritteln: bei 37,5 s
        self.assertEqual([own[int(t * 5)] is None for t in (20, 23, 44, 46)], [True, False, False, True])
        self.assertLess(max(own[int(24 * 5):int(37 * 5)]), 0.6)
        self.assertGreater(min(own[int(38 * 5):int(44 * 5)]), 0.8)

    def test_mehrere_bloecke_zusammen(self):
        """Gewählte Blöcke rücken zusammen, nach links wie nach rechts, und behalten ihren Ton. Der Versatz gilt ebenso für alle"""
        q = self.queue()
        for t in (10.0, 20.0, 30.0):
            q.edit(dict(what="split", t=t))
        look = lambda v: [(p["src"], p["a"], p["b"], p["d"]) for p in v["pieces"]]
        self.assertEqual(look(q.edit(dict(what="move", at=[15.0, 25.0], by=5.0)))[:4], [("de", 0.0, 10.0, 0.0), ("sil", 10.0, 15.0, None), ("de", 15.0, 35.0, -5.0), ("de", 35.0, 50.0, 0.0)])
        q.undo()
        self.assertEqual(look(q.edit(dict(what="move", at=[15.0, 25.0], by=-5.0)))[:4], [("de", 0.0, 5.0, 0.0), ("de", 5.0, 25.0, 5.0), ("sil", 25.0, 30.0, None), ("de", 30.0, 50.0, 0.0)])
        q.undo()
        self.assertRaisesRegex(WA.Problem, "nur Blöcke", q.edit, dict(what="move", at=[15.0, 70.0], by=1.0))
        v = q.edit(dict(what="slip", spans=[[0.0, 10.0], [20.0, 30.0]], by=-0.5))
        self.assertEqual([p["d"] for p in v["pieces"] if p["src"] == "de"], [0.5, 0.0, 0.5, 0.0])

    def test_kleben_nur_wo_es_geht(self):
        """Der Browser bekommt je Schnitt gesagt, ob er sich verbinden lässt, und das stimmt mit dem überein, was wirklich geht"""
        q = self.queue()
        q.review["segs"] = [dict(src="de", a=0.0, b=20.0, d=0.0), dict(src="de", a=20.0, b=40.0, d=0.0, gain=2.0), dict(src="de", a=40.0, b=50.0, d=0.5), dict(src="en", a=50.0, b=70.0), dict(src="en", a=70.0, b=100.0, calm=True)]
        v = q.edit(dict(what="gain", a=1.0, b=2.0, db=1.0))
        told = {c["t"]: c["glue"] for c in v["cuts"]}
        self.assertEqual({t: g for t, g in told.items() if t >= 20}, {20.0: True, 40.0: False, 50.0: False, 70.0: False})
        for t, ok in told.items():
            q2 = self.queue()
            q2.review["segs"] = [dict(s) for s in q.review["segs"]]
            if ok:
                self.assertNotIn(t, [c["t"] for c in q2.edit(dict(what="join", t=t))["cuts"]])
            else:
                self.assertRaises(WA.Problem, q2.edit, dict(what="join", t=t))

    def test_filmanfang(self):
        """Am Anfang beginnt der Ton der anderen Fassung oft erst kurz nach null: Kopieren geht trotzdem, und jeder Augenblick behält seinen Platz"""
        for d, lead in ((-0.004, 0.004), (-3.0, 3.0)):
            q = self.queue()
            q.review["segs"] = [dict(src="de", a=0.0, b=50.0, d=d), dict(src="en", a=50.0, b=100.0)]
            c, = q.edit(dict(what="clip", a=0.0, b=10.0, at=60.0))["clips"]
            self.assertEqual((c["a"], c["b"], c["x"], c["y"]), (60.0 + lead, 70.0, 0.0, round(10.0 + d, 3)))
        self.assertRaisesRegex(WA.Problem, "noch keinen Ton", q.edit, dict(what="clip", a=0.0, b=2.0, at=60.0))
        q = self.queue()
        q.review["segs"] = [dict(src="de", a=0.0, b=50.0, d=-0.004), dict(src="en", a=50.0, b=100.0)]
        c, = q.edit(dict(what="stretch", t0=50.0, t=60.0, side="left"))["clips"]
        self.assertEqual((c["a"], c["b"], c["x"]), (0.0, 60.0, 0.0))

    def test_original_allein_bleibt_unberuehrt(self):
        q = self.queue()
        q.edit(dict(what="clip", a=10.0, b=14.0, at=60.0))
        q.review["res"]["own_curve"] = [[59.0, -60.0], [65.0, -60.0]]
        import io
        import wave
        with wave.open(io.BytesIO(q.sound(62.0, "ref"))) as f:
            x = np.frombuffer(f.readframes(f.getnframes()), "<i2").reshape(-1, f.getnchannels())
        self.assertEqual(round(pitch(x, 48000), -1), 300)
        self.assertGreater(np.abs(x).max(), 10000)

    def test_grundrauschen(self):
        q, rng = self.queue(), np.random.default_rng(5)
        n = (rng.standard_normal(100 * HZ) * 0.2).astype(np.float32)
        n[30 * HZ:36 * HZ] *= 0.02
        type(q.review["control"]).sound = (n, n)
        c, = q.edit(dict(what="hush", a=20.0, b=22.0))["clips"]
        self.assertTrue(c["under"] and c["how"] == "loop" and 30.0 <= c["x"] < c["y"] <= 36.01, c)


class Fertig(Fall):
    def test_im_fertigen_film(self):
        """Im Projekt gespeichert, im fertigen Film genau dort zu hören, und die Schlusskontrolle hält es nicht für einen Fehler"""
        en, de = film(3)
        en, de = en[:70 * SR], de[:70 * SR]
        write(self.path("en.flac"), en)
        b = write(self.path("de.flac"), np.concatenate([de[:30 * SR], de[34 * SR:]]))
        a = self.path("film.mkv")
        ffmpeg("-f", "lavfi", "-i", "testsrc=s=160x120:r=25:d=70", "-i", self.path("en.flac"), "-map", "0", "-map", "1", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "copy", a)
        out = self.path("ziel")
        os.makedirs(out)
        run(job(a, b, out, mux_mkv=True, out_name="plan"))
        plan, done = os.path.join(out, "DubSplice", "plan.dubsplice.json"), os.path.join(out, "plan.mkv")
        plain = ff.read_all_mono(done, 0, HZ)
        with open(plan, encoding="utf-8") as f:
            d = json.load(f)
        d["own_clips"] = [clip(a=50.0, b=56.0, x=5.0, y=11.0, id=1), clip(a=60.0, b=63.0, x=10.0, y=12.0, id=2, how="stretch", src="en"), "Unsinn"]
        with open(plan, "w", encoding="utf-8") as f:
            json.dump(d, f)
        r, _ = run(job(a, b, out, mux_mkv=True, out_name="neu", project_file=plan))
        self.assertTrue(r["res"]["final_check"]["ok"], r["res"]["final_check"]["problems"])
        now, want = ff.read_all_mono(r["output"], 0, HZ), ff.read_all_mono(b, 0, HZ)
        same = lambda x, y: float((x * y).sum() / np.sqrt((x * x).sum() * (y * y).sum() + 1e-9))
        cut = lambda x, t, n: x[int(t * HZ):int((t + n) * HZ)]
        self.assertGreater(same(cut(now, 51, 4), cut(want, 6, 4)), 0.98)
        self.assertGreater(same(cut(now, 40, 8), cut(plain, 40, 8)), 0.98)
        self.assertLess(same(cut(now, 60.2, 2.5), cut(plain, 60.2, 2.5)), 0.9)
        self.assertEqual([c["id"] for c in r["res"]["own_clips"]], [1, 2])
        # die Vorschau klingt wie der Film
        class Quiet(CS.Clear):
            def _read(self, which, a):
                return None
        E, G = ff.read_all_mono(a, 0, HZ), want
        clear = Quiet(job(a, b, out), 1.0, (E, G))
        clear.own = CS.own_layer(clear, r["res"]["own_clips"])
        pre = CS.mix(clear, r["segments"], 48.0, 66.0)[:, 0]
        pre = pre[:len(pre) // 6 * 6].reshape(-1, 6).mean(1)
        for t in (51.0, 64.0):
            self.assertGreater(same(cut(now, t, 1.5), cut(pre, t - 48.0, 1.5)), 0.9, t)
        # beim Dehnen liegen die Nähte je nach Abtastrate anders, der Verlauf in jedem Band muss aber derselbe sein

        def shape(x):
            w = np.lib.stride_tricks.sliding_window_view(x, 512)[::256] * np.hanning(512)
            p = np.log(np.abs(np.fft.rfft(w)) ** 2 @ np.array([[1.0 if 8 * k <= f < 8 * k + 8 else 0.0 for k in range(16)] for f in range(257)]) + 1e-4)
            return p - p.mean(0)
        self.assertGreater(same(shape(cut(now, 60.2, 2.6)), shape(cut(pre, 12.2, 2.6))), 0.85)
        self.assertLess(same(shape(cut(now, 60.2, 2.6)), shape(cut(pre, 12.7, 2.6))), 0.6)                # der Vergleich merkt eine halbe Sekunde

    def test_pegelanzeige_rechnet_die_vorschau_heraus(self):
        """Die Vorschau spielt leiser. Der Browser muss denselben Faktor kennen, sonst zeigt er den falschen Pegel"""
        with open(os.path.join(WA.WEB, "app.js"), encoding="utf-8") as f:
            self.assertEqual(float(re.search(r"VU_PLAY = ([\d.]+)", f.read())[1]), CS.PREVIEW)


if __name__ == "__main__":
    main()
