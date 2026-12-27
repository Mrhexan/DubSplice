"""Titel aus Vor- und Abspann: Wer ein namenloses Band bestimmen will, liest, was auf dem Bild steht.

Die Texterkennung arbeitet auf dem eigenen Rechner. Ein gelesener Titel allein ist unsicher, Buchstaben gehen verloren und Verleiher heißen
wie Filme. Deshalb zählen die Personen: Gesucht wird der Film, in dem mehrere der gelesenen Namen zusammen vorkommen."""
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from difflib import SequenceMatcher

import numpy as np

from . import ff, imdb as IM, namesearch as N, ocr

STEP, HEAD, TAIL = 2.5, 480.0, 300.0            # s: Abstand der Bilder, so viel vom Anfang und vom Schluss
W, H = 640, 360
NEAR = 8.0                                      # min: so weit darf die Laufzeit abweichen (andere Schnittfassung)
ASK = 20                                        # so viele Namen werden höchstens nachgeschlagen

DIRECTOR = re.compile(r"\bdi[a-z]{2,4}[ct][a-z]{1,2}d\s*b[a-z],?|^director\b|\bregie\b|r[ée]alis[ée]|\bregia\b|\bdirigid[ao]\b|\bfilm (by|von|de|di)\b|instruktion|\bregi\b", re.I)
# Wer hier steht, spielt nicht mit und wäre über seine übrigen Filme eine falsche Fährte
NOISE = re.compile(r"\b(productions?|entertainment|pictures?|films?|group|limited|ltd|inc|corp|company|releasing|releases?|presents?|video|television|studios?|copyright|rights|reserved|"
                   r"starring|co-starring|guest|with|and|introducing|produced|producers?|executive|associate|assistant|music|score|composed|edited|editors?|editing|photography|camera|kamera|"
                   r"design(er)?|costumes?|wardrobe|make-?up|casting|written|screenplay|story|script|based|novel|sound|effects|manager|supervisor|coordinator|co-ordinator|director|directed|"
                   r"musik|buch|schnitt|regie|drehbuch|ausstattung|herstellungsleitung|produktion|verleih|zeigt|einen|eine|der|die|das|und|mit|als|les|une?|avec|musique|warning|distributed|"
                   r"streets?|avenue|california|angeles|york|the|of|in|for|from|you|your|what|this|that|have|are|was)\b", re.I)
NAME = re.compile(r"^[^\W\d_][\w'’.\-]*(\s+[^\W\d_][\w'’.\-]*){1,3}$")


def _frames(path, start, secs):
    r = subprocess.run([ff.FFMPEG, "-v", "error", "-nostdin", "-ss", f"{start:.2f}", "-t", f"{secs:.2f}", *ff.inp(path), "-map", "0:V:0", "-an", "-sn", "-vf",
                        f"fps=1/{STEP},scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:-1:-1,format=gray", "-f", "rawvideo", "pipe:1"], capture_output=True, check=False, **ff._POPEN_KW)
    n = len(r.stdout) // (W * H)
    x = np.frombuffer(r.stdout[:n * W * H], np.uint8).reshape(n, H, W)
    return [(start + i * STEP, f) for i, f in enumerate(x) if f.max() > 90 and f.std() > 4]         # auf leerem Bild steht nichts


def text(path, dur, say=lambda f, t="": None, lang="en"):
    """[(Zeit, [Zeilen])] aus Anfang und Schluss, Wiederholtes nur einmal"""
    say(0.02, "Vorspann und Abspann werden gelesen")
    head = _frames(path, 0.0, min(HEAD, dur))
    say(0.2, "Vorspann und Abspann werden gelesen")
    tail = _frames(path, max(HEAD, dur - TAIL), TAIL) if dur > HEAD + 60 else []
    say(0.35, "Schrift wird erkannt")
    shown = head + tail
    got = ocr.read([f for _, f in shown], lang, lambda f: say(0.35 + 0.45 * f, "Schrift wird erkannt")) if shown else []
    out, last = [], ""
    for (t, _), x in zip(shown, got):
        if x and x != last:
            out.append((t, [y.strip(" .,;:•*") for y in x.split("\n") if y.strip(" .,;:•*")]))
        last = x
    return out


def _is_name(x):
    w = x.split()
    return bool(NAME.match(x)) and not NOISE.search(x) and all(y[0].isupper() for y in w) and max(len(y.strip(".")) for y in w) >= 3 and len(x) >= 6


def people(shown):
    """Namen in der Reihenfolge ihrer Wichtigkeit: erst die Regie, dann wer öfter oder früher zu lesen war"""
    score, order = {}, {}

    def add(x, w):
        x = re.sub(r"\s+", " ", x).strip(" .,&:-")
        if not _is_name(x):
            return
        k = next((k for k in score if SequenceMatcher(None, k, IM.norm(x)).ratio() > 0.86), IM.norm(x))
        score[k] = score.get(k, 0) + w
        order.setdefault(k, x)
    for t, lines in shown:
        early = 3 if t <= HEAD else 1                       # im Vorspann stehen die, die jeder kennt, im Abspann alle
        lead = any(DIRECTOR.search(y) for y in lines)
        # „Michael Killan RICHARD GRIECO“: links die Rolle, rechts in Großbuchstaben, wer sie spielt
        lines = [m[1] if (m := re.search(r"[a-zß-ÿ]\s+([A-ZÀ-Þ][A-ZÀ-Þ'’.\-]+(?:\s+[A-ZÀ-Þ][A-ZÀ-Þ'’.\-]*){1,3})$", y)) else y for y in lines]
        parts = [z for y in lines for z in re.split(r"\s+(?:and|und|et|y|e|&)\s+|\s*[,;/:]\s*|\s+(?:as|als)\s+.*$", y) if z]
        for a in parts:
            add(a, early * (3 if lead else 1))
        for a, b in zip(lines, lines[1:]):                   # Vor- und Nachname stehen gern untereinander
            if " " not in a and len(b.split()) <= 2 and not NOISE.search(a) and (not _is_name(b) or b[1:2] == "."):
                add(f"{a} {b}", early * (2.5 if lead else 0.8))
    return [order[k] for k in sorted(score, key=lambda k: -score[k])]


def _alike(a, b):
    return SequenceMatcher(None, IM.norm(a), IM.norm(b)).ratio() >= 0.84


def find(names, shown, key, secs=0.0, say=lambda f, t="": None):
    """Filme, in denen mehrere der Namen vorkommen: [(Kandidat, [Namen])], der beste zuerst. Lieber keiner als ein falscher"""
    films, words = {}, " " + IM.norm(" ".join(y for t, ls in shown if t <= HEAD for y in ls)) + " "

    def look(name):
        got = []
        if ff.CANCEL.is_set():
            return got
        for p in [p for p in N._tmdb(key, "/search/person", query=name).get("results") or [] if _alike(p.get("name") or "", name)][:2]:
            c = N._tmdb(key, f"/person/{p['id']}/movie_credits", language="de-DE")
            got.append((p["name"], {m["id"]: m for m in [*(c.get("cast") or []), *(c.get("crew") or [])]}))
        return got
    names = names[:ASK]
    for i in range(0, len(names), 5):                        # die wichtigsten zuerst, meist genügt die erste Runde
        say(0.82 + 0.15 * i / ASK, "Personen werden nachgeschlagen")
        with ThreadPoolExecutor(5) as ex:
            for who, made in (y for x in ex.map(look, names[i:i + 5]) for y in x):
                for k, m in made.items():
                    films.setdefault(k, (m, set()))[1].add(IM.norm(who))
        if ff.CANCEL.is_set():
            raise ff.Cancelled()
        if max((len(n) for _, n in films.values()), default=0) >= 4:         # vier gemeinsame Namen sind kein Zufall mehr
            break

    def titled(m):
        """Steht der Titel im Vorspann? Kurze Wörter kommen überall vor"""
        return any(len(t) >= 6 and f" {t} " in words for t in (IM.norm(m.get("title") or ""), IM.norm(m.get("original_title") or "")))
    rows = sorted(((len(n) + 1.5 * titled(m), titled(m), m, sorted(n)) for m, n in films.values() if len(n) >= 2 or titled(m)), key=lambda x: -x[0])[:6]
    out = []
    for score, seen, m, n in rows:
        mins = (N._tmdb(key, f"/movie/{m['id']}").get("runtime") or 0) if secs else 0
        fits = bool(mins) and min(abs(secs / 60 - mins), abs(secs / 60 * 25 / 23.976 - mins)) <= NEAR
        # Ohne gelesenen Titel zählen erst vier Namen: Drei teilen sich auch zwei Filme derselben Firma aus demselben Jahr
        if len(n) >= 4 or (seen and (len(n) >= 2 or fits)):
            title = m.get("title") or ""
            if not re.search(r"[A-Za-zÀ-ÿ]", title):          # nur in fremder Schrift bekannt: dann der englische Titel
                title = N._tmdb(key, f"/movie/{m['id']}", language="en-US").get("title") or title
            c = N.Candidate("TMDB", title, N._year(m.get("release_date")), "movie", m["id"], {"TMDB": f"movie/{m['id']}"}, f"https://www.themoviedb.org/movie/{m['id']}", {"original": m.get("original_title")})
            out.append((score + fits, c, n))
    return [(c, n) for _, c, n in sorted(out, key=lambda x: -x[0])]


def identify(path, key, say=lambda f, t="": None, lang="en"):
    """dict(hits=[(Kandidat, Namen)], people=[…], lines=[…]) zu einem Film ohne brauchbaren Dateinamen"""
    info = ff.probe(path)
    if not info["video"]:
        raise ValueError("Diese Datei hat kein Bild.")
    shown = text(path, info["duration"], say, lang)
    names = people(shown)
    hits = find(names, shown, key, info["duration"], say) if key and names else []
    return dict(hits=hits, people=names[:12], lines=[" / ".join(ls)[:120] for _, ls in shown if ls][:60])
