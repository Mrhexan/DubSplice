"""Gemeinsames für die Tests: künstliche Filme, Dateien mit vielen Spuren, Aufträge ohne Fenster."""
import atexit
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import unittest.mock

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "tools")]
import genauigkeit as GZ                                    # noqa: E402
from dubsplice import ff, output as O                         # noqa: E402
from dubsplice.pipeline import Job, run_job                   # noqa: E402

# Einstellungen, Verlauf und Lerndaten der Tests kommen nie in den echten Ordner des Nutzers
DATA = tempfile.mkdtemp(prefix="dubsplice_testdaten_")
os.environ["APPDATA"] = DATA
atexit.register(shutil.rmtree, DATA, True)

SR = 48000
FLAC = next(f for f in O.FORMAT_NAMES if f.startswith("FLAC"))


class Fall(unittest.TestCase):
    """Test mit eigenem Ordner, der danach verschwindet."""

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="dubsplice_test_")
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.addCleanup(ff.CANCEL.clear)
        ff.CANCEL.clear()
        real = subprocess.Popen.__init__

        def start(me, args, *a, **k):
            """Windows lehnt Befehle über 32.767 Zeichen ab, Mac und Linux nehmen viel mehr: Damit das hier schon auffällt"""
            n = len(args if isinstance(args, str) else subprocess.list2cmdline([str(x) for x in args]))
            if n > 30000:
                raise AssertionError(f"Zu langer Befehl für Windows ({n} Zeichen): {str(args)[:200]}")
            real(me, args, *a, **k)
        p = unittest.mock.patch.object(subprocess.Popen, "__init__", start)
        p.start()
        self.addCleanup(p.stop)

    def path(self, *p):
        return os.path.join(self.dir, *p)


def ffmpeg(*args, data=None):
    subprocess.run([ff.FFMPEG, "-v", "error", "-y", *args], check=True, input=data, stdin=None if data is not None else subprocess.DEVNULL)


def write(path, x, *codec):
    x = np.asarray(x, np.float32)
    ch = 1 if x.ndim == 1 else x.shape[1]
    ffmpeg("-f", "f32le", "-ar", str(SR), "-ac", str(ch), "-i", "pipe:0", *codec, path, data=x.tobytes())
    return path


def film(seed=1):
    """(Referenz-Ton, Ton der anderen Sprache) desselben Films, 150 s: gleiche Musik und Geräusche, andere Stimmen."""
    rng = np.random.default_rng([seed, 77])
    me, g = GZ.score(rng), int(rng.integers(1 << 30))
    return (me + GZ.voice(rng, np.random.default_rng(g)), me + GZ.voice(rng, np.random.default_rng(g)))


def movie(path, sound, scenes):
    """Datei mit Bild (25 Bilder/s, alle 1 bis 4 s eine andere Szene) und Ton. scenes: Zufallszahl des Films."""
    rng, frames = np.random.default_rng(scenes), []
    while len(frames) < 150 * 25:
        img = np.kron(rng.integers(20, 235, (9, 16)), np.ones((10, 10))).astype(np.uint8)
        frames += [img] * int(rng.integers(25, 100))
    raw = np.stack(frames[:150 * 25]).tobytes()
    wav = write(path + ".flac", sound)
    ffmpeg("-f", "rawvideo", "-pix_fmt", "gray", "-s", "160x90", "-r", "25", "-i", "pipe:0", "-i", wav, "-c:v", "libx264", "-preset", "ultrafast",
           "-pix_fmt", "yuv420p", "-c:a", "copy", path, data=raw)
    return path


def holey_avi(path, source, lost):
    """AVI wie von einem Aufnahmeprogramm, das Ton verliert: Die Ton-Blöcke mit diesen Nummern sind leer. source: Datei aus movie()."""
    import struct
    ffmpeg("-i", source, "-c:v", "mpeg4", "-q:v", "4", "-c:a", "ac3", "-b:a", "256k", path + ".avi")
    with open(path + ".avi", "rb") as f:
        x = f.read()
    m = x.index(b"movi") - 8
    end, pos, out, k = m + 8 + struct.unpack("<I", x[m + 4:m + 8])[0], m + 12, [b"movi"], 0
    while pos + 8 <= end:
        n = struct.unpack("<I", x[pos + 4:pos + 8])[0]
        nxt = pos + 8 + n + (n & 1)
        gone = x[pos:pos + 4] == b"01wb" and k in lost
        k += x[pos:pos + 4] == b"01wb"
        out.append(x[pos:pos + 4] + bytes(4) if gone else x[pos:nxt])
        pos = nxt
    movi = b"".join(out)
    body = x[8:m] + b"LIST" + struct.pack("<I", len(movi)) + movi
    with open(path, "wb") as f:
        f.write(b"RIFF" + struct.pack("<I", len(body)) + body)
    return k


def job(en, de, out, **k):
    d = dict(en_path=en, en_track=0, de_path=de, de_track=0, out_dir=out, mux_mkv=False, fmt=FLAC, speech_cuts=False, review=False,
             previews=False, tv_recording=False, dialog_check=False, grade=False)
    d.update(k)
    return Job(**d)


def run(j, stop=None, frac=0.0):
    """Auftrag rechnen. stop: im Schritt mit diesem Namen abbrechen. Rückgabe: (Ergebnis, Protokoll)."""
    log = []

    def progress(d):
        if stop and stop in d["step"] and d["step_frac"] >= frac:
            ff.CANCEL.set()
    return run_job(j, log.append, progress, ask=lambda q: True), log


def rich_file(path, folder):
    """Kleine MKV mit allem, was verloren gehen könnte: zwei Tonspuren, drei Untertitel, Kapitel, Schrift, Titel."""
    srt, chap, font = (os.path.join(folder, n) for n in ("u.srt", "k.txt", "schrift.ttf"))
    with open(srt, "w", encoding="utf-8") as f:
        f.write("1\n00:00:01,000 --> 00:00:02,000\nText\n")
    with open(chap, "w", encoding="utf-8") as f:
        f.write(";FFMETADATA1\n[CHAPTER]\nTIMEBASE=1/1000\nSTART=0\nEND=4000\ntitle=Eins\n"
                "[CHAPTER]\nTIMEBASE=1/1000\nSTART=4000\nEND=8000\ntitle=Zwei\n")
    with open(font, "wb") as f:
        f.write(b"schrift")
    ffmpeg("-f", "lavfi", "-i", "testsrc=s=160x120:d=8:r=25", "-f", "lavfi", "-i", "sine=d=8", "-f", "lavfi", "-i", "sine=330:d=8",
           "-i", srt, "-i", srt, "-i", srt, "-i", chap, "-attach", font, "-metadata:s:t", "mimetype=font/ttf", "-map", "0", "-map", "1",
           "-map", "2", "-map", "3", "-map", "4", "-map", "5", "-map_chapters", "6", "-c:v", "libx264", "-preset", "ultrafast",
           "-c:a", "ac3", "-c:s", "srt", "-disposition:a:0", "default", "-disposition:a:1", "comment", "-disposition:s:0", "forced",
           "-disposition:s:1", "hearing_impaired", "-disposition:s:2", "0", "-metadata:s:a:0", "language=eng", "-metadata:s:a:1",
           "language=eng", "-metadata:s:a:1", "title=Regisseur", "-metadata:s:s:0", "language=ger", "-metadata:s:s:1", "language=eng",
           "-metadata:s:s:2", "language=fre", "-metadata", "title=Mein Film", "-metadata", "DATE=1991", "-default_mode", "infer_no_subs", path)
    return ff.probe(path)
