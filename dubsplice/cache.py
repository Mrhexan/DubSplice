"""Messungen aufheben: Wer denselben Film noch einmal anpasst (andere Einstellungen, andere Sprache, zweite Fassung), muss ihn nicht neu lesen.

Gespeichert werden Messwerte, kein Bild, und vom Ton nur eine kleine Fassung in Telefonqualität (mono, 8 kHz), an der geprüft wird. Sie hat ihre eigene Grenze. Eine Datei wird an Größe, Änderungszeit und Stichproben ihres Inhalts erkannt, nicht am
Namen; der Name steht nirgends. Der Ordner bleibt unter einer festen Größe, das Älteste fällt zuerst weg."""
import hashlib
import json
import os
import shutil
import threading
import time
import zlib

import numpy as np

from . import branding as B, ff

LIMIT = 1_500_000_000       # Bytes
SOUND, FREE = 2_000_000_000, 15_000_000_000         # Bytes: so viel Prüfton höchstens, und nur wenn danach noch so viel Platz ist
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


def _sound_file(path, rel, pre, sr, patched):
    how = hashlib.sha256(repr((VERSION, rel, list(pre), sr, bool(patched))).encode()).hexdigest()[:16]
    return os.path.join(folder(), f"{sign(path)}.{how}.ton")


def sound(path, rel, pre, sr, patched=False):
    """Der Ton, an dem geprüft wird, von einem früheren Mal: genau dieselben Werte, oder None"""
    try:
        p = _sound_file(path, rel, pre, sr, patched)
        with open(p, "rb") as f:
            n, b = int.from_bytes(f.read(8), "big"), zlib.decompress(f.read())
        os.utime(p)
        if len(b) != 4 * n:
            return None
        ff.dbg("[Messungen] Prüfton aus dem Zwischenspeicher")
        return np.frombuffer(b, np.uint8).reshape(4, n).T.copy().view(np.float32).ravel()
    except (OSError, ValueError, zlib.error):
        return None


def keep_sound(x, path, rel, pre, sr, patched=False):
    """Prüfton aufheben. Beschädigte Spuren nicht: Was beim Lesen auffiel, muss jedes Mal wieder auffallen"""
    try:
        if ff.damaged(path, rel) or len(x) < 600 * sr:
            return
        p = _sound_file(path, rel, pre, sr, patched)
        if os.path.exists(p):
            return
        os.makedirs(folder(), exist_ok=True)
        if shutil.disk_usage(folder()).free < FREE:
            return
        b = zlib.compress(np.ascontiguousarray(x, np.float32).view(np.uint8).reshape(-1, 4).T.tobytes(), 1)         # gleiche Stellen der Zahlen nebeneinander packen sich besser
        tmp = f"{p}.{os.getpid()}.{threading.get_ident()}.neu"
        with open(tmp, "wb") as f:
            f.write(len(x).to_bytes(8, "big") + b)
        os.replace(tmp, p)
        tidy()
    except OSError as e:
        ff.dbg(f"[Messungen] Prüfton nicht gespeichert: {e}")


def worked_out(key, what, make):
    """Ergebnis einer Rechnung, das sich als JSON aufheben lässt: aus dem Speicher oder von make()"""
    old = by_key(key, what)
    if old is not None and "json" in old:
        return json.loads(str(old["json"]))
    new = make()
    keep_key(key, what, json=np.array(json.dumps(new)))
    return new


def of_file(path, what, make):
    """Wie worked_out, aber für Ergebnisse, die nur an der Datei hängen. Aufgehoben wird nur, was als JSON genau dasselbe bleibt"""
    old = get(path, what)
    if old is not None and "json" in old:
        return json.loads(str(old["json"]))
    new = make()
    try:
        text = json.dumps(new)
        if json.loads(text) == new:
            put(path, what, json=np.array(text))
    except (TypeError, ValueError):
        pass
    return new


def _all():
    out = []
    try:
        with os.scandir(folder()) as it:
            for e in it:
                if e.is_file() and e.name.endswith((".npz", ".neu", ".ton")):
                    s = e.stat()
                    out.append((s.st_mtime, s.st_size, e.path))
    except OSError:
        pass
    return sorted(out)


def size():
    return sum(x[1] for x in _all())


def tidy(limit=None):
    """Älteste Messungen löschen, bis der Ordner klein genug ist. Rückgabe: Zahl der gelöschten Dateien."""
    n = 0
    for mine, most in ((lambda p: p.endswith(".ton"), SOUND), (lambda p: not p.endswith(".ton"), LIMIT)):          # jede Art für sich, sonst verdrängte der Ton die Messungen
        files = [x for x in _all() if mine(x[2])]
        total = sum(x[1] for x in files)
        for used, s, p in files:
            stale = p.endswith(".neu") and time.time() - used > 3600
            if total <= (most if limit is None else limit) and not stale:
                continue
            try:
                os.remove(p)
                total -= s
                n += 1
            except OSError:
                pass
    return n
