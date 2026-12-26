"""Filmbestand: Ordner und Festplatten einlesen, Pfade, Spuren und einen kleinen Fingerabdruck des Tons merken und daraus Paare vorschlagen, die zusammen
einen Film mit beiden Tonspuren ergeben.

Alles liegt in einer SQLite-Datei im Einstellungsordner und verlässt den Rechner nicht. Filme werden nur gelesen. Eine abgezogene Festplatte bleibt im
Bestand und lässt sich weiter durchsuchen.

Der Fingerabdruck ist der Klangverlauf in acht Lagen, zehn Werte je Sekunde (rund 0,4 MB je Film). Verglichen werden 60 Stellen: Landen zwei aufeinander
folgende 10-s-Stücke beim selben Versatz, ist es gemeinsamer Ton. An 36 echten Dateien kamen zusammengehörige auf 10 bis 24 Treffer, fremde auf höchstens 2."""
import contextlib
import html
import json
import os
import re
import shutil
import sqlite3
import threading
import time
from concurrent.futures import as_completed, ThreadPoolExecutor

import numpy as np

from .season import episode_key
from . import analysis as A, bluray as BR, branding as B, cache as CA, dvd as D, ff, imdb as IM, library as LI, quality as QL, translate as TR

HZ, BANDS = 10, 8
PIECE, SPOTS, BACK = 10, 60, 900        # s je Stück, geprüfte Stellen, so weit darf der Versatz reichen (s)
SURE, MAYBE = 4, 3                      # Treffer von 60
PAL = 25025 / 24000
SHORT = 1200                            # s: Kürzeres ist kein Film
LENGTHS, LENGTHS_YEAR = 0.12, 0.45      # so weit dürfen die Laufzeiten auseinanderliegen, die zweite Zahl bei gleichem Jahr
LONGER = 60                             # s: ab diesem Vorsprung gilt eine Fassung als länger
DAMAGED = "beschädigt"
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
        create table if not exists same(a text, b text, how text, hit integer, n integer, tempo real, primary key(a, b, how));
        create table if not exists meta(key text primary key, value text);""")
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
    """Filme und Serienfolgen eines Ordners in jeder Tiefe: Dateien und ganze DVD- und Blu-ray-Ordner. Verweise und Testclips bleiben weg."""
    out, root = [], os.path.realpath(folder)
    for d, subs, fs in os.walk(root):
        up = {s.upper(): s for s in subs}
        if "VIDEO_TS" in up or "BDMV" in up:
            out.append(d)
            subs[:] = []
            continue
        subs[:] = sorted(s for s in subs if not s.startswith((".", "_", "$")) and s.upper() != "SYSTEM VOLUME INFORMATION")
        for n in fs:
            p = os.path.join(d, n)
            if os.path.splitext(n)[1].lower() in LI.VIDEO_EXT and not n.startswith(".") and "_Testclip" not in n and not re.search(r"(?i)(^|[ ._-])sample([ ._-]|$)", n) \
                    and not os.path.islink(p) and not re.fullmatch(r"(?i)(vts_\d\d_\d|video_ts)\.vob|\d{5}\.m2ts", n):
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
    """(Klangverlauf als int8[Zeit, 8], Zahl der Lesefehler, gelesene Länge in s). Jede Datei wird nur einmal gelesen."""
    st, xs = ff.PCMStream(ff.decode_cmd(source, 0, A.AN_SR, mono=True), 1, 1), []
    try:
        while not st.eof:
            xs.append(st._pull(A.AN_SR * 60)[:, 0])
    finally:
        st.close()
    x = np.concatenate(xs)
    if len(x) < 4 * PIECE * A.AN_SR:
        raise RuntimeError("Der Ton lässt sich nicht lesen.")
    bad = sum("non monotonically" not in t and "Last message repeated" not in t for t in st.errors().splitlines() if t.strip())
    F = A.features(x)
    k = A.FPS // HZ
    n = len(F) // k
    return np.clip(np.round(F[:n * k].reshape(n, k, BANDS, -1).mean((1, 3)) * 12), -127, 127).astype(np.int8), bad, len(x) / A.AN_SR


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
        r["print"], bad, secs = sound_print(src)
        if os.path.isfile(path) and (bad >= 20 or secs < 0.97 * info["duration"] - 5):
            r["note"] = DAMAGED + (f": {ff.fmt_time(info['duration'] - secs, ms=False)} fehlen am Ende" if secs < 0.97 * info["duration"] - 5 else f": mindestens {bad} Lesefehler im Ton")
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
    return f"{name(x)}: {'BESCHÄDIGT, ' if (x.get('note') or '').startswith(DAMAGED) else ''}{picture(x)}, {ff.fmt_time(x['dur'] or 0, ms=False)}, Ton: {langs}"


def picture(x):
    codec = {"mpeg2video": "MPEG-2", "mpeg4": "MPEG-4", "hevc": "HEVC", "h264": "H.264", "vc1": "VC-1"}.get(x["codec"], x["codec"].upper())
    return (f"{x['height']}p {codec}" if x["height"] else "kein Bild") + (" (DVD)" if x["codec"] == "mpeg2video" and not x["rate"] else "")


def film(path):
    """Ein Film des Bestands oder None"""
    with _open() as c:
        r = c.execute("select path, dur, title, year from films where path = ?", (path,)).fetchone()
    return dict(r) if r else None


def search(words=""):
    """Bestand durchsuchen, auch abgezogene Festplatten: [dict(path, text, here)]"""
    ws = words.lower().split()
    with _open() as c:
        fs = _films(c)
    from . import advice
    off, state = advice.hidden(), dict(done="erledigt", no="unerwünscht")
    out = [dict(path=x["path"], text=line(x) + (f" ({state[off[x['sign']]]})" if x["sign"] in off else ""), off=x["sign"] in off, here=os.path.exists(x["path"])) for x in fs]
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
    ka, kb = episode_key(a["path"]), episode_key(b["path"])
    if ka and kb and ka != kb or bool(ka) != bool(kb) and (ka or kb)[0] and max(a["dur"], b["dur"]) < 4200:     # Folgen einer Serie sind alle gleich lang
        return False
    gap = min(abs(a["dur"] * r / b["dur"] - 1) for r in (1.0, PAL, 1 / PAL))
    return gap <= (LENGTHS_YEAR if a["year"] and a["year"] == b["year"] else LENGTHS)


def _rank(x):
    """Wie gut ist das Bild? Größe zuerst, dann Datenrate (neue Verfahren brauchen weniger)."""
    h = x["height"] or 0
    return (h // 100, (x["rate"] or 6e6) * {"hevc": 2, "av1": 2.5, "h264": 1.5}.get(x["codec"], 1))


def _known(c):
    return {(r["a"], r["b"], r["how"]): (r["hit"], r["n"], r["tempo"]) for r in c.execute("select * from same")}


def _measure(c, want, old, got, say):
    """Paare [(a, b)] am Ton vergleichen, Bekanntes nicht noch einmal. Füllt got[(Kennung a, Kennung b)] = (Treffer, geprüft, Tempo, "Ton")"""
    by_ref, count = {}, 0
    for r, d in want:
        k = (r["sign"], d["sign"], "Ton")
        if k in old:
            got[k[:2]] = (*old[k], "Ton")
        else:
            by_ref.setdefault(r["sign"], (r, []))[1].append(d)
            count += 1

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
            say(n / count, f"{n} von {count} möglichen Paaren am Ton verglichen")


def _unique(fs):
    """Derselbe Inhalt an zwei Orten zählt einmal, der erreichbare Ort zuerst"""
    one = {}
    for x in fs:
        if x["print"] is not None and x["dur"] and (x["sign"] not in one or not os.path.exists(one[x["sign"]]["path"])):
            one[x["sign"]] = x
    return list(one.values())


def pairs(lang="de", say=lambda f, t: None, eye=False):
    """Welche Dateien ergeben zusammen einen Film mit der Sprache lang und dem Originalton?
    Rückgabe: [dict(name, ref, adj, ref_text, adj_text, fit, sure, how, tempo, done, here, more)], das Sicherste zuerst."""
    from . import advice
    off = advice.hidden()
    with _open() as c:
        fs = [x for x in _unique(_films(c, True)) if x["sign"] not in off]
        dub = [x for x in fs if lang in x["langs"]]
        rest = [x for x in fs if lang not in x["langs"] and x["langs"]]
        both = [x for x in dub if len(x["langs"]) > 1]
        want = [(r, d) for d in dub for r in rest + [b for b in both if b is not d] if _lengths(r, d)]
        if len(want) > MANY:
            want = [(r, d) for r, d in want if not (r["year"] and d["year"]) or abs(int(r["year"]) - int(d["year"])) <= 2]
        film = {x["sign"]: (_title(x) or {}).get("id") for x in fs}                # gleiche IMDb-Nummer: auch vergleichen, wenn die Längen weit auseinanderliegen
        same = {(r["sign"], d["sign"]) for d in dub for r in rest if film[r["sign"]] and film[r["sign"]] == film[d["sign"]] and 0.6 < r["dur"] / d["dur"] < 1.6}
        asked, by_sign = {(r["sign"], d["sign"]) for r, d in want}, {x["sign"]: x for x in fs}
        want += [(by_sign[r], by_sign[d]) for r, d in sorted(same - asked)]
        old, got = _known(c), {}
        _measure(c, want, old, got, lambda f, t: say(0.9 * f, t))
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
    for k in same:                              # derselbe Film, am Ton aber nicht zu erkennen: vorschlagen, doch als unsicher
        if got.get(k, (0,))[0] < MAYBE:
            v = got.get(k, (0, 1, 1.0))
            got[k] = (v[0], v[1], v[2], "IMDb")
    by = {x["sign"]: x for x in fs}
    out = []
    for d in dub:
        hits = {r: v for (r, q), v in got.items() if q == d["sign"] and (v[0] >= MAYBE or v[3] == "IMDb")}
        refs = sorted((by[r] for r in hits if lang not in by[r]["langs"]), key=_rank, reverse=True)
        if not refs:
            continue
        ready = [by[r] for r in hits if lang in by[r]["langs"]] + ([d] if len(d["langs"]) > 1 else [])
        ref = max(refs, key=lambda r: (os.path.exists(r["path"]), not (r["note"] or "").startswith(DAMAGED), hits[r["sign"]][0] >= SURE, _rank(r)))
        if len(d["langs"]) > 1 and _rank(d)[0] >= _rank(ref)[0]:
            continue                                # hat schon beide Sprachen und ein mindestens so gutes Bild
        hit, n, tempo, how = hits[ref["sign"]]
        done = next((x for x in ready if _rank(x)[0] >= _rank(ref)[0]), None)
        titled = max((ref, d), key=lambda x: (bool(x["year"]) + (" " in x["title"]), len(x["title"])))
        known = _title(titled) or _title(d) or _title(ref)
        out.append(dict(name=f"{known['title']} ({known['year']})" if known else name(titled), also=[t for t in dict.fromkeys((known["de"], known["orig"])) if t and t != known["title"]] if known else [], ref=ref["path"], adj=d["path"], ref_text=line(ref), adj_text=line(d), sure=hit >= SURE and how != "IMDb", how=how, hit=hit, n=n, tempo=round(tempo, 6),
                        fit=int(round(100 * (1 - np.exp(-(hit / n) / 0.12)))), warn=[f"{os.path.basename(x['path'])} ist {x['note']}" for x in (ref, d) if (x["note"] or "").startswith(DAMAGED)], langs=[lang, *[x for x in ref["langs"] if x != lang]], done=done["path"] if done else "",
                        here=os.path.exists(ref["path"]) and os.path.exists(d["path"]), more=[r["path"] for r in refs if r is not ref]))
    return sorted(out, key=lambda x: (bool(x["done"]), not x["sure"], not x["here"], -x["hit"]))


def _title(x):
    from . import tidyname as TN
    k = TN.film_of(x["path"])                       # beim Umbenennen bestätigt, das zählt mehr als jede Suche
    if k:
        return IM.by_id(k["id"]) or dict(id=k["id"], title=k["title"], orig=k["title"], de=k["title"], year=k["year"], mins=None)
    return IM.lookup(x["title"], x["year"], x["dur"])


def tell(p):
    """Ein Vorschlag als Text"""
    langs = " + ".join(TR.lang_name(x) for x in p["langs"])
    out = [f"{p['name']}{' / ' + ' / '.join(p['also']) if p['also'] else ''}: {langs}, " + ("gleiche IMDb-Nummer, am Ton nicht zu erkennen" if p["how"] == "IMDb" else f"Passung {p['fit']} % ({p['hit']} von {p['n']} Stellen am {p['how']})") + ("" if p["sure"] else ", unsicher"),
           f"   Bild und Originalton: {p['ref']}", f"   {TR.lang_name(p['langs'][0])}: {p['adj']}"]
    out += [f"   Auch möglich: {x}" for x in p["more"]] + [f"   Achtung: {x}" for x in p["warn"]]
    if p["done"]:
        out.append(f"   Schon fertig: {p['done']}")
    elif not p["here"]:
        out.append("   Eine der Festplatten ist gerade nicht angeschlossen.")
    return "\n".join(out)


# ---------------------------------------------------------------------------- Fassungen desselben Films
SOUND = {"truehd": 5, "flac": 5, "dts": 4, "eac3": 3, "ac3": 3, "aac": 2, "opus": 2, "mp2": 1, "mp3": 1}


def versions(say=lambda f, t: None):
    """Welche Dateien sind Fassungen desselben Films, und was kann welche am besten?
    Rückgabe: [dict(name, films=[dict(path, text, best=[…], warn, here)], tips=[Text])], nur Filme mit mindestens zwei verschiedenen Dateien"""
    words = lambda x: LI._words(x["title"])
    with _open() as c:
        # was vom angeschlossenen Ort verschwunden ist, zählt nicht mehr mit; abgezogene Festplatten schon
        everything = [x for x in _films(c, True) if os.path.exists(x["path"]) or not os.path.isdir(x["place"])]
        fs = _unique(everything)
        want, old, got = [], _known(c), {}
        for i, a in enumerate(fs):
            for b in fs[:i]:                        # Name oder Jahr müssen passen. Paare mit ganz anderem Namen kennt der Bestand schon aus den Vorschlägen
                if (words(a) & words(b) or a["year"] and a["year"] == b["year"]) and _lengths(a, b):
                    want.append((a, b) if a["sign"] < b["sign"] else (b, a))
        for a, b in want:                           # schon einmal in der anderen Richtung verglichen?
            if (a["sign"], b["sign"], "Ton") not in old and (b["sign"], a["sign"], "Ton") in old:
                hit, n, t = old[b["sign"], a["sign"], "Ton"]
                old[a["sign"], b["sign"], "Ton"] = (hit, n, 1 / t)
        _measure(c, want, old, got, say)
        for (a, b, how), v in old.items():
            if v[0] >= (1 if how == "Bild" else SURE):
                got[a, b] = (*v, how)
    root = {x["sign"]: x["sign"] for x in fs}

    def top(k):
        while root[k] != k:
            k = root[k]
        return k
    tempo = {}
    for (a, b), v in got.items():
        if v[0] >= SURE and a in root and b in root:
            root[top(a)] = top(b)
            tempo[a, b] = v[2]
    groups = {}
    for x in fs:
        groups.setdefault(top(x["sign"]), []).append(x)
    out = []
    for g in groups.values():
        if len(g) < 2:
            continue
        pal = {x["sign"]: x["dur"] for x in g}                      # Laufzeit im Tempo der ersten Datei, sonst wirkt PAL kürzer
        for (a, b), t in tempo.items():
            if a in pal and b in pal and abs(t - 1) > 0.01:
                slow, fast = (a, b) if t > 1 else (b, a)
                if pal[fast] == next(x["dur"] for x in g if x["sign"] == fast):
                    pal[fast] *= PAL
        good = [x for x in g if not (x["note"] or "").startswith(DAMAGED)] or g
        longest, sharp = max(good, key=lambda x: pal[x["sign"]]), max(good, key=_rank)
        tone = lambda x: max(((a["channels"] or 0) >= 6, SOUND.get(a["codec"], 1), a["channels"] or 0) for a in x["audio"])
        sound = max(good, key=tone)
        best = {x["sign"]: [] for x in g}
        second = sorted((pal[x["sign"]] for x in good), reverse=True)
        if len(second) > 1 and second[0] - second[1] > LONGER:
            best[longest["sign"]].append(f"am längsten (+{ff.fmt_time(second[0] - second[1], ms=False)})")
        if len({_rank(x) for x in good}) > 1:
            best[sharp["sign"]].append("bestes Bild")
        if len({tone(x) for x in good}) > 1:
            best[sound["sign"]].append("bester Ton")
        tips = []
        if longest is not sharp and best[longest["sign"]] and any("längsten" in b for b in best[longest["sign"]]):
            tips.append("Die längste Fassung hat nicht das beste Bild. Mit „Lange Fassung“ lassen sich ihre zusätzlichen Szenen einsetzen.")
        for x in g:
            if (x["note"] or "").startswith(DAMAGED):
                tips.append(f"{os.path.basename(x['path'])} ist {x['note']}." + (f" Besser: {sharp['path']}" if sharp is not x else ""))
        named = max(g, key=lambda x: (bool(x["year"]) + (" " in x["title"]), len(x["title"])))
        copies = lambda x: [y["path"] for y in everything if y["sign"] == x["sign"] and y["path"] != x["path"]]
        wins = lambda x: [k for k, w in (("long", "am längsten"), ("picture", "bestes Bild"), ("sound", "bester Ton")) if any(b.startswith(w) for b in best[x["sign"]])]
        out.append(dict(name=name(named), tips=tips, films=[dict(path=x["path"], text=line(x), best=best[x["sign"]], wins=wins(x), here=os.path.exists(x["path"]), copies=copies(x), dur=x["dur"] or 0, same_speed=pal[x["sign"]] or 0,
                                                                picture=picture(x), rate=x["rate"] or 0, size=x["size"] or 0, bad=(x["note"] or "").startswith(DAMAGED),
                                                                sound=[dict(lang=TR.lang_name(a["lang"]) if a["lang"] else "unbekannt", ch={1: "Mono", 2: "Stereo", 6: "5.1", 8: "7.1"}.get(a["channels"], "")) for a in x["audio"]])
                                                           for x in sorted(g, key=_rank, reverse=True)]))
    return sorted(out, key=lambda g: (not g["tips"], g["name"].lower()))


def tell_versions(g):
    out = [g["name"]]
    for x in g["films"]:
        out.append(f"   {x['path']}" + ("" if x["here"] else "  (nicht angeschlossen)") + f"\n      {x['text']}" + (f"  →  {', '.join(x['best'])}" if x["best"] else "") + (f"\n      Dieselbe Datei noch einmal: {', '.join(x['copies'])}" if x["copies"] else ""))
    return "\n".join(out + [f"   Tipp: {t}" for t in g["tips"]])


# ---------------------------------------------------------------------------- Von selbst
def add(path):
    """Einen eben fertigen Film aufnehmen, wenn es schon einen Bestand gibt."""
    p = os.path.realpath(path)
    known = places()
    if not known or not os.path.isfile(p):
        return False
    place = max((x["path"] for x in known if p.startswith(x["path"].rstrip(os.sep) + os.sep)), key=len, default=None)
    r = _read_one(p, False)
    with _open() as c:
        if place is None:
            place = os.path.dirname(p)
            c.execute("insert or ignore into places values(?, ?)", (place, time.time()))
        _put(c, r, place)
    return True


def news(lang="de", say=lambda f, t: None):
    """Bekannte Ordner auffrischen und nur melden, was seit dem letzten Mal neu passt. Rückgabe: [Vorschlag]"""
    here = [p["path"] for p in places() if p["here"]]
    if here:
        read(here, lambda f, t: say(0.8 * f, t))
    now = [p for p in pairs(lang, lambda f, t: say(0.8 + 0.2 * f, t)) if p["sure"] and not p["done"]]
    key = lambda p: f"{p['ref']}|{p['adj']}"
    with _open() as c:
        row = c.execute("select value from meta where key='gesehen'").fetchone()
        seen = set(json.loads(row["value"])) if row else set()
        c.execute("insert or replace into meta values('gesehen', ?)", (json.dumps(sorted(seen | {key(p) for p in now})),))
    return [p for p in now if key(p) not in seen]


def night(ps, out_dir, work, most=20, spare=20e9, say=print):
    """Vorgeschlagene Paare nacheinander rechnen: nur sichere, die es noch nicht gibt. work(Vorschlag, Zielordner) -> dict(output, grade, light, why).
    Hört auf, wenn weniger als spare Bytes frei wären. Rückgabe: Pfad der Übersicht"""
    rows, todo = [], [p for p in ps if p["sure"] and not p["done"] and p["here"]][:most]
    for n, p in enumerate(todo, 1):
        size = _stat(p["ref"])[1] if os.path.exists(p["ref"]) else 0
        if shutil.disk_usage(out_dir).free < spare + 1.5 * size:
            rows.append((p, None, "Übersprungen: Der Speicherplatz wird knapp."))
            continue
        say(f"[{n}/{len(todo)}] {p['name']}")
        t = time.time()
        try:
            r = work(p, out_dir)
            rows.append((p, dict(r, secs=time.time() - t), ""))
        except ff.Cancelled:
            rows.append((p, None, "Abgebrochen."))
            break
        except Exception as e:      # noqa: BLE001 – ein Film darf die Nacht nicht beenden
            rows.append((p, None, ff.anon(str(e)).strip().splitlines()[0][:200] if str(e).strip() else type(e).__name__))
    esc, mins = html.escape, lambda r: f"{r['secs'] / 60:.0f} min" if r else ""
    body = "".join(f"<tr><td>{esc(p['name'])}</td><td class=n>{(r['grade'] or {}).get('total', '–') if r else '–'}</td><td>{esc(r['why'] if r else bad)}</td><td>{mins(r)}</td><td class=p>{esc(r['output'] if r else '')}</td></tr>"
                   for p, r, bad in rows)
    path = os.path.join(out_dir, f"DubSplice_Uebersicht_{time.strftime('%Y-%m-%d')}.html")
    with open(path, "w", encoding="utf-8") as f:
        f.write("<!doctype html><html lang=de><meta charset=utf-8><title>DubSplice Übersicht</title><style>body{font:16px/1.5 system-ui;margin:2rem auto;max-width:70rem;padding:0 1rem}table{border-collapse:collapse;width:100%}"
                "td,th{padding:.5rem .6rem;border-bottom:1px solid #ccc;text-align:left;vertical-align:top}.n{font-weight:700;font-size:1.2rem}.p{overflow-wrap:anywhere;font-size:.85rem}</style>"
                f"<h1>{sum(r is not None for _, r, _ in rows)} von {len(todo)} Filmen fertig</h1><table><tr><th>Film<th>Note<th>Ergebnis<th>Dauer<th>Datei</tr>{body}</table></html>")
    return path
