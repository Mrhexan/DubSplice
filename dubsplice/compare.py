"""Zwei fertige Fassungen desselben Films vergleichen: Wo unterscheidet sich die Tonspur, und welche ist dort besser?

Beide werden Stück für Stück gegen den Originalton gehalten (der meist als zweite Spur in einer der Dateien steckt):
Ist die Stelle übersetzt oder Original, ist sie stumm, und wie weit liegt sie neben den Geräuschen und Dialogen?"""
import html
import json
import os
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from . import control as CT, dubs as DU, ff, pagestyle as PS, track as TK, translate as TR
from .ff import fmt_time

SR = TK.SR
STEP = 5.0              # s: Raster des Vergleichs
SAME = 0.04             # s: bis hierhin gilt der Versatz als gleich
MAX_CLIPS = 30


class CompareError(RuntimeError):
    """Fehler, dessen Text der Benutzer sehen soll."""


def _env(x):
    h = SR // 50
    y = np.log(np.sqrt((x[:len(x) // h * h].reshape(-1, h) ** 2).mean(1)) + 1e-4)
    return np.diff(y).astype(np.float32)


def _shift(x, y):
    """Versatz (s) von y gegenüber x über die ganze Länge, und wie eindeutig er ist."""
    a, b = _env(x), _env(y)
    N = 1 << int(np.ceil(np.log2(len(a) + len(b))))
    c = np.fft.irfft(np.fft.rfft(b, N) * np.conj(np.fft.rfft(a, N)), N)
    k = int(np.argmax(c))
    z = (c[k] - c.mean()) / (c.std() + 1e-12)
    return (k if k < N // 2 else k - N) / 50, float(z)


def _match(x, y, reach=0.02):
    """Größte Übereinstimmung zweier gleich langer Stücke bei bis zu ±20 ms Versatz (1 = gleiche Aufnahme)."""
    r = int(reach * SR)
    if len(x) < 4 * r or len(y) < len(x):
        return 0.0
    x = x[r:-r] - x.mean()
    y = y - y.mean()
    N = 1 << int(np.ceil(np.log2(len(y) + len(x))))
    c = np.fft.irfft(np.fft.rfft(y, N) * np.conj(np.fft.rfft(x, N)), N)[:2 * r + 1]
    return float(np.abs(c).max() / (np.linalg.norm(x) * np.linalg.norm(y[r:-r]) + 1e-9))


def _best(m, d=0.0):
    """Häufigster sicherer Versatz einer Messung (s) oder None."""
    if m is None:
        return None
    z = m[1]
    k = z.argmax(1)[z.max(1) >= TK.STRONG] - (z.shape[1] - 1) // 2
    if len(k) < 2:
        return None
    c = max(k, key=lambda v: int((np.abs(k - v) <= 4).sum()))
    near = k[np.abs(k - c) <= 4]
    return d + float(np.median(near)) / 1000 if len(near) >= 2 and len(near) >= 0.5 * len(k) else None


def pick_tracks(ia, ib, ta=None, tb=None, ref=None):
    """Zu vergleichende Spuren und Originalspur: (Spur A, Spur B, (Datei 0/1, Spur) oder None)."""
    code = lambda a: TR.lang_from_tag(a["lang"])
    if ta is None:
        ta = next((a["rel"] for a in ia["audio"] if a.get("default")), 0)
    lang = code(ia["audio"][ta])
    if tb is None:
        tb = next((a["rel"] for a in ib["audio"] if code(a) == lang and lang), 0)
    if ref is None:
        for n, i, t in ((0, ia, ta), (1, ib, tb)):
            other = [a["rel"] for a in i["audio"] if a["rel"] != t and (code(a) != lang or not lang)]
            if other:
                ref = (n, other[0])
                break
    return ta, tb, ref


def compare(path_a, path_b, log=lambda m: None, progress=None, out=None, tracks=(None, None, None), own=False):
    """Vergleichen und einen Bericht (HTML mit Hörproben) schreiben. own: A ist von Hand gemacht, B der Vorschlag. Dann nur zeigen, wo beide abweichen, ohne Urteil.
    Rückgabe: dict(rows, summary, report, better, tracks, offset)."""
    P = progress or (lambda f, t="": None)
    ff.check_tools()
    ia, ib = ff.probe(path_a), ff.probe(path_b)
    if not ia["audio"] or not ib["audio"]:
        raise CompareError("Eine der Dateien enthält keine Tonspur.")
    ta, tb, ref = pick_tracks(ia, ib, *tracks)
    P(0.02, "Tonspuren werden gelesen")
    want = [(path_a, ta), (path_b, tb)] + ([((path_a, path_b)[ref[0]], ref[1])] if ref else [])
    with ThreadPoolExecutor(3) as ex:
        snd = list(ex.map(lambda x: ff.read_all_mono(x[0], x[1], SR), want))
    lead = [i["audio"][t]["start_time"] - i["start_time"] for i, t in
            [(ia, ta), (ib, tb)] + ([((ia, ib)[ref[0]], ref[1])] if ref else [])]
    # alles auf die Zeitachse der Datei A
    snd = [np.concatenate([np.zeros(int(d * SR), np.float32), x]) if d > 0 else x[int(-d * SR):] for d, x in zip(lead, snd)]
    if ff.CANCEL.is_set():
        raise ff.Cancelled()
    P(0.35, "Fassungen werden übereinandergelegt")
    A, B = snd[:2]
    E = snd[2] if ref else None
    off, z = _shift(A, B)
    if z < 12:
        raise CompareError("Die beiden Tonspuren passen nicht zusammen. Vergleichen lassen sich nur zwei Fassungen mit "
                           "demselben Bildschnitt.")
    fine = [_best(TK.measure(A, B, [(t, t + 30, off)], reach=0.1)[0], off) for t in
            np.linspace(60, max(61, len(A) / SR - 90), 12)]
    fine = [x for x in fine if x is not None]
    off = float(np.median(fine)) if fine else off
    if abs(off) < 0.1:
        off = 0.0               # kleine Unterschiede sind genau das, was gezeigt werden soll
    move = lambda x: x[int(off * SR):] if off > 0 else np.concatenate([np.zeros(int(-off * SR), np.float32), x])
    B = move(B)
    if ref and ref[0] == 1:
        E = move(E)
    n = min(len(A), len(B), len(E) if ref else len(A)) / SR
    P(0.4, "Sprache wird gesucht")
    vA, vB = CT.voice(A), CT.voice(B)
    vE = CT.voice(E) if ref else None
    if ff.CANCEL.is_set():
        raise ff.Cancelled()

    def level(x):
        return 20 * np.log10(float(np.sqrt(np.mean(np.square(x, dtype=np.float64)))) + 1e-9)

    def talk(v, t):
        q = v[int(t * CT.HZ):int((t + STEP) * CT.HZ)] if v is not None else ()
        return float((q > .5).mean()) if len(q) else 0.0
    ts = np.arange(0.0, n - STEP, STEP)

    def look(t):
        i, j = int(t * SR), int((t + STEP) * SR)
        a, b = A[i:j], B[i:j]
        r = dict(t=float(t), la=level(a), lb=level(b), same=_match(a, b))
        if ref:
            e = E[i:j]
            r.update(le=level(e), ea=_match(a, e), eb=_match(b, e))
        r["talk"] = max(talk(vE, t), 0.0) if ref else max(talk(vA, t), talk(vB, t))
        return r
    P(0.5, "Stellen werden verglichen")
    with ThreadPoolExecutor(8) as ex:
        rows = list(ex.map(look, ts))
    todo = [k for k, r in enumerate(rows) if r["same"] < 0.9 and min(r["la"], r["lb"]) > -60]
    curves = lambda X, Y: ThreadPoolExecutor(2).map(
        lambda k: _best(TK.measure(X, Y, [(max(0.0, rows[k]["t"] - 4), min(n, rows[k]["t"] + STEP + 4), 0.0)], reach=1.2)[0]), todo)
    for key, X, Y in (("ab", A, B), ("da", E, A), ("db", E, B)):
        if X is not None:
            for k, v in zip(todo, curves(X, Y)):
                rows[k][key] = v
        P(0.8, "Versatz wird gemessen")
    P(0.9, "Dialoge werden geprüft")
    dia = {}
    if ref and vE is not None:
        for key, v, x in (("A", vA, A), ("B", vB, B)):
            m = min(len(vE), len(v))
            dia[key] = CT.dialogs(vE[:m], v[:m], [dict(src="de", a=0.0, b=m / CT.HZ, d=0.0)], (E, x))
    spots = _judge(rows, dia, bool(ref))
    code = [TR.lang_from_tag(i["audio"][t]["lang"]) for i, t in ((ia, ta), (ib, tb))]
    near = lambda t: next((r["ab"] for r in rows if r.get("ab") is not None and abs(r["t"] - t) < 12), 0.0)
    voices = DU.same_voices(A, B, vA, near) if vA is not None and (code[0] == code[1] or None in code) else dict(same=None)
    names = (os.path.basename(path_a), os.path.basename(path_b))
    if names[0] == names[1]:
        names = tuple(os.path.join(os.path.basename(os.path.dirname(p)), x) for p, x in zip((path_a, path_b), names))
    gain = [r["lb"] - r["la"] for r in rows if r["talk"] > 0.3 and min(r["la"], r["lb"]) > -50]
    gain = float(np.median(gain)) if gain else 0.0
    sums = {k: sum(s["b"] - s["a"] for s in spots if s["better"] == k) for k in ("A", "B", "")}
    if own:
        spots = plain(spots)
        better, say = "", differ(spots)
    elif not spots:
        better, say = "", "Die beiden Tonspuren sind praktisch gleich."
    elif max(sums["A"], sums["B"]) >= 5 and max(sums["A"], sums["B"]) > 1.5 * min(sums["A"], sums["B"]):
        better = "A" if sums["A"] > sums["B"] else "B"
        say = f"{better} ist besser: an Stellen von zusammen {sums[better]:.0f} s"
        o = sums["B" if better == "A" else "A"]
        say += f", umgekehrt sind es {o:.0f} s." if o else ", umgekehrt an keiner."
    else:
        better, say = "", "Keine der beiden ist klar besser."
    if abs(off) >= 0.1:
        say += f" B ist gegenüber A im Ganzen um {off:+.2f} s verschoben; das ist beim Vergleich herausgerechnet."
    if abs(gain) >= 1.0:
        say += f" B ist {abs(gain):.0f} dB {'lauter' if gain > 0 else 'leiser'}."
    if voices["same"] is not None:
        say += " Beide enthalten dieselbe Synchronfassung: Es sind dieselben Sprachaufnahmen." if voices["same"] else " Es sind verschiedene Sprachaufnahmen, also zwei Synchronfassungen oder andere Sprecher."
    if not ref and not own:
        say += " Ohne Originalton in einer der Dateien lässt sich nur zeigen, wo sie sich unterscheiden, nicht was besser ist."
    log(f"A: {names[0]}\nB: {names[1]}\n{say}")
    for s in spots[:40]:
        log(f"  {fmt_time(s['a'], ms=False)}–{fmt_time(s['b'], ms=False)}: {s['why']}" + (f" → {s['better']} besser" if s["better"] else ""))
    folder = out or os.path.join(os.path.dirname(os.path.abspath(path_b)), "Vergleich " + os.path.splitext(os.path.basename(path_b))[0][:80])
    os.makedirs(folder, exist_ok=True)
    order = sorted(spots, key=lambda s: (s["better"] == "", s["a"] - s["b"]))[:MAX_CLIPS]
    for k, s in enumerate(sorted(order, key=lambda s: s["a"]), 1):
        if ff.CANCEL.is_set():
            raise ff.Cancelled()
        mid = s["a"] + min(6.0, (s["b"] - s["a"]) / 2)
        for key, p, t, o in (("A", path_a, ta, 0.0), ("B", path_b, tb, off)):
            w = os.path.join(folder, f"{k:02d}_{key}.wav")
            if CT.snippet(p, t, mid + o, w):
                s["wav" + key] = os.path.basename(w)
    rep = os.path.join(folder, "Vergleich.html")
    _write(rep, names, say, spots, n)
    log(f"Bericht: {rep}")
    P(1.0, "Fertig")
    return dict(rows=spots, summary=say, better=better, dur=n, report=rep, names=names, offset=off, tracks=(ta, tb), gain=gain, same_voices=voices["same"])


def plain(spots):
    """Dieselben Stellen ohne Urteil: Welche Fassung dort besser ist, entscheidet, wer sie gemacht hat"""
    return [dict(s, better="", why=s["why"]) for s in spots]


def differ(spots):
    if not spots:
        return "Dein Dub und der Vorschlag stimmen überein."
    return f"Abweichungen zwischen deinem Dub (A) und dem Vorschlag (B): {len(spots)}, zusammen {sum(s['b'] - s['a'] for s in spots):.0f} s. Sonst stimmen beide überein."


def _judge(rows, dia, ref):
    """Aus den Messungen je Raster werden zusammenhängende Unterschiede mit Urteil."""
    hit = lambda key, t: next((d for d in dia.get(key, []) if d["a"] <= t + STEP / 2 <= d["b"]), None)
    out = []
    for r in rows:
        why = better = None
        quiet = lambda x: r[x] < -60
        if r["same"] >= 0.9 and not (hit("A", r["t"]) is None) ^ (hit("B", r["t"]) is None):
            continue
        if quiet("la") and quiet("lb"):
            continue
        if quiet("la") != quiet("lb") and (not ref or r["le"] > -50):
            better = "B" if quiet("la") else "A"
            why = f"{'A' if better == 'B' else 'B'} ist hier stumm"
        elif ref and r["talk"] > 0.25 and (r["ea"] > 0.85) != (r["eb"] > 0.85) and min(r["ea"], r["eb"]) < 0.7:
            better = "B" if r["ea"] > 0.85 else "A"
            why = f"{'A' if better == 'B' else 'B'} hat hier Originalton, {better} die Übersetzung"
            if hit(better, r["t"]):
                better, why = "", why + ", die aber versetzt wirkt"
        elif ref and (hit("A", r["t"]) is None) != (hit("B", r["t"]) is None):
            bad = "A" if hit("A", r["t"]) else "B"
            better, why = "BA"["AB".index(bad)], f"Dialog in {bad} um etwa {abs(hit(bad, r['t'])['lag']):.1f} s versetzt".replace(".", ",")
        elif r.get("ab") is not None and abs(r["ab"]) > SAME:
            da, db = r.get("da"), r.get("db")
            why = f"B liegt {abs(r['ab']) * 1000:.0f} ms {'später' if r['ab'] > 0 else 'früher'} als A"
            better = ""
            if da is not None and db is not None and min(abs(da), abs(db)) < 0.25 and abs(abs(da) - abs(db)) > 0.02 and abs(db - da - r["ab"]) < 0.02:
                better = "A" if abs(da) < abs(db) else "B"
                why += f" (Abstand zum Original: A {abs(da) * 1000:.0f} ms, B {abs(db) * 1000:.0f} ms)"
        elif r["same"] < 0.4 and r["talk"] > 0.25 and r.get("ab") is None and (not ref or max(r["ea"], r["eb"]) < 0.85):
            better, why = "", "Verschiedener Ton, nicht eindeutig zu bewerten"
        if why is None:
            continue
        kind = (better, why.split("(")[0].rstrip("0123456789 ms") if "liegt" not in why else "liegt" + why.split("ms ")[1][:6])
        if out and out[-1]["kind"] == kind and r["t"] - out[-1]["b"] <= STEP + 0.1:
            out[-1]["b"] = r["t"] + STEP
        else:
            out.append(dict(a=r["t"], b=r["t"] + STEP, better=better, why=why, kind=kind))
    # ein einzelnes unklares Raster ist meist nur der Rand einer Stelle
    return [{k: v for k, v in s.items() if k != "kind"} for s in out if s["better"] or s["b"] - s["a"] > STEP or "liegt" in s["why"]]


def _blind(spots):
    """Blindtest: X ist zufällig A oder B. Wer oft genug richtig liegt, hört wirklich einen Unterschied."""
    pairs = [[s["wavA"], s["wavB"], fmt_time(s["a"], ms=False)] for s in spots if s.get("wavA") and s.get("wavB")]
    if len(pairs) < 2:
        return ""
    return """<section id="blind"><h2>Blind vergleichen</h2>
<p class="soft">Hörst du den Unterschied wirklich? X ist zufällig A oder B. Höre alle drei und entscheide. Ab etwa acht Runden wird das Ergebnis aussagekräftig.</p>
<p id="bt" class="num"></p><div class="pick"><button onclick="bp('A')">A hören</button><button onclick="bp('B')">B hören</button><button onclick="bp('X')"><b>X hören</b></button></div>
<div class="pick"><button onclick="bg('A')">X ist A</button><button onclick="bg('B')">X ist B</button></div><p id="br" role="status"></p></section>
<script>const P=%s;let k=0,x="A",good=0,all=0,au=null;
const bn=()=>{k=Math.floor(Math.random()*P.length);x=Math.random()<.5?"A":"B";document.getElementById("bt").textContent="Stelle bei "+P[k][2]};
const bp=w=>{if(au)au.pause();const q=w==="X"?x:w;au=new Audio(P[k][q==="A"?0:1]);au.play()};
const chance=(g,n)=>{let s=0,c=1;for(let i=0;i<=n;i++){if(i>=g)s+=c;c=c*(n-i)/(i+1)}return s/2**n};
const bg=w=>{if(au)au.pause();all++;const ok=w===x;good+=ok;const p=chance(good,all);
document.getElementById("br").textContent=(ok?"Richtig, ":"Falsch, ")+"X war "+x+". "+good+" von "+all+" richtig."+(all<8?"":p<.05?" Das ist kein Zufall: Du hörst den Unterschied.":" Das kann auch geraten sein.");bn()};bn();</script>""" % json.dumps(pairs).replace("</", "<\\/")


def _write(path, names, say, spots, dur):
    e, T = html.escape, lambda t: fmt_time(t, ms=False)
    clip = lambda s, k: PS.play(s["wav" + k], T(s["a"])) if s.get("wav" + k) else ""
    rows = "".join(f"<tr><td class='n'>{T(s['a'])}–{T(s['b'])}</td><td>{e(s['why'])}</td><td>{f'<span class="tag {s["better"]}">{s["better"]}</span>' if s['better'] else '–'}</td><td>{clip(s, 'A')}</td><td>{clip(s, 'B')}</td></tr>" for s in spots)
    lane = lambda k: "".join(f"<rect class='{'best' if s['better'] == k else 'odd'}' x='{s['a'] / dur * 1000:.2f}' y='0' width='{max(2, (s['b'] - s['a']) / dur * 1000):.2f}' height='30'><title>{T(s['a'])}: {e(s['why'])}</title></rect>" for s in spots)
    step = next((x for x in (60, 300, 600, 900, 1200, 1800, 3600) if dur / x <= 12), 7200)
    ticks = "".join(f"<span style='left:{t / dur * 100:.2f}%'>{T(t)}</span>" for t in range(0, int(dur), step) if t < 0.95 * dur)
    lanes = "".join(f"<p class='who'><b>{k}</b> <span data-own>{e(n)}</span></p><svg viewBox='0 0 1000 30' preserveAspectRatio='none' role='img' aria-label='Fassung {k}'><rect class='all' x='0' y='0' width='1000' height='30'/>{lane(k)}</svg>" for k, n in zip("AB", names))
    body = (f"<header class='top'><div><h1>Zwei Fassungen im Vergleich</h1><p class='lead'>{e(say)}</p></div></header><section class='lanes' style='margin-top:1.5rem'>{lanes}<div class='ticks' aria-hidden='true'>{ticks}</div>"
            f"<p class='key'><span style='--c:var(--sig)'>Hier ist diese Fassung besser</span><span style='--c:var(--mid)'>Verschieden</span></p></section>" + (f"<section><h2>Unterschiede</h2>{PS.table(('Zeit', 'Unterschied', 'Besser', 'A anhören', 'B anhören'), rows)}</section>" if rows else "") + _blind(spots))
    with open(path, "w", encoding="utf-8") as f:
        f.write(ff.anon(PS.page("Zwei Fassungen im Vergleich", body, css=".lanes svg{display:block;width:100%;height:2.4rem;margin:.3rem 0 .9rem}.all{fill:var(--track)}.odd{fill:var(--mid)}.best{fill:var(--sig)}.who{overflow-wrap:anywhere}")))
