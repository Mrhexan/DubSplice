"""Folgen einer Serie sauber benennen: „serie.s01e03.dvdrip“ wird „Serie - S01E03 - Folgentitel“, auf Wunsch im Ordner „Serie (Jahr)/Season 01“.

Plex verlangt für den Staffelordner das englische Wort, Jellyfin, Emby und Kodi verstehen es auch."""
import os
import re

from . import ff, imdb as IM, namesearch as N, titles as TT

SOURCES = ("TMDB", "TVmaze", "Wikipedia DE", "Wikipedia EN")          # in dieser Reihenfolge: TMDB nennt deutsche Folgentitel, braucht aber einen Schlüssel
SEASON = re.compile(r"(?i)^(season|staffel|series|s)[ ._-]*\d{1,2}$|^(extras?|specials?|folgen|dubsplice|fertig)$")


def of(path, top=""):
    """Zerlegter Name einer Folge, sonst None. Steht der Serientitel nicht im Dateinamen, nennt ihn der Ordner darüber"""
    p = N.parse_release(os.path.basename(path))
    if p["season"] is None or p["episode"] is None or p["prefix"] == "P":
        return None
    d = os.path.dirname(os.path.abspath(path))
    while not p["title"] and len(d) > max(3, len(os.path.dirname(os.path.abspath(top))) if top else 0):
        n = os.path.basename(d)
        if not SEASON.match(n):
            q = N.parse_release(n)
            p["title"], p["year"] = q["title"], q["year"]
            break
        d = os.path.dirname(d)
    return p if p["title"] else None


def code(p):
    return N.ep_code("S", p["season"], p["episode"], p["episode2"])


def key(p):
    return IM.norm(p["title"]), p["year"]


def find(title, year, codes, tmdb=""):
    """Die Serie mit diesem Titel, in der es diese Folgen gibt: (Candidate mit episodes oder None, Grund). codes: {(Staffel, Folge)}"""
    hits = [c for c in TT.search(title, year, "tv", tmdb)[0] if c.source in SOURCES and (not year or not c.year or abs(c.year - year) <= 1)]
    same = [c for c in hits if IM.norm(title) in (IM.norm(c.title or ""), IM.norm(c.extra.get("original") or ""))]
    near = [c for c in hits if c not in same and N.title_score(title, c.title or "") >= 0.95 and len(IM.norm(c.title)) >= len(IM.norm(title))]
    years = set()
    for cs in (same, near):
        for source in SOURCES:
            fit = {}
            for c in [c for c in cs if c.source == source][:4]:
                try:
                    have = {(e.season, e.number) for e in TT.episodes(c, dict(raw="", season=None, episode=None, prefix=None, ep_title="", title=title, year=None), tmdb)[0]}
                except Exception as e:      # noqa: BLE001 – keine Antwort oder eine unerwartete: die nächste Quelle fragen
                    ff.dbg(f"[Serie] {source}: {e}")
                    continue
                if codes <= have or len(codes & have) >= max(2, 0.8 * len(codes)):
                    fit[c.year, c.sid] = c
            if len(fit) == 1:
                return next(iter(fit.values())), ""
            years |= {str(c.year) for c in fit.values() if c.year}
        if len(years) > 1:
            return None, f"mehrere Serien heißen so ({', '.join(sorted(years))}), schreibe das Jahr in den Dateinamen"
    return None, "keine Serie mit diesem Namen und dieser Folge gefunden"


def title_of(show, p):
    """Folgentitel, bei Doppelfolgen beide. None, wenn es die Folge nicht gibt"""
    by = {(e.season, e.number): e.title or e.title_orig for e in show.episodes or [] if (e.prefix or "S") == "S"}
    want = [p["episode"]] + ([p["episode2"]] if p["episode2"] else [])
    if (p["season"], want[0]) not in by:
        return None
    return " + ".join(dict.fromkeys(t for n in want if (t := by.get((p["season"], n)))))


def build(show, p, marks=(), dots=True, group="", ext=".mkv"):
    """Der neue Dateiname"""
    mark, ep = code(p), title_of(show, p) or ""
    if dots:
        return N.build_name(show.title, None, mark, ep, marks, group=group, sep=".", year_brackets=False) + ext
    head = " - ".join(t for t in (N.clean_part(show.title, " ", False), mark, N.clean_part(ep, " ", False)) if t)
    return " ".join([head, *N.order_tags(list(marks))]) + (f"-{group}" if group else "") + ext


def home(top, path, show, season):
    """Der Staffelordner: in dem Ordner, der schon so heißt wie die Serie, sonst neu unter top"""
    top, d = os.path.abspath(top), os.path.dirname(os.path.abspath(path))
    names = {IM.norm(t) for t in (show.title, show.extra.get("original") or "") if t}
    while len(d) >= len(top):
        if IM.norm(re.sub(r"\s*\((19|20)\d\d\)$", "", os.path.basename(d))) in names:
            break
        d = os.path.dirname(d)
    else:
        d = os.path.join(top, N.clean_part(show.title, " ", False) + (f" ({show.year})" if show.year else ""))
    return os.path.join(d, f"Season {season:02d}")
