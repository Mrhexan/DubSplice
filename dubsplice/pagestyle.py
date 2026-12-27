"""Gemeinsames Aussehen aller Berichte: Farben, Schrift, Kopf, Blätter, Tabellen, Hörproben. Hell und dunkel wie im Browser, druckbar, ohne Zugriff aufs Internet."""
from html import escape as e

from .version import VERSION

BASE = """
:root{color-scheme:light dark;--page:#f3f4f5;--sheet:#fff;--line:#d9dcdf;--ink:#0a0a0a;--soft:#5b6167;--track:#1b1d1f;--sig:#ffc400;--mid:#9aa1a8;--band:#e3e5e8}
@media(prefers-color-scheme:dark){:root{--page:#161718;--sheet:#1f2123;--line:#34383b;--ink:#f2f3f4;--soft:#a4aab0;--track:#d5d8db;--mid:#6b7278;--band:#2b2e31}}
*{box-sizing:border-box}[hidden]{display:none!important}body{margin:0;background:var(--page);color:var(--ink);font:15px/1.5 "Avenir Next","Segoe UI Variable Text","Segoe UI","Noto Sans",sans-serif}
main{max-width:76rem;margin:0 auto;padding:2.5rem 1.5rem 5rem}h1,h2,h3,.num{font-family:"DIN Alternate",Bahnschrift,"Avenir Next","Segoe UI",sans-serif;font-weight:700;margin:0}
h1{font-size:2.1rem;line-height:1.15;text-wrap:balance}h1 span{color:var(--soft);font-weight:400}p{margin:0}.soft,small{color:var(--soft)}
.lead{font-size:1.2rem;line-height:1.45;max-width:46rem;margin:.8rem 0 0}.files{display:grid;grid-template-columns:auto minmax(0,1fr) auto;gap:.25rem 1.25rem;margin:1.5rem 0 0;padding-top:1rem;border-top:1px solid var(--line)}.files dt{font-weight:600}.files dd{margin:0;overflow-wrap:anywhere}.files dd:nth-of-type(even){font-variant-numeric:tabular-nums;text-align:right}
.ticks{position:relative;height:1.4rem;font-size:.8125rem;color:var(--soft);font-variant-numeric:tabular-nums}.ticks span{position:absolute;padding-left:.3rem;border-left:1px solid var(--line);white-space:nowrap}
.key{display:flex;flex-wrap:wrap;gap:.3rem 1.5rem;font-size:.875rem;color:var(--soft);margin-top:.6rem}.key span::before{content:"";display:inline-block;width:1rem;height:.7rem;margin-right:.45rem;background:var(--c)}
:focus-visible{outline:2px solid var(--ink);outline-offset:2px}
"""

SHEET = BASE + """
.top{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:1rem 2.5rem;align-items:start}.mark{text-align:right}.mark strong{display:block;font:700 3.6rem/1 "DIN Alternate",Bahnschrift,"Avenir Next","Segoe UI",sans-serif}.mark span{color:var(--soft)}
.state{display:inline-block;margin:0 .6rem 0 0;padding:.1rem .6rem;border-radius:3px;font-weight:600;font-size:1rem;vertical-align:.12em}.state.gelb{background:var(--sig);color:#0a0a0a}.state.rot{background:var(--bad);color:#fff}.state.gruen{background:var(--ink);color:var(--page)}
section{background:var(--sheet);border-radius:4px;padding:1.5rem;margin-top:1rem;scroll-margin-top:4rem}section>h2{font-size:1.35rem;margin-bottom:.9rem}section>h2+.soft{margin:-.5rem 0 1rem;max-width:46rem}
.menu{position:sticky;top:0;z-index:2;display:flex;flex-wrap:wrap;gap:.2rem 1.4rem;background:var(--page);padding:.8rem 0;margin-top:1.2rem}.menu a{color:var(--soft);text-decoration:none}.menu a:hover{color:var(--ink);text-decoration:underline}
.bar{position:relative}.bar svg{display:block;width:100%;height:3.4rem}.de{fill:var(--track)}.alt{fill:var(--mid)}.sil{fill:var(--line)}.orig{fill:var(--sig)}.pins{position:relative;height:1.7rem}.pins a{position:absolute;transform:translateX(-50%);min-width:1.35rem;height:1.35rem;padding:0 .25rem;border-radius:3px;background:var(--ink);color:var(--page);font-size:.75rem;font-weight:700;line-height:1.35rem;text-align:center;text-decoration:none}.pins a.act{background:var(--bad);color:#fff}
.k-de{--c:var(--track)}.k-orig{--c:var(--sig)}.k-alt{--c:var(--mid)}.k-sil{--c:var(--line)}
.parts{display:grid;grid-template-columns:repeat(auto-fit,minmax(9.5rem,1fr));gap:1.1rem 2rem;margin:0;padding:0;list-style:none}.parts b{display:flex;justify-content:space-between;font-weight:600}.parts i{display:block;height:.45rem;margin:.35rem 0;background:var(--line);border-radius:2px;overflow:hidden}.parts i span{display:block;height:100%;background:var(--ink)}.parts .weak span{background:var(--sig)}.parts .bad span{background:var(--bad)}
.finds{list-style:none;margin:0;padding:0}.finds li{display:grid;grid-template-columns:2rem minmax(0,1fr);gap:.2rem .8rem;padding:1rem 0;border-top:1px solid var(--line);scroll-margin-top:4rem}.finds li:first-child{border-top:0;padding-top:0}.finds .nr{display:grid;place-items:center;width:1.6rem;height:1.6rem;border-radius:3px;background:var(--sig);color:#0a0a0a;font-weight:700;font-size:.875rem}.finds .act .nr{background:var(--bad);color:#fff}.finds h3{font-size:1.1rem;line-height:1.4}.finds li>div>*{max-width:52rem}
.finds p{margin-top:.3rem}.finds li:target{outline:2px solid var(--ink);outline-offset:4px}.at{display:flex;flex-wrap:wrap;gap:.35rem;margin-top:.55rem;align-items:center}.at .row{color:inherit;text-decoration:none}.at .row:hover{border-color:var(--ink)}tr:target td{background:var(--band)}tr{scroll-margin-top:5rem}.at span,.at .row{font-variant-numeric:tabular-nums;border:1px solid var(--line);border-radius:3px;padding:.15rem .55rem;font-size:.875rem}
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
let was=[];addEventListener('beforeprint',()=>{was=[...document.querySelectorAll('details:not([open])')];was.forEach(d=>{d.open=true})});addEventListener('afterprint',()=>was.forEach(d=>{d.open=false}));
"""


def play(src, text):
    """Knopf für eine Hörprobe, sie läuft in der gemeinsamen Leiste unten"""
    return f"<button type='button' class='play' data-src='{e(src)}' data-t='{e(text)}'>{e(text)}</button>"


def table(head, rows, kind=""):
    return f"<div class='wide'><table{kind}><tr>{''.join(f'<th>{h}</th>' for h in head)}</tr>{rows}</table></div>"


def bars(parts, marks=True):
    """Teilnoten als Balken. parts: [dict(name, points, text)]. Ohne marks nur, was gemessen wurde"""
    if not marks:
        return "<ul class='parts'>" + "".join(f"<li><b><span>{e(p['name'])}</span></b><small>{e(p['text'])}</small></li>" for p in parts if p["text"]) + "</ul>"
    return "<ul class='parts'>" + "".join(f"<li><b><span>{e(p['name'])}</span><span class='num'>{p['points']}</span></b><i class='{'bad' if p['points'] < 40 else 'weak' if p['points'] < 70 else ''}'><span style='width:{p['points']}%'></span></i>{'<small>' + e(p['text']) + '</small>' if p['text'] else ''}</li>"
                                          for p in parts if p["points"] is not None) + "</ul>"


def head(title, lead, year=None, mark=None, word=""):
    """Kopf: Titel, ein Satz (HTML) und auf Wunsch die Note rechts"""
    return (f"<header class='top'><div><h1 data-own>{e(title)}{f' <span>{year}</span>' if year else ''}</h1><p class='lead'>{lead}</p></div>"
            + (f"<p class='mark' title='Note des Dub Doctors, höchstens 100'><strong>{mark}</strong><span>{e(word)}</span></p>" if mark is not None else "") + "</header>")


def page(title, body, js="", css=""):
    return (f"<!DOCTYPE html><html lang='de'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><title>{e(title)}</title><style>{SHEET}{css}</style></head><body><main>{body}<footer>DubSplice {VERSION}</footer></main>"
            f"<div id='deck' role='group' aria-label='Hörprobe' data-gone='Hörprobe fehlt' hidden><strong class='num'></strong><audio controls></audio></div><script>{JS}{js}</script></body></html>")
