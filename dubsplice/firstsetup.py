"""Einrichtung in fünf Schritten, für Browser und Befehlszeile dieselbe.

Gemerkt wird nur, was der Nutzer selbst einträgt. Geladen wird hier nichts: Das stößt erst der Knopf oder die ausdrückliche Antwort an."""
import os

from . import getff as GF, getgpu as GG, imdb as IM, stock as SO, translate as TR, webapp as WA

FILE = "browser_einstellungen.json"
ON = ("auto", "poster", "imdb")


def _read():
    return WA._read_json(WA._data_file(FILE))


def home():
    """dict(lang, out, there, seen): gewünschte Sprache und fester Zielordner. there: Ist der Ordner gerade erreichbar?"""
    d = _read()
    out = str(d.get("home_out") or "")
    lang = d.get("home_lang")
    return dict(lang=lang if lang in TR.BY_CODE else "", out=out, there=bool(out) and os.path.isdir(out), seen=bool(d.get("setup_seen")))


def now():
    """Alles für die Zusammenfassung"""
    d = _read()
    return dict(home(), ffmpeg=GF.offer(), cuda=GG.offer(), problem=WA.config()["problem"], places=[p["path"] for p in SO.places()], keys=sorted(WA._keys()),
                imdb_ready=IM.ready(), **{k: bool(d.get("titles_" + k)) for k in ON})


def folder(path):
    """Eingetippter Ordner -> voller Pfad, "" bleibt leer. Es muss ihn geben."""
    p = str(path or "").strip().strip('"')
    if not p:
        return ""
    p = os.path.abspath(os.path.expanduser(p))
    if not os.path.isdir(p):
        raise ValueError("Diesen Ordner gibt es nicht. Ist die Festplatte angeschlossen?")
    return p


def save(q):
    """Nur, was in q steht, wird geändert: lang, out, auto, poster, imdb, seen"""
    d = _read()
    if "lang" in q:
        if q["lang"] not in TR.BY_CODE:
            raise ValueError("Diese Sprache kennt DubSplice nicht.")
        ref = d.get("ref_lang") or "en"
        if ref == q["lang"]:                    # Bild und Ton in derselben Sprache ergibt keinen Auftrag
            d["ref_lang"] = "de" if q["lang"] == "en" else "en"
        d["home_lang"] = d["adj_lang"] = q["lang"]
    if "out" in q:
        new = str(q["out"] or "").strip()
        d["home_out"] = new if new and new == d.get("home_out") else folder(new)        # unverändert darf er auch gerade fehlen
    for k in ON:
        if k in q:
            d["titles_" + k] = bool(q[k])
    if q.get("seen"):
        d["setup_seen"] = True
    WA._write_json(WA._data_file(FILE), d)
    return now()
