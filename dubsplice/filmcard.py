"""Kurzinfos zu einem Film von TMDB: Regie, Darsteller, Genre, Inhalt, Altersfreigabe, Filmreihe. Dazu alle Plakate zum Auswählen.

Gefragt wird nur mit dem Schlüssel des Nutzers und wenn er das Nachschlagen eingeschaltet hat. Übertragen wird die IMDb-Nummer. Einmal geladen, liegt alles auf dem Rechner."""
import json
import os
import re
import time
import urllib.request

from . import branding as B, ff, namesearch as N, poster as PO

FRESH = 180 * 86400     # s: so lange gelten die Angaben
THUMBS = "https://image.tmdb.org/t/p/w185"


def _file(name):
    return os.path.join(B.data_dir(), "filmdaten", name + ".karte.json")


def _kept(p, fresh=True):
    try:
        if not fresh or time.time() - os.path.getmtime(p) < FRESH:
            with open(p, encoding="utf-8") as f:
                return json.load(f)
    except (OSError, ValueError):
        pass
    return None


def _save(p, d):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p + ".neu", "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False)
    os.replace(p + ".neu", p)


def _age(d, land="DE"):
    """Altersfreigabe des Landes oder leer"""
    for r in (d.get("release_dates") or {}).get("results") or []:
        if r.get("iso_3166_1") == land:
            return next((x["certification"] for x in r.get("release_dates") or [] if x.get("certification")), "")
    return ""


def info(imdb, key="", online=False):
    """dict(tmdb, title, original, year, mins, director, cast, genres, plot, age, series=[Nummer, Name] oder None) oder None, wenn nichts bekannt ist"""
    if not re.fullmatch(r"tt\d{5,12}|tmdb\d{1,9}", imdb or ""):
        return None
    p = _file(imdb)
    got = _kept(p)
    if got and "imdb" not in got and online and key:              # früher gemerkte Karten kannten die Nummer noch nicht
        got = None
    if got is not None or not (online and key):
        return got or _kept(p, fresh=False) or None
    hit = dict(id=imdb[4:]) if imdb.startswith("tmdb") else (N._tmdb(key, f"/find/{imdb}", external_source="imdb_id").get("movie_results") or [None])[0]
    out = {}
    if hit:
        d = N._tmdb(key, f"/movie/{int(hit['id'])}", language="de-DE", append_to_response="credits,release_dates")
        plot = d.get("overview") or N._tmdb(key, f"/movie/{int(hit['id'])}", language="en-US").get("overview") or ""
        names = lambda xs, n: [str(x.get("name")) for x in xs if x.get("name")][:n]
        c = d.get("credits") or {}
        out = dict(tmdb=int(hit["id"]), imdb=str(d.get("imdb_id") or "") if re.fullmatch(r"tt\d+", str(d.get("imdb_id") or "")) else "", title=d.get("title") or "", original=d.get("original_title") or "", year=int((d.get("release_date") or "0")[:4] or 0) or None, mins=d.get("runtime") or None,
                   director=names([x for x in c.get("crew") or [] if x.get("job") == "Director"], 3), cast=names(c.get("cast") or [], 5), genres=names(d.get("genres") or [], 4), plot=plot[:1500], age=_age(d),
                   series=[int(d["belongs_to_collection"]["id"]), str(d["belongs_to_collection"].get("name") or "")] if (d.get("belongs_to_collection") or {}).get("id") else None)
    _save(p, out)
    return out or None


def _by_name(entry, key, online):
    """Ohne IMDb-Nummer: der Film, den TMDB genau so nennt. Gemerkt wird auch, dass es keinen gibt"""
    p = _file("name-" + os.path.basename(PO._file(entry["output"], "")))
    got = _kept(p)
    if got is None and online and key:
        x = PO._by_title((entry["output"], entry.get("ref")), key)
        got = dict(id=f"tmdb{int(x['id'])}" if x else "")
        _save(p, got)
    return (got or {}).get("id") or None


def of(entry, key="", online=False, ask=False):
    """Kurzinfos zu einem Eintrag des Verlaufs oder des Bestands"""
    try:
        i = PO.film_id(entry, key, ask) or _by_name(entry, key, online and ask)
        return info(i, key, online) if i else None
    except (OSError, ValueError, KeyError) as e:
        ff.dbg(f"[Filmkarte] {type(e).__name__}")
        return None


# ---------------------------------------------------------------------------- Plakate
def posters(tmdb, key, most=40):
    """Alle Plakate eines Films: [dict(path, lang)], zuerst deutsche, dann in Originalsprache, je nach Bewertung"""
    d = N._tmdb(key, f"/movie/{int(tmdb)}/images")
    rank = lambda p: ({"de": 0, None: 2, "en": 1}.get(p.get("iso_639_1"), 1.5), -(p.get("vote_average") or 0), -(p.get("vote_count") or 0))
    return [dict(path=p["file_path"], lang=p.get("iso_639_1") or "") for p in sorted(d.get("posters") or [], key=rank) if re.fullmatch(r"/[\w.-]+\.jpg", p.get("file_path") or "")][:most]


def _image(base, path):
    if not re.fullmatch(r"/[\w.-]+\.jpg", path or ""):
        raise ValueError("Dieses Plakat gibt es nicht.")
    from .download import open_url
    with open_url(urllib.request.Request(base + path, headers={"User-Agent": N.UA}), timeout=N.TIMEOUT) as r:
        x = r.read(3_000_000)
    if x[:2] != b"\xff\xd8":
        raise ValueError("Dieses Plakat gibt es nicht.")
    return x


def thumb(path):
    return _image(THUMBS, path)


def choose(film, path):
    """Dieses Plakat für den Film behalten"""
    x, kept = _image(PO.IMAGES, path), PO._file(film, ".jpg")
    os.makedirs(os.path.dirname(kept), exist_ok=True)
    with open(kept + ".neu", "wb") as f:
        f.write(x)
    os.replace(kept + ".neu", kept)


# ---------------------------------------------------------------------------- Filmreihen
def series(films, key, say=lambda f, t="": None):
    """Fehlende Teile von Filmreihen: [dict(name, have=[Titel], gone=[(Titel, Jahr)])]. films: Einträge mit output und dur. Teile, die noch nicht erschienen sind, zählen nicht."""
    have, names = {}, {}
    for n, e in enumerate(films):
        if ff.CANCEL.is_set():
            raise ff.Cancelled()
        say(0.9 * n / max(1, len(films)), "Filme werden nachgeschlagen")
        x = of(e, key, True, True)
        if x and x.get("series"):
            k, names[x["series"][0]] = x["series"][0], x["series"][1]
            have.setdefault(k, {})[x["tmdb"]] = x["title"]
    out, now = [], time.strftime("%Y-%m-%d")
    for n, (k, own) in enumerate(have.items()):
        say(0.9 + 0.1 * n / len(have), "Filmreihen werden verglichen")
        parts = sorted((p for p in N._tmdb(key, f"/collection/{k}", language="de-DE").get("parts") or [] if p.get("release_date") and p["release_date"] <= now), key=lambda p: p["release_date"])
        gone = [(p.get("title") or p.get("original_title") or "?", int(p["release_date"][:4])) for p in parts if p.get("id") not in own]
        if gone:
            out.append(dict(name=names[k], have=sorted(own.values()), gone=gone))
    return sorted(out, key=lambda x: (len(x["gone"]) - len(x["have"]), x["name"]))


def tell_series(x):
    return f"{x['name']}: vorhanden {', '.join(x['have'])}. Es fehlen {', '.join(f'{t} ({y})' for t, y in x['gone'])}."
