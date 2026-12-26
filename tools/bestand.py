"""Erzeugt movie-dub-feature-audit.html aus movie-dub-feature-audit.md.

Geändert wird nur die Markdown-Datei. Mit  git config core.hooksPath tools/hooks  geschieht das Erzeugen bei jedem Commit von selbst."""
import html
import os
import re
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC, OUT = (os.path.join(ROOT, "movie-dub-feature-audit" + x) for x in (".md", ".html"))
L = open(SRC, encoding="utf-8").read().split("\n")
e=html.escape
def inl(t):
    t=e(t); t=re.sub(r"`(.+?)`",r"<code>\1</code>",t); t=re.sub(r"\*\*(.+?)\*\*",r"<strong>\1</strong>",t); return re.sub(r"\*(.+?)\*",r"<em>\1</em>",t)
KEY=lambda s:"i" if s.startswith("Implementiert") else "t" if s.startswith("Teilweise") else "x" if "relevant" in s else "n"
cells=lambda l:[c.strip() for c in l.strip().strip("|").split("|")]
out=[];nav=[];i=0;cnt={"A":dict(i=0,t=0,n=0,x=0),"B":dict(i=0,t=0,n=0,x=0),"C":dict(i=0,t=0,n=0,x=0),"D":dict(i=0,t=0,n=0,x=0),"E":dict(i=0,t=0,n=0,x=0),"F":dict(i=0,t=0,n=0,x=0),"G":dict(i=0,t=0,n=0,x=0),"H":dict(i=0,t=0,n=0,x=0),"I":dict(i=0,t=0,n=0,x=0),"J":dict(i=0,t=0,n=0,x=0),"K":dict(i=0,t=0,n=0,x=0),"L":dict(i=0,t=0,n=0,x=0),"M":dict(i=0,t=0,n=0,x=0)};part=None;open_=False;order=[];intro=[]
while i<len(L):
    l=L[i]
    if l.startswith("# "): i+=1; continue
    if l.startswith("## "):
        if open_: out.append("</section>"); open_=False
        t=l[3:]; part="A" if t.startswith("Teil A") else "B" if t.startswith("Teil B") else "C" if t.startswith("Teil C") else "D" if t.startswith("Teil D") else "E" if t.startswith("Teil E") else "F" if t.startswith("Teil F") else "G" if t.startswith("Teil G") else "H" if t.startswith("Teil H") else "I" if t.startswith("Teil I") else "J" if t.startswith("Teil J") else "K" if t.startswith("Teil K") else "L" if t.startswith("Teil L") else "M" if t.startswith("Teil M") else None
        if t.startswith("Übersicht"):
            while i+1<len(L) and not L[i+1].startswith("## "): i+=1
            out.append("@@SUM@@")
        else:
            idd="teil-"+part.lower() if part else "reihenfolge"; out.append(f'<h2 id="{idd}">{inl(t.split(": ",1)[-1])}</h2>'); nav.append((idd,t.split(": ",1)[-1],0))
        i+=1; continue
    if l.startswith("### "):
        if open_: out.append("</section>")
        t=re.sub(r"^\d+\. ","",l[4:]); idd=f"{part.lower()}{len(nav)}"; nav.append((idd,t,1)); out.append(f'<section class="grp"><h3 id="{idd}">{inl(t)}</h3>'); open_=True; i+=1; continue
    if l.startswith("|"):
        T=[]
        while i<len(L) and L[i].startswith("|"): T.append(cells(L[i])); i+=1
        hd,rows=T[0],T[2:]; A=hd[0]=="Idee"
        out.append('<table><thead><tr>'+("<th>Idee<th>Status<th>Was fehlt<th>Nutzen" if A else "<th>Funktion<th>Status<th>Was fehlt")+"</tr></thead><tbody>")
        for r in rows:
            if A: name,st,bel,miss,use=r; code=""
            else: code,name,st,bel,miss=r[:5]; use=None
            k=KEY(st); cnt[part][k]+=1
            word={"i":"Vorhanden","t":"Teilweise","n":"Fehlt","x":"Nicht relevant"}[k]
            m="" if miss in("–","-") else inl(miss)
            b="" if bel in("–","-") else f'<details><summary>Beleg</summary><code>{e(bel)}</code></details>'
            u="" if use in(None,"–") else use
            out.append(f'<tr data-s="{k}"><td data-l="Funktion">{f"<small>{code}</small> " if code else ""}{inl(name)}<td data-l="Status"><span class="st {k}">{word}</span><td data-l="Was fehlt">{m}{b}'+(f'<td data-l="Nutzen">{"<strong>hoch</strong>" if u=="hoch" else "eher nicht" if u=="nein" else u}' if A else "")+"</tr>")
        out.append("</tbody></table>"); continue
    if re.match(r"\d+\. ",l):
        out.append("<ol class=\"next\">")
        while i<len(L) and re.match(r"\d+\. ",L[i]): out.append("<li>"+inl(re.sub(r"^\d+\. ","",L[i]))); i+=1
        out.append("</ol>"); continue
    if l.startswith("**Status:**"): l="**Status:** *Vorhanden* = mit der Bedienung verbunden und gelaufen. *Teilweise* = ein Teil geht, das Fehlende steht dabei. *Fehlt* = im Code nichts Passendes gefunden."
    if l.strip():
        (intro if not nav else out).append(f"<p>{inl(l)}</p>")
    i+=1
if open_: out.append("</section>")
def bar(p,t):
    c=cnt[p]; n=sum(c.values()); W={"i":"vorhanden","t":"teilweise","n":"fehlt","x":"nicht relevant"}
    return f'<div class="sum"><p><strong>{t}</strong>, {n} Einträge</p><div class="bar" role="img" aria-label="{", ".join(f"{c[k]} {W[k]}" for k in "itnx" if c[k])}">'+"".join(f'<i class="{k}" style="flex:{c[k]}"></i>' for k in "itnx" if c[k])+'</div><p class="leg">'+"".join(f'<span class="st {k}">{c[k]} {W[k]}</span>' for k in "itnx" if c[k])+"</p></div>"
body="\n".join(out).replace("@@SUM@@",'<div class="sums">'+bar("A","Neue Ideen")+bar("C","Synchronisation und Klang")+bar("D","Restaurierung und Technik")+bar("E","Synchronfassungen verstehen")+bar("F","Dubbing-Plattform")+bar("G","Serien, Sammlung, Prüfwerkzeuge")+bar("H","Kontrollierter Arbeitsablauf")+bar("I","Eigene Sammlung prüfen")+bar("J","Werkzeuge für Erfahrene")+bar("K","Beheben statt nur finden")+bar("L","Alte Aufnahmen und Alltag")+bar("M","Als Nächstes")+bar("B","Bisheriger Katalog")+"</div>")
navh="".join((f'<li class="h"><a href="#{a}">{e(t)}</a>' if lv==0 else f'<li><a href="#{a}">{e(t)}</a>') for a,t,lv in nav)
css='''
:root{--bg:#fff;--ink:#17201c;--soft:#55625c;--line:#d8dedb;--bed:#edf0ee;--i:#1d6b46;--t:#8a5a00;--n:#a3322a;--x:#66716c;--bt:#e0a92e}
@media(prefers-color-scheme:dark){:root{--bg:#151b18;--ink:#e6ebe8;--soft:#a3b0aa;--line:#33403a;--bed:#1e2622;--i:#6cc497;--t:#e3b34e;--n:#f0897f;--x:#9aa7a1;--bt:#d9a53a}}
*{box-sizing:border-box}html{scroll-behavior:smooth;scroll-padding-top:5rem}
body{margin:0;background:var(--bg);color:var(--ink);font:1rem/1.55 "Avenir Next",Avenir,"Segoe UI",system-ui,sans-serif}
h1,h2,h3{font-family:"DIN Alternate","Bahnschrift","Avenir Next",sans-serif;line-height:1.2;text-wrap:balance}
h1{font-size:2.1rem;margin:0 0 .6rem}h2{font-size:1.6rem;margin:3rem 0 .8rem}h3{font-size:1.15rem;margin:2rem 0 .5rem}
.page{display:grid;grid-template-columns:16rem minmax(0,1fr);gap:3rem;max-width:78rem;margin:0 auto;padding:2.5rem 2rem 5rem}
header p,main>p{max-width:44rem;margin:.5rem 0}header p{color:var(--soft)}
nav{position:sticky;top:1.5rem;align-self:start;max-height:calc(100vh - 3rem);overflow:auto;scrollbar-width:thin;scrollbar-color:var(--line) transparent;font-size:.92rem}
nav ul{list-style:none;margin:0;padding:0}nav li{margin:.1rem 0}nav .h{margin-top:1rem;font-weight:600}
nav a{color:inherit;text-decoration:none;display:block;padding:.15rem .5rem;border-radius:3px}nav a:hover{background:var(--bed)}
a:focus-visible,button:focus-visible,input:focus-visible,summary:focus-visible{outline:2px solid var(--i);outline-offset:2px}
.sums{display:grid;grid-template-columns:repeat(auto-fit,minmax(17rem,1fr));gap:2rem;margin:2rem 0 0}.sum p{margin:.3rem 0}
.bar{display:flex;gap:2px;height:1.1rem}.bar i{min-width:3px}.bar .i{background:var(--i)}.bar .t{background:var(--bt)}.bar .n{background:var(--n)}.bar .x{background:var(--x)}
.leg{display:flex;flex-wrap:wrap;gap:.2rem 1.2rem}
.st{font-weight:600;white-space:nowrap}.st.i{color:var(--i)}.st.t{color:var(--t)}.st.n{color:var(--n)}.st.x{color:var(--x)}
.next{max-width:44rem;padding-left:1.4rem}.next li{margin:.5rem 0}
.tools{position:sticky;top:0;z-index:2;background:var(--bg);border-bottom:1px solid var(--line);padding:.8rem 0;margin-top:2.5rem;display:flex;flex-wrap:wrap;gap:.5rem;align-items:center}
.tools input,.tools button{font:inherit;color:inherit;background:var(--bg);border:1px solid var(--soft);border-radius:3px;padding:.4rem .8rem;min-height:2.4rem}
.tools input{flex:1 1 12rem;min-width:0}.tools button{cursor:pointer}.tools button[aria-pressed=true]{background:var(--ink);color:var(--bg);border-color:var(--ink)}#n{color:var(--soft);font-size:.92rem}
table{border-collapse:collapse;width:100%;table-layout:fixed}th{text-align:left;font-weight:600;color:var(--soft);font-size:.9rem}
th,td{padding:.55rem .8rem .55rem 0;border-bottom:1px solid var(--line);vertical-align:top;overflow-wrap:anywhere}
th:nth-child(1){width:36%}th:nth-child(2){width:7.5rem}th:nth-child(4){width:6rem}
small{color:var(--soft);display:inline-block;min-width:3.6rem;white-space:nowrap}code{font:.86em ui-monospace,Menlo,monospace}
details{margin-top:.15rem;font-size:.9rem;color:var(--soft)}summary{cursor:pointer;width:max-content}[hidden]{display:none!important}
@media(max-width:900px){.page{grid-template-columns:minmax(0,1fr);gap:0;padding:1.5rem 1.1rem 4rem}nav{position:static;max-height:none;display:none}}
@media(max-width:620px){thead{display:none}table,tbody,tr,td{display:block}tr{border-bottom:1px solid var(--line);padding:.6rem 0}td{border:0;padding:.1rem 0}td:empty{display:none}td[data-l=Nutzen]:before{content:"Nutzen: ";color:var(--soft)}h1{font-size:1.7rem}}
@media print{.tools,nav,details{display:none}.page{display:block;padding:0}}
'''
js='''
const q=document.getElementById("q"),bs=[...document.querySelectorAll(".tools button")],rows=[...document.querySelectorAll("tbody tr")];let s="";
function f(){const w=q.value.trim().toLowerCase();let n=0;for(const r of rows){const ok=(!s||r.dataset.s===s)&&(!w||r.textContent.toLowerCase().includes(w));r.hidden=!ok;n+=ok}
for(const g of document.querySelectorAll(".grp"))g.hidden=!g.querySelector("tbody tr:not([hidden])");document.getElementById("n").textContent=n?n+" von "+rows.length:"Nichts gefunden"}
q.addEventListener("input",f);bs.forEach(b=>b.addEventListener("click",()=>{s=b.dataset.s;bs.forEach(x=>x.setAttribute("aria-pressed",x===b));f()}));f();
for(const a of document.querySelectorAll("nav a"))a.addEventListener("click",()=>{if(document.querySelector(a.hash).closest("[hidden]")){q.value="";bs[0].click()}});
'''
tools='<div class="tools" role="search"><input id="q" type="search" placeholder="Funktion suchen" aria-label="Funktion suchen">'+"".join(f'<button type="button" data-s="{k}" aria-pressed="{"true" if not k else "false"}">{t}</button>' for k,t in(("","Alle"),("i","Vorhanden"),("t","Teilweise"),("n","Fehlt")))+'<span id="n" role="status"></span></div>'
body=body.replace('<h2 id="teil-a">',tools+'<h2 id="teil-a">',1)
for name in sorted(set(re.findall(r"\b[a-z_]+\.(?:py|js)\b", "\n".join(L)))):          # Belege, die es nicht mehr gibt
    if not any(os.path.exists(os.path.join(ROOT, d, name)) for d in ("dubsplice", "dubsplice/web", "tests", "tools", "")):
        print(f"Achtung: In der Liste steht {name}, diese Datei gibt es nicht.")
stand = f"<p>Stand {time.strftime('%d.%m.%Y, %H:%M')} Uhr, erneuert mit jedem Commit.</p>"
with open(OUT, "w", encoding="utf-8", newline="\n") as f:
    f.write(f'<!DOCTYPE html><html lang="de"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>DubSplice: Feature-Ideen und Bestand</title><link rel="icon" href="dubsplice/res/icon.svg" type="image/svg+xml"><style>{css}</style><div class="page"><nav aria-label="Inhalt"><ul><li class="h"><a href="./">DubSplice, zur Startseite</a>{navh}</ul></nav><main><header><h1>DubSplice: Feature-Ideen und Bestand</h1>{stand}{"".join(intro)}</header>{body}</main></div><script>{js}</script></html>')
# Zahlen auf der Startseite
p=os.path.join(ROOT,"index.html") if "ROOT" in globals() else "index.html"
if os.path.isfile(p):
    s=open(p,encoding="utf-8").read()
    never=len(re.findall(r"^\|.*\| Nicht implementiert \|.*\| nein \|$","\n".join(L),re.M)); every=lambda k: sum(c[k] for c in cnt.values())
    for k,v in dict(i=every("i"),n=never,t=every("t")+every("n")-never).items(): s=re.sub(rf"<!--{k}-->.*?<!--/{k}-->",f"<!--{k}-->{v}<!--/{k}-->",s)
    open(p,"w",encoding="utf-8").write(s)
