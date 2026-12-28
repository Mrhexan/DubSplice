"""Messungen aufheben: Wer denselben Film noch einmal anpasst (andere Einstellungen, andere Sprache, zweite Fassung), muss ihn nicht neu lesen.

Gespeichert werden nur Messwerte, kein Ton und kein Bild. Eine Datei wird an Größe, Änderungszeit und Stichproben ihres Inhalts erkannt, nicht am
Namen; der Name steht nirgends. Der Ordner bleibt unter einer festen Größe, das Älteste fällt zuerst weg."""
import hashlib
import os
import time

import numpy as np

from . import branding as B, ff

LIMIT = 1_500_000_000       # Bytes
VERSION = 1                 # erhöhen, wenn sich eine Messung ändert


def folder():
    return os.path.join(B.data_dir(), "messungen")


def sign(path):
    """Kennung des Inhalts einer Datei, ohne sie ganz zu lesen."""
    s = os.stat(path)
    h = hashlib.sha256(f"{VERSION}|{s.st_size}|{int(s.st_mtime)}".encode())
    with open(path, "rb") as f:
        for at in (0, s.st_size // 3, 2 * s.st_size // 3, max(0, s.st_size - 65536)):
            f.seek(at)
            h.update(f.read(65536))
    return h.hexdigest()[:32]


def _file(path, what):
    if len(ff.inp(path)) > 2:                    # kaputtes Verzeichnis: Was vor dieser Erkennung gemessen wurde, reicht nur bis zum Abbruch
        what += "-ganz"
    return os.path.join(folder(), f"{sign(path)}.{what}.npz")


def get(path, what):
    """Messung laden: dict von Feldern oder None."""
    try:
        p = _file(path, what)
        with np.load(p, allow_pickle=False) as z:
            d = {k: z[k] for k in z.files}
        os.utime(p)                             # zuletzt gebraucht
        ff.dbg(f"[Messungen] {what} aus dem Zwischenspeicher")
        return d
    except (OSError, ValueError, KeyError, EOFError):
        return None
    except Exception as e:      # noqa: BLE001 – beschädigte Datei: neu messen
        ff.dbg(f"[Messungen] {what} nicht lesbar: {e}")
        return None


def put(path, what, **arrays):
    """Messung aufheben. Scheitert das, schadet es nicht."""
    try:
        os.makedirs(folder(), exist_ok=True)
        p = _file(path, what)
        tmp = f"{p}.{os.getpid()}.neu"
        with open(tmp, "wb") as f:
            np.savez_compressed(f, **arrays)
        os.replace(tmp, p)
        tidy()
    except OSError as e:
        ff.dbg(f"[Messungen] nicht gespeichert: {e}")


def by_key(key, what):
    """Messung zu einer selbst gebildeten Kennung"""
    try:
        p = os.path.join(folder(), f"{VERSION}{key}.{what}.npz")
        with np.load(p, allow_pickle=False) as z:
            d = {k: z[k] for k in z.files}
        os.utime(p)
        return d
    except Exception:       # noqa: BLE001 – fehlt oder beschädigt: neu messen
        return None


def keep_key(key, what, **arrays):
    try:
        os.makedirs(folder(), exist_ok=True)
        p = os.path.join(folder(), f"{VERSION}{key}.{what}.npz")
        tmp = f"{p}.{os.getpid()}.neu"
        with open(tmp, "wb") as f:
            np.savez_compressed(f, **arrays)
        os.replace(tmp, p)
        tidy()
    except OSError as e:
        ff.dbg(f"[Messungen] nicht gespeichert: {e}")


def _all():
    out = []
    try:
        with os.scandir(folder()) as it:
            for e in it:
                if e.is_file() and e.name.endswith((".npz", ".neu")):
                    s = e.stat()
                    out.append((s.st_mtime, s.st_size, e.path))
    except OSError:
        pass
    return sorted(out)


def size():
    return sum(x[1] for x in _all())


def tidy(limit=None):
    """Älteste Messungen löschen, bis der Ordner klein genug ist. Rückgabe: Zahl der gelöschten Dateien."""
    files, total, n = _all(), size(), 0
    for used, s, p in files:
        stale = p.endswith(".neu") and time.time() - used > 3600
        if total <= (LIMIT if limit is None else limit) and not stale:
            continue
        try:
            os.remove(p)
            total -= s
            n += 1
        except OSError:
            pass
    return n
