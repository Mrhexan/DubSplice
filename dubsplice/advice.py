"""Aus Filmbestand und Verlauf ablesen, was sich lohnt: Filme ohne den gewünschten Ton, lückenhafte Serien, bessere Quellen, veraltete Ergebnisse, stille Dateischäden."""
import json
import os
import re
import subprocess
import time

from . import cache as CA, ff, shelf as SH, stock as SO, store as ST, tidyname as TN, translate as TR
from .season import episode_key

WEAK = 70               # Punkte: darunter gilt eine Folge als schwach
GAP = 20.0              # s im Original, ab denen sich die Suche nach einer zweiten Fassung lohnt
HIDE = ("done", "no")   # erledigt, will ich nicht


# ---------------------------------------------------------------------------- Ausblenden
def hidden():
    """{Kennung: Stand} der ausgeblendeten Filme"""
    with SO._open() as c:
        r = c.execute("select value from meta where key='ausgeblendet'").fetchone()
    return json.loads(r["value"]) if r else {}


def hide(path, state):
    """Film im Bestand ausblenden (done, no) oder wieder zeigen (show). Gilt für den Inhalt, also auch nach dem Umbenennen."""
    if state not in (*HIDE, "show"):
        raise ValueError("Diesen Stand gibt es nicht.")
    with SO._open() as c:
        r = c.execute("select sign from films where path=?", (path,)).fetchone()
        if r is None:
            raise ValueError("Dieser Film ist nicht im Bestand.")
        old = c.execute("select value from meta where key='ausgeblendet'").fetchone()
        d = json.loads(old["value"]) if old else {}
        d.pop(r["sign"], None)
        if state != "show":
            d[r["sign"]] = state
        c.execute("insert or replace into meta values('ausgeblendet', ?)", (json.dumps(d),))


def _once(fs):
    """Derselbe Inhalt an zwei Orten zählt einmal, der erreichbare Ort zuerst"""
    one = {}
    for x in fs:
        if x["dur"] and (x["sign"] not in one or not os.path.exists(one[x["sign"]]["path"])):
            one[x["sign"]] = x
    return list(one.values())


def _stock():
    off = hidden()
    with SO._open() as c:
        return [x for x in _once(SO._films(c)) if x["sign"] not in off]


# ---------------------------------------------------------------------------- Auswertungen
def _key(x):
    return re.sub(r"[^\w]+", " ", x["title"].lower()).strip(), x["year"] or ""


def missing(lang="de"):
    """Filme, zu denen es im ganzen Bestand keine Fassung mit dieser Sprache gibt: [dict(name, path, text)]"""
    fs = [x for x in _stock() if x["langs"] and (x["dur"] or 0) >= SO.SHORT]
    have = {_key(x) for x in fs if lang in x["langs"]}
    titled = {t for t, _ in have}
    matched = set()
    with SO._open() as c:
        by = {x["sign"]: x for x in fs}
        for r in c.execute("select a, b from same where hit >= ?", (SO.SURE,)):
            if r["b"] in by and lang in by[r["b"]]["langs"]:
                matched.add(r["a"])
    out, seen = [], set()
    for x in fs:
        k = _key(x)
        if lang in x["langs"] or x["sign"] in matched or k in have or not k[1] and k[0] in titled or k in seen:
            continue
        seen.add(k)
        out.append(dict(name=SO.name(x), path=x["path"], text=SO.line(x), title=x["title"], year=x["year"], dur=x["dur"], langs=x["langs"]))
    return out


def wishlist(lang="de"):
    """Suchliste als Tabelle (CSV für Excel und Numbers): welche Tonquelle noch fehlt, mit Titel, Jahr, Laufzeit in Minuten und PAL-Laufzeit"""
    import csv
    import io
    f = io.StringIO()
    w = csv.writer(f, delimiter=";")
    w.writerow(["Titel", "Jahr", "Laufzeit (min)", "Laufzeit als PAL-Aufnahme (min)", "Vorhandene Sprachen", "Datei"])
    for x in sorted(missing(lang), key=lambda x: x["title"].lower()):
        w.writerow([x["title"], x["year"] or "", round((x["dur"] or 0) / 60), round((x["dur"] or 0) / 60 * 960 / 1001), ", ".join(TR.lang_name(k) for k in x["langs"] if k in TR.BY_CODE), os.path.basename(x["path"])])
    return "\ufeff" + f.getvalue()


def recuts(least=0.08):
    """Fertige Filme mit viel Originalton, obwohl beide Quellen noch da sind: Dort könnte sich das Bild nach dem Schnitt der Synchronfassung lohnen. [dict(id, name, share)]"""
    out = []
    for e in ST.history():
        if e.get("clip") or not e["there"] or not e["has_project"] or not e.get("dur"):
            continue
        orig = sum(s["b"] - s["a"] for s in e["segs"] if s["src"] == "en") / e["dur"]
        if orig < least:
            continue
        try:
            with open(e["project"], encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError):
            continue
        if os.path.isfile(TN.now(d["job"]["de_path"])) and not d.get("patched"):
            out.append(dict(id=e["id"], name=os.path.basename(e["output"]), share=orig))
    return sorted(out, key=lambda x: -x["share"])


HABITS = (("deutlich dumpfer", "Dumpfen Ton aufhellen"), ("Lautstärke", "Eingefügte Stellen in der Lautstärke angleichen"), ("Aussetzer", "Zweite Fassung dazunehmen"), ("übersteuert", "Übersteuerung mindern"),
          ("Rausch", "Alten Ton auffrischen: Vorsichtig"), ("rumm", "Brummen und Pfeifton entfernen"), ("mitten in einem Satz", "Übergänge in Sprechpausen legen"), ("Tempo", "Schwankt das Tempo?"))


def patterns(least=3):
    """Was sich über alle fertigen Filme wiederholt: [dict(text)], mit der Einstellung, die dagegen hilft"""
    seen, films = {}, [e for e in ST.history() if e.get("diag") and not e.get("clip")]
    for e in films:
        for k in {re.sub(r"\d[\d:.,]*", "…", d["title"]) for d in e["diag"] if d["level"] != 0 and not d["title"].startswith("Der fertige Film bekommt")}:
            seen.setdefault(k, []).append(e)
    out = []
    for k, xs in sorted(seen.items(), key=lambda z: -len(z[1])):
        if len(xs) >= least and len(xs) >= 0.25 * len(films):
            tip = next((t for word, t in HABITS if word in k), None)
            out.append(dict(text=f"{k}: bei {len(xs)} von {len(films)} Filmen." + (f" Dagegen hilft oft: {tip}." if tip else "")))
    return out, len(films)


def _show(path):
    """Name der Serie: Teil des Dateinamens vor der Folge, sonst der Ordner darüber"""
    base = os.path.splitext(os.path.basename(path))[0]
    m = re.search(r"(?i)(s\d{1,2}\W*e\d{1,3}|\b\d{1,2}x\d{2,3}\b|\bfolge\W*\d+|\bepisode\W*\d+|\be\d{2,3}\b)", base)
    head = re.sub(r"[._]+", " ", base[:m.start()] if m else "").strip(" -[(")
    if len(head) < 2:
        d = os.path.dirname(path)
        head = os.path.basename(os.path.dirname(d) if re.search(r"(?i)^(staffel|season|s)\W*\d+$", os.path.basename(d)) else d)
    return head


def series(lang="de"):
    """Übersicht je Staffel: [dict(name, season, have, gaps, silent, weak)] – fehlende Nummern, Folgen ohne die Sprache, schwache Noten"""
    notes = {os.path.normcase(e["output"]): (e.get("grade") or {}).get("total") for e in ST.history()}
    out = {}
    with SO._open() as c:
        fs = SO._films(c)                                # auch kurze Folgen, deren Ton nicht vermessen wurde
    for x in fs:
        k = episode_key(x["path"])
        if not k:
            continue
        name = _show(x["path"])
        s = out.setdefault((name.lower(), k[0]), dict(name=name, season=k[0], eps={}))
        e = s["eps"].setdefault(k[1], dict(langs=set(), grade=None))
        e["langs"] |= set(x["langs"])
        g = notes.get(os.path.normcase(x["path"]))
        if g is not None:
            e["grade"] = max(g, e["grade"] or 0)
    res = []
    for (_, n), s in sorted(out.items()):
        eps = s["eps"]
        if len(eps) < 2:
            continue
        res.append(dict(name=s["name"], season=n, have=len(eps), gaps=[k for k in range(1, max(eps) + 1) if k not in eps], silent=[k for k in sorted(eps) if eps[k]["langs"] and lang not in eps[k]["langs"]],
                        weak=[[k, eps[k]["grade"]] for k in sorted(eps) if eps[k]["grade"] is not None and eps[k]["grade"] < WEAK]))
    return res


def _span(xs):
    """1, 2, 3, 5 -> „1–3, 5“"""
    out = []
    for x in xs:
        if out and x == out[-1][1] + 1:
            out[-1][1] = x
        else:
            out.append([x, x])
    return ", ".join(f"{a}" if a == b else f"{a}–{b}" for a, b in out)


def tell_series(s, lang="de"):
    t = [f"{s['name']}, Staffel {s['season']}: {s['have']} Folgen"]
    if s["gaps"]:
        t.append("es fehlen " + _span(s["gaps"]))
    if s["silent"]:
        t.append(f"ohne {TR.lang_name(lang)}: {_span(s['silent'])}")
    if s["weak"]:
        t.append("wenig Punkte: " + ", ".join(f"Folge {k} ({g} Punkte)" for k, g in s["weak"]))
    return "; ".join(t) + ("." if len(t) > 1 else ", vollständig.")


def _partners(path):
    """Andere Fassungen desselben Films im Bestand, am Ton erkannt: [Film]"""
    with SO._open() as c:
        r = c.execute("select sign from films where path=?", (path,)).fetchone()
        if r is None:
            return []
        me, near = r["sign"], set()
        for q in c.execute("select a, b from same where hit >= ? and (a=? or b=?)", (SO.SURE, me, me)):
            near.add(q["b"] if q["a"] == me else q["a"])
        for q in c.execute(f"select a, b from same where hit >= ? and (a in ({','.join('?' * len(near))}) or b in ({','.join('?' * len(near))}))", (SO.SURE, *near, *near)) if near else []:
            near |= {q["a"], q["b"]}
        return [x for x in _once(SO._films(c)) if x["sign"] in near - {me}]


def second(least=GAP):
    """Fertige Filme mit Lücken im Original, zu denen im Bestand eine weitere Fassung mit der Sprache liegt: [dict(name, id, secs, paths)]"""
    out, off = [], hidden()
    for e in ST.history():
        if e["clip"] or not e["there"]:
            continue
        secs = sum(s["b"] - s["a"] for s in e.get("segs") or [] if s["src"] == "en" and s["a"] > 1 and s["b"] < e["dur"] - 1)
        used = {os.path.normcase(x["path"]) for x in SH.sources(e)} | {os.path.normcase(e["output"])}
        if secs < least or not used:
            continue
        done = {os.path.normcase(x["output"]) for x in ST.history()}
        more = {}
        for x in SH.sources(e):
            for p in _partners(x["path"]):
                if e["adj_lang"] in p["langs"] and os.path.normcase(p["path"]) not in used | done and p["sign"] not in off:
                    more[p["path"]] = SO.line(p)
        if more:
            out.append(dict(id=e["id"], name=os.path.basename(e["output"]), secs=round(secs), paths=[dict(path=p, text=t) for p, t in more.items()]))
    return out


def _built():
    """Wann wurde an dieser Programmfassung zuletzt etwas am Zuordnen geändert?"""
    d = os.path.dirname(__file__)
    try:
        return max(os.path.getmtime(os.path.join(d, n)) for n in ("align.py", "refine.py", "cutlist.py", "control.py", "analysis.py"))
    except OSError:
        return 0.0


def _thrown(e):
    """Sekunden Synchronton, die eine frühere Version wegen einer kleinen Überschneidung weggelassen hat"""
    from . import moretools as MT
    try:
        with open(e["project"], encoding="utf-8") as f:
            return sum(c["b"] - c["a"] for c, _ in MT.thrown(json.load(f))) if e.get("has_project") else 0.0
    except (OSError, ValueError, KeyError, TypeError):
        return 0.0


def again():
    """Fertige Filme, bei denen sich Neurechnen lohnen könnte: schwache oder keine Note, mit einer älteren Programmfassung entstanden, Quellen noch da. [dict(id, name, grade, why)]"""
    built, out = _built(), []
    for e in ST.history():
        g = (e.get("grade") or {}).get("total")
        if e["clip"] or not e["there"]:
            continue
        s = SH.sources(e)
        if not s or not all(os.path.exists(x["path"]) for x in s):
            continue
        lost = _thrown(e)
        if lost >= 1:
            out.append(dict(id=e["id"], name=os.path.basename(e["output"]), grade=-lost, why=f"Vielleicht fehlen etwa {lost:.0f} s Synchronton. Das Werkzeug „Fertige Filme nachprüfen“ prüft es an den Quellen und setzt ihn ohne neue Analyse wieder ein"))
            continue
        if e["time"] >= built or g is not None and g >= 80:
            continue
        out.append(dict(id=e["id"], name=os.path.basename(e["output"]), grade=g, why=(f"{g} Punkte" if g is not None else "noch nie benotet") + f", gerechnet am {time.strftime('%d.%m.%Y', time.localtime(e['time']))}"))
    return sorted(out, key=lambda x: (x["grade"] is None, x["grade"]))


# ---------------------------------------------------------------------------- Hinweise vor dem Start
def better(job):
    """Liegt im Bestand eine bessere Quelle? Sätze: längere Referenz, andere Fassung mit derselben Sprache."""
    out = []
    en, de = os.path.abspath(job.en_path), os.path.abspath(job.de_path)
    dur = ff.probe(en)["duration"]
    longer = [p for p in _partners(en) if job.ref_lang in p["langs"] and (p["dur"] or 0) > dur + SO.LONGER and os.path.exists(p["path"])]
    if longer:
        p = max(longer, key=lambda x: x["dur"])
        out.append(f"Die Referenz ist vielleicht gekürzt: Im Filmbestand liegt eine {ff.fmt_time(p['dur'] - dur, ms=False)} längere Fassung, {p['path']}.")
    other = [p for p in _partners(de) if job.adj_lang in p["langs"] and p["path"] not in (en, de) and os.path.isfile(p["path"]) and not (p["note"] or "").startswith(SO.DAMAGED)]
    if other:
        from . import quality as QL
        lang = TR.lang_name(job.adj_lang)
        try:
            mine = QL.judge(QL.measure(de, job.de_track))["points"]
            best = max(((QL.judge(QL.measure(p["path"], next((k for k, a in enumerate(p["audio"]) if a["lang"] == job.adj_lang), 0)))["points"], p["path"]) for p in other[:3]), default=(0, ""))
        except (RuntimeError, ValueError, OSError, KeyError):
            return out
        if best[0] >= mine + 8:
            out.append(f"Im Filmbestand klingt eine andere Fassung mit Ton in {lang} besser ({best[0]} statt {mine} Punkte): {best[1]}.")
    return out


# ---------------------------------------------------------------------------- Dateischäden
def spot_check(n=3, say=lambda f, t="": None):
    """Die n am längsten nicht geprüften Filme aus dem Verlauf stichprobenartig lesen. Rückgabe: [dict(path, bad)], bad = Satz oder ''"""
    with SO._open() as c:
        r = c.execute("select value from meta where key='stichprobe'").fetchone()
    seen = json.loads(r["value"]) if r else {}
    todo = sorted({e["output"] for e in ST.history() if e["there"] and not e["clip"]}, key=lambda p: (seen.get(p) or {}).get("time", 0))[:max(1, n)]
    out = []
    for k, p in enumerate(todo):
        say(k / len(todo), os.path.basename(p))
        old, bad = seen.get(p) or {}, ""
        s = os.stat(p)
        sign = CA.sign(p)
        if old.get("sign") and old["sign"] != sign and (old["size"], old["mtime"]) == (s.st_size, int(s.st_mtime)):
            bad = "Der Inhalt hat sich verändert, obwohl niemand die Datei geschrieben hat. Das deutet auf einen Fehler des Laufwerks."
        try:
            dur = ff.probe(p)["duration"]
        except (RuntimeError, ValueError, KeyError):
            dur, bad = 0, "Die Datei lässt sich nicht mehr lesen."
        for t in [dur * x for x in (0.02, 0.3, 0.6, 0.93)] if dur else []:
            if ff.CANCEL.is_set():
                raise ff.Cancelled()
            q = subprocess.run([ff.FFMPEG, "-v", "error", "-nostdin", "-ss", f"{t:.1f}", "-i", p, "-t", "8", "-map", "0:v:0?", "-map", "0:a", "-f", "null", "-"], capture_output=True, text=True, errors="replace", **ff._POPEN_KW)
            wrong = [x for x in q.stderr.splitlines() if x.strip() and "non monotonically" not in x and "Last message repeated" not in x]
            if (q.returncode or len(wrong) >= 5) and not bad:
                bad = f"Bei {ff.fmt_time(t, ms=False)} treten Lesefehler auf."
        seen[p] = dict(time=time.time(), sign=sign, size=s.st_size, mtime=int(s.st_mtime))
        out.append(dict(path=p, bad=bad))
    with SO._open() as c:
        c.execute("insert or replace into meta values('stichprobe', ?)", (json.dumps(seen),))
    say(1.0, "Fertig")
    return out


def lines(kind, lang="de", say=lambda f, t="": None):
    """Eine Auswertung als Liste: [dict(text, path?, id?)]"""
    if kind == "missing":
        return [dict(text=x["text"], path=x["path"]) for x in missing(lang)] or [dict(text=f"Zu jedem Film gibt es Ton in {TR.lang_name(lang)}.")]
    if kind == "series":
        return [dict(text=tell_series(s, lang)) for s in series(lang)] or [dict(text="Im Bestand sind keine Serien. Folgen werden an Namen wie S01E02 oder 1x02 erkannt.")]
    if kind == "sagas":
        from . import filmcard as FC, webapp as WA
        key, _, auto = WA._film_ask()
        if not key or not auto:
            return [dict(text="Dafür braucht es den TMDB-Schlüssel und „Filmdaten nachschlagen“ in den Einstellungen.")]
        fs = [dict(output=x["path"], dur=x["dur"]) for x in _stock() if (x["dur"] or 0) >= SO.SHORT]
        return [dict(text=FC.tell_series(x)) for x in FC.series(fs, key, say)] or [dict(text="Im Bestand fehlt zu keiner Filmreihe ein Teil.")]
    if kind == "recut":
        return [dict(text=f"{x['name']}: {x['share'] * 100:.0f} % laufen im Original. Unter „Aufträge“, „Verbessern“ sagt „Synchronton ohne Lücke“, ob es besser geht.", id=x["id"]) for x in recuts()] or [dict(text="Kein fertiger Film hat viel Originalton, bei dem beide Quellen noch da sind.")]
    if kind == "patterns":
        got, n = patterns()
        return got or [dict(text=f"Noch kein Muster zu erkennen ({n} Filme mit Befunden). Gemeldet wird, was sich bei mindestens drei Filmen wiederholt.")]
    if kind == "second":
        return [dict(text=f"{x['name']}: {x['secs']} s laufen im Original. Vielleicht füllt sie: " + "; ".join(f"{p['path']} ({p['text']})" for p in x["paths"]), id=x["id"]) for x in second()] or [dict(text="Zu keinem Film mit Lücken liegt eine weitere Fassung im Bestand.")]
    if kind == "again":
        return [dict(text=f"{x['name']}: {x['why']}", id=x["id"]) for x in again()] or [dict(text="Kein Film fällt auf: Alle sind gut benotet oder mit dieser Programmfassung gerechnet.")]
    if kind == "check":
        return [dict(text=f"{os.path.basename(x['path'])}: {x['bad'] or 'in Ordnung'}", path=x["path"]) for x in spot_check(3, say)] or [dict(text="Es gibt noch keine fertigen Filme zu prüfen.")]
    raise ValueError("Diese Auswertung gibt es nicht.")
