"""Was in einer .nfo-Datei neben dem Film steht: IMDb-Nummer, Titel und Jahr. Kodi und Jellyfin legen solche Dateien an, andere enthalten freien Text mit einem Link."""
import os
import re
import xml.etree.ElementTree as ET

FILMS = (".mkv", ".mk3d", ".divx", ".evo", ".rmvb", ".mp4", ".avi", ".asf", ".mxf", ".qt", ".ts", ".rec", ".m4v", ".mpg", ".mpeg", ".mov", ".wmv", ".vob", ".m2ts")


def beside(path):
    """Die .nfo, die zu dieser Datei gehört, oder None: gleicher Name, sonst die einzige im Ordner, wenn dort nur ein Film liegt"""
    d, stem = os.path.dirname(os.path.abspath(path)), os.path.splitext(os.path.basename(path))[0].lower()
    try:
        names = [n for n in os.listdir(d) if not n.startswith(".")]
    except OSError:
        return None
    found = [n for n in names if n.lower().endswith(".nfo") and n.lower() != "tvshow.nfo"]
    own = [n for n in found if os.path.splitext(n)[0].lower() == stem]
    if not own and len(found) == 1 and sum(n.lower().endswith(FILMS) for n in names) == 1:
        own = found
    return os.path.join(d, own[0]) if own else None


def read(path):
    """dict(id, title, year) aus einer .nfo. Was fehlt oder nicht eindeutig ist, bleibt leer."""
    out = dict(id="", title="", year=None)
    try:
        with open(path, "rb") as f:
            raw = f.read(400_000)
    except OSError:
        return out
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1252", "replace")
    if re.search(r"<(episodedetails|tvshow)\b", text):
        return out
    m = re.search(r"<movie\b.*?</movie>", text, re.S)
    if m and "<!ENTITY" not in text:
        try:
            x = ET.fromstring(m.group(0))
        except ET.ParseError:
            x = None
        if x is not None:
            get = lambda k: (x.findtext(k) or "").strip()
            ids = [e.text or "" for e in x.findall("uniqueid") if e.get("type") == "imdb"] + [get("imdbid"), get("id")]
            year = re.search(r"(?:18|19|20)\d\d", get("year") or get("premiered") or get("releasedate"))
            return dict(id=next((i.strip() for i in ids if re.fullmatch(r"tt\d{7,9}", i.strip())), ""), title=get("title")[:200], year=int(year.group(0)) if year else None)
    ids = set(re.findall(r"(?<![A-Za-z0-9])tt\d{7,9}(?!\d)", text))          # freier Text: Bei mehreren Filmen ist nicht klar, welcher gemeint ist
    return dict(out, id=ids.pop()) if len(ids) == 1 else out


def of(path):
    """read() für die Datei neben diesem Film"""
    n = beside(path) if path else None
    return read(n) if n else dict(id="", title="", year=None)
