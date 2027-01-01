"""Gestaltete Untertitel (ASS) auf einen anderen Schnitt übertragen, ohne dass Schriften, Farben und Plätze verloren gehen.

Jede Zeile bleibt für alle übrigen Stellen des Programms schlichter Text und trägt ihr Aussehen nur mit sich. Wer damit nichts anfangen kann, schreibt sie wie bisher
als SRT. Geschrieben wird ASS nur, wenn es etwas zu gestalten gibt: Mancher Fernseher zeigt nur einfachen Text."""
import os
import re

from . import ff

FIELDS = ("Layer", "Start", "End", "Style", "Name", "MarginL", "MarginR", "MarginV", "Effect", "Text")
MOVING = re.compile(r"\\(?:[kK][fo]?\d+|t\([^)]*(?:\([^)]*\)[^)]*)*\)|move\([^)]*\)|fade?\([^)]*\))")        # läuft ab Beginn der Zeile
LOOKS = re.compile(r"\\(?:pos|move|an\d|a\d|[1-4]?c&|[1-4]?a&|fn|fs\d|fr|k|K|t\(|clip|iclip|p\d|bord|shad|blur)")
RICH = 0.02             # so viele Zeilen müssen gestaltet sein, oder mehr als ein Stil in Gebrauch


class Sheet:
    """Kopf der Datei mit allen Stilen, und woher die Schriften kommen"""

    def __init__(self, head, order, fonts=""):
        self.head, self.order, self.fonts = head, order, fonts


class Line(str):
    """Text einer Zeile, dazu ihre Felder und das Blatt, auf dem sie steht"""
    fields = sheet = None

    @classmethod
    def of(cls, fields, sheet):
        plain = re.sub(r"\{[^}]*\}", "", fields["Text"]).replace("\\N", "\n").replace("\\n", "\n").replace("\\h", " ").strip()
        x = cls("" if re.search(r"\\p[1-9]", fields["Text"]) else plain)        # gezeichnete Formen haben keinen Text
        x.fields, x.sheet = fields, sheet
        return x


def _secs(t):
    h, m, s = t.strip().split(":")
    return int(h) * 3600 + int(m) * 60 + float(s)


def _time(t):
    c = max(0, int(round(t * 100)))
    return f"{c // 360000}:{c // 6000 % 60:02d}:{c // 100 % 60:02d}.{c % 100:02d}"


def parse(text, fonts=""):
    """ASS-Text -> [(von, bis, Line)]"""
    head, order, rows, events = [], list(FIELDS), [], False
    for raw in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        s = raw.strip()
        if s.startswith("["):
            events = s.lower() == "[events]"
            if not events:
                head.append(raw)
            continue
        if not events:
            head.append(raw)
        elif s.lower().startswith("format:"):
            order = [x.strip() for x in s.split(":", 1)[1].split(",")]
        elif s.startswith("Dialogue:"):
            v = raw.split(":", 1)[1].lstrip().split(",", len(order) - 1)
            if len(v) == len(order):
                rows.append(dict(zip(order, v)))
    if "Start" not in order or "End" not in order or "Text" not in order:
        return []
    sheet = Sheet("\n".join(head).strip("\n"), order, fonts)
    out = []
    for f in rows:
        try:
            out.append((_secs(f["Start"]), _secs(f["End"]), Line.of(f, sheet)))
        except ValueError:
            continue
    return sorted((x for x in out if x[1] > x[0]), key=lambda x: x[:2])


def rich(cues):
    """Gibt es etwas zu bewahren? Mehrere Stile oder Zeilen mit eigenem Aussehen"""
    n = len(cues)
    return bool(n) and (len({c[2].fields.get("Style") for c in cues}) > 1 or sum(bool(LOOKS.search(c[2].fields["Text"])) for c in cues) >= RICH * n)


def read(path, rel, tmp):
    """Die gestaltete Spur einer Datei oder [], wenn sie keine ist oder nur schlichten Text enthält"""
    from . import output as O
    if path.lower().endswith((".ass", ".ssa")):
        text = O.read_text_file(path)
    else:
        out = os.path.join(tmp, f"gestaltet_{rel}.ass")
        ff.run([ff.FFMPEG, "-v", "error", "-nostdin", "-y", "-i", path, "-map", f"0:s:{rel}", "-c:s", "copy", out])
        text = O.read_text_file(out)
    got = parse(text, "" if path.lower().endswith((".ass", ".ssa")) else path)
    return got if rich(got) else []


def is_styled(cues):
    return bool(cues) and all(isinstance(t, Line) and t.fields for *_, t in cues)


def moved(cues, segs, ratio, off):
    """Wie project.map_adj_cues, auch für Zeilen, die nur ein Bild lang stehen. Fällt der Anfang einer Zeile weg, läuft ihre Bewegung nicht mehr richtig und entfällt"""
    r, out = float(ratio), []
    de = [(s["a"] + s["d"], s["b"] + s["d"], s["d"]) for s in segs if s["src"] == "de"]
    for a, b, t in cues:
        ga, gb = (a - off) * r, (b - off) * r
        least = min(0.3, 0.6 * (gb - ga))
        spans = sorted((max(ga, lo) - d, min(gb, hi) - d) for lo, hi, d in de if min(gb, hi) - max(ga, lo) > min(0.05, 0.5 * (gb - ga)))
        whole = []
        for p, q in spans:
            if whole and p - whole[-1][1] < 0.3:
                whole[-1][1] = max(whole[-1][1], q)
            else:
                whole.append([p, q])
        for k, (p, q) in enumerate(whole):
            if q - p < least:
                continue
            late = k > 0 or not any(lo <= ga + 0.1 < hi for lo, hi, _ in de)
            if late and MOVING.search(t.fields["Text"]):
                x = Line(t)
                x.fields, x.sheet = dict(t.fields, Text=MOVING.sub("", t.fields["Text"])), t.sheet
                t = x
            out.append((p, q, t))
    return sorted(out, key=lambda x: x[:2])


def write(cues, path, off=0.0):
    """Als ASS schreiben, die Stile unverändert"""
    sheet = cues[0][2].sheet
    rows = [f"Dialogue: " + ",".join({"Start": _time(a + off), "End": _time(b + off)}.get(k, t.fields[k]) for k in sheet.order) for a, b, t in cues if b + off > 0]
    with open(path, "w", encoding="utf-8") as f:
        f.write(sheet.head + "\n\n[Events]\nFormat: " + ", ".join(sheet.order) + "\n" + "\n".join(rows) + "\n")
