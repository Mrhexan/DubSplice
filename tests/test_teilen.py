"""Zuordnung weitergeben (nur Zeiten) und eine ergänzte Fassung an die Stelle der bisherigen setzen."""
import json
import os
import unittest
import wave
from unittest import mock

import numpy as np

from hilfe import Fall
from dubsplice import cleanup as CU, project as PJ, sharing as SC, shelf as SH, store as ST
from dubsplice.jobs import Job

SR = 8000


def noises(secs, seed=1):
    """Geräusche mit wechselnder Farbe und Lautstärke, an jeder Stelle anders"""
    r, out = np.random.default_rng(seed), []
    while sum(map(len, out)) < secs * SR:
        n = int(r.uniform(0.15, 0.6) * SR)
        x = np.convolve(r.normal(size=n), np.hanning(int(r.integers(3, 12))), "same")
        out.append(x / np.abs(x).max() * r.uniform(0.05, 0.6) * np.exp(-np.arange(n) / SR * r.uniform(1, 9)))
    return np.concatenate(out)[:int(secs * SR)].astype(np.float32)


class Teilen(Fall):
    def wav(self, name, x):
        with wave.open(self.path(name), "wb") as f:
            f.setnchannels(1), f.setsampwidth(2), f.setframerate(SR)
            f.writeframes((np.clip(x, -1, 1) * 32000).astype("<i2").tobytes())
        return self.path(name)

    def made(self):
        """Referenz 240 s, der anderen Fassung fehlen die Sekunden 100 bis 110"""
        x = noises(240)
        en, de = self.wav("Geheimer Titel.wav", x), self.wav("Geheim DE.wav", np.concatenate([x[:100 * SR], x[110 * SR:]]))
        segs = [dict(src="de", a=0.0, b=100.0, d=0.0, key=0, gain=0.0, xf=0.0), dict(src="en", a=100.0, b=110.0, key="pre", gain=1.5, xf=0.02, check=3, moved_in=dict(name="Geheim")), dict(src="de", a=110.0, b=240.0, d=-10.0, key=1, gain=0.0, xf=0.02)]
        plan = [dict(start=0.0, end=100.0, d=0.0, d_fine=0.0, kind_in="Geheim"), dict(start=110.0, end=240.0, d=-10.0, d_fine=-10.0)]
        p = self.path("Geheimer Titel.dubsplice.json")
        with open(p, "w", encoding="utf-8") as f:
            json.dump(dict(version=1, job=dict(en_path=en, de_path=de, en_track=0, de_track=0, ref_lang="en", adj_lang="de"), ratio=[1, 1], E_dur=240.0, G_dur=230.0, match_frac=0.9, plan=plan, segs=segs, warns=["Geheim"]), f)
        return x, en, de, p

    def test_nur_zeiten(self):
        """Kein Name, kein Ordner, kein Text aus dem Projekt. Eine fremde oder kaputte Datei wird abgelehnt."""
        *_, p = self.made()
        s = json.dumps(SC.pack(p))
        self.assertNotIn("Geheim", s)
        self.assertNotIn(os.path.dirname(p), s)
        d = SC.read(s)
        self.assertEqual([x["src"] for x in d["segs"]], ["de", "en", "de"])
        good = json.loads(s)
        for bad in ("[]", "{}", "kein json", json.dumps(dict(good, kind="x")), json.dumps(dict(good, segs=[])), json.dumps(dict(good, ratio=[1, 0])), json.dumps(dict(good, segs=[dict(good["segs"][0], b=float("nan"))])), json.dumps(dict(good, ref_dur=500))):
            with self.assertRaises(SC.ShareError):
                SC.read(bad)
        odd = SC.read(json.dumps(dict(good, ref_lang="../x", segs=[dict(x, note="<b>", xf="viel") for x in good["segs"]])))
        self.assertEqual(odd["ref_lang"], "")
        self.assertFalse({"note", "xf"} & set(odd["segs"][0]))

    def test_projekt_ohne_namen(self):
        """Das ganze Projekt zum Einschicken: Plan, Prüfpunkte und Antworten bleiben, alles Persönliche fehlt"""
        *_, p = self.made()
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
        d["job"].update(out_dir=os.path.dirname(p), out_name="Geheimer Titel (1990)", mkv_title="Geheimer Titel", deepl_key="Schlüssel77", fmt="ac3", de_more=[d["job"]["de_path"]])
        d.update(created="2026-01-01", sources=dict(en=dict(path=d["job"]["en_path"])), fremd="Ganz privat", checks=[dict(kind="dup", title="Doppelt verwendet", detail="Geheimer Titel: gesagt wird „Ganz privat“ bei 0:12", text="Ganz privat", a=1.5)],
                 answers=[["c1", dict(title="Lautstärke springt", spoken="Ganz privat", t=3.0)]], warns=["0:09:40: bitte anhören"])
        d["plan"][0]["kind_in"] = "remove"
        with open(p, "w", encoding="utf-8") as f:
            json.dump(d, f)
        c = SC.clean(p)
        s = json.dumps(c, ensure_ascii=False)
        for bad in ("Geheim", "privat", "Schlüssel77", os.path.dirname(p), "2026-01-01"):
            self.assertNotIn(bad, s)
        self.assertEqual((len(c["segs"]), c["checks"][0]["title"], c["checks"][0]["a"], c["answers"][0][0], c["answers"][0][1]["t"]), (3, "Doppelt verwendet", 1.5, "c1", 3.0))
        self.assertEqual((c["job"]["fmt"], c["warns"], c["files"]["en"]["audio"][0]["channels"]), ("ac3", ["0:09:40: bitte anhören"], 1))
        self.assertEqual(d, json.load(open(p, encoding="utf-8")))
        with self.assertRaises(SC.ShareError):
            SC.clean(self.path("gibt es nicht.json"))

    def test_stelle_melden(self):
        """Eine Stelle als Zahlen: gemessen wird der richtige Versatz, Namen und Ordner fehlen"""
        x, en, de, p = self.made()
        r = SC.spot(p, 150.0, "Lippen passen nicht")
        s = json.dumps(r)
        self.assertNotIn("Geheim", s)
        self.assertNotIn(os.path.dirname(p), s)
        self.assertEqual((r["note"], len(r["segs"])), ("Lippen passen nicht", 3))
        self.assertGreaterEqual(len(r["measured"]), 5)
        self.assertTrue(all(abs(m["best"][0][0]) <= 0.02 for m in r["measured"]))
        os.remove(de)
        self.assertEqual((SC.spot(p, 150.0)["sources"], SC.spot(p, 150.0)["measured"]), (False, []))

    def test_eigene_dateien(self):
        """Passt bei denselben Fassungen, gleicht einen späteren Beginn aus und lehnt einen anderen Film ab"""
        x, en, de, p = self.made()
        s, out = json.dumps(SC.pack(p)), self.path("neu")
        os.makedirs(out)
        r = SC.use(s, en, 0, de, 0, out)
        self.assertEqual((r["moved"], r["share"]), (0.0, 1.0))
        res, segs = PJ.load_project(r["project"], Job(en_path=en, en_track=0, de_path=de, de_track=0, out_dir=out), lambda m: None, [])
        self.assertEqual((len(segs), res["E_dur"]), (3, 240.0))
        late = self.wav("spaeter.wav", np.concatenate([np.zeros(int(2.5 * SR), np.float32), x[:100 * SR], x[110 * SR:]]))
        r = SC.use(s, en, 0, late, 0, out, "Mein Name")
        self.assertAlmostEqual(r["moved"], 2.5, delta=0.004)
        self.assertIn("später", r["text"])
        self.assertTrue(os.path.basename(r["project"]).startswith("Mein Name"))
        with open(r["project"], encoding="utf-8") as f:
            self.assertAlmostEqual(json.load(f)["segs"][-1]["d"], -7.5, delta=0.004)
        with self.assertRaises(SC.ShareError):
            SC.use(s, en, 0, self.wav("anders.wav", noises(230, 7)), 0, out)
        with self.assertRaises(SC.ShareError):
            SC.use(s, self.wav("kurz.wav", x[:200 * SR]), 0, de, 0, out)


class Ersetzen(Fall):
    def test_ersetzen(self):
        """Die bisherige kommt in den Papierkorb, die neue bekommt samt Projekt ihren Namen. Verschieden lange bleiben beide."""
        names = ["Film.mkv", "Film.dubsplice.json", "Film_Bericht.html", "Film (ergänzt).mkv", "Film (ergänzt).dubsplice.json", "Film (ergänzt) 2.mkv", "Film - Lange Fassung.mkv"]
        for n in names:
            with open(self.path(n), "w") as f:
                f.write(n)
        self.assertEqual(SH.before(self.path("Film (ergänzt) 2.mkv")), self.path("Film.mkv"))
        self.assertIsNone(SH.before(self.path("Film.mkv")))
        self.assertIsNone(SH.before(self.path("Anderer (ergänzt).mkv")))
        rows = [dict(id="neu", output=self.path("Film (ergänzt).mkv"), project=self.path("Film (ergänzt).dubsplice.json"), report="", time=2), dict(id="alt", output=self.path("Film.mkv"), project=self.path("Film.dubsplice.json"), report="", time=1)]
        box, secs, gone = [rows], [5400.0], []

        def bin_(p):
            gone.append(os.path.basename(p))
            os.remove(p)
        with mock.patch.object(ST, "history", lambda: [dict(x, there=os.path.exists(x["output"])) for x in box[0]]), mock.patch.object(ST, "_read", lambda n: box[0]), mock.patch.object(ST, "_write", lambda n, x: box.__setitem__(0, x)), \
                mock.patch.object(CU, "trash", bin_), mock.patch.object(SH.ff, "probe", lambda p: dict(duration=secs[0] if "ergänzt" in p else 5400.0, audio=[1], video=[1])):
            secs[0] = 5000.0
            with self.assertRaises(ValueError):
                SH.take_over("neu")
            self.assertEqual(gone, [])
            secs[0] = 5401.0
            self.assertEqual(SH.take_over("neu"), self.path("Film.mkv"))
        self.assertEqual(sorted(gone), ["Film.dubsplice.json", "Film.mkv", "Film_Bericht.html"])
        with open(self.path("Film.mkv")) as f:
            self.assertEqual(f.read(), "Film (ergänzt).mkv")
        self.assertEqual([(x["id"], os.path.basename(x["output"]), os.path.basename(x["project"])) for x in box[0]], [("neu", "Film.mkv", "Film.dubsplice.json")])
        self.assertTrue(os.path.exists(self.path("Film (ergänzt) 2.mkv")) and os.path.exists(self.path("Film - Lange Fassung.mkv")))


class Englisch(Fall):
    def test_bericht(self):
        """Texte und sichtbare Attribute auf Englisch, Skripte, Stil und Eigenes unverändert"""
        from dubsplice import wording as WO
        p = self.path("Film_Bericht.html")
        with open(p, "w", encoding="utf-8") as f:
            f.write('<!DOCTYPE html><html lang="de"><head><style>.a>b{color:red}</style></head><body><p title="Hörprobe">Pegelsprung +4 dB am Anfang – bitte anhören</p><p>Französisch ab 0:10, Versatz -1,5 ms</p><br><b data-own>Bild &amp; Ton</b><script>if (1 < 2 && "Bild") x()</script></body></html>')
        q = WO.report(p)
        self.assertEqual(os.path.basename(q), "Film_Report.html")
        with open(q, encoding="utf-8") as f:
            s = f.read()
        for x in ('<!DOCTYPE html><html lang="en">', ".a>b{color:red}", 'title="Audio sample"', "Level jump of +4 dB at the start – please listen", "French from 0:10, offset -1.5 ms", "<b data-own>Bild &amp; Ton</b>", 'if (1 < 2 && "Bild") x()'):
            self.assertIn(x, s)


if __name__ == "__main__":
    unittest.main()
