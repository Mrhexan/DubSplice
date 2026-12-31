"""Ausschnitt zum Mitschicken: klein, ohne Namen, und der Schnittplan passt zu den Ausschnitten."""
import contextlib
import io
import json
import os
from unittest import main

import numpy as np
from hilfe import Fall, ffmpeg, film, movie, SR, write
from dubsplice import cli, ff, sample as SMP


class Ausschnitt(Fall):
    def test_stelle_laesst_sich_nachrechnen(self):
        """Der andere Film läuft 4 % schneller und beginnt 10 s später. Im Ausschnitt liegen beide mit dem kleinen Plan genau aufeinander."""
        en, de = film(4)
        r = 25 / 24
        a = movie(self.path("Geheimer Titel.mkv"), en, 3)
        slow = np.concatenate([np.zeros(10 * SR, np.float32), de.astype(np.float32)])
        g = write(self.path("t.flac"), np.interp(np.arange(0, len(slow) - 1, r), np.arange(len(slow)), slow))
        ffmpeg("-i", g, "-i", g, "-map", "0:a", "-map", "1:a", "-c", "copy", "-metadata", "title=Geheimer Titel", "-metadata:s:a:0", "title=Geheim", self.path("Geheime Fassung.mka"))
        p = self.path("Film.dubsplice.json")
        with open(p, "w", encoding="utf-8") as f:
            json.dump(dict(version=1, job=dict(en_path=a, en_track=0, de_path=self.path("Geheime Fassung.mka"), de_track=1, ref_lang="en", adj_lang="de", deepl_key="geheim", out_name="Geheimer Titel"), ratio=[25, 24], E_dur=150.0, G_dur=160.0,
                           segs=[dict(src="de", a=0.0, b=70.0, d=10.0), dict(src="en", a=70.0, b=75.0), dict(src="de", a=75.0, b=90.0, d=10.0), dict(src="de", a=90.0, b=150.0, d=-80.0)]), f)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main(["--sample-spot", p, "1:20", self.path("aus")]), 0)
        out = [self.path("aus", n) for n in (SMP.FILM, SMP.DUB, "ausschnitt.dubsplice.json")]
        self.assertTrue(all(os.path.isfile(x) for x in out))
        with open(out[2], encoding="utf-8") as f:
            text = f.read()
        self.assertNotIn("eheim", text)
        self.assertNotIn(self.dir, text)
        for x in out[:2]:
            i = ff.probe(x)
            self.assertFalse(any("eheim" in str(v) for v in (i.get("title"), *(t.get("title") for t in i["audio"]))))
        d = json.loads(text)
        self.assertEqual((d["E_dur"], d["stelle"], len(ff.probe(out[1])["audio"]), d["job"]["de_track"]), (60.0, 30.0, 2, 1))
        self.assertEqual([(s["src"], s["a"], s["b"]) for s in d["segs"]], [("de", 0.0, 20.0), ("en", 20.0, 25.0), ("de", 25.0, 40.0), ("en", 40.0, 60.0)])       # das letzte Stück kam von ganz woanders
        E, G = ff.read_all_mono(out[0], 0, 8000), ff.read_all_mono(out[1], 1, 8000)
        G = np.interp(np.arange(int(len(G) * r)) / r, np.arange(len(G)), G)
        for s in d["segs"]:
            if s["src"] == "de":
                t = s["a"] + 3
                u, w = E[int(t * 8000):int((t + 6) * 8000)], G[int((t + s["d"] - 0.2) * 8000):int((t + s["d"] + 6.2) * 8000)]
                self.assertLess(abs(int(np.argmax(np.correlate(w, u, "valid"))) / 8 - 200), 12)


if __name__ == "__main__":
    main()
