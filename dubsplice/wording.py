"""Fertige Berichte auf Englisch: dieselbe Übersetzung wie in der Oberfläche (web/lang.js), hier für ganze HTML-Dateien.

Nachgeschlagen wird jeder Textteil in web/en.json. {} steht dort für einen veränderlichen Teil. Was fehlt, bleibt deutsch."""
import functools
import json
import os
import re
from html import escape
from html.parser import HTMLParser

from . import english as EN

FAR = re.compile(r"; |[.!?] [A-ZÄÖÜ]")
FILE = re.compile(r"\.(mkv|avi|mp4|m4v|mov|srt|idx|sup|ts|m2ts|mpe?g|vob|iso|json|flac|ac3|eac3|dts|wav|mp3|m4a|mka|html|zip|nfo)$", re.I)
NUMBER = re.compile(r"[\d\s:.,%–−+-]+")
CUTS = ((re.compile(r"(?<=[.!?]) (?=[A-ZÄÖÜ„\d])"), " ", False), (re.compile(r"; "), "; ", False), (re.compile(r"(?<=:) (?=[A-ZÄÖÜ„\d])"), " ", False), (re.compile(r", "), ", ", False), (re.compile(r" und "), " and ", True))


@functools.lru_cache(1)
def _words():
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "web", "en.json"), encoding="utf-8") as f:
        w = json.load(f)
    shapes = [(len(k.replace("{}", "")), re.compile(r"([\s\S]+?)".join(map(re.escape, k.split("{}")))), v) for k, v in w.items() if "{}" in k]
    return w, sorted(shapes, key=lambda x: -x[0]), [(re.compile(p, re.I), e) for p, e in EN.RULES]


def _digits(t):
    return re.sub(r"(\d),(\d{1,2})(?!\d)", r"\1.\2", t)


def _look(t, deep, wide=False):
    words, shapes, rules = _words()
    if t in words:
        return words[t]
    if t.endswith(".") and t[:-1] in words:
        return words[t[:-1]] + "."
    if NUMBER.fullmatch(t):
        return _digits(t)
    m = re.fullmatch(r"(.{3,}?) ([\d:.,]+)", t)
    if m and m[1] in words:
        return f"{words[m[1]]} {_digits(m[2])}"
    for rx, en in rules:
        m = rx.fullmatch(t)
        if m:
            g = [part(x or "", deep + 1) for x in m.groups()]
            n = "1" if re.fullmatch(r"ein(e|er|mal)?", (m[1] if m.groups() else "") or "", re.I) else g[0] if g else ""
            return re.sub(r"\{(\w)\}", lambda k: n if k[1] == "n" else g[int(k[1])], en).replace("(s)", "" if n == "1" else "s")
    for size, rx, en in shapes:
        if size > len(t) or size < 3:
            continue
        m = rx.fullmatch(t)
        if not m or size < 9 and not all(NUMBER.fullmatch(x) or x.strip() in words for x in m.groups()) or not wide and any(FAR.search(x) for x in m.groups()):
            continue
        k = iter(range(len(m.groups())))
        return re.sub(r"\{(\d?)\}", lambda i: part(m[int(i[1]) + 1 if i[1] else next(k) + 1], deep + 1), en)
    return None


def _dot(t, deep):
    if t.endswith("."):
        e = _look(t[:-1], deep)
        return None if e is None else e + "."
    e = _look(t + ".", deep)
    return None if e is None else e.removesuffix(".")


def _first(*fs):
    return next((x for f in fs if (x := f()) is not None), None)


def part(t, deep=0):
    if deep > 8 or not t:
        return t or ""
    m = re.fullmatch(r"(\s*)([\s\S]*?)(\s*)", t)
    x = m[2]
    if not x:
        return t
    r = _first(lambda: _look(x, deep), lambda: _dot(x, deep))
    if r is None:
        head, box = re.fullmatch(r"([^:.]{2,60}):\s([\s\S]+)", x), re.fullmatch(r"([(:,]\s?)([\s\S]+?)(\)?)", x)
        e = None
        if head:
            e = _look(head[1] + ":", deep + 1)
            if e is None and (y := _look(head[1], deep + 1)) is not None:
                e = y + ":"
        if e:
            r = f"{e} {part(head[2], deep + 1)}"
        elif box:
            r = box[1] + part(box[2], deep + 1) + box[3]
    if r is None and not FILE.search(x):
        for cut, glue, every in CUTS:
            bits = cut.split(x)
            if len(bits) < 2:
                continue
            out = [_first(lambda b=b: _look(b, deep + 1), lambda b=b: _dot(b, deep + 1)) for b in bits]
            if all(o is not None for o in out) if every else any(o is not None for o in out):
                r = glue.join(part(b, deep + 1) if o is None else o for b, o in zip(bits, out))
                break
    return m[1] + (r if r is not None else _look(x, deep, True) or _digits(x)) + m[3]


@functools.lru_cache(5000)
def english(t):
    """Ein Text der Oberfläche oder eines Berichts auf Englisch"""
    if not re.search(r"[A-Za-zÄÖÜäöüß\d]", t):
        return t
    return part(re.sub(r"\s+", lambda m: "\n" if "\n" in m[0] else " ", t))


class _Page(HTMLParser):
    """HTML unverändert durchreichen, nur Texte und sichtbare Attribute übersetzen. Was data-own trägt, gehört dem Nutzer und bleibt."""
    VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}

    def __init__(self, ask):
        super().__init__(convert_charrefs=True)
        self.out, self.stack, self.ask = [], [], ask

    def handle_starttag(self, tag, attrs):
        own = tag in ("script", "style") or any(k == "data-own" for k, _ in attrs) or bool(self.stack and self.stack[-1][1])
        if tag not in self.VOID:
            self.stack.append((tag, own))
        s = "<" + tag
        for k, v in attrs:
            if tag == "html" and k == "lang":
                v = "en"
            elif v and not own and k in ("title", "alt", "aria-label", "placeholder"):
                v = self.ask(v)
            s += f" {k}" if v is None else f' {k}="{escape(v)}"'
        self.out.append(s + ">")

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in self.VOID:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                del self.stack[i:]
                break
        self.out.append(f"</{tag}>")

    def handle_data(self, data):
        tag, own = self.stack[-1] if self.stack else ("", False)
        self.out.append(data if tag in ("script", "style") else escape(data if own else self.ask(data), quote=False))

    def handle_decl(self, decl):
        self.out.append(f"<!{decl}>")


def page(html, ask=english):
    p = _Page(ask)
    p.feed(html)
    p.close()
    return "".join(p.out)


def report(path):
    """Englische Fassung eines Berichts daneben schreiben, damit Bilder und Hörproben weiter stimmen. Eine noch gültige bleibt. -> Pfad"""
    out = os.path.splitext(path)[0].removesuffix("_Bericht") + "_Report.html"
    if out == path:
        return path
    if not os.path.exists(out) or os.path.getmtime(out) < os.path.getmtime(path):
        with open(path, encoding="utf-8") as f:
            text = page(f.read())
        with open(out, "w", encoding="utf-8") as f:
            f.write(text)
    return out
