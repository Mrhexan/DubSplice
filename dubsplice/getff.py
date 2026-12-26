"""ffmpeg auf Knopfdruck laden: eine feste Fassung aus einer festen Quelle. Die Prüfsumme steht hier im Programm, eine veränderte Datei wird nie ausgeführt.

Geladen wird nur, wenn der Benutzer es verlangt. ffmpeg landet im Ordner von DubSplice, am System ändert sich nichts."""
import hashlib
import os
import platform
import stat
import subprocess
import sys
import tempfile
import zipfile

from . import download as DL, ff

MAC = "https://ffmpeg.martin-riedl.de/download/macos/"
# (System, Prozessor): Quelle, Größe in MB, [(Adresse, SHA-256, Dateien darin)]
SOURCES = {
    ("darwin", "arm64"): ("ffmpeg.martin-riedl.de", 57, [
        (MAC + "arm64/1795207104_9.1/ffmpeg.zip", "1f66e9a690a7f1c9e60b012379f8869c11818d1797f45b21dbb2f2564ba61ae1", ("ffmpeg",)),
        (MAC + "arm64/1795207104_9.1/ffprobe.zip", "6ef2df5f575042923a28537ab37adf936f28bf3e7b85de23a1447ed447ec1dbd", ("ffprobe",))]),
    ("darwin", "x86_64"): ("ffmpeg.martin-riedl.de", 68, [
        (MAC + "amd64/1795212433_9.1/ffmpeg.zip", "35b3d82cccc2c1d644d49d15f5e57eb913a08ef68f798042c90eecec62c51f1e", ("ffmpeg",)),
        (MAC + "amd64/1795212433_9.1/ffprobe.zip", "41ca7b7cba7992e33f1da3f1bf54db8ec103a4d387b1bfac3162062e8b1074ad", ("ffprobe",))]),
    ("win32", "x86_64"): ("github.com/GyanD/codexffmpeg", 119, [
        ("https://github.com/GyanD/codexffmpeg/releases/download/9.1/ffmpeg-9.1-essentials_build.zip", "b9bbbb3acece000cbeec994f856649354e52c773807841e78908374b24d658fd", ("ffmpeg.exe", "ffprobe.exe", "LICENSE"))]),
}


def _here():
    m = platform.machine().lower()
    if sys.platform == "win32" and m == "arm64":          # Windows nennt den echten Prozessor, auch wenn DubSplice selbst übersetzt läuft (etwa in einer virtuellen Maschine auf einem Apple-Mac). Dann läuft auch dieses ffmpeg
        m = "amd64"
    return sys.platform, {"amd64": "x86_64", "aarch64": "arm64"}.get(m, m)


def offer():
    """Was sich hier laden ließe: dict(source, mb, folder), oder None, wenn ffmpeg schon da ist oder es für dieses System keine Quelle gibt"""
    if ff.FFMPEG and ff.FFPROBE or _here() not in SOURCES:
        return None
    source, mb, _ = SOURCES[_here()]
    return dict(source=source, mb=mb, folder=folder())


def folder():
    return os.path.join(ff.data_root(), "ffmpeg", "bin")


def _sum(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while b := f.read(1 << 20):
            h.update(b)
    return h.hexdigest()


def unpack(archive, names, to):
    """Nur die genannten Dateien aus dem Archiv, ohne Ordner. ValueError, wenn eine fehlt"""
    os.makedirs(to, exist_ok=True)
    with zipfile.ZipFile(archive) as z:
        for n in names:
            m = next((x for x in z.namelist() if x.rsplit("/", 1)[-1] == n), None)
            if m is None:
                raise ValueError(f"Im geladenen Archiv fehlt {n}.")
            p = os.path.join(to, n)
            with z.open(m) as src, open(p + ".neu", "wb") as f:
                while b := src.read(1 << 20):
                    f.write(b)
            os.chmod(p + ".neu", os.stat(p + ".neu").st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
            os.replace(p + ".neu", p)


def load(what, source, mb, files, to, say):
    """Dateien laden, mit der festen Prüfsumme vergleichen und auspacken. RuntimeError mit verständlichem Text, wenn etwas nicht stimmt"""
    done, whole = 0, mb * 1e6
    with tempfile.TemporaryDirectory(prefix="dubsplice_") as td:
        for k, (url, want, names) in enumerate(files):
            p = os.path.join(td, f"{k}.zip")
            try:
                DL.fetch(url, p, what, lambda d, t, speed, eta, base=done: say(min(0.95, (base + d) / whole), DL.status_text(what, base + d, max(whole, base + d), speed, eta)))
            except ff.Cancelled:
                raise
            except (OSError, RuntimeError) as e:
                raise RuntimeError(f"{what} ließ sich nicht von {source} laden ({getattr(e, 'reason', None) or e}). Prüfe die Verbindung und versuche es noch einmal.") from None
            done += os.path.getsize(p)
            say(min(0.96, done / whole), "Prüfsumme wird verglichen")
            if _sum(p) != want:
                raise RuntimeError("Die geladene Datei ist nicht die erwartete. Sie wurde verworfen und nicht gestartet.")
            try:
                unpack(p, names, to)
            except (zipfile.BadZipFile, ValueError, OSError) as e:
                raise RuntimeError(f"{what} ließ sich nicht entpacken: {e}") from None
            os.remove(p)


def install(say=lambda f, t="": None):
    """Laden, prüfen, einrichten und einmal starten. Rückgabe: Pfad von ffmpeg. RuntimeError mit verständlichem Text, wenn etwas nicht stimmt"""
    if _here() not in SOURCES:
        raise RuntimeError("Für dieses System gibt es hier keine fertige Fassung. Installiere ffmpeg mit der Paketverwaltung.")
    load("ffmpeg", *SOURCES[_here()], folder(), say)
    ff.find_again()
    say(0.98, "ffmpeg wird einmal gestartet")
    try:
        ok = bool(ff.FFMPEG and ff.FFPROBE) and subprocess.run([ff.FFMPEG, "-version"], capture_output=True, timeout=60, **ff._POPEN_KW).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        ok = False
    if not ok:
        raise RuntimeError("ffmpeg ist geladen, startet aber nicht. Installiere es bitte von Hand.")
    say(1.0, "Fertig")
    return ff.FFMPEG
