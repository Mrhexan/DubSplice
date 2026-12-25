"""Namen suchen: Titel und Jahr aus TMDB, Wikipedia und TVmaze, daraus der Dateiname und der Titel in der Datei. Ohne Fenster, für Browser und Kommandozeile."""
import os
from concurrent.futures import ThreadPoolExecutor

from . import ff, namesearch as N, output as O

STYLES = {"plain": "Titel (Jahr)", "release": "Titel.Jahr.Kennzeichen"}


def _why(e):
    t = str(e)
    for k, v in (("401", "der Schlüssel ist ungültig"), ("403", "Zugriff verweigert"), ("timed out", "keine Antwort"), ("Timeout", "keine Antwort")):
        if k in t:
            return v
    return "nicht erreichbar"


def guess(ref, adj=""):
    """Was verraten die Dateinamen? dict wie namesearch.parse_release"""
    return N.merge_parsed(os.path.basename(ref or ""), os.path.basename(adj or ""))[0]


def search(query, year=None, kind=None, key=""):
    """([Candidate], [Hinweise]). kind: movie | tv | None. Alle Quellen gleichzeitig; fällt eine aus, bleiben die anderen."""
    asks = [("Wikipedia DE", lambda: N.wiki_search("de", query, kind)), ("Wikipedia EN", lambda: N.wiki_search("en", query, kind))]
    if key:
        asks.insert(0, ("TMDB", lambda: N.tmdb_search(key, query, year, kind)))
    if kind != "movie":
        asks.append(("TVmaze", lambda: N.tvmaze_search(query)))
    hits, notes = [], [] if key else ["Mit einem TMDB-Schlüssel (kostenlos) wird die Suche genauer."]

    def ask(x):
        try:
            return x[1](), None
        except Exception as e:      # noqa: BLE001 – Netzfehler, falscher Schlüssel, unerwartete Antwort
            ff.dbg(f"[Name] {x[0]}: {e}")
            return [], f"{x[0]}: {_why(e)}"
    with ThreadPoolExecutor(len(asks)) as p:
        for found, note in p.map(ask, asks):
            hits += [c for c in found if not kind or c.kind == kind]
            notes += [note] if note else []
    # Gesuchtes Jahr und gleicher Titel zuerst, sonst die Reihenfolge der Quellen
    hits.sort(key=lambda c: -(N.title_score(query, c.title or "") + (0.5 if year and c.year == year else 0)))
    return hits, notes


def episodes(cand, parsed, key=""):
    """Folgen einer Serie laden: ([Episode], Nummer der wahrscheinlich passenden oder None)"""
    if cand.episodes is None:
        if cand.source == "TMDB":
            cand.episodes = N.tmdb_episodes(key, cand)
            N.tmdb_details(key, cand)
        elif cand.source == "TVmaze":
            cand.episodes = N.tvmaze_episodes(cand)
        else:
            cand.episodes = N.wiki_episodes(cand.source[-2:].lower(), cand)
    best = N.match_episode(cand.episodes, N.match_hint(parsed), parsed["season"], parsed["episode"], parsed["prefix"])
    return cand.episodes, cand.episodes.index(best[0][1]) if best else None


def tags(video, parsed, fmt="", channels=0, adj_lang="de", others=()):
    """Kennzeichen für den Namen: Bild aus der Datei selbst, Ton und Sprache aus dem Auftrag, die Quelle aus dem alten Namen"""
    groups = N.all_tags()
    seen, sound, langs = N.probe_video_tags(video, ff.FFPROBE) if video else [], N.audio_tag(fmt, channels), N.language_tags(adj_lang, others)
    drop = set(groups.get("Sprache", ())) | {"GERMAN", "ENGLISH", "FRENCH", "SPANISH", "ITALIAN", "JAPANESE", "DL", "ML", "MULTi"} if langs else set()
    if seen:
        drop |= N.RES_TAGS | N.HDR_TAGS | {"H.264", "H.265", "x264", "x265", "AVC", "HEVC", "AV1", "VC-1", "MPEG-2", "XviD", "DivX"}
    if sound:
        drop |= set(groups.get("Ton", ()))
    return list(dict.fromkeys([t for t in parsed["tags"] if t not in drop] + seen + ([sound] if sound else []) + langs))


def name(title, year=None, episode=None, style="plain", marks=()):
    """(Dateiname ohne Endung, Titel in der Datei). episode: Episode oder None"""
    code, ep = (episode.code(), episode.title or episode.title_orig) if episode else ("", "")
    if style == "release":
        out = N.build_name(title, year, code, ep, marks, sep=".", year_brackets=False, movie=not episode)
    else:
        out = N.build_name(title, year, code, ep, sep=" ", umlauts=False, movie=not episode)
    return out, N.mkv_title_choices(title, year, code, ep, movie=not episode)[0]


def ids(cand, key=""):
    """Kennungen für die Datei: (("IMDB", "tt…"), …)"""
    if cand.source == "TMDB" and "IMDB" not in cand.ids:
        N.tmdb_details(key, cand)
    return tuple((k, v) for k, v in cand.ids.items() if k in ("IMDB", "TMDB", "TVDB"))


def track_format(fmt, stream):
    """(Name des Formats, Kanäle) der neuen Spur, soweit schon bekannt"""
    f = fmt if fmt in O.FORMATS else next((x for x in O.FORMATS if x.upper().startswith((stream.get("codec") or "?").upper().replace("EAC3", "E-AC3"))), "FLAC")
    return f, stream.get("channels") or 2
