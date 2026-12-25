"""HTML-Bericht mit Schnittliste, Hinweisen und Hörproben."""
import html
import os

from . import control as CT
from . import diagnose as DG
from .ff import fmt_time
from .version import VERSION


def _conf(seg, plan):
    if seg["src"] != "de":
        return "", ""
    p = _plan_of(seg, plan)
    if seg.get("video_bad"):
        return "Bild passt nicht – bitte prüfen", "low"
    ncc = p.get("ncc", 0)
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


def write(path, d):
    res = d["res"]
    plan = res["plan"]
    segs = d["segs"]
    SR = d["sr"]
    rel = lambda f: os.path.relpath(f, os.path.dirname(path)).replace("\\", "/")
    prev = {i: os.path.relpath(f, os.path.dirname(path)).replace("\\", "/") for i, f in d["previews"]}
    rows = []
    chk = {c["id"]: c for c in res.get("checks", [])}
    for i, s in enumerate(segs):
        ln = (s["n1"] - s["n0"]) / SR
        if s["src"] == "de":
            src = d["an"] + (" (umgestellt)" if s.get("reorder") else "")
            detail = f"{d['an']} ab {fmt_time(s['a'] + s['d'])}, Versatz {s['d'] * 1000:+.2f} ms"
            p = _plan_of(s, plan)
            if p.get("d_spread_ms") is not None:
                detail += f" (Streuung {p['d_spread_ms']:.2f} ms, {p['n_anchor']} Messpunkte)"
            if s.get("vmatch") is not None:
                detail += f"<br>Bild: {max(0.0, s['vmatch']) * 100:.0f} % Übereinstimmung"
            if s.get("check"):
                c = chk.get(s["check"])
                if c:
                    detail += f"<br>Prüfpunkt {c['id']}: {html.escape(c['title'])}"
            if s.get("level_jump") is not None:
                detail += f"<br><b>Pegelsprung {s['level_jump']:+.0f} dB am Anfang – bitte anhören</b>"
            if p.get("cut_video_ms") is not None:
                detail += f"<br>Ende per Bild auf den Kameraschnitt gelegt ({p['cut_video_ms']:+.0f} ms)"
            gain = ""
        elif s["src"] == "sil":
            src = "Stille"
            detail = (f"Empfangsfehler übernommen: {s['err']['ms']:.1f} ms fehlen in der Aufnahme" if s.get("err")
                      else "Stille")
            gain = ""
        elif s.get("alt"):
            src, detail, gain = f"{d['an']} (zweite Fassung)", "fehlt in der ersten Fassung", f"{s['gain']:+.1f} dB"
        else:
            src = f"<b>{d['rn']}</b>"
            detail = f"Brücke über Schnitt ({d['an']})" if s.get("bridge") else "eingefügt"
            if s.get("check"):
                c = chk.get(s["check"])
                if c:
                    detail = f"Prüfpunkt {c['id']}: {html.escape(c['title'])}"
            if s.get("glitch") and s.get("err"):
                if s["err"].get("edit"):
                    detail = f"kleiner Schnittunterschied ({s['err']['ms']:.0f} ms) – Fehlendes aus {d['rn']}"
                else:
                    detail = (f"Empfangsfehler ({ERR_NAMES.get(s['err']['type'], '')}, {s['err']['ms']:.0f} ms): "
                              f"{html.escape(s['err'].get('action', 'ersetzt'))}")
            for lab, k in (("Anfang", "moved_in"), ("Ende", "moved_out")):
                m = s.get(k)
                if m:
                    st = f"mitten in Sprache ({d['an']})!" if m["de_speech"] else "in Sprechpause"
                    detail += f"<br>{lab}: {st}" + (f", um {abs(m['moved']) * 1000:.0f} ms verschoben"
                                                     if abs(m["moved"]) > 0.005 else "")
            w = next((w for w in res.get("why") or [] if abs(w["a"] - s["a"]) < 0.05), None)
            if w:
                detail += f"<br>{html.escape(w['why'])}" + (" – <b>bitte nachhören</b>" if w["open"] else "")
            gain = f"{s['gain']:+.1f} dB"
        if s.get("manual"):
            detail += "<br><i>im Kontrollfenster von Hand geändert</i>"
        mark = next((c for c in res.get("cuts") or [] if abs(c["t"] - s["a"]) < 0.05), None)
        if mark:
            detail += f"<br><small>Übergang am Anfang: {mark['points']} von 100" + (f" ({html.escape(', '.join(mark['why']))})" if mark["why"] else "") + "</small>"
        conf, cls = _conf(s, plan)
        audio = ""
        if i in prev:
            audio = f'<audio controls preload="none" src="{html.escape(prev[i])}"></audio>'
        xf = f"<br><small>Überblendung {s.get('xf', 0) * 1000:.0f} ms</small>" if i else ""
        rows.append(f"<tr class='{s['src']}'><td>{i + 1}{xf}</td><td>{src}</td><td>{fmt_time(s['a'])}</td>"
                    f"<td>{fmt_time(s['b'])}</td><td>{ln:.3f} s</td><td>{detail}</td><td>{gain}</td>"
                    f"<td class='{cls}'>{conf}</td><td>{audio}</td></tr>")
    warns = "".join(f"<li>{html.escape(w)}</li>" for w in d["warns"]) or "<li>Keine.</li>"
    ins = [s for s in segs if s["src"] == "en" and not s.get("glitch") and not s.get("alt")]
    talk = "".join(f"<tr><td>{fmt_time(x['a'], ms=False)}</td><td>{fmt_time(x['b'], ms=False)}</td><td>{html.escape(CT.text(x, d['an']))}"
                   "</td><td>" + (f'<audio controls preload="none" src="{html.escape(rel(x["wav"]))}"></audio>' if x.get("wav") else "")
                   + "</td></tr>" for x in res.get("dialog") or [])
    talk += "".join(f"<tr><td>{fmt_time(a, ms=False)}</td><td>{fmt_time(b, ms=False)}</td><td>Im Original wird gesprochen, in der "
                    "neuen Spur nicht</td><td></td></tr>" for a, b in res.get("silent") or [])
    talk = (f"<table><tr><th>von</th><th>bis</th><th>Befund</th><th>Hörprobe</th></tr>{talk}</table>" if talk else
            "<p>Alle Dialoge passen zum Original.</p>" if "dialog" in res else "<p>Nicht durchgeführt.</p>")
    job = d["job"]
    errs = res.get("errors", [])
    err_rows = "".join(
        f"<tr><td>{n}</td><td>{ERR_NAMES.get(e['type'], e['type'])}</td><td>{fmt_time(e['at'])}</td>"
        f"<td>{e['ms']:.1f} ms</td><td>{html.escape(e.get('action', ''))}"
        f"{'' if e.get('sure', True) else ' (Position ungenau)'}</td></tr>"
        for n, e in enumerate(errs, 1))
    err_html = (f"<table><tr><th>#</th><th>Art</th><th>Zeit</th><th>Länge</th><th>Behandlung</th></tr>"
                f"{err_rows}</table>") if errs else "<p>Keine gefunden.</p>"
    edit = bool(res.get("edit_mode"))
    err_head = ("Kleine Schnittunterschiede (keine TV-Aufnahme)" if edit else "Empfangsfehler in der angepassten Spur")
    err_expl = ("Versatzsprünge innerhalb eines Abschnitts. Da es keine TV-Aufnahme ist, gelten sie als kleine "
                "Schnittunterschiede: Fehlendes kommt aus der Referenz, Überzähliges wird entfernt – nie Stille."
                if edit else
                "Zeitverlust = in der Aufnahme fehlen Millisekunden (Spur wird kürzer) · Zusatzdaten = doppelte/"
                "zusätzliche Daten · Aussetzer = Ton bricht kurz ein · Knackser = kurzes Störgeräusch. Fehlende "
                "Millisekunden werden nie einfach stumm gelassen, außer die Referenz ist dort selbst still.")
    col, why = res.get("ampel") or ("–", "")
    colors = {"grün": "#1a7f37", "gelb": "#bf8700", "rot": "#cf222e"}
    ampel_html = (f"<div style='border-left:10px solid {colors.get(col, '#888')};padding:8px 14px;"
                  f"background:#f6f8fa;margin:1em 0'><b style='color:{colors.get(col, '#888')};font-size:1.2em'>"
                  f"Ergebnis: {html.escape(col.upper())}</b><br>{html.escape(why)}</div>")
    diag = res.get("diagnose") or []
    diag_html = f"<h2>Diagnose</h2><p>{html.escape(DG.summary(diag))}</p>" + "".join(
        f"<div style='margin:.8em 0;padding-left:14px;border-left:4px solid {('#8c959f', '#bf8700', '#cf222e')[x['level']]}'><b>{html.escape(x['title'])}</b>"
        + (f"<br>Stellen: {html.escape(DG.where(x['places'], 20))}" if x["places"] else "") + (f"<br>Ursache: {html.escape(x['cause'])}" if x["cause"] else "")
        + (f"<br>Was tun: {html.escape(x['advice'])}" if x["advice"] else "") + "</div>" for x in diag)
    names_opt = {}
    ck_rows = ""
    for c in res.get("checks", []):
        names_opt = {o["key"]: o["label"] for o in c["opts"]}
        chosen = names_opt.get(c["choice"], c["choice"])
        dflt = "" if c["choice"] == c["default"] else f" (Vorschlag war: {html.escape(names_opt.get(c['default'], ''))})"
        ck_rows += (f"<tr><td>{c['id']}</td><td>{html.escape(c['title'])}</td><td>{fmt_time(c['a'])}</td>"
                    f"<td>{fmt_time(c['b'])}</td><td>{html.escape(c['detail'])}</td>"
                    f"<td><b>{html.escape(chosen)}</b>{dflt}</td></tr>")
    ck_html = (f"<table><tr><th>#</th><th>Art</th><th>von</th><th>bis</th><th>Befund</th><th>Entscheidung</th></tr>"
               f"{ck_rows}</table>") if ck_rows else "<p>Keine – alles eindeutig.</p>"
    lu = res.get("loud") or {}
    loud = "" if lu.get("new") is None else (f"<dt>Lautheit</dt><dd>neue Spur {lu['new']:.1f} LUFS" + (
        f" · {html.escape(d['rn'])} {lu['ref']:.1f} LUFS" if lu.get("ref") is not None else "") + "</dd>").replace(".", ",")
    tc, tech = res.get("tech"), ""
    if tc:
        tech = ("<h2>Die beiden Quellen</h2><table><tr><th></th>" + f"<th>Referenz ({html.escape(d['rn'])})</th><th>Angepasst ({html.escape(d['an'])})</th></tr>" +
                "".join(f"<tr><td>{html.escape(r['label'])}</td>" + "".join(f"<td>{html.escape(r[k]) if r['same'] else '<b>' + html.escape(r[k]) + '</b>'}</td>"
                                                                           for k in "ab") + "</tr>" for r in tc["rows"]) +
                "</table><p>Unterschiede sind fett.</p>" + "".join(f"<p>{html.escape(n)}</p>" for n in tc["notes"]))
    fc = res.get("final_check")
    if fc:
        fc_html = "<ul>" + "".join(f"<li class='ok'>✓ {html.escape(x)}</li>" for x in fc["lines"]) + \
            "".join(f"<li class='low'>✗ {html.escape(x)}</li>" for x in fc["problems"]) + "</ul>"
    else:
        fc_html = "<p>Nicht durchgeführt.</p>"
    un = res.get("unused_de") or []
    rr = float(res["ratio"])
    un_html = ("<p>" + ", ".join(f"{fmt_time(a / rr)}–{fmt_time(b / rr)}" for a, b in un) + "</p>") if un else \
        "<p>Keine (alle längeren Teile wurden verwendet).</p>"
    doc = f"""<!DOCTYPE html><html lang="de"><head><meta charset="utf-8">
<title>DubSplice {VERSION} – Bericht – {html.escape(os.path.basename(d['out']))}</title>
<style>
body{{font-family:Segoe UI,Arial,sans-serif;margin:2em;color:#222;max-width:1400px}}
h1{{font-size:1.5em}} table{{border-collapse:collapse;width:100%;font-size:.9em}}
td,th{{border:1px solid #ccc;padding:4px 8px;text-align:left;vertical-align:middle}}
th{{background:#f0f0f0}} tr.en{{background:#fff6dd}} .ok{{color:#1a7f37}} .mid{{color:#9a6700}}
.low{{color:#cf222e;font-weight:bold}} dl{{display:grid;grid-template-columns:max-content auto;gap:4px 16px}}
dt{{font-weight:bold}} audio{{height:28px;width:260px}}
</style></head><body>
<h1>DubSplice {VERSION} – Bericht</h1>
<dl>
<dt>Ergebnis</dt><dd>{html.escape(d['out'])}</dd>
<dt>Referenz ({d['rn']})</dt><dd>{html.escape(job['en_path'])}<br>{html.escape(d['ea'])}</dd>
<dt>Angepasst ({d['an']})</dt><dd>{html.escape(job['de_path'])}<br>{html.escape(d['da'])}</dd>
<dt>Zielformat</dt><dd>{html.escape(d['fmt'])}, {d['layout']}, {SR} Hz{', ' + d['bitrate'] if d['bitrate'] else ''}{', unverändert übernommen (nicht neu kodiert)' if res.get('copied') else ''}</dd>
<dt>Länge</dt><dd>{d['rn']} {fmt_time(res['E_dur'])} · {d['an']} {fmt_time(res['G_dur'] / float(res['ratio']))}
 · neue Spur {fmt_time(d['n_out'] / SR)}</dd>
{loud}<dt>Tempo-Korrektur</dt><dd>{html.escape(res['tempo_name'])} (Faktor {float(res['ratio']):.6f})</dd>
<dt>Eingefügt ({d['rn']})</dt><dd>{len(ins)} Stück, zusammen {sum((s['n1'] - s['n0']) for s in ins) / SR:.1f} s{'. Im Klang angeglichen (' + html.escape(res['tone']) + ')' if res.get('tone') else ''}</dd>
<dt>Forced-Untertitel</dt><dd>{d['n_forced']} Zeilen</dd>
<dt>Dauer der Verarbeitung</dt><dd>{d['secs'] / 60:.1f} min</dd>
</dl>
{ampel_html}
{diag_html}
{tech}
<h2>Prüfpunkte</h2>
<p>Stellen, die DubSplice nicht eindeutig entscheiden konnte, mit Befund und Entscheidung.</p>
{ck_html}
<h2>Kontrolle der fertigen Datei</h2>
{fc_html}
<h2>Dialog-Kontrolle</h2>
<p>Verglichen wird, wann im Original und in der neuen Spur gesprochen wird. Gemeldet wird ab etwa einer halben Sekunde
Versatz; kleinere Unterschiede kommen auch in guten Synchronfassungen vor.</p>
{talk}
<h2>{err_head}</h2>
<p>{err_expl}</p>
{err_html}
<h2>Nicht verwendete Teile der angepassten Fassung ({d['an']}, Zeit dieser Fassung, ab 5 s)</h2>
{un_html}
<h2>Alle Einzelhinweise</h2><ul>{warns}</ul>
<h2>Schnittliste</h2>
<p>Zeiten beziehen sich auf die Referenz-Spur (= neue Spur). Die Hörproben gehen von 5 s vor bis 5 s nach dem
jeweiligen Übergang (Stereo-Mischung).</p>
<table><tr><th>#</th><th>Quelle</th><th>von</th><th>bis</th><th>Länge</th><th>Details</th><th>Pegel</th>
<th>Sicherheit</th><th>Hörprobe (Übergang am Anfang)</th></tr>
{''.join(rows)}
</table></body></html>"""
    from .ff import anon
    with open(path, "w", encoding="utf-8") as f:
        f.write(anon(doc))
