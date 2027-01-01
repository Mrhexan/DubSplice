"""Wo sagt die Synchronspur ein bestimmtes Wort? Für Sätze, die in der Fassung fehlen und sich aus vorhandenen Aufnahmen zusammensetzen lassen.

Gesucht wird in der Mitschrift, danach werden die Treffer einzeln nachgehört, damit Anfang und Ende des Wortes stimmen."""
import re
import unicodedata

MOST = 9                # so viele Treffer lassen sich mit den Tasten 1 bis 9 wählen
ROOM = 0.06             # s: so viel Luft bleibt vor und nach dem Wort
AROUND = 0.5            # s: so viel wird rund um die Zeile mitgehört


def words(text):
    """Wörter zum Vergleichen: klein, ohne Satzzeichen und ohne Akzente, ß wie ss"""
    t = unicodedata.normalize("NFKD", str(text).lower().replace("ß", "ss"))
    return re.findall(r"\w+", "".join(c for c in t if not unicodedata.combining(c)))


def _at(have, want):
    """[(Nummer des ersten Worts, ganz gleich?)]: Wo stehen die gesuchten Wörter hintereinander? Das letzte darf länger sein (Haus, Hauses)"""
    out, n = [], len(want)
    for i in range(len(have) - n + 1):
        if have[i:i + n - 1] == want[:-1]:
            last = have[i + n - 1]
            if last == want[-1]:
                out.append((i, True))
            elif len(want[-1]) >= 3 and last.startswith(want[-1]):
                out.append((i, False))
    return out


def find(lines, text, hear, most=MOST):
    """lines: [(von, bis, Zeile)], hear(von, bis) -> [(von, bis, Wort)]. -> [dict(a, b, text, exact)], genau gleiche zuerst, sonst nach der Zeit"""
    want = words(text)
    if not want:
        return []
    got = []
    for k, (a, b, t) in enumerate(lines):
        here = words(t)
        nxt = words(lines[k + 1][2]) if k + 1 < len(lines) and lines[k + 1][0] - b < 1.5 else []
        for i, exact in _at(here + nxt[:len(want) - 1], want):
            if i < len(here):
                got.append((not exact, a, b if i + len(want) <= len(here) else lines[k + 1][1], t))
    got.sort(key=lambda x: x[:2])
    out = []
    for late, a, b, t in got:
        if len(out) >= most:
            break
        W = [(p, q, w) for p, q, ws in hear(a - AROUND, b + AROUND) for w in words(ws)[:1]]
        for i, exact in _at([w for *_, w in W], want):
            u, v = W[i][0] - ROOM, W[i + len(want) - 1][1] + ROOM
            if v > u and all(abs(u - o["a"]) > 0.3 for o in out):
                out.append(dict(a=round(max(0.0, u), 3), b=round(v, 3), text=t, exact=exact and not late))
    return sorted(out[:most], key=lambda x: (not x["exact"], x["a"]))
