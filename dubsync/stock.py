"""Filmbestand: Ordner und Festplatten einlesen, Pfade, Spuren und einen kleinen Fingerabdruck des Tons merken und daraus Paare vorschlagen, die zusammen
einen Film mit beiden Tonspuren ergeben.

Alles liegt in einer SQLite-Datei im Einstellungsordner und verlässt den Rechner nicht. Filme werden nur gelesen. Eine abgezogene Festplatte bleibt im
Bestand und lässt sich weiter durchsuchen.

Der Fingerabdruck ist der Klangverlauf in acht Lagen, zehn Werte je Sekunde (rund 0,4 MB je Film). Verglichen werden 60 Stellen: Landen zwei aufeinander
folgende 10-s-Stücke beim selben Versatz, ist es gemeinsamer Ton. An 36 echten Dateien kamen zusammengehörige auf 10 bis 24 Treffer, fremde auf höchstens 2."""
import contextlib
import json
import os
import re
import sqlite3
import threading
import time
from concurrent.futures import as_completed, ThreadPoolExecutor

import numpy as np

from . import analysis as A, bluray as BR, branding as B, cache as CA, dvd as D, ff, library as LI, quality as QL, translate as TR

HZ, BANDS = 10, 8
PIECE, SPOTS, BACK = 10, 60, 900        # s je Stück, geprüfte Stellen, so weit darf der Versatz reichen (s)
SURE, MAYBE = 4, 3                      # Treffer von 60
PAL = 25025 / 24000
SHORT = 1200                            # s: Kürzeres ist kein Film
LENGTHS, LENGTHS_YEAR = 0.12, 0.45      # so weit dürfen die Laufzeiten auseinanderliegen, die zweite Zahl bei gleichem Jahr
MANY = 3000                             # ab so vielen möglichen Paaren zählt auch das Jahr aus dem Namen


def _db():
    p = os.path.join(B.data_dir(), "filmbestand.sqlite")
    os.makedirs(os.path.dirname(p), exist_ok=True)
    if not os.path.exists(p):
        os.close(os.open(p, os.O_WRONLY | os.O_CREAT, 0o600))
    c = sqlite3.connect(p, timeout=20)
    c.row_factory = sqlite3.Row
    c.executescript("""create table if not exists places(path text primary key, seen real);
        create table if not exists films(path text primary key, place text, size integer, mtime integer, sign text, dur real, height integer, codec text, rate real,
            audio text, subs text, langs text, heard integer, title text, year text, note text, print blob);
        create index if not exists films_sign on films(sign);
        create table if not exists same(a text, b text, how text, hit integer, n integer, tempo real, primary key(a, b, how));""")
    return c


@contextlib.contextmanager
def _open():
    c = _db()
    try:
        with c:
            yield c
    finally:
        c.close()


# ---------------------------------------------------------------------------- Einlesen
def find(folder):
    """Filme eines Ordners in jeder Tiefe: Dateien und ganze DVD- und Blu-ray-Ordner. Serienfolgen und Verweise bleiben weg."""
    out, root = [], os.path.realpath(folder)
    skip = set()
    for d, subs, _ in os.walk(root):
        up = {s.upper(): s for s in subs}
        if "VIDEO_TS" in up or "BDMV" in up:
            out.append(d)
            subs[:] = []
            skip.add(d)
        else:
            subs[:] = sorted(s for s in subs if not s.startswith((".", "_", "$")) and s.upper() != "SYSTEM VOLUME INFORMATION")
    for p in LI.films(root, deep=99):
        d = os.path.dirname(p)
        if os.path.islink(p) or any(d == s or d.startswith(s + os.sep) for s in skip) or re.fullmatch(r"(?i)(vts_\d\d_\d|video_ts)\.vob|\d{5}\.m2ts", os.path.basename(p)):
            continue
        out.append(p)
    return sorted(out)


def _disc(path):
    """(Angaben wie ff.probe, Eingabe für ffmpeg) für einen DVD- oder Blu-ray-Ordner"""
    root = BR.root(path)
    if root:
        t = BR.titles(root)[0]
        big = max((os.path.join(d, f) for d, _, fs in os.walk(root) for f in fs if f.lower().endswith(".m2ts")), key=os.path.getsize)
        return dict(ff.probe(big), duration=t["duration"]), big
    folder = D.video_ts(path)
    if not folder:
        raise RuntimeError("Hier fehlen die Dateien der DVD.")
    t = max(D.titles(folder), key=lambda x: x["duration"])
    vobs = [p for _, _, p, at in D._Vobs(folder, t["vts"]).parts if not at]
    if not vobs or D.is_iso(folder):
        raise RuntimeError("Der Hauptfilm lässt sich hier nicht einzeln lesen.")
    x = ff.probe(max(vobs, key=os.path.getsize))
    for a, b in zip(x["audio"], t["audio"]):
        a["lang"] = b["lang"] or a["lang"]
    return dict(x, duration=t["duration"]), "concat:" + "|".join(vobs) if len(vobs) > 1 else vobs[0]


def _stat(path):
    """(Datei, an der man den Film erkennt, Größe, Zeit)"""
    if os.path.isdir(path):
        path = max((os.path.join(d, f) for d, _, fs in os.walk(path) for f in fs), key=os.path.getsize)
    s = os.stat(path)
    return path, s.st_size, int(s.st_mtime)


def sound_print(source):
    """Klangverlauf als int8[Zeit, 8]. Lesefehler zählen hier nicht, dafür wird jede Datei nur einmal gelesen."""
    st, xs = ff.PCMStream(ff.decode_cmd(source, 0, A.AN_SR, mono=True), 1, 1), []
    try:
        while not st.eof:
            xs.append(st._pull(A.AN_SR * 60)[:, 0])
    finally:
        st.close()
    x = np.concatenate(xs)
    if len(x) < 4 * PIECE * A.AN_SR:
        raise RuntimeError("Der Ton lässt sich nicht lesen.")
    F = A.features(x)
    k = A.FPS // HZ
    n = len(F) // k
    return np.clip(np.round(F[:n * k].reshape(n, k, BANDS, -1).mean((1, 3)) * 12), -127, 127).astype(np.int8)


_ear = threading.Lock()


def _read_one(path, langs):
    """Alles über einen Film. langs: gesprochene Sprache erkennen, wo die Datei keine nennt."""
    r = dict(path=path, note="", print=None, heard=0, audio=[], subs=[], langs=[], dur=None, height=None, codec="", rate=None)
    who, r["size"], r["mtime"] = _stat(path)
    r["sign"] = CA.sign(who)
    x = LI.describe(path if os.path.isfile(path) else path + ".x")
    r["title"], r["year"] = x["title"], x["year"]
    try:
        info, src = (ff.probe(path), path) if os.path.isfile(path) else _disc(path)
        v = (info["video"] or [{}])[0]
        r.update(dur=info["duration"], height=v.get("height"), codec=v.get("codec") or "", rate=r["size"] * 8 / info["duration"] if info["duration"] and os.path.isfile(path) else None,
                 audio=[dict(lang=TR.lang_from_tag(a["lang"]) or "", codec=a["codec"], channels=a["channels"]) for a in info["audio"]],
                 subs=[TR.lang_from_tag(s["lang"]) or "" for s in info["subs"]])
        if info["duration"] < SHORT or not info["audio"] or not info["video"]:
            r["note"] = "ohne Ton" if not info["audio"] else "ohne Bild" if not info["video"] else "zu kurz für einen Film"
            return r
        r["print"] = sound_print(src)
        for k, a in enumerate(r["audio"]):
            if not a["lang"] and langs and os.path.isfile(path) and k < 3:
                with _ear:                          # ein Sprachmodell für alle
                    got = QL.language(path, k, info["duration"])
                if got and got[1] >= 0.5:
                    a["lang"], r["heard"] = got[0], 1
        r["langs"] = sorted({a["lang"] for a in r["audio"] if a["lang"]})
    except ff.Cancelled:
        raise
    except Exception as e:      # noqa: BLE001 – eine kaputte Datei hält den Rest nicht auf
        r["note"] = ff.anon(str(e)).strip().splitlines()[0][:160] if str(e).strip() else type(e).__name__
    return r


KEYS = ("path", "place", "size", "mtime", "sign", "dur", "height", "codec", "rate", "audio", "subs", "langs", "heard", "title", "year", "note", "print")


def _put(c, r, place):
    r = dict(r, place=place, **{k: json.dumps(r[k]) for k in ("audio", "subs", "langs")}, print=None if r["print"] is None else r["print"].tobytes())
    c.execute(f"insert or replace into films({','.join(KEYS)}) values({','.join('?' * len(KEYS))})", [r[k] for k in KEYS])


def read(folders, say=lambda f, t: None, langs=True, workers=3):
    """Ordner einlesen, nur Neues und Geändertes. say(Anteil, Text). Rückgabe: dict(new, kept, gone, bad=[(Name, Grund)])"""
    out = dict(new=0, kept=0, gone=0, bad=[])
    with _open() as c:
        todo = []
        for folder in dict.fromkeys(os.path.realpath(os.path.expanduser(f)) for f in folders):
            if not os.path.isdir(folder):
                raise ValueError(f"Diesen Ordner gibt es nicht oder die Festplatte ist nicht angeschlossen: {folder}")
            say(0.0, f"{os.path.basename(folder) or folder} wird durchsucht")
            inner = [p["path"] for p in c.execute("select path from places") if folder != p["path"] and (p["path"] + os.sep).startswith(folder.rstrip(os.sep) + os.sep)]
            for p in inner:                         # ein größerer Ordner schluckt den kleineren
                c.execute("update films set place=? where place=?", (folder, p))
                c.execute("delete from places where path=?", (p,))
            known = {r["path"]: r for r in c.execute("select path, size, mtime, sign from films where place=?", (folder,))}
            have = find(folder)
            for p in have:
                try:
                    _, size, mtime = _stat(p)
                except (OSError, ValueError):
                    continue
                old = known.get(p)
                if old and (old["size"], old["mtime"]) == (size, mtime):
                    out["kept"] += 1
                else:
                    todo.append((p, folder))
            moved = [p for p in known if p not in set(have)]
            c.execute("insert or replace into places values(?, ?)", (folder, time.time()))
            c.commit()
            fresh = []
            for p, f in todo:                       # umbenannt oder verschoben: Messung behalten
                old = None
                if f == folder:
                    try:
                        old = c.execute("select * from films where sign=? and print is not null limit 1", (CA.sign(_stat(p)[0]),)).fetchone()
                    except OSError:
                        continue
                if old:
                    x = LI.describe(p)
                    c.execute(f"insert or replace into films({','.join(KEYS)}) values({','.join('?' * len(KEYS))})",
                              [p if k == "path" else f if k == "place" else x[k] if k in ("title", "year") else old[k] for k in KEYS])
                    out["kept"] += 1
                else:
                    fresh.append((p, f))
            todo = fresh
            for p in moved:
                c.execute("delete from films where path=?", (p,))
                out["gone"] += 1
            c.commit()
        done, pools, fs, busy, lock = 0, {}, {}, [], threading.Lock()

        def show(add=None, drop=None):
            """Stand melden: wie viele fertig sind und welche Dateien gerade gelesen werden"""
            with lock:
                if add:
                    busy.append(add)
                if drop in busy:
                    busy.remove(drop)
                say(done / len(todo), "\n".join([f"{done} von {len(todo)} gelesen", *busy]))

        def one(p):
            if ff.CANCEL.is_set():
                raise ff.Cancelled()
            show(add=p)
            try:
                return _read_one(p, langs)
            finally:
                show(drop=p)
        with contextlib.ExitStack() as stack:           # jedes Laufwerk für sich: Eine langsame Karte bremst die schnellen nicht
            for p, f in todo:
                dev = os.stat(f).st_dev
                if dev not in pools:
                    pools[dev] = stack.enter_context(ThreadPoolExecutor(workers))
                fs[pools[dev].submit(one, p)] = (p, f)
            try:
                for x in as_completed(fs):
                    p, f = fs[x]
                    try:
                        r = x.result()
                    except FileNotFoundError:           # während des Lesens verschoben oder gelöscht
                        done += 1
                        continue
                    except OSError as e:
                        out["bad"].append((os.path.basename(p), e.strerror or str(e)))
                        done += 1
                        continue
                    _put(c, r, f)
                    c.commit()                      # Abbrechen kostet höchstens die laufenden Filme
                    done += 1
                    out["new"] += 1
                    if r["note"] and not (r["dur"] and r["dur"] < SHORT):
                        out["bad"].append((os.path.basename(p), r["note"]))
                    show()
            except BaseException:
                ff.CANCEL.set()
                for x in fs:
                    x.cancel()
                raise
    return out


def told(r):
    few = lambda n: f"{n} Film" if n == 1 else f"{n} Filme"
    return f"{few(r['new'])} neu gelesen, {few(r['kept'])} schon bekannt" + (f", {few(r['gone'])} nicht mehr da" if r["gone"] else "") + (f", bei {len(r['bad'])} gab es Hinweise" if r["bad"] else "") + "."


# ---------------------------------------------------------------------------- Nachsehen
def places():
    with _open() as c:
        return [dict(path=r["path"], seen=r["seen"], here=os.path.isdir(r["path"]), films=r["n"]) for r in
                c.execute("select p.path, p.seen, (select count(*) from films f where f.place=p.path) n from places p order by p.path")]


def forget(folder):
    """Einen Ordner aus dem Bestand nehmen. Die Filme selbst bleiben, wo sie sind."""
    p = os.path.realpath(os.path.expanduser(folder))
    with _open() as c:
        n = c.execute("delete from films where place in (?, ?)", (p, folder)).rowcount
        if not c.execute("delete from places where path in (?, ?)", (p, folder)).rowcount:
            raise ValueError("Dieser Ordner ist nicht im Bestand.")
    return n


def _films(c, prints=False):
    out = []
    for r in c.execute(f"select {','.join(KEYS if prints else KEYS[:-1])} from films order by title, path"):
        x = dict(r)
        x.update({k: json.loads(x[k]) for k in ("audio", "subs", "langs")})
        if prints and x["print"] is not None:
            x["print"] = np.frombuffer(x["print"], np.int8).reshape(-1, BANDS)
        out.append(x)
    return out


def name(x):
    return x["title"].strip(" [(-_") + (f" ({x['year']})" if x["year"] else "")


def line(x):
    langs = ", ".join(TR.lang_name(a["lang"]) if a["lang"] else "unbekannt" for a in x["audio"]) or "kein Ton"
    return f"{name(x)}: {picture(x)}, {ff.fmt_time(x['dur'] or 0, ms=False)}, Ton: {langs}"


def picture(x):
    codec = {"mpeg2video": "MPEG-2", "mpeg4": "MPEG-4", "hevc": "HEVC", "h264": "H.264", "vc1": "VC-1"}.get(x["codec"], x["codec"].upper())
    return (f"{x['height']}p {codec}" if x["height"] else "kein Bild") + (" (DVD)" if x["codec"] == "mpeg2video" and not x["rate"] else "")


def search(words=""):
    """Bestand durchsuchen, auch abgezogene Festplatten: [dict(path, text, here)]"""
    ws = words.lower().split()
    with _open() as c:
        fs = _films(c)
    out = [dict(path=x["path"], text=line(x), here=os.path.exists(x["path"])) for x in fs]
    return [x for x in out if all(w in (x["text"] + " " + x["path"]).lower() for w in ws)]


# ---------------------------------------------------------------------------- Paare
def _ready(P):
    """Fingerabdruck -> Hochpass über 1 s, jede Lage auf Streuung 1"""
    G = P.T.astype(np.float32)
    w = HZ + 1
    c = np.cumsum(np.pad(G, ((0, 0), (w // 2 + 1, w // 2)), mode="edge"), 1, dtype=np.float64)
    G = G - ((c[:, w:] - c[:, :-w]) / w).astype(np.float32)
    return np.clip(G / (G.std(1, keepdims=True) + 1e-6), -4, 4).astype(np.float32)


def _slower(P, r):
    t = np.arange(int(len(P) * r)) / r
    i = np.minimum(t.astype(int), len(P) - 2)
    f = (t - i)[:, None].astype(np.float32)
    return P[i] * (1 - f) + P[i + 1] * f


def _pieces(E, spots, N):
    """Spektren der 10-s-Stücke an den Stellen und gleich dahinter: complex64[Stelle, 2, Lage, N/2+1]"""
    W = PIECE * HZ
    return np.conj(np.fft.rfft(np.stack([[E[:, p:p + W] for p in (e, e + W)] for e in spots]), N))


def _hits(F, spots, G, N, L):
    """An wie vielen Stellen liegen beide Stücke beim selben Versatz?"""
    W = PIECE * HZ
    n = G.shape[1] - W + 1
    lag = np.fft.irfft((F * np.fft.rfft(G, N)).sum(2), N)[..., :n]          # erst die Lagen zusammenzählen, dann nur einmal zurückrechnen
    power = np.cumsum(np.pad((G ** 2).sum(0).astype(np.float64), (1, 0)))
    lag /= np.sqrt(power[W:] - power[:-W] + 1e-6).astype(np.float32)
    reach = int(max(BACK, abs(L - G.shape[1]) / HZ + 120) * HZ)
    hit = 0
    for row, e in zip(lag, spots):
        d = []
        for r, p in zip(row, (e, e + W)):
            lo, hi = max(0, p - reach), min(n, p + reach)
            if hi > lo:
                d.append(int(r[lo:hi].argmax()) + lo - p)
        hit += len(d) == 2 and abs(d[0] - d[1]) <= 1
    return int(hit)


def compare(P, Q):
    """Haben zwei Fingerabdrücke gemeinsamen Ton? (Treffer, geprüfte Stellen, Tempofaktor von Q)"""
    return _compare(P)(Q)


def _compare(P):
    """P vorbereiten und mit vielen anderen vergleichen: Funktion Q -> (Treffer, Stellen, Tempo)"""
    W = PIECE * HZ
    E = _ready(P) if len(P) >= 4 * W else np.zeros((BANDS, 0), np.float32)
    L = E.shape[1]
    spots = np.unique(np.linspace(0, max(0, L - 2 * W), SPOTS).astype(int))
    first, rest = spots[::3], np.concatenate([spots[1::3], spots[2::3]])
    have = {}

    def pieces(which, xs, N):
        if (which, N) not in have:
            for k in [k for k in have if k[1] != N]:
                have.pop(k, None)
            have[which, N] = _pieces(E, xs, N)
        return have[which, N]

    def one(Q):
        if L < 4 * W or len(Q) < 4 * W:
            return 0, 0, 1.0
        best = (0, len(spots), 1.0)
        for r in sorted((1.0, PAL, 1 / PAL), key=lambda r: abs(len(Q) * r / L - 1)):
            G = _ready(Q if r == 1 else _slower(Q, r))
            N = 1 << int(np.ceil(np.log2(G.shape[1] + W)))
            hit = _hits(pieces(0, first, N), first, G, N, L)
            if hit:                                 # ein Drittel genügt, um Fremdes auszusortieren
                hit += _hits(pieces(1, rest, N), rest, G, N, L)
            if hit > best[0]:
                best = (hit, len(spots), float(r))
            if hit >= 2 * SURE:
                break
        return best
    return one


def _by_eye(a, b, say):
    """Am Bild vergleichen, für Fassungen ohne gemeinsamen Ton: (Treffer, geprüft, Tempo)"""
    from types import SimpleNamespace
    from . import align as AL, video as VID
    ia, ib = ff.probe(a["path"]), ff.probe(b["path"])
    fa, fb = (VID.fingerprints(p["path"], i, say) for p, i in ((a, ia), (b, ib)))
    got = AL._tempo_by_picture(fa, fb, SimpleNamespace(_ea_off=0.0, _da_off=0.0, tempo_auto=True, maxshift_min=15), ia["duration"], ib["duration"], 1)
    return (int(got[1]), int(got[2]), float(got[0])) if got else (0, 44, 1.0)


def _lengths(a, b):
    gap = min(abs(a["dur"] * r / b["dur"] - 1) for r in (1.0, PAL, 1 / PAL))
    return gap <= (LENGTHS_YEAR if a["year"] and a["year"] == b["year"] else LENGTHS)


def _rank(x):
    """Wie gut ist das Bild? Größe zuerst, dann Datenrate (neue Verfahren brauchen weniger)."""
    h = x["height"] or 0
    return (h // 100, (x["rate"] or 6e6) * {"hevc": 2, "av1": 2.5, "h264": 1.5}.get(x["codec"], 1))


def pairs(lang="de", say=lambda f, t: None, eye=False):
    """Welche Dateien ergeben zusammen einen Film mit der Sprache lang und dem Originalton?
    Rückgabe: [dict(name, ref, adj, ref_text, adj_text, fit, sure, how, tempo, done, here, more)], das Sicherste zuerst."""
    with _open() as c:
        fs = [x for x in _films(c, True) if x["print"] is not None and x["dur"]]
        one = {}
        for x in fs:                                # derselbe Inhalt an zwei Orten zählt einmal, der erreichbare Ort zuerst
            if x["sign"] not in one or not os.path.exists(one[x["sign"]]["path"]):
                one[x["sign"]] = x
        fs = list(one.values())
        dub = [x for x in fs if lang in x["langs"]]
        rest = [x for x in fs if lang not in x["langs"] and x["langs"]]
        both = [x for x in dub if len(x["langs"]) > 1]
        want = [(r, d) for d in dub for r in rest + [b for b in both if b is not d] if _lengths(r, d)]
        if len(want) > MANY:
            want = [(r, d) for r, d in want if not (r["year"] and d["year"]) or abs(int(r["year"]) - int(d["year"])) <= 2]
        old = {(r["a"], r["b"], r["how"]): (r["hit"], r["n"], r["tempo"]) for r in c.execute("select * from same")}
        got, todo = {}, []
        for r, d in want:
            k = (r["sign"], d["sign"], "Ton")
            if k in old:
                got[k[:2]] = (*old[k], "Ton")
            else:
                todo.append((r, d))

        by_ref = {}
        for r, d in todo:
            by_ref.setdefault(r["sign"], (r, []))[1].append(d)

        def work(x):
            r, ds = x
            test, res = _compare(r["print"]), []
            for d in ds:
                if ff.CANCEL.is_set():
                    return r, None
                res.append((d, test(d["print"])))
            return r, res
        n = 0
        with ThreadPoolExecutor(min(6, max(2, ff.cores() // 2))) as ex:
            for r, res in ex.map(work, by_ref.values()):
                if res is None:
                    raise ff.Cancelled()
                for d, v in res:
                    got[r["sign"], d["sign"]] = (*v, "Ton")
                    c.execute("insert or replace into same values(?, ?, 'Ton', ?, ?, ?)", (r["sign"], d["sign"], *v))
                c.commit()
                n += len(res)
                say(0.9 * n / len(todo), f"{n} von {len(todo)} möglichen Paaren am Ton verglichen")
        if eye:
            lone = lambda x, i: not any(v[0] >= SURE for k, v in got.items() if k[i] == x["sign"])
            cand = [(r, d) for r in rest for d in dub if r["year"] and r["year"] == d["year"] and lone(r, 0) and lone(d, 1)
                    and os.path.isfile(r["path"]) and os.path.isfile(d["path"])]
            for n, (r, d) in enumerate(cand):
                k = (r["sign"], d["sign"], "Bild")
                text = f"Am Bild {n + 1} von {len(cand)}: {name(r)} und {name(d)}"
                say(0.9 + 0.1 * n / len(cand), text)
                try:
                    v = old.get(k) or _by_eye(r, d, lambda f, n=n, t=text: say(0.9 + 0.1 * (n + f) / len(cand), t))
                except (RuntimeError, OSError, ValueError, IndexError) as e:
                    ff.dbg(f"[Bestand] Bildvergleich nicht möglich: {e}")
                    continue
                c.execute("insert or replace into same values(?, ?, 'Bild', ?, ?, ?)", (*k[:2], *v))
                c.commit()
                if v[0]:
                    got[k[:2]] = (*v, "Bild")
    by = {x["sign"]: x for x in fs}
    out = []
    for d in dub:
        hits = {r: v for (r, q), v in got.items() if q == d["sign"] and (v[0] >= MAYBE)}
        refs = sorted((by[r] for r in hits if lang not in by[r]["langs"]), key=_rank, reverse=True)
        if not refs:
            continue
        ready = [by[r] for r in hits if lang in by[r]["langs"]] + ([d] if len(d["langs"]) > 1 else [])
        ref = max(refs, key=lambda r: (os.path.exists(r["path"]), hits[r["sign"]][0] >= SURE, _rank(r)))
        if len(d["langs"]) > 1 and _rank(d)[0] >= _rank(ref)[0]:
            continue                                # hat schon beide Sprachen und ein mindestens so gutes Bild
        hit, n, tempo, how = hits[ref["sign"]]
        done = next((x for x in ready if _rank(x)[0] >= _rank(ref)[0]), None)
        titled = max((ref, d), key=lambda x: (bool(x["year"]) + (" " in x["title"]), len(x["title"])))
        out.append(dict(name=name(titled), ref=ref["path"], adj=d["path"], ref_text=line(ref), adj_text=line(d), sure=hit >= SURE, how=how, hit=hit, n=n, tempo=round(tempo, 6),
                        fit=int(round(100 * (1 - np.exp(-(hit / n) / 0.12)))), langs=[lang, *[x for x in ref["langs"] if x != lang]], done=done["path"] if done else "",
                        here=os.path.exists(ref["path"]) and os.path.exists(d["path"]), more=[r["path"] for r in refs if r is not ref]))
    return sorted(out, key=lambda x: (bool(x["done"]), not x["sure"], not x["here"], -x["hit"]))


def tell(p):
    """Ein Vorschlag als Text"""
    langs = " + ".join(TR.lang_name(x) for x in p["langs"])
    out = [f"{p['name']}: {langs}, Passung {p['fit']} % ({p['hit']} von {p['n']} Stellen am {p['how']})" + ("" if p["sure"] else ", unsicher"),
           f"   Bild und Originalton: {p['ref']}", f"   {TR.lang_name(p['langs'][0])}: {p['adj']}"]
    out += [f"   Auch möglich: {x}" for x in p["more"]]
    if p["done"]:
        out.append(f"   Schon fertig: {p['done']}")
    elif not p["here"]:
        out.append("   Eine der Festplatten ist gerade nicht angeschlossen.")
    return "\n".join(out)
