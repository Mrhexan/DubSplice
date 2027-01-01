"""Viele DVDs auf einmal: Titel zeigen, sinnvoll vorwählen, auslesen."""
import os
from unittest import main, mock

from hilfe import Fall
from dubsplice import discread as DR, dvd as D, ff


def t(dur, cells=None, vts="01"):
    return dict(duration=dur, vts=vts, cells=[(a, b, 0, True) for a, b in cells or [(0, 99)]])


class Vorwahl(Fall):
    def take(self, ts):
        w = DR._whole(ts)
        return sorted(DR._take(ts, w)), sorted(w)

    def test_film_mit_trailern(self):
        self.assertEqual(self.take([t(90), t(5400), t(700)]), ([1], []))

    def test_serie(self):
        self.assertEqual(self.take([t(2564), t(2563), t(2565), t(300)]), ([0, 1, 2], []))

    def test_alle_folgen_am_stueck(self):
        """Der lange Titel besteht aus denselben Stücken wie die Folgen: Dann genügen die Folgen"""
        ts = [t(4000, [(0, 9), (10, 19), (20, 29)]), t(1300, [(0, 9)]), t(1350, [(10, 19)]), t(1350, [(20, 29)])]
        self.assertEqual(self.take(ts), ([1, 2, 3], [0]))

    def test_zwei_filme(self):
        self.assertEqual(self.take([t(5400), t(5000), t(600)]), ([0, 1], []))

    def test_kurzfilm_und_leer(self):
        self.assertEqual(self.take([t(600), t(200)])[0], [0])
        self.assertEqual(self.take([]), ([], []))


class Auslesen(Fall):
    def disc(self, name, *durs, locked=False):
        p = self.path(name)
        os.makedirs(p, exist_ok=True)
        return dict(path=p, locked=locked, titles=[dict(no=i + 1, duration=d, size=1000) for i, d in enumerate(durs)])

    def lesen(self, picks, found, out="", convert=None, free=1e12):
        with mock.patch.object(D, "convert", convert or (lambda p, log, say, to, no: to)), mock.patch("shutil.disk_usage", lambda p: mock.Mock(free=free)), \
                mock.patch.object(D, "target", lambda p: p + ".mkv"):
            return DR.read(picks, found, out)

    def test_namen(self):
        a, b, c = self.disc("A", 5400, 90), self.disc("X/DVD1", 2500, 2500), self.disc("Y/DVD1", 5000)
        out = self.path("ziel")
        os.makedirs(out)
        r = self.lesen([(a["path"], 1), (b["path"], 1), (b["path"], 2), (c["path"], 1)], [a, b, c], out)
        self.assertEqual([os.path.basename(f) for f in r["files"]], ["A.mkv", "X DVD1 Titel 01.mkv", "X DVD1 Titel 02.mkv", "Y DVD1.mkv"])
        self.assertEqual(self.lesen([(a["path"], 2)], [a])["files"], [self.path("A Titel 02.mkv")])              # ohne Ziel: neben die DVD

    def test_fehler_und_abbruch(self):
        a = self.disc("A", 2500, 2500, 2500)
        picks = [(a["path"], n) for n in (1, 2, 3)]

        def convert(p, log, say, to, no, what=D.DvdError("beschädigt")):
            if no == 2:
                raise what
            return to
        r = self.lesen(picks, [a], convert=convert)
        self.assertEqual((len(r["files"]), len(r["bad"]), r["stopped"]), (2, 1, False))
        r = self.lesen(picks, [a], convert=lambda *x: convert(*x, ff.Cancelled()))
        self.assertEqual((len(r["files"]), r["stopped"]), (1, True))

    def test_was_nicht_geht(self):
        a, b = self.disc("A", 5400), self.disc("B", 5400, locked=True)
        for picks, more in (([], {}), ([(b["path"], 1)], {}), ([(a["path"], 9)], {}), ([("/fremd", 1)], {}), ([(a["path"], 1)], dict(out=self.path("fehlt"))), ([(a["path"], 1)], dict(free=10))):
            with self.assertRaises(DR.DiscError):
                self.lesen(picks, [a, b], **more)

    def test_spuren_waehlen(self):
        x = dict(audio=["Deutsch (AC3)", "Englisch (AC3)", "Englisch (DTS), Kommentar"], subs=["Deutsch"])
        self.assertEqual(DR.dropped(x, dict(audio=None, subs=None)), (None, False))
        self.assertEqual(DR.dropped(x, dict(audio=["Deutsch", "Englisch"], subs=None)), (dict(audio={2}, subs=set(), rest=False), False))
        self.assertEqual(DR.dropped(x, dict(audio=None, subs=[])), (dict(audio=set(), subs={0}, rest=True), False))
        self.assertEqual(DR.dropped(x, dict(audio=["Italienisch"], subs=None)), (None, True))               # nie ganz ohne Ton

    def test_fehlende_sprache_wird_gesagt(self):
        a, got = self.disc("A", 2500, 2500), []
        a["titles"][0].update(audio=["Deutsch (AC3)", "Englisch (AC3)"], subs=[])
        a["titles"][1].update(audio=["Englisch (AC3)"], subs=[])
        with mock.patch.object(D, "convert", lambda p, log, say, to, no, drop=None: got.append(drop) or to), mock.patch.object(D, "target", lambda p: p + ".mkv"):
            r = DR.read([(a["path"], 1), (a["path"], 2)], [a], keep=dict(audio=["Deutsch"], subs=None))
        self.assertEqual((got[0]["audio"], got[1], len(r["files"]), len(r["bad"])), ({1}, None, 2, 1))

    def test_spuren_je_titel(self):
        a, got = self.disc("A", 2500, 2500, 2500), {}
        for x in a["titles"]:
            x.update(audio=["Deutsch (AC3)", "Englisch (AC3)"], subs=["Deutsch"])
        with mock.patch.object(D, "convert", lambda p, log, say, to, no, drop=None: got.update({no: drop}) or to), mock.patch.object(D, "target", lambda p: p + ".mkv"):
            r = DR.read([[a["path"], 1, [1], []], [a["path"], 2, [], []], [a["path"], 3, [0, 1], [0]]], [a])
        self.assertEqual(got, {1: dict(audio={1}, subs=set(), rest=False), 2: None, 3: dict(audio=set(), subs={0}, rest=True)})
        self.assertEqual(len(r["bad"]), 1)                      # der dritte behält seinen Ton, und das wird gesagt

    def test_kennzeichen(self):
        """Eine Datei ohne Deutsch gilt nicht als vollständig ausgelesen"""
        self.assertEqual(D.kept_note(None), "")
        self.assertEqual(D.kept_note(dict(audio=set(), subs=set())), "")
        self.assertEqual(D.kept_note(dict(audio={1, 0}, subs={2}, rest=True)), "a0 a1 s2 rest")

    def test_suchen(self):
        os.makedirs(self.path("leer"))
        for p in ("leer", "fehlt"):
            with self.assertRaises(DR.DiscError):
                DR.scan([self.path(p)])
        os.makedirs(self.path("S", "D2", "VIDEO_TS"))
        os.makedirs(self.path("S", "D1", "VIDEO_TS"))
        seen = []
        with mock.patch.object(D, "is_dvd", lambda p: os.path.basename(p) in ("D1", "D2", "VIDEO_TS")), mock.patch.object(DR, "look", lambda p: seen.append(os.path.basename(p)) or dict(name=p, titles=[1])):
            DR.scan([self.path("S"), self.path("S", "D2", "VIDEO_TS")])
        self.assertEqual(seen, ["D1", "D2"])                                    # jede Scheibe einmal, auch wenn sie doppelt genannt ist


if __name__ == "__main__":
    main()
