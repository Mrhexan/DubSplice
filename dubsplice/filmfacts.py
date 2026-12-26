"""Was ist über den Film bekannt? Originalsprache und offizielle Laufzeit, daraus Hinweise zur Auswahl, bevor gerechnet wird.

Zuerst zählt die IMDb-Liste auf dem Rechner (nur Laufzeit), dann TMDB mit dem Schlüssel des Nutzers oder Wikidata. Ins Netz geht der Titel, bei TMDB die
IMDb-Nummer. Die Antwort bleibt drei Monate auf dem Rechner."""
import json
import os
import re
import time

from . import branding as B, ff, namesearch as N, titles as TT, translate as TR

FRESH = 90 * 86400
LESS, MORE = 0.04, 0.04         # Anteil der Laufzeit: kleinere Unterschiede sind Vorspann, Logos und Rundung
LEAST = 3.0                     # min: so viel muss es außerdem sein
PAL = 25025 / 24000


def _kept(imdb):
    return os.path.join(B.data_dir(), "filmdaten", imdb + ".json")


def details(imdb, key):
    """dict(lang, mins, title, year) von TMDB, aus dem Gedächtnis oder frisch. None, wenn TMDB den Film nicht kennt."""
    if not re.fullmatch(r"tt\d{5,12}", imdb or ""):
        return None
    p = _kept(imdb)
    try:
        if time.time() - os.path.getmtime(p) < FRESH:
            with open(p, encoding="utf-8") as f:
                d = json.load(f)
            if not d or "tmdb" in d:            # frühere Stände kannten die Nummer bei TMDB noch nicht
                return d or None
    except (OSError, ValueError):
        pass
    hit = (N._tmdb(key, f"/find/{imdb}", external_source="imdb_id").get("movie_results") or [None])[0]
    out = None
    if hit:
        d = N._tmdb(key, f"/movie/{int(hit['id'])}", language="de-DE")
        out = dict(lang={"cn": "zh"}.get(d.get("original_language"), d.get("original_language")) or None, mins=d.get("runtime") or None, title=d.get("title") or "", year=int((d.get("release_date") or "0")[:4] or 0) or None, tmdb=int(hit["id"]))
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(out or {}, f, ensure_ascii=False)
    return out


def about(ref, adj, secs, key="", online=False):
    """dict(title, year, lang, mins, source) zum Film hinter diesen Dateien oder None, wenn er nicht sicher zu bestimmen ist"""
    c = TT.which(ref, adj, secs, key, online)
    if c is None:
        return None
    out = dict(title=c.title, year=c.year, lang=c.extra.get("lang"), mins=c.extra.get("mins"), source=c.source)
    if online and key and c.ids.get("IMDB"):
        try:
            d = details(c.ids["IMDB"], key)
        except (OSError, ValueError, KeyError) as e:
            ff.dbg(f"[Filmdaten] {type(e).__name__}")
            d = None
        if d:
            out.update({k: d[k] for k in ("lang", "mins") if d.get(k)}, source="TMDB")
    return out


def length(secs, fps, mins):
    """Wie viele Minuten (im Kinotempo) fehlen (negativ) oder sind zu viel? None, wenn die Laufzeit passt. Mit 25 Bildern läuft ein Film oft 4 % schneller."""
    if not secs or not mins:
        return None
    ways = [secs / 60 * k for k in ((1.0, PAL) if not fps or abs(fps - 25) < 0.1 or abs(fps - 50) < 0.1 else (1.0,))]
    d = min((w - mins for w in ways), key=abs)
    return d if (d < -max(LEAST, LESS * mins) or d > max(LEAST, MORE * mins)) else None


def _fps(info):
    try:
        a, _, b = str(info["video"][0]["fps"]).partition("/")
        return float(a) / float(b or 1)
    except (IndexError, KeyError, ValueError, ZeroDivisionError):
        return None


def notes(facts, en, de, track, ref_lang):
    """Hinweise zur Auswahl: [dict(text, pick=(Tonspur, Sprache) oder None)]. en, de: Angaben von ff.probe, track: gewählte Tonspur der Referenz"""
    out, lang = [], facts.get("lang")
    if lang and lang in TR.BY_CODE and en["audio"]:
        has = {a["rel"]: TR.lang_from_tag(a["lang"]) for a in en["audio"]}
        name, now = TR.lang_name(lang), has.get(track)
        right = next((r for r, c in has.items() if c == lang), None)
        if now is None and ref_lang != lang and right is None:
            out.append(dict(text=f"Die Originalsprache dieses Films ist {name}. Die Tonspur der Referenz nennt keine Sprache, eingestellt ist {TR.lang_name(ref_lang)}.", pick=(track, lang)))
        elif now is not None and now != lang and right is not None:
            out.append(dict(text=f"Die Originalsprache dieses Films ist {name}, gewählt ist {TR.lang_name(now)}. Mit dem Originalton lässt sich meist genauer vergleichen.", pick=(right, lang)))
        elif now is not None and now != lang:
            out.append(dict(text=f"Die Referenz enthält den Originalton ({name}) nicht, ihre Tonspur ist selbst eine Synchronfassung. Fehlende Szenen laufen dann auf {TR.lang_name(now)}.", pick=None))
    if facts.get("mins"):
        for who, i in (("Die Referenz", en), ("Die anzupassende Fassung", de)):
            d = length(i["duration"], _fps(i), facts["mins"])
            if d is not None:
                out.append(dict(text=f"{who} ist rund {abs(d):.0f} Minuten {'kürzer' if d < 0 else 'länger'} als die offizielle Laufzeit von {facts['mins']:.0f} Minuten"
                                + (", vermutlich fehlen Szenen." if d < 0 else ". Es kann eine längere Fassung sein oder etwas vor oder nach dem Film."), pick=None))
    return out
