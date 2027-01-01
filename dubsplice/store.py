"""Was über das Programmende hinaus erhalten bleibt: wartende Aufträge und der Verlauf fertiger Filme.

Beides liegt als JSON im Einstellungsordner, nur für den eigenen Benutzer lesbar. Fenster und Browser haben je eine eigene
Warteschlange (sonst würde ein Auftrag doppelt laufen), der Verlauf ist gemeinsam."""
import dataclasses
import hashlib
import json
import os
import secrets
import time

from . import branding as B, cutout as CO, ff, library as LI, output as O, projectfile as PF
from .jobs import Job
from .season import episode_key
from .version import VERSION

MAX_HISTORY = 300


def _path(name):
    return os.path.join(B.data_dir(), name)


def _read(name):
    try:
        with open(_path(name), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, list) else []
    except (OSError, ValueError):
        return []


def _write(name, data):
    p = _path(name)
    try:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        tmp = f"{p}.{os.getpid()}.neu"
        with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, default=float)
        os.replace(tmp, p)
    except OSError as e:                    # Merken ist Zugabe: deshalb darf kein Auftrag scheitern
        ff.dbg(f"[Merken] {name} nicht geschrieben: {e}")


def job_from(d, **more):
    """Auftrag aus gespeicherten Angaben. Unbekanntes aus anderen Programmversionen entfällt."""
    kw = {}
    for f in dataclasses.fields(Job):
        if f.name in d:
            v = d[f.name]
            kw[f.name] = tuple(tuple(x) if isinstance(x, list) else x for x in v) if isinstance(f.default, tuple) and isinstance(v, list) else v
    if kw.get("deepl_key") == "***":            # so stand der Schlüssel bis 3.8.3 in Projekten: ein Platzhalter, der sonst als Schlüssel zu DeepL ginge
        kw["deepl_key"] = ""
    from . import tidyname as TN
    for k in ("en_path", "de_path", "video_path"):          # inzwischen umbenannt?
        if isinstance(kw.get(k), str):
            kw[k] = TN.now(kw[k])
    for k in ("project_file", "carry"):                     # liegt jetzt im Unterordner?
        if isinstance(kw.get(k), str):
            kw[k] = PF.now(kw[k])
    return Job(**dict(kw, **more))


# ---------------------------------------------------------------------------- Warteschlange
def save_queue(which, items):
    """items: [(Job, Zeitpunkt des Starts oder None)] – nur was noch nicht fertig ist."""
    _write(f"warteschlange_{which}.json", [dict(started=t, job=dict(dataclasses.asdict(j), deepl_key="")) for j, t in items])


def load_queue(which, **more):
    """[Job] vom letzten Mal. War die Analyse eines unterbrochenen Auftrags schon fertig, geht es dort weiter."""
    from .pipeline import default_name, safe_name
    out = []
    for x in _read(f"warteschlange_{which}.json"):
        try:
            j = job_from(x["job"], **more)
            stem = safe_name(j.out_name) or default_name(j.en_path, j.adj_lang, j.de_path)
            p = PF.beside(os.path.join(j.out_dir, stem))
            if x.get("started") and not j.project_file and os.path.isfile(p) and os.path.getmtime(p) >= x["started"]:
                j.project_file = p
            out.append(j)
        except (KeyError, TypeError, ValueError, OSError):
            continue
    return out


# ---------------------------------------------------------------------------- Verlauf
def _merged(segs):
    """Schnittliste für die Anzeige: benachbarte Stücke gleicher Herkunft zusammengefasst."""
    out = []
    for s in segs:
        src = "alt" if s.get("alt") else s["src"]
        if out and out[-1]["src"] == src:
            out[-1]["b"] = round(s["b"], 2)
        else:
            out.append(dict(src=src, a=round(s["a"], 2), b=round(s["b"], 2)))
    return out


def servers():
    """Eingerichtete Medienserver: [dict(kind, url, token)]"""
    return [x for x in _read("medienserver.json") if isinstance(x, dict) and x.get("kind") in LI.SERVERS and x.get("url")]


def save_server(d):
    """Server eintragen oder ersetzen; mit url = "" den Eintrag dieser Art löschen."""
    rest = [x for x in servers() if x["kind"] != d.get("kind")]
    _write("medienserver.json", rest + ([LI.check_server(d)] if str(d.get("url") or "").strip() else []))


PHONE = ("webhook", "ntfy")
TELL = dict(done=True, error=True, waiting=True, progress=False)         # wofür eine Nachricht kommt, solange nichts anderes eingestellt ist


def tell_rules():
    """dict(done, error, waiting, progress, quiet): wofür und wann Nachrichten kommen. quiet = (von, bis) in vollen Stunden oder None"""
    try:
        with open(_path("browser_einstellungen.json"), encoding="utf-8") as f:
            d = json.load(f).get("tell") or {}
    except (OSError, ValueError, AttributeError):
        d = {}
    q = d.get("quiet")
    ok = isinstance(q, list) and len(q) == 2 and all(isinstance(x, int) and 0 <= x < 24 for x in q) and q[0] != q[1]
    return dict({k: bool(d.get(k, v)) for k, v in TELL.items()}, quiet=tuple(q) if ok else None)


def quiet_now(rules, now=None):
    """Ist gerade Ruhezeit? Auch über Mitternacht"""
    if not rules["quiet"]:
        return False
    (a, b), h = rules["quiet"], time.localtime(now).tm_hour
    return a <= h < b if a < b else h >= a or h < b


HELD = []               # Nachrichten aus der Ruhezeit, sie kommen danach zusammen


def _phone(kind, facts, log):
    """Nachricht an Handy und eigene Adresse, sofern gewünscht. In der Ruhezeit wartet sie."""
    r = tell_rules()
    if not r[kind]:
        return
    if quiet_now(r):
        if kind != "progress":
            HELD.append(facts["summary"] if facts["event"] != "finished" else f"{facts['file']}: {facts['summary']}")
        return
    for s in servers():
        if s["kind"] in PHONE:
            err = LI.notify(s, facts)
            log(f"{s['kind'].capitalize()}: " + (err or "Bescheid gegeben."))


def tell_held(log=lambda m: None):
    """Nach der Ruhezeit nachreichen, was sich angesammelt hat"""
    if not HELD or quiet_now(tell_rules()):
        return
    xs = HELD[:]
    HELD.clear()
    for s in servers():
        if s["kind"] in PHONE:
            LI.notify(s, dict(event="note", program="DubSplice", summary="In der Ruhezeit: " + " | ".join(xs[:12]) + (f" | und {len(xs) - 12} weitere" if len(xs) > 12 else ""), time=time.strftime("%Y-%m-%dT%H:%M:%S")))


def tell_error(name, why, log=lambda m: None):
    _phone("error", dict(event="failed", program="DubSplice", file=name, summary=f"{name}: Der Auftrag ist fehlgeschlagen. {why}".strip(), time=time.strftime("%Y-%m-%dT%H:%M:%S")), log)


def tell_progress(name, share, left, log=lambda m: None):
    """Zwischenstand langer Aufträge. left: Sekunden bis zum Ende oder None"""
    rest = "" if left is None else f", noch etwa {max(1, round(left / 60))} min"
    _phone("progress", dict(event="progress", program="DubSplice", file=name, share=round(share, 2), summary=f"{name}: {share * 100:.0f} % geschafft{rest}.", time=time.strftime("%Y-%m-%dT%H:%M:%S")), log)


def tell_servers(output, light, why, secs, log=lambda m: None):
    """Allen eingerichteten Servern Bescheid geben. Ein Fehler dabei schadet dem Auftrag nicht."""
    for s in servers():
        if s["kind"] in PHONE:
            continue
        err = LI.notify(s, LI.facts(output, light, why, secs))
        log(f"{s['kind'].capitalize()}: " + (err or "Bescheid gegeben."))
    _phone("done", LI.facts(output, light, why, secs), log)


def tell_phone(summary, log=lambda m: None):
    """Einen Satz ohne Filmdatei an Handy und eigene Adresse schicken"""
    for s in servers():
        if s["kind"] in ("webhook", "ntfy"):
            err = LI.notify(s, dict(event="note", program="DubSplice", summary=summary, time=time.strftime("%Y-%m-%dT%H:%M:%S")))
            log(f"{s['kind'].capitalize()}: " + (err or "Bescheid gegeben."))


def tell_waiting(name, log=lambda m: None):
    """Bescheid geben, dass ein Auftrag auf eine Antwort wartet. Nur an Handy und eigene Adresse, Medienserver geht das nichts an."""
    _phone("waiting", dict(event="waiting", program="DubSplice", file=name, summary=f"{name}: Eine Entscheidung wartet.", time=time.strftime("%Y-%m-%dT%H:%M:%S")), log)


def _since(job, r, project):
    """Vergleich mit dem vorigen Ergebnis aus denselben Dateien: dem Schnittplan, der hier gerade überschrieben wurde, sonst dem jüngsten im Verlauf"""
    if job.clip or not project or not os.path.isfile(project):
        return None
    from . import resultlist as RL
    same = lambda p, q: bool(p and q) and os.path.basename(str(p)) == os.path.basename(str(q))
    old, film = r["res"].get("older"), None
    if not old and not job.project_file:
        x = next((x for x in history() if x["has_project"] and not x["clip"] and x["output"] != r["output"] and same(x.get("ref"), job.en_path) and same(x.get("adj"), job.de_path)), None)
        old, film = (x["project"], x["id"] if x["there"] else None) if x else (None, None)
    if not old:
        return None
    try:
        got = RL.since(old, project)
        return dict(got, old=film) if got else None
    except (RL.ResultError, KeyError, TypeError, ValueError, IndexError) as e:
        ff.dbg(f"[Verlauf] kein Vergleich mit dem vorigen Ergebnis: {e}")
        return None


def add_history(job, r, secs):
    """Fertigen Auftrag eintragen. r: Rückgabe von run_job."""
    if r.get("kept"):                       # die bisherige Fassung ist geblieben, ihr Eintrag stimmt weiter
        return
    col, why = r.get("ampel") or ("gelb", "")
    pj = r.get("project") or job.project_file
    for p in (PF.beside(PF.up(os.path.splitext(r["report"])[0].removesuffix("_Bericht"))),):
        if r["report"] and os.path.isfile(p):
            pj = p
    def stat(p):
        try:
            return dict(path=os.path.abspath(p), size=os.path.getsize(p), mtime=int(os.path.getmtime(p)))
        except OSError:
            return dict(path=os.path.abspath(p))
    used = [p for p in (job.en_path, job.de_path, job.de2_path, *(x[0] for x in job.de_more or ())) if p]
    e = dict(id=secrets.token_hex(6), program=VERSION, sources=[stat(p) for p in used], bytes=stat(r["output"]).get("size"), time=time.time(), secs=round(secs), quick=bool(job.project_file), output=r["output"], report=r["report"], project=pj, light=col, why=why,
             ref=os.path.basename(job.en_path), adj=os.path.basename(job.de_path), ref_lang=job.ref_lang, adj_lang=job.adj_lang,
             start=float((r["res"].get("trimmed") or (0.0,))[0]), dur=r["res"]["E_dur"], grade={k: r["grade"][k] for k in ("total", "grade")} if r.get("grade") else None, segs=CO.shown(_merged(r["segments"]), r["res"].get("gone") or []), gone=r["res"].get("gone") or [], cutter=job.cutter, clip=bool(job.clip), diag=[dict(x, title=ff.anon(x["title"]), cause=ff.anon(x["cause"])) for x in r["res"].get("diagnose") or []], hints=[ff.anon(w) for w in r["warnings"][:40]])
    e["since"] = _since(job, r, pj)
    # Dieselbe Datei neu geschrieben: der alte Eintrag wäre falsch
    _write("verlauf.json", [e] + [x for x in _read("verlauf.json") if x.get("output") != e["output"]][:MAX_HISTORY - 1])


def adopt(folder):
    """Fertige Filme eines Ordners samt Unterordnern in den Verlauf aufnehmen: jede Projektdatei, neben der ihr Film liegt. Rückgabe: Namen der neuen"""
    have, new = {os.path.normcase(x.get("output") or "") for x in _read("verlauf.json")}, []
    for d, _, names in os.walk(os.path.abspath(os.path.expanduser(folder))):
        for n in sorted(names):
            if not PF.is_project(n) or n.startswith("._"):
                continue
            pj = os.path.join(d, n)
            at, stem = os.path.split(PF.stem(pj))
            films = [x for x in (names if at == d else os.listdir(at)) if x.lower().endswith((".mkv", ".mp4")) and not x.startswith("._")]
            film = next((x for x in films if os.path.splitext(x)[0] == stem), None) or next((x for x in films if x.startswith(stem) and sum(y.startswith(stem) for y in films) == 1), None)
            if not film or os.path.normcase(os.path.join(at, film)) in have:
                continue
            try:
                with open(pj, encoding="utf-8") as f:
                    p = json.load(f)
                j, film = p["job"], os.path.join(at, film)
                light, why = p.get("ampel") or ("grün", "")
                g, rep = p.get("grade"), PF.find(os.path.join(at, stem), "_Bericht.html")
                new.append(dict(id=secrets.token_hex(6), program=p.get("program") or "", sources=[], bytes=os.path.getsize(film), time=os.path.getmtime(film), secs=0, output=film, report=rep if os.path.isfile(rep) else "", project=pj,
                                light=light, why=why, ref=os.path.basename(j["en_path"]), adj=os.path.basename(j["de_path"]), ref_lang=j.get("ref_lang") or "", adj_lang=j.get("adj_lang") or "", start=0.0, dur=float(p["E_dur"]),
                                grade={k: g[k] for k in ("total", "grade")} if isinstance(g, dict) and g.get("grade") else None, segs=_merged(p["segs"]), clip=False, diag=[], hints=[ff.anon(str(w)) for w in (p.get("warns") or [])[:40]]))
            except (OSError, ValueError, KeyError, TypeError):
                continue
    if new:
        _write("verlauf.json", sorted(new + _read("verlauf.json"), key=lambda x: -(x.get("time") or 0))[:MAX_HISTORY])
    return [os.path.splitext(os.path.basename(x["output"]))[0] for x in new]


WORK = "kontrollen.json"         # angefangene Handarbeit der letzten Kontrollen


OPEN, OPEN_MOST = "offen", 10        # fertige Analysen, deren Film noch nicht geschrieben ist


def open_path(job):
    """Wo die Analyse dieses Auftrags liegt, solange der Film nicht geschrieben ist. Gilt für dieselben Dateien, Einstellungen und Programmversion, nicht für Name und Zielordner"""
    skip = ("out_dir", "out_name", "deepl_key", "film_folder", "cut_out")
    st = [(os.stat(p).st_size, int(os.stat(p).st_mtime)) for p in (job.en_path, job.de_path)]
    key = json.dumps([VERSION, st, {k: v for k, v in dataclasses.asdict(job).items() if k not in skip}], sort_keys=True, default=str)
    return os.path.join(_path(OPEN), hashlib.sha256(key.encode("utf-8", "replace")).hexdigest()[:32] + ".json")


def open_trim():
    """Nur die letzten behalten"""
    try:
        xs = sorted((os.path.join(_path(OPEN), n) for n in os.listdir(_path(OPEN)) if n.endswith(".json")), key=os.path.getmtime, reverse=True)
        for p in xs[OPEN_MOST:]:
            os.remove(p)
    except OSError:
        pass


def keep_work(key, x):
    _write(WORK, [dict(x, key=key, time=int(time.time()))] + [y for y in _read(WORK) if y.get("key") != key][:9])


def work(key):
    return next((x for x in _read(WORK) if x.get("key") == key), None)


def drop_work(key):
    xs = _read(WORK)
    if any(x.get("key") == key for x in xs):
        _write(WORK, [x for x in xs if x.get("key") != key])


def file_time(e, t):
    """Zeit des ganzen Films -> Zeit in der fertigen Datei. Vorn kann Fremdes fehlen, dazwischen Herausgeschnittenes"""
    start = float(e.get("start") or 0)
    return CO.file_time([[max(a, start), b] for a, b in e.get("gone") or [] if b > start], t) - start


def filed(e, items):
    """Befunde mit den Zeiten der fertigen Datei"""
    return [dict(i, places=[[file_time(e, a), file_time(e, b)] for a, b in i.get("places") or []]) for i in items]


def history():
    """Einträge, neueste zuerst; dazu, was davon noch da ist."""
    xs = [dict(x, report=PF.now(x.get("report")), project=PF.now(x.get("project"))) for x in _read("verlauf.json") if x.get("id") and x.get("output")]
    return [dict(x, clip=bool(x.get("clip")), there=os.path.isfile(x["output"]), has_report=os.path.isfile(x.get("report") or ""),
                 has_project=os.path.isfile(x.get("project") or "") and not x.get("gone") and not x.get("cutter"), editable=os.path.isfile(x.get("project") or "")) for x in xs]


def load_watch():
    """Überwachte Ordner: dict(ref, adj, out, done, settings) oder None."""
    d = _read("ueberwachung.json")
    return d[0] if d and isinstance(d[0], dict) and all(isinstance(d[0].get(k), str) for k in ("ref", "adj", "out")) else None


def save_watch(w):
    _write("ueberwachung.json", [{k: w[k] for k in ("ref", "adj", "out", "done", "settings")}] if w else [])


def pace(quick=False):
    """Rechenzeit je Sekunde Film, Mitte der letzten Aufträge. quick: nur solche aus einer Projektdatei, da entfällt die Analyse. None ohne Erfahrung."""
    x = sorted(e["secs"] / e["dur"] for e in [e for e in _read("verlauf.json") if bool(e.get("quick")) == quick][:15] if not e.get("clip") and e.get("dur", 0) > 600 and e.get("secs", 0) > 60)
    return x[len(x) // 2] if x else None


def season_ratio(job):
    """Tempo, mit dem frühere Folgen derselben beiden Ordner liefen, als „Zähler/Nenner“. None, wenn es keine gibt oder sie sich widersprechen."""
    where = lambda *p: [os.path.normcase(os.path.dirname(os.path.abspath(x))) for x in p]
    if episode_key(job.en_path) is None or episode_key(job.de_path) is None or job.project_file:
        return None
    got = []
    for e in _read("verlauf.json"):
        if len(got) == 3:
            break
        if e.get("clip") or e.get("light") == "rot" or episode_key(str(e.get("ref"))) is None or not os.path.isfile(e.get("project") or ""):
            continue
        try:
            with open(e["project"], encoding="utf-8") as f:
                d = json.load(f)
            if where(d["job"]["en_path"], d["job"]["de_path"]) == where(job.en_path, job.de_path):
                got.append(tuple(d["ratio"]))
        except (OSError, ValueError, KeyError, TypeError):
            continue
    if not got or max(a / b for a, b in got) - min(a / b for a, b in got) > 5e-4:
        return None
    return f"{got[0][0]}/{got[0][1]}"


def season_choices(job):
    """Was in der letzten Folge derselben beiden Ordner zu Filmanfang und -ende entschieden wurde: {Art: (Antwort, Datei der Folge)}. Nur eigene Antworten zählen."""
    if episode_key(job.en_path) is None or episode_key(job.de_path) is None or job.project_file:
        return {}
    where = lambda *p: [os.path.normcase(os.path.dirname(os.path.abspath(x))) for x in p]
    for e in _read("verlauf.json"):
        if e.get("clip") or episode_key(str(e.get("ref"))) is None or not os.path.isfile(e.get("project") or ""):
            continue
        try:
            with open(e["project"], encoding="utf-8") as f:
                d = json.load(f)
            if where(d["job"]["en_path"], d["job"]["de_path"]) != where(job.en_path, job.de_path) or os.path.abspath(d["job"]["en_path"]) == os.path.abspath(job.en_path):
                continue
            mine = {k for k, _ in d.get("answers") or []}
            got = {c["kind"]: (c["choice"], e["ref"]) for c in d.get("checks") or [] if c["kind"] in ("head", "tail") and f"c{c['id']}" in mine}
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if got:
            return got
    return {}


HABIT = (5, 0.8)        # so oft muss etwas gleich beantwortet sein, und zu diesem Anteil


def learn_answers(answers, checks):
    """Zählen, wie Prüfpunkte und Stellen einer Art beantwortet werden. Gespeichert werden nur Art und Anzahl, keine Filme."""
    d = (_read("gewohnheiten.json") or [{}])[0]
    by = {f"c{c['id']}": c for c in checks or []}
    for key, x in answers or []:
        c = by.get(key)
        art, what = (f"check:{c['kind']}", c["choice"]) if c else (f"stelle:{x.get('title', '')[:80]}", x.get("kind"))
        if c is None and x.get("kind") == "check":
            continue
        n = d.setdefault(art, {})
        n[str(what)] = n.get(str(what), 0) + 1
    _write("gewohnheiten.json", [d])


def habit(art):
    """(Antwort, so oft, von wie vielen), wenn etwas fast immer gleich beantwortet wird, sonst None"""
    n = (_read("gewohnheiten.json") or [{}])[0].get(art) or {}
    if not n:
        return None
    best, total = max(n, key=n.get), sum(n.values())
    return (best, n[best], total) if n[best] >= HABIT[0] and n[best] >= HABIT[1] * total else None


def drop_history(ids):
    """Einträge aus der Liste nehmen, ids: Nummer oder Liste davon. Gehört das aufgehobene Protokoll des letzten Auftrags dazu, geht es mit.
    Filme, Berichte und Projektdateien bleiben. Rückgabe: die entfernten Einträge"""
    ids, xs = {ids} if isinstance(ids, str) else {i for i in ids or () if isinstance(i, str)}, _read("verlauf.json")
    gone = [x for x in xs if x.get("id") in ids]
    if not gone:
        return []
    _write("verlauf.json", [x for x in xs if x.get("id") not in ids])
    p, mine = _path("letzter_auftrag.json"), {os.path.normcase(f) for x in gone for f in (x.get("report"), x.get("project"), x.get("output")) if f}
    try:
        with open(p, encoding="utf-8") as f:
            last = json.load(f)
        if mine & {os.path.normcase(str(f)) for f in last.get("files") or ()}:
            os.remove(p)
    except (OSError, ValueError, AttributeError, TypeError):
        pass                                # keins da oder nicht lesbar
    return gone


# ---------------------------------------------------------------------------- Profile
# Was zu einem Profil gehört: alles, was nicht vom einzelnen Film abhängt
PROFILE = ("fmt", "channels", "boost", "restore", "declip", "fix_hum", "fix_clicks", "fix_balance", "dynamics", "de2_better", "loudness", "match_sound", "mux_mkv", "keep_orig", "track_names", "sensitivity", "video_match", "speech_cuts",
           "dialog_check", "review", "subs_mode", "container", "film_folder", "checksum", "manifest", "media_files", "azimuth", "dub_subs", "subs_text", "trim", "keep_langs", "gentle", "ref_lang", "adj_lang",
           "bitrate", "sample_rate", "err_mode", "whisper_model", "whisper_device", "tempo_auto", "keep_pitch", "allow_reorder", "detect_errors", "video_hw", "chapters", "previews", "xfade_ms", "maxshift_min",
           "speech_ext_s", "extra_gain_db", "calm_inserts", "min_insert_s", "grade", "keep_better")


def _clean_profile(v):
    """Nur Bekanntes mit passendem Typ; die Release-Regeln (Gruppe und Aufbau) gehören dazu."""
    kinds = {f.name: type(f.default) for f in dataclasses.fields(Job)}
    fits = lambda x, t: isinstance(x, t) and (t is not int or not isinstance(x, bool)) or t is float and type(x) is int
    out = {k: v[k] for k in PROFILE if k in v and fits(v[k], kinds[k])}
    r = v.get("release")
    out["release"] = {k: str(r.get(k) or "") for k in ("group", "template")} if isinstance(r, dict) else None
    return out


def profiles():
    """{Name: Werte}, alphabetisch."""
    d = {x["name"]: _clean_profile(x["values"]) for x in _read("profile.json") if isinstance(x, dict) and x.get("name") and isinstance(x.get("values"), dict)}
    return dict(sorted(d.items(), key=lambda x: x[0].lower()))


FLAC = next((f for f in O.FORMAT_NAMES if f.startswith("FLAC")), O.FORMAT_NAMES[0])
AC3 = next((f for f in O.FORMAT_NAMES if f.startswith("AC3")), O.FORMAT_NAMES[0])
TEMPLATES = {       # mitgeliefert, lassen sich anwenden und unter eigenem Namen speichern
    "Vorlage: Archiv, bestmöglich": dict(fmt=FLAC, channels="auto", boost="", restore="", dynamics="", declip=False, loudness=True, match_sound=True, keep_orig=True, checksum=True, container="mkv"),
    "Vorlage: Fernseher": dict(fmt=AC3, channels="auto", boost="ref", restore="", dynamics="speech", declip=False, loudness=True, match_sound=True, keep_orig=True, container="mkv"),
    "Vorlage: VHS-Aufnahme": dict(fmt=FLAC, channels="auto", boost="ref", restore="light", dynamics="", declip=True, loudness=True, match_sound=True, keep_orig=True, sensitivity="tolerant", container="mkv"),
    "Vorlage: Vorsichtig, alles selbst entscheiden": dict(review=True, dialog_check=True, video_match=True, speech_cuts=True, de2_better=False, restore="", dynamics="", declip=False, boost="", manifest=True),
    "Vorlage: Möglichst vollständig, ohne Rückfragen": dict(review=False, dialog_check=True, video_match=True, speech_cuts=True, de2_better=True, loudness=True, match_sound=True),
}


def offers():
    """Eigene Profile und mitgelieferte Vorlagen."""
    return dict(profiles(), **{k: _clean_profile(v) for k, v in TEMPLATES.items()})


def export_profiles():
    return dict(program="DubSplice", profiles=profiles())


def import_profiles(data):
    """Profile aus einer Datei übernehmen; gleichnamige werden ersetzt. Rückgabe: Namen."""
    got = data.get("profiles") if isinstance(data, dict) and data.get("program") in ("DubSplice", "DubSync") else None
    if not isinstance(got, dict) or not got or len(got) > 200:
        raise ValueError("Das ist keine Profil-Datei von DubSplice.")
    return [save_profile(n, v) for n, v in got.items() if isinstance(v, dict) and not str(n).startswith("Vorlage:")]


def save_profile(name, values):
    name = " ".join(str(name or "").split())[:60]
    if not name:
        raise ValueError("Das Profil braucht einen Namen.")
    if name.startswith("Vorlage:"):
        raise ValueError("Namen mit „Vorlage:“ sind für die mitgelieferten Vorlagen reserviert.")
    d = dict(profiles(), **{name: _clean_profile(values)})
    _write("profile.json", [dict(name=k, values=v) for k, v in d.items()])
    return name


def drop_profile(name):
    _write("profile.json", [dict(name=k, values=v) for k, v in profiles().items() if k != name])
