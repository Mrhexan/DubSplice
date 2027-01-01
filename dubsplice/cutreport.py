"""Schnittbericht: Was fehlt in der anzupassenden Fassung, was hat sie zusätzlich? Eine Seite mit Standbild, Zeit und Länge, aus der Projektdatei."""
import base64
import html
import json
import os
import subprocess
from concurrent.futures import ThreadPoolExecutor

from . import ff, pagestyle as PS, projectfile as PF, texts as TX, titles as TT, translate as TR

LEAST = 1.5             # s: kürzere Unterschiede sind meist nur ungenaue Schnittstellen


def still(path, t, w=400):
    """Ein Bild als JPEG"""
    if not path or t < 0:
        return b""
    p = subprocess.run([ff.FFMPEG, "-v", "error", "-nostdin", "-ss", f"{t:.2f}", "-i", path, "-map", "0:V:0", "-frames:v", "1", "-vf", f"yadif=deint=interlaced,scale={w}:-2", "-f", "image2pipe", "-c:v", "mjpeg", "-q:v", "5", "pipe:1"],
                       capture_output=True, check=False, timeout=90, **ff._POPEN_KW)
    return p.stdout


def _still(path, t):
    return base64.b64encode(still(path, t)).decode()


def pieces(data):
    """(fehlt, zusätzlich): [(von, bis)] in Zeit der Referenz und in Zeit der anzupassenden Spur (schon im Tempo der Referenz)"""
    gone = []
    for s in data["segs"]:
        if s["src"] == "en" and not s.get("glitch") and not s.get("alt") or s.get("alt"):
            if gone and s["a"] - gone[-1][1] < 0.5:
                gone[-1][1] = s["b"]
            else:
                gone.append([s["a"], s["b"]])
    used = sorted((s["a"] + s["d"], s["b"] + s["d"]) for s in data["segs"] if s["src"] == "de" and not s.get("room"))
    extra, pos = [], 0.0
    for a, b in used:
        if a - pos >= LEAST:
            extra.append((pos, a))
        pos = max(pos, b)
    if data["G_dur"] - pos >= LEAST:
        extra.append((pos, data["G_dur"]))
    return [(a, b) for a, b in gone if b - a >= LEAST], extra


def used(data):
    """Wie viel der Synchronfassung steckt im Film? dict(share, scenes, secs, edges): Anteil, nicht verwendete Szenen mittendrin mit ihrer Länge, und Sekunden ganz vorn und hinten"""
    G = float(data["G_dur"])
    mine = sorted((s["a"] + s["d"], s["b"] + s["d"]) for s in data["segs"] if s["src"] == "de" and not s.get("room"))
    if not mine or G <= 0:
        return None
    first, last, total, pos = mine[0][0], max(b for _, b in mine), 0.0, 0.0
    for a, b in mine:
        total += max(0.0, b - max(a, pos))
        pos = max(pos, b)
    left = [(a, b) for a, b in pieces(data)[1]]
    mid = [b - a for a, b in left if a > first and b < last]
    return dict(share=round(min(1.0, total / G), 4), scenes=len(mid), secs=round(sum(mid), 1), edges=round(sum(b - a for a, b in left) - sum(mid), 1))


def where_in_ref(data, g):
    """Zu welcher Zeit der Referenz gehört eine zusätzliche Szene ungefähr?"""
    before = [s for s in data["segs"] if s["src"] == "de" and s["b"] + s["d"] <= g + 0.6]
    return max(before, key=lambda s: s["b"] + s["d"])["b"] if before else 0.0


def scenes(data, gone, extra):
    """Alles in der Reihenfolge des Films: [dict(kind, at, miss, extra)]. Fehlt eine Szene und steht an derselben Stelle eine andere, gehören beide zusammen (tausch)"""
    out, left = [], [(where_in_ref(data, a), a, b) for a, b in extra]
    for a, b in gone:
        here = [x for x in left if abs(x[0] - a) < 1.0]
        left = [x for x in left if x not in here]
        out.append(dict(kind="tausch" if here else "fehlt", at=a, miss=(a, b), extra=[(u, v) for _, u, v in here]))
    out += [dict(kind="mehr", at=t, miss=None, extra=[(a, b)]) for t, a, b in left]
    return sorted(out, key=lambda x: (x["at"], x["extra"][0] if x["extra"] else (0, 0)))


def runs(data):
    """Was beide zeigen, als Bänder zwischen den Fassungen: [(a, b, Versatz)] in Zeit der Referenz"""
    out = []
    for s in data["segs"]:
        if s["src"] != "de" or s.get("room"):
            continue
        if out and s["a"] - out[-1][1] < 0.5 and abs(s["d"] - out[-1][2]) < 0.3:
            out[-1][1] = s["b"]
        else:
            out.append([s["a"], s["b"], s["d"]])
    return out


def _map(data, items, names):
    """Beide Fassungen als Leisten übereinander, dazwischen, was zusammengehört. Lücken zeigen auf ihre Szene in der Liste."""
    full = max(data["E_dur"], data["G_dur"], 1.0)
    X = lambda t: f"{max(0.0, t) / full * 1000:.2f}"
    band = "".join(f"<path class='band' d='M{X(a)} 36L{X(b)} 36L{X(b + d)} 84L{X(a + d)} 84Z'/><rect class='same' x='{X(a)}' y='0' width='{X(b - a)}' height='36'/><rect class='same' x='{X(a + d)}' y='84' width='{X(b - a)}' height='36'/>" for a, b, d in runs(data))
    odd = ""
    for n, x in enumerate(items, 1):
        for y, z, k in ([(0, x["miss"], "fehlt")] if x["miss"] else []) + [(84, q, "mehr") for q in x["extra"]]:
            odd += f"<a href='#s{n}'><title>Szene {n}: {ff.fmt_time(z[0], ms=False)}, {z[1] - z[0]:.0f} s</title><rect class='{k}' x='{X(z[0])}' y='{y}' width='{max(1.6, (z[1] - z[0]) / full * 1000):.2f}' height='36'/></a>"
    step = next(s for s in (300, 600, 900, 1200, 1800, 3600, 7200) if full / s <= 12)
    ticks = "".join(f"<span style='left:{t / full * 100:.2f}%'>{ff.fmt_time(t, ms=False)}</span>" for t in range(0, int(full), step))
    return (f"<figure class='map'><figcaption>{names[0]}</figcaption><svg viewBox='0 0 1000 120' preserveAspectRatio='none' role='img' aria-label='Beide Fassungen im Vergleich'>{band}{odd}</svg><figcaption>{names[1]}</figcaption>"
            f"<div class='ticks' aria-hidden='true'>{ticks}</div><p class='key'><span class='k-same'>In beiden</span><span class='k-fehlt'>Fehlt in {names[2]}</span><span class='k-mehr'>Nur in {names[2]}</span></p></figure>")


CSS = PS.BASE + """
.map{background:var(--sheet);border-radius:4px;padding:1.25rem 1.5rem;margin:1.75rem 0}.map figcaption{font-size:.875rem;color:var(--soft);margin:.15rem 0}.map svg{display:block;width:100%;height:9rem}
.same{fill:var(--track)}.band{fill:var(--band)}rect.fehlt{fill:var(--sig)}rect.mehr{fill:var(--mid)}.map a:hover rect,.map a:focus rect{stroke:var(--ink);stroke-width:3;vector-effect:non-scaling-stroke}
.k-same{--c:var(--track)}.k-fehlt{--c:var(--sig)}.k-mehr{--c:var(--mid)}
nav{position:sticky;top:0;z-index:2;background:var(--page);padding:.7rem 0;display:flex;flex-wrap:wrap;gap:.4rem;align-items:center}nav label{display:flex;gap:.45rem;align-items:center;margin-left:1rem}nav select{font:inherit;color:inherit;background:var(--sheet);border:1px solid var(--line);border-radius:4px;padding:.3rem .5rem}nav input{width:1.1rem;height:1.1rem;accent-color:var(--ink)}#none{padding:1rem 0}nav button{font:inherit;color:inherit;background:none;border:1px solid var(--line);border-radius:4px;padding:.35rem .9rem;cursor:pointer}nav button[aria-pressed=true]{background:var(--ink);color:var(--page);border-color:var(--ink)}
.scenes{list-style:none;margin:0;padding:0;display:grid;gap:.6rem}.scene{background:var(--sheet);border-radius:4px;padding:1.1rem 1.5rem;scroll-margin-top:4.5rem;display:grid;grid-template-columns:11rem minmax(0,1fr);gap:.4rem 1.75rem}.scene:target{box-shadow:inset 0 0 0 2px var(--ink)}
.scene h2{font-size:1.3rem;font-variant-numeric:tabular-nums}.scene .no{color:var(--soft);font-size:.875rem}.tag{display:inline-block;font-size:.8125rem;padding:.05rem .5rem;border-radius:3px;margin:.35rem 0}.tag.fehlt{background:var(--sig);color:#0a0a0a}.tag.mehr{background:var(--mid);color:#0a0a0a}.tag.tausch{background:var(--ink);color:var(--page)}.tag.schrift{border:1px solid var(--mid)}
.strip+.strip{margin-top:.9rem}.strip>p{font-size:.875rem;color:var(--soft);margin-bottom:.35rem}.shots{display:flex;gap:.35rem;align-items:stretch}.shots figure{margin:0;flex:0 1 15rem;min-width:0}.shots img{display:block;width:100%;height:auto;border-radius:2px;cursor:zoom-in}
.shots .around{flex:0 1 9rem;align-self:center;opacity:.6}.shots figcaption{font-size:.75rem;color:var(--soft);margin-top:.2rem;font-variant-numeric:tabular-nums}.shots .around+.in,.shots .in+.around{margin-left:.55rem}
dialog{border:0;padding:0;background:none;max-width:94vw}dialog img{display:block;width:min(94vw,72rem);height:auto}dialog::backdrop{background:rgb(0 0 0/.85)}
@media(max-width:48rem){.ticks span:nth-child(even){display:none}main{padding:1.5rem 1rem 3rem}.scene{grid-template-columns:minmax(0,1fr);padding:1rem}.map{padding:1rem}.files{grid-template-columns:minmax(0,1fr) auto}.files dt{grid-column:1/-1;margin-top:.4rem}.shots{flex-wrap:wrap}.shots .around{display:none}.shots figure{flex:1 1 30%}}
@media print{nav{display:none}body{background:#fff}.scene,.map{break-inside:avoid;border:1px solid #ccc}main{max-width:none;padding:0}}
"""
JS = """
const L=document.querySelector('.scenes'),S=[...document.querySelectorAll('.scene')],B=[...document.querySelectorAll('nav button')],Q=document.querySelector('#small'),O=document.querySelector('#by');let K='';
const show=()=>{let n=0;S.forEach(s=>{s.hidden=!!(K&&s.dataset.k!==K||Q&&Q.checked&&+s.dataset.s<5&&s.dataset.k!=='schrift');n+=!s.hidden});B.forEach(b=>b.setAttribute('aria-pressed',b.dataset.k===K));document.querySelector('#none').hidden=n>0};
B.forEach(b=>b.onclick=()=>{K=b.dataset.k;show()});if(Q){Q.onchange=show}if(O)O.onchange=()=>L.append(...[...S].sort((a,b)=>O.value==='long'?b.dataset.s-a.dataset.s:S.indexOf(a)-S.indexOf(b)));if(L)show();
document.querySelectorAll('.map a').forEach(a=>a.addEventListener('click',()=>{K='';if(Q)Q.checked=false;show()}));
const D=document.querySelector('dialog'),I=D.querySelector('img');document.querySelectorAll('.shots img').forEach(i=>i.onclick=()=>{I.src=i.src;D.showModal()});D.onclick=()=>D.close();
"""


def build(project, out=None, progress=lambda f, t="": None, find_texts=False, film=None, inserted=None):
    """Bericht (HTML) neben das Projekt legen. find_texts: auch abweichende Schrift im Bild suchen (liest beide Filme ganz). film: Zeit der Referenz -> Zeit im fertigen Film, wenn dort etwas herausgeschnitten ist.
    inserted: Szenen einer gerade erstellten langen Fassung [dict(at, ref, u, v, secs)], dann gelten deren Zeiten. Rückgabe: dict(report, missing, extra, texts)"""
    with open(project, encoding="utf-8") as f:
        data = json.load(f)
    j = data["job"]
    en, de = j["en_path"], j["de_path"]
    for p in (en, de):
        if not os.path.isfile(p):
            raise RuntimeError(f"Die Quelle {os.path.basename(p)} liegt nicht mehr dort.")
    ie, ig = ff.probe(en), ff.probe(de)
    r = data["ratio"][0] / data["ratio"][1]
    oe = ie["audio"][j["en_track"]]["start_time"] - ie["start_time"]
    og = ig["audio"][j["de_track"]]["start_time"] - ig["start_time"]
    ve, vg = en if ie["video"] else "", de if ig["video"] else ""
    ref, adj = TR.lang_name(j.get("ref_lang", "en")), TR.lang_name(j.get("adj_lang", "de"))
    gone, extra = pieces(data)
    found = []
    if find_texts and ve and vg and not data.get("patched"):
        done = [0.0, 0.0]

        def read(k, p, i):
            def say(f):
                done[k] = f
                progress(0.7 * min(done), "Schrift im Bild wird gesucht")
            return TX.maps(p, i, say)
        with ThreadPoolExecutor(2) as ex:
            a, b = ex.submit(read, 0, en, ie), ex.submit(read, 1, de, ig)
            found = TX.find(a.result(), b.result(), data["segs"], r, oe, og)
    at_g = lambda t: next(((t + s["d"]) / r + og for s in data["segs"] if s["src"] == "de" and s["a"] <= t < s["b"]), -1)
    items, e, T = scenes(data, gone, extra), html.escape, lambda t: ff.fmt_time(t, ms=False)
    long = lambda x: f"{x:.0f} s" if x < 90 else f"{T(x)[2:] if x < 3600 else T(x)} min"
    context = len(items) <= 80                              # ein Bild davor und danach zeigt den Schnitt, bei sehr vielen Szenen dauert das zu lang
    jobs = []

    def strip(ve_, a, b, at):
        """Bilder einer Szene: [(Stelle in jobs, Zeit, Rand?)]"""
        out = []
        for t, edge in [(a - 0.5, True)] * context + [(a + (b - a) * k, False) for k in ((0.5,) if b - a < 6 else (0.12, 0.5, 0.88))] + [(b + 0.5, True)] * context:
            if ve_ and at(t) >= 0:
                out.append((len(jobs), at(t), edge))
                jobs.append((ve_, at(t)))
        return out
    for x in items:
        x["pics"] = ([("Referenz", *x["miss"], strip(ve, *x["miss"], lambda t: t + oe))] if x["miss"] else []) + [(f"Fassung {adj}", a, b, strip(vg, a, b, lambda t: t / r + og)) for a, b in x["extra"]]
    for t in found:
        m = (t["a"] + t["b"]) / 2
        t["pics"] = []
        for name, p, at in ((f"Referenz ({ref})", ve, m + oe), (f"Fassung {adj}", vg, at_g(m))):
            t["pics"].append((name, len(jobs)))
            jobs.append((p, at))
    pics = []
    with ThreadPoolExecutor(6) as ex:
        for p in ex.map(lambda x: _still(*x), jobs):
            pics.append(p)
            progress(0.7 + 0.3 * len(pics) / max(1, len(jobs)), "Standbilder werden geholt")
            if ff.CANCEL.is_set():
                raise ff.Cancelled()
    shot = lambda k, text, edge=False: f"<figure class='{'around' if edge else 'in'}'><img src='data:image/jpeg;base64,{pics[k]}' alt='{text}' loading='lazy'><figcaption>{text}</figcaption></figure>" if pics[k] else ""
    names = dict(fehlt=f"Fehlt in {adj}", mehr=f"Nur in {adj}", tausch="Verschieden")

    if inserted:
        film = lambda t: t + sum(w["secs"] for w in inserted if w["ref"] <= t + 0.05)
    into = lambda x: [w for u, v in x["extra"] for w in inserted or () if min(v, w["v"]) - max(u, w["u"]) > 0.5 * min(v - u, w["v"] - w["u"])]

    def scene(n, x):
        a, b = x["miss"] or (x["at"], x["at"])
        got = into(x)
        p, q = (film(a), film(b)) if film else (a, b)
        if got and not x["miss"]:
            p = got[0]["at"]
        note = " ".join(t for t in (f"Im Original {T(a)}." if film and T(a) != T(p) else "", "" if inserted is None or not x["extra"] else "In der Langfassung enthalten." if got else "Nicht eingesetzt.") if t)
        secs = " statt ".join(long(v - u) for u, v in [*([(x["extra"][0][0], x["extra"][-1][1])] if x["kind"] == "tausch" else []), *([x["miss"]] if x["miss"] else x["extra"])])
        many = x["kind"] == "tausch" or x["kind"] == "mehr"
        rows = "".join("<div class='strip'>" + (f"<p>{e(who)}, {T(u if who == 'Referenz' else u / r + og)} bis {T(v if who == 'Referenz' else v / r + og)}{'' if who == 'Referenz' else ' in ihrer Datei'}</p>" if many else "")
                       + "<div class='shots'>" + "".join(shot(k, ("davor" if at < (u if who == "Referenz" else u / r + og) + (oe if who == "Referenz" else 0) else "danach") if edge else T(at), edge) for k, at, edge in ps) + "</div></div>" for who, u, v, ps in x["pics"])
        return (f"<li class='scene' id='s{n}' data-k='{x['kind']}' data-s='{max([v - u for u, v in ([x["miss"]] if x["miss"] else []) + x["extra"]]):.1f}'><div><p class='no'>Szene {n}</p><h2>{T(p)}{f' bis {T(q)}' if x['miss'] else ''}</h2><p><span class='tag {x['kind']}'>{e(names[x['kind']])}</span></p>{f"<p class='soft'>{note}</p>" if note else ''}<p class='soft'>{secs}</p></div><div>{rows}</div></li>")
    listed = "".join(scene(n, x) for n, x in enumerate(items, 1))
    listed += "".join(f"<li class='scene' data-k='schrift' data-s='{t['b'] - t['a']:.1f}'><div><h2>{T(t['a'])}</h2><p><span class='tag schrift'>Andere Schrift</span></p><p class='soft'>{long(t['b'] - t['a'])}{', unten im Bild: vielleicht Untertitel' if t['where'] == 'unten' and t['kind'] == 'fehlt' else ''}</p></div>"
                      f"<div class='shots'>{''.join(shot(k, e(name)) for name, k in t['pics'])}</div></li>" for t in found)
    total = lambda xs: long(sum(b - a for a, b in xs))
    if not items:
        lead = "Beide Fassungen sind gleich geschnitten."
    else:
        name, a, b = e(adj), total(gone), total(extra)
        miss = f"In der Fassung {name} fehlt nichts." if not gone else f"In der Fassung {name} fehlt eine Szene von {a}." if len(gone) == 1 else f"In der Fassung {name} fehlen {len(gone)} Szenen, zusammen {a}."
        more = "" if not extra else f"Eine Stelle von {b} gibt es nur dort." if len(extra) == 1 else f"{len(extra)} Stellen gibt es nur dort, zusammen {b}: zusätzliche Szenen, anderer Vorspann oder Werbung."
        lead = f"{miss} {more}" + (" Die Zeiten gelten für die Langfassung." if inserted else " Die Zeiten gelten für den fertigen Film." if film else "")
    kinds = [("", "Alle", len(items) + len(found)), *((k, {"fehlt": "Fehlt", "mehr": "Zusätzlich", "tausch": "Verschieden"}[k], sum(x["kind"] == k for x in items)) for k in ("fehlt", "mehr", "tausch")), ("schrift", "Andere Schrift", len(found))]
    nav = "".join(f"<button type='button' data-k='{k}' aria-pressed='{'false' if k else 'true'}'><span>{name}</span> ({n})</button>" for k, name, n in kinds if n or not k)
    if len(items) > 3:
        nav += (f"<label><input type='checkbox' id='small'{' checked' if len(items) > 40 else ''}> Nur ab 5 Sekunden</label><label>Ordnen <select id='by'><option value='time'>Wie im Film</option><option value='long'>Längste zuerst</option></select></label>")
    title, year = TT.label(os.path.basename(PF.stem(project)) + ".mkv")
    note = "<p class='soft' style='margin:.2rem 0 1rem'>Gelesen wird die Schrift nicht, einzelne Fehlalarme sind möglich.</p>" if found else "<p class='soft' style='margin:.2rem 0 1rem'>Keine abweichende Schrift im Bild gefunden.</p>" if find_texts else ""
    out = out or PF.place(PF.stem(project), "_Schnittbericht.html")
    with open(out, "w", encoding="utf-8") as f:
        f.write(f"<!DOCTYPE html><html lang='de'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><title>Schnittbericht: {e(title)}</title><style>{CSS}</style></head><body><main>"
                f"<h1>{e(title)}{f' <span>{year}</span>' if year else ''}</h1><p class='lead'>{lead}</p>"
                f"<dl class='files'><dt>Referenz ({e(ref)})</dt><dd>{e(os.path.basename(en))}</dd><dd>{T(data['E_dur'])}</dd><dt>Verglichen ({e(adj)})</dt><dd>{e(os.path.basename(de))}{', Länge im Tempo der Referenz' if abs(r - 1) > 0.001 else ''}</dd><dd>{T(data['G_dur'])}</dd></dl>"
                f"{_map(data, items, (f'Referenz ({e(ref)})', f'Fassung {e(adj)}', e(adj)))}"
                + (f"<nav aria-label='Anzeigen'>{nav}</nav>{note}<ol class='scenes'>{listed}</ol><p id='none' class='soft' hidden>Hier gibt es keine Szene.</p>" if listed else note)
                + f"</main><dialog aria-label='Bild groß'><img alt=''></dialog><script>{JS}</script></body></html>")
    progress(1.0, "Fertig")
    return dict(report=out, missing=gone, extra=extra, texts=found)
