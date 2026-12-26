"""Bild zu einem fertigen Film: das Cover in der Datei, auf Wunsch das Plakat von TMDB, sonst ein Standbild.

Ins Netz geht nur die IMDb-Nummer, und nur, wenn der Nutzer Plakate eingeschaltet und einen TMDB-Schlüssel hinterlegt hat. IMDb selbst erlaubt das Abrufen
seiner Bilder nicht. Was einmal geladen ist, liegt danach auf dem Rechner."""
import hashlib
import json
import os
import subprocess
import time
import urllib.request

from . import branding as B, ff, imdb as IM, namesearch as N, tidyname as TN, titles as TT

IMAGES = "https://image.tmdb.org/t/p/w500"
AGAIN = 30 * 86400      # s: nach so langer Zeit wird noch einmal gefragt, wenn nichts da war
MOST = 400              # so viele Bilder bleiben


def _file(film, end):
    return os.path.join(B.data_dir(), "plakate", hashlib.sha1((os.path.normcase(os.path.abspath(film)) + "|groß").encode()).hexdigest()[:16] + end)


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
    path = next((x["poster_path"] for k in ("movie_results", "tv_results") for x in d.get(k) or [] if x.get("poster_path")), None)
    return _load(path)


def by_title(names, key):
    """Plakat über den Titel, wenn TMDB genau einen Film genau so nennt. Für Filme ohne IMDb-Nummer oder ohne Jahr im Namen."""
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
            return _load(got[0].get("poster_path"))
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


def _picture(entry, key, online, ask, stills):
    film, kept, none = entry["output"], _file(entry["output"], ".jpg"), _file(entry["output"], ".keins")
    if os.path.isfile(kept):
        with open(kept, "rb") as f:
            return f.read()
    x = cover(film)
    if x is None and online and key and not (os.path.isfile(none) and time.time() - os.path.getmtime(none) < AGAIN):
        try:
            i = film_id(entry, key, ask)
            x = from_tmdb(i, key) if i else None
            if x is None and ask:
                x = by_title((film, entry.get("ref")), key)
        except (OSError, ValueError, KeyError) as e:         # kein Netz, falscher Schlüssel: beim nächsten Mal wieder
            ff.dbg(f"[Plakat] {type(e).__name__}")
            return still(entry) if stills else None
        if x is None:
            os.makedirs(os.path.dirname(none), exist_ok=True)
            with open(none, "w", encoding="utf-8"):
                pass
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
