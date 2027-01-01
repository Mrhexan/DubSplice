"""Versteckte Untertitel (Closed Captions, CEA-608) aus dem Bild amerikanischer DVDs und Fernsehaufnahmen lesen.

Sie stecken in den Bilddaten selbst und tauchen deshalb in keiner Spurliste auf. Wird das Bild unverändert kopiert, bleiben sie auch im fertigen Film."""
import os
import re
import tempfile

from . import ff, output as O

MARKS = (b"\x00\x00\x01\xb2CC\x01\xf8", b"GA94\x03")          # so beginnen sie auf DVD und im Fernsehen
PIECE, PLACES = 8 << 20, (0.1, 0.3, 0.5, 0.7)


def there(path):
    """Gibt es im Bild versteckte Untertitel? Liest nur ein paar Stücke der Datei"""
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as f:
            for k in PLACES if size > 4 * PIECE else (0,):
                f.seek(int(size * k))
                b = f.read(PIECE)
                if sum(b.count(m) for m in MARKS) >= 5:
                    return True
    except OSError:
        pass
    return False


def _name(path):
    """Dateiname für einen Filter von ffmpeg: Er wird zweimal gelesen und darum zweimal geschützt"""
    s = os.path.abspath(path).replace("\\", "/") if os.name == "nt" else os.path.abspath(path)
    s = re.sub(r"([\\':])", r"\\\1", s)
    return re.sub(r"([\\'\[\],;])", r"\\\1", s)


def _calm(rows):
    """Durchgehende Grossbuchstaben in gewöhnliche Schreibweise, sonst übersetzt sie niemand richtig. Ein Satz darf über mehrere Zeilen gehen."""
    out, last, end = [], 0.0, True
    for a, b, t in rows:
        t = re.sub(r"([.!?…][\"']?\s+|^[-–]\s*)([a-zà-ÿ])", lambda m: m[1] + m[2].upper(), t.lower(), flags=re.M)
        if end or a - last > 2:
            t = re.sub(r"[^\W\d_]", lambda m: m[0].upper(), t, count=1)
        out.append((a, b, re.sub(r"\bi\b", "I", t)))
        last, end = b, t.rstrip("\"' ")[-1:] in ".!?…"
    return out


def clean(cues):
    """Nur Gesprochenes: ohne Gestaltung, Geräusche, Sprechernamen und Musiknoten"""
    rows = []
    for a, b, t in cues:
        t = re.sub(r"\{\\[^}]*\}|<[^>]+>", "", t).replace("\\h", " ").replace("‘", "'").replace("’", "'")
        t = re.sub(r"\[[^\]]*\]|\([^)]*\)", " ", t)
        t = re.sub(r"(?m)^\s*(?:>>+\s*)?(?:[A-Z][A-Z .']{1,20}:\s+)?", "", t)
        t = "\n".join(x for x in (re.sub(r"\s+", " ", x).strip() for x in t.split("\n")) if re.search(r"\w", x))
        if t and "♪" not in t:
            rows.append((a, b, t))
    text = "".join(c for *_, t in rows for c in t if c.isalpha())
    if text and sum(c.isupper() for c in text) > 0.8 * len(text):
        rows = _calm(rows)
    return rows


def read(path):
    """[(von, bis, Text)] in Zeiten der Datei"""
    with tempfile.TemporaryDirectory(prefix="dubsplice_") as td:
        out = os.path.join(td, "cc.srt")
        ff.run([ff.FFMPEG, "-v", "error", "-nostdin", "-y", "-f", "lavfi", "-i", f"movie={_name(path)}[out0+subcc]", "-map", "0:s", "-c:s", "srt", out])
        return clean(O.parse_srt(O.read_text_file(out)))
