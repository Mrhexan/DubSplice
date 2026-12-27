"""HTML-Bericht mit Schnittliste, Hinweisen und Hörproben."""
import difflib
import html
import os
import re

from . import control as CT
from . import diagnose as DG
from . import pagestyle as PS
from .ff import fmt_time
from .version import VERSION


def _conf(seg, plan):
    if seg["src"] != "de":
        return "", ""
    p = _plan_of(seg, plan)
    if seg.get("video_bad"):
        return "Bild passt nicht – bitte prüfen", "low"
    ncc = p.get("ncc") or 0
    # Klingt die Synchronfassung anders gemischt, ist der Tonvergleich schwach, obwohl alles stimmt: Bild und viele einige Messpunkte zählen dann genauso
    if (seg.get("vmatch") or 0) >= 0.8 and (p.get("n_anchor") or 0) >= 6 and (p.get("d_spread_ms") if p.get("d_spread_ms") is not None else 99) <= 20:
        return "hoch", "ok"
    cuts = [c for c in (p.get("cut_in"), p.get("cut_out")) if c is not None]
    cut = min(cuts) if cuts else 1.0
    if p.get("n_anchor", 0) >= 2 and ncc >= 0.5 and cut >= 0.35:
        return "hoch", "ok"
    if p.get("n_anchor", 0) >= 1 and ncc >= 0.4 and cut >= 0.2:
        return "mittel", "mid"
    return "niedrig – bitte anhören", "low"


def _plan_of(seg, plan):
    r = seg.get("run")
    return plan[r] if isinstance(r, int) and 0 <= r < len(plan) else {}


ERR_NAMES = {"loss": "Zeitverlust", "gain": "Zusatzdaten", "dropout": "Aussetzer", "click": "Knackser"}


CSS = PS.BASE + """
.top{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:1rem 2.5rem;align-items:start}.mark{text-align:right}.mark strong{display:block;font:700 3.6rem/1 "DIN Alternate",Bahnschrift,"Avenir Next","Segoe UI",sans-serif}.mark span{color:var(--soft)}
.state{display:inline-block;margin:0 .6rem 0 0;padding:.1rem .6rem;border-radius:3px;font-weight:600;font-size:1rem;vertical-align:.12em}.state.gelb{background:var(--sig);color:#0a0a0a}.state.rot{background:var(--bad);color:#fff}.state.gruen{background:var(--ink);color:var(--page)}
section{background:var(--sheet);border-radius:4px;padding:1.5rem;margin-top:1rem;scroll-margin-top:4rem}section>h2{font-size:1.35rem;margin-bottom:.9rem}section>h2+.soft{margin:-.5rem 0 1rem;max-width:46rem}
.menu{position:sticky;top:0;z-index:2;display:flex;flex-wrap:wrap;gap:.2rem 1.4rem;background:var(--page);padding:.8rem 0;margin-top:1.2rem}.menu a{color:var(--soft);text-decoration:none}.menu a:hover{color:var(--ink);text-decoration:underline}
.bar{position:relative}.bar svg{display:block;width:100%;height:3.4rem}.de{fill:var(--track)}.alt{fill:var(--mid)}.sil{fill:var(--line)}.orig{fill:var(--sig)}.pins{position:relative;height:1.7rem}.pins a{position:absolute;transform:translateX(-50%);min-width:1.35rem;height:1.35rem;padding:0 .25rem;border-radius:3px;background:var(--ink);color:var(--page);font-size:.75rem;font-weight:700;line-height:1.35rem;text-align:center;text-decoration:none}.pins a.act{background:var(--bad);color:#fff}
.k-de{--c:var(--track)}.k-orig{--c:var(--sig)}.k-alt{--c:var(--mid)}.k-sil{--c:var(--line)}
.parts{display:grid;grid-template-columns:repeat(auto-fit,minmax(9.5rem,1fr));gap:1.1rem 2rem;margin:0;padding:0;list-style:none}.parts b{display:flex;justify-content:space-between;font-weight:600}.parts i{display:block;height:.45rem;margin:.35rem 0;background:var(--line);border-radius:2px;overflow:hidden}.parts i span{display:block;height:100%;background:var(--ink)}.parts .weak span{background:var(--sig)}.parts .bad span{background:var(--bad)}
.finds{list-style:none;margin:0;padding:0}.finds li{display:grid;grid-template-columns:2rem minmax(0,1fr);gap:.2rem .8rem;padding:1rem 0;border-top:1px solid var(--line);scroll-margin-top:4rem}.finds li:first-child{border-top:0;padding-top:0}.finds .nr{display:grid;place-items:center;width:1.6rem;height:1.6rem;border-radius:3px;background:var(--sig);color:#0a0a0a;font-weight:700;font-size:.875rem}.finds .act .nr{background:var(--bad);color:#fff}.finds h3{font-size:1.1rem;line-height:1.4}.finds li>div>*{max-width:52rem}
.finds p{margin-top:.3rem}.finds li:target{outline:2px solid var(--ink);outline-offset:4px}.at{display:flex;flex-wrap:wrap;gap:.35rem;margin-top:.55rem;align-items:center}.at span{font-variant-numeric:tabular-nums;border:1px solid var(--line);border-radius:3px;padding:.15rem .55rem;font-size:.875rem}
.play{font:inherit;font-size:.875rem;font-variant-numeric:tabular-nums;color:inherit;background:none;border:1px solid var(--ink);border-radius:3px;padding:.15rem .6rem;cursor:pointer;white-space:nowrap}.play::before{content:"\\25B6";margin-right:.4rem;font-size:.7em;vertical-align:.1em}.play:hover,.play[aria-pressed=true]{background:var(--ink);color:var(--page)}
.two{display:grid;grid-template-columns:repeat(auto-fit,minmax(20rem,1fr));gap:1.2rem 2.5rem}.two h3{font-size:1rem;margin-bottom:.3rem}.two p{overflow-wrap:anywhere}.facts{display:grid;grid-template-columns:max-content minmax(0,1fr);gap:.3rem 1.5rem;margin:1.2rem 0 0;padding-top:1rem;border-top:1px solid var(--line)}.facts dt{color:var(--soft)}.facts dd{margin:0;overflow-wrap:anywhere}
ul.ok{list-style:none;margin:0;padding:0}.ok li{padding:.25rem 0 .25rem 1.7rem;text-indent:-1.7rem}.ok li::before{content:"\\2713";display:inline-block;width:1.7rem;text-indent:0;font-weight:700}.ok .no{font-weight:600}.ok .no::before{content:"\\2717";color:var(--bad)}
.wide{overflow-x:auto}table{border-collapse:collapse;width:100%;font-size:.9375rem}th{text-align:left;font-weight:600;color:var(--soft);font-size:.875rem}th,td{padding:.5rem 1rem .5rem 0;border-bottom:1px solid var(--line);vertical-align:top}td.n{font-variant-numeric:tabular-nums;white-space:nowrap}tr:last-child td{border-bottom:0}td small{display:block}
.tag{display:inline-block;padding:0 .5rem;border-radius:3px;font-size:.8125rem;white-space:nowrap;background:var(--track);color:var(--sheet)}.tag.en{background:var(--sig);color:#0a0a0a}.tag.sil{background:var(--line);color:var(--ink)}.tag.alt{background:var(--mid);color:#0a0a0a}.low{font-weight:600}.low::before{content:"";display:inline-block;width:.55rem;height:.55rem;margin-right:.4rem;background:var(--sig)}
details{margin-top:1rem}section>details{border-top:1px solid var(--line);margin:0;padding:.75rem 0}section>details:first-of-type{border-top:0}details>summary{cursor:pointer;font-weight:600}details[open]>summary{margin-bottom:.7rem}details ul:not(.finds):not(.ok){margin:0;padding-left:1.2rem}details p{max-width:52rem}
.jump{display:flex;align-items:baseline;gap:.9rem;margin-bottom:1rem;font-family:"DIN Alternate",Bahnschrift,"Avenir Next",sans-serif}.jump span:first-child{font-size:1.6rem;color:var(--soft);text-decoration:line-through}.jump b{font-size:2.4rem;line-height:1}.key b{font-weight:inherit}th::first-letter{text-transform:uppercase}.pick{display:flex;flex-wrap:wrap;gap:.4rem;margin:.8rem 0}.pick button{font:inherit;color:inherit;background:none;border:1px solid var(--line);border-radius:4px;padding:.3rem .9rem;cursor:pointer}.pick button[aria-pressed=true]{background:var(--ink);color:var(--page);border-color:var(--ink)}
#deck{position:fixed;left:50%;bottom:1rem;transform:translateX(-50%);z-index:3;display:flex;gap:1rem;align-items:center;background:var(--sheet);border:1px solid var(--ink);border-radius:4px;padding:.5rem .8rem;box-shadow:0 6px 24px rgb(0 0 0/.18)}#deck audio{height:2.2rem;width:min(24rem,60vw)}
footer{margin-top:1.5rem;color:var(--soft);font-size:.875rem}:root{--bad:#c62828}
@media(max-width:40rem){main{padding:1.5rem 1rem 5rem}.top{grid-template-columns:minmax(0,1fr)}.mark{text-align:left}section{padding:1.1rem}.pins{display:none}.ticks span:nth-child(even){display:none}}
@media print{.menu,.pick,#deck,.play{display:none!important}body{background:#fff}main{max-width:none;padding:0}section{padding:1rem 0;break-inside:auto}.finds li,tr{break-inside:avoid}}
"""
JS = """
const D=document.querySelector('#deck'),A=D.querySelector('audio'),W=D.querySelector('strong');let on=null;const off=()=>{on&&on.setAttribute('aria-pressed','false')};
document.querySelectorAll('.play').forEach(b=>b.onclick=()=>{if(on===b&&!A.paused){A.pause();return}off();if(on!==b)A.src=b.dataset.src;on=b;W.textContent=b.dataset.t;D.hidden=false;A.play().catch(()=>{W.textContent=D.dataset.gone})});
A.onplay=()=>on.setAttribute('aria-pressed','true');A.onpause=off;
const B=[...document.querySelectorAll('.pick button')],T=[...document.querySelectorAll('#cuts tr[data-k]')];B.forEach(b=>b.onclick=()=>{B.forEach(x=>x.setAttribute('aria-pressed',x===b));T.forEach(r=>{r.hidden=!!b.dataset.k&&!r.dataset.k.split(' ').includes(b.dataset.k)})});
let was=[];addEventListener('beforeprint',()=>{was=[...document.querySelectorAll('details:not([open])')];was.forEach(d=>{d.open=true})});addEventListener('afterprint',()=>was.forEach(d=>{d.open=false}));
"""


def _details(s, d, plan, chk):
    """Was es zu diesem Stück zu sagen gibt: [(Text, wichtig?)]"""
    res, out = d["res"], []
    if s["src"] == "de":
        p = _plan_of(s, plan)
        out.append((f"{d['an']} ab {fmt_time(s['a'] + s['d'])}", False))
        out.append((f"Versatz {s['d'] * 1000:+.2f} ms" + (f", Streuung {p['d_spread_ms']:.2f} ms, {p['n_anchor']} Messpunkte" if p.get("d_spread_ms") is not None else ""), False))
        if s.get("vmatch") is not None:
            out.append((f"Bild: {max(0.0, s['vmatch']) * 100:.0f} % Übereinstimmung", False))
        if chk.get(s.get("check")):
            out.append((f"Prüfpunkt {s['check']}: {chk[s['check']]['title']}", False))
        if s.get("level_jump") is not None:
            out.append((f"Pegelsprung {s['level_jump']:+.0f} dB am Anfang – bitte anhören", True))
        if p.get("cut_video_ms") is not None:
            out.append((f"Ende per Bild auf den Kameraschnitt gelegt ({p['cut_video_ms']:+.0f} ms)", False))
    elif s["src"] == "sil":
        out.append((f"Empfangsfehler übernommen: {s['err']['ms']:.1f} ms fehlen in der Aufnahme" if s.get("err") else "Stille", False))
    elif s.get("alt"):
        out.append(("fehlt in der ersten Fassung", False))
    else:
        t = f"Brücke über Schnitt ({d['an']})" if s.get("bridge") else "eingefügt"
        if chk.get(s.get("check")):
            t = f"Prüfpunkt {s['check']}: {chk[s['check']]['title']}"
        if s.get("glitch") and s.get("err"):
            e = s["err"]
            t = f"kleiner Schnittunterschied ({e['ms']:.0f} ms) – Fehlendes aus {d['rn']}" if e.get("edit") else f"Empfangsfehler ({ERR_NAMES.get(e['type'], '')}, {e['ms']:.0f} ms): {e.get('action', 'ersetzt')}"
        out.append((t, False))
        for lab, k in (("Anfang", "moved_in"), ("Ende", "moved_out")):
            if m := s.get(k):
                out.append((f"{lab}: " + (f"mitten in Sprache ({d['an']})!" if m["de_speech"] else "in Sprechpause") + (f", um {abs(m['moved']) * 1000:.0f} ms verschoben" if abs(m["moved"]) > 0.005 else ""), m["de_speech"]))
        if w := next((w for w in res.get("why") or [] if abs(w["a"] - s["a"]) < 0.05), None):
            out.append((w["why"], False))
            if w["open"]:
                out.append(("bitte nachhören", True))
    if s.get("manual"):
        out.append(("in der Kontrolle von Hand geändert", False))
    if c := next((c for c in res.get("cuts") or [] if abs(c["t"] - s["a"]) < 0.05), None):
        out.append((f"Übergang am Anfang: {c['points']} von 100" + (f" ({', '.join(c['why'])})" if c["why"] else ""), False))
    return out


def _bar(d, finds):
    """Der ganze Film als Leiste: welche Spur wo läuft, darüber die Befunde mit Nummer"""
    segs, SR = d["segs"], d["sr"]
    full = max(1.0, d["n_out"] / SR)
    kind = lambda s: "de" if s["src"] == "de" else "sil" if s["src"] == "sil" else "alt" if s.get("alt") else "orig"
    runs = []
    for s in segs:
        a, b, k = s["n0"] / SR, s["n1"] / SR, kind(s)
        if runs and runs[-1][2] == k and a - runs[-1][1] < 0.05:
            runs[-1][1] = b
        else:
            runs.append([a, b, k])
    # erst die Synchronfassung, darüber das andere: Auch ein sehr kurzes Stück bleibt so sichtbar
    svg = "".join(f"<rect class='{k}' x='{a / full * 1000:.2f}' y='0' width='{max((b - a) / full * 1000, 0 if k == 'de' else 1):.2f}' height='40'/>" for a, b, k in sorted(runs, key=lambda r: r[2] != "de"))
    pins, last = "", -9.0
    for a, n, act in sorted((p[0], n, act) for n, act, places in finds for p in places):
        x = a / full * 100
        if x - last >= 2.2:                      # dichter stünden die Nummern übereinander
            last = x
            pins += f"<a class='{'act' if act else ''}' href='#b{n}' style='left:{min(99, max(1, x)):.2f}%' title='{fmt_time(a, ms=False)}'>{n}</a>"
    step = next((s for s in (60, 300, 600, 900, 1200, 1800, 3600) if full / s <= 12), 7200)
    ticks = "".join(f"<span style='left:{t / full * 100:.2f}%'>{fmt_time(t, ms=False)}</span>" for t in range(0, int(full), step) if t < 0.95 * full)
    names = dict(de=d["an"], orig=d["rn"], alt=f"{d['an']} (zweite Fassung)", sil="Stille")
    sums = {k: sum(b - a for a, b, q in runs if q == k) for k in names}
    key = "".join(f"<span class='k-{k}'><b>{html.escape(names[k])}</b> {fmt_time(v, ms=False)} ({v / full * 100:.0f} %)</span>" for k, v in sums.items() if v > 0.05)
    return (f"<div class='bar'>{f'<div class=pins>{pins}</div>' if pins else ''}<svg viewBox='0 0 1000 40' preserveAspectRatio='none' role='img' aria-label='Welche Tonspur wo läuft'>{svg}</svg><div class='ticks' aria-hidden='true'>{ticks}</div><p class='key'>{key}</p></div>")


def _alike(a, b):
    """Derselbe Befund, auch wenn sich Zahlen geändert haben?"""
    key = lambda t: re.sub(r"Stellen", "Stelle", re.sub(r"\b(einer|eine|ein)\b|\d[\d.,:]*", "#", t))
    return difflib.SequenceMatcher(None, key(a), key(b)).ratio() > 0.8


def _change(before, grade, diag):
    """Abschnitt „Seit dem letzten Mal“. before: dict(total, titles, time) der bisherigen Fassung aus denselben Quellen"""
    if not before:
        return ""
    old, new, e = before["titles"], [x["title"] for x in diag if x["level"] != DG.INFO], html.escape
    gone, more = [t for t in old if not any(_alike(t, n) for n in new)], [t for t in new if not any(_alike(t, o) for o in old)]
    was, now = before.get("total"), (grade or {}).get("total")
    if not gone and not more and (was is None or now is None or was == now):
        return ""
    marks = f"<p class='jump'><span>{was}</span><b>{now}</b><span class='soft'>Punkte</span></p>" if was is not None and now is not None else ""
    part = lambda title, xs, k: f"<div><h3>{title}</h3><ul class='ok'>{''.join(f'<li class={k}>{e(t)}</li>' for t in xs)}</ul></div>" if xs else ""
    return (f"<section id='vorher'><h2>Seit dem letzten Mal</h2><p class='soft'><span>Verglichen mit der Fassung vom {e(before['time'])}, aus denselben Quellen.</span></p>{marks}<div class='two'>{part('Behoben', gone, 'yes')}{part('Neu dazugekommen', more, 'no')}</div></section>")


def write(path, d):
    from . import titles as TT
    from .ff import anon
    res, segs, SR, job, e, T = d["res"], d["segs"], d["sr"], d["job"], html.escape, lambda t: fmt_time(t, ms=False)
    plan, chk = res["plan"], {c["id"]: c for c in res.get("checks", [])}
    rel = lambda f: os.path.relpath(f, os.path.dirname(path)).replace("\\", "/")
    prev = {i: rel(f) for i, f in d["previews"]}
    play = lambda src, t: f"<button type='button' class='play' data-src='{e(src)}' data-t='{T(t)}'>{T(t)}</button>"
    table = lambda head, rows, kind="": f"<div class='wide'><table{kind}><tr>{''.join(f'<th>{h}</th>' for h in head)}</tr>{rows}</table></div>"
    fold = lambda title, body, n=None: f"<details><summary>{title}{f' ({n})' if n is not None else ''}</summary>{body}</details>"

    # --- Ergebnis
    col, why = res.get("ampel") or ("–", "")
    word = {"grün": "In Ordnung", "gelb": "Bitte prüfen", "rot": "Unsicher"}.get(col, "")
    diag, grade = res.get("diagnose") or [], res.get("grade")
    lead = DG.summary(diag, bool(grade) and grade["total"] < 60) if diag else why
    parts = ""
    if grade and grade.get("full"):
        parts = "<section id='note'><h2>Bewertung</h2><p class='soft'>Der Dub Doctor hat den fertigen Film unabhängig nachgemessen.</p><ul class='parts'>" + "".join(
            f"<li><b><span>{e(p['name'])}</span><span class='num'>{p['points']}</span></b><i class='{'bad' if p['points'] < 40 else 'weak' if p['points'] < 70 else ''}'><span style='width:{p['points']}%'></span></i>{f'<small>{e(p["text"])}</small>' if p['text'] else ''}</li>"
            for p in (grade.get("full") or {}).get("parts") or [] if p["points"] is not None) + "</ul></section>"

    # --- Befunde, das Wichtigste zuerst, mit den Hörproben in ihrer Nähe
    near = lambda a, b: next((i for i in sorted(prev, key=lambda i: abs(segs[i]["n0"] / SR - a)) if a - 6 <= segs[i]["n0"] / SR <= max(b, a) + 6), None)

    def find(n, x):
        spots, used = "", set()
        for a, b in x["places"][:12]:
            i = near(a, b)
            if i is not None and i not in used:
                used.add(i)
                spots += play(prev[i], a)
            else:
                spots += f"<span>{T(a)}{f'–{T(b)}' if b - a >= 1 else ''}</span>"
        if len(x["places"]) > 12:
            spots += f"<small>und {len(x['places']) - 12} weitere</small>"
        return (f"<li id='b{n}' class='{'act' if x['level'] == DG.ACT else ''}'><span class='nr'>{n}</span><div><h3>{e(x['title'])}</h3>" + (f"<p class='soft'>{e(x['cause'])}</p>" if x["cause"] else "") + (f"<p><b>Was tun:</b> <span>{e(x['advice'])}</span></p>" if x["advice"] else "")
                + (f"<div class='at'>{spots}</div>" if spots else "") + "</div></li>")
    todo, info = [x for x in diag if x["level"] != DG.INFO], [x for x in diag if x["level"] == DG.INFO]
    known = "".join(f"<li><b>{e(x['title'])}</b>" + (f" <span>{e(x['cause'])}</span>" if x["cause"] else "") + (f" <span>({e(DG.where(x['places'], 6))})</span>" if x["places"] else "") + "</li>" for x in info)
    found = ("<section id='tun'><h2>Zu tun</h2>" + ("<ol class='finds'>" + "".join(find(n, x) for n, x in enumerate(todo, 1)) + "</ol>" if todo else f"<p>{e(why) if not diag else 'Hier wartet nichts auf dich. Der Film kann so bleiben.'}</p>")
             + (fold("Gut zu wissen", f"<ul>{known}</ul>", len(info)) if info else "") + "</section>")

    # --- Dialoge
    talk = "".join(f"<tr><td class='n'>{T(x['a'])}–{T(x['b'])}</td><td>{e(CT.text(x, d['an']))}</td><td>{play(rel(x['wav']), x['a']) if x.get('wav') else ''}</td></tr>" for x in res.get("dialog") or [])
    talk += "".join(f"<tr><td class='n'>{T(a)}–{T(b)}</td><td>Im Original wird gesprochen, in der neuen Spur nicht</td><td></td></tr>" for a, b in res.get("silent") or [])
    talk += "".join(f"<tr><td class='n'>{a}–{b}</td><td>{e(t)}</td><td>{play(rel(w), sum(float(x) * 60 ** k for k, x in enumerate(reversed(a.split(':'))))) if w else ''}</td></tr>" for a, b, t, w in d.get("talk") or [])
    talk = table(("Zeit", "Befund", "Hörprobe"), talk) if talk else "<p>Alle Dialoge passen zum Original.</p>" if "dialog" in res else "<p>Nicht durchgeführt.</p>"

    # --- Dateien
    ins = [s for s in segs if s["src"] == "en" and not s.get("glitch") and not s.get("alt")]
    lu, tc, fc = res.get("loud") or {}, res.get("tech"), res.get("final_check")
    who = lambda head, p, text, dur: f"<div><h3>{head}</h3><p title='{e(p)}'>{e(os.path.basename(p))}</p><p class='soft'>{e(re.sub(r'^#\d+: (?:\w+ – )?| – [\d:]+$', '', text))}, {T(dur)}</p></div>"
    facts = [("Neue Tonspur", f"{d['fmt']}, {d['layout']}, {SR} Hz" + (f", {d['bitrate']}" if d["bitrate"] else "") + (", unverändert übernommen (nicht neu kodiert)" if res.get("copied") else ""))]
    if lu.get("new") is not None:
        facts.append(("Lautheit", (f"neue Spur {lu['new']:.1f} LUFS" + (f" · {d['rn']} {lu['ref']:.1f} LUFS" if lu.get("ref") is not None else "")).replace(".", ",")))
    facts += [("Tempo-Korrektur", f"{res['tempo_name']} (Faktor {float(res['ratio']):.6f})"), (f"Eingefügt ({d['rn']})", f"{len(ins)} Stück, zusammen {sum((s['n1'] - s['n0']) for s in ins) / SR:.1f} s".replace(".", ",") + (f". Im Klang angeglichen ({res['tone']})" if res.get("tone") else ""))]
    if d["n_forced"]:
        facts.append(("Forced-Untertitel", f"{d['n_forced']} Zeilen"))
    facts += [("Dauer der Verarbeitung", f"{d['secs'] / 60:.1f} min".replace(".", ",")), ("Datei", d["out"])]
    checked = "<ul class='ok'>" + "".join(f"<li class='no'>{e(x)}</li>" for x in fc["problems"]) + "".join(f"<li>{e(x)}</li>" for x in fc["lines"]) + "</ul>" if fc else "<p>Nicht durchgeführt.</p>"
    files = (f"<section id='datei'><h2>Datei</h2><div class='two'>{who('Referenz (' + e(d['rn']) + ')', job['en_path'], d['ea'], res['E_dur'])}{who('Angepasst (' + e(d['an']) + ')', job['de_path'], d['da'], res['G_dur'] / float(res['ratio']))}</div>"
             f"<dl class='facts'>{''.join(f'<dt>{e(k)}</dt><dd>{e(v)}</dd>' for k, v in facts)}</dl></section><section><h2>Kontrolle der fertigen Datei</h2>{checked}</section>")

    # --- Technische Einzelheiten, zugeklappt
    more = ""
    if tc:
        rows = "".join(f"<tr><td>{e(r['label'])}</td>" + "".join(f"<td>{e(r[k]) if r['same'] else '<b>' + e(r[k]) + '</b>'}</td>" for k in "ab") + "</tr>" for r in tc["rows"])
        more += fold("Die beiden Quellen", table(("", f"Referenz ({e(d['rn'])})", f"Angepasst ({e(d['an'])})"), rows) + "<p class='soft'>Unterschiede sind fett.</p>" + "".join(f"<p>{e(n)}</p>" for n in tc["notes"]))
    if chk:
        rows = ""
        for c in res["checks"]:
            opt = {o["key"]: o["label"] for o in c["opts"]}
            rows += (f"<tr id='p{c['id']}'><td class='n'>{c['id']}</td><td class='n'>{T(c['a'])}–{T(c['b'])}</td><td><b>{e(c['title'])}</b><small>{e(c['detail'])}</small></td><td>{e(opt.get(c['choice'], c['choice']))}"
                     + ("" if c["choice"] == c["default"] else f"<small>Vorschlag war: {e(opt.get(c['default'], ''))}</small>") + "</td></tr>")
        more += fold("Prüfpunkte", "<p class='soft'>Stellen, die DubSplice nicht eindeutig entscheiden konnte, mit Befund und Entscheidung.</p>" + table(("Nr.", "Zeit", "Befund", "Entscheidung"), rows), len(chk))
    if errs := res.get("errors", []):
        edit = bool(res.get("edit_mode"))
        rows = "".join(f"<tr><td class='n'>{fmt_time(x['at'])}</td><td>{ERR_NAMES.get(x['type'], x['type'])}</td><td class='n'>{x['ms']:.1f} ms</td><td>{e(x.get('action', ''))}{'' if x.get('sure', True) else ' (Position ungenau)'}</td></tr>" for x in errs)
        text = ("Versatzsprünge innerhalb eines Abschnitts. Da es keine TV-Aufnahme ist, gelten sie als kleine Schnittunterschiede: Fehlendes kommt aus der Referenz, Überzähliges wird entfernt – nie Stille." if edit else
                "Fehlende Millisekunden werden nie einfach stumm gelassen, außer die Referenz ist dort selbst still.")
        more += fold("Kleine Schnittunterschiede (keine TV-Aufnahme)" if edit else "Empfangsfehler in der angepassten Spur", f"<p class='soft'>{text}</p>" + table(("Zeit", "Art", "Länge", "Behandlung"), rows), len(errs))
    if un := res.get("unused_de") or []:
        rr = float(res["ratio"])
        more += fold(f"Nicht verwendete Teile der Fassung {e(d['an'])}", "<p class='soft'>Zeiten dieser Fassung, ab 5 Sekunden Länge.</p><div class='at'>" + "".join(f"<span>{T(a / rr)}–{T(b / rr)}</span>" for a, b in un) + "</div>", len(un))
    if d["warns"]:
        more += fold("Alle Einzelhinweise", "<ul>" + "".join(f"<li>{e(w)}</li>" for w in d["warns"]) + "</ul>", len(d["warns"]))

    # --- Schnittliste
    rows, count = "", {"": len(segs), "en": 0, "low": 0}
    for i, s in enumerate(segs):
        k = "sil" if s["src"] == "sil" else "alt" if s.get("alt") else s["src"]
        name = {"de": d["an"] + (" (umgestellt)" if s.get("reorder") else ""), "sil": "Stille", "alt": f"{d['an']} (zweite Fassung)", "en": d["rn"]}[k]
        conf, cls = _conf(s, plan)
        said = d["said"][i] if d.get("said") else _details(s, d, plan, chk)
        low = cls == "low" or any(x[1] for x in said)
        count["en"] += k == "en"
        count["low"] += low
        lines = "".join((f"<small>{'<b>' if big else ''}{e(t)}{'</b>' if big else ''}</small>" if j else f"<span>{e(t)}</span>") for j, (t, big) in enumerate(said))
        rows += (f"<tr data-k='{k}{' low' if low else ''}'><td class='n'>{i + 1}</td><td class='n'>{fmt_time(s['a'])}<small>bis {fmt_time(s['b'])}</small></td><td class='n'>{(s['n1'] - s['n0']) / SR:.1f} s</td><td><span class='tag {k}'>{e(name)}</span></td><td>{lines}"
                 + (f"<small>Überblendung {s.get('xf', 0) * 1000:.0f} ms</small>" if i and s.get("xf") else "") + f"</td><td class='n'>{f'{s["gain"]:+.1f} dB' if s['src'] == 'en' else ''}</td><td><span class='{cls}'>{conf}</span></td><td>{play(prev[i], s['a']) if i in prev else ''}</td></tr>")
    pick = "".join(f"<button type='button' data-k='{k}' aria-pressed='{'false' if k else 'true'}'><span>{name}</span> ({count[k]})</button>" for k, name in (("", "Alle"), ("en", e(d["rn"])), ("low", "Unsicher")) if count[k] or not k)
    cuts = ("<section id='schnitt'><details id='cuts'><summary>Schnittliste (" + str(len(segs)) + ")</summary><p class='soft'>Zeiten im fertigen Film. Jede Hörprobe reicht von 5 s vor bis 5 s nach dem Übergang.</p><div class='pick'>" + pick + "</div>"
            + table(("Nr.", "Zeit", "Länge", "Quelle", "Einzelheiten", "Pegel", "Sicherheit", "Hörprobe"), rows) + "</details></section>")

    title, year = TT.label(os.path.basename(d["out"]))
    numbers = [(n, x["level"] == DG.ACT, x["places"]) for n, x in enumerate(todo, 1)]
    menu = "".join(f"<a href='#{k}'>{n}</a>" for k, n in (("tun", "Zu tun"), *([("note", "Bewertung")] if parts else []), ("dialoge", "Dialoge"), ("datei", "Datei"), *([("technik", "Einzelheiten")] if more else []), ("schnitt", "Schnittliste")))
    doc = (f"<!DOCTYPE html><html lang='de'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><title>Bericht: {e(title)}</title><style>{CSS}</style></head><body><main>"
           f"<header class='top'><div><h1 data-own>{e(title)}{f' <span>{year}</span>' if year else ''}</h1><p class='lead'>{f'<span class="state {col.replace("ü", "ue")}">{word}</span>' if word else ''}<span>{e(lead)}</span></p></div>"
           + (f"<p class='mark' title='Note des Dub Doctors, höchstens 100'><strong>{grade['total']}</strong><span>{e(grade['grade'])}</span></p>" if grade else "") + f"</header><nav class='menu' aria-label='Inhalt'>{menu}</nav>"
           f"<section style='margin-top:0'>{_bar(d, numbers)}</section>{found}{_change(d.get('before'), grade, diag)}{parts}<section id='dialoge'><h2>Dialoge</h2><p class='soft'>Verglichen wird, wann im Original und in der neuen Spur gesprochen wird. Gemeldet wird ab etwa einer halben Sekunde Versatz, kleinere Unterschiede haben auch gute Synchronfassungen.</p>{talk}</section>{files}"
           + (f"<section id='technik'><h2>Einzelheiten</h2>{more}</section>" if more else "") + cuts + f"<footer>DubSplice {VERSION}</footer></main><div id='deck' role='group' aria-label='Hörprobe' data-gone='Hörprobe fehlt' hidden><strong class='num'></strong><audio controls></audio></div><script>{JS}</script></body></html>")
    with open(path, "w", encoding="utf-8") as f:
        f.write(anon(doc))
