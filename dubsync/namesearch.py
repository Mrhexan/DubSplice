"""Namenssuche für den Ausgabe-Dateinamen (ohne Fenster – testbar).

Quellen (nur auf Knopfdruck, nichts läuft im Hintergrund):
  - TMDB (eigener, kostenloser Schlüssel des Nutzers; v3-API-Schlüssel oder v4-Lesezugriffs-Token)
  - Wikipedia Deutsch und Englisch (MediaWiki-API, ohne Schlüssel)
  - TVmaze (ohne Schlüssel)
  - der Original-Dateiname
fernsehserien.de wird nicht ausgelesen, nur im Browser geöffnet.

Folgen werden zuerst über den TITEL zugeordnet und erst dann über die Nummer, denn die Zählweisen
unterscheiden sich (z. B. TVDB S2003E02, TMDB S01E02, Wikipedia P02)."""
import difflib
import json
import re
import subprocess
import unicodedata
import urllib.parse
import urllib.request

from .version import VERSION

UA = f"DubSync/{VERSION} (https://github.com/xXMoMoHXx/DubSync)"
TIMEOUT = 12

TMDB_NOTICE = "This product uses the TMDB API but is not endorsed or certified by TMDB."
SOURCE_NOTICE = ("Namensvorschläge: TMDB (themoviedb.org), Wikipedia (CC BY-SA), TVmaze (CC BY-SA). "
                 + TMDB_NOTICE)

# ---------------------------------------------------------------------------
# Kennzeichen (Tags)
# ---------------------------------------------------------------------------
TAG_GROUPS = {
    "Quelle": ["VHSRip", "LDRip", "DVDRip", "DVD", "DVD5", "DVD9", "DVBRip", "DVB", "SATRip", "TVRip", "SDTV",
               "PDTV", "HDTV", "HDTVRip", "HDRip", "WEBRip", "WEB-DL", "WEB", "BDRip", "BluRay", "UHD.BluRay",
               "REMUX", "HYBRID"],
    "Video": ["480p", "576i", "576p", "720p", "1080i", "1080p", "1440p", "2160p", "SDR", "HDR", "HDR10",
              "HDR10+", "DV", "HLG", "10bit", "3D", "UPSCALED", "H.264", "H.265", "x264", "x265", "AVC", "HEVC",
              "AV1", "VC-1", "MPEG-2", "XviD", "DivX"],
    "Ton": ["DD2.0", "DD5.1", "DDP2.0", "DDP5.1", "DDP7.1", "DDP5.1.Atmos", "TrueHD", "TrueHD.Atmos", "DTS",
            "DTS-ES", "DTS-HD.HRA", "DTS-HD.MA", "DTS-X", "AAC2.0", "AAC5.1", "FLAC2.0", "FLAC5.1", "FLAC7.1",
            "LPCM", "Opus", "MP3", "AC3", "AC3D"],
    "Sprache": ["GERMAN", "ENGLISH", "FRENCH", "SPANISH", "ITALIAN", "JAPANESE", "DL", "ML", "MULTi", "DUBBED",
                "SUBBED", "OmU", "MD", "LD"],
    "Edition": ["Extended", "Extended.Cut", "Directors.Cut", "Final.Cut", "Uncut", "Unrated", "Uncensored",
                "Theatrical", "Kinofassung", "TV-Fassung", "Remastered", "Restored", "IMAX", "Open.Matte",
                "Special.Edition", "Anniversary.Edition", "Criterion", "Colorized", "FanEdit", "COMPLETE",
                "REPACK", "PROPER", "iNTERNAL", "READNFO", "FS", "WS"],
    "Streaming": ["AMZN", "NF", "DSNP", "ATVP", "HMAX", "MAX", "HULU", "PCOK", "PMTP", "PMNP", "PRMT", "STAN",
                  "CRAV", "iT", "MA", "VUDU", "CR", "FUNI", "HIDI", "ADN", "VIKI", "MUBI", "CRIT", "ROKU",
                  "TUBI", "PLUTO", "SHO", "STZ", "HBO", "AMC", "AMCP", "FX", "FXNW", "ABC", "CBS", "NBC", "FOX",
                  "CW", "CC", "DSCP", "DCU", "BCORE", "NATG", "HIST", "AE", "ANPL", "TLC", "iP", "ITVX", "ALL4",
                  "MY5", "NOW", "SKY", "SKYS", "WOW", "RTLP", "TVNOW", "JOYN", "MAGT", "ZDF", "ARD", "ARTE",
                  "3SAT", "SWR", "WDR", "NDR", "BR", "MDR", "HR", "RBB", "KIKA", "PRO7", "SAT1", "KBL", "RTL",
                  "VOX", "DMAX", "TELE5", "SIXX", "ORF", "SRF", "SERVUS", "ZDFNEO", "ONE", "MDTV"],
}
GROUP_ORDER = ["Edition", "Sprache", "Video:res", "Video:hdr", "Streaming", "Quelle", "Ton", "Video:codec"]
RES_TAGS = {"480p", "576i", "576p", "720p", "1080i", "1080p", "1440p", "2160p"}
HDR_TAGS = {"SDR", "HDR", "HDR10", "HDR10+", "DV", "HLG", "10bit", "3D", "UPSCALED"}
LANG_TAGS = {"de": "GERMAN", "en": "ENGLISH", "fr": "FRENCH", "es": "SPANISH", "it": "ITALIAN", "ja": "JAPANESE"}


def all_tags(custom=()):
    groups = {k: list(v) for k, v in TAG_GROUPS.items()}
    extra = [t.strip() for t in custom if t and t.strip()]
    if extra:
        groups["Eigene"] = extra
    return groups


def _tag_slot(tag, groups):
    """Platz eines Kennzeichens in der Reihenfolge des Namens."""
    if tag in RES_TAGS:
        return GROUP_ORDER.index("Video:res")
    if tag in HDR_TAGS:
        return GROUP_ORDER.index("Video:hdr")
    for g, tags in groups.items():
        if tag in tags:
            if g == "Video":
                return GROUP_ORDER.index("Video:codec")
            if g in GROUP_ORDER:
                return GROUP_ORDER.index(g)
    return len(GROUP_ORDER)          # eigene Kennzeichen ans Ende


def order_tags(tags, groups=None):
    groups = groups or TAG_GROUPS
    seen, out = set(), []
    for t in tags:
        if t not in seen:
            seen.add(t)
            out.append(t)
    return sorted(out, key=lambda t: (_tag_slot(t, groups), out.index(t)))


def _norm_tag(t):
    return re.sub(r"[^a-z0-9+]", "", t.lower())


def _tag_regex(tag):
    parts = re.findall(r"[A-Za-z]+|\d+|\+", tag)
    body = r"[ ._\-]?".join(re.escape(p) for p in parts)
    return re.compile(r"(?i)(?<![a-z0-9])" + body + r"(?![a-z0-9])")


_TAG_RX = {}


def find_tags(text, groups=None):
    """Kennzeichen in einem Text (Dateiname ab dem Titel). Rückgabe: [(start, ende, tag)] ohne Überdeckung."""
    groups = groups or TAG_GROUPS
    hits = []
    for tags in groups.values():
        for t in tags:
            rx = _TAG_RX.get(t) or _TAG_RX.setdefault(t, _tag_regex(t))
            for m in rx.finditer(text):
                hits.append((m.start(), m.end(), t))
    # längere Treffer gewinnen (DTS-HD.MA statt DTS), danach von links
    hits.sort(key=lambda h: (-(h[1] - h[0]), h[0]))
    taken, out = [], []
    for a, b, t in hits:
        if any(a < y and x < b for x, y in taken):
            continue
        taken.append((a, b))
        out.append((a, b, t))
    return sorted(out)


# ---------------------------------------------------------------------------
# Dateiname zerlegen
# ---------------------------------------------------------------------------
EP_RX = [
    re.compile(r"(?i)(?<![a-z0-9])([SP])(\d{1,4})[ ._-]?E(\d{1,3})(?:[-E]+(\d{1,3}))?(?![0-9])"),
    re.compile(r"(?i)(?<![a-z0-9])(\d{1,2})x(\d{2,3})(?![0-9])"),
    re.compile(r"(?i)(?<![a-z0-9])(?:folge|episode|ep)[ ._-]?(\d{1,3})(?![0-9])"),
]
YEAR_RX = re.compile(r"(?<![0-9])[(\[]?((?:19|20)\d{2})[)\]]?(?![0-9])")


def _words(s):
    s = re.sub(r"[._]+", " ", s)
    s = re.sub(r"\s+", " ", s)
    return s.strip(" -")


def parse_release(name, groups=None):
    """Zerlegt z. B. „MythBusters.S2003E02.Das.Vakuum-WC.GERMAN.DL.720p.WEB.H264-GRP.mkv“."""
    groups = groups or TAG_GROUPS
    base = re.sub(r"(?i)\.(mkv|mp4|avi|m2ts|ts|mka|flac|ac3|eac3|dts|wav|mov|wmv)$", "", name.strip())
    base = re.sub(r"(?i)\.(DE|EN)-angepasst$", "", base)
    out = dict(raw=base, title="", year=None, prefix=None, season=None, episode=None, episode2=None,
               code="", ep_title="", tags=[], group="")
    gm = re.search(r"-([A-Za-z0-9]{2,20})$", base)
    tagtxt_end = len(base)
    known = {_norm_tag(t) for tags in groups.values() for t in tags} | {"dl", "hd", "ma", "rip"}
    if gm and _norm_tag(gm.group(1)) not in known and find_tags(base[:gm.start()], groups):
        # Gruppe nur, wenn davor Kennzeichen stehen (sonst ist z. B. „Vakuum-WC“ ein Folgentitel)
        out["group"] = gm.group(1)
        tagtxt_end = gm.start()
    m = None
    for i, rx in enumerate(EP_RX):
        m = rx.search(base)
        if m:
            if i == 0:
                out["prefix"] = m.group(1).upper()
                out["season"], out["episode"] = int(m.group(2)), int(m.group(3))
                out["episode2"] = int(m.group(4)) if m.group(4) else None
            elif i == 1:
                out["prefix"], out["season"], out["episode"] = "S", int(m.group(1)), int(m.group(2))
            else:
                out["episode"] = int(m.group(1))
            out["code"] = m.group(0).strip(" ._-")
            break
    tags = [h for h in find_tags(base[:tagtxt_end], groups)]
    if m:
        head, tail_start = base[:m.start()], m.end()
    else:
        ym = None
        for y in YEAR_RX.finditer(base):
            if y.start() > 0:
                ym = y
                break
        first_tag = next((a for a, b, t in tags if a > 0), len(base))
        if ym and ym.start() < first_tag:
            out["year"] = int(ym.group(1))
            head, tail_start = base[:ym.start()], ym.end()
        else:
            head, tail_start = base[:first_tag], first_tag
    tags = [(a, b, t) for a, b, t in tags if a >= tail_start]
    first = tags[0][0] if tags else tagtxt_end
    out["title"] = _words(head)
    if m:
        out["ep_title"] = _words(base[tail_start:first])
        y = YEAR_RX.search(head)
        if y and y.start() > 0:
            out["year"] = int(y.group(1))
            out["title"] = _words(head[:y.start()])
    out["tags"] = [t for a, b, t in tags]
    return out


# ---------------------------------------------------------------------------
# Kennzeichen aus der Datei selbst
# ---------------------------------------------------------------------------
AUDIO_FMT_TAGS = (("E-AC3", "DDP"), ("AC3", "DD"), ("DTS", "DTS"), ("FLAC", "FLAC"), ("AAC", "AAC"),
                  ("OPUS", "Opus"), ("MP3", "MP3"), ("WAV", "LPCM"))


def audio_tag(fmt_name, channels):
    f = (fmt_name or "").upper()
    base = next((t for k, t in AUDIO_FMT_TAGS if f.startswith(k)), None)
    if base is None:
        return None
    if base in ("MP3", "Opus", "LPCM", "DTS"):
        return base
    ch = {1: "1.0", 2: "2.0", 6: "5.1", 8: "7.1"}.get(int(channels or 0), "")
    return base + ch if ch else base


def probe_video_tags(path, ffprobe="ffprobe"):
    """Auflösung, Codec, HDR/DV aus dem Video (ein ffprobe-Aufruf)."""
    try:
        p = subprocess.run([ffprobe, "-v", "error", "-select_streams", "V:0", "-print_format", "json",
                            "-show_streams", path], capture_output=True, text=True, timeout=30,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        st = (json.loads(p.stdout or "{}").get("streams") or [None])[0]
    except Exception:
        return []
    return video_tags_from_stream(st) if st else []


def video_tags_from_stream(st):
    tags = []
    w, h = int(st.get("width") or 0), int(st.get("height") or 0)
    inter = (st.get("field_order") or "progressive") not in ("progressive", "unknown")
    if h >= 1700 or w >= 3400:
        tags.append("2160p")
    elif h >= 1300 or w >= 2500:
        tags.append("1440p")
    elif h >= 900 or w >= 1800:
        tags.append("1080i" if inter else "1080p")
    elif h >= 650 or w >= 1200:
        tags.append("720p")
    elif h >= 540:
        tags.append("576i" if inter else "576p")
    elif h:
        tags.append("480p")
    side = " ".join(str(x.get("side_data_type", "")) for x in st.get("side_data_list") or [])
    trc = st.get("color_transfer") or ""
    if "DOVI" in side or "Dolby Vision" in side:
        tags.append("DV")
    if trc == "smpte2084":
        tags.append("HDR10+" if "HDR10+" in side or "HDR Dynamic Metadata SMPTE2094-40" in side else "HDR")
    elif trc == "arib-std-b67":
        tags.append("HLG")
    c = st.get("codec_name") or ""
    ctag = (st.get("codec_tag_string") or "").upper()
    tags.append({"h264": "H.264", "hevc": "H.265", "av1": "AV1", "vc1": "VC-1", "mpeg2video": "MPEG-2",
                 "vp9": "VP9"}.get(c, "XviD" if ctag == "XVID" else "DivX" if c == "mpeg4" else ""))
    return [t for t in tags if t]


def language_tags(adj_lang, other_langs=()):
    t = []
    main = LANG_TAGS.get((adj_lang or "")[:2])
    if main:
        t.append(main)
    others = {(x or "und")[:2] for x in other_langs} - {(adj_lang or "")[:2], "un", ""}
    if len(others) == 1:
        t.append("DL")
    elif len(others) >= 2:
        t.append("ML")
    return t


# ---------------------------------------------------------------------------
# Name zusammensetzen
# ---------------------------------------------------------------------------
UML = {"ä": "ae", "ö": "oe", "ü": "ue", "Ä": "Ae", "Ö": "Oe", "Ü": "Ue", "ß": "ss"}


def clean_part(s, sep=".", umlauts=True):
    s = s or ""
    if umlauts:
        s = "".join(UML.get(c, c) for c in s)
        s = unicodedata.normalize("NFKD", s)
        s = "".join(c for c in s if not unicodedata.combining(c))
    s = s.replace("&", " und ")
    s = re.sub(r"[\"'´`’‘“”„«»]", "", s)
    s = re.sub(r"[<>:/\\|?*,;!]+", " ", s)
    s = re.sub(r"[ ._]+", " ", s).strip(" -")
    return s.replace(" ", sep) if sep != " " else s


def ep_code(prefix, season, episode, episode2=None):
    if episode is None:
        return ""
    if season is None:
        return f"E{episode:02d}"
    s = f"{prefix or 'S'}{season:02d}E{episode:02d}"
    if episode2:
        s += f"-E{episode2:02d}"
    return s


def build_name(title, year=None, code="", ep_title="", tags=(), group="", sep=".", umlauts=True,
               year_brackets=True, with_ep_title=True, movie=False, groups=None):
    parts = [clean_part(title, sep, umlauts)]
    if year and (movie or not code):
        parts.append(f"({year})" if year_brackets else str(year))
    if code:
        parts.append(code)
    if with_ep_title and ep_title:
        parts.append(clean_part(ep_title, sep, umlauts))
    parts += order_tags(list(tags), groups)
    name = sep.join(p for p in parts if p)
    if group:
        name += "-" + clean_part(group, "", umlauts)
    return re.sub(re.escape(sep) + "{2,}", sep, name) if sep != " " else re.sub(" {2,}", " ", name)


def mkv_title_choices(title, year, code, ep_title, movie=False):
    """Vorschläge für den Titel in der MKV."""
    t = (title or "").strip()
    out = []
    if movie:
        out.append(f"{t} ({year})" if year else t)
    else:
        if code and ep_title:
            out.append(f"{t} – {code} – {ep_title}")
        if ep_title:
            out.append(ep_title)
        if code:
            out.append(f"{t} – {code}")
    out.append(t)
    seen = []
    for x in out:
        if x and x not in seen:
            seen.append(x)
    return seen


# ---------------------------------------------------------------------------
# Netz
# ---------------------------------------------------------------------------
def _get_json(url, headers=None):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json", **(headers or {})})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return json.loads(r.read().decode("utf-8"))


class Candidate:
    def __init__(self, source, title, year=None, kind="tv", sid=None, ids=None, url="", extra=None):
        self.source, self.title, self.year, self.kind, self.sid = source, title, year, kind, sid
        self.ids = dict(ids or {})
        self.url = url
        self.extra = dict(extra or {})
        self.episodes = None          # [Episode] nach dem Laden

    def label(self):
        y = f" ({self.year})" if self.year else ""
        k = "Film" if self.kind == "movie" else "Serie"
        return f"{self.title}{y} – {k}"


class Episode:
    def __init__(self, prefix, season, number, title, title_orig="", source=""):
        self.prefix, self.season, self.number = prefix, season, number
        self.title, self.title_orig, self.source = title or "", title_orig or "", source

    def code(self):
        return ep_code(self.prefix, self.season, self.number)

    def __repr__(self):
        return f"<{self.source} {self.code()} {self.title!r}>"


def _year(s):
    m = re.search(r"(19|20)\d{2}", str(s or ""))
    return int(m.group(0)) if m else None


# ---- TMDB -------------------------------------------------------------------
TMDB = "https://api.themoviedb.org/3"


def _tmdb(key, path, **params):
    key = (key or "").strip()
    headers = {}
    if len(key) > 40:                 # v4-Lesezugriffs-Token
        headers["Authorization"] = f"Bearer {key}"
    else:
        params["api_key"] = key
    return _get_json(f"{TMDB}{path}?{urllib.parse.urlencode(params)}", headers)


def tmdb_search(key, query, year=None, kind=None, lang="de-DE"):
    out = []
    for k in ([kind] if kind in ("tv", "movie") else ["tv", "movie"]):
        p = dict(query=query, language=lang)
        if year:
            p["first_air_date_year" if k == "tv" else "year"] = year
        for r in (_tmdb(key, f"/search/{k}", **p).get("results") or [])[:8]:
            t = r.get("name") if k == "tv" else r.get("title")
            y = _year(r.get("first_air_date") if k == "tv" else r.get("release_date"))
            ot = r.get("original_name") if k == "tv" else r.get("original_title")
            out.append(Candidate("TMDB", t, y, k, r.get("id"), {"TMDB": f"{k}/{r.get('id')}"},
                                 f"https://www.themoviedb.org/{k}/{r.get('id')}", {"original": ot}))
    return out


def tmdb_details(key, cand):
    """IDs nachladen (IMDb, TVDB)."""
    try:
        ex = _tmdb(key, f"/{cand.kind}/{cand.sid}/external_ids")
        if ex.get("imdb_id"):
            cand.ids["IMDB"] = ex["imdb_id"]
        if ex.get("tvdb_id"):
            cand.ids["TVDB"] = str(ex["tvdb_id"])
    except Exception:
        pass
    return cand


def tmdb_episodes(key, cand, lang="de-DE"):
    info = _tmdb(key, f"/tv/{cand.sid}", language=lang)
    eps = []
    for s in info.get("seasons") or []:
        n = s.get("season_number")
        if n is None:
            continue
        d = _tmdb(key, f"/tv/{cand.sid}/season/{n}", language=lang)
        for e in d.get("episodes") or []:
            eps.append(Episode("S", n, e.get("episode_number"), e.get("name"), source="TMDB"))
    if lang != "en-US":               # Originaltitel für den Titelvergleich ergänzen
        try:
            for s in info.get("seasons") or []:
                n = s.get("season_number")
                d = _tmdb(key, f"/tv/{cand.sid}/season/{n}", language="en-US")
                for e in d.get("episodes") or []:
                    for x in eps:
                        if x.season == n and x.number == e.get("episode_number"):
                            x.title_orig = e.get("name") or ""
        except Exception:
            pass
    return eps


# ---- TVmaze -------------------------------------------------------------------
def tvmaze_search(query):
    out = []
    data = _get_json("https://api.tvmaze.com/search/shows?" + urllib.parse.urlencode({"q": query}))
    for r in data[:8]:
        s = r.get("show") or {}
        ex = s.get("externals") or {}
        ids = {"TVMAZE": str(s.get("id"))}
        if ex.get("imdb"):
            ids["IMDB"] = ex["imdb"]
        if ex.get("thetvdb"):
            ids["TVDB"] = str(ex["thetvdb"])
        out.append(Candidate("TVmaze", s.get("name"), _year(s.get("premiered")), "tv", s.get("id"), ids,
                             s.get("url") or ""))
    return out


def tvmaze_episodes(cand):
    data = _get_json(f"https://api.tvmaze.com/shows/{cand.sid}/episodes?specials=1")
    eps = []
    for e in data:
        if e.get("number") is None:
            continue
        eps.append(Episode("S", e.get("season"), e.get("number"), e.get("name"), source="TVmaze"))
    return eps


# ---- Wikipedia ---------------------------------------------------------------
def _wiki(lang, **params):
    params.setdefault("format", "json")
    params.setdefault("formatversion", "2")
    return _get_json(f"https://{lang}.wikipedia.org/w/api.php?" + urllib.parse.urlencode(params))


def wiki_search(lang, query, kind=None):
    out = []
    data = _wiki(lang, action="query", list="search", srsearch=query, srlimit=8)
    for r in (data.get("query") or {}).get("search") or []:
        t = r.get("title", "")
        if re.match(r"(?i)^(liste der|list of)", t):
            continue                    # Episodenlisten werden zur Serie nachgeladen
        snip = re.sub(r"<[^>]+>", "", r.get("snippet", ""))
        k = "movie" if re.search(r"(?i)\b(film|movie)\b", t + " " + snip) and not \
            re.search(r"(?i)(fernsehserie|tv series|serie|series|staffel|season)", t + " " + snip) else "tv"
        title = re.sub(r"\s*\((?:[^)]*)\)$", "", t)
        out.append(Candidate(f"Wikipedia {lang.upper()}", title, _year(t) or _year(snip), k, t, {},
                             f"https://{lang}.wikipedia.org/wiki/{urllib.parse.quote(t.replace(' ', '_'))}"))
    return out


def _wikitext(lang, page):
    d = _wiki(lang, action="parse", page=page, prop="wikitext", redirects=1)
    return ((d.get("parse") or {}).get("wikitext")) or ""


def _strip_wiki(s):
    s = re.sub(r"<ref[^>]*/>|<ref[^>]*>.*?</ref>", "", s, flags=re.S)
    s = re.sub(r"\{\{(?:lang|Lang|lang-\w+|Sprache)\|[^|}]*\|([^}]*)\}\}", r"\1", s)
    s = re.sub(r"\{\{[^{}]*\}\}", "", s)
    s = re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", r"\1", s)
    s = re.sub(r"<br\s*/?>", " / ", s)
    s = re.sub(r"<[^>]+>", "", s)
    s = re.sub(r"'{2,}", "", s)
    s = s.replace("&nbsp;", " ")
    return re.sub(r"\s+", " ", s).strip(" \"„“")


def _season_of(head):
    """Staffel aus einer Abschnitts-Überschrift: (Präfix, Nummer)."""
    h = head.lower()
    if re.search(r"pilot", h):
        m = re.search(r"(\d+)", re.sub(r"(19|20)\d{2}", "", h))
        return "P", int(m.group(1)) if m else 1
    m = re.search(r"(?:staffel|season|series|serie)\s*(\d{1,4})", h) or re.search(r"(\d{1,4})\.\s*staffel", h)
    if m:
        return "S", int(m.group(1))
    if re.search(r"special|sonder", h):
        return "S", 0
    return None


NUM_KEYS = ("episodenumber2", "nr_st", "nr_staffel", "nrst", "nr_s", "folge_st", "st_nr", "episodenumber")
TITLE_KEYS = ("dt", "deutscher_titel", "titel_de", "title", "titel")
ORIG_KEYS = ("ot", "originaltitel", "original_titel", "altitle", "originaltitle")


def _templates(text):
    """Vorlagen mit benannten Werten (auf oberster Ebene, verschachtelte Klammern werden beachtet)."""
    out, i = [], 0
    while True:
        i = text.find("{{", i)
        if i < 0:
            return out
        depth, j = 0, i
        while j < len(text) - 1:
            if text.startswith("{{", j):
                depth += 1
                j += 2
            elif text.startswith("}}", j):
                depth -= 1
                j += 2
                if depth == 0:
                    break
            else:
                j += 1
        body = text[i + 2:j - 2]
        i = j
        parts, d, cur = [], 0, ""
        k = 0
        while k < len(body):
            two = body[k:k + 2]
            if two in ("{{", "[["):
                d += 1
                cur += two
                k += 2
                continue
            if two in ("}}", "]]"):
                d -= 1
                cur += two
                k += 2
                continue
            if body[k] == "|" and d == 0:
                parts.append(cur)
                cur = ""
            else:
                cur += body[k]
            k += 1
        parts.append(cur)
        f = {}
        for kv in parts[1:]:
            if "=" in kv:
                key, v = kv.split("=", 1)
                f[key.strip().lower().replace(" ", "_")] = v.strip()
        if f:
            out.append(f)
        if "{{" in body:
            out += _templates(body)        # z. B. {{Episode list}} innerhalb von {{Episode table|episodes=…}}


def parse_episode_wikitext(text, source=""):
    """Folgen aus einer Wikipedia-Episodenliste (englische {{Episode list}}-Vorlagen und deutsche Tabellen)."""
    eps = []
    sections = re.split(r"(?m)^(={2,5}[^=\n]+={2,5})\s*$", text)
    cur = None
    for part in sections:
        mh = re.match(r"^={2,5}\s*([^=\n]+?)\s*={2,5}$", part.strip())
        if mh:
            s = _season_of(mh.group(1))
            if s:
                cur = s
            continue
        if cur is None:
            continue
        # Vorlagen: {{Episode list|EpisodeNumber2=…|Title=…}} (en), {{Episodenlisteneintrag|NR_ST=…|DT=…}} u. Ä.
        for f in _templates(part):
            n = next((f[k] for k in NUM_KEYS if f.get(k)), None)
            n = int(re.search(r"\d+", n).group(0)) if n and re.search(r"\d+", n) else None
            t = _strip_wiki(next((f[k] for k in TITLE_KEYS if f.get(k)), ""))
            o = _strip_wiki(next((f[k] for k in ORIG_KEYS if f.get(k)), ""))
            if n is not None and (t or o):
                eps.append(Episode(cur[0], cur[1], n, t or o, o if t else "", source))
        # deutsche Tabellen
        for tb in re.finditer(r"\{\|(.*?)\n\|\}", part, flags=re.S):
            rows = re.split(r"\n\|-[^\n]*", tb.group(1))
            header, col_t, col_o, col_n = None, None, None, None
            for row in rows:
                lines = [ln for ln in row.strip().split("\n") if ln.strip()]
                if not lines:
                    continue
                if lines[0].lstrip().startswith("!") or (lines and all(ln.lstrip().startswith("!") for ln in lines)):
                    cells = [_strip_wiki(c.split("|")[-1]) for c in
                             re.split(r"!!|\n!", "\n" + "\n".join(lines))[1:]]
                    header = [c.lower() for c in cells]
                    for i, c in enumerate(header):
                        if col_t is None and ("deutscher titel" in c or c == "titel" or c.startswith("titel")):
                            col_t = i
                        if col_o is None and ("originaltitel" in c or "titel (original" in c):
                            col_o = i
                        if "st." in c or "staffel" in c or ("nr" in c and col_n is None and i == 1):
                            col_n = i
                    if col_n is None and header and len(header) > 1:
                        col_n = 1
                    continue
                if header is None or col_t is None:
                    continue
                cells = []
                for ln in lines:
                    ln = ln.strip()
                    if ln.startswith("|") or ln.startswith("!"):
                        cells += [c for c in re.split(r"\|\||!!", ln[1:])]
                    elif cells:
                        cells[-1] += " " + ln
                cells = [_strip_wiki(c.split("|", 1)[1] if re.match(r"^\s*(style|align|rowspan|colspan|"
                                                                     r"class|scope)\s*=", c) and "|" in c else c)
                         for c in cells]
                if len(cells) <= max(col_t, col_n or 0):
                    continue
                m = re.search(r"\d+", cells[col_n] if col_n is not None else "")
                if not m or not cells[col_t]:
                    continue
                eps.append(Episode(cur[0], cur[1], int(m.group(0)), cells[col_t],
                                   cells[col_o] if col_o is not None and col_o < len(cells) else "", source))
    return eps


def wiki_episodes(lang, cand):
    """Folgen zur Serie: zuerst die eigene Episodenliste, sonst die Seite selbst."""
    title = cand.title
    pages = ([f"Liste der {title}-Episoden", f"Liste der Episoden von {title}"] if lang == "de"
             else [f"List of {title} episodes"])
    try:
        d = _wiki(lang, action="query", list="search", srlimit=5,
                  srsearch=("Liste der Episoden " if lang == "de" else "List of episodes ") + title)
        for r in (d.get("query") or {}).get("search") or []:
            t = r.get("title", "")
            if re.match(r"(?i)^(liste der|list of)", t) and t not in pages and \
                    _norm(title)[:6] in _norm(t):
                pages.append(t)
    except Exception:
        pass
    pages.append(cand.sid or title)
    for pg in pages:
        try:
            txt = _wikitext(lang, pg)
        except Exception:
            continue
        eps = parse_episode_wikitext(txt, f"Wikipedia {lang.upper()}")
        if eps:
            cand.extra["episode_page"] = pg
            return eps
    return []


# ---------------------------------------------------------------------------
# Titelvergleich
# ---------------------------------------------------------------------------
def _norm(s):
    s = "".join(UML.get(c, c) for c in (s or ""))
    s = unicodedata.normalize("NFKD", s.lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


STOP = {"der", "die", "das", "the", "a", "an", "of", "und", "and", "ein", "eine", "einer", "von", "im", "in",
        "mit", "zu", "zum", "zur", "den", "dem", "des", "on", "to", "for", "teil", "part"}


def _stems(s):
    return {w[:5] for w in _norm(s).split() if len(w) >= 3 and w not in STOP}


def title_score(a, b):
    """0…1: wie gut passen zwei Folgentitel (Reihenfolge, Artikel und Satzzeichen egal)."""
    na, nb = _norm(a), _norm(b)
    if not na or not nb:
        return 0.0
    sa, sb = _stems(a), _stems(b)
    jac = len(sa & sb) / max(1, min(len(sa), len(sb))) if sa and sb else 0.0
    seq = difflib.SequenceMatcher(None, na, nb).ratio()
    return max(jac * 0.95, seq)


def match_episode(eps, hint="", season=None, episode=None, prefix=None):
    """Beste Folge zu einem Titel-Hinweis aus dem Dateinamen; ohne Hinweis über die Nummer.
    Rückgabe: [(Punktzahl, Episode)] absteigend (höchstens 5)."""
    scored = []
    for e in eps:
        s = 0.0
        if hint:
            s = max(title_score(hint, e.title), title_score(hint, e.title_orig) if e.title_orig else 0.0)
        if episode is not None and e.number == episode:
            if season is not None and e.season == season and (prefix or "S") == e.prefix:
                s += 0.25 if hint else 1.0
            elif hint:
                s += 0.05
        scored.append((s, e))
    scored.sort(key=lambda x: -x[0])
    return [x for x in scored[:5] if x[0] > (0.3 if hint else 0.9)]


def fernsehserien_url(query):
    return "https://www.fernsehserien.de/suche/" + urllib.parse.quote(query)
