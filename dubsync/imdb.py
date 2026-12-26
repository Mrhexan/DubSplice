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


SITE = "https://datasets.imdbws.com/"
ROOM = 2.5e9            # so viel Platz braucht es beim Einlesen
OLD = 30 * 86400        # s: danach wird aufgefrischt, wenn der Nutzer das eingeschaltet hat


def state():
    """dict(ready, time, mb) für die Oberfläche"""
    if not ready():
        return dict(ready=False, time=None, mb=0)
    st = os.stat(_path())
    return dict(ready=True, time=int(st.st_mtime), mb=round(st.st_size / 1e6))


def update(say=lambda f, t: None):
    """Beide Listen laden, einlesen und wieder löschen. Nur auf Wunsch des Nutzers: IMDb erlaubt sie für private, nicht kommerzielle Nutzung. -> Zahl der Filme"""
    import shutil
    from . import download as DL
    d = os.path.join(B.data_dir(), "imdb_laden")
    os.makedirs(d, exist_ok=True)
    if shutil.disk_usage(d).free < ROOM:
        raise ValueError(f"Zum Einlesen der Filmtitel braucht DubSplice vorübergehend {ROOM / 1e9:.1f} GB freien Platz.".replace(".", ",", 1))
    try:
        for n, (name, share) in enumerate(zip(NEED, (0.18, 0.42))):
            at = 0.18 * n
            DL.fetch(SITE + name, os.path.join(d, name), progress=lambda done, total, speed, eta, at=at, share=share: say(at + share * done / max(1, total or done), "Filmtitel werden geladen, " + DL.fmt_size(done) + (f" von {DL.fmt_size(total)}" if total else "")))
        got = load(d, lambda f, t: say(0.6 + 0.4 * f, t))
    except OSError as e:
        raise ValueError(f"Die Filmtitel lassen sich gerade nicht laden: {e}") from None
    shutil.rmtree(d, ignore_errors=True)            # nach einem Abbruch bleibt der Ordner, der Download geht dann dort weiter
    return got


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
        c.execute("create index names_id on names(id)")
        c.execute("create index films_year on films(year)")
        c.commit()
    except BaseException:
        c.close()
        os.remove(tmp)
        raise
    c.close()
    os.replace(tmp, _path())
    return n


def _open():
    c = sqlite3.connect(f"file:{_path()}?mode=ro", uri=True)
    c.row_factory = sqlite3.Row
    return c


def by_id(tt):
    if not ready():
        return None
    c = _open()
    try:
        r = c.execute("select * from films where id=?", (tt,)).fetchone()
    finally:
        c.close()
    return dict(r) if r else None


def _near(row, year, secs):
    """Wie gut passen Jahr und Laufzeit? Kleiner ist besser, None: passt nicht"""
    gap = abs(row["year"] - int(year)) if year and row["year"] else 0
    run = min(abs(secs / 60 * q / row["mins"] - 1) for q in (1.0, 25025 / 24000)) if secs and row["mins"] else 0.05
    return None if gap > 2 or run > TIME else gap + 10 * run


def begins(title, year="", secs=None, most=12):
    """Filme, deren Titel so beginnt („timber valley“ findet „Timber Valley War“), die passendsten zuerst"""
    nm = norm(title or "")
    if not ready() or len(nm) < 4:
        return []
    c = _open()
    try:
        rows = c.execute("select distinct f.* from names n join films f on f.id=n.id where n.name>=? and n.name<? limit 500", (nm, nm + "{")).fetchall()
    finally:
        c.close()
    good = [(s, dict(r)) for r in rows if (s := _near(r, year, secs)) is not None]
    return [r for _, r in sorted(good, key=lambda x: x[0])[:most]]


def by_code(before, year, after, secs=None, most=12):
    """Filme zu einem Kürzel wie „Di89Wo“: Die Wörter des Titels beginnen so, Jahr und Laufzeit passen"""
    words = [norm(w) for w in [*before, *after]]
    if not ready() or not words:
        return []
    forms = [words] + ([words[1:]] if len(words) > 1 and any(a.startswith(words[0]) for a in ("der", "die", "das", "the", "ein", "eine")) else [])      # norm() lässt den Artikel weg
    pats = [re.compile("".join(rf"(?:^|(?<= )){re.escape(w)}[a-z0-9]*(?: |$)" for w in f)) for f in forms]
    c = _open()
    try:
        rows = c.execute("select f.*, n.name as nm from films f join names n on n.id=f.id where f.year between ? and ?", (year - 1, year + 1)).fetchall()
    finally:
        c.close()
    good = {}
    for r in rows:
        if any(p.match(r["nm"]) for p in pats) and (s := _near(r, year, secs)) is not None:
            good[r["id"]] = (s, {k: r[k] for k in r.keys() if k != "nm"})
    return [r for _, r in sorted(good.values(), key=lambda x: x[0])[:most]]


def lookup(title, year="", secs=None):
    """Film zu einem Titel: dict(id, title, orig, de, year, mins) oder None, wenn nichts oder nichts Eindeutiges passt.
    Dateinamen tragen oft zwei Titel („Michael Angel - Im Namen des Mörders“) oder ein falsches Jahr: beides wird versucht."""
    if not ready() or not title:
        return None
    parts = [title, *[p for p in re.split(r"\s+-\s+|\s+aka\s+|[(\[\])]", title, flags=re.I) if len(p.strip()) > 3]]
    names = list(dict.fromkeys(norm(p) for p in parts if norm(p)))
    c = _open()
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
