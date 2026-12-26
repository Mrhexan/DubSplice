"""Name der Projektdatei neben dem fertigen Film. Bis Ende 2026 endete sie anders, solche Dateien gehen weiter auf."""
import os

END = ".dubsplice.json"
OLD = ".dubsync.json"


def is_project(name):
    return name.lower().endswith((END, OLD))


def stem(path):
    """Der Pfad ohne die Endung der Projektdatei"""
    return next((path[:-len(e)] for e in (END, OLD) if path.lower().endswith(e)), path)


def beside(base):
    """Die Projektdatei zu diesem Namen: die vorhandene, auch mit alter Endung, sonst der Pfad der neuen"""
    return next((base + e for e in (END, OLD) if os.path.isfile(base + e)), base + END)


def written(path):
    """Nach dem Schreiben der neuen: Eine mit alter Endung daneben ist damit überholt"""
    old = stem(path) + OLD
    if path != old and os.path.isfile(path) and os.path.isfile(old):
        os.remove(old)


def memo(folder, name):
    """Merkzettel in einem Ordner von Filmen. Einer mit altem Namen wird umbenannt."""
    new, old = os.path.join(folder, name), os.path.join(folder, name.replace("dubsplice-", "dubsync-", 1))
    if os.path.isfile(old) and not os.path.exists(new):
        try:
            os.rename(old, new)
        except OSError:
            return old
    return new
