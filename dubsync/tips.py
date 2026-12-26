"""Vorschläge eines KI-Programms zu fertigen Filmen. Sie liegen auf einem Zettel, bis der Benutzer sie im Browser annimmt oder ablehnt.

Annehmen schreibt den Film neben den bisherigen, der bleibt liegen. Was ein Vorschlag bewirkt, formuliert DubSplice selbst: Die Begründung der KI steht
getrennt daneben, damit niemand etwas anderes bestätigt, als geschieht."""
import os
import secrets
import time

from . import ff, refill as RF, store as ST

FILE = "vorschlaege.json"
MOST, PLACES = 40, 20
# Einstellung -> {Wert: (Feld im Auftrag, Inhalt, Satz)}
SETTINGS = {
    "loudness": dict(original=("boost", "ref", "die neue Spur so laut machen wie den Originalton"), max=("boost", "max", "die neue Spur so laut wie möglich machen, ohne zu übersteuern")),
    "restore": dict(light=("restore", "light", "alten Ton auffrischen"), strong=("restore", "strong", "alten Ton kräftig auffrischen")),
    "dynamics": dict(speech=("dynamics", "speech", "leise Dialoge anheben"), night=("dynamics", "night", "leise Dialoge anheben und laute Stellen zurücknehmen")),
    "air": dict(on=("air", True, "Höhen vom Original leihen")),
    "clearer": dict(on=("clearer", True, "dumpfen Ton aufhellen")),
    "declip": dict(on=("declip", True, "Übersteuerung mindern")),
    "azimuth": dict(on=("azimuth", True, "schiefen Tonkopf ausgleichen")),
}


def _all():
    return [x for x in ST._read(FILE) if isinstance(x, dict) and x.get("id") and x.get("film")]


def pending():
    """Offene Vorschläge zu Filmen, die es im Verlauf noch gibt"""
    xs = _all()
    have = {e.get("id") for e in ST._read("verlauf.json")} if xs else ()         # wird laufend abgefragt: nicht jedes Mal alle Filme auf der Platte suchen
    return [x for x in xs if x["film"] in have]


def add(film, places=(), settings=None, reason=""):
    """film: Eintrag aus dem Verlauf. places: [(von, bis)] in der Zeit der Befunde. Rückgabe: der Vorschlag. ValueError, wenn er nicht geht."""
    settings = dict(settings or {})
    if not film["has_project"] or not film["there"]:
        raise ValueError("Zu diesem Film fehlt die Datei oder das Projekt, er lässt sich nicht neu schreiben.")
    start = float(film.get("start") or 0)
    ps = sorted({(round(float(a), 2), round(float(b), 2)) for a, b in places})
    if len(ps) > PLACES:
        raise ValueError(f"Höchstens {PLACES} Stellen je Vorschlag.")
    if any(not start <= a < b <= start + film["dur"] + 1 for a, b in ps):
        raise ValueError("Eine Stelle liegt außerhalb des Films, oder ihr Ende liegt vor dem Anfang.")
    if any(v not in SETTINGS.get(k, {}) for k, v in settings.items()):
        raise ValueError("Diese Einstellung gibt es nicht.")
    if not ps and not settings:
        raise ValueError("Ein Vorschlag braucht mindestens eine Stelle oder eine Einstellung.")
    new = dict(id=secrets.token_hex(6), film=film["id"], places=[list(p) for p in ps], settings=settings, reason=" ".join(str(reason).split())[:400], time=time.time())
    old = _all()
    twin = next((x for x in old if (x["film"], x["places"], x["settings"]) == (new["film"], new["places"], new["settings"])), None)
    if twin:
        return twin
    if len(old) >= MOST:
        raise ValueError(f"Es warten schon {MOST} Vorschläge. Erst muss der Benutzer sie im Browser durchsehen.")
    ST._write(FILE, [*old, new])
    return new


def tell(x):
    """Was geschieht, wenn der Benutzer annimmt: Sätze"""
    out = [f"Von {ff.fmt_time(a, ms=False)} bis {ff.fmt_time(b, ms=False)} den Originalton nehmen" for a, b in x["places"]]
    for k, v in x["settings"].items():
        t = SETTINGS[k][v][2]
        out.append(t[0].upper() + t[1:])
    return out


def drop(tid):
    ST._write(FILE, [x for x in _all() if x["id"] != tid])


def job(tid):
    """Auftrag zu einem angenommenen Vorschlag"""
    x = next((x for x in pending() if x["id"] == tid), None)
    if x is None:
        raise ValueError("Diesen Vorschlag gibt es nicht mehr.")
    e = next(e for e in ST.history() if e["id"] == x["film"])
    start = float(e.get("start") or 0)
    more = {SETTINGS[k][v][0]: SETTINGS[k][v][1] for k, v in x["settings"].items() if v in SETTINGS.get(k, {})}
    if not os.path.isfile(e["output"]):
        raise ValueError("Der fertige Film liegt nicht mehr dort.")
    return RF.job(e["output"], [(max(0.0, a - start), b - start) for a, b in x["places"]], more)
