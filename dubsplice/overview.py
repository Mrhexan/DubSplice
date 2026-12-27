"""Alle fertigen Filme auf einer Seite: Note, offene Punkte, Anteil Originalton. Ohne Ordner und Pfade, damit sich die Seite weitergeben lässt."""
import os
import time
from html import escape as e

from . import diagnose as DG, issues as IS, pagestyle as PS, store as ST, titles as TT, translate as TR


def rows():
    """[dict(title, year, total, grade, open, original, dur, adj, time)], was wartet zuerst, dann die schwächsten"""
    out = []
    for x in ST.history():
        if x["clip"] or not x["there"]:
            continue
        title, year = TT.label(os.path.basename(x["output"]))
        waits = [i["title"] for i in IS.annotate(x["output"], DG.merge(x.get("diag") or [])) if i["level"] != DG.INFO and i["state"] in ("open", "later") and "von 100 Punkten" not in i["title"]]
        orig = sum(b - a for a, b, src in ((s["a"], s["b"], s["src"]) for s in x.get("segs") or []) if src == "en")
        g = x.get("grade") or {}
        out.append(dict(title=title, year=year, total=g.get("total"), grade=g.get("grade") or "", open=waits, original=orig / x["dur"] if x.get("dur") else 0.0, dur=x.get("dur") or 0.0, adj=x.get("adj_lang") or "de", time=x["time"]))
    return sorted(out, key=lambda r: (-len(r["open"]) if r["open"] else 1, r["total"] if r["total"] is not None else 101, r["title"].lower()))


def write(out):
    """Übersicht schreiben. -> dict(report, films, open)"""
    xs = rows()
    if not xs:
        raise ValueError("Es gibt noch keine fertigen Filme.")
    marks, waits = [r["total"] for r in xs if r["total"] is not None], sum(bool(r["open"]) for r in xs)
    groups = [("Sehr gut und gut", sum(m >= 78 for m in marks), ""), ("Brauchbar", sum(60 <= m < 78 for m in marks), "weak"), ("Schwach", sum(m < 60 for m in marks), "bad"), ("Ohne Note", len(xs) - len(marks), "none")]
    body = "".join(f"<tr data-k='{'open' if r['open'] else ''}'><td><b data-own>{e(r['title'])}</b>{f' <span class=soft>{r["year"]}</span>' if r['year'] else ''}</td><td class='n'>{f'<b class=num>{r["total"]}</b> <small>{e(r["grade"])}</small>' if r['total'] is not None else '–'}</td>"
                   + f"<td>{''.join(f'<span class=w>{e(t)}</span>' for t in r['open'][:4])}{f'<small>und {len(r["open"]) - 4} weitere</small>' if len(r['open']) > 4 else ''}</td><td class='n'>{r['original'] * 100:.0f} %</td><td>{e(TR.lang_name(r['adj']))}</td><td class='n'>{time.strftime('%d.%m.%Y', time.localtime(r['time']))}</td></tr>" for r in xs)
    n = len(xs)
    lead = ("Ein fertiger Film" if n == 1 else f"{n} fertige Filme") + (", nichts wartet auf dich." if not waits else ", bei einem wartet noch etwas auf dich." if waits == 1 else f", bei {waits} wartet noch etwas auf dich.")
    share = "".join(f"<span class='{k}' style='flex:{c}'></span>" for _, c, k in groups if c)
    key = "".join(f"<span class='{k or 'good'}'>{name}: {c}</span>" for name, c, k in groups if c)
    page = PS.page("Meine Filme", f"<header class='top'><div><h1>Meine Filme</h1><p class='lead'>{lead}</p></div>" + (f"<p class='mark'><strong>{round(sum(marks) / len(marks))}</strong><span>im Schnitt</span></p>" if marks else "") + "</header>"
                   f"<section style='margin-top:1.5rem'><div class='share' aria-hidden='true'>{share}</div><p class='key'>{key}</p></section><section><div class='pick'><button type='button' data-k='' aria-pressed='true'>Alle</button><button type='button' data-k='open' aria-pressed='false'>Nur mit offenen Punkten</button></div>"
                   + PS.table(("Film", "Note", "Offen", "Original", "Sprache", "Fertig seit"), body, " id='films'") + "</section>",
                   "const B=[...document.querySelectorAll('.pick button')],T=[...document.querySelectorAll('#films tr[data-k]')];B.forEach(b=>b.onclick=()=>{B.forEach(x=>x.setAttribute('aria-pressed',x===b));T.forEach(r=>{r.hidden=!!b.dataset.k&&r.dataset.k!==b.dataset.k})});",
                   ".share{display:flex;gap:2px;height:1.4rem}.share span{background:var(--track)}.share .weak{background:var(--sig)}.share .bad{background:var(--bad)}.share .none{background:var(--line)}.key .good{--c:var(--track)}.key .weak{--c:var(--sig)}.key .bad{--c:var(--bad)}.key .none{--c:var(--line)}td b.num{font-size:1.2rem}td .w{display:block}td small{display:inline}")
    with open(out, "w", encoding="utf-8") as f:
        f.write(page)
    return dict(report=out, films=n, open=waits)
