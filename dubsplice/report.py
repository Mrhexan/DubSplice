"""HTML-Bericht mit Schnittliste, Hinweisen und Hörproben."""
import difflib
import html
import os
import re

from . import control as CT
from . import diagnose as DG
from . import doctor as DO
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


JS = """
document.querySelectorAll('a.row').forEach(a=>a.addEventListener('click',()=>{document.querySelector('#cuts').open=true;document.querySelector('.pick button').click()}));
const B=[...document.querySelectorAll('.pick button')],T=[...document.querySelectorAll('#cuts tr[data-k]')];B.forEach(b=>b.onclick=()=>{B.forEach(x=>x.setAttribute('aria-pressed',x===b));T.forEach(r=>{r.hidden=!!b.dataset.k&&!r.dataset.k.split(' ').includes(b.dataset.k)})});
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


PINS = re.compile(r"<section id='pins'>.*?</section>", re.S)


def pins(path, marks):
    """Eigene Lesezeichen in einen fertigen Bericht schreiben. marks: [dict(t, note)], leer nimmt sie wieder heraus. Ohne Änderung bleibt die Datei unberührt."""
    try:
        with open(path, encoding="utf-8") as f:
            old = f.read()
        rows = "".join(f"<tr><td class='n'>{fmt_time(x['t'], ms=False)}</td><td data-own>{html.escape(x['note'])}</td></tr>" for x in marks)
        box = f"<section id='pins'><h2>Lesezeichen</h2>{PS.table(('Zeit', 'Notiz'), rows)}</section>" if marks else ""
        bare = PINS.sub("", old)
        new = bare.replace("<section id='dialoge'>", box + "<section id='dialoge'>", 1)
        if new != old:
            with open(path, "w", encoding="utf-8") as f:
                f.write(new)
    except OSError as x:
        from .ff import dbg
        dbg(f"[Bericht] Lesezeichen nicht eingetragen: {x}")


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
    play, table = lambda src, t: PS.play(src, T(t)), PS.table
    fold = lambda title, body, n=None: f"<details><summary>{title}{f' ({n})' if n is not None else ''}</summary>{body}</details>"

    # --- Ergebnis
    col, why = res.get("ampel") or ("–", "")
    word = {"grün": "In Ordnung", "gelb": "Bitte prüfen", "rot": "Unsicher"}.get(col, "")
    diag, grade = DG.merge(res.get("diagnose") or []), res.get("grade")
    lead = DG.summary(diag) if diag else why
    parts = ""
    if grade and grade.get("full"):
        parts = "<section id='note'><h2>Bewertung</h2><p class='soft'>Der Dub Doctor hat den fertigen Film unabhängig nachgemessen.</p>" + PS.bars(grade["full"].get("parts") or []) + "</section>"
    if (res.get("proof") or {}).get("share") is not None:
        from . import evidence as EV
        parts += f"<section id='belege'><h2>Belege</h2><p>{html.escape(EV.told(res['proof']))}</p>" + ("<p class='soft'>" + ", ".join(f"{fmt_time(a, ms=False)} bis {fmt_time(b, ms=False)}" for a, b in res["proof"]["open"][:60]) + "</p>" if res["proof"]["open"] else "") + "</section>"

    # --- Befunde, das Wichtigste zuerst, mit den Hörproben in ihrer Nähe
    near = lambda a, b: next((i for i in sorted(prev, key=lambda i: abs(segs[i]["n0"] / SR - a)) if a - 6 <= segs[i]["n0"] / SR <= max(b, a) + 6), None)

    row = lambda t: next((i for i, s in enumerate(segs) if t < s["n1"] / SR), len(segs) - 1)

    def find(n, x):
        spots, used = "", set()
        for a, b in x["places"][:12]:
            i = near(a, b)
            if i is not None and i not in used:
                used.add(i)
                spots += play(prev[i], a)
            else:
                spots += f"<a class='row' href='#c{1 + row(a)}' title='In der Schnittliste zeigen'>{T(a)}{f'–{T(b)}' if b - a > 1 else ''}</a>"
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
        name = {"de": d["an"] + (" (umgestellt)" if s.get("reorder") else ""), "sil": "Stille", "alt": f"{d['an']} (zweite Fassung)", "en": d["rn"] + (" ohne Stimme" if s.get("calm") else "")}[k]
        conf, cls = _conf(s, plan)
        said = d["said"][i] if d.get("said") else _details(s, d, plan, chk)
        low = cls == "low" or any(x[1] for x in said)
        count["en"] += k == "en"
        count["low"] += low
        lines = "".join((f"<small>{'<b>' if big else ''}{e(t)}{'</b>' if big else ''}</small>" if j else f"<span>{e(t)}</span>") for j, (t, big) in enumerate(said))
        rows += (f"<tr id='c{i + 1}' data-k='{k}{' low' if low else ''}'><td class='n'>{i + 1}</td><td class='n'>{fmt_time(s['a'])}<small>bis {fmt_time(s['b'])}</small></td><td class='n'>{(s['n1'] - s['n0']) / SR:.1f} s</td><td><span class='tag {k}'>{e(name)}</span></td><td>{lines}"
                 + (f"<small>Überblendung {s.get('xf', 0) * 1000:.0f} ms</small>" if i and s.get("xf") else "") + f"</td><td class='n'>{f'{s["gain"]:+.1f} dB' if s['src'] == 'en' else ''}</td><td><span class='{cls}'>{conf}</span></td><td>{play(prev[i], s['a']) if i in prev else ''}</td></tr>")
    pick = "".join(f"<button type='button' data-k='{k}' aria-pressed='{'false' if k else 'true'}'><span>{name}</span> ({count[k]})</button>" for k, name in (("", "Alle"), ("en", e(d["rn"])), ("low", "Unsicher")) if count[k] or not k)
    cuts = ("<section id='schnitt'><details id='cuts'><summary>Schnittliste (" + str(len(segs)) + ")</summary><p class='soft'>Zeiten im fertigen Film. Jede Hörprobe reicht von 5 s vor bis 5 s nach dem Übergang.</p><div class='pick'>" + pick + "</div>"
            + table(("Nr.", "Zeit", "Länge", "Quelle", "Einzelheiten", "Pegel", "Sicherheit", "Hörprobe"), rows) + "</details></section>")

    title, year = TT.label(os.path.basename(d["out"]))
    numbers = [(n, x["level"] == DG.ACT, x["places"]) for n, x in enumerate(todo, 1)]
    menu = "".join(f"<a href='#{k}'>{n}</a>" for k, n in (("tun", "Zu tun"), *([("note", "Bewertung")] if parts else []), ("dialoge", "Dialoge"), ("datei", "Datei"), *([("technik", "Einzelheiten")] if more else []), ("schnitt", "Schnittliste")))
    state = f"<span class='state {col.replace('ü', 'ue')}'>{word}</span>" if word else ""
    doc = PS.page("Bericht: " + title, PS.head(title, f"{state}<span>{e(lead)}</span>", year, grade["total"] if grade and DO.shown() else None, "von 100")
                  + f"<nav class='menu' aria-label='Inhalt'>{menu}</nav><section style='margin-top:0'>{_bar(d, numbers)}</section>{found}{_change(d.get('before'), grade, diag)}{parts}<section id='dialoge'><h2>Dialoge</h2><p class='soft'>Verglichen wird, wann im Original und in der neuen Spur gesprochen wird. Gemeldet wird ab etwa einer halben Sekunde Versatz, kleinere Unterschiede haben auch gute Synchronfassungen.</p>{talk}</section>{files}"
                  + (f"<section id='technik'><h2>Einzelheiten</h2>{more}</section>" if more else "") + cuts, JS)
    with open(path, "w", encoding="utf-8") as f:
        f.write(anon(doc))
