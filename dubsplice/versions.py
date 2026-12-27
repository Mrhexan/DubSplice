"""Weitere Fassungen neben der ersten: jede für sich an die Referenz anpassen, damit Lücken füllen und auf Wunsch schlecht klingende Stellen ersetzen."""
import os
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from . import analysis as A, control as CT, ff, output as O, pipeline as P, scenes as SC


def listed(job):
    """Alle zusätzlichen Fassungen als [(Pfad, Spur)]."""
    return ([(job.de2_path, job.de2_track)] if job.de2_path else []) + [(p, int(t)) for p, t in job.de_more or ()]


def fetch(job, res, C, SR, tmp, log, T, warns, path, track, n=1, of=1):
    """Eine weitere Fassung ganz für sich an die Referenz anpassen. Rückgabe: dict(path=Spur auf der Zeitachse der Referenz,
    segs=ihre Schnittliste) oder None."""
    from dataclasses import replace
    which = "Zweite Fassung" if n == 1 else f"{n + 1}. Fassung"
    if n == 1:
        T.begin("second", which + " wird untersucht")
    name = {1: "mono", 2: "stereo", 6: "5.1", 8: "7.1"}[C]
    sub = replace(job, de_path=path, de_track=track, de2_path="", de_more=(), out_dir=os.path.join(tmp, f"fassung{n + 1}"),
                  out_name=f"fassung{n + 1}", channel_map="", manifest=False, mux_mkv=False, fmt=next(n for n in O.FORMAT_NAMES if n.startswith("FLAC")), bitrate="",
                  channels=name, sample_rate=SR, boost="", dynamics="", extra_tracks=(), subs_mode="none", adj_subs_mode="none", adj_subs_more=(), review=False,
                  previews=False, save_project=False, film_folder=False, checksum=False, container="mkv", project_file="", debug=False, chapters=False, track_title="")
    log(f"--- {which}: {os.path.basename(path)} ---")
    try:
        r = P._run_job(sub, lambda m: log("  " + m), lambda d: T.update((n - 1 + d["overall"]) / of, d["step"]), [], time.time(),
                     ask=lambda q: True)
    except ff.Cancelled:
        raise
    except Exception as e:      # noqa: BLE001
        warns.append(f"{which} konnte nicht genutzt werden: {e}")
        log(f"--- {which} nicht nutzbar ---")
        return None
    log(f"--- {which} fertig ---")
    return dict(n=n, name=which, path=r["output"], segs=r["segments"], light=r["ampel"][0])


def _take_better(job, da, res, segs, second, have, gain, log, ask=None):
    """Längere Stellen, an denen die erste Fassung schlecht und die zweite deutlich besser klingt, aus der zweiten nehmen."""
    pG = (res.get("voices") or (None, None))[1]
    with ThreadPoolExecutor(2) as ex:
        one = ex.submit(SC.measure, job.de_path, da["rel"], pG, CT.HZ, None, P.de_pre(job, res["ratio"], da))
        two = ex.submit(SC.measure, second["path"], 0)
        one, two = one.result(), two.result()
    a, b = SC.points(one), SC.points(two)
    if pG is not None:                                      # die Verständlichkeit kennt nur die erste Messung
        one["clear"][:] = np.nan
        a = SC.points(one)
    n = len(b)
    gap, low = np.full(n, np.nan), np.full(n, np.nan)
    seen = res.setdefault("_heard", {})                      # so gut klingen die Fassungen davor, auf der Zeitachse der Referenz
    seen[second["n"]] = b
    for s in segs:
        old = seen.get(s.get("alt")) if s.get("better") else None
        if (s["src"] != "de" or s.get("room") or s.get("edited_src")) and old is None:
            continue
        for i in range(max(0, int(np.ceil(s["a"] / SC.WIN - 0.5))), min(n, int(np.ceil(s["b"] / SC.WIN - 0.5)))):
            if old is not None:                             # hier läuft schon eine bessere Fassung: Diese muss sie noch einmal klar übertreffen
                if i < len(old):
                    gap[i], low[i] = b[i] - old[i] + BETTER_LEAD - BETTER_AGAIN, min(old[i], BETTER_BELOW)
                continue
            j = int(round(i + s["d"] / SC.WIN))
            if 0 <= j < len(a):
                gap[i], low[i] = b[i] - a[j], a[j]
    good = (np.nan_to_num(SC._med(gap, 1)) >= BETTER_LEAD) & (np.nan_to_num(SC._med(low, 1), nan=100) <= BETTER_BELOW)
    places = []
    for i, j in SC._runs(good, 3):
        x, y = i * SC.WIN, j * SC.WIN
        h = next(((u, v) for u, v in have if u <= x + 5 and v >= y - 5), None)
        if h:
            places.append((max(x, h[0]), min(y, h[1])))
    if ask is not None and places:              # mit Kontrolle: nichts ohne Zustimmung austauschen
        tell = lambda x, y: f"{ff.fmt_time(x, ms=False)} bis {ff.fmt_time(y, ms=False)}: {np.nanmedian(low[int(x // SC.WIN):int(np.ceil(y / SC.WIN))]):.0f} statt " \
                            f"{np.nanmedian(b[int(x // SC.WIN):int(np.ceil(y / SC.WIN))]):.0f} Punkte"
        flip = lambda t: " → ".join((t.split(": ")[0] + ": jetzt " + t.split(": ")[1].split(" statt ")[0], "dann " + t.split(" statt ")[1]))
        if len(places) <= 5:
            places = [p for p in places if ask(f"Die {second['name'][0].lower() + second['name'][1:]} klingt hier deutlich besser:\n\n{flip(tell(*p))}\n\nDiese Stelle daraus nehmen?")]
        elif not ask(f"Die {second['name'][0].lower() + second['name'][1:]} klingt an {len(places)} Stellen deutlich besser:\n\n" + "\n".join(flip(tell(*p)) for p in places[:12]) + "\n\nAlle diese Stellen daraus nehmen?"):
            places = []
    out, sec = [dict(s) for s in segs], 0.0
    for x, y in places:
        new = []
        for s in out:
            u, v = max(x, s["a"]), min(y, s["b"])
            if (s["src"] != "de" and not s.get("better")) or s.get("room") or v - u < 5:
                new.append(s)
                continue
            u, v = (u, v) if s.get("better") else (CT.pause_near(pG, t + s["d"], 4.0) - s["d"] if s["a"] + 1 < t < s["b"] - 1 else t for t in (u, v))
            plain = {k: z for k, z in s.items() if k not in ("check", "bridge", "level_jump", "moved_in", "moved_out")}
            if u > s["a"]:
                new.append(dict(s, b=u))
            if new and new[-1].get("better") and abs(new[-1]["b"] - u) < 1e-6:          # dieselbe Aufnahme läuft einfach weiter
                new[-1]["b"] = v
            else:
                new.append(dict({k: z for k, z in plain.items() if k != "d"}, src="en", key=None, a=u, b=v, alt=second["n"], better=True, gain=gain, xf=0.06))
            if v < s["b"]:
                new.append(dict(plain, a=v, xf=0.06))
            sec += v - u
        out = new
    if sec:
        res["better"] = [(s["a"], s["b"]) for s in out if s.get("better")]
        log(f"Bessere Aufnahme: An {len(res['better'])} Stelle(n), zusammen {sec:.0f} s, klingt die {second['n'] + 1}. Fassung deutlich besser und wird genommen ("
            + ", ".join(ff.fmt_time(x, ms=False) for x, _ in res["better"][:8]) + ").")
    else:
        log(f"Bessere Aufnahme: Aus der {second['n'] + 1}. Fassung wird nichts genommen, weil sie nirgends deutlich besser klingt oder du es nicht wolltest.")
    return out


HOLE_MIN = 0.2                           # s: kürzere Aussetzer fallen nicht auf, ein Wechsel der Aufnahme schon eher
BETTER_AGAIN = 10                        # Punkte: so viel besser muss eine dritte Fassung klingen als eine schon gewählte zweite
BETTER_LEAD, BETTER_BELOW = 25, 75       # Punkte (scenes.points): so viel besser muss die zweite klingen, so schlecht die erste


def splice(job, da, res, segs, second, SR, log, T, ask=None):
    """Stellen mit Referenz-Ton durch die zweite Fassung ersetzen, soweit sie dort vorhanden sind."""
    have = [(s["a"], s["b"]) for s in second["segs"] if s["src"] == "de" and not s.get("video_bad")]
    # Pegel: beide Fassungen dort vergleichen, wo sie dieselbe Stelle haben
    e1 = res.get("envG")
    if e1 is None or not len(e1):
        e1 = P._envelope(ff.read_all_mono(job.de_path, da["rel"], A.AN_SR, P.de_pre(job, res["ratio"], da)))
    e2 = P._envelope(ff.read_all_mono(second["path"], 0, A.AN_SR))
    diff = []
    for s in segs:
        if s["src"] != "de":
            continue
        for a, b in have:
            i = np.arange(int(max(a, s["a"]) * P.ENV_HZ), int(min(b, s["b"]) * P.ENV_HZ))
            j = i + int(round(s["d"] * P.ENV_HZ))
            ok = (i < len(e2)) & (j >= 0) & (j < len(e1))
            x, y = e1[j[ok]], e2[i[ok]]
            loud = (x > -45) & (y > -45)
            diff.append(x[loud] - y[loud])
    diff = np.concatenate(diff) if diff else np.zeros(0)
    gain = float(np.clip(np.median(diff), -20, 20)) if len(diff) > 5 * P.ENV_HZ else 0.0
    out, n, sec, holes = [], 0, 0.0, 0
    for s in segs:
        # Ein Aussetzer der ersten Fassung: ganz aus dieser Fassung nehmen, statt ihn mit Referenz oder ruhigem Ton zu überbrücken
        if s.get("err") and (s["src"] == "en" or s.get("room")) and not s.get("alt") and not s.get("edited_src") and s["b"] - s["a"] >= HOLE_MIN and any(a <= s["a"] and s["b"] <= b for a, b in have):
            i = np.arange(int(s["a"] * P.ENV_HZ), int(np.ceil(s["b"] * P.ENV_HZ)))
            if i[-1] < len(e2) and e2[i].max() > -50:
                out.append(dict({k: v for k, v in s.items() if k not in ("d", "room", "glitch", "check", "bridge", "level_jump", "reorder")}, src="en", key=None, alt=second["n"], gain=gain, xf=0.02,
                                err=dict(s["err"], action=f"aus der {second['n'] + 1}. Fassung gefüllt")))
                holes, n, sec = holes + 1, n + 1, sec + s["b"] - s["a"]
                continue
        if s["src"] != "en" or s.get("alt") or s.get("glitch") or s.get("edited_src"):
            out.append(dict(s))
            continue
        pos = s["a"]
        for a, b in have:
            a, b = max(a, pos), min(b, s["b"])
            if a - pos < 0.3:
                a = pos
            if s["b"] - b < 0.3 and b > a:
                b = s["b"]
            if b - a < 0.8:
                continue
            if a > pos:
                out.append(dict(s, a=pos, b=a))
            out.append(dict({k: v for k, v in s.items() if k not in ("check", "bridge", "level_jump")}, a=a, b=b, alt=second["n"],
                            gain=gain, xf=max(0.02, s.get("xf", 0.02))))
            n, sec, pos = n + 1, sec + b - a, b
        if s["b"] - pos > 1e-4:
            out.append(dict(s, a=pos, xf=s.get("xf", 0.02) if pos == s["a"] else 0.02))
    if job.de2_better:
        T.update(0.98, "Klang beider Fassungen wird verglichen")
        out = _take_better(job, da, res, out, second, have, gain, log, ask)
    out = P._to_samples(P.fix_edited(out, res, job), SR)
    for s in out:
        if s.get("alt"):
            s["src0"] = s["n0"] - int(round(job.shift_ms / 1000 * SR))
    if holes:
        log(f"{second['name']}: Darunter {holes} Aussetzer der ersten Fassung.")
    log(f"{second['name']}: {n} Stelle(n), zusammen {sec:.1f} s, statt Referenz-Ton eingesetzt (Pegel {gain:+.1f} dB)." if n else
        f"{second['name']}: Die fehlenden Stellen gibt es auch dort nicht.")
    return out
