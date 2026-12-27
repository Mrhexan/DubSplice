"""Neue Filme der Sammlung: Was seit dem letzten Mal dazukam, wird angehört, schwache Tonspuren werden gemeldet. Geändert wird nichts."""
import os
import time

from . import branding as B, doctor as DO, ff, quality as QL, stock as SO, store as ST

EVERY = 6 * 3600.0          # s: so oft wird nachgesehen
MOST = 4                    # Filme je Durchgang, der Rest kommt beim nächsten Mal
_FILE = "neue_filme.json"


def _load():
    d = next((x for x in ST._read(_FILE) if isinstance(x, dict)), {})
    return dict(todo=[p for p in d.get("todo") or [] if isinstance(p, str)], weak=[x for x in d.get("weak") or [] if isinstance(x, dict) and x.get("path")], last=float(d.get("last") or 0))


def _save(d):
    ST._write(_FILE, [d])


def due(now=None):
    return (now or time.time()) - _load()["last"] >= EVERY and any(p["here"] for p in SO.places())


def _known():
    with SO._open() as c:
        return {r["path"]: r["sign"] for r in c.execute("select path, sign from films")}


def look(say=lambda f, t="": None, now=None):
    """Ordner der Sammlung neu einlesen und Neues anhören. Rückgabe: dict(new=Anzahl, weak=[neu Gemeldetes])"""
    d, old = _load(), _known()
    d["last"] = now or time.time()
    _save(d)                                                    # auch nach einem Fehler nicht alle zehn Minuten von vorn
    SO.read([p["path"] for p in SO.places() if p["here"]], lambda f, t: say(0.4 * f, t))
    had = set(old.values())                                     # umbenannt oder verschoben ist nicht neu, beim allerersten Einlesen ist es nichts
    new = sorted(p for p, sign in _known().items() if p not in old and sign not in had) if old else []
    d["todo"] = list(dict.fromkeys(d["todo"] + new))
    now_, d["todo"] = d["todo"][:MOST], d["todo"][MOST:]
    fresh, low = [], DO.limits()[1]
    for k, p in enumerate(now_):
        if ff.CANCEL.is_set():
            raise ff.Cancelled()
        if not os.path.isfile(p):
            continue
        name = os.path.basename(p)
        try:
            n = min(4, len(ff.probe(p)["audio"]))
            best = QL.rate([(p, r) for r in range(n)], lambda f, t="", k=k, name=name: say(0.4 + 0.6 * (k + f) / len(now_), name), lang=False) if n else []
        except (RuntimeError, OSError, ValueError) as e:
            ff.dbg(f"[Neue Filme] {name}: {e}")
            continue
        if best and best[0]["points"] < low:                    # auch die beste Spur ist schwach
            why = "; ".join(m[1] for m in sorted(best[0]["minus"], reverse=True)[:2])
            fresh.append(dict(path=p, name=name, points=best[0]["points"], why=why, time=d["last"]))
    d["weak"] = (fresh + [x for x in d["weak"] if x["path"] not in {y["path"] for y in fresh}])[:50]
    _save(d)
    return dict(new=len(new), weak=fresh)


def weak():
    """Gemeldetes, das es noch gibt"""
    return [x for x in _load()["weak"] if os.path.exists(x["path"])]


def drop(path):
    d = _load()
    d["weak"] = [x for x in d["weak"] if x["path"] != path]
    _save(d)
