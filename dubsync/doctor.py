"""Dub Doctor: einen fertigen Film prüfen, egal womit er gemacht wurde.

Verglichen wird die synchronisierte Tonspur mit dem Originalton derselben Datei: Liegt sie richtig, ist sie vollständig, klingt sie gut, bleibt
sie gleich laut? Jede Teilnote beruht auf genannten Befunden mit Zeitangabe. Alle Schwellen sind so gewählt, dass einwandfreie Filme ohne
Befund bleiben: Was auch im Originalton vorkommt (Geräusche, die wie Knackser aussehen), zählt nicht."""
import html
import os
import subprocess
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from . import control as CT, diagnose as DG, ff, losses as LS, quality as QL, translate as TR
from .ff import fmt_time

SR, FINE = 8000, 24000
PARTS = ("Synchronität", "Vollständigkeit", "Klang", "Übergänge", "Lautstärke")
WEIGHT = (0.35, 0.25, 0.15, 0.1, 0.15)


class DoctorError(RuntimeError):
    pass


def tracks(info, dub=None, orig=None):
    """(synchronisierte Spur, Originalspur): nach Sprachangabe, sonst erste und zweite."""
    au = info["audio"]
    if not au:
        raise DoctorError("Diese Datei hat keine Tonspur.")
    code = lambda a: TR.lang_from_tag(a["lang"])
    talk = [a["rel"] for a in au if not {"comment", "visual_impaired"} & set(a.get("flags", ()))] or [0]
    if dub is None:
        dub = next((r for r in talk if code(au[r]) == "de"), next((r for r in talk if au[r].get("default")), talk[0]))
    if orig is None:
        rest = [r for r in talk if r != dub]
        orig = next((r for r in rest if code(au[r]) and code(au[r]) != code(au[dub])), rest[0] if rest else None)
    return dub, orig


def _runs(mask, least):
    e = np.flatnonzero(np.diff(np.concatenate([[0], np.asarray(mask).astype(np.int8), [0]])))
    return [(int(a), int(b)) for a, b in zip(e[::2], e[1::2]) if b - a >= least]


def _db(x):
    return 20 * np.log10(np.asarray(x) + 1e-7)


def _scan(path, rel, say):
    """Ganze Spur lesen: Ton mit 8 kHz, Pegel je 0,1 s, Knackser [(Zeit, Stärke)]."""
    n, w = FINE // 10, FINE // 100
    st = ff.PCMStream(ff.decode_cmd(path, rel, FINE, mono=True), 1, 1)
    low, lev, clicks, t0 = [], [], [], 0.0
    rest = np.zeros(0, np.float32)
    k = np.hanning(25).astype(np.float32)
    k /= k.sum()
    while not st.eof:
        x = np.concatenate([rest, st._pull(FINE * 60)[:, 0]])
        if ff.CANCEL.is_set():
            st.close()
            raise ff.Cancelled()
        m = len(x) // n * n
        rest, x = x[m:], x[:m]
        if not m:
            break
        lev.append(np.sqrt((x.reshape(-1, n) ** 2).mean(1)))
        low.append(np.convolve(x, k, "same")[::3])
        # Knackser: ein Ausschlag von weniger als einer halben Millisekunde, weit über allem ringsum
        d = np.abs(np.diff(x, 2))
        z = d[:len(d) // w * w].reshape(-1, w)
        med = np.median(z, 1)
        med = np.maximum(np.maximum(med, np.roll(med, 1)), np.roll(med, -1)) + 2e-5
        top, at = z.max(1), z.argmax(1)
        for i in np.flatnonzero((top > 30 * med) & (top > 0.03)):
            p = i * w + at[i]
            if (d[max(0, p - w // 2):p + w // 2] > 0.15 * top[i]).sum() <= 12:
                clicks.append((t0 + p / FINE, float(top[i] / med[i])))
        t0 += m / FINE
        say(t0)
    err = st.errors()
    st.close()
    if not low:
        raise DoctorError("Die Tonspur lässt sich nicht lesen. " + err.strip()[-200:])
    return np.concatenate(low), np.concatenate(lev), clicks


def _offsets(D, O, dur, say):
    """Versatz der neuen Spur gegen das Original, alle 2 s: (Zeit, Versatz, Güte)."""
    snd = LS._Sound(O, D)
    ts = np.arange(4, dur - 13, 2.0)

    def one(t):
        c, lo = snd.curve(t, 8.0, -2.5, 2.5)
        i = int(c.argmax())
        return t, lo + i / SR, float(c[i])
    out = []
    with ThreadPoolExecutor(8) as ex:
        for i, r in enumerate(ex.map(one, ts)):
            out.append(r)
            if i % 100 == 0:
                LS._stop()
                say(i / max(1, len(ts)))
    return np.array(out).reshape(-1, 3)


def _agree(off):
    """Zusammenhängende, sich bestätigende Messungen: [(von, bis, Versatz, Zahl)]. Einzelne Treffer können Zufall sein."""
    out = []
    for t, o, q in off:
        if q < 12:
            continue
        if out and t - out[-1]["t1"] <= 14 and abs(o - np.median(out[-1]["o"])) < 0.012:
            out[-1]["t1"] = t
            out[-1]["o"].append(o)
        elif len(out) > 1 and t - out[-2]["t1"] <= 14 and abs(o - np.median(out[-2]["o"])) < 0.012:       # ein Ausreißer dazwischen
            out.pop()
            out[-1]["t1"] = t
            out[-1]["o"].append(o)
        else:
            out.append(dict(t0=t, t1=t, o=[o]))
    return [(x["t0"], x["t1"] + 8, float(np.median(x["o"])), len(x["o"])) for x in out if len(x["o"]) >= 4]


def _foreign(D, O, pO):
    """Stellen, an denen in der neuen Spur der Originalton mitsamt Stimmen läuft: [(von, bis)]."""
    W, M = 2 * SR, SR // 50
    n = 1 << 15
    count = max(0, (min(len(O), len(D)) - W - 2 * M) // (SR // 2))

    def one(i):
        t = i * (SR // 2)
        a, b = O[t + M:t + M + W], D[t:t + W + 2 * M]
        ea = float(np.sqrt((a * a).sum()))
        if ea < 0.3:
            return False, False
        c = np.abs(np.fft.irfft(np.fft.rfft(b, n) * np.conj(np.fft.rfft(a, n)), n)[:2 * M + 1])
        s = np.concatenate([[0.0], np.cumsum(b.astype(np.float64) ** 2)])
        same = float((c / (ea * np.sqrt(s[W:W + 2 * M + 1] - s[:2 * M + 1]) + 1e-9)).max()) > 0.9
        return same, same and (pO[int((t + M) / SR * CT.HZ):int((t + M + W) / SR * CT.HZ)] > .5).mean() > 0.35
    with ThreadPoolExecutor(8) as ex:
        r = np.array(list(ex.map(one, range(count)))).reshape(-1, 2)
    # Musik ohne Stimmen ist in beiden Fassungen gleich und zählt nicht, außer sie hängt an einer Stelle mit Stimmen
    return [(a / 2, b / 2 + 2) for a, b in _runs(r[:, 0], 1) if r[a:b, 1].any()]


def check(path, dub=None, orig=None, progress=None, log=lambda m: None):
    """Film prüfen. Rückgabe: dict(total, grade, parts=[dict(name, points, text)], items=[wie diagnose.findings], …)."""
    P = progress or (lambda f, t="": None)
    ff.check_tools()
    info = ff.probe(path)
    dub, orig = tracks(info, dub, orig)
    a = info["audio"][dub]
    dur = a["duration"] or info["duration"] or 1.0
    done = [0.0, 0.0 if orig is not None else 1.0]

    def scan(k, rel):
        def say(t):
            done[k] = min(1.0, t / dur)
            P(0.02 + 0.28 * min(done), "Beide Tonspuren werden gelesen")
        return _scan(path, rel, say)
    items, notes = [], []
    pts = dict.fromkeys(PARTS, 100.0)
    text = {}

    def add(level, part, cost, title, cause, advice, places=()):
        pts[part] -= cost
        items.append(dict(level=level, part=part, title=title, cause=cause, advice=advice, places=DG._join(places, 1.0)))
    n_ = DG._n
    with ThreadPoolExecutor(3) as ex:
        jobs = [ex.submit(scan, 0, dub)] + ([ex.submit(scan, 1, orig)] if orig is not None else [])
        q = ex.submit(QL.measure, path, dub)
        (D, lD, cD), *rest = [j.result() for j in jobs]
        q = q.result()
    O, lO, cO = rest[0] if rest else (None, None, [])
    sec = len(D) / SR
    P(0.32, "Stimmen werden gesucht")
    pD = CT.voice(D)
    pO = CT.voice(O) if O is not None else None

    # --- Klang
    v = QL.judge(q)
    pts["Klang"] = v["points"]
    for cost, what, why in v["minus"]:
        items.append(dict(level=DG.LISTEN if cost >= 12 else DG.INFO, part="Klang", title=what, cause=why,
                          advice="Eine andere Aufnahme suchen oder in DubSync „Alten Ton auffrischen“ probieren." if cost >= 12 else "", places=[]))
    notes += v["notes"]

    # --- Knackser: nur, wenn es viel mehr sind als im Original
    near = np.array([t for t, _ in cO])
    own = [(t, s) for t, s in cD if not len(near) or np.abs(near - t).min() > 0.1]
    rate, base = 3600 * len(own) / sec, 3600 * len(cO) / sec if O is not None else 60.0
    if rate > 150 and rate > 4 * max(base, 20):
        add(DG.LISTEN, "Klang", 12, f"Knistern: etwa {rate:.0f} Knackser je Stunde", f"Der Originalton hat nur {base:.0f}. Das ist typisch für alte Bänder und Lichtton.",
            "In DubSync „Alten Ton auffrischen“ wählen, das entfernt die meisten.", [(t, t) for t, _ in sorted(own, key=lambda x: -x[1])[:8]])
    hard = [(t, t) for t, s in own if s > 100]
    if 0 < len(hard) <= 12:
        add(DG.LISTEN, "Übergänge", min(30, 5 * len(hard)), n_(len(hard), "Ein deutlicher Knackser", "{} deutliche Knackser"), "Oft sitzt so etwas an einer Schnittstelle ohne Überblendung.",
            "Anhören. Mit DubSync neu geschnitten, wird jeder Übergang überblendet.", hard)

    # --- Aussetzer
    m = min(len(lD), len(lO)) if O is not None else len(lD)
    dD = _db(lD[:m])
    dO = _db(lO[:m]) if O is not None else np.full(m, -30.0)
    gone = [(u / 10, w / 10) for u, w in _runs((dD < -65) & (dO > -45), 4) if u > 20 and w < m - 20]
    if gone and O is not None:
        lost = sum(w - u for u, w in gone)
        add(DG.LISTEN if lost < 20 else DG.ACT, "Vollständigkeit", min(60, 5 * len(gone) + 2 * lost), n_(len(gone), "Ein Aussetzer", "{} Aussetzer") + f", zusammen {DG._num(lost, 's')}",
            "Dort ist die neue Spur ganz still, das Original aber nicht.", "Anhören. DubSync füllt solche Lücken aus dem Original oder einer zweiten Fassung.", gone)

    if O is None:
        notes.append("Die Datei hat nur eine Tonspur. Ohne Originalton lassen sich Synchronität, Vollständigkeit und Lautstärkeverlauf nicht prüfen.")
        for p in ("Synchronität", "Vollständigkeit", "Lautstärke"):
            pts[p] = None
        text["Übergänge"] = "Nur Knackser geprüft"
    else:
        # --- Lautstärke im Verhältnis zum Original
        both = (dD > -50) & (dO > -50)
        diff = np.where(both, dD - dO, np.nan)
        if both.sum() > 300:
            med = float(np.nanmedian(diff))
            sm = np.array([np.nanmedian(w) if np.isfinite(w := diff[max(0, i - 100):i + 100]).sum() > 40 else med for i in range(0, m, 10)]) - med
            for sign, word in ((1, "lauter"), (-1, "leiser")):
                bad = _runs(sign * sm > 9, 15)
                if bad:
                    big = max(float(np.abs(sm[u:w]).max()) for u, w in bad)
                    add(DG.LISTEN, "Lautstärke", min(40, 8 * len(bad) + sum(w - u for u, w in bad) / 20), n_(len(bad), "Eine Stelle ist", "{} Stellen sind") +
                        f" bis zu {big:.0f} dB {word} als der übrige Film", "Verglichen mit dem Original springt dort die Lautstärke. Das kann eine andere Abmischung sein oder ein eingesetztes Stück.",
                        "Anhören. In DubSyncs Kontrollfenster lässt sich die Lautstärke je Stück ändern.", bad)
            if abs(med) >= 4:
                items.append(dict(level=DG.INFO, part="Lautstärke", title=f"Die neue Spur ist insgesamt {abs(med):.0f} dB {'lauter' if med > 0 else 'leiser'} als das Original",
                                  cause="Die Quellen sind verschieden laut.", advice="Fällt nur beim Umschalten zwischen den Sprachen auf.", places=[]))
                pts["Lautstärke"] -= min(10, abs(med) / 2)
        whole = 0.0
        # --- Lage
        P(0.45, "Lage der Tonspur wird gemessen")
        good = _agree(_offsets(D, O, min(sec, len(O) / SR), lambda f: P(0.45 + 0.35 * f, "Lage der Tonspur wird gemessen")))
        n_ok = sum(k for *_, k in good)
        if n_ok < 12:
            pts["Synchronität"] = None
            text["Synchronität"] = "Nicht messbar: zu wenig gemeinsame Geräusche"
        else:
            t_off = np.repeat([o for _, _, o, _ in good], [k for *_, k in good])
            whole = float(np.median(t_off))
            if abs(whole) >= 0.045:
                add(DG.ACT if abs(whole) >= 0.12 else DG.LISTEN, "Synchronität", min(90, abs(whole) * 300), f"Die ganze Spur liegt {abs(whole) * 1000:.0f} ms zu {'spät' if whole > 0 else 'früh'}",
                    "Der Ton wurde mit einem falschen Startwert eingefügt.", f"In DubSync „Ganze Spur verschieben“ auf {-whole * 1000:+.0f} ms stellen, oder im Player ausgleichen.")
            off = [(u, w, o - whole, k) for u, w, o, k in good if abs(o - whole) > 0.06]
            if off:
                worst, share = max(abs(o) for _, _, o, _ in off), sum(k for *_, k in off) / n_ok
                add(DG.ACT if worst > 0.25 and share > 0.03 else DG.LISTEN, "Synchronität", min(75, 6 + 140 * share + 25 * min(1.0, worst)),
                    n_(len(DG._join([(u, w) for u, w, *_ in off], 1.0)), "An einer Stelle", "An {} Stellen") + f" liegt der Ton {'daneben' if worst > 0.13 else 'leicht daneben'}, bis zu {worst * 1000:.0f} ms",
                    "Gemeinsame Geräusche beider Tonspuren kommen dort nicht gleichzeitig. Meist fehlt in einer Fassung ein Stück, oder die Geschwindigkeit stimmt nicht.",
                    "Die Tonspur mit DubSync neu anpassen: Sie wird dann abschnittsweise ausgerichtet." if worst > 0.13 else "So kleine Abweichungen fallen meist nicht auf. Wen es stört: die Stelle in DubSync von Hand zuordnen.",
                    [(u, w) for u, w, *_ in off])
            text["Synchronität"] = f"{100 * np.mean(np.abs(t_off - whole) <= 0.04):.0f} % der sicheren Messungen auf 40 ms genau"
        # --- Vollständigkeit
        P(0.82, "Stimmen beider Fassungen werden verglichen")
        if pO is not None and pD is not None:
            for_ = _foreign(D, O, pO)
            if for_:
                s = sum(w - u for u, w in for_)
                add(DG.LISTEN, "Vollständigkeit", min(60, 2 * len(for_) + s / 6), n_(len(for_), "An einer Stelle", "An {} Stellen") + f" läuft der Originalton mitsamt Stimmen, zusammen {s:.0f} s",
                    "Dort fehlt die Synchronfassung, zum Beispiel weil die Szene für sie nie vertont wurde.", "Mit einer anderen Aufnahme als zweiter Fassung lassen sich solche Stellen vielleicht füllen.", for_)
            still = [(u, w) for u, w in CT.silent(pO, pD, [dict(src="de", a=0.0, b=sec, d=whole)]) if not any(u < y and w > x for x, y in gone)]
            if still:
                add(DG.LISTEN, "Vollständigkeit", min(40, 6 * len(still)), n_(len(still), "An einer Stelle", "An {} Stellen") + " fehlen Stimmen",
                    "Im Original wird gesprochen, in der neuen Spur ist nur Hintergrund zu hören.", "Anhören. Vielleicht wurde hier nicht synchronisiert.", still)
            late = CT.dialogs(pO, pD, [dict(src="de", a=0.0, b=sec, d=whole)], (O, D))
            if late:
                add(DG.LISTEN, "Synchronität", min(20, 4 * len(late)), n_(len(late), "An einer Stelle", "An {} Stellen") + " setzt der Dialog zu anderen Zeiten ein als im Original",
                    "Das kann ein Versatz sein oder nur eine freiere Übersetzung.", "Ansehen und auf die Lippen achten.", [(x["a"], x["b"]) for x in late])
        else:
            notes.append("Für die Prüfung der Stimmen fehlt die Spracherkennung (faster-whisper).")
    for p in PARTS:
        if pts[p] is not None:
            pts[p] = int(round(max(0.0, min(100.0, pts[p]))))
            text.setdefault(p, "; ".join(x["title"] for x in items if x["part"] == p) or "Nichts Auffälliges")
    known = [(pts[p], w) for p, w in zip(PARTS, WEIGHT) if pts[p] is not None]
    mean = sum(p * w for p, w in known) / sum(w for _, w in known)
    total = int(round(min(mean, min(p for p, _ in known) + 30)))               # eine schlechte Teilnote lässt sich nicht wegmitteln
    if any(x["level"] == DG.ACT for x in items):
        total = min(total, 70)
    grade = next(g for lim, g in ((90, "sehr gut"), (78, "gut"), (60, "brauchbar"), (0, "schwach")) if total >= lim)
    P(1.0, "Fertig")
    items.sort(key=lambda x: -x["level"])
    r = dict(path=path, dub=dub, orig=orig, name=os.path.basename(path), dub_name=_name(info, dub), orig_name=_name(info, orig) if orig is not None else "", dur=sec, total=total,
             grade=grade, parts=[dict(name=p, points=pts[p], text=text.get(p, "")) for p in PARTS], items=items, notes=notes)
    for x in lines(r):
        log(x)
    return r


def _name(info, rel):
    a = info["audio"][rel]
    code = TR.lang_from_tag(a["lang"])
    return TR.lang_name(code) if code else a["title"] or f"Tonspur {rel + 1}"


def lines(r):
    """Ergebnis als Text."""
    out = [f"{r['name']}: {r['total']} von 100, {r['grade']}  (geprüft: {r['dub_name']}" + (f", Original: {r['orig_name']})" if r["orig_name"] else ")")]
    out += [f"  {p['name']:<16}{'  –' if p['points'] is None else format(p['points'], '3d')}   {p['text']}" for p in r["parts"]]
    for x in r["items"]:
        out.append(f"  [{DG.NAMES[x['level']]}] {x['title']}" + (f" (bei {DG.where(x['places'])})" if x["places"] else ""))
        if x["cause"]:
            out.append("      Ursache: " + x["cause"])
        if x["advice"]:
            out.append("      Was tun: " + x["advice"])
    return out + ["  " + n for n in r["notes"]]


def clip(path, rel, t, length=10.0):
    """Kurzes Video (MP4) um die Stelle t mit einer der Tonspuren."""
    info = ff.probe(path)
    a = max(0.0, t - 3.0)
    cmd = [ff.FFMPEG, "-v", "error", "-nostdin", "-y", "-ss", f"{a:.3f}", "-t", f"{length:.2f}", "-i", path]
    cmd += ["-map", "0:V:0", "-vf", "yadif=deint=interlaced,scale=640:-2,format=yuv420p", "-c:v", "libx264", "-preset", "veryfast", "-crf", "23"] if info["video"] else []
    p = subprocess.run(cmd + ["-map", f"0:a:{int(rel)}", "-ac", "2", "-ar", "48000", "-c:a", "aac", "-b:a", "160k", "-movflags", "frag_keyframe+empty_moov", "-f", "mp4", "pipe:1"],
                       capture_output=True, check=False, timeout=90, **ff._POPEN_KW)
    if not p.stdout:
        raise DoctorError("Diese Stelle lässt sich nicht abspielen.")
    return p.stdout


def write_report(r, out=None):
    """Bericht (HTML) neben den Film legen. Rückgabe: Pfad."""
    e = html.escape
    col = lambda p: "#8c959f" if p is None else "#1a7f37" if p >= 78 else "#bf8700" if p >= 60 else "#cf222e"
    bars = "".join(f"<tr><td>{p['name']}</td><td><b>{'–' if p['points'] is None else p['points']}</b></td><td><div style='width:12em;background:#eaeef2'><div style='height:.7em;width:"
                   f"{p['points'] or 0}%;background:{col(p['points'])}'></div></div></td><td>{e(p['text'])}</td></tr>" for p in r["parts"])
    it = "".join(f"<div style='margin:1em 0;padding-left:14px;border-left:4px solid {('#8c959f', '#bf8700', '#cf222e')[x['level']]}'><b>{e(x['title'])}</b>"
                 + (f"<br>Stellen: {e(DG.where(x['places'], 40))}" if x["places"] else "") + (f"<br>Ursache: {e(x['cause'])}" if x["cause"] else "")
                 + (f"<br>Was tun: {e(x['advice'])}" if x["advice"] else "") + "</div>" for x in r["items"])
    out = out or os.path.splitext(r["path"])[0] + "_Doctor.html"
    with open(out, "w", encoding="utf-8") as f:
        f.write(f"<!DOCTYPE html><html lang='de'><meta charset='utf-8'><title>Dub Doctor: {e(r['name'])}</title><style>body{{font-family:Segoe UI,Avenir Next,Arial,sans-serif;"
                f"margin:2em;max-width:60em;color:#222;line-height:1.5}}td{{padding:.3em 1em .3em 0;vertical-align:top}}</style><h1>{e(r['name'])}</h1>"
                f"<p style='font-size:1.4em'><b style='color:{col(r['total'])}'>{r['total']} von 100</b>, {r['grade']}</p><p>Geprüft: {e(r['dub_name'])}"
                + (f", verglichen mit {e(r['orig_name'])}" if r["orig_name"] else "") + f". Länge {fmt_time(r['dur'], ms=False)}.</p><table>{bars}</table><h2>Befunde</h2>"
                + (it or "<p>Nichts gefunden.</p>") + "".join(f"<p>{e(n)}</p>" for n in r["notes"]) + "</html>")
    return out
