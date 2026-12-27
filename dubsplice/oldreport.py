"""Berichte aus der Zeit vor der Neugestaltung im neuen Aussehen zeigen. Alles Nötige steht im alten Bericht, in der Projektdatei und im Verlauf, der Film wird
nicht gebraucht. Passt etwas nicht zusammen, bleibt der alte Bericht unverändert."""
import json
import os
import re
from fractions import Fraction
from html import unescape

from . import ff, report as RP, translate as TR

NEW = "id='deck'"


def is_old(text):
    return NEW not in text and "<h2>Schnittliste</h2>" in text and "DubS" in text[:400]


def _plain(h):
    return unescape(re.sub(r"<[^>]+>", "", h)).strip()


def _part(text, title):
    """Der Abschnitt nach dieser Überschrift"""
    m = re.search(r"<h2>" + title + r"[^<]*</h2>(.*?)(?=<h2>|</body>)", text, re.S)
    return m[1] if m else ""


def _secs(t):
    out = 0.0
    for x in t.split(":"):
        out = out * 60 + float(x)
    return out


def _rows(part):
    return [re.findall(r"<td[^>]*>(.*?)</td>", r, re.S) for r in re.findall(r"<tr[^>]*>(.*?)</tr>", part, re.S) if "<td" in r]


def data(text, project, diag, grade, out, folder):
    """Alles, was report.write braucht. ValueError, KeyError oder IndexError, wenn der Bericht nicht zum Projekt passt."""
    with open(project, encoding="utf-8") as f:
        pj = json.load(f)
    facts = {_plain(k): v for k, v in re.findall(r"<dt>(.*?)</dt><dd>(.*?)</dd>", text, re.S)}
    of = lambda start: next(v for k, v in facts.items() if k.startswith(start))
    job, segs = pj["job"], pj["segs"]
    rows = _rows(_part(text, "Schnittliste"))
    if len(rows) != len(segs):
        raise ValueError("segs")
    if any(abs(_secs(_plain(r[2])) - s["a"]) > 0.02 for r, s in zip(rows, segs)):
        raise ValueError("zeit")
    fmt = [x.strip() for x in _plain(of("Zielformat")).split(",")]
    k = next(i for i, x in enumerate(fmt) if x.endswith(" Hz"))
    SR = int(fmt[k].split()[0])
    for s in segs:
        s["n0"], s["n1"] = int(round(s["a"] * SR)), int(round(s["b"] * SR))
        s.setdefault("gain", 0.0)
    wav = lambda h: m if (m := re.search(r'src="([^"]+)"', h)) and os.path.isfile(os.path.join(folder, unescape(m[1]))) else None
    full = lambda m: os.path.join(folder, unescape(m[1]))
    said = [[(_plain(x), "<b>" in x) for x in r[5].split("<br>") if _plain(x)] for r in rows]
    fc = _part(text, "Kontrolle der fertigen Datei")
    lines = lambda c: [re.sub(r"^[✓✗]\s*", "", _plain(x)) for x in re.findall(rf"<li class='{c}'>(.*?)</li>", fc, re.S)]
    talk = [(_plain(r[0]), _plain(r[1]), _plain(r[2]), full(m) if (m := wav(r[3])) else "") for r in _rows(_part(text, "Dialog-Kontrolle"))]
    ratio, tone = Fraction(*pj["ratio"]), re.search(r"Im Klang angeglichen \((.*)\)\s*$", _plain(of("Eingefügt")))
    lufs = re.findall(r"(-?\d+,\d) LUFS", facts.get("Lautheit", ""))
    res = dict(plan=pj["plan"], ratio=ratio, tempo_name=pj.get("tempo_name") or "", E_dur=pj["E_dur"], G_dur=pj["G_dur"], checks=pj.get("checks") or [], errors=pj.get("errors") or [], edit_mode=pj.get("edit_mode"), diagnose=diag, grade=grade,
               final_check=dict(lines=lines("ok"), problems=lines("low")) if "<li" in fc else None, tone=tone[1] if tone else "", copied="kodiert" in facts.get("Zielformat", ""), loud=dict(zip(("new", "ref"), (float(x.replace(",", ".")) for x in lufs))),
               unused_de=[(_secs(a) * float(ratio), _secs(b) * float(ratio)) for a, b in re.findall(r"([\d:.]+)–([\d:.]+)", _plain(_part(text, "Nicht verwendete Teile")))])
    table = _part(text, "Die beiden Quellen")
    if table:
        res["tech"] = dict(rows=[dict(label=_plain(r[0]), a=_plain(r[1]), b=_plain(r[2]), same="<b>" not in r[1]) for r in _rows(table)], notes=[t for x in re.findall(r"<p>(.*?)</p>", table, re.S) if (t := _plain(x)) and t != "Unterschiede sind fett."])
    if talk or "Alle Dialoge passen" in _part(text, "Dialog-Kontrolle"):
        res["dialog"] = []
    desc = lambda start: _plain(of(start).split("<br>")[-1])
    return dict(res=res, segs=segs, sr=SR, job=job, rn=TR.lang_name(job.get("ref_lang", "en")), an=TR.lang_name(job.get("adj_lang", "de")), ea=desc("Referenz"), da=desc("Angepasst"), fmt=", ".join(fmt[:k - 1]), layout=fmt[k - 1],
                bitrate=fmt[k + 1] if len(fmt) > k + 1 and "unver" not in fmt[k + 1] else "", warns=pj.get("warns") or [], previews=[(i, full(m)) for i, r in enumerate(rows) if (m := wav(r[-1]))], out=out, n_out=segs[-1]["n1"],
                n_forced=int(re.sub(r"\D", "", _plain(facts.get("Forced-Untertitel", ""))) or 0), secs=60 * float(re.sub(r"[^\d.]", "", _plain(of("Dauer der Verarbeitung"))) or 0), said=said, talk=talk)


def refresh(e):
    """Bericht eines Eintrags aus dem Verlauf neu zeichnen, wenn er noch das alte Aussehen hat. -> True, wenn er neu ist"""
    path = e.get("report") or ""
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
        if not is_old(text) or not e.get("project"):
            return False
        d = data(text, e["project"], e.get("diag") or [], e.get("grade"), e["output"], os.path.dirname(path))
        d["res"]["ampel"] = (e.get("light") or "–", e.get("why") or "Alles in Ordnung, nichts zu tun.")
        RP.write(path + ".neu", d)
        os.replace(path + ".neu", path)
        return True
    except (OSError, ValueError, KeyError, IndexError, TypeError, StopIteration, AttributeError) as x:
        ff.dbg(f"[Bericht] bleibt im alten Aussehen: {type(x).__name__} {x}")
        return False
