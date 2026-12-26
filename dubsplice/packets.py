"""Eine Datei von innen: Wie verteilt sich die Datenmenge über den Film, sind alle Bilder gleich lang, und wie viel ist nur Verpackung? Gelesen werden die
Paketlisten, nichts wird dekodiert."""
import json
import os
import subprocess

import numpy as np

from . import ff

STEP = 10.0             # s je Wert der Bitrate


def read(path, say=lambda f: None):
    """dict(size, dur, streams=[dict(kind, codec, lang, bytes, rate)], overhead, video=dict(rates, low, high, frames=[(Dauer in ms, Anteil)], variable))"""
    info = json.loads(ff.run([ff.FFPROBE, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", path]).stdout)
    ss = info["streams"]
    dur = float(info["format"].get("duration") or 0)
    p = subprocess.Popen([ff.FFPROBE, "-v", "error", "-show_entries", "packet=stream_index,pts_time,size", "-of", "csv=p=0", path], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, **ff._POPEN_KW)
    size = {s["index"]: 0 for s in ss}
    video = next((s["index"] for s in ss if s["codec_type"] == "video" and not (s.get("disposition") or {}).get("attached_pic")), None)
    ts, bs = [], []
    try:
        for n, x in enumerate(p.stdout):
            if n % 20000 == 0:
                if ff.CANCEL.is_set():
                    raise ff.Cancelled()
                if ts and dur:
                    say(min(1.0, ts[-1] / dur))
            a = x.strip().split(",")
            if len(a) < 3 or not a[2].isdigit():
                continue
            i, b = int(a[0]), int(a[2])
            size[i] = size.get(i, 0) + b
            if i == video and a[1] not in ("N/A", ""):
                ts.append(float(a[1]))
                bs.append(b)
    finally:
        if p.poll() is None:
            p.kill() if ff.CANCEL.is_set() else p.wait()
        p.stdout.close()
        p.wait()
    whole = os.path.getsize(path)
    r = dict(size=whole, dur=dur, overhead=max(0.0, 1 - sum(size.values()) / whole) if whole else 0.0, video=None,
             streams=[dict(kind=s["codec_type"], codec=s.get("codec_name", ""), lang=(s.get("tags") or {}).get("language", ""), bytes=size[s["index"]], rate=size[s["index"]] * 8 / dur if dur else 0.0) for s in ss])
    if len(ts) > 10:
        t, b = np.array(ts), np.array(bs, float)
        o = np.argsort(t)
        t, b = t[o] - t.min(), b[o]
        n = max(1, int(np.ceil(t[-1] / STEP)))
        per = np.bincount(np.minimum((t / STEP).astype(int), n - 1), b, n) * 8 / STEP
        if t[-1] % STEP:
            per[-1] *= STEP / (t[-1] % STEP) if t[-1] % STEP > 1 else 0
        if n > 1 and t[-1] % STEP <= 1:
            per = per[:-1]
        d = np.round(np.diff(t) * 1000, 0)
        d = d[(d > 0) & (d < 1000)]
        v, c = np.unique(d, return_counts=True)
        top = sorted(zip(c / len(d), v), reverse=True)[:5] if len(d) else []
        # 41 und 42 ms sind dasselbe: 23,976 Bilder je Sekunde lassen sich in ganzen Millisekunden nicht anders schreiben
        main = top[0][1] if top else 0
        odd = float(((np.abs(d - main) > 1.5)).mean()) if len(d) else 0.0
        r["video"] = dict(rates=[round(float(x)) for x in per], low=float(np.percentile(per, 5)), high=float(np.percentile(per, 95)), frames=[(float(v), round(float(s), 3)) for s, v in top], variable=odd > 0.02, odd=odd)
    return r


def told(r):
    """Ergebnis in Sätzen"""
    rate = lambda b: (f"{b / 1e6:.1f} Mbit/s" if b >= 1e6 else f"{b / 1000:.0f} kbit/s").replace(".", ",")
    out = [f"{r['size'] / 1e9:.2f} GB".replace(".", ",") + f", davon Verpackung {100 * r['overhead']:.1f} %".replace(".", ",") + (". Das ist viel, neu verpacken spart Platz." if r["overhead"] > 0.03 else ".")]
    kind = dict(video="Bild", audio="Ton", subtitle="Untertitel")
    for s in r["streams"]:
        if s["bytes"]:
            out.append(f"{kind.get(s['kind'], s['kind'])} {s['codec'].upper()}{' ' + s['lang'] if s['lang'] and s['lang'] != 'und' else ''}: {100 * s['bytes'] / r['size']:.0f} % der Datei, im Mittel {rate(s['rate'])}")
    v = r["video"]
    if v:
        out.append(f"Datenrate des Bildes: meist zwischen {rate(v['low'])} und {rate(v['high'])}.")
        weak = [i for i, x in enumerate(v["rates"]) if x < 0.25 * np.median(v["rates"])]
        if weak:
            out.append(f"{len(weak) * STEP:.0f} s bekommen weniger als ein Viertel der üblichen Datenmenge (dunkle oder ruhige Szenen, sonst sieht man dort Klötzchen), zum Beispiel ab " + ", ".join(ff.fmt_time(i * STEP, ms=False) for i in weak[:4]) + ".")
        main = v["frames"][0][0] if v["frames"] else 0
        out.append((f"Die Bilddauer wechselt: {100 * v['odd']:.0f} % der Bilder stehen nicht {main:.0f} ms. Schnittprogramme kommen damit oft nicht zurecht, DubSplice schon." if v["variable"] else f"Alle Bilder stehen gleich lang ({main:.0f} ms)."))
    return out
