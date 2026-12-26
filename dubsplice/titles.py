"""Namen suchen: Titel und Jahr aus TMDB, Wikipedia und TVmaze, daraus der Dateiname und der Titel in der Datei. Ohne Fenster, für Browser und Kommandozeile."""
import json
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from . import branding as B, ff, imdb as IM, namesearch as N, output as O

LOCK = threading.Lock()
STYLES = {"plain": "Titel (Jahr)", "release": "Titel.Jahr.Kennzeichen"}


def _why(e):
    t = str(e)
    for k, v in (("401", "der Schlüssel ist ungültig"), ("403", "Zugriff verweigert"), ("timed out", "keine Antwort"), ("Timeout", "keine Antwort")):
        if k in t:
            return v
    return "nicht erreichbar"


def guess(ref, adj=""):
    """Was verraten die Dateinamen? dict wie namesearch.parse_release"""
    p = N.merge_parsed(os.path.basename(ref or ""), os.path.basename(adj or ""))[0]
    if p["year"] and p["year"] > time.localtime().tm_year + 2 and p["title"]:         # „Blade Runner 2049“
        p.update(title=f"{p['title']} {p['year']}", year=None)
    return p


def _local(rows):
    return [N.Candidate("IMDb-Listen", r["de"] or r["title"], r["year"], "movie", r["id"], {"IMDB": r["id"]}, f"https://www.imdb.com/title/{r['id']}/", dict(mins=r["mins"], orig=r["orig"])) for r in rows]


def offline(ref, adj="", secs=None, query="", year=None):
    """Treffer aus den eingelesenen IMDb-Listen, ohne Internet: genauer Titel, Anfang des Titels, sonst das Kürzel im Dateinamen"""
    p = guess(ref, adj)
    text, year = query or p["title"], year or p["year"]
    if not IM.ready():
        return []
    code = None if query else N.code_name(ref) or N.code_name(adj)
    if text and not N.code_name(text):
        x = IM.lookup(text, year or "", secs)
        rows = [*([x] if x else []), *IM.begins(text, year or "", secs)]
    else:
        rows = IM.by_code(*code, secs) if code else []
    return _local(list({r["id"]: r for r in rows}.values()))


def _fits(c, text, year, secs):
    """Ist dieser Treffer bestimmt der Film? Der Titel muss passen, dazu das Jahr oder die Laufzeit."""
    names = [t for t in (c.title, c.extra.get("orig")) if t]
    like = max((1.0 if IM.norm(t).startswith(IM.norm(text)) else N.title_score(text, t)) for t in names) if text and names else 0.0
    mins = c.extra.get("mins")
    run = min(abs(secs / 60 * q / mins - 1) for q in (1.0, 25025 / 24000)) < 0.04 if secs and mins else None
    same = c.year == year if year and c.year else None
    if same and any(IM.norm(t) == IM.norm(text) for t in names) and (not (secs and mins) or 0.6 < secs / 60 / mins < 1.5):
        return True                             # genau dieser Titel im selben Jahr: Eine gekürzte Fassung ist trotzdem dieser Film
    return like >= 0.85 and same is not False and run is not False and bool(same or run)


def best(ref, adj="", secs=None, key="", online=True):
    """Der Film zu diesen Dateinamen, wenn genau einer sicher passt, sonst None. Zuerst die IMDb-Listen auf dem Rechner, dann das Internet."""
    p = guess(ref, adj)
    if p["code"]:                               # Serien brauchen die Folge dazu
        return None
    text, plain = p["title"], bool(p["title"]) and not N.code_name(p["title"])
    here = offline(ref, adj, secs)
    good = [c for c in here if not plain and c.extra["mins"] and secs or plain and _fits(c, text, p["year"], secs)]
    if not good and plain and online:
        hits, _ = search(text, p["year"], "movie", key)
        good = [c for c in hits if _fits(c, text, p["year"], secs)]
    films = {(IM.norm(c.title), c.year): c for c in reversed(good)}
    return next(iter(films.values())) if len(films) == 1 else None


def _mark(path):
    try:
        return f"{os.path.basename(path)}|{os.path.getsize(path)}"      # gilt auch nach dem Verschieben
    except (OSError, TypeError):
        return None


def _memory():
    try:
        with open(os.path.join(B.data_dir(), "erkannt.json"), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def known(path):
    """Der Film, als der diese Datei schon erkannt oder vom Nutzer bestimmt wurde, sonst None"""
    k = _mark(path)
    x = _memory().get(k) if k else None
    return N.Candidate(x["source"], x["title"], x["year"], "movie", x["ids"].get("IMDB"), x["ids"], x.get("url") or "", x.get("extra")) if x else None


def remember(c, *paths):
    """Ein Film, viele Stellen: Titel, Filmdaten und Plakat fragen danach dieselbe Zuordnung ab"""
    keys = [k for k in map(_mark, paths) if k]
    if not keys or c.kind != "movie":
        return
    with LOCK:
        d = _memory()
        for k in keys:
            d.pop(k, None)
            d[k] = dict(source=c.source, title=c.title, year=c.year, ids=c.ids, url=c.url, extra={n: c.extra[n] for n in ("mins", "orig", "lang") if c.extra.get(n)})
        p = os.path.join(B.data_dir(), "erkannt.json")
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p + ".neu", "w", encoding="utf-8") as f:
            json.dump(dict(list(d.items())[-5000:]), f, ensure_ascii=False)
        os.replace(p + ".neu", p)


def which(ref, adj="", secs=None, key="", online=True):
    """Welcher Film ist das? Einmal erkannt, wird nicht noch einmal gesucht."""
    c = known(ref) or known(adj)
    if c is None:
        c = best(ref, adj, secs, key, online)
        if c is not None:
            remember(c, ref, adj)
    return c


def search(query, year=None, kind=None, key=""):
    """([Candidate], [Hinweise]). kind: movie | tv | None. Alle Quellen gleichzeitig; fällt eine aus, bleiben die anderen."""
    asks = [("Wikipedia DE", lambda: N.wiki_search("de", query, kind)), ("Wikipedia EN", lambda: N.wiki_search("en", query, kind))]
    if key:
        asks.insert(0, ("TMDB", lambda: N.tmdb_search(key, query, year, kind)))
    if kind != "tv":
        asks.append(("Wikidata", lambda: N.wikidata_search(query)))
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


def label(name):
    """Dateiname -> (Titel, Jahr) für die Überschrift: ohne Punkte, Technik und Endung"""
    stem = re.sub(r"\.[A-Z]{2}-angepasst$", "", os.path.splitext(name)[0])
    m = re.match(r"(.{2,}?)[ ._]*[(\[ ._]((?:19|20)\d\d)(?!\d)", stem)
    title, year = (m[1], int(m[2])) if m else ((N.parse_release(stem) or {}).get("title") or stem, None)
    if title.count("(") > title.count(")"):
        title = title[:title.rindex("(")]
    if " " not in title:
        title = re.sub(r"[._]+", " ", title)
    return title.strip(" -([") or stem, year
