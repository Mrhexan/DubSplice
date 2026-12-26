"""Messstand: Wie genau liegt der Ton? Künstliche Filmpaare mit bekannten Fehlern laufen durch DubSplice, danach wird
die Schnittliste mit der Wahrheit verglichen – in Millisekunden, unabhängig von DubSplices eigener Bewertung.

    .venv/bin/python tools/genauigkeit.py                  alle Fälle
    .venv/bin/python tools/genauigkeit.py alt wandernd     nur diese
    … --saat 1,2,3   andere Zufallsfilme      --json datei   Werte speichern      --mit datei   damit vergleichen

Fälle: sauber     gute Quellen, 4,2 s fehlen
       alt        dumpfer, verrauschter Ton, MP3
       dialog     Musik und Geräusche viel leiser als die (verschiedenen) Stimmen
       aussetzer  kleine Lücken von 12, 40 und 90 ms
       wandernd   Ton driftet sägezahnartig um 90 ms, wie bei alten Aufnahmen
       filmriss   mit Video; an Klebestellen fehlen 80 bis 120 ms Bild und Ton, der Ton ist kaum vergleichbar
       bild       mit Video; der Ton der anzupassenden Datei liegt wechselnd 0/200/120 ms neben ihrem Bild
"""
import argparse
import json
import os
import re
import sys
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from dubsplice import ff, selftest as ST                  # noqa: E402
from dubsplice.pipeline import Job, run_job               # noqa: E402

SR, DUR, LEAD = 48000, 150.0, 0.3037      # krumme Werte, sonst trifft schon das 10-ms-Raster zufällig genau
CUT, CUT_LEN = 60.0, 4.2163
CASES = ("sauber", "alt", "dialog", "aussetzer", "wandernd", "bild", "filmriss")
LIMIT = 45.0            # ms: ab hier kann ein Versatz bei Dialogen auffallen


def band(x, lo, hi):
    F = np.fft.rfft(x)
    f = np.fft.rfftfreq(len(x), 1 / SR)
    return np.fft.irfft(F * ((f >= lo) & (f <= hi)), len(x)).astype(np.float32)


def score(rng):
    """Musik (Akkorde mit Obertönen), Geräusche und Raumton – in beiden Fassungen gleich."""
    n = int(DUR * SR)
    x = np.zeros(n, np.float32)
    t = 0.0
    while t < DUR:
        d = rng.uniform(0.4, 2.5)
        if rng.random() < 0.75:
            a = int(t * SR)
            m = min(n - a, int(d * 1.5 * SR))
            loud = rng.uniform(0.4, 1.6)
            tt = np.arange(m) / SR
            for f in rng.choice([98, 110, 131, 147, 165, 196, 220, 262, 330, 392], 3, replace=False):
                f = f * rng.uniform(0.995, 1.005)
                for k in range(1, 7):
                    x[a:a + m] += (loud * 0.05 / k * np.sin(2 * np.pi * f * k * tt + rng.uniform(0, 6))
                                   * np.exp(-tt * (0.8 + 0.4 * k)) * np.minimum(1, tt / 0.01)).astype(np.float32)
        t += d
    for _ in range(int(DUR * 1.5)):
        a, m = int(rng.uniform(0, DUR - 1) * SR), int(rng.uniform(0.03, 0.4) * SR)
        x[a:a + m] += (rng.standard_normal(m) * np.exp(-np.arange(m) / (m / 4)) * rng.uniform(0.03, 0.15)).astype(np.float32)
    return x + band(rng.standard_normal(n), 60, 3000) * 0.004


def voice(rng, gaps):
    """Sprecher: stimmhafte Silben mit wandernder Tonhöhe; gleiche Einsätze, andere Stimme."""
    n = int(DUR * SR)
    x = np.zeros(n, np.float32)
    t = 1.0
    f0 = rng.uniform(95, 220)
    # Dialog kommt szenenweise: 6 bis 15 s Gespräch, dann 3 bis 10 s nur Musik und Geräusche
    talk, on = [], False
    while len(talk) < DUR + 1:
        on = not on
        talk += [on] * int(gaps.integers(6, 16) if on else gaps.integers(3, 11))
    while t < DUR - 2:
        ln, gap = gaps.uniform(0.12, 0.45) * rng.uniform(0.8, 1.2), gaps.choice([0.05, 0.1, 0.9], p=[0.5, 0.35, 0.15])
        m = int(ln * SR)
        tt = np.arange(m) / SR
        ph = 2 * np.pi * np.cumsum(f0 * rng.uniform(0.85, 1.2) * (1 + rng.uniform(-0.2, 0.2) * tt / ln)) / SR
        fm = rng.uniform(400, 2500)
        s = sum(np.sin(k * ph) * np.exp(-((k * f0 - fm) / 900) ** 2) for k in range(1, 22))
        if talk[int(t)]:
            x[int(t * SR):int(t * SR) + m] += (0.05 * s * np.minimum(1, np.minimum(tt / 0.02, (ln - tt) / 0.04))).astype(np.float32)
        t += ln + gap
    return x


def timeline(case):
    """Stützpunkte (Zeit in der anzupassenden Datei -> Zeit im Film); Sprünge sind fehlende Teile."""
    film = [(0.0, CUT), (CUT + CUT_LEN, DUR)]
    if case == "aussetzer":
        film, a = [], 0.0
        for at, ln in ((30.0, 0.012), (CUT, CUT_LEN), (95.0, 0.040), (125.0, 0.090)):
            film.append((a, at))
            a = at + ln
        film.append((a, DUR))
    if case == "filmriss":
        film, a = [], 0.0
        for at, ln in ((21.0, 0.08), (40.0, 0.12), (CUT, CUT_LEN), (85.0, 0.08), (103.0, 0.08), (128.0, 0.12)):
            film.append((a, at))
            a = at + ln
        film.append((a, DUR))
    S, F, s = [], [], LEAD
    for a, b in film:
        S += [s, s + b - a - 1e-6]
        F += [a, b - 1e-6]
        s += b - a
    S, F = np.array(S), np.array(F)
    if case in ("wandernd", "bild"):        # Datei läuft unmerklich zu langsam und springt dann zurück
        g = np.arange(0, s, 0.05)
        f = np.interp(g, S, F)
        extra = 0.09 * ((g % 50.0) / 50.0) if case == "wandernd" else \
            np.interp(g, [0, 45, 45.05, 100, 100.05, s], [0, 0.03, 0.2, 0.25, 0.12, 0.17])
        # Ton um „extra“ später in der Datei: an Dateizeit g steht der Film von g - extra
        f = np.interp(g - extra, S, F)
        keep = np.maximum.accumulate(f) <= f + 1e-9
        S, F = g[keep], f[keep]
    return S, F, s


def frames(rng_seed, times):
    """Kleine Bilder mit Kameraschnitten; Zeit < 0 = schwarz."""
    r = np.random.default_rng(rng_seed)
    cuts = [0.0]
    while cuts[-1] < DUR:
        cuts.append(cuts[-1] + r.uniform(1.5, 5))
    par = [(r.uniform(80, 170), r.uniform(0.05, 0.3, (4, 2)), r.uniform(0, 6, 4), r.uniform(-1.5, 1.5, 4),
            r.uniform(20, 45, 4)) for _ in cuts]
    yy, xx = np.mgrid[0:36, 0:64].astype(np.float32)
    for t in times:
        if t < 0:
            yield np.zeros((36, 64), np.uint8).tobytes()
            continue
        i = int(np.searchsorted(cuts, t, "right")) - 1
        base, fr, ph, v, amp = par[i]
        img = np.full((36, 64), base, np.float32)
        for k in range(4):
            img += amp[k] * np.sin(fr[k, 0] * xx + fr[k, 1] * yy + ph[k] + v[k] * (t - cuts[i]))
        yield np.clip(img, 0, 255).astype(np.uint8).tobytes()


def write_video(path, audio, imgs):
    import subprocess
    p = subprocess.Popen([ff.FFMPEG, "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "gray", "-s", "64x36", "-r", "25",
                          "-i", "pipe:0", "-i", audio, "-map", "0:v", "-map", "1:a", "-vf", "scale=320:180", "-c:v",
                          "libx264", "-preset", "ultrafast", "-crf", "28", "-pix_fmt", "yuv420p", "-c:a", "copy", path],
                         stdin=subprocess.PIPE, **ff._POPEN_KW)
    for b in imgs:
        p.stdin.write(b)
    p.stdin.close()
    if p.wait():
        raise RuntimeError("Testvideo konnte nicht geschrieben werden")


def build(case, seed, tmp):
    rng = np.random.default_rng([seed, CASES.index(case)])
    me = score(rng) * ({"dialog": 0.5, "filmriss": 0.2}.get(case, 1.0))
    gaps = int(rng.integers(1 << 30))
    en = me + voice(rng, np.random.default_rng(gaps))
    de = me + voice(rng, np.random.default_rng(gaps))
    S, F, total = timeline(case)
    s = np.arange(int(total * SR)) / SR
    de = np.where(s < S[0], 0, np.interp(np.interp(s, S, F) * SR, np.arange(len(de)), de)).astype(np.float32)
    codec, ext = ["-c:a", "ac3", "-b:a", "192k"], "ac3"
    if case in ("alt", "bild", "filmriss"):
        en = band(en, 90, 5500) + rng.standard_normal(len(en)).astype(np.float32) * 0.006
        de = np.tanh(band(de, 60, 8000) * 1.6) * 0.5 + rng.standard_normal(len(de)).astype(np.float32) * 0.009
        codec, ext = ["-c:a", "libmp3lame", "-b:a", "96k"], "mp3"
    p = [os.path.join(tmp, f"{x}.{ext}") for x in ("en", "de")]
    for path, x in zip(p, (en, de)):
        ST._enc(np.stack([x, x], 1), 2, path, codec)
    if case in ("bild", "filmriss"):
        v = [os.path.join(tmp, x + ".mkv") for x in ("en", "de")]
        fs = int(rng.integers(1 << 30))
        s0, f0, _ = timeline("filmriss" if case == "filmriss" else "sauber")
        tv = np.arange(int(total * 25)) / 25
        write_video(v[0], p[0], frames(fs, np.arange(int(DUR * 25)) / 25))
        write_video(v[1], p[1], frames(fs, np.where(tv < LEAD, -1, np.interp(tv, s0, f0))))
        p = v
    return p, S, F


def measure(arg):
    case, seed = arg
    t0 = time.time()
    with tempfile.TemporaryDirectory(prefix="dubsplice_mess_") as tmp:
        (en, de), S, F = build(case, seed, tmp)
        # Verzögerung durch die Kodierung zählt nicht als Fehler von DubSplice: beide Dateien haben dieselbe
        dbg = []
        job = Job(en_path=en, en_track=0, de_path=de, de_track=0, out_dir=os.path.join(tmp, "out"), mux_mkv=False,
                  fmt="FLAC (verlustfrei, empfohlen)", speech_cuts=False, review=False, previews=False, save_project=False,
                  tv_recording=False,
                  tempo_auto=case != "filmriss")      # so viele Risse in so kurzer Zeit sähen sonst wie ein anderes Tempo aus
        try:
            r = run_job(job, lambda m: None, lambda d: None, debug=dbg.append, ask=lambda q: True)
        except RuntimeError as e:
            if "Keine Übereinstimmung" not in str(e):
                raise
            return dict(case=case, seed=seed, failed=True, secs=time.time() - t0)
    ratio = float(r["res"]["ratio"])
    t = np.arange(0.5, DUR - 0.5, 0.05)
    err, wrong, ref = [], 0, 0
    segs = r["segments"]
    for x in t:
        s = next((s for s in segs if s["a"] <= x < s["b"]), None)
        if s is None or s["src"] != "de":
            ref += 1
            continue
        i = int(np.searchsorted(F, x))
        in_gap = 0 < i < len(F) and F[i] - F[i - 1] > 0.005 and S[i] - S[i - 1] < 0.06 and F[i] - F[i - 1] > 2 * (S[i] - S[i - 1])
        true = np.interp(x, F, S)
        e = abs((x + s["d"]) / ratio - true) * 1000
        if in_gap and F[i] - F[i - 1] > 1.0:
            wrong += 1              # Stelle gibt es in dieser Fassung gar nicht
        else:
            err.append(e)
    err = np.array(err) if err else np.array([np.nan])
    pts = [m for m in dbg if re.search(r"\[Fein\] Bereich \d+: Messpunkt", m)]
    return dict(case=case, seed=seed, corr=float(np.median([float(m.split("Korrelation")[1].split()[0]) for m in dbg
                                                            if "[Versatz]" in m and "Korrelation" in m and "→" in m] or [0])),
                median=float(np.median(err)), p95=float(np.percentile(err, 95)), worst=float(err.max()),
                late=float((err > LIMIT).mean() * 100), ref=ref * 0.05, wrong=wrong * 0.05, n_seg=len(segs),
                pts=len(pts), good=sum("verworfen" not in m for m in pts), secs=time.time() - t0)


def summary(rows):
    out = {}
    for c in CASES:
        x = [r for r in rows if r["case"] == c and not r.get("failed")]
        if x:
            out[c] = {k: float(np.mean([r[k] for r in x])) for k in ("median", "p95", "late", "ref", "wrong", "n_seg", "pts", "good", "corr")}
            out[c]["worst"] = max(r["worst"] for r in x)
    return out


def main():
    ap = argparse.ArgumentParser(description="Genauigkeit an Testfilmen messen")
    ap.add_argument("faelle", nargs="*", metavar="fall", help=", ".join(CASES))
    ap.add_argument("--saat", default="1,2,3")
    ap.add_argument("--json")
    ap.add_argument("--mit")
    a = ap.parse_args()
    bad = set(a.faelle) - set(CASES)
    if bad:
        ap.error("Unbekannter Fall: " + ", ".join(sorted(bad)))
    todo = [(c, int(s)) for c in (a.faelle or CASES) for s in a.saat.split(",")]
    with ProcessPoolExecutor(max(1, min(5, (os.cpu_count() or 4) // 2))) as ex:
        rows = list(ex.map(measure, todo))
    new = summary(rows)
    old = {}
    if a.mit:
        with open(a.mit, encoding="utf-8") as f:
            old = summary(json.load(f))
    cols = (("Median ms", "median", 1), ("95 % ms", "p95", 1), ("max ms", "worst", 0), (f">{LIMIT:.0f} ms %", "late", 0),
            ("Referenz s", "ref", 1), ("falsch s", "wrong", 1), ("Stücke", "n_seg", 1))
    print(f"{'':11}" + "".join(f"{n:>17}" if old else f"{n:>12}" for n, _, _ in cols) + "   Messpunkte")
    for c, v in new.items():
        o = old.get(c)
        cell = lambda k, d: (f"{o[k]:.{d}f} → " if o else "") + f"{v[k]:.{d}f}"
        print(f"{c:11}" + "".join(f"{cell(k, d):>17}" if old else f"{cell(k, d):>12}" for _, k, d in cols)
              + "   " + (f"{o['good']:.0f}/{o['pts']:.0f} → " if o else "") + f"{v['good']:.0f}/{v['pts']:.0f}   (Korrelation {v['corr']:.2f})")
    for r in rows:
        if r.get("failed"):
            print(f"{r['case']} (Saat {r['seed']}): keine Übereinstimmung gefunden, zählt oben nicht mit")
    print(f"({len(rows)} Läufe, je {np.mean([r['secs'] for r in rows]):.0f} s)")
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump(rows, f)


if __name__ == "__main__":
    main()
