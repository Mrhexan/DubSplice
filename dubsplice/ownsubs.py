"""Eigene Untertitel aus dem Editor: Zeilen mit Zeiten auf der Zeitachse des Films. Sie kommen als eigene Spur in den fertigen Film.

dict(lang, only, rows=[dict(id, a, b, text, was)]). only: Sie decken nur die Stellen im Originalton ab, die Spur ist dann „Forced“. was: Vorlage vor der Übersetzung."""
import re

SHORT, LONG, MOST, TEXT = 0.1, 60.0, 6000, 500        # s kürzeste und längste Zeile, Zeilen, Zeichen je Zeile


def _text(t):
    t = "\n".join(" ".join(x.split()) for x in str(t).replace("\r", "").split("\n"))
    return re.sub(r"\n{2,}", "\n", t).strip()[:TEXT]            # eine Leerzeile beendet in einer SRT den Eintrag


def row(x, dur=None):
    """Eine Zeile, mit der sich rechnen lässt, oder None"""
    if not isinstance(x, dict) or not all(isinstance(x.get(k), (int, float)) and not isinstance(x.get(k), bool) and 0 <= x[k] < 1e6 for k in ("a", "b")):
        return None
    a, b, t = float(x["a"]), float(x["b"]), _text(x.get("text") or "")
    b = min(b, dur, a + LONG) if dur else min(b, a + LONG)
    if b - a < SHORT:
        return None
    n = x.get("id")
    return dict(id=n if isinstance(n, int) and not isinstance(n, bool) and n >= 0 else 0, a=round(a, 3), b=round(b, 3), text=t, was=_text(x.get("was") or ""))


def clean(s, dur=None):
    """Ganzer Satz Untertitel, nach der Zeit, jede Nummer einmal. Nichts Brauchbares: None"""
    if not isinstance(s, dict) or not isinstance(s.get("rows"), list):
        return None
    rows, used, top = [], set(), max([x["id"] for x in s["rows"] if isinstance(x, dict) and isinstance(x.get("id"), int)], default=0)
    for x in s["rows"][:MOST]:
        x = row(x, dur)
        if x is None:
            continue
        if x["id"] in used or x["id"] == 0:
            top += 1
            x["id"] = top
        used.add(x["id"])
        rows.append(x)
    rows.sort(key=lambda x: (x["a"], x["id"]))
    lang = s.get("lang")
    return dict(lang=lang if isinstance(lang, str) and re.fullmatch(r"[a-z]{2,3}", lang) else "", only=bool(s.get("only")), rows=rows)


def of_cues(cues, lang, dur, off=0.0, only=False):
    """[(von, bis, Text)] oder [(von, bis, Text, Vorlage)] in Zeit der Datei -> Satz auf der Zeitachse des Films. Formatierung wie <i> bleibt"""
    return clean(dict(lang=lang, only=only, rows=[dict(id=i, a=max(0.0, c[0] - off), b=c[1] - off, text=c[2], was=c[3] if len(c) > 3 else "") for i, c in enumerate(cues, 1) if c[1] - off > SHORT]), dur)


def again(first, edits, dur):
    """Änderungen der Reihe nach anbringen. first: Stand aus dem Projekt oder None"""
    s = clean(first, dur)
    for kind, *x in edits:
        if kind == "cues":
            s = clean(x[0], dur)
        elif s is not None and kind == "cue":
            s = dict(s, rows=[r for r in s["rows"] if r["id"] != x[0]["id"]] + [dict(x[0])])
        elif s is not None and kind == "uncue":
            s = dict(s, rows=[r for r in s["rows"] if r["id"] != x[0]])
    if s:
        s["rows"].sort(key=lambda r: (r["a"], r["id"]))
    return s


def cues(s):
    """Zeilen zum Schreiben: [(von, bis, Text)], ohne leere. Überschneidet sich etwas, endet die erste Zeile früher, sonst stapeln Player sie"""
    out = [[r["a"], r["b"], r["text"]] for r in (s or {}).get("rows") or [] if r["text"]]
    for x, y in zip(out, out[1:]):
        if x[1] > y[0] - 0.04 and y[0] - 0.04 - x[0] >= SHORT:
            x[1] = round(y[0] - 0.04, 3)
    return [tuple(x) for x in out]
