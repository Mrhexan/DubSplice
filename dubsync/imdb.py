"""Filmtitel aus den frei ladbaren IMDb-Listen, ganz ohne Internet: Originaltitel, deutscher Titel, Jahr, Laufzeit.

Die Listen (title.basics.tsv.gz und title.akas.tsv.gz) stellt IMDb nur für private, nicht kommerzielle Nutzung bereit. DubSplice liefert sie deshalb nicht mit und
lädt sie nicht selbst: Wer sie nutzen will, holt sie von datasets.imdbws.com und liest sie hier einmal ein. Übernommen werden nur Filme und nur wenige Länder."""
import csv
import gzip
import os
import re
import sqlite3
import unicodedata

from . import branding as B, ff

NEED = ("title.basics.tsv.gz", "title.akas.tsv.gz")
KINDS = {"movie", "tvMovie", "video", "tvSpecial", "tvMiniSeries"}
REGIONS = {"DE", "AT", "CH", "US", "GB", "FR", "IT", "ES", "XWW"}
TIME = 0.15             # so weit darf die Laufzeit abweichen


def _path():
    return os.path.join(B.data_dir(), "imdb.sqlite")


def ready():
    return os.path.isfile(_path())


def norm(t):
    """Titel zum Vergleichen: ohne Akzente, Satzzeichen und Artikel am Anfang"""
    t = t.lower().replace("ä", "ae").replace("ö", "oe").replace("ü", "ue").replace("ß", "ss")
    t = "".join(c for c in unicodedata.normalize("NFKD", t) if not unicodedata.combining(c))
    t = " ".join(re.findall(r"[a-z0-9]+", t))
    return re.sub(r"^(the|a|an|der|die|das|ein|eine) (?=.)", "", t)


def _rows(path, tick):
    size, n = os.path.getsize(path), 0
    with open(path, "rb") as raw, gzip.open(raw, "rt", encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE):
            n += 1
            if n % 200_000 == 0:
                if ff.CANCEL.is_set():
                    raise ff.Cancelled()
                tick(raw.tell() / size)
            yield row


def load(folder, say=lambda f, t: None):
    """Listen einlesen. Rückgabe: Zahl der Filme"""
    ps = [os.path.join(folder, n) for n in NEED]
    for p in ps:
        if not os.path.isfile(p):
            raise ValueError(f"In diesem Ordner fehlt {os.path.basename(p)}. Die Listen gibt es auf datasets.imdbws.com, nur für private Nutzung.")
    os.makedirs(B.data_dir(), exist_ok=True)
    tmp = _path() + ".neu"
    if os.path.exists(tmp):
        os.remove(tmp)
    c = sqlite3.connect(tmp)
    try:
        c.executescript("create table films(id text primary key, title text, orig text, de text, year integer, mins integer); create table names(name text, id text);")
        num = lambda x: int(x) if x and x.isdigit() else None
        ids, n = set(), 0
        for r in _rows(ps[0], lambda f: say(0.4 * f, "Filme werden eingelesen")):
            if r["titleType"] not in KINDS:
                continue
            c.execute("insert or ignore into films values(?, ?, ?, '', ?, ?)", (r["tconst"], r["primaryTitle"], r["originalTitle"], num(r["startYear"]), num(r["runtimeMinutes"])))
            c.executemany("insert into names values(?, ?)", {(norm(r[k]), r["tconst"]) for k in ("primaryTitle", "originalTitle")})
            ids.add(r["tconst"])
            n += 1
        for r in _rows(ps[1], lambda f: say(0.4 + 0.55 * f, "Titel in anderen Ländern werden eingelesen")):
            if r["titleId"] in ids and (r["region"] in REGIONS or r["language"] == "de"):
                c.execute("insert into names values(?, ?)", (norm(r["title"]), r["titleId"]))
                if r["region"] == "DE" or r["language"] == "de":
                    c.execute("update films set de=? where id=? and de=''", (r["title"], r["titleId"]))
        say(0.96, "Verzeichnis wird angelegt")
        c.execute("create index names_name on names(name)")
        c.commit()
    except BaseException:
        c.close()
        os.remove(tmp)
        raise
    c.close()
    os.replace(tmp, _path())
    return n


def lookup(title, year="", secs=None):
    """Film zu einem Titel: dict(id, title, orig, de, year, mins) oder None, wenn nichts oder nichts Eindeutiges passt.
    Dateinamen tragen oft zwei Titel („Michael Angel - Im Namen des Mörders“) oder ein falsches Jahr: beides wird versucht."""
    if not ready() or not title:
        return None
    parts = [title, *[p for p in re.split(r"\s+-\s+|\s+aka\s+|[(\[\])]", title, flags=re.I) if len(p.strip()) > 3]]
    names = list(dict.fromkeys(norm(p) for p in parts if norm(p)))
    c = sqlite3.connect(f"file:{_path()}?mode=ro", uri=True)
    c.row_factory = sqlite3.Row
    try:
        found = {}
        for k, nm in enumerate(names):
            for r in c.execute("select f.* from names n join films f on f.id=n.id where n.name=? limit 200", (nm,)):
                gap = abs((r["year"] or 0) - int(year)) if year and r["year"] else None
                s = 2.0 - 0.5 * k + (0.0 if gap is None else 3.0 if gap == 0 else 2.0 if gap == 1 else 1.0 if gap == 2 else -3.0 if gap > 3 else 0.0)
                if secs and r["mins"]:
                    d = min(abs(secs / 60 * q / r["mins"] - 1) for q in (1.0, 25025 / 24000))
                    s += 1.5 if d < 0.03 else 0.5 if d < TIME else -1.0
                found[r["id"]] = max(found.get(r["id"], (-9, None))[0], s), dict(r)
    finally:
        c.close()
    best = sorted(found.values(), key=lambda x: -x[0])
    if not best or best[0][0] < 1.5 or len(best) > 1 and best[1][0] > best[0][0] - 0.5:
        return None
    return best[0][1]
