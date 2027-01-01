"""Werkzeuge über mehrere Filme: fertige Filme nach einer Verbesserung nachprüfen, Kürzel im Dateinamen auflösen, aus eigenen Dubs lernen."""
import json
import os
import re
import subprocess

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


def thrown(d):
    """Synchronton, den frühere Versionen wegen einer kleinen Überschneidung durch das Original ersetzt haben: [(Prüfpunkt, Stücke der Fassung)]. Was jemand
    selbst so entschieden oder schon geändert hat, bleibt"""
    said, out = {a[0] for a in d.get("answers") or []}, []
    for c in d.get("checks") or []:
        m = re.search(r"\(([\d.]+) s\)", c.get("detail") or "")
        if c.get("kind") != "dup" or c.get("default") != "en" or c.get("choice") != "en" or f"c{c.get('id')}" in said or "weit entfernt" in c["detail"] or "Geräusche" in c["detail"] or not m or float(m[1]) >= 0.5 * (c["b"] - c["a"]):
            continue
        inside = lambda s: max(0.0, min(s["b"], c["b"]) - max(s["a"], c["a"]))
        if sum(inside(s) for s in d["segs"] if s["src"] == "en") < 0.5 * (c["b"] - c["a"]):
            continue
        parts = [dict(src="de", a=max(s["a"], c["a"]), b=min(s["b"], c["b"]), d=s["d"], gain=0.0, xf=0.02) for s in d.get("base") or [] if s["src"] == "de" and inside(s) > 0.3]
        if parts:
            out.append((c, parts))
    return out


def proven(d):
    """Dasselbe, aber nur, was die Geräusche der beiden Quellen bestätigen, wie bei einer neuen Analyse. Liegt ein Stück nach ihnen beim Versatz eines Nachbarn, wird
    es dorthin gerückt. OSError, wenn eine Quelle fehlt"""
    from . import checks as CK, tidyname as TN
    job, out, r = d["job"], [], float(d["ratio"][0]) / float(d["ratio"][1])
    en, de = TN.now(job["en_path"]), TN.now(job["de_path"])
    for p in (en, de):
        if not os.path.isfile(p):
            raise FileNotFoundError(TN.gone(p))

    def cut(path, rel, a, n, stretch):
        """n Sekunden ab a, in der Zeit der Referenz, 8 kHz"""
        x = subprocess.run([ff.FFMPEG, "-v", "error", "-nostdin", "-ss", f"{max(0.0, a / stretch):.4f}", "-t", f"{n / stretch:.4f}", "-i", path, "-map", f"0:a:{rel}", "-ac", "1", "-af", "aresample=48000,lowpass=f=3600", "-f", "f32le", "pipe:1"], capture_output=True, check=False, **ff._POPEN_KW).stdout
        y = np.concatenate([np.zeros(int(max(0.0, -a / stretch) * 48000), np.float32), np.frombuffer(x, np.float32)])
        t = np.arange(int(n * 8000)) * 6 / stretch
        return np.interp(t, np.arange(len(y)), y, right=0.0).astype(np.float32) if len(y) else np.zeros(int(n * 8000), np.float32)
    for c, parts in thrown(d):
        good = []
        for p in parts:
            n = p["b"] - p["a"]
            pair = cut(en, job.get("en_track") or 0, p["a"], n, 1.0), cut(de, job.get("de_track") or 0, p["a"] + p["d"], n, r)
            near = [s["d"] for s in d["segs"] if s["src"] == "de" and (abs(s["b"] - c["a"]) < 1 or abs(s["a"] - c["b"]) < 1)]
            hits, times = CK.clear_hits(pair, 0.0, n, 0.0, when=True)
            say = CK.verdict(hits, p["d"], near, n)
            if say == "ok":                         # nur die Teile, für die es Belege gibt
                at = p["a"]
                for u, v in [*CK.unproven(hits, times, 0.0, n), (n, n)]:
                    if p["a"] + u - at > 0.3:
                        good.append(dict(p, a=at, b=p["a"] + u))
                    at = p["a"] + v
            elif say != "no":
                good.append(dict(p, d=say))
        if good:
            out.append((c, good))
    return out


def restore(d, found=None):
    """Diesen Ton wieder einsetzen. Was dabei am Rand doppelt liefe, bleibt beim Original. -> Sekunden"""
    total = 0.0
    for _, parts in thrown(d) if found is None else found:
        for p in parts:
            for s in d["segs"]:                     # derselbe Ton in einem anderen Stück: dort beginnt oder endet dieses später oder früher
                if s["src"] != "de" or s["b"] - s["a"] < 0.05:
                    continue
                lo, hi = max(s["a"] + s["d"], p["a"] + p["d"]), min(s["b"] + s["d"], p["b"] + p["d"])
                if hi - lo > 0.05 and hi - lo < 0.5 * (p["b"] - p["a"]):
                    if lo - (p["a"] + p["d"]) < (p["b"] + p["d"]) - hi:
                        p["a"] = hi - p["d"]
                    else:
                        p["b"] = lo - p["d"]
            if p["b"] - p["a"] < 0.3:
                continue
            new = []
            for s in d["segs"]:
                if s["src"] != "en" or s["b"] <= p["a"] or s["a"] >= p["b"]:
                    new.append(s)
                    continue
                a, b = max(s["a"], p["a"]), min(s["b"], p["b"])
                if a - s["a"] > 0.05:
                    new.append(dict(s, b=a))
                else:
                    a = s["a"]
                rest = s["b"] - b > 0.05
                b = b if rest else s["b"]
                new.append(dict(p, a=a, b=b))
                total += b - a
                if rest:
                    new.append(dict(s, a=b))
            d["segs"] = new
    return total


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
            try:
                back = proven(d) if thrown(d) else []
            except FileNotFoundError as e:
                rows.append((1, f"{os.path.basename(film)}: Hier fehlt vielleicht Synchronton. {e}"))
                back = []
            lost = sum(p["b"] - p["a"] for _, ps in back for p in ps)
        except (OSError, ValueError, KeyError, RuntimeError, TypeError):
            continue
        if not hits and not lost:
            continue
        if lost:
            rows.append((1000 + lost, f"{os.path.basename(film)}: etwa {lost:.0f} s Synchronton wurden zu Unrecht durch das Original ersetzt"))
        if hits:
            rows.append((len(hits), f"{os.path.basename(film)}: {'eine eingesetzte Stelle ist' if len(hits) == 1 else str(len(hits)) + ' eingesetzte Stellen sind bis zu'} {max(o - n for _, o, n in hits):.0f} dB lauter als ähnliche Szenen, zum Beispiel bei {ff.fmt_time(d['segs'][hits[0][0]]['a'], ms=False)}"))
        if q.get("fix"):
            for i, _, new in hits:
                d["segs"][i].update(gain=new, gain_manual=True)
            restore(d, back)
            base = os.path.basename(PF.stem(p)) + " neu"
            if os.path.exists(os.path.join(os.path.dirname(p), base + ".mkv")):
                rows.append((0, f"{base}.mkv gibt es schon"))
                continue
            try:
                outs.append(_again(p, d, base, lambda x, k=k: say((k + x["overall"]) / len(found), x.get("step") or "")))
            except (RuntimeError, ValueError, OSError, FileNotFoundError) as e:
                rows.append((0, f"{os.path.basename(film)}: {str(e).splitlines()[0][:160]}"))
    rows.sort(key=lambda x: -x[0])
    n = len({t.split(".mkv: ")[0] for x, t in rows if x})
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


EQUAL = " - gleich laut"
APART = 4               # dB: so viel muss es sein, damit es beim Umschalten stört


def level(project, say=lambda f, t="": None):
    """Die neue Spur so laut wie den Originalton machen: aus den Quellen neu geschrieben, ohne neue Analyse und ohne den Ton ein zweites Mal zu kodieren. -> dict(out, was, now) in dB gegen das Original"""
    with open(project, encoding="utf-8") as f:
        d = json.load(f)
    film = PF.stem(project) + ".mkv"
    for p in (film, d["job"]["en_path"], d["job"]["de_path"]):
        if not os.path.isfile(p):
            raise ValueError(f"{os.path.basename(p)} liegt nicht mehr an seinem Platz. Zum Angleichen braucht es den Film und beide Quellen.")
    name = os.path.basename(PF.stem(project)) + EQUAL
    if os.path.exists(os.path.join(os.path.dirname(film), name + ".mkv")):
        raise ValueError(f"„{name}.mkv“ gibt es schon.")
    d["job"].update(boost="ref", keep_better=False)
    out = _again(project, d, name, lambda x: say(0.9 * x["overall"], x.get("step") or ""))
    say(0.92, "Lautstärke wird nachgemessen")
    return dict(out=out, was=_apart(film), now=_apart(out))


def _apart(film):
    """Um so viel dB ist die erste Tonspur lauter als die zweite, oder None"""
    def one(k):
        r = ff.run([ff.FFMPEG, "-hide_banner", "-nostdin", "-i", film, "-map", f"0:a:{k}", "-vn", "-af", "ebur128=framelog=quiet", "-f", "null", "-"], check=False).stderr
        x = re.findall(r"I:\s+(-?[\d.]+) LUFS", r)
        return float(x[-1]) if x else None
    if len(ff.probe(film)["audio"]) < 2:
        return None
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(2) as ex:
        a, b = ex.map(one, (0, 1))
    return None if a is None or b is None else round(a - b, 1)


def told_level(r):
    if r["was"] is None or r["now"] is None:
        return "Die neue Spur ist an den Originalton angeglichen."
    say = lambda x: f"{abs(x):.0f} dB {'lauter' if x > 0 else 'leiser'}" if abs(x) >= 1 else "gleich laut"
    return f"Gegenüber dem Original war die neue Spur {say(r['was'])}, jetzt ist sie {say(r['now'])}." + (" Mehr ging nicht, sonst hätte sie übersteuert." if r["now"] < -2 else "")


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


# ---------------------------------------------------------------------------- Aus Antworten lernen
def answers(projects):
    """Welche Meldungen und Vorschläge haben Menschen übernommen, welche geändert? -> (Projekte mit Antworten, [dict(name, kept, changed, where)]), das Auffälligste zuerst.
    Bei Prüfpunkten zählt der Vorschlag mit: „Auf Original gestellt“ und „So gelassen“ sind zweierlei"""
    all_, n, seen = {}, 0, set()
    for p in projects:
        try:
            with open(p, encoding="utf-8") as f:
                d = json.load(f)
            said = {a[0]: a[1] for a in d.get("answers") or []}
            key = json.dumps([sorted(said), len(d["segs"])])
            if not said or key in seen:
                continue
            seen.add(key)
            rows = []
            for c in d.get("checks") or []:
                if f"c{c['id']}" in said:
                    what = next((o["label"] for o in c.get("opts") or [] if o["key"] == c["default"]), c["default"])
                    rows.append((f"{c['title']}, Vorschlag: {what}", c["choice"] == c["default"], c["a"]))
            for k, a in said.items():
                if a.get("kind") != "check":
                    rows.append((re.sub(r"\d+([.,]\d+)?", "…", a["title"]).strip(), a.get("kind") == "ok", a["t"]))
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
        n += 1
        for name, kept, t in rows:
            x = all_.setdefault(name, dict(name=name, kept=0, changed=0, where=[]))
            x["kept" if kept else "changed"] += 1
            if not kept:
                x["where"].append((os.path.basename(PF.stem(p)), float(t)))
    share = lambda x: x["changed"] / (x["kept"] + x["changed"])
    return n, sorted(all_.values(), key=lambda x: (-(share(x) >= 0.5 and x["changed"] >= 2), -x["changed"], -x["kept"]))


def lessons(path, q, say):
    """Projekte eines Ordners: Wo lag DubSplice nach den Antworten falsch, und wo fragt es umsonst?"""
    found = [path] if os.path.isfile(path) else [os.path.join(d, n) for d, _, names in os.walk(path) for n in sorted(names) if n.lower().endswith(".json")]
    n, rows = answers(found)
    if not n:
        return dict(text="In diesem Ordner liegt kein Projekt, in dem jemand Fragen beantwortet hat.")
    lines = []
    for x in rows:
        total = x["kept"] + x["changed"]
        sign = "Vorschlag meist falsch" if x["changed"] >= 2 and x["changed"] >= total / 2 else "Frage vermutlich unnötig" if total >= 10 and not x["changed"] else ""
        lines.append(f"{x['name']}: {x['kept']} Mal so gelassen, {x['changed']} Mal geändert" + (f". {sign}" if sign else ""))
        lines += [f"    geändert bei {ff.fmt_time(t, ms=False)} in {name}" for name, t in x["where"][:5]]
    bad = sum("Vorschlag meist falsch" in t for t in lines)
    return dict(text=f"{n} Projekte mit Antworten ausgewertet. " + (f"Bei {bad} Meldungen lag der Vorschlag meist falsch." if bad else "Kein Vorschlag lag auffällig oft falsch."), lines=lines)


F = FT.F
TOOLS = dict(
    lessons=dict(name="Antworten auswerten", group="Mehrere auf einmal", text="Liest Projekte eines Ordners, auch eingeschickte, und zeigt, welche Vorschläge in der Kontrolle übernommen und welche geändert wurden. So fallen falsche Vorschläge und unnötige Fragen auf.", run=lessons, go="Auswerten", folder=True, fields=[]),
    review=dict(name="Fertige Filme nachprüfen", group="Mehrere auf einmal", text="Prüft Filme früherer Versionen mit den heutigen Regeln und nennt, wo sich ein neuer Lauf lohnt. Zurzeit geht es um Originalstellen, die zu laut eingesetzt wurden, und um Synchronton, den eine frühere Version zu Unrecht weggelassen hat.", run=review, go="Nachprüfen", folder=True,
                fields=[F("fix", "Gleich daneben neu schreiben, ohne neue Analyse", "flag")]),
    cryptic=dict(name="Unklare Namen auflösen", group="Mehrere auf einmal", text="Heißt eine Datei nur „Di89Wo“ oder „aufnahme3“? DubSplice liest den Titel im Vorspann und vergleicht die Laufzeit. Alles bleibt auf deinem Rechner.", run=cryptic, go="Vorspann lesen", folder=True,
                 fields=[F("do", "Gleich umbenennen und in Ordner je Film legen", "flag")]),
)
FT.TOOLS.update(TOOLS)
