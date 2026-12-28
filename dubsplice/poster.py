"""Bild zu einem fertigen Film: auf Wunsch das Originalplakat von TMDB, sonst das Cover in der Datei, sonst ein Standbild.

Ins Netz geht nur die IMDb-Nummer, und nur, wenn der Nutzer Plakate eingeschaltet und einen TMDB-Schlüssel hinterlegt hat. IMDb selbst erlaubt das Abrufen
seiner Bilder nicht. Was einmal geladen ist, liegt danach auf dem Rechner."""
import hashlib
import json
import os
import re
import subprocess
import threading
import time
import urllib.parse
import urllib.request

from . import branding as B, ff, imdb as IM, namesearch as N, tidyname as TN, titles as TT

IMAGES = "https://image.tmdb.org/t/p/w500"
AGAIN = 30 * 86400      # s: nach so langer Zeit wird noch einmal gefragt, wenn nichts da war
MOST = 400              # so viele Bilder bleiben


def _file(film, end):
    return os.path.join(B.data_dir(), "plakate", hashlib.sha1((os.path.normcase(os.path.abspath(film)) + "|original").encode()).hexdigest()[:16] + end)


def _jpeg(args, first=""):
    p = subprocess.run([ff.FFMPEG, "-v", "error", "-nostdin", *args, "-frames:v", "1", "-vf", first + "scale='trunc(oh*dar/2)*2':'min(720,ih)'", "-f", "image2pipe", "-c:v", "mjpeg", "-q:v", "4", "pipe:1"],
                       capture_output=True, check=False, timeout=60, **ff._POPEN_KW)
    return p.stdout or None


def cover(film):
    """Eingebettetes Cover oder None"""
    p = subprocess.run([ff.FFPROBE, "-v", "error", "-show_entries", "stream=index,codec_type:stream_disposition=attached_pic", "-of", "json", film], capture_output=True, text=True, check=False, **ff._POPEN_KW)
    try:
        pics = [s["index"] for s in json.loads(p.stdout or "{}").get("streams") or [] if s.get("codec_type") == "video" and (s.get("disposition") or {}).get("attached_pic")]
    except ValueError:
        return None
    return _jpeg(["-i", film, "-map", f"0:{pics[0]}"]) if pics else None


def film_id(entry, key="", ask=False):
    """IMDb-Nummer zu einem Eintrag des Verlaufs: aus dem Auftrag, vom Umbenennen, mit ask auch durch Nachschlagen des Titels"""
    job = {}
    try:
        with open(entry.get("project") or "", encoding="utf-8") as f:
            job = json.load(f).get("job") or {}
    except (OSError, ValueError):
        pass
    for k, v in job.get("mkv_ids") or []:
        if k == "IMDB" and str(v).startswith("tt"):
            return v
    for p in (entry["output"], job.get("en_path"), job.get("de_path")):
        x = TN.film_of(p) if p else None
        if x:
            return x["id"]
        c = TT.known(p) if p else None
        if c and c.ids.get("IMDB"):
            return c.ids["IMDB"]
    if not ask:
        return None
    c = TT.which(entry["output"], job.get("de_path") or "", entry.get("dur"), key)
    return c.ids.get("IMDB") if c else None


def from_tmdb(imdb, key):
    """Plakat als JPEG oder None, wenn TMDB keines hat"""
    d = N._tmdb(key, f"/find/{imdb}", external_source="imdb_id", language="de-DE")
    kind, x = next(((k[:-8], x) for k in ("movie_results", "tv_results") for x in d.get(k) or []), (None, None))
    return _load(_original(kind, x, key)) if x else None


def _original(kind, x, key):
    """Pfad des Plakats in der Originalsprache des Films, das beste zuerst. Gibt es keines, das übliche."""
    lang = x.get("original_language") or ""
    same = {"cn": ("cn", "zh"), "zh": ("zh", "cn")}.get(lang, (lang,))         # TMDB trennt Kantonesisch und Mandarin
    try:
        got = [p for p in N._tmdb(key, f"/{kind}/{int(x['id'])}/images", include_image_language=",".join(same)).get("posters") or [] if p.get("iso_639_1") in same and p.get("file_path")] if lang else []
    except (OSError, ValueError, KeyError):
        got = []
    return max(got, key=lambda p: (p.get("vote_average") or 0, p.get("vote_count") or 0))["file_path"] if got else x.get("poster_path")


MOST_LINKS = 8
SITES = (("TMDB", "tmdb"), ("IMDb", "imdb"), ("OFDb", "ofdb"), ("Synchronkartei", "dubs"), ("Schnittberichte", "cuts"), ("Blu-ray.com", "discs"), ("DVDCompare", "runs"), ("Videotapes", "tapes"))


def check_links(rows):
    """Eigene Links des Nutzers prüfen: [[Name, Adresse]]. Platzhalter: {titel}, {jahr}, {imdb}. ValueError mit einem Satz für den Nutzer"""
    out = []
    for r in rows if isinstance(rows, list) else []:
        name, url = (str(x or "").strip() for x in (list(r) + ["", ""])[:2]) if isinstance(r, list) else ("", "")
        if not name and not url:
            continue
        if not name or len(name) > 30:
            raise ValueError("Jeder Link braucht einen Namen mit höchstens 30 Zeichen.")
        u = urllib.parse.urlsplit(url)
        if u.scheme not in ("http", "https") or not u.netloc or "{" in u.netloc or len(url) > 500 or re.search(r"[\s<>\"]", url):
            raise ValueError(f"Die Adresse zu „{name}“ muss mit https:// beginnen und darf keine Leerzeichen enthalten.")
        if not re.search(r"\{(titel|jahr|imdb)\}", url) or re.search(r"\{(?!(titel|jahr|imdb)\})", url):
            raise ValueError(f"Die Adresse zu „{name}“ braucht einen der Platzhalter {{titel}}, {{jahr}} oder {{imdb}}.")
        out.append([name, url])
    if len(out) > MOST_LINKS:
        raise ValueError(f"Mehr als {MOST_LINKS} eigene Links sind nicht möglich.")
    return out


def _fill(url, **have):
    """Platzhalter ersetzen, None, wenn einer davon nicht bekannt ist"""
    need = re.findall(r"\{(\w+)\}", url)
    return re.sub(r"\{(\w+)\}", lambda m: urllib.parse.quote_plus(str(have[m[1]])), url) if all(have.get(n) for n in need) else None


OFDB_LOCK = threading.Lock()


def ofdb_number(imdb):
    """Nummer des Films bei OFDb, aus Wikidata, einmal gefragt und gemerkt. Die Suche bei OFDb selbst ist laut deren robots.txt nichts für Programme"""
    path = os.path.join(B.data_dir(), "ofdb.json")

    def known():
        try:
            with open(path, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return {}
    with OFDB_LOCK:                             # auch das Lesen: Windows ersetzt keine Datei, die gerade offen ist
        have = known()
    if imdb in have:
        return have[imdb]
    api = lambda **p: N._get_json("https://www.wikidata.org/w/api.php?" + urllib.parse.urlencode(dict(p, format="json", formatversion=2)))
    try:
        hit = api(action="query", list="search", srsearch=f"haswbstatement:P345={imdb}", srlimit=1)["query"]["search"]
        got = api(action="wbgetclaims", entity=hit[0]["title"], property="P3138").get("claims", {}).get("P3138") if hit else None
        n = str(got[0]["mainsnak"]["datavalue"]["value"]) if got else None
    except (OSError, ValueError, KeyError, IndexError, TypeError, RuntimeError) as e:
        ff.dbg(f"[OFDb] {type(e).__name__}")
        return None
    n = n if n and n.isdigit() else None
    with OFDB_LOCK:                             # die Seite fragt oft nach mehreren Filmen zugleich
        have = dict(known(), **{imdb: n})
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path + ".neu", "w", encoding="utf-8") as f:
                json.dump(have, f)
            ff.swap_in(path + ".neu", path)
        except OSError as e:                    # merken ist Zugabe, der Link kommt trotzdem
            ff.dbg(f"[OFDb] nicht gemerkt: {type(e).__name__}")
    return n


def pages(entry, key="", online=False, ask=False, own=()):
    """Seiten des Films im Netz: dict(tmdb, imdb, tapes, ofdb, dubs, cuts, own=[[Name, Adresse]]), soweit bekannt. ofdb, dubs, cuts: Suche nach dem Titel bei ofdb.de, synchronkartei.de und schnittberichte.com. Gefragt wird nur, wenn der Nutzer es eingeschaltet hat."""
    from . import filmfacts as FF
    out, film, i = {}, entry["output"], film_id(entry, key, ask)
    if i:
        out["imdb"] = f"https://www.imdb.com/title/{i}/"
        out["tapes"] = f"https://videotapes.io/?q={i}"
    c = TT.known(film)
    at = c.ids.get("TMDB") if c else None
    try:
        if not at and online and key:
            d = FF.details(i, key) if i else None
            hit = None if i or not ask else _by_title((film, entry.get("ref")), key)
            at = f"movie/{d['tmdb']}" if d else f"movie/{int(hit['id'])}" if hit else None
    except (OSError, ValueError, KeyError) as e:
        ff.dbg(f"[Seiten] {type(e).__name__}")
    if at and re.fullmatch(r"(movie|tv)/\d+", at):
        out["tmdb"] = f"https://www.themoviedb.org/{at}"
    p = TT.guess(film)
    title = c.title if c else "" if p["code"] or N.code_name(p["title"] or "") else (p["title"] or "").strip(" [(-_")
    if i or title:                              # OFDb findet auch die IMDb-Nummer, das ist genauer. Der Suchbegriff steht dort ohne Feldnamen
        n = ofdb_number(i) if i and (online or ask) else None
        out["ofdb"] = f"https://www.ofdb.de/film/{n}" if n else "https://www.ofdb.de/suchergebnis/?" + urllib.parse.quote_plus(i or title)
    if title:
        out["dubs"] = "https://www.synchronkartei.de/suche?" + urllib.parse.urlencode(dict(q=title))
        # Welche Veröffentlichung hat welchen Ton und welche Laufzeit? Beide Seiten nennen Laufzeiten und Tonspuren jeder Ausgabe
        out["discs"] = "https://www.blu-ray.com/movies/search.php?" + urllib.parse.urlencode(dict(keyword=title, submit="Search", action="search"))
        out["runs"] = "https://www.dvdcompare.net/comparisons/search.php?" + urllib.parse.urlencode(dict(param=title, searchtype="text"))
        out["cuts"] = "https://www.schnittberichte.com/svds.php?" + urllib.parse.urlencode(dict(Page="Suche", String=title))
    mine = [[n, u] for n, x in own if (u := _fill(x, titel=title, jahr=c.year if c else p["year"], imdb=i))]
    return dict(out, own=mine) if mine else out


def by_title(names, key):
    """Plakat zu _by_title oder None"""
    x = _by_title(names, key)
    return _load(_original("movie", x, key)) if x else None


def _by_title(names, key):
    """Film über den Titel, wenn TMDB genau einen Film genau so nennt. Für Filme ohne IMDb-Nummer oder ohne Jahr im Namen."""
    for name in dict.fromkeys(n for n in names if n):
        p = TT.guess(name)
        text, same = (p["title"] or "").strip(" [(-_"), lambda t: bool(t) and IM.norm(t) == IM.norm(text)
        if not text or p["code"] or N.code_name(text):
            continue
        hits = N._tmdb(key, "/search/movie", query=text, language="de-DE").get("results") or []
        year = lambda x: int(str(x.get("release_date") or "")[:4] or 0)
        got = [x for x in hits if (same(x.get("title")) or same(x.get("original_title"))) and (not p["year"] or year(x) == p["year"])]
        if not got and p["year"]:           # TMDB sucht auch in weiteren Titeln: im selben Jahr nur einer, oder überhaupt nur einer und höchstens ein Jahr daneben
            got = [x for x in hits if year(x) == p["year"]] or [x for x in hits if len(hits) == 1 and abs(year(x) - p["year"]) == 1]
        if len(got) == 1:
            return got[0]
    return None


def _load(path):
    if not path or not path.startswith("/"):
        return None
    from .download import open_url
    with open_url(urllib.request.Request(IMAGES + path, headers={"User-Agent": N.UA}), timeout=N.TIMEOUT) as r:
        x = r.read(3_000_000)
    return x if x[:2] == b"\xff\xd8" else None


def picture(entry, key="", online=False, ask=False, stills=True):
    """JPEG zu einem Eintrag des Verlaufs oder None"""
    try:
        return _picture(entry, key, online, ask, stills)
    except subprocess.TimeoutExpired:           # Rechner ausgelastet oder Festplatte im Schlaf: beim nächsten Mal wieder
        return None


def _none_yet(none, entry):
    """Wurde für genau diesen Film schon vergeblich nach einem Plakat gefragt? Ist er inzwischen erkannt oder ein anderer, gilt das nicht mehr"""
    try:
        if time.time() - os.path.getmtime(none) >= AGAIN:
            return False
        with open(none, encoding="utf-8") as f:
            was = f.read().strip()
    except OSError:
        return False
    now = film_id(entry)
    return not now or now == was


def _picture(entry, key, online, ask, stills):
    film, kept, none = entry["output"], _file(entry["output"], ".jpg"), _file(entry["output"], ".keins")
    if os.path.isfile(kept):
        with open(kept, "rb") as f:
            return f.read()
    x = None
    if online and key and not _none_yet(none, entry):
        try:
            i = film_id(entry, key, ask)
            x = from_tmdb(i, key) if i else None
            if x is None and ask:
                x = by_title((film, entry.get("ref")), key)
        except (OSError, ValueError, KeyError) as e:         # kein Netz, falscher Schlüssel: beim nächsten Mal wieder
            ff.dbg(f"[Plakat] {type(e).__name__}")
            return cover(film) or (still(entry) if stills else None)
        if x is None:
            os.makedirs(os.path.dirname(none), exist_ok=True)
            with open(none, "w", encoding="utf-8") as f:
                f.write(i or "")
    if x is None:
        x = cover(film)
    if x is None:
        return still(entry) if stills else None                                    # nicht aufheben: Ein Plakat kann später dazukommen
    os.makedirs(os.path.dirname(kept), exist_ok=True)
    with open(kept + ".neu", "wb") as f:
        f.write(x)
    os.replace(kept + ".neu", kept)
    d = os.path.dirname(kept)
    old = sorted((p for n in os.listdir(d) if n.endswith((".jpg", ".still")) and (p := os.path.join(d, n))), key=os.path.getmtime)
    for p in old[:-MOST]:
        os.remove(p)
    return x


def still(entry):
    """Standbild nach einem Viertel des Films, dort ist der Vorspann vorbei, ohne schwarze Balken"""
    import numpy as np
    kept = _file(entry["output"], ".still")
    if os.path.isfile(kept) and os.path.getmtime(kept) >= os.path.getmtime(entry["output"]):
        with open(kept, "rb") as f:
            return f.read()
    at = ["-ss", f"{(entry.get('dur') or 0) * 0.25:.1f}", "-i", entry["output"], "-map", "0:V:0"]
    p = subprocess.run([ff.FFMPEG, "-v", "error", "-nostdin", *at, "-frames:v", "1", "-vf", "scale=100:100,format=gray", "-f", "rawvideo", "pipe:1"], capture_output=True, check=False, timeout=60, **ff._POPEN_KW)
    box = ""
    if len(p.stdout) == 10000:
        g = np.frombuffer(p.stdout, np.uint8).reshape(100, 100)
        y, x = (np.flatnonzero(np.percentile(g, 90, axis=k) > 26) for k in (1, 0))
        if len(y) > 40 and len(x) > 40:
            box = f"crop=iw*{(x[-1] - x[0] + 1) / 100}:ih*{(y[-1] - y[0] + 1) / 100}:iw*{x[0] / 100}:ih*{y[0] / 100},"
    got = _jpeg(at, box)
    if got:
        os.makedirs(os.path.dirname(kept), exist_ok=True)
        with open(kept, "wb") as f:
            f.write(got)
    return got
