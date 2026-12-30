"""Mitschrift: Was wird in den Tonspuren eines Films gesagt? Original und Synchronfassung nebeneinander, und Suche nach einem Satz in vielen Filmen.

Whisper hört dafür die ganze Spur, auf dem eigenen Rechner. Das Ergebnis liegt im Zwischenspeicher (cache.py), die Suche danach braucht keine
Spracherkennung mehr. Es ist eine Hilfe zum Finden, keine geprüfte Übersetzung."""
import html
import os
import re

import numpy as np

from . import cache as CA, control as CT, ff, meaning as MN, speech as SP, translate as TR, pagestyle as PS, titles as TT
from .ff import fmt_time

SR = 8000
CHUNK = 28.0


def _blocks(voice, dur):
    """Ganze Spur in Stücke bis CHUNK Sekunden teilen, geschnitten in Sprechpausen; Stücke ohne Sprache fallen weg."""
    out, t = [], 0.0
    while t < dur - 0.5:
        e = min(dur, t + CHUNK)
        if e < dur:
            e = max(t + 8.0, min(CT.pause_near(voice, e - 3.0, 4.0), t + CHUNK))
        if (voice[int(t * CT.HZ):int(e * CT.HZ)] > 0.5).sum() > 0.4 * CT.HZ:
            out.append((t, e))
        t = e
    return out


def write(path, rel, lang, model="small", log=lambda m: None, progress=None):
    """Mitschrift einer Spur in ihrer Sprache: [(von, bis, Text)]. Beim zweiten Mal aus dem Zwischenspeicher."""
    what = f"text{rel}_{lang}_{model}"
    old = CA.get(path, what)
    if old is not None and {"t", "text"} <= set(old):
        return [(float(a), float(b), str(s)) for (a, b), s in zip(old["t"], old["text"])]
    if not SP.whisper_available():
        raise RuntimeError("Dafür wird die Spracherkennung (faster-whisper) gebraucht.")
    x = ff.read_all_mono(path, rel, SR)
    v = CT.voice(x)
    m = SP.full_model(model, log)
    out, blocks = [], _blocks(v, len(x) / SR)
    for n, (a, b) in enumerate(blocks):
        if ff.CANCEL.is_set():
            raise ff.Cancelled()
        y = SP.resample_to_16k(x[int(a * SR):int(b * SR)], SR)
        segs, _ = m.transcribe(y / (np.abs(y).max() + 1e-6) * 0.9, language=lang, beam_size=2, vad_filter=True, condition_on_previous_text=False,
                               vad_parameters=dict(min_silence_duration_ms=300, max_speech_duration_s=10))
        out += [(a + float(s.start), a + float(s.end), s.text.strip()) for s in segs if s.text.strip() and s.avg_logprob > -1.2 and s.no_speech_prob < 0.8]
        if progress:
            progress((n + 1) / len(blocks))
    if len(x) / SR > 300:
        CA.put(path, what, t=np.array([(a, b) for a, b, _ in out], float).reshape(-1, 2), text=np.array([t for *_, t in out], str))
    return out


# Was die Erkennung bei Musik und Lärm gern erfindet
MADE_UP = re.compile(r"^\W*(thank you( so much| very much)?( for watching)?|thanks for watching|please subscribe|bye( bye)?|you|okay|music|applause|the end|vielen dank( fürs zuschauen)?|das war.s|"
                     r"sous-titr\w*.*|merci( d.avoir regardé.*)?|gracias( por ver.*)?|untertitel\w*.*|subtitles? by.*|.*amara\.org.*)\W*$", re.I)
EMPTY, CHUNK2 = 1.0, 24.0               # s: so lange Lücken werden noch einmal gelesen, in Stücken bis zu dieser Länge
SURE, SPOKEN = -0.75, 0.5               # so sicher muss sich die Erkennung dort sein, und so unwahrscheinlich darf reiner Lärm sein


def missed(read, lang, have, lo, hi, model="small", log=lambda m: None):
    """Dialog in lo..hi, zu dem in have noch nichts steht: [(von, bis, Text)]. Bei lauter Musik und in Kampfszenen hält der Vorfilter Stimmen für Lärm und
    lässt sie aus. Hier wird alles gelesen, was nicht still ist, dafür gilt nur, was die Erkennung sicher versteht. read(a, b) -> Ton mit 16 kHz"""
    gaps, pos, out = [], lo, []
    for a, b, *_ in sorted(have):
        if min(a, hi) - pos >= EMPTY:
            gaps.append((pos, min(a, hi)))
        pos = max(pos, b)
    if hi - pos >= EMPTY:
        gaps.append((pos, hi))
    for g0, g1 in gaps:
        t = g0
        while t < g1 - 0.4:
            if ff.CANCEL.is_set():
                raise ff.Cancelled()
            e = min(g1, t + CHUNK2)
            a0 = max(0.0, t - 0.3)
            y = read(a0, e + 0.3)
            t = e
            if len(y) < SP.SR16 // 2 or float(np.sqrt((y ** 2).mean())) < 2e-3:
                continue
            segs, _ = SP.full_model(model, log).transcribe((y / (np.abs(y).max() + 1e-6) * 0.9).astype(np.float32), language=lang, beam_size=5, vad_filter=False, condition_on_previous_text=False, temperature=0.0)
            for s in segs:
                text, u, w = s.text.strip(), a0 + float(s.start), min(e + 0.3, a0 + float(s.end))
                n = len(text.split())
                if not text or text[0] in "[(♪*" or MADE_UP.match(text) or w - u < 0.2 or n / (w - u) > 7 or n == 1 and w - u > 2:
                    continue
                if out and out[-1][2].lower() == text.lower() and u - out[-1][1] < 5:            # in Schleifen gerät sie nur, wo nichts zu verstehen ist
                    continue
                if s.avg_logprob > SURE and s.no_speech_prob < SPOKEN and s.compression_ratio < 2.0:
                    out.append((u, w, text))
    return out


def pair(A, B, near=2.5):
    """Mitschriften nebeneinander: [(Zeit, Text aus A, Text aus B)]. Zusammen gehört, was sich zeitlich überlappt; übrige Zeilen stehen allein."""
    rows, used = [], set()
    for a in A:
        hit = [k for k, b in enumerate(B) if k not in used and min(a[1], b[1]) - max(a[0], b[0]) > 0.25 * min(a[1] - a[0], b[1] - b[0])]
        used.update(hit)
        rows.append([a[0], a[2], " ".join(B[k][2] for k in hit)])
    for k, b in enumerate(B):
        if k in used:
            continue
        last = next((r for r in reversed(rows) if r[0] <= b[0] and b[0] - r[0] < near and r[1] and not r[2]), None)
        if last:
            last[2] = b[2]
        else:
            rows.append([b[0], "", b[2]])
    return [tuple(r) for r in sorted(rows)]


def _plain(text):
    return re.findall(r"\w+", text.lower())


def agreement(cues, said, reach=1.5):
    """Sagen Untertitel und Tonspur dasselbe (gleiche Sprache)? Rückgabe: (Anteil gemeinsamer Wörter, [Zeilen, die ganz abweichen])."""
    score, odd = [], []
    for a, b, text in cues:
        w = set(_plain(re.sub(r"<[^>]+>|\{[^}]+\}|\[[^\]]*\]|\([^)]*\)", " ", text)))
        if len(w) < 3:
            continue
        near = set(x for u, v, t in said if v > a - reach and u < b + reach for x in _plain(t))
        s = len(w & near) / len(w)
        score.append(s)
        if s < 0.2 and near:
            odd.append((a, text.replace("\n", " "), " ".join(t for u, v, t in said if v > a - 0.3 and u < b + 0.3)))
    return (float(np.mean(score)) if score else None), odd


def report(path, out=None, model="small", log=lambda m: None, progress=None):
    """Original und Synchronfassung nebeneinander als HTML neben den Film legen. Rückgabe: dict(report, rows, subs)."""
    from . import doctor as DO, output as O
    info = ff.probe(path)
    dub, orig = DO.tracks(info)
    P = progress or (lambda f, t="": None)
    code = lambda k: TR.lang_from_tag(info["audio"][k]["lang"]) or None
    if code(dub) is None:
        raise RuntimeError("Die Tonspur hat keine Sprachangabe. Ohne sie weiß die Spracherkennung nicht, was sie hört.")
    B = write(path, dub, code(dub), model, log, lambda f: P(0.5 * f, f"{TR.lang_name(code(dub))} wird mitgeschrieben"))
    A = write(path, orig, code(orig) or "en", model, log, lambda f: P(0.5 + 0.45 * f, "Original wird mitgeschrieben")) if orig is not None else []
    rows = pair(A, B)
    subs = None
    k = next((s["rel"] for s in info["subs"] if s["text"] and TR.lang_from_tag(s["lang"]) == code(dub) and not s["forced"]), None)
    if k is not None:
        import tempfile
        with tempfile.TemporaryDirectory(prefix="dubsplice_") as td:
            subs = agreement(O.extract_sub_track(path, k, td), B)
    e = html.escape
    na, nb = TR.lang_name(code(orig) or "en") if orig is not None else "", TR.lang_name(code(dub))
    note = ""
    if subs and subs[0] is not None:
        note = f"<p>Die Untertitel ({e(nb)}) stimmen zu {subs[0] * 100:.0f} % mit dem gesprochenen Text überein" + (". Das ist eine eigene Übersetzung, nicht der Dialog.</p>" if subs[0] < 0.45 else ".</p>")
    out = out or os.path.splitext(path)[0] + "_Mitschrift.html"
    with open(out, "w", encoding="utf-8") as f:
        title, year = TT.label(os.path.basename(path))
        lines = "".join(f"<tr><td class='n'>{fmt_time(t, ms=False)}</td><td>{e(a)}</td><td>{e(b)}</td></tr>" for t, a, b in rows)
        f.write(PS.page("Mitschrift: " + title, PS.head(title, "Von der Spracherkennung mitgeschrieben, mit Hörfehlern.", year) + f"<section style='margin-top:1.5rem'>{note}<p class='seek'><label>Suchen <input type='search' id='seek'></label> <span id='hits' class='soft' role='status'></span></p><div id='said' data-own>{PS.table(('', e(na), e(nb)), lines)}</div></section>",
                        "const Q=document.querySelector('#seek'),R=[...document.querySelectorAll('#said tr')].slice(1);Q.oninput=()=>{const w=Q.value.toLowerCase().trim();let n=0;R.forEach(r=>{r.hidden=!!w&&!r.textContent.toLowerCase().includes(w);n+=!r.hidden});document.querySelector('#hits').textContent=w?String(n):''};",
                        "#said td:nth-child(n+2){width:48%}.seek{margin-bottom:1rem}.seek input{font:inherit;color:inherit;background:var(--page);border:1px solid var(--line);border-radius:4px;padding:.4rem .7rem;width:min(22rem,70vw)}"))
    P(1.0, "Fertig")
    return dict(report=out, rows=len(rows), subs=subs)


def search(paths, text, model="small", log=lambda m: None):
    """Satz in den Mitschriften mehrerer Filme suchen: [(Güte, Pfad, Spur, Zeit, Zeile)], beste zuerst. Filme ohne Mitschrift werden gehört."""
    want, out = set(_plain(text)), []
    if not want:
        return out
    for p in paths:
        for a in ff.probe(p)["audio"]:
            lang = TR.lang_from_tag(a["lang"])
            if not lang:
                continue
            lines = write(p, a["rel"], lang, model, log)
            for i, (u, _, t) in enumerate(lines):
                both = t + " " + (lines[i + 1][2] if i + 1 < len(lines) else "")         # ein Satz kann über zwei Zeilen gehen
                own, pair_ = (len(want & set(_plain(x))) / len(want) for x in (t, both))
                nxt = len(want & set(_plain(lines[i + 1][2]))) / len(want) if i + 1 < len(lines) else 0.0
                s = pair_ if pair_ > max(own, nxt) else own             # steht der Satz ganz in der nächsten Zeile, zählt nur sie
                if s >= 0.6:
                    out.append((round(s, 2), p, a["rel"], u, t))
    return sorted(out, key=lambda x: (-x[0], x[1], x[3]))[:50]


def meant(a, b):
    """Sagen zwei englische Zeilen dasselbe? 0 bis 1."""
    return float(MN.likeness([(0, 1, a)], [(0, 1, b)])[0, 0])
