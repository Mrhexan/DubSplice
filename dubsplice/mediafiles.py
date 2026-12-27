"""NFO-Datei und Plakat für Kodi, Jellyfin, Emby und Plex neben den fertigen Film legen.

In der NFO stehen Titel, Jahr und die Nummern bei IMDb und TMDB, damit der Medienserver den richtigen Film sicher erkennt und alles Weitere selbst holt.
Was dort schon liegt und nicht von DubSplice stammt, bleibt unangetastet."""
import json
import os
from xml.sax.saxutils import escape

from . import branding as B, ff, poster as PO, titles as TT

MARK = "<!-- DubSplice -->"


def _settings():
    """(TMDB-Schlüssel, darf gefragt werden?) aus den Einstellungen des Browsers"""
    try:
        with open(os.path.join(B.data_dir(), "browser_einstellungen.json"), encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return os.environ.get("TMDB_KEY", ""), False
    return (d.get("keys") or {}).get("tmdb") or os.environ.get("TMDB_KEY", ""), bool(d.get("titles_auto") or d.get("titles_poster"))


def nfo(title, year=None, ids=None, mins=None, orig=None):
    """Inhalt der NFO-Datei im Format von Kodi, das auch Jellyfin, Emby und Plex lesen"""
    rows = [("title", title), ("originaltitle", orig), ("year", year), ("runtime", round(mins) if mins else None)]
    ids = {k.lower(): str(v).split("/")[-1] for k, v in (ids or {}).items() if v and k in ("IMDB", "TMDB")}
    out = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>', MARK, "<movie>"]
    out += [f"  <{k}>{escape(str(v))}</{k}>" for k, v in rows if v]
    out += [f'  <uniqueid type="{k}"{" default=" + chr(34) + "true" + chr(34) if i == 0 else ""}>{escape(v)}</uniqueid>' for i, (k, v) in enumerate(sorted(ids.items()))]
    return "\n".join([*out, "</movie>", ""])


def _alone(film):
    """Liegt der Film in einem eigenen Ordner? Dann gelten die kurzen Namen movie.nfo und poster.jpg."""
    try:
        return sum(n.lower().endswith((".mkv", ".mp4", ".avi", ".m4v", ".ts", ".rec", ".iso")) and not n.startswith(".") for n in os.listdir(os.path.dirname(film))) == 1
    except OSError:
        return False


def _ours(path):
    try:
        with open(path, encoding="utf-8") as f:
            return MARK in f.read(300)
    except (OSError, UnicodeDecodeError):
        return False


def write(film, sources=(), secs=None, own_folder=False, log=lambda m: None):
    """Beide Dateien schreiben. sources: Quelldateien, an denen der Film auch zu erkennen ist. Rückgabe: Pfade der geschriebenen Dateien"""
    key, ask = _settings()
    c = next((x for p in (film, *sources) if p and (x := TT.known(p))), None)
    if c is None:
        try:
            c = TT.which(next(iter(sources), film), film, secs, key, ask)
        except (OSError, ValueError, KeyError) as e:
            ff.dbg(f"[Medienserver] {type(e).__name__}")
    if c is None:
        log("NFO und Plakat: Der Film ließ sich nicht sicher bestimmen, deshalb entsteht keine NFO-Datei.")
        return []
    TT.remember(c, film)
    base, folder, short = os.path.splitext(film)[0], os.path.dirname(film), own_folder and _alone(film)
    out, ids = [], dict(c.ids)
    if "TMDB" not in ids and key and ask:
        page = PO.pages(dict(output=film, dur=secs), key, True, False).get("tmdb") or ""
        ids["TMDB"] = page.rsplit("/", 1)[-1]
    to = os.path.join(folder, "movie.nfo") if short else base + ".nfo"
    if not os.path.exists(to) or _ours(to):
        with open(to, "w", encoding="utf-8") as f:
            f.write(nfo(c.title, c.year, ids, c.extra.get("mins"), c.extra.get("orig")))
        out.append(to)
    to = os.path.join(folder, "poster.jpg") if short else base + "-poster.jpg"
    if not os.path.exists(to):
        pic = PO.picture(dict(output=film, dur=secs), key, ask, ask, stills=False)
        if pic:
            with open(to, "wb") as f:
                f.write(pic)
            out.append(to)
    log("Für Medienserver: " + (", ".join(map(os.path.basename, out)) if out else "Es liegt schon alles daneben") + ".")
    return out
