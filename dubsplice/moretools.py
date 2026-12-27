"""Werkzeuge über mehrere Filme: fertige Filme nach einer Verbesserung nachprüfen, Kürzel im Dateinamen auflösen, aus eigenen Dubs lernen."""
import json
import os
import re

import numpy as np

from . import cleanup as CU, ff, filetools as FT, projectfile as PF, store as ST

SR = 4000


# ---------------------------------------------------------------------------- Fertige Filme nachprüfen
def loud(film, segs):
    """Eingesetzte Originalstellen, die nach heutigem Stand zu laut sind: [(Nummer, bisher, besser)]. Dieselbe Regel wie checks.loud_guard, gemessen am fertigen Film"""
    if len(ff.probe(film)["audio"]) < 2 or not any(s["src"] == "en" and s["b"] - s["a"] >= 2 for s in segs):
        return []

    def power(k):
        x = ff.read_all_mono(film, k, SR)
        return (x[:len(x) // SR * SR].reshape(-1, SR) ** 2).mean(1)
    N, O = power(0), power(1)
    m = min(len(N), len(O))
    db = lambda p: 10 * np.log10(p + 1e-12)
    N, O = N[:m], O[:m]
    lo, ln, de = db(O), db(N), np.zeros(m, bool)
    for s in segs:
        if s["src"] == "de":
            de[int(np.ceil(s["a"])):int(s["b"])] = True
    # Wurde der fertige Film als Ganzes leiser oder lauter gestellt, gilt das für alle Stücke
    whole = [float(np.median((ln - lo)[int(np.ceil(s["a"])):int(s["b"])])) - s.get("gain", 0.0) for s in segs if s["src"] == "en" and s["b"] - s["a"] >= 3 and s["b"] < m and db(O[int(np.ceil(s["a"])):int(s["b"])].mean()) > -50]
    ln = ln - (float(np.median(whole)) if whole else 0.0)
    ok, out = de & (lo > -60) & (ln > -60), []
    for i, s in enumerate(segs):
        a, b = int(np.ceil(s["a"])), int(s["b"])
        if s["src"] != "en" or s.get("alt") or s.get("gain_manual") or b - a < 2 or b > m:
            continue
        here, old, t = db(O[a:b].mean()), s.get("gain", 0.0), np.arange(m)
        like, near = ok & (t > a - 600) & (t < b + 600) & (np.abs(lo - here) < 3), de & (t >= a - 60) & (t < b + 60)
        if like.sum() < 20 or near.sum() < 15:
            continue
        ref, around = float(np.median((ln - lo)[like])), float(db((10 ** (ln[near] / 10)).mean()))
        if here + old - around > 2 and old - ref > 3:
            new = min(old, max(ref, around - here - 3))
            if old - new > 1:
                out.append((i, old, new))
    return out


def review(path, q, say):
    """Projekte neben fertigen Filmen durchsehen. fix: Pegel im Projekt berichtigen und den Film daneben neu schreiben, ohne neue Analyse"""
    found = [os.path.join(d, n) for d, dirs, names in os.walk(path) if not dirs.sort() for n in sorted(names) if PF.is_project(n) and os.path.isfile(os.path.join(d, PF.stem(n) + ".mkv"))]
    rows, outs = [], []
    for k, p in enumerate(found):
        if ff.CANCEL.is_set():
            raise ff.Cancelled()
        film = PF.stem(p) + ".mkv"
        say(k / max(1, len(found)), os.path.basename(film))
        try:
            with open(p, encoding="utf-8") as f:
                d = json.load(f)
            hits = loud(film, d["segs"])
        except (OSError, ValueError, KeyError, RuntimeError, TypeError):
            continue
        if not hits:
            continue
        rows.append((len(hits), f"{os.path.basename(film)}: {'eine eingesetzte Stelle ist' if len(hits) == 1 else str(len(hits)) + ' eingesetzte Stellen sind bis zu'} {max(o - n for _, o, n in hits):.0f} dB lauter als ähnliche Szenen, zum Beispiel bei {ff.fmt_time(d['segs'][hits[0][0]]['a'], ms=False)}"))
        if q.get("fix"):
            for i, _, new in hits:
                d["segs"][i].update(gain=new, gain_manual=True)
            base = os.path.basename(PF.stem(p)) + " neu"
            if os.path.exists(os.path.join(os.path.dirname(p), base + ".mkv")):
                rows.append((0, f"{base}.mkv gibt es schon"))
                continue
            try:
                outs.append(_again(p, d, base, lambda x, k=k: say((k + x["overall"]) / len(found), x.get("step") or "")))
            except (RuntimeError, ValueError, OSError, FileNotFoundError) as e:
                rows.append((0, f"{os.path.basename(film)}: {str(e).splitlines()[0][:160]}"))
    rows.sort(key=lambda x: -x[0])
    n = sum(1 for x, _ in rows if x)
    text = f"{len(found)} fertige Filme angesehen. " + (f"Bei {n} lohnt sich ein neuer Lauf." if n else "Kein neuer Lauf nötig.")
    return dict(text=text, out=outs[0] if outs else None, outs=outs, lines=[t for _, t in rows])


def _again(project, data, name, progress):
    """Film mit geändertem Projekt neu schreiben: Die Analyse wird übernommen, deshalb dauert es nur wenige Minuten"""
    from .pipeline import run_job
    new = os.path.join(os.path.dirname(project), name + ".vorlage" + PF.END)
    with open(new, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    try:
        out = run_job(ST.job_from(data["job"], project_file=new, review=False, out_name=name, out_dir=os.path.dirname(project)), lambda t: None, progress)["output"]
        own = os.path.join(os.path.dirname(project), name + PF.END)
        if not os.path.exists(own):             # auch der neue Film soll sich später wieder ändern lassen
            os.replace(new, own)
        return out
    finally:
        if os.path.exists(new):
            os.remove(new)


# ---------------------------------------------------------------------------- Kürzel auflösen
def by_title(shown, secs, year=None):
    """Film am gelesenen Titel und an der Laufzeit finden, mit den IMDb-Listen auf diesem Rechner: Treffer oder None. year: Jahr aus dem Kürzel. Fast jedes Wort ist
    irgendwo ein Filmtitel, deshalb muss es auf zwei Jahre passen"""
    from . import credits as CR, imdb as IM
    best = {}
    for t, lines in shown:
        if t > CR.HEAD or len(lines) > 4:       # ein Titel steht im Vorspann fast allein auf dem Bild
            continue
        for x in {*lines, " ".join(lines), *(f"{a} {b}" for a, b in zip(lines, lines[1:]))}:
            x = re.sub(r"\s+", " ", x).strip()
            if len(IM.norm(x)) < 4 or CR.NOISE.fullmatch(x.strip()):
                continue
            r = IM.lookup(x, year or "", secs)
            if r and not (year and abs((r["year"] or 0) - year) > 2) and r.get("mins") and min(abs(secs / 60 - r["mins"]), abs(secs / 60 * 25 / 23.976 - r["mins"])) <= 4 and IM.norm(x) in (IM.norm(r["title"]), IM.norm(r.get("de") or ""), IM.norm(r.get("orig") or "")):
                n = len(IM.norm(x)) * len(IM.norm(x)) / max(1, len(IM.norm(" ".join(lines)))) - (2 if CR._is_name(x.title()) else 0)          # je mehr sonst noch dasteht, desto eher ist es ein Name
                if r["id"] not in best or best[r["id"]][0] < n:
                    best[r["id"]] = (n, r, x)
    rows = sorted(best.values(), key=lambda v: -v[0])
    return rows[0][1:] if rows and rows[0][0] >= 4 and (len(rows) == 1 or rows[0][0] > rows[1][0]) else None


def cryptic(path, q, say):
    """Filme, deren Name nichts verrät, am Vorspann erkennen. Alles bleibt auf diesem Rechner. do: umbenennen und je Film einen Ordner anlegen"""
    from . import credits as CR, imdb as IM, namesearch as N, ocr, tidyname as TN, titles as TT
    if not ocr.engine():
        raise FT.ToolError("Auf diesem Rechner gibt es keine Texterkennung. Installiere tesseract mit der passenden Sprache, dann klappt es.")
    if not IM.ready():
        raise FT.ToolError("Dafür braucht DubSplice die Filmliste von IMDb. Sie lässt sich unter „Einstellungen“ laden.")
    films = [p for p in CU._walk(path, lambda f, t="": None)[0] if N.code_name(p) or not (TT.guess(p).get("year") or TT.offline(p))]
    lines, outs, n = [], [], 0
    for k, p in enumerate(films):
        if ff.CANCEL.is_set():
            raise ff.Cancelled()
        name = os.path.basename(p)
        try:
            secs = ff.probe(p)["duration"]
            code = N.code_name(p)
            rows = IM.by_code(*code, secs) if code else []
            two = re.findall(r"(?<!\d)([3-9]\d|[01]\d)(?!\d)", os.path.splitext(name)[0])        # „To89anz“: kein sauberes Kürzel, aber ein Jahr
            year = code[1] if code else (int(two[0]) + (1900 if int(two[0]) >= 30 else 2000)) if len(two) == 1 else None
            same = len({r["id"] for r in rows}) == 1 and rows[0]["year"] == year
            hit = (rows[0], None) if same else by_title(CR.text(p, secs, lambda f, t="", k=k: say((k + f) / len(films), name)), secs, year)
        except (RuntimeError, ValueError, OSError):
            continue
        if not hit:
            lines.append(f"{name}: nicht erkannt")
            continue
        r, seen = hit
        title = f"{r.get('de') or r['title']} ({r['year']})"
        n += 1
        lines.append(f"{name}: {title}, " + (f"im Vorspann steht „{seen}“" if seen else "Kürzel, Jahr und Laufzeit passen nur zu diesem Film") + ("" if year else ". Ohne Jahr im Namen ist das unsicher, umbenannt wird er nicht von selbst"))
        if q.get("do") and year:
            try:
                new = TN.rename(p, re.sub(r'[\\/:*?"<>|]', " ", title).strip() + os.path.splitext(p)[1], (), dict(id=r["id"], title=r["title"], year=r["year"]))
                outs.append(new)
            except (ValueError, OSError) as e:
                lines.append(f"  {str(e).splitlines()[0][:160]}")
    if outs:
        CU.sort_do(path, [x for x in CU.sort_plan(path) if x["path"] in outs])
    text = "Hier liegt kein Film mit einem unklaren Namen." if not films else f"{len(films)} Filme ohne klaren Namen, {n} davon erkannt." + (" Umbenannt und in Ordner gelegt. Zurücknehmen lässt sich das unter „Dateinamen“." if outs else "")
    return dict(text=text, out=None, lines=lines)


# ---------------------------------------------------------------------------- Aus eigenen Dubs lernen
LEARN = "eigene_dubs.json"


def _kind(why):
    """Art einer Abweichung: der Satz ohne Zahlen und Zeiten"""
    return re.sub(r"\s+", " ", re.sub(r"[-+−]?\d+(?:[.,:]\d+)*", "…", str(why))).strip()[:160]


def learn(names, rows, dur):
    """Einen Vergleich „Eigener Dub gegen Vorschlag“ merken: nur Arten der Abweichung und Längen, keine Namen"""
    import hashlib
    key = hashlib.sha256("|".join(names).encode()).hexdigest()[:16]
    kinds = {}
    for s in rows:
        x = kinds.setdefault(_kind(s["why"]), [0, 0.0])
        x[0] += 1
        x[1] += float(s["b"] - s["a"])
    ST._write(LEARN, [e for e in ST._read(LEARN) if e.get("id") != key] + [dict(id=key, dur=float(dur), kinds=kinds)])


def habits():
    """Was kehrt über mehrere eigene Dubs wieder? Sätze, das Häufigste zuerst. Leer, solange es weniger als zwei sind"""
    es = [e for e in ST._read(LEARN) if isinstance(e, dict) and e.get("kinds")]
    if len(es) < 2:
        return []
    all_ = {}
    for e in es:
        for k, (n, secs) in e["kinds"].items():
            x = all_.setdefault(k, [0, 0, 0.0])
            x[0] += 1
            x[1] += n
            x[2] += secs
    rows = sorted(((f, n, s, k) for k, (f, n, s) in all_.items() if f >= max(2, len(es) / 2)), reverse=True)
    return [f"In {f} von {len(es)} deiner Dubs, zusammen {n} Mal ({s:.0f} s): {k}" for f, n, s, k in rows[:8]]


F = FT.F
TOOLS = dict(
    review=dict(name="Fertige Filme nachprüfen", group="Mehrere auf einmal", text="Prüft Filme früherer Versionen mit den heutigen Regeln und nennt, wo sich ein neuer Lauf lohnt. Zurzeit geht es um Originalstellen, die zu laut eingesetzt wurden.", run=review, go="Nachprüfen", folder=True,
                fields=[F("fix", "Gleich daneben neu schreiben, ohne neue Analyse", "flag")]),
    cryptic=dict(name="Unklare Namen auflösen", group="Mehrere auf einmal", text="Heißt eine Datei nur „Di89Wo“ oder „aufnahme3“? DubSplice liest den Titel im Vorspann und vergleicht die Laufzeit. Alles bleibt auf deinem Rechner.", run=cryptic, go="Vorspann lesen", folder=True,
                 fields=[F("do", "Gleich umbenennen und in Ordner je Film legen", "flag")]),
)
FT.TOOLS.update(TOOLS)
