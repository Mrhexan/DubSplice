"""Was über das Programmende hinaus erhalten bleibt: wartende Aufträge und der Verlauf fertiger Filme.

Beides liegt als JSON im Einstellungsordner, nur für den eigenen Benutzer lesbar. Fenster und Browser haben je eine eigene
Warteschlange (sonst würde ein Auftrag doppelt laufen), der Verlauf ist gemeinsam."""
import dataclasses
import json
import os
import secrets
import time

from . import branding as B, ff
from .pipeline import Job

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
            p = os.path.join(j.out_dir, stem + ".dubsync.json")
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


def add_history(job, r, secs):
    """Fertigen Auftrag eintragen. r: Rückgabe von run_job."""
    col, why = r.get("ampel") or ("gelb", "")
    pj = job.project_file
    for p in (os.path.splitext(r["report"])[0].removesuffix("_Bericht") + ".dubsync.json",):
        if r["report"] and os.path.isfile(p):
            pj = p
    e = dict(id=secrets.token_hex(6), time=time.time(), secs=round(secs), output=r["output"], report=r["report"], project=pj, light=col, why=why,
             ref=os.path.basename(job.en_path), adj=os.path.basename(job.de_path), ref_lang=job.ref_lang, adj_lang=job.adj_lang,
             dur=r["res"]["E_dur"], segs=_merged(r["segments"]), clip=bool(job.clip), diag=[dict(x, title=ff.anon(x["title"]), cause=ff.anon(x["cause"])) for x in r["res"].get("diagnose") or []], hints=[ff.anon(w) for w in r["warnings"][:40]])
    # Dieselbe Datei neu geschrieben: der alte Eintrag wäre falsch
    _write("verlauf.json", [e] + [x for x in _read("verlauf.json") if x.get("output") != e["output"]][:MAX_HISTORY - 1])


def history():
    """Einträge, neueste zuerst; dazu, was davon noch da ist."""
    return [dict(x, clip=bool(x.get("clip")), there=os.path.isfile(x["output"]), has_report=os.path.isfile(x.get("report") or ""),
                 has_project=os.path.isfile(x.get("project") or "")) for x in _read("verlauf.json") if x.get("id") and x.get("output")]


def drop_history(hid):
    _write("verlauf.json", [x for x in _read("verlauf.json") if x.get("id") != hid])


# ---------------------------------------------------------------------------- Profile
# Was zu einem Profil gehört: alles, was nicht vom einzelnen Film abhängt
PROFILE = ("fmt", "channels", "boost", "restore", "declip", "dynamics", "de2_better", "loudness", "match_sound", "mux_mkv", "keep_orig", "track_names", "sensitivity", "video_match", "speech_cuts",
           "dialog_check", "review", "subs_mode")


def _clean_profile(v):
    """Nur Bekanntes mit passendem Typ; die Release-Regeln (Gruppe und Aufbau) gehören dazu."""
    kinds = {f.name: type(f.default) for f in dataclasses.fields(Job)}
    out = {k: v[k] for k in PROFILE if k in v and isinstance(v[k], kinds[k])}
    r = v.get("release")
    out["release"] = {k: str(r.get(k) or "") for k in ("group", "template")} if isinstance(r, dict) else None
    return out


def profiles():
    """{Name: Werte}, alphabetisch."""
    d = {x["name"]: _clean_profile(x["values"]) for x in _read("profile.json") if isinstance(x, dict) and x.get("name") and isinstance(x.get("values"), dict)}
    return dict(sorted(d.items(), key=lambda x: x[0].lower()))


def save_profile(name, values):
    name = " ".join(str(name or "").split())[:60]
    if not name:
        raise ValueError("Das Profil braucht einen Namen.")
    d = dict(profiles(), **{name: _clean_profile(values)})
    _write("profile.json", [dict(name=k, values=v) for k, v in d.items()])
    return name


def drop_profile(name):
    _write("profile.json", [dict(name=k, values=v) for k, v in profiles().items() if k != name])
