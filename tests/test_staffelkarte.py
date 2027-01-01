"""Fertige Folgen gehören zu einer Staffel, wenn sie im selben Ordner liegen und gleich heißen."""
from unittest import main

from hilfe import Fall
from dubsplice import webapp as WA


class Staffel(Fall):
    def of(self, *p, **more):
        return WA._season(dict(dict(output=self.path(*p), clip=False), **more))

    def test_gleiche_staffel(self):
        a, b = self.of("S", "Timber Tales - S01E01 - Anfang.mkv"), self.of("S", "Timber.Tales.S01E02.Mitte.GERMAN.DL.576p.mkv")
        self.assertEqual(a["key"], b["key"])
        self.assertEqual((a["show"], a["season"], a["no"], a["code"], a["title"]), ("Timber Tales", 1, 1, "S01E01", "Anfang"))
        self.assertEqual(b["title"], "Mitte")

    def test_was_nicht_dazugehoert(self):
        a = self.of("S", "Timber Tales - S01E01.mkv")
        for other in (self.of("T", "Timber Tales - S01E02.mkv"), self.of("S", "Timber Tales - S02E01.mkv"), self.of("S", "Andere Serie - S01E02.mkv")):
            self.assertNotEqual(a["key"], other["key"])
        self.assertIsNone(self.of("S", "Ein Film (1990).mkv"))
        self.assertIsNone(self.of("S", "Timber Tales - S01E01 Testclip.mkv", clip=True))


if __name__ == "__main__":
    main()
