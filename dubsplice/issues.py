"""Begutachtung: Was ist mit einem Befund geschehen? Je Film und Befund ein Stand (offen, erledigt, später, kein Fehler) und eine Notiz.

Gemerkt wird im Einstellungsordner. Erkannt wird der Film an Name und Größe, der Befund an seinem Satz ohne Zahlen: So bleibt „An 3 Stellen
fehlen Stimmen“ derselbe Befund, wenn es beim nächsten Mal zwei sind. Beim erneuten Prüfen zeigt sich, was neu und was verschwunden ist."""
import hashlib
import os
import re
import threading
import time

from . import store as ST

FILE = "begutachtung.json"
STATES = {"open": "Offen", "done": "Erledigt", "later": "Später", "wrong": "Kein Fehler"}
MOST = 500
LOCK = threading.Lock()


def film_key(path):
    try:
        size = os.path.getsize(path)
    except OSError:
        size = 0
    return hashlib.sha1(f"{os.path.basename(path)}|{size}".encode()).hexdigest()[:16]


def kind(title):
    t = re.sub(r"(?i)\ban (einer|\d+) stellen?\b", "an # stellen", title)
    t = re.sub(r"(?i)\b(eine|\d+) stellen?\b", "# stellen", t)
    return hashlib.sha1(re.sub(r"[\d.,:]+", "#", t).lower().encode()).hexdigest()[:10]


def _entry(key):
    return next((x for x in ST._read(FILE) if isinstance(x, dict) and x.get("film") == key), None) or dict(film=key, marks={}, last=None)


def _save(e):
    e["time"] = time.time()
    ST._write(FILE, [e] + [x for x in ST._read(FILE) if isinstance(x, dict) and x.get("film") != e["film"]][:MOST - 1])


def annotate(path, items, entry=None):
    """Befunde um id, state und note ergänzen (als Kopie)."""
    m = (entry or _entry(film_key(path)))["marks"]
    return [dict(x, id=kind(x["title"]), state=(m.get(kind(x["title"])) or {}).get("state", "open"), note=(m.get(kind(x["title"])) or {}).get("note", "")) for x in items]


def mark(path, kid, state=None, note=None, title=""):
    """Stand oder Notiz eines Befunds setzen."""
    if state is not None and state not in STATES:
        raise ValueError("Diesen Stand gibt es nicht.")
    if not re.fullmatch(r"[0-9a-f]{10}", str(kid or "")):
        raise ValueError("Diesen Befund gibt es nicht.")
    e = _entry(film_key(path))
    m = dict(e["marks"].get(kid) or dict(state="open", note=""))
    if state is not None:
        m["state"] = state
    if note is not None:
        m["note"] = " ".join(str(note).split())[:500]
    if title:
        m["title"] = str(title)[:200]
    m["time"] = time.time()
    e["marks"][kid] = m
    if m["state"] == "open" and not m["note"]:
        del e["marks"][kid]
    _save(e)
    return m


def memo(path, text=None):
    """Eigene Notiz zu einem Film: lesen, oder mit text setzen (leer löscht sie)."""
    e = _entry(film_key(path))
    if text is not None:
        e["memo"] = str(text).strip()[:2000]
        _save(e)
    return e.get("memo") or ""


def seen(path, t=None):
    """Bis wohin wurde dieser Film geschaut (s)? Mit t setzen, 0 vergisst es."""
    with LOCK:
        e = _entry(film_key(path))
        if t is not None:
            e["seen"] = round(float(t), 1) if t > 0 else 0
            _save(e)
        return e.get("seen") or 0


def pins(path, new=None):
    """Eigene Lesezeichen eines Films: [dict(t, note)], nach Zeit. Mit new werden sie ersetzt."""
    with LOCK:
        e = _entry(film_key(path))
        if new is not None:
            if len(new) > 200:
                raise ValueError("Mehr als 200 Lesezeichen je Film gehen nicht.")
            e["pins"] = sorted((dict(t=round(float(x["t"]), 2), note=" ".join(str(x.get("note") or "").split())[:200]) for x in new if float(x["t"]) >= 0), key=lambda x: x["t"])
            _save(e)
        return e.get("pins") or []


def left(items):
    """Wie viele Befunde (ohne bloße Hinweise) sind noch offen? items aus annotate()."""
    return sum(1 for x in items if x["state"] in ("open", "later") and x.get("level") not in (0, "Gut zu wissen"))


def changes(path, items, total):
    """Seit der letzten Prüfung dieser Datei: dict(was=Note, new=[Befund], gone=[Befund]) oder None. Merkt sich den jetzigen Stand."""
    e = _entry(film_key(path))
    old, now = e.get("last"), {kind(x["title"]): x["title"] for x in items}
    e["last"] = dict(total=total, items=now)
    _save(e)
    if not old:
        return None
    return dict(was=old["total"], new=[t for k, t in now.items() if k not in old["items"]], gone=[t for k, t in old["items"].items() if k not in now])


def mistaken():
    """Alles, was als „kein Fehler“ markiert ist: [(Befund, Notiz)]. Daraus lassen sich neue Tests machen."""
    return [(m.get("title") or "?", m.get("note") or "") for x in ST._read(FILE) if isinstance(x, dict) for m in (x.get("marks") or {}).values() if m.get("state") == "wrong"]
