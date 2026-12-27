"""Diagnose: Befunde zusammenfassen, Fehlermeldungen erklären, keine Fehlalarme bei der Lautstärke."""
import json
import os
import tempfile
import zipfile
from unittest import TestCase, main

import numpy as np
from hilfe import job
from dubsplice import checks as CK, diagnose as DG, pipeline as PL


def de(a, b, d, **k):
    return dict(src="de", a=a, b=b, d=d, gain=0.0, **k)


class Befunde(TestCase):
    def find(self, res, segs=None, warns=(), **k):
        r = dict(E_dur=1000.0, G_dur=1000.0, ratio=1, final_check=dict(ok=True, problems=[]))
        return DG.findings(job("a", "b", "c", **k), dict(r, **res), segs or [de(0, 1000, 0)], list(warns), "Englisch", "Deutsch")

    def test_alles_gut(self):
        self.assertEqual(self.find({}, warns=["Restliche Tempoabweichung von +5.0 ppm (≈ 20 ms über den Film)."]), [])
        self.assertIn("nichts zu tun", DG.lines([])[0])

    def test_verschiedene_aufnahmen(self):
        """Zwei verschieden gedrehte Fassungen fallen auf, dieselbe Aufnahme in anderer Farbe nicht, auch ohne gemeinsamen Ton."""
        from dubsplice import video as VID
        r, n = np.random.default_rng(3), 900 * VID.VFPS
        walk = lambda: np.repeat(r.integers(40, 200, (n // 3 + 1, VID.H, VID.W)), 3, 0)[:n].astype(np.uint8)
        a, b = walk(), walk()
        track = lambda f: VID.VideoTrack(dict(times=np.arange(n) / VID.VFPS, frames=f, crop=None), 0.0)
        heard, deaf = [dict(n_anchor=5)] * 9, [dict(n_anchor=0)] * 9
        go = lambda f, plan: CK.other_takes(dict(vE=track(a), vG=track(f), plan=plan), [de(0, 890, 0)])
        self.assertIsNone(go((a * 0.6 + 30).astype(np.uint8), deaf))
        self.assertIsNone(go(b, heard))                                 # der Ton passt: nur ein anderes Bild
        got = go(b, deaf)
        self.assertLess(got["same"], 0.1)
        self.assertIsNone(CK.other_takes(dict(vE=None, vG=None), []))
        x = self.find(dict(alien=got, different=["159 eingefügte Stellen"], plaus=True), warns=["Auffällig: 16 % der neuen Spur"])
        self.assertEqual([(i["level"], i["title"]) for i in x], [(DG.ACT, "Die beiden Fassungen zeigen verschiedene Aufnahmen")])

    def test_gestoertes_bild_ist_kein_grund_zur_sorge(self):
        c = dict(kind="uncertain", title="Abschnitt passt nicht sicher", a=100.0, b=200.0, choice="base", detail="Bild passt nicht; davor und danach passt alles beim "
                 "selben Versatz, die Fassung läuft also durch")
        segs = [de(0, 100, 0), de(100, 150, 0, video_bad=True), de(150, 200, 0, video_bad=True), de(200, 1000, 0)]
        w = ["Bildkontrolle: 0:01:40.000–0:02:30.000 zeigt im Bild nicht dasselbe wie die Referenz (Übereinstimmung 9 %) – bitte prüfen."] * 2
        x = self.find(dict(checks=[c]), segs, w)
        self.assertEqual([(i["level"], i["places"]) for i in x], [(DG.INFO, [[100.0, 200.0]])])

    def test_wichtiges_zuerst_und_nichts_geht_verloren(self):
        x = self.find(dict(final_check=dict(ok=False, problems=["Stumm bei 0:10"]), dialog=[dict(a=50, b=60, lag=0.7, sure=False)], loud=dict(new=-26.0, ref=-17.0)),
                      warns=["Etwas ganz Neues ist passiert – bitte prüfen."])
        self.assertEqual([i["level"] for i in x], [2, 1, 1, 0])
        self.assertIn("Etwas ganz Neues", " ".join(i["title"] for i in x))
        self.assertIn("0,7 s", " ".join(i["title"] for i in x))
        self.assertTrue(DG.summary(x).startswith("So noch nicht"))
        self.assertEqual([DG.light(i)[0] for i in (x, x[1:], x[3:], [])], ["rot", "gelb", "grün", "grün"])
        self.assertEqual(self.find(dict(loud=dict(new=-26.0, ref=-17.0)), boost="3"), [])

    def test_anderes_bildformat_ist_kein_mangel(self):
        d = dict(different=["anderes Bildformat (1.80:1 gegen 3.16:1)"])
        self.assertEqual([i["level"] for i in self.find(d)], [DG.INFO])
        x = self.find(d, [de(0, 700, 0), dict(src="en", a=700, b=1000, gain=0.0)])                                                # und viel fehlt: doch prüfen
        self.assertEqual([i["level"] for i in x], [DG.ACT, DG.LISTEN])
        self.assertIn("endet mit 5 Minuten", x[1]["title"])

    def test_ungemessene_bereiche(self):
        p = lambda a, d, n: dict(start=a, end=a + 50, d_fine=d, n_anchor=n)
        self.assertEqual(PL._loose([p(0, 3.30, 5), p(50, 3.32, 0), p(100, 9.0, 0), p(150, 12.0, 4)]), [(100.0, 150.0)])        # der zweite läuft einfach weiter
        x = self.find(dict(loose=[(100.0, 150.0), (400.0, 420.0)]), warns=["Bereich ab 0:01:40.000: Feinabgleich nicht möglich, der Ton kann …"] * 2)
        self.assertEqual([(i["level"], len(i["places"])) for i in x], [(DG.LISTEN, 2)])

    def test_zerteiltes_wort_und_fehlender_satz(self):
        x = self.find(dict(silent=[(100.0, 102.0)], chopped=[300.0, 500.0], transitions=[dict(at=300.1, de_speech=True)]))
        self.assertEqual(sorted((i["level"], i["places"]) for i in x), [(DG.LISTEN, [[100.0, 102.0]]), (DG.LISTEN, [[300.1, 300.1], [500.0, 500.0]])])

    def test_fehler_erklaeren(self):
        cmd = 'ffmpeg-Fehler:\nffmpeg -i "Permission denied (1990).mkv" out.mkv\n'
        for text, part in (("av_interleaved_write_frame(): No space left on device", "Speicherplatz"), ("x.mp4: moov atom not found", "unvollständig"),
                           ("Unknown encoder 'libopus'", "Baustein"), ("[Errno 1] Operation not permitted: '/x'", "gesperrt")):
            self.assertIn(part, DG.explain(cmd + text)["title"])
        for text, part in (("[WinError 206] The filename or extension is too long", "zu lang"), ("[Errno 5] Input/output error", "Laufwerk"), ("<urlopen error [Errno 8] nodename nor servname provided>", "Netz")):
            self.assertIn(part, DG.explain(text)["title"])
        self.assertIsNone(DG.explain(cmd + "etwas Unbekanntes"))
        self.assertIsNone(DG.explain(""))


class Stille(TestCase):
    def test_beidseitige_stille_ist_keine_frage(self):
        """Am Anfang passt nichts zusammen, weil beide Fassungen dort stumm sind."""
        from hilfe import job
        hz = CK.ENV_HZ
        still, laut = np.full(100 * hz, -30.0, np.float32), np.full(100 * hz, -30.0, np.float32)
        still[:2 * hz] = -110.0
        knack, logo = still.copy(), still.copy()
        knack[4], logo[2:9] = -25.0, -25.0
        for eG, n in ((still, 0), (knack, 0), (logo, 1), (laut, 1)):
            res = dict(G_dur=100.0, E_dur=100.0, envE=still, envG=eG, edge=dict(head=1.3), plan=[])
            self.assertEqual(len([c for c in CK.find_checks(job("a", "b", "c"), res, [de(0, 100, 0.0)], lambda m: None) if c["kind"] == "head"]), n)


class Lautstaerke(TestCase):
    def test_besserer_schnittpunkt_in_der_naehe(self):
        """Kurz vor dem Wechsel wird die Synchronfassung laut. Der Wechsel wandert davor, außer dort spricht jemand oder das Stück ist von Hand gesetzt."""
        hz = CK.ENV_HZ
        eG = np.full(200 * hz, -30.0, np.float32)
        eG[int(48.8 * hz):50 * hz] = -12.0
        res = dict(envE=np.full(200 * hz, -30.0, np.float32), envG=eG)
        cut = lambda **k: [de(0, 50, 0.0), dict(src="en", a=50.0, b=60.0, **k), de(60, 100, 0.0)]
        segs = cut()
        self.assertEqual(CK.level_move(res, segs), 1)
        self.assertTrue(47.4 < segs[1]["a"] < 49.2 and segs[0]["b"] == segs[1]["a"], segs[1])
        self.assertEqual(CK.level_jumps(res, segs, []), 0)
        segs = cut(edited_src=True)
        self.assertEqual((CK.level_move(res, segs), segs[1]["a"]), (0, 50.0))
        voice = np.ones(100 * 200, np.float32)
        segs = cut()
        self.assertEqual((CK.level_move(dict(res, voices=(voice, voice)), segs), segs[0]["b"]), (0, 50.0))

    def test_verlegter_schnitt_kommt_in_die_datei(self):
        """Geschrieben wird nach Samples (n0, n1, src0). Sie müssen zu den Zeiten passen, auch wenn der Schnitt zuletzt noch verlegt wurde."""
        from types import SimpleNamespace
        from dubsplice import cutlist as CL
        hz, sr = CK.ENV_HZ, 48000
        eG = np.full(200 * hz, -30.0, np.float32)
        eG[int(48.5 * hz):50 * hz] = -8.0                       # kurz vor dem Schnitt wird die Fassung laut
        base = [de(0, 50, 0.0), dict(src="en", a=50.0, b=60.0, d=0.0), de(60, 100, 0.0)]
        res = dict(envE=np.full(200 * hz, -30.0, np.float32), envG=eG, base=base, checks=[], takes=True, E_dur=100.0, G_dur=200.0, plan=[], errors=[])
        log = []
        segs, _ = CL.build_segments(SimpleNamespace(loudness=True, xfade_ms=20, extra_gain_db=0.0, ref_lang="en", adj_lang="de"), res, sr, log.append)
        self.assertTrue(any("verlegt" in x for x in log), log)
        self.assertLess(segs[1]["a"], 49)
        for s in segs:
            self.assertEqual((s["n0"], s["n1"], s["src0"]), (round(s["a"] * sr), round(s["b"] * sr), round((s["a"] + (s["d"] if s["src"] == "de" else 0)) * sr)))

    def test_pegelsprung_nur_an_echten_schnitten(self):
        """Der Film wird bei 50 s lauter. Läuft dieselbe Aufnahme weiter, ist das kein Fehler, an einem Schnitt oder zur Referenz schon."""
        hz = CK.ENV_HZ
        eG = np.where(np.arange(200 * hz) < 100 * hz, -45.0, -20.0).astype(np.float32)
        res = dict(envE=np.full(200 * hz, -30.0, np.float32), envG=eG)
        for d, n in ((50.02, 0), (70.0, 1)):
            segs = [de(0, 50, 50.0), de(50, 100, d)]
            self.assertEqual(CK.level_jumps(res, segs, []), n)
            self.assertEqual("level_jump" in segs[1], bool(n))


class Bericht(TestCase):
    def test_ohne_filmnamen(self):
        """Der Fehlerbericht verrät nicht, um welchen Film es geht, bleibt aber lesbar: gleicher Film, gleiche Nummer."""
        from dubsplice import bugreport as BR
        a, b = "/x/Downloads/Der Geheime Film 1988 GRP/Der.Geheime.Film.1988.1080p-GRP.mkv", "/x/JD/Secret Movie DVD.mkv"
        names = BR.film_names([a, b, None], ["Der geheime Film (1988) DE-IT"])
        self.assertNotIn("Downloads", names)
        with tempfile.TemporaryDirectory() as d:
            pj = os.path.join(d, "Der geheime Film (1988) DE-IT.dubsplice.json")
            with open(pj, "w", encoding="utf-8") as g:
                json.dump(dict(job=dict(en_path=a, deepl_key="geheim")), g)
            z = BR.make_zip(os.path.join(d, "x.zip"), f"Lese \"{a}\"\nLese {b}\nder geheime film fertig\nWieder \"{a}\"\nFremd: /y/Ganz Anderer.mp4\n0:12:04 ton_referenz.mka", dict(last="Secret Movie DVD"), [pj], names)
            with zipfile.ZipFile(z) as g:
                text = "\n".join([*g.namelist(), *(g.read(n).decode() for n in g.namelist())])
                log = g.read("protokoll.txt").decode().split("\n")
        for x in ("geheim", "secret", "ganz anderer", "grp"):
            self.assertNotIn(x, text.lower())
        self.assertRegex(log[0], r"Film \d+\.mkv")
        self.assertEqual(log[0].split("Lese ")[1], log[3].split("Wieder ")[1])
        self.assertIn("0:12:04 ton_referenz.mka", log[-1])


class QuelleSynchron(TestCase):
    def test_ton_neben_dem_eigenen_bild(self):
        """An den Kameraschnitten wechselt der Klang. In der zweiten Quelle kommt er 0,3 s zu spät: Sie ist die falsche."""
        from types import SimpleNamespace
        from unittest import mock
        from dubsplice import avsync as AV
        rng, sr = np.random.default_rng(4), 8000
        cuts = np.cumsum(rng.uniform(1.0, 4.0, 200))
        n = int((cuts[-1] + 5) * sr)

        def sound(late):
            x, at = rng.normal(0, 0.05, n), 0
            for k, c in enumerate([*cuts, n / sr]):
                j = min(n, int((c + late) * sr))
                if k % 2:                                   # jede zweite Einstellung klingt dumpfer
                    x[at:j] = np.convolve(x[at:j], np.ones(6) / 6, "same")
                at = j
            return x.astype(np.float32)
        good, bad = sound(0.0), sound(0.3)
        self.assertAlmostEqual(AV.own(good, cuts)[0], 0.0, delta=0.04)
        self.assertAlmostEqual(AV.own(bad, cuts)[0], 0.3, delta=0.04)
        self.assertLess(AV.own(rng.normal(0, 0.05, n), cuts)[1], AV.CLEAR + 1)
        plan = [dict(start=10.0 * k, end=10.0 * k + 9, d_fine=0.3, n_anchor=5) for k in range(20)]
        E, G = SimpleNamespace(cuts=cuts, moved=0.0), SimpleNamespace(cuts=cuts + 0.1, moved=0.1)
        for pic, snd, want in ((0.1, (good, bad), 1), (0.4, (good, good), "gleich")):       # das Bild ist schon um 0,1 s verschoben
            with mock.patch.object(AV.VID, "track_offset", lambda vE, vG, a, b, d, pic=pic: [(a, b, pic, 0.8)]):
                r = AV.check(dict(plan=plan, vE=E, vG=G), snd)
            if want == "gleich":
                self.assertIsNone(r)
            else:
                self.assertAlmostEqual(r["apart"], 0.3, delta=0.01)
                self.assertEqual(r["wrong"], want)


class Satz(TestCase):
    def test_schwache_note(self):
        """Neben einer schwachen Note darf nicht „Gut“ stehen."""
        from dubsplice import diagnose as DG
        x = [dict(level=DG.LISTEN)] * 2
        self.assertEqual((DG.summary(x), DG.summary(x, True)), ("Gut, mit 2 Punkten zum Nachhören.", "Noch nicht gut, mit 2 Punkten zum Nachhören."))


class Zusammen(TestCase):
    def test_gleiche_befunde(self):
        """Nur in der Zeit verschiedene Befunde werden einer, mit allen Stellen. Andere und einzelne bleiben"""
        x = lambda t, level=1: dict(level=level, title=t, cause="", advice="", places=[])
        items = [x("Bereich ab 1:02:03.5: Feinabgleich nicht möglich"), x("Anderes"), x("Bereich ab 0:00:10: Feinabgleich nicht möglich"), x("Bereich ab 0:05:00: etwas Einzelnes")]
        got = DG.merge(items)
        self.assertEqual([g["title"] for g in got], ["An 2 Stellen: Feinabgleich nicht möglich", "Anderes", "Bereich ab 0:05:00: etwas Einzelnes"])
        self.assertEqual([p[0] for p in got[0]["places"]], [10.0, 3723.5])
        self.assertEqual(got[2]["places"], [[300.0, 301.0]])
        self.assertEqual(items[0]["places"], [])                 # das Original bleibt
        self.assertEqual(DG.merge(got), got)


if __name__ == "__main__":
    main()
