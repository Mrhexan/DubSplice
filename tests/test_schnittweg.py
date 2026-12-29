"""Der direkte Weg ins eigene Schnittprogramm: Schnitte finden, Ordner anlegen, kein Film, keine Kontrolle."""
import json
import os
import xml.etree.ElementTree as ET
from unittest import main, mock

import numpy as np
from hilfe import SR, Fall, ffmpeg, film, job, run, write
from dubsplice import store as ST, studio as SD, webapp as WA


class Weg(Fall):
    def quellen(self):
        en, de = film(3)
        en, de = en[:70 * SR], de[:70 * SR]
        write(self.path("en.flac"), en)
        b, a, out = write(self.path("de.flac"), np.concatenate([de[:30 * SR], de[34 * SR:]])), self.path("Probe.1990.mkv"), self.path("ziel")
        ffmpeg("-f", "lavfi", "-i", "testsrc=s=160x120:r=25:d=70", "-i", self.path("en.flac"), "-map", "0", "-map", "1", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "copy", a)
        os.makedirs(out)
        return a, b, out

    def test_ordner_statt_film(self):
        p = mock.patch.dict(os.environ, APPDATA=self.path("daten"))
        p.start()
        self.addCleanup(p.stop)
        a, b, out = self.quellen()
        asked = []
        j = job(a, b, out, mux_mkv=True, out_name="Probe.1990.DE-angepasst", cutter="shotcut1", review=True, grade=True)
        from dubsplice.pipeline import run_job
        steps = set()
        r = run_job(j, lambda m: None, lambda d: steps.add(d["step"]), ask=lambda q: True, review=lambda d: asked.append(1))
        self.assertEqual((asked, os.listdir(out)), ([], ["Probe (1990) - Shotcut"]))             # keine Kontrolle, kein Film, nichts daneben
        self.assertFalse(any("kodieren" in s or "MKV" in s for s in steps), steps)
        names = sorted(os.listdir(r["folder"]))
        self.assertEqual([n for n in names if n.startswith("Projekt")], ["Projekt 1 Spur.mlt"])
        self.assertLessEqual({"Bild.mp4", "Prüfliste.html", "Marker.csv", "Liesmich.txt", "Probe.1990.DE-angepasst.dubsplice.json"}, set(names))
        row = ET.parse(r["output"]).getroot().findall("playlist")[-1]
        self.assertGreaterEqual(len(row.findall("entry")), 3)                                    # Deutsch, die fehlende Szene im Original, Deutsch
        self.assertIsNone(row.find("blank"))
        with open(os.path.join(r["folder"], "Liesmich.txt"), encoding="utf-8") as f:
            text = f.read()
        self.assertTrue("Projekt 1 Spur.mlt" in text and "Reaper" not in text and "fertige Mischung" not in text, text)
        with open(os.path.join(r["folder"], "Prüfliste.html"), encoding="utf-8") as f:
            self.assertIn("Nicht synchronisiert", f.read())
        # Liste „Fertig“: kein Film, aber der Editor bleibt erreichbar
        ST.add_history(j, r, 1)
        e, = WA._history()["items"]
        self.assertEqual((e["cutter"], e["there"], e["has_project"], e["editable"], e["label"]), ("shotcut1", True, False, True, ("Probe", 1990)))
        # Doch noch ein Film daraus, ohne neue Analyse, und umgekehrt aus dem Projekt noch ein Ordner für ein anderes Programm
        run(job(a, b, out, mux_mkv=True, out_name="film", project_file=e["project"]))
        self.assertTrue(os.path.isfile(os.path.join(out, "film.mkv")))
        r2, _ = run(job(a, b, out, mux_mkv=True, out_name="x", project_file=e["project"], cutter="resolve"))
        self.assertTrue(r2["output"].endswith("Projekt.xml") and os.path.isfile(r2["output"]) and os.path.isfile(e["project"]))

    def test_programme(self):
        self.assertEqual(set(WA.CHOICES["cutter"]), {"", *SD.PROGRAMS})
        self.assertTrue(all(not f or any(t.startswith(f + ":") for t in SD.HELP) for _, f in SD.PROGRAMS.values()))
        self.assertIn("&lt;b&gt;", SD.paper("Film", [dict(a=61.0, b=62.0, name="<b>", note="")]))

    def test_wahl_bleibt(self):
        """Die Wahl gilt für den nächsten Film. Ein geöffnetes Projekt ändert sie nicht"""
        p = mock.patch.dict(os.environ, APPDATA=self.path("daten"))
        p.start()
        self.addCleanup(p.stop)
        a, b, out = self.quellen()
        base = dict(en_path=a, de_path=b, out_dir=out, out_name="x", mux_mkv=True)
        self.assertEqual(WA.make_job(dict(base, cutter="reaper")).cutter, "reaper")
        self.assertEqual(WA._read_json(WA._data_file("browser_einstellungen.json"))["cutter"], "reaper")
        pj = self.path("x.dubsplice.json")
        with open(pj, "w", encoding="utf-8") as f:
            json.dump(dict(version=1, segs=[], job=dict(en_path=a, de_path=b)), f)
        with mock.patch.object(WA, "project", lambda p: dict(path=p, en_path=a, de_path=b, en_track=0, de_track=0)):
            WA.make_job(dict(base, cutter="", project_file=pj))
        self.assertEqual(WA._read_json(WA._data_file("browser_einstellungen.json"))["cutter"], "reaper")
        self.assertRaises(WA.Problem, WA.make_job, dict(base, cutter="magix"))


if __name__ == "__main__":
    main()
