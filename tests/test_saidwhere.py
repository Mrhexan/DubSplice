"""Ein Wort in der Synchronspur finden."""
import types
from unittest import main, mock

import numpy as np
from hilfe import Fall
from dubsplice import saidwhere as SW, webapp as WA
from dubsplice.jobs import Job


class Wort(Fall):
    LINES = [(10, 12, "Geh nach Hause, John!"), (20, 22, "Das Haus ist leer."), (30, 31, "Wir gehen"), (31.5, 33, "nach Hause."), (40, 42, "Große Straße")]

    def hear(self, a, b):
        """Jedes Wort einer Zeile bekommt gleich viel Zeit"""
        out = []
        for u, v, t in self.LINES:
            if v > a and u < b:
                w = t.split()
                out += [(u + (v - u) * k / len(w), u + (v - u) * (k + 1) / len(w), x) for k, x in enumerate(w)]
        return out

    def find(self, t, **k):
        return SW.find(self.LINES, t, self.hear, **k)

    def test_ein_wort(self):
        got = self.find("Haus")
        self.assertEqual([(round(x["a"], 1), x["exact"]) for x in got], [(20.4, True), (10.9, False), (32.2, False)])
        self.assertEqual(self.find("Auto"), [])
        self.assertEqual(self.find(" ?! "), [])

    def test_mehrere_woerter_auch_ueber_zwei_zeilen(self):
        self.assertEqual([x["text"] for x in self.find("nach Hause")], ["Geh nach Hause, John!", "nach Hause."])
        x, = self.find("gehen nach")
        self.assertAlmostEqual(x["a"], 30.44, delta=0.01)
        self.assertAlmostEqual(x["b"], 32.31, delta=0.01)

    def test_schreibweise(self):
        self.assertEqual(len(self.find("GROSSE strasse")), 1)
        self.assertEqual(len(self.find("grosse Stra")), 1)
        self.assertEqual(len(self.find("Haus", most=2)), 2)

    def test_im_editor(self):
        """Die Mitschrift zählt in der Zeit der Datei, der Schnittplan nach dem Tempo. Der Vorschlag muss im Schnittplan stimmen"""
        q, job = WA.Queue(), Job(en_path="y", en_track=0, de_path="x", de_track=0, out_dir="", adj_lang="de")
        q.review = dict(segs=[dict(src="de", a=0.0, b=100.0, d=1.0)], job=job, control=types.SimpleNamespace(sound=(np.zeros(8000 * 99, np.float32),) * 2, voices=None), frames=dict(en_video="x"), _src=(None, None), res=dict(E_dur=99.0, G_dur=99.0, ratio=1.25))
        slow = [(a / 1.25, b / 1.25, t) for a, b, t in self.LINES]
        seen = []

        def heard(_, x, lang):
            seen.append(len(x) / 16000)
            return [(0.5 + k * 0.4, 0.8 + k * 0.4, w, 1.0) for k, w in enumerate("Das Haus ist leer".split())]
        with mock.patch.object(WA.ff, "probe", return_value=dict(audio=[dict(rel=0)])), mock.patch.object(WA.TS, "write", return_value=slow), mock.patch.object(WA.SP, "whisper_available", return_value=True), \
                mock.patch.object(WA.SP, "get_model"), mock.patch.object(WA.SP, "transcribe_words", side_effect=heard):
            r = q.anchor_say(dict(a=50, b=53, text="leer"))
            self.assertEqual(q.anchor_say(dict(a=50, b=53, text="Auto"))["items"], [])
            with self.assertRaises(WA.Problem):
                q.anchor_say(dict(a=50, b=53, text=" "))
        x, = r["items"]
        self.assertAlmostEqual(50 + x["d"], 19.5 + 1.7 - SW.ROOM, delta=0.01)
        self.assertAlmostEqual(x["b"] - 50, 0.3 + 2 * SW.ROOM, delta=0.01)
        self.assertAlmostEqual(seen[0], 3.0, delta=0.05)


if __name__ == "__main__":
    main()
