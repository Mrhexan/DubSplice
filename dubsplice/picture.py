"""Bildstörungen benennen: Schwarzbild, Standbild, durchlaufendes Bild alter Videobänder, wechselndes Seitenverhältnis, hochgerechnete Auflösung,
Klötzchen, doppelte und fehlende Bilder.

faults() braucht nur die kleinen Fingerabdrücke aus video.py, die ein Auftrag ohnehin rechnet. look() liest einzelne Bilder in voller Größe."""
import re
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from . import cache as CA, ff, video as VID

BLACK, STILL, ROLL = 2.0, 3.0, 0.8      # ab dieser Dauer (s) zählt ein Befund
SPOTS = 40                              # so viele Stellen im Film werden in voller Größe angesehen


def _runs(mask, least):
    e = np.flatnonzero(np.diff(np.concatenate([[0], np.asarray(mask).astype(np.int8), [0]])))
    return [(int(a), int(b)) for a, b in zip(e[::2], e[1::2]) if b - a >= least]


def _join(runs, gap):
    out = []
    for a, b in runs:
        if out and a - out[-1][1] <= gap:
            out[-1][1] = b
        else:
            out.append([a, b])
    return out


def _rolling(F):
    """Je Bild: Ist es das vorige Bild, senkrecht verschoben und oben wieder herein? So läuft das Bild bei verlorenem Gleichlauf."""
    n, h = F.shape[:2]
    out = np.zeros(n, bool)
    X = F.reshape(n, -1).astype(np.float32)
    X -= X.mean(1, keepdims=True)
    sd = np.sqrt((X * X).mean(1))
    X /= sd[:, None] * np.sqrt(X.shape[1]) + 1e-6
    lag = 2                                                     # über zwei Bilder: Fernsehmaterial zeigt jedes Bild öfter
    now = (X[lag:] * X[:-lag]).sum(1)
    best = np.full(n - lag, -1.0, np.float32)
    for s in range(1, h):
        Y = np.roll(X.reshape(n, h, -1), s, axis=1).reshape(n, -1)
        best = np.maximum(best, (X[lag:] * Y[:-lag]).sum(1))
    out[lag:] = (best > 0.8) & (best > now + 0.25) & (sd[lag:] > 8)
    return out


def faults(fp):
    """Störungen aus den Fingerabdrücken: [dict(kind, a, b)] in Sekunden der Datei. kind: black | still | roll"""
    F, t = fp["frames"], fp["times"]
    n, hz = len(F), VID.VFPS
    if n < 2 * hz:
        return []
    out = []
    X = F.reshape(n, -1)
    dark = (X.mean(1) < 24) & (X.max(1).astype(int) - X.min(1) <= 7)          # gleichmäßig dunkel: eine Nachtszene ist kein Schwarzbild
    at = lambda i: float(t[min(i, n - 1)])
    for a, b in _runs(dark, int(BLACK * hz)):
        out.append(dict(kind="black", a=at(a), b=at(b)))
    step = np.abs(F[1:].astype(np.int16) - F[:-1]).max((1, 2))
    same = np.concatenate([[False], step == 0]) & ~dark
    for a, b in _runs(same, int(STILL * hz)):
        out.append(dict(kind="still", a=at(max(0, a - 1)), b=at(b)))
    r = np.zeros(n, bool)
    for i in range(0, n, 20000):                                # in Stücken, der Film passt sonst nicht in den Speicher
        lo = max(0, i - 2)
        r[i:i + 20000] = _rolling(F[lo:i + 20000])[i - lo:]
    k = np.ones(hz) / hz                                        # mindestens jedes vierte Bild einer Sekunde wandert
    for a, b in _join(_runs(np.convolve(r, k, "same") > 0.25, int(ROLL * hz)), 2 * hz):
        out.append(dict(kind="roll", a=at(a), b=at(b)))
    return sorted(out, key=lambda x: x["a"])


# ---------------------------------------------------------------------------- einzelne Bilder in voller Größe
def _still(path, rel, w, h, t):
    """Ein Bild als Graustufen, so wie es gespeichert ist. None, wenn dort keines ist."""
    r = subprocess.run([ff.FFMPEG, "-v", "error", "-nostdin", "-ss", f"{t:.2f}", "-i", path, "-map", f"0:V:{rel}", "-an", "-sn", "-dn", "-frames:v", "1", "-vf",
                        "format=gray", "-f", "rawvideo", "pipe:1"], capture_output=True, check=False, **ff._POPEN_KW)
    return np.frombuffer(r.stdout[:w * h], np.uint8).reshape(h, w) if len(r.stdout) >= w * h else None


def bars(x, limit=26):
    """Sichtbarer Bereich eines Bildes: (oben, unten, links, rechts) oder None bei dunklem Bild."""
    if x.mean() < 30:
        return None
    rows, cols = np.flatnonzero(np.percentile(x, 98, axis=1) > limit), np.flatnonzero(np.percentile(x, 98, axis=0) > limit)
    if not len(rows) or not len(cols):
        return None
    return int(rows[0]), int(rows[-1]) + 1, int(cols[0]), int(cols[-1]) + 1


def detail(x):
    """Bis zu welchem Anteil der gespeicherten Auflösung trägt das Bild Einzelheiten? (senkrecht, 0..1), None bei weichem oder leerem Bild."""
    h, w = x.shape
    if h < 200 or w < 200:
        return None
    y = x[h // 8:h - h // 8, w // 8:w - w // 8].astype(np.float32)
    y = y - y.mean(0)
    s = (np.abs(np.fft.rfft(y * np.hanning(len(y))[:, None], axis=0)) ** 2).mean(1)
    db = 10 * np.log10(np.convolve(s, np.ones(5) / 5, "same") + 1e-9)
    f = np.linspace(0, 1, len(db))
    low, floor = db[(f > 0.02) & (f < 0.1)].mean(), db[(f > 0.93) & (f < 0.99)].mean()
    if low - floor < 25:
        return None
    # Eine Hochrechnung hinterlässt eine Kante: Darunter ist Zeichnung, darüber fast nichts mehr
    up = np.flatnonzero((db > floor + 9) & (f < 0.98))
    return float(f[up[-1]]) if len(up) else None


def blocks(x):
    """Wie deutlich sieht man das 8×8-Raster der Kompression? 1 = gar nicht."""
    d = np.abs(np.diff(x.astype(np.int16), axis=1)).mean(0).astype(np.float32)
    n = len(d) // 8 * 8
    m = d[:n].reshape(-1, 8).mean(0)
    k = int(m.argmax())
    return float(m[k] / (np.delete(m, k).mean() + 0.15))


def look(path, info=None, progress=None):
    """Einzelbilder über den Film verteilt ansehen. Rückgabe: dict(width, height, shapes=[(von, bis, Seitenverhältnis)], detail, blocks)"""
    info = info or ff.probe(path)
    v = info["video"][0]
    w, h, rel = v["width"], v["height"], v["rel"]
    dur = v.get("duration") or info["duration"] or 0.0
    ts = np.linspace(0.03, 0.95, SPOTS) * dur

    def one(t):
        if ff.CANCEL.is_set():
            raise ff.Cancelled()
        x = _still(path, rel, w, h, t)
        return None if x is None or x.mean() < 25 else (float(t), bars(x), detail(x), blocks(x))
    got = []
    with ThreadPoolExecutor(6) as ex:
        for i, r in enumerate(ex.map(one, ts)):
            if r:
                got.append(r)
            if progress:
                progress((i + 1) / len(ts))
    r = dict(width=w, height=h, shapes=[], detail=None, blocks=None)
    if not got:
        return r
    sar = v["dar"] * h / w if v.get("dar") and w and h else 1.0
    shape = [(t, (b[3] - b[2]) * sar / (b[1] - b[0])) for t, b, *_ in got if b and b[1] - b[0] > h / 3 and b[3] - b[2] > w / 3]
    same = lambda p, q: abs(p / q - 1) < 0.05
    # Dunkle Ränder einer Szene sehen aus wie Balken. Es zählt nur, was mehrmals im Film und an der Stelle zweimal nacheinander vorkommt
    shape = [x for i, x in enumerate(shape) if any(same(x[1], y[1]) for y in shape[max(0, i - 1):i] + shape[i + 1:i + 2]) and sum(same(x[1], y[1]) for y in shape) >= 4]
    for t, q in shape:
        if r["shapes"] and same(q, np.median(r["shapes"][-1][2])):
            r["shapes"][-1][1] = t
            r["shapes"][-1][2].append(q)
        else:
            r["shapes"].append([t, t, [q]])
    r["shapes"] = [(a, b, float(np.median(q))) for a, b, q in r["shapes"]]
    fine = [x[2] for x in got if x[2] is not None]
    r["detail"] = float(np.percentile(fine, 75)) if len(fine) >= 6 else None
    r["blocks"] = float(np.median([x[3] for x in got]))
    return r


# ---------------------------------------------------------------------------- in Worten
NAMES = {"black": "Schwarzbild", "still": "Standbild", "roll": "durchlaufendes Bild"}


def zero_frames(path, info=None):
    """Bilder, die das Aufnahmeprogramm verloren hat: Zahl der leeren Bild-Blöcke einer AVI-Datei. None, wenn die Datei das nicht verrät."""
    info = info or ff.probe(path)
    if not path.lower().endswith(".avi") or not info["video"]:
        return None
    r = ff.run([ff.FFPROBE, "-v", "error", "-select_streams", f"V:{info['video'][0]['rel']}", "-show_entries", "packet=size", "-of", "csv=p=0", path], check=False)
    size = [int(x) for x in re.findall(r"\d+", r.stdout)]
    return sum(x <= 16 for x in size) if size else None


def findings(who, seen=(), r=None, reference=True, dur=None):
    """Befunde als [dict(level, title, cause, advice, places)] wie in diagnose.py. who: Name der Datei im Satz, reference: Ihr Bild wird gezeigt."""
    from . import diagnose as DG
    out = []
    end = (dur or 1e9) - 90

    def add(level, title, cause, advice, places=()):
        out.append(dict(level=level, title=title, cause=cause, advice=advice, places=DG._join([(x["a"], x["b"]) for x in places])))
    of = lambda k, least=0.0: [x for x in seen if x["kind"] == k and x["b"] - x["a"] >= least]
    roll = of("roll")
    if roll:
        add(DG.LISTEN if reference else DG.INFO, f"Durchlaufendes Bild in {who}", "Das Bild wandert senkrecht durch. So sieht verlorener Gleichlauf alter Videobänder aus.",
            "Der Fehler ist fest im Bild. Nur eine andere Quelle hilft." if reference else "Nichts zu tun: Das Bild der neuen Datei kommt aus der Referenz.", roll)
    still = [x for x in of("still", 8.0) if 90 < x["a"] < end]
    if still:
        add(DG.LISTEN if reference else DG.INFO, f"Standbild in {who}", "Das Bild steht länger als 8 Sekunden völlig still. Das kann Absicht sein oder ein Aufnahmefehler.",
            "Kurz ansehen." if reference else "Nichts zu tun: Das Bild der neuen Datei kommt aus der Referenz.", still)
    black = [x for x in of("black", 8.0) if 90 < x["a"] < end]
    if black:
        add(DG.LISTEN if reference else DG.INFO, f"Langes Schwarzbild in {who}", "Mitten im Film bleibt das Bild länger als 8 Sekunden schwarz.",
            "Kurz ansehen. Fehlt dort Bild, hilft nur eine andere Quelle." if reference else "Nichts zu tun, wenn die Referenz dort ein Bild hat.", black)
    if r:
        q = [x[2] for x in r["shapes"]]
        if q and max(q) / min(q) > 1.12:
            text = " und ".join(f"{x:.2f}:1".replace(".", ",") for x in sorted({round(x, 2) for x in q})[:4])
            add(DG.INFO, f"Das Seitenverhältnis wechselt in {who}", f"Das Bild ist mal {text}. Das ist bei IMAX-Szenen Absicht, sonst oft eine zusammengesetzte Fassung.", "",
                [dict(a=a, b=b) for a, b, x in r["shapes"] if abs(x / q[0] - 1) > 0.05])
        if r["detail"] is not None and r["height"] >= 700 and r["detail"] < 0.33:
            add(DG.INFO, f"Das Bild in {who} ist vermutlich hochgerechnet", f"Gespeichert sind {r['height']} Zeilen, die Einzelheiten reichen nur für etwa {round(r['detail'] * r['height'] * 1.2, -1):.0f}.",
                "Nichts zu tun. Beim Vergleich mehrerer Quellen zählt die Zeilenzahl dann nicht.")
        if r["blocks"] is not None and r["blocks"] > 1.6:
            add(DG.INFO, f"Klötzchen im Bild in {who}", "Das Raster der Kompression ist deutlich zu sehen, die Datei ist stark komprimiert.", "Wenn möglich eine bessere Bildquelle nehmen." if reference else "")
        if r.get("faulty", 0) >= 5:
            add(DG.LISTEN if reference else DG.INFO, f"In {who} lassen sich Bilder nicht fehlerfrei lesen", f"ffmpeg meldet {r['faulty']} beschädigte Stellen im Videostrom.", "Die Datei neu besorgen oder neu auslesen." if reference else "")
        if r.get("lost"):
            add(DG.INFO, f"In {who} fehlen {r['lost']} Bilder", "Das Aufnahmeprogramm hat sie verloren und das vorige Bild stehen lassen.", "" if reference else "Nichts zu tun: DubSplice vergleicht nach Zeit, nicht nach Bildnummern.")
    return out


# ---------------------------------------------------------------------------- im Auftrag
def look_both(en_info, de_info):
    """Einzelbilder beider Fassungen nebenher ansehen. Rückgabe: Liste, die sich füllt, und der Faden dazu."""
    out = [None, None]

    def run():
        for i, x in enumerate((en_info, de_info)):
            try:
                if x["video"]:
                    r = CA.of_file(x["path"], "angesehen", lambda x=x: (lambda r: dict(r, shapes=[list(s) for s in r["shapes"]], lost=zero_frames(x["path"], x)))(look(x["path"], x)))
                    out[i] = dict(r, shapes=[tuple(s) for s in r["shapes"]])
            except Exception as e:      # noqa: BLE001 – eine Zugabe, daran scheitert kein Auftrag
                ff.dbg(f"[Bildprüfung] {e}")
    th = threading.Thread(target=run, daemon=True)
    th.start()
    return out, th


def shared(seen, segs, ratio, offs):
    """Was in beiden Fassungen an derselben Stelle zu sehen ist, gehört zum Film: aus beiden Listen streichen."""
    def ref_time(t):
        g = (t - offs[1]) * float(ratio)
        s = next((s for s in segs if s["src"] == "de" and s["a"] + s["d"] - 2 <= g <= s["b"] + s["d"] + 2), None)
        return None if s is None else g - s["d"] + offs[0]
    E, G = seen
    pairs = [(x, y) for x in E for y in G if x["kind"] == y["kind"] and (m := ref_time((y["a"] + y["b"]) / 2)) is not None and x["a"] - 3 <= m <= x["b"] + 3]
    return [x for x in E if not any(x is p for p, _ in pairs)], [y for y in G if not any(y is q for _, q in pairs)]


def job_findings(job, pics, en_info, de_info, segs, ratio, offs):
    """Befunde zum Bild beider Fassungen für die Diagnose."""
    if not pics:
        return []
    pics[1].join(60)
    fps = getattr(job, "_vfp", None) or (None, None)
    out = []
    try:
        seen = shared([faults(f) if f else [] for f in fps], segs, ratio, offs)
    except Exception as e:      # noqa: BLE001
        ff.dbg(f"[Bildprüfung] {e}")
        seen = [], []
    for i, (info, who) in enumerate(((en_info, "der Referenz"), (de_info, "der anzupassenden Fassung"))):
        if job.video_path and i == 0:
            continue
        try:
            out += findings(who, seen[i], pics[0][i], i == 0, info["duration"])
        except Exception as e:      # noqa: BLE001
            ff.dbg(f"[Bildprüfung] {e}")
    return out
